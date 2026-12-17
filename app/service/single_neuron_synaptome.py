import uuid
from typing import Annotated

import sqlalchemy as sa
from sqlalchemy.orm import joinedload, raiseload, selectinload

from app.db.model import Contribution, MEModel, SingleNeuronSynaptome, ValidationResult
from app.dependencies.admin_create import AdminCreateDep
from app.dependencies.auth import (
    AdminContextDep,
    UserContextDep,
    UserContextWithProjectIdDep,
)
from app.dependencies.common import (
    ExpandPaths,
    FacetsDep,
    InBrainRegionDep,
    PaginationQuery,
    SearchDep,
    expand_query,
)
from app.dependencies.db import SessionDep
from app.dependencies.filter import FilterDep
from app.filters.single_neuron_synaptome import SingleNeuronSynaptomeFilter
from app.queries.common import (
    router_create_one,
    router_read_many,
    router_read_one,
    router_update_one,
    router_user_delete_one,
)
from app.queries.factory import query_params_factory
from app.schemas.auth import UserContext, UserContextWithProjectId
from app.schemas.routers import DeleteResponse
from app.schemas.synaptome import (
    SingleNeuronSynaptomeAdminCreate,
    SingleNeuronSynaptomeAdminUpdate,
    SingleNeuronSynaptomeCreate,
    SingleNeuronSynaptomeRead,
    SingleNeuronSynaptomeUserUpdate,
)
from app.schemas.types import ListResponse

ExpandDep = Annotated[ExpandPaths, expand_query(SingleNeuronSynaptomeRead, SingleNeuronSynaptome)]


def _load(query: sa.Select):
    return query.options(
        joinedload(SingleNeuronSynaptome.me_model).joinedload(MEModel.mtypes),
        joinedload(SingleNeuronSynaptome.me_model).joinedload(MEModel.etypes),
        joinedload(SingleNeuronSynaptome.me_model)
        .selectinload(MEModel.validation_results)
        .load_only(ValidationResult.passed),
        joinedload(SingleNeuronSynaptome.created_by),
        joinedload(SingleNeuronSynaptome.updated_by),
        joinedload(SingleNeuronSynaptome.brain_region),
        selectinload(SingleNeuronSynaptome.contributions).joinedload(Contribution.agent),
        selectinload(SingleNeuronSynaptome.contributions).joinedload(Contribution.role),
        selectinload(SingleNeuronSynaptome.assets),
        raiseload("*"),
    )


def read_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    expand: ExpandDep = frozenset(),
) -> SingleNeuronSynaptomeRead:
    return router_read_one(
        db=db,
        id_=id_,
        db_model_class=SingleNeuronSynaptome,
        user_context=user_context,
        response_schema_class=SingleNeuronSynaptomeRead,
        apply_operations=_load,
        expand=expand,
    )


def admin_read_one(
    db: SessionDep,
    id_: uuid.UUID,
    expand: ExpandDep = frozenset(),
) -> SingleNeuronSynaptomeRead:
    return router_read_one(
        db=db,
        id_=id_,
        db_model_class=SingleNeuronSynaptome,
        user_context=None,
        response_schema_class=SingleNeuronSynaptomeRead,
        apply_operations=_load,
        expand=expand,
    )


def _create_one(
    *,
    db: SessionDep,
    json_model: SingleNeuronSynaptomeCreate,
    user_context: UserContext | UserContextWithProjectId,
    expand: ExpandPaths,
) -> SingleNeuronSynaptomeRead:
    return router_create_one(
        db=db,
        json_model=json_model,
        user_context=user_context,
        db_model_class=SingleNeuronSynaptome,
        response_schema_class=SingleNeuronSynaptomeRead,
        apply_operations=_load,
        expand=expand,
    )


def create_one(
    db: SessionDep,
    json_model: SingleNeuronSynaptomeCreate,
    user_context: UserContextWithProjectIdDep,
    expand: ExpandDep = frozenset(),
) -> SingleNeuronSynaptomeRead:
    return _create_one(db=db, json_model=json_model, user_context=user_context, expand=expand)


def admin_create_one(
    db: SessionDep,
    json_model: AdminCreateDep[SingleNeuronSynaptomeAdminCreate],
    user_context: AdminContextDep,
    expand: ExpandDep = frozenset(),
) -> SingleNeuronSynaptomeRead:
    return _create_one(db=db, json_model=json_model, user_context=user_context, expand=expand)


def update_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: SingleNeuronSynaptomeUserUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> SingleNeuronSynaptomeRead:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=SingleNeuronSynaptome,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=SingleNeuronSynaptomeRead,
        apply_operations=_load,
        check_authorized_project=True,
        expand=expand,
    )


def admin_update_one(
    user_context: AdminContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: SingleNeuronSynaptomeAdminUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> SingleNeuronSynaptomeRead:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=SingleNeuronSynaptome,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=SingleNeuronSynaptomeRead,
        apply_operations=_load,
        check_authorized_project=False,
        expand=expand,
    )


def _read_many(
    *,
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[SingleNeuronSynaptomeFilter],
    with_search: SearchDep,
    in_brain_region: InBrainRegionDep,
    facets: FacetsDep,
    expand: ExpandPaths,
    check_authorized_project: bool,
) -> ListResponse[SingleNeuronSynaptomeRead]:
    facet_keys = [
        "brain_region",
        "created_by",
        "updated_by",
        "contribution",
        "me_model",
        "me_model.etype",  # match NestedMEModelFilter.etype for filtering by me_model__etype__*
        "me_model.mtype",  # match NestedMEModelFilter.mtype for filtering by me_model__mtype__*
    ]
    filter_keys = [
        *facet_keys,
        "me_model.species",
    ]
    name_to_facet_query_params, join_specs, aliases = query_params_factory(
        db_model_class=SingleNeuronSynaptome,
        facet_keys=facet_keys,
        filter_keys=filter_keys,
    )
    return router_read_many(
        db=db,
        filter_model=filter_model,
        db_model_class=SingleNeuronSynaptome,
        with_search=with_search,
        with_in_brain_region=in_brain_region,
        facets=facets,
        name_to_facet_query_params=name_to_facet_query_params,
        apply_filter_query_operations=None,
        apply_data_query_operations=_load,
        aliases=aliases,
        pagination_request=pagination_request,
        response_schema_class=SingleNeuronSynaptomeRead,
        authorized_project_id=user_context.project_id,
        join_specs=join_specs,
        check_authorized_project=check_authorized_project,
        expand=expand,
    )


def read_many(
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[SingleNeuronSynaptomeFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[SingleNeuronSynaptomeRead]:
    return _read_many(
        user_context=user_context,
        db=db,
        pagination_request=pagination_request,
        filter_model=filter_model,
        with_search=with_search,
        facets=facets,
        in_brain_region=in_brain_region,
        expand=expand,
        check_authorized_project=True,
    )


def admin_read_many(
    user_context: AdminContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[SingleNeuronSynaptomeFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[SingleNeuronSynaptomeRead]:
    return _read_many(
        user_context=user_context,
        db=db,
        pagination_request=pagination_request,
        filter_model=filter_model,
        with_search=with_search,
        facets=facets,
        in_brain_region=in_brain_region,
        expand=expand,
        check_authorized_project=False,
    )


def delete_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
) -> DeleteResponse:
    return router_user_delete_one(
        id_=id_,
        db=db,
        db_model_class=SingleNeuronSynaptome,
        user_context=user_context,
    )
