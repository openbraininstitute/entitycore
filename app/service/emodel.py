import uuid
from typing import Annotated

import sqlalchemy as sa
from sqlalchemy.orm import joinedload, raiseload, selectinload

from app.db.model import (
    CellMorphology,
    Contribution,
    EModel,
    IonChannelModel,
    Subject,
    ValidationResult,
)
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
from app.filters.emodel import EModelFilter
from app.queries.common import (
    router_create_one,
    router_read_many,
    router_read_one,
    router_update_one,
    router_user_delete_one,
)
from app.queries.factory import query_params_factory
from app.schemas.auth import UserContext, UserContextWithProjectId
from app.schemas.emodel import (
    EModelAdminCreate,
    EModelAdminUpdate,
    EModelCreate,
    EModelReadExpanded,
    EModelUserUpdate,
)
from app.schemas.routers import DeleteResponse
from app.schemas.types import ListResponse

ExpandDep = Annotated[ExpandPaths, expand_query(EModelReadExpanded, EModel)]


def _load(select: sa.Select[EModel]):
    return select.options(
        joinedload(EModel.species),
        joinedload(EModel.strain),
        joinedload(EModel.exemplar_morphology).selectinload(
            CellMorphology.cell_morphology_protocol
        ),
        joinedload(EModel.brain_region),
        selectinload(EModel.assets),
        selectinload(EModel.contributions).joinedload(Contribution.agent),
        selectinload(EModel.contributions).joinedload(Contribution.role),
        joinedload(EModel.mtypes),
        joinedload(EModel.etypes),
        selectinload(EModel.ion_channel_models).options(
            joinedload(IonChannelModel.subject).options(
                selectinload(Subject.species),
                selectinload(Subject.strain),
            ),
            joinedload(IonChannelModel.brain_region),
            selectinload(IonChannelModel.assets),
        ),
        joinedload(EModel.created_by),
        joinedload(EModel.updated_by),
        selectinload(EModel.validation_results).load_only(ValidationResult.passed),
        raiseload("*"),
    )


def read_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    expand: ExpandDep = frozenset(),
) -> EModelReadExpanded:
    return router_read_one(
        id_=id_,
        db=db,
        db_model_class=EModel,
        user_context=user_context,
        response_schema_class=EModelReadExpanded,
        apply_operations=_load,
        expand=expand,
    )


def admin_read_one(
    db: SessionDep,
    id_: uuid.UUID,
    expand: ExpandDep = frozenset(),
) -> EModelReadExpanded:
    return router_read_one(
        db=db,
        id_=id_,
        db_model_class=EModel,
        user_context=None,
        response_schema_class=EModelReadExpanded,
        apply_operations=_load,
        expand=expand,
    )


def _create_one(
    *,
    user_context: UserContext | UserContextWithProjectId,
    db: SessionDep,
    emodel: EModelCreate,
    expand: ExpandPaths,
) -> EModelReadExpanded:
    return router_create_one(
        db=db,
        user_context=user_context,
        db_model_class=EModel,
        json_model=emodel,
        response_schema_class=EModelReadExpanded,
        apply_operations=_load,
        expand=expand,
    )


def create_one(
    user_context: UserContextWithProjectIdDep,
    db: SessionDep,
    emodel: EModelCreate,
    expand: ExpandDep = frozenset(),
) -> EModelReadExpanded:
    return _create_one(user_context=user_context, db=db, emodel=emodel, expand=expand)


def admin_create_one(
    user_context: AdminContextDep,
    db: SessionDep,
    emodel: AdminCreateDep[EModelAdminCreate],
    expand: ExpandDep = frozenset(),
) -> EModelReadExpanded:
    return _create_one(user_context=user_context, db=db, emodel=emodel, expand=expand)


def update_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: EModelUserUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> EModelReadExpanded:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=EModel,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=EModelReadExpanded,
        apply_operations=_load,
        check_authorized_project=True,
        expand=expand,
    )


def admin_update_one(
    user_context: AdminContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: EModelAdminUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> EModelReadExpanded:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=EModel,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=EModelReadExpanded,
        apply_operations=_load,
        check_authorized_project=False,
        expand=expand,
    )


def _read_many(
    *,
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[EModelFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandPaths,
    check_authorized_project: bool,
) -> ListResponse[EModelReadExpanded]:
    facet_keys = filter_keys = [
        "brain_region",
        "species",
        "exemplar_morphology",
        "created_by",
        "updated_by",
        "contribution",
        "mtype",
        "etype",
        "ion_channel_model",
    ]
    name_to_facet_query_params, join_specs, aliases = query_params_factory(
        db_model_class=EModel,
        facet_keys=facet_keys,
        filter_keys=filter_keys,
    )
    return router_read_many(
        db=db,
        db_model_class=EModel,
        authorized_project_id=user_context.project_id,
        with_search=with_search,
        with_in_brain_region=in_brain_region,
        facets=facets,
        aliases=aliases,
        apply_filter_query_operations=None,
        apply_data_query_operations=_load,
        pagination_request=pagination_request,
        response_schema_class=EModelReadExpanded,
        name_to_facet_query_params=name_to_facet_query_params,
        filter_model=filter_model,
        join_specs=join_specs,
        check_authorized_project=check_authorized_project,
        expand=expand,
    )


def read_many(
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[EModelFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[EModelReadExpanded]:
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
    filter_model: FilterDep[EModelFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[EModelReadExpanded]:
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
        db_model_class=EModel,
        user_context=user_context,
    )
