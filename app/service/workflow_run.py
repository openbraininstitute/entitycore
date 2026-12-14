import uuid
from collections import Counter

import sqlalchemy as sa
from sqlalchemy import SQLColumnExpression
from sqlalchemy.orm import Session, joinedload, raiseload

from app.db.auth import is_public, is_public_or_in_projects
from app.db.model import Activity, Asset, Simulation, TaskConfig, Usage, WorkflowRun
from app.db.types import ActivityStatus, ActivityType, AssetLabel, WorkflowType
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


def _is_readable(model: type[TaskConfig | Simulation | Activity], project_id: uuid.UUID | None):
    if project_id is None:
        return is_public(model)
    return is_public_or_in_projects(model, [project_id])


def _latest_execution_status(
    child_id: SQLColumnExpression[uuid.UUID],
    activity_type: ActivityType,
    project_id: uuid.UUID | None,
) -> sa.ScalarSelect:
    return (
        sa.select(Activity.status)
        .join(Usage, Usage.usage_activity_id == Activity.id)
        .where(
            Usage.usage_entity_id == child_id,
            Activity.type == activity_type,
            _is_readable(Activity, project_id),
        )
        .order_by(Activity.creation_date.desc(), Activity.id.desc())
        .limit(1)
        .scalar_subquery()
    )


def _execution_status_counts(
    db: Session, run_ids: list[uuid.UUID], project_id: uuid.UUID | None
) -> dict[uuid.UUID, dict[ActivityStatus, int]]:
    """Return the number of readable children of each run, by status of their latest execution.

    A child without a readable execution is `created`, or `error` if it's a simulation without
    the SONATA simulation config, as the web app shows it.
    """
    if not run_ids:
        return {}
    has_simulation_config = sa.exists().where(
        Asset.entity_id == Simulation.id,
        Asset.label == AssetLabel.sonata_simulation_config,
        Asset.parent_id.is_(None),
    )
    children = sa.union_all(
        sa.select(
            TaskConfig.task_config_generator_id.label("run_id"),
            _latest_execution_status(TaskConfig.id, ActivityType.task_activity, project_id).label(
                "status"
            ),
            sa.true().label("can_run"),
        ).where(
            TaskConfig.task_config_generator_id.in_(run_ids),
            _is_readable(TaskConfig, project_id),
        ),
        sa.select(
            Simulation.simulation_campaign_id.label("run_id"),
            _latest_execution_status(
                Simulation.id, ActivityType.simulation_execution, project_id
            ).label("status"),
            has_simulation_config.label("can_run"),
        ).where(
            Simulation.simulation_campaign_id.in_(run_ids),
            _is_readable(Simulation, project_id),
        ),
    ).subquery("children")
    query = sa.select(
        children.c.run_id, children.c.status, children.c.can_run, sa.func.count()
    ).group_by(children.c.run_id, children.c.status, children.c.can_run)

    counters: dict[uuid.UUID, Counter[ActivityStatus]] = {}
    for run_id, latest_status, can_run, count in db.execute(query):
        if latest_status is not None:
            status = ActivityStatus(latest_status)
        else:
            status = ActivityStatus.created if can_run else ActivityStatus.error
        counters.setdefault(run_id, Counter())[status] += count
    return {
        run_id: {status: counter[status] for status in ActivityStatus if counter[status]}
        for run_id, counter in counters.items()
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
