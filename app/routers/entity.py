"""Entity router."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.db.utils import EntityTypeWithBrainRegion
from app.dependencies.auth import UserContextDep
from app.dependencies.common import InBrainRegionDep
from app.dependencies.db import SessionDep
from app.schemas.entity import EntityCountRead, EntityRead
from app.service import entity as entity_service, workflow_run as workflow_run_service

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


router.get(
    "/workflow-run",
    summary="List the workflow runs",
    description=(
        "List the workflow runs readable in the project, across their types: the task config "
        "campaigns, the task configs of the workflows without campaign, and the simulation "
        "campaigns of circuits, ME-models and ion channel models. "
        "Legacy workflow entities are not listed. Use `workflow_type__in` and `scale__in` to "
        "select some types, and `with_facets` to count the rows by type and scale."
    ),
)(workflow_run_service.read_many)


@router.get("/{id_}")
def read_one(
    id_: UUID,
    user_context: UserContextDep,
    db: SessionDep,
) -> EntityRead:
    return entity_service.read_one(id_, db, user_context)
