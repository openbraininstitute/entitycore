import uuid
from http import HTTPStatus
from typing import Annotated

import sqlalchemy as sa
from sqlalchemy.orm import joinedload, raiseload, selectinload

from app.db.auth import constrain_to_readable_entities_by_project
from app.db.model import Contribution, Entity, Subject, ValidationResult
from app.db.utils import VALIDATABLE_ENTITY_TYPES
from app.dependencies.admin_create import AdminCreateDep
from app.dependencies.auth import (
    AdminContextDep,
    UserContextDep,
    UserContextWithProjectIdDep,
)
from app.dependencies.common import (
    ExpandPaths,
    FacetsDep,
    PaginationQuery,
    SearchDep,
    expand_query,
)
from app.dependencies.db import SessionDep
from app.dependencies.filter import FilterDep
from app.errors import ApiError, ApiErrorCode
from app.filters.validation_result import ValidationResultFilter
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
from app.schemas.types import ListResponse
from app.schemas.validation import (
    ValidationResultAdminCreate,
    ValidationResultAdminUpdate,
    ValidationResultCreate,
    ValidationResultRead,
    ValidationResultUserUpdate,
)

ExpandDep = Annotated[ExpandPaths, expand_query(ValidationResultRead, ValidationResult)]


def _check_validated_entity_type(
    db: SessionDep,
    validated_entity_id: uuid.UUID | None,
    *,
    project_id: uuid.UUID | None,
    check_authorized_project: bool,
) -> None:
    """Raise an error if the validated entity cannot be referenced by validation results.

    Entities that don't exist, or that the user cannot read, are ignored here, so that they are
    reported by the foreign key and authorization checks done when writing.
    """
    if validated_entity_id is None:
        return
    query = sa.select(Entity.type).where(Entity.id == validated_entity_id)
    if check_authorized_project:
        query = constrain_to_readable_entities_by_project(query=query, project_id=project_id)
    entity_type = db.execute(query).scalar_one_or_none()
    if entity_type is not None and entity_type not in VALIDATABLE_ENTITY_TYPES:
        allowed = ", ".join(VALIDATABLE_ENTITY_TYPES)
        raise ApiError(
            message=f"Validation results cannot reference {entity_type}, only: {allowed}",
            error_code=ApiErrorCode.INVALID_REQUEST,
            http_status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        )


def _load(query: sa.Select):
    return query.options(
        joinedload(Subject.species),
        joinedload(ValidationResult.created_by),
        joinedload(ValidationResult.updated_by),
        selectinload(ValidationResult.assets),
        selectinload(ValidationResult.contributions).options(
            selectinload(Contribution.agent),
            selectinload(Contribution.role),
        ),
        raiseload("*"),
    )


def read_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    expand: ExpandDep = frozenset(),
) -> ValidationResultRead:
    return router_read_one(
        db=db,
        id_=id_,
        db_model_class=ValidationResult,
        user_context=user_context,
        response_schema_class=ValidationResultRead,
        apply_operations=_load,
        expand=expand,
    )


def admin_read_one(
    db: SessionDep,
    id_: uuid.UUID,
    expand: ExpandDep = frozenset(),
) -> ValidationResultRead:
    return router_read_one(
        db=db,
        id_=id_,
        db_model_class=ValidationResult,
        user_context=None,
        response_schema_class=ValidationResultRead,
        apply_operations=_load,
        expand=expand,
    )


def _create_one(
    *,
    user_context: UserContext | UserContextWithProjectId,
    json_model: ValidationResultCreate,
    db: SessionDep,
    expand: ExpandPaths,
    check_authorized_project: bool,
) -> ValidationResultRead:
    _check_validated_entity_type(
        db,
        json_model.validated_entity_id,
        project_id=user_context.project_id,
        check_authorized_project=check_authorized_project,
    )
    return router_create_one(
        db=db,
        user_context=user_context,
        db_model_class=ValidationResult,
        json_model=json_model,
        response_schema_class=ValidationResultRead,
        apply_operations=_load,
        expand=expand,
    )


def create_one(
    user_context: UserContextWithProjectIdDep,
    json_model: ValidationResultCreate,
    db: SessionDep,
    expand: ExpandDep = frozenset(),
) -> ValidationResultRead:
    return _create_one(
        user_context=user_context,
        json_model=json_model,
        db=db,
        expand=expand,
        check_authorized_project=True,
    )


def admin_create_one(
    user_context: AdminContextDep,
    json_model: AdminCreateDep[ValidationResultAdminCreate],
    db: SessionDep,
    expand: ExpandDep = frozenset(),
) -> ValidationResultRead:
    return _create_one(
        user_context=user_context,
        json_model=json_model,
        db=db,
        expand=expand,
        check_authorized_project=False,
    )


def update_one(
    user_context: UserContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: ValidationResultUserUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> ValidationResultRead:
    _check_validated_entity_type(
        db,
        json_model.validated_entity_id,
        project_id=user_context.project_id,
        check_authorized_project=True,
    )
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=ValidationResult,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=ValidationResultRead,
        apply_operations=_load,
        check_authorized_project=True,
        expand=expand,
    )


def admin_update_one(
    user_context: AdminContextDep,
    db: SessionDep,
    id_: uuid.UUID,
    json_model: ValidationResultAdminUpdate,  # pyright: ignore [reportInvalidTypeForm]
    expand: ExpandDep = frozenset(),
) -> ValidationResultRead:
    _check_validated_entity_type(
        db,
        json_model.validated_entity_id,
        project_id=user_context.project_id,
        check_authorized_project=False,
    )
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=ValidationResult,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=ValidationResultRead,
        apply_operations=_load,
        check_authorized_project=False,
        expand=expand,
    )


def _read_many(
    *,
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[ValidationResultFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    expand: ExpandPaths,
    check_authorized_project: bool,
) -> ListResponse[ValidationResultRead]:
    filter_keys = [
        "created_by",
        "updated_by",
    ]
    name_to_facet_query_params, join_specs, aliases = query_params_factory(
        db_model_class=ValidationResult,
        facet_keys=[],
        filter_keys=filter_keys,
    )
    return router_read_many(
        db=db,
        filter_model=filter_model,
        db_model_class=ValidationResult,
        with_search=with_search,
        with_in_brain_region=None,
        facets=facets,
        name_to_facet_query_params=name_to_facet_query_params,
        apply_filter_query_operations=None,
        apply_data_query_operations=_load,
        aliases=aliases,
        pagination_request=pagination_request,
        response_schema_class=ValidationResultRead,
        authorized_project_id=user_context.project_id,
        join_specs=join_specs,
        check_authorized_project=check_authorized_project,
        expand=expand,
    )


def read_many(
    user_context: UserContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[ValidationResultFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[ValidationResultRead]:
    return _read_many(
        user_context=user_context,
        db=db,
        pagination_request=pagination_request,
        filter_model=filter_model,
        with_search=with_search,
        facets=facets,
        expand=expand,
        check_authorized_project=True,
    )


def admin_read_many(
    user_context: AdminContextDep,
    db: SessionDep,
    pagination_request: PaginationQuery,
    filter_model: FilterDep[ValidationResultFilter],
    with_search: SearchDep,
    facets: FacetsDep,
    expand: ExpandDep = frozenset(),
) -> ListResponse[ValidationResultRead]:
    return _read_many(
        user_context=user_context,
        db=db,
        pagination_request=pagination_request,
        filter_model=filter_model,
        with_search=with_search,
        facets=facets,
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
        db_model_class=ValidationResult,
        user_context=user_context,
    )
