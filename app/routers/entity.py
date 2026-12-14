"""Entity router."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.db.utils import EntityTypeWithBrainRegion
from app.dependencies.auth import UserContextDep
from app.dependencies.common import InBrainRegionDep
from app.dependencies.db import SessionDep
from app.schemas.entity import EntityCountRead, EntityRead
from app.schemas.entity_delete import DeletePlanRead, DeleteWithDependentsResponse
from app.service import (
    entity as entity_service,
    entity_delete as entity_delete_service,
    workflow_run as workflow_run_service,
)

router = APIRouter(
    prefix="/entity",
    tags=["entity"],
)


@router.get("/counts")
def count_entities_by_type(
    user_context: UserContextDep,
    db: SessionDep,
    types: Annotated[
        list[EntityTypeWithBrainRegion], Query(min_length=1, description="Entity types with count")
    ],
    in_brain_region: InBrainRegionDep,
) -> EntityCountRead:
    """Count entities by their types.

    Returns the count of entities for each requested entity type that the user has access to.
    """
    return entity_service.count_entities_by_type(
        user_context=user_context,
        db=db,
        entity_types=types,
        in_brain_region=in_brain_region,
    )


router.get("/workflow-run", summary="List the workflow runs")(workflow_run_service.read_many)


@router.get("/{id_}")
def read_one(
    id_: UUID,
    user_context: UserContextDep,
    db: SessionDep,
) -> EntityRead:
    return entity_service.read_one(id_, db, user_context)


@router.get("/{id_}/delete-plan")
def read_delete_plan(
    id_: UUID,
    user_context: UserContextDep,
    db: SessionDep,
) -> DeletePlanRead:
    """Return what deleting the entity with its dependents would delete, and what prevents it.

    Pass the returned `fingerprint` to `DELETE /entity/{id}` to delete the same set.
    """
    return entity_delete_service.read_delete_plan(db, user_context, id_)


@router.delete("/{id_}")
def delete_one_with_dependents(
    id_: UUID,
    user_context: UserContextDep,
    db: SessionDep,
    fingerprint: Annotated[
        str,
        Query(
            min_length=64,
            max_length=64,
            description="The fingerprint of the plan returned by `GET /entity/{id}/delete-plan`",
        ),
    ],
) -> DeleteWithDependentsResponse:
    """Delete the entity with its dependents, in one transaction.

    The plan is computed again: the request fails with 409 when it differs from the fingerprint
    (`ENTITY_DELETE_PLAN_CHANGED`, with the new plan) or when anything prevents the delete
    (`ENTITY_DELETE_BLOCKED`, with the blockers). Nothing is deleted in either case.
    """
    return entity_delete_service.delete_with_dependents(db, user_context, id_, fingerprint)
