import uuid
from typing import Annotated

from sqlalchemy.orm import (
    joinedload,
    raiseload,
    selectinload,
)
from sqlalchemy.sql.selectable import Select

from app.db.model import (
    CellMorphology,
    Contribution,
    EModel,
    MEModel,
    MEModelCalibrationResult,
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
from app.filters.memodel import MEModelFilter
from app.queries.common import (
    router_create_one,
    router_read_many,
    router_read_one,
    router_update_one,
    router_user_delete_one,
)
from app.queries.factory import query_params_factory
from app.schemas.auth import UserContext, UserContextWithProjectId
from app.schemas.me_model import (
    MEModelAdminCreate,
    MEModelAdminUpdate,
    MEModelCreate,
    MEModelRead,
    MEModelUserUpdate,
)
from app.schemas.routers import DeleteResponse
from app.schemas.types import ListResponse

ExpandDep = Annotated[ExpandPaths, expand_query(MEModelRead, MEModel)]


def _load(select: Select):
    return select.options(
        joinedload(MEModel.species),
        joinedload(MEModel.strain),
        joinedload(MEModel.emodel).options(
            joinedload(EModel.species),
            joinedload(EModel.strain),
            joinedload(EModel.exemplar_morphology).selectinload(
                CellMorphology.cell_morphology_protocol
            ),
            joinedload(EModel.brain_region),
            selectinload(EModel.contributions).joinedload(Contribution.agent),
            selectinload(EModel.contributions).joinedload(Contribution.role),
            joinedload(EModel.mtypes),
            joinedload(EModel.etypes),
            joinedload(EModel.created_by),
            joinedload(EModel.updated_by),
            selectinload(EModel.assets),
            selectinload(EModel.validation_results).load_only(ValidationResult.passed),
        ),
        joinedload(MEModel.morphology).options(
            joinedload(CellMorphology.brain_region),
            selectinload(CellMorphology.cell_morphology_protocol),
            selectinload(CellMorphology.contributions).selectinload(Contribution.agent),
            selectinload(CellMorphology.contributions).selectinload(Contribution.role),
            joinedload(CellMorphology.mtypes),
            joinedload(CellMorphology.license),
            joinedload(CellMorphology.subject).joinedload(Subject.species),
            joinedload(CellMorphology.subject).joinedload(Subject.strain),
            joinedload(CellMorphology.created_by),
            joinedload(CellMorphology.updated_by),
            selectinload(CellMorphology.assets),
        ),
        joinedload(MEModel.brain_region),
        selectinload(MEModel.contributions).joinedload(Contribution.agent),
        selectinload(MEModel.contributions).joinedload(Contribution.role),
        joinedload(MEModel.mtypes),
        joinedload(MEModel.etypes),
        joinedload(MEModel.created_by),
        joinedload(MEModel.updated_by),
        joinedload(MEModel.calibration_result).options(
            joinedload(MEModelCalibrationResult.created_by),
            joinedload(MEModelCalibrationResult.updated_by),
        ),
        selectinload(MEModel.validation_results).load_only(ValidationResult.passed),
        raiseload("*"),
    )


def read_one(
    db: SessionDep,
    id_: uuid.UUID,
    user_context: UserContextDep,
    expand: ExpandDep = frozenset(),
) -> MEModelRead:
    return router_read_one(
        id_=id_,
        db=db,
        db_model_class=MEModel,
        user_context=user_context,
        response_schema_class=MEModelRead,
        apply_operations=_load,
        expand=expand,
    )


def admin_read_one(db: SessionDep, id_: uuid.UUID, expand: ExpandDep = frozenset()) -> MEModelRead:
    return router_read_one(
        id_=id_,
        db=db,
        db_model_class=MEModel,
        user_context=None,
        response_schema_class=MEModelRead,
        apply_operations=_load,
        expand=expand,
    )


def _create_one(
    *,
    user_context: UserContext | UserContextWithProjectId,
    memodel: MEModelCreate,
    db: SessionDep,
    expand: ExpandPaths,
) -> MEModelRead:
    return router_create_one(
        db=db,
        db_model_class=MEModel,
        user_context=user_context,
        response_schema_class=MEModelRead,
        json_model=memodel,
        apply_operations=_load,
        expand=expand,
    )


def create_one(
    user_context: UserContextWithProjectIdDep,
    memodel: MEModelCreate,
    db: SessionDep,
    expand: ExpandDep = frozenset(),
) -> MEModelRead:
    return _create_one(user_context=user_context, memodel=memodel, db=db, expand=expand)


def admin_create_one(
    user_context: AdminContextDep,
    memodel: AdminCreateDep[MEModelAdminCreate],
    db: SessionDep,
    expand: ExpandDep = frozenset(),
) -> MEModelRead:
    return _create_one(user_context=user_context, memodel=memodel, db=db, expand=expand)


def update_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: MEModelUserUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> MEModelRead:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=MEModel,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=MEModelRead,
        apply_operations=_load,
        check_authorized_project=True,
        expand=expand,
    )


def admin_update_one(
    user_context: AdminContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: MEModelAdminUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> MEModelRead:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=MEModel,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=MEModelRead,
        apply_operations=_load,
        check_authorized_project=False,
        expand=expand,
    )


def _read_many(
    *,
    db: SessionDep,
    user_context: UserContextDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[MEModelFilter],
    search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandPaths,
    check_authorized_project: bool,
) -> ListResponse[MEModelRead]:

    facet_keys = [
        "brain_region",
        "species",
        "morphology",
        "emodel",
        "created_by",
        "updated_by",
        "contribution",
        "mtype",
        "etype",
        "strain",
    ]
    filter_keys = [*facet_keys, "morphology.generated_derivation"]
    name_to_facet_query_params, join_specs, aliases = query_params_factory(
        db_model_class=MEModel,
        facet_keys=facet_keys,
        filter_keys=filter_keys,
    )
    return router_read_many(
        db=db,
        db_model_class=MEModel,
        authorized_project_id=user_context.project_id,
        with_search=search,
        with_in_brain_region=in_brain_region,
        facets=facets,
        aliases=aliases,
        apply_filter_query_operations=None,
        apply_data_query_operations=_load,
        pagination_request=pagination_request,
        response_schema_class=MEModelRead,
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
    filter_model: FilterDep[MEModelFilter],
    search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[MEModelRead]:
    return _read_many(
        user_context=user_context,
        db=db,
        pagination_request=pagination_request,
        filter_model=filter_model,
        search=search,
        facets=facets,
        in_brain_region=in_brain_region,
        expand=expand,
        check_authorized_project=True,
    )


def admin_read_many(
    user_context: AdminContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[MEModelFilter],
    search: SearchDep,
    facets: FacetsDep,
    in_brain_region: InBrainRegionDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[MEModelRead]:
    return _read_many(
        user_context=user_context,
        db=db,
        pagination_request=pagination_request,
        filter_model=filter_model,
        search=search,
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
        db_model_class=MEModel,
        user_context=user_context,
    )
