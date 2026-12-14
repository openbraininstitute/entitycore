import uuid

import sqlalchemy as sa
from sqlalchemy import SQLColumnExpression
from sqlalchemy.orm import Session, joinedload, raiseload

from app.db.auth import constrain_to_readable_entities_by_project
from app.db.model import Activity, Asset, Simulation, TaskConfig, Usage, WorkflowRun
from app.db.types import ActivityStatus, ActivityType, AssetLabel, AssetStatus, WorkflowType
from app.dependencies.auth import UserContextDep
from app.dependencies.common import FacetsDep, PaginationQuery
from app.dependencies.db import SessionDep
from app.dependencies.filter import FilterDep
from app.filters.workflow_run import WorkflowRunFilter
from app.queries.common import router_read_many
from app.queries.factory import query_params_factory
from app.schemas.types import ListResponse
from app.schemas.workflow_run import WorkflowRunBaseRead, WorkflowRunRead


def _filter_listed_types(query: sa.Select) -> sa.Select:
    return query.where(
        WorkflowRun.workflow_type.in_(
            sa.bindparam(None, list(WorkflowType), expanding=True, literal_execute=True)
        )
    )


def _load(query: sa.Select) -> sa.Select:
    return query.options(
        joinedload(WorkflowRun.created_by),
        joinedload(WorkflowRun.updated_by),
        raiseload("*"),
    )


def _latest_execution_status(
    child_id: SQLColumnExpression[uuid.UUID],
    activity_type: ActivityType,
    project_id: uuid.UUID | None,
) -> sa.ScalarSelect:
    query = (
        sa.select(Activity.status)
        .join(Usage, Usage.usage_activity_id == Activity.id)
        .where(Usage.usage_entity_id == child_id, Activity.type == activity_type)
        .order_by(Activity.creation_date.desc(), Activity.id.desc())
        .limit(1)
    )
    return constrain_to_readable_entities_by_project(
        query=query, project_id=project_id, db_model_class=Activity
    ).scalar_subquery()


def _execution_status_counts(
    db: Session, run_ids: list[uuid.UUID], project_id: uuid.UUID | None
) -> dict[uuid.UUID, dict[ActivityStatus, int]]:
    """Return the number of children of each run, by status of their latest execution.

    The rules match the status badge of the workflows in the web app:

    - the children are the task configs with the run as `task_config_generator_id`, or the
      simulations with the run as `simulation_campaign_id`;
    - the executions of a task config are all the task activities using it, of any
      `task_activity_type`, and the executions of a simulation are the simulation executions
      using it;
    - only the children and the executions readable with `project_id` are counted;
    - the status of a child is the status of its latest execution, by creation date then id;
    - a child without execution is `created`, except a simulation without a SONATA simulation
      config asset in status `created`, which is `error` because it can't run
      (`getSimulationStatusFromExecutions` in the web app).

    Statuses without children are omitted, and runs without children are missing.
    """
    if not run_ids:
        return {}
    created = sa.cast(ActivityStatus.created, Activity.status.type)
    error = sa.cast(ActivityStatus.error, Activity.status.type)
    has_simulation_config = sa.exists().where(
        Asset.entity_id == Simulation.id,
        Asset.label == AssetLabel.sonata_simulation_config,
        Asset.parent_id.is_(None),
        Asset.status == AssetStatus.CREATED,
    )
    task_config_children = sa.select(
        TaskConfig.task_config_generator_id.label("run_id"),
        sa.func.coalesce(
            _latest_execution_status(TaskConfig.id, ActivityType.task_activity, project_id),
            created,
        ).label("status"),
    ).where(TaskConfig.task_config_generator_id.in_(run_ids))
    simulation_children = sa.select(
        Simulation.simulation_campaign_id.label("run_id"),
        sa.func.coalesce(
            _latest_execution_status(Simulation.id, ActivityType.simulation_execution, project_id),
            sa.case((has_simulation_config, created), else_=error),
        ).label("status"),
    ).where(Simulation.simulation_campaign_id.in_(run_ids))
    children = sa.union_all(
        constrain_to_readable_entities_by_project(
            query=task_config_children, project_id=project_id, db_model_class=TaskConfig
        ),
        constrain_to_readable_entities_by_project(
            query=simulation_children, project_id=project_id, db_model_class=Simulation
        ),
    ).subquery("children")
    query = sa.select(children.c.run_id, children.c.status, sa.func.count()).group_by(
        children.c.run_id, children.c.status
    )

    counts: dict[uuid.UUID, dict[ActivityStatus, int]] = {}
    for run_id, status, count in db.execute(query):
        counts.setdefault(run_id, {})[status] = count
    return {
        run_id: {status: by_status[status] for status in ActivityStatus if status in by_status}
        for run_id, by_status in counts.items()
    }


def read_many(
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[WorkflowRunFilter],
    facets: FacetsDep,
) -> ListResponse[WorkflowRunRead]:
    """List the workflow runs of the types in `WorkflowType`."""
    facet_keys = ["workflow_type", "created_by"]
    filter_keys = [*facet_keys, "updated_by"]
    name_to_facet_query_params, join_specs, aliases = query_params_factory(
        db_model_class=WorkflowRun,
        facet_keys=facet_keys,
        filter_keys=filter_keys,
    )
    response = router_read_many(
        db=db,
        filter_model=filter_model,
        db_model_class=WorkflowRun,  # pyright: ignore[reportArgumentType]
        with_search=None,
        with_in_brain_region=None,
        facets=facets,
        name_to_facet_query_params=name_to_facet_query_params,
        apply_filter_query_operations=_filter_listed_types,
        apply_data_query_operations=_load,
        aliases=aliases,
        pagination_request=pagination_request,
        response_schema_class=WorkflowRunBaseRead,
        authorized_project_id=user_context.project_id,
        join_specs=join_specs,
        check_authorized_project=True,
    )
    counts = _execution_status_counts(
        db, run_ids=[run.id for run in response.data], project_id=user_context.project_id
    )
    return ListResponse[WorkflowRunRead](
        data=[
            WorkflowRunRead(**run.model_dump(), execution_status_counts=counts.get(run.id, {}))
            for run in response.data
        ],
        pagination=response.pagination,
        facets=response.facets,
    )
