import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Session, joinedload, raiseload, selectinload

import app.queries.entity
from app.db.auth import constrain_to_readable_entities_by_project
from app.db.model import Contribution, Entity
from app.db.types import EntityType
from app.db.utils import (
    ENTITY_TYPE_TO_CLASS,
    EntityTypeWithBrainRegion,
)
from app.dependencies.common import InBrainRegionDep
from app.filters.brain_region import get_family_query
from app.queries.common import router_read_one
from app.repository.group import RepositoryGroup
from app.schemas.auth import UserContext, UserContextWithProjectId
from app.schemas.entity import EntityCountRead, EntityRead


def _load(query: sa.Select) -> sa.Select:
    return query.options(
        joinedload(Entity.created_by, innerjoin=True),
        joinedload(Entity.updated_by, innerjoin=True),
        selectinload(Entity.assets).raiseload("*"),
        selectinload(Entity.contributions).options(
            joinedload(Contribution.agent),
            joinedload(Contribution.role),
            raiseload("*"),
        ),
        raiseload("*"),
    )


def get_readable_entity(
    repos: RepositoryGroup,
    *,
    user_context: UserContext,
    entity_type: EntityType,
    entity_id: uuid.UUID,
) -> Entity:
    db_model_class = ENTITY_TYPE_TO_CLASS[entity_type]
    return app.queries.entity.get_readable_entity(
        db=repos.db,
        db_model_class=db_model_class,
        entity_id=entity_id,
        project_id=user_context.project_id,
    )


def get_writable_entity(
    repos: RepositoryGroup,
    *,
    user_context: UserContextWithProjectId,
    entity_type: EntityType,
    entity_id: uuid.UUID,
    for_update: bool = False,
) -> Entity:
    db_model_class = ENTITY_TYPE_TO_CLASS[entity_type]
    return app.queries.entity.get_writable_entity(
        db=repos.db,
        db_model_class=db_model_class,
        entity_id=entity_id,
        project_id=user_context.project_id,
        for_update=for_update,
    )


def get_writable_entity_by_context(
    repos: RepositoryGroup,
    *,
    user_context: UserContext,
    entity_type: EntityType,
    entity_id: uuid.UUID,
    for_update: bool = False,
) -> Entity:
    db_model_class = ENTITY_TYPE_TO_CLASS[entity_type]
    return app.queries.entity.get_writable_entity_by_context(
        db=repos.db,
        db_model_class=db_model_class,
        entity_id=entity_id,
        user_context=user_context,
        for_update=for_update,
    )


def count_entities_by_type(
    *,
    user_context: UserContext,
    db: Session,
    entity_types: list[EntityTypeWithBrainRegion],
    in_brain_region: InBrainRegionDep,
) -> EntityCountRead:
    """Count entities by their types.

    Returns:
        Dictionary with entity type as key and count as value
    """
    if (
        in_brain_region
        and in_brain_region.within_brain_region_brain_region_id
        and in_brain_region.within_brain_region_direction
    ):
        filter_conditions = []

        brain_region_cte = get_family_query(
            brain_region_id=in_brain_region.within_brain_region_brain_region_id,
            direction=in_brain_region.within_brain_region_direction,
        )

        for et in entity_types:
            entity_class = ENTITY_TYPE_TO_CLASS[EntityType(et.value)]
            q = sa.select(
                sa.literal(et.value).label("type"),
                sa.func.count(entity_class.id).label("count"),
            )
            q = constrain_to_readable_entities_by_project(
                query=q, project_id=user_context.project_id, db_model_class=entity_class
            )
            q = q.join(brain_region_cte, entity_class.brain_region_id == brain_region_cte.c.id)  # type: ignore[reportAttributeAccessIssue]

            filter_conditions.append(q)

        union_q = sa.union_all(*filter_conditions)
        rows = db.execute(union_q).all()
        data = {row.type: row.count for row in rows}
        results = EntityCountRead.model_validate(data)

    else:
        query = sa.select(
            Entity.type.label("type"), sa.func.count(Entity.id).label("count")
        ).select_from(Entity)
        query = constrain_to_readable_entities_by_project(
            query=query, project_id=user_context.project_id, db_model_class=Entity
        )
        query = query.where(Entity.type.in_(entity_types))
        query = query.group_by(Entity.type)

        rows = db.execute(query).all()
        data = {row.type: row.count for row in rows}
        results = EntityCountRead.model_validate(data)

    return results


def read_one(
    id_: uuid.UUID,
    db: Session,
    user_context: UserContext,
) -> EntityRead:
    """Return an entity readable by the user, across all their projects.

    Unlike the typed endpoints, this endpoint ignores the project headers: an entity is
    readable if it's public or belongs to any of the user's projects.
    """
    project_ids = user_context.user_project_ids

    def apply_operations(query: sa.Select) -> sa.Select:
        query = query.where(
            sa.or_(
                Entity.authorized_public.is_(True),
                Entity.authorized_project_id.in_(project_ids),
            )
        )
        return _load(query)

    # user_context=None disables the header-scoped authorization of router_read_one, which is
    # applied above instead. Don't pass `expand` until its authorization context supports this
    # all-projects scope: with user_context=None the expanded entities wouldn't be filtered.
    return router_read_one(
        id_=id_,
        db=db,
        db_model_class=Entity,
        user_context=None,
        response_schema_class=EntityRead,
        apply_operations=apply_operations,
    )
