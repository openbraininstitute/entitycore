import sqlalchemy as sa
from sqlalchemy.orm import joinedload, raiseload

from app.db.model import WorkflowRun
from app.db.types import WorkflowType
from app.dependencies.auth import UserContextDep
from app.dependencies.common import FacetsDep, PaginationQuery
from app.dependencies.db import SessionDep
from app.dependencies.filter import FilterDep
from app.filters.workflow_run import WorkflowRunFilter
from app.queries.common import router_read_many
from app.queries.factory import query_params_factory
from app.schemas.types import ListResponse
from app.schemas.workflow_run import WorkflowRunRead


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


def read_many(
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[WorkflowRunFilter],
    facets: FacetsDep,
) -> ListResponse[WorkflowRunRead]:
    """Return the workflow runs readable in the project, across the types in `WorkflowType`."""
    facet_keys = ["workflow_type", "scale", "created_by"]
    filter_keys = [*facet_keys, "updated_by"]
    name_to_facet_query_params, join_specs, aliases = query_params_factory(
        db_model_class=WorkflowRun,
        facet_keys=facet_keys,
        filter_keys=filter_keys,
    )
    return router_read_many(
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
        response_schema_class=WorkflowRunRead,
        authorized_project_id=user_context.project_id,
        join_specs=join_specs,
        check_authorized_project=True,
    )
