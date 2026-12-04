import uuid

import sqlalchemy as sa
from sqlalchemy.orm import joinedload, raiseload

from app.db.model import Person
from app.dependencies.auth import AdminContextDep, UserContextDep
from app.dependencies.common import PaginationQuery
from app.dependencies.db import SessionDep
from app.dependencies.filter import FilterDep
from app.filters.person import PersonFilter
from app.queries.common import (
    router_admin_delete_one,
    router_create_one,
    router_read_many,
    router_read_one,
    router_update_one,
)
from app.queries.factory import query_params_factory
from app.queries.utils import create_missing_person
from app.schemas.agent import PersonAdminUpdate, PersonCreate, PersonRead
from app.schemas.routers import DeleteResponse
from app.schemas.types import ListResponse


def _load(query: sa.Select):
    return query.options(
        joinedload(Person.created_by, innerjoin=True),
        joinedload(Person.updated_by, innerjoin=True),
        raiseload("*"),
    )


def read_many(
    *,
    db: SessionDep,
    pagination_request: PaginationQuery,
    person_filter: FilterDep[PersonFilter],
) -> ListResponse[PersonRead]:

    filter_keys = [
        "created_by",
        "updated_by",
    ]

    _, join_specs, aliases = query_params_factory(
        db_model_class=Person,
        filter_keys=filter_keys,
        facet_keys=[],
    )

    return router_read_many(
        db=db,
        db_model_class=Person,
        authorized_project_id=None,
        with_search=None,
        with_in_brain_region=None,
        facets=None,
        aliases=aliases,  # Use the main alias for sorting
        apply_filter_query_operations=None,
        apply_data_query_operations=_load,
        pagination_request=pagination_request,
        response_schema_class=PersonRead,
        name_to_facet_query_params=None,
        filter_model=person_filter,
        join_specs=join_specs,
    )


admin_read_many = read_many


def read_one(id_: uuid.UUID, db: SessionDep) -> PersonRead:
    return router_read_one(
        id_=id_,
        db=db,
        db_model_class=Person,
        user_context=None,
        response_schema_class=PersonRead,
        apply_operations=_load,
    )


def admin_read_one(db: SessionDep, id_: uuid.UUID) -> PersonRead:
    return router_read_one(
        id_=id_,
        db=db,
        db_model_class=Person,
        user_context=None,
        response_schema_class=PersonRead,
        apply_operations=_load,
    )


def create_one(person: PersonCreate, db: SessionDep, user_context: UserContextDep) -> PersonRead:
    return router_create_one(
        db=db,
        db_model_class=Person,
        json_model=person,
        response_schema_class=PersonRead,
        user_context=user_context,
        apply_operations=_load,
    )


def get_or_create_own(db: SessionDep, user_context: UserContextDep) -> PersonRead:
    """Return the Person linked to the authenticated user, and create it if missing."""
    query = _load(sa.select(Person).where(Person.sub_id == user_context.profile.subject))
    if not (person := db.execute(query).unique().scalar_one_or_none()):
        create_missing_person(db, user_context.profile)
        person = db.execute(query).unique().scalar_one()
    return PersonRead.model_validate(person)


def admin_create_one(
    person: PersonCreate, db: SessionDep, user_context: AdminContextDep
) -> PersonRead:
    return create_one(person=person, db=db, user_context=user_context)


def update_one(
    db: SessionDep,
    user_context: AdminContextDep,
    id_: uuid.UUID,
    json_model: PersonAdminUpdate,  # pyright: ignore [reportInvalidTypeForm]
) -> PersonRead:
    return router_update_one(
        id_=id_,
        db=db,
        db_model_class=Person,
        user_context=user_context,
        json_model=json_model,
        response_schema_class=PersonRead,
        apply_operations=_load,
        check_authorized_project=False,
    )


admin_update_one = update_one


def delete_one(
    db: SessionDep,
    id_: uuid.UUID,
    user_context: AdminContextDep,  # ruff:ignore[unused-function-argument]
) -> DeleteResponse:
    return router_admin_delete_one(
        id_=id_,
        db=db,
        db_model_class=Person,
    )
