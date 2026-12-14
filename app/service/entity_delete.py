"""Delete an entity together with what depends on it.

See `docs/design/2026-12-entity-delete-plan.md`.
"""

import hashlib
import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from http import HTTPStatus

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectin_polymorphic
from sqlalchemy.orm.exc import StaleDataError

from app.db.auth import is_public_or_in_projects
from app.db.delete_rules import (
    ENTITY_TABLES,
    EXECUTION_ACTIVITY_TYPES,
    EXECUTION_TASK_ACTIVITY_TYPES,
    DeleteRule,
    edges_by_rule,
    foreign_key_edges,
    orm_association_owners,
)
from app.db.model import (
    Activity,
    Entity,
    EntityToTaskConfig,
    Generation,
    TaskActivity,
    TaskConfig,
    Usage,
)
from app.db.types import ActivityStatus
from app.errors import ApiError, ApiErrorCode
from app.queries.utils import get_user, is_user_authorized_for_deletion
from app.schemas.auth import UserContext
from app.schemas.entity_delete import (
    DeleteBlocker,
    DeleteBlockerKind,
    DeletedItem,
    DeleteItemRole,
    DeletePlanItem,
    DeletePlanRead,
    DeleteReferrer,
    DeleteWithDependentsResponse,
)

MAX_DELETE_ITEMS = 1000

UNFINISHED_STATUSES = frozenset(
    {ActivityStatus.created, ActivityStatus.pending, ActivityStatus.running}
)

type Ids = set[uuid.UUID]


@dataclass
class _Plan:
    selected: Entity
    entities: dict[uuid.UUID, Entity]
    activities: dict[uuid.UUID, Activity]
    roles: dict[uuid.UUID, DeleteItemRole]
    blockers: list[DeleteBlocker]
    selected_allowed: bool
    fingerprint: str = ""

    def __post_init__(self) -> None:
        self.fingerprint = _fingerprint(self.entities.values(), self.activities.values())


@dataclass
class _Sweep:
    """Task configs and activities touching the set, with what they touch."""

    configs: Ids = field(default_factory=set)
    activities: Ids = field(default_factory=set)
    config_uses: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))
    config_children: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))
    config_runs: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))
    config_generator: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    activity_used: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))
    activity_generated: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))

    def touches(self, item_id: uuid.UUID) -> Ids:
        if item_id in self.configs:
            return (
                self.config_uses[item_id]
                | self.config_children[item_id]
                | self.config_runs[item_id]
            )
        return self.activity_used[item_id] | self.activity_generated[item_id]

    def uses(self, item_id: uuid.UUID) -> Ids:
        if item_id in self.configs:
            return self.config_uses[item_id]
        return self.activity_used[item_id]


def _fingerprint(entities: Iterable[Entity], activities: Iterable[Activity]) -> str:
    keys = sorted(f"{row.type}:{row.id}" for row in [*entities, *activities])
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()


def _scalars(db: Session, query: sa.Select) -> Ids:
    return set(db.execute(query).scalars())


def _pairs(db: Session, query: sa.Select) -> list[tuple[uuid.UUID, uuid.UUID]]:
    return [(row[0], row[1]) for row in db.execute(query)]


def _is_execution():
    return sa.or_(
        Activity.type.in_(EXECUTION_ACTIVITY_TYPES),
        Activity.id.in_(
            sa.select(TaskActivity.id).where(
                TaskActivity.task_activity_type.in_(EXECUTION_TASK_ACTIVITY_TYPES)
            )
        ),
    )


def _dependent_tables() -> set[str]:
    return {edge.table.name for edge in edges_by_rule(DeleteRule.owned)}


def _generating_runs(db: Session, entity: Entity) -> Ids:
    """Return the execution runs that generated the entity without using it."""
    if entity.__table__.name in _dependent_tables():  # pyright: ignore[reportAttributeAccessIssue]
        return set()
    runs = _scalars(
        db,
        sa.select(Generation.generation_activity_id)
        .join(Activity, Activity.id == Generation.generation_activity_id)
        .where(Generation.generation_entity_id == entity.id, _is_execution()),
    )
    if not runs:
        return set()
    used_directly = sa.select(Usage.usage_activity_id).where(
        Usage.usage_activity_id.in_(runs), Usage.usage_entity_id == entity.id
    )
    used_through_config = (
        sa.select(Usage.usage_activity_id)
        .join(EntityToTaskConfig, EntityToTaskConfig.task_config_id == Usage.usage_entity_id)
        .where(Usage.usage_activity_id.in_(runs), EntityToTaskConfig.entity_id == entity.id)
    )
    in_place = _scalars(db, sa.union(used_directly, used_through_config))  # pyright: ignore[reportArgumentType]
    return runs - in_place


def _owned_rows(db: Session, entities: Ids) -> Ids:
    owned: Ids = set()
    for edge in edges_by_rule(DeleteRule.owned):
        assert edge.referrer is not None  # ruff: ignore[assert]
        owned |= _scalars(db, sa.select(edge.referrer).where(edge.column.in_(entities)))
    return owned


def _add_config_edges(db: Session, sweep: _Sweep, configs: Ids) -> tuple[Ids, Ids]:
    """Record what the configs touch; return their child configs and the activities using them."""
    children: Ids = set()
    runs: Ids = set()
    for config_id, input_id in _pairs(
        db,
        sa.select(EntityToTaskConfig.task_config_id, EntityToTaskConfig.entity_id).where(
            EntityToTaskConfig.task_config_id.in_(configs)
        ),
    ):
        sweep.config_uses[config_id].add(input_id)
    for config_id, generator_id in _pairs(
        db,
        sa.select(TaskConfig.id, TaskConfig.task_config_generator_id).where(
            TaskConfig.id.in_(configs), TaskConfig.task_config_generator_id.is_not(None)
        ),
    ):
        sweep.config_uses[config_id].add(generator_id)
        sweep.config_generator[config_id] = generator_id
    for child_id, config_id in _pairs(
        db,
        sa.select(TaskConfig.id, TaskConfig.task_config_generator_id).where(
            TaskConfig.task_config_generator_id.in_(configs)
        ),
    ):
        sweep.config_children[config_id].add(child_id)
        children.add(child_id)
    for activity_id, config_id in _pairs(
        db,
        sa.select(Usage.usage_activity_id, Usage.usage_entity_id).where(
            Usage.usage_entity_id.in_(configs)
        ),
    ):
        sweep.config_runs[config_id].add(activity_id)
        runs.add(activity_id)
    return children, runs


def _add_activity_edges(db: Session, sweep: _Sweep, activities: Ids) -> Ids:
    """Record what the activities used and generated; return the configs they generated.

    The generated configs cover the child configs without `task_config_generator_id`, linked to
    their campaign only through the config generation activity.
    """
    for activity_id, entity_id in _pairs(
        db,
        sa.select(Usage.usage_activity_id, Usage.usage_entity_id).where(
            Usage.usage_activity_id.in_(activities)
        ),
    ):
        sweep.activity_used[activity_id].add(entity_id)
    generated: Ids = set()
    for activity_id, entity_id in _pairs(
        db,
        sa.select(Generation.generation_activity_id, Generation.generation_entity_id).where(
            Generation.generation_activity_id.in_(activities)
        ),
    ):
        sweep.activity_generated[activity_id].add(entity_id)
        generated.add(entity_id)
    if not generated:
        return set()
    return _scalars(db, sa.select(TaskConfig.id).where(TaskConfig.id.in_(generated)))


def _load_sweep(db: Session, entities: Ids, activities: Ids) -> _Sweep:
    """Collect the task configs and activities touching the set, and what they touch."""
    sweep = _Sweep()
    in_set = entities | activities
    new_configs = _scalars(
        db,
        sa.select(EntityToTaskConfig.task_config_id).where(
            EntityToTaskConfig.entity_id.in_(entities)
        ),
    ) | _scalars(
        db, sa.select(TaskConfig.id).where(TaskConfig.task_config_generator_id.in_(entities))
    )
    new_activities = _scalars(
        db, sa.select(Usage.usage_activity_id).where(Usage.usage_entity_id.in_(entities))
    ) | _scalars(
        db,
        sa.select(Generation.generation_activity_id).where(
            Generation.generation_entity_id.in_(entities)
        ),
    )
    new_configs -= in_set
    new_activities -= in_set
    while new_configs or new_activities:
        sweep.configs |= new_configs
        sweep.activities |= new_activities
        children, runs = (
            _add_config_edges(db, sweep, new_configs) if new_configs else (set(), set())
        )
        generated = _add_activity_edges(db, sweep, new_activities) if new_activities else set()
        new_configs = (children | generated) - sweep.configs - in_set
        new_activities = runs - sweep.activities - in_set
    return sweep


def _settle(sweep: _Sweep, in_set: Ids) -> tuple[Ids, Ids]:
    """Return the candidates that touch only the set and each other, and the dropped ones.

    It's the greatest fixed point: start with every candidate, and drop the ones touching
    anything outside the set and the remaining candidates until nothing changes.
    """
    kept = sweep.configs | sweep.activities
    changed = True
    while changed:
        changed = False
        allowed = in_set | kept
        for item_id in list(kept):
            if not sweep.touches(item_id) <= allowed:
                kept.discard(item_id)
                changed = True
    return kept, (sweep.configs | sweep.activities) - kept


def _readable(user_context: UserContext, model: type[Entity | Activity]):
    return is_public_or_in_projects(model, user_context.user_project_ids)


def _load_entities(db: Session, ids: Ids) -> dict[uuid.UUID, Entity]:
    if not ids:
        return {}
    subclasses = [
        m.class_ for m in Entity.__mapper__.self_and_descendants if m.class_ is not Entity
    ]
    query = (
        sa.select(Entity)
        .where(Entity.id.in_(ids))
        .options(selectin_polymorphic(Entity, subclasses))
    )
    return {row.id: row for row in db.execute(query).scalars()}


def _load_activities(db: Session, ids: Ids) -> dict[uuid.UUID, Activity]:
    if not ids:
        return {}
    return {
        row.id: row for row in db.execute(sa.select(Activity).where(Activity.id.in_(ids))).scalars()
    }


def _referrers(db: Session, user_context: UserContext, ids: Ids) -> dict[uuid.UUID, DeleteReferrer]:
    """Describe entities and activities outside the set, hiding the ones the user can't read."""
    referrers: dict[uuid.UUID, DeleteReferrer] = {}
    readable_entities = _scalars(
        db, sa.select(Entity.id).where(Entity.id.in_(ids), _readable(user_context, Entity))
    )
    readable_activities = _scalars(
        db, sa.select(Activity.id).where(Activity.id.in_(ids), _readable(user_context, Activity))
    )
    readable = _load_entities(db, readable_entities)
    for row_id, row_type in db.execute(sa.select(Entity.id, Entity.type).where(Entity.id.in_(ids))):
        hidden = row_id not in readable
        referrers[row_id] = DeleteReferrer(
            id=None if hidden else row_id,
            type=row_type,
            name=None if hidden else getattr(readable[row_id], "name", None),
            hidden=hidden,
        )
    for row_id, row_type in db.execute(
        sa.select(Activity.id, Activity.type).where(Activity.id.in_(ids))
    ):
        hidden = row_id not in readable_activities
        referrers[row_id] = DeleteReferrer(
            id=None if hidden else row_id, type=row_type, name=None, hidden=hidden
        )
    return referrers


def _workflow_root(sweep: _Sweep, item_id: uuid.UUID) -> uuid.UUID:
    """Return the campaign of a dropped config or activity, or the item itself."""
    if item_id in sweep.activities:
        configs = sweep.activity_used[item_id] & sweep.configs
        if not configs:
            return item_id
        item_id = min(configs)
    seen = set()
    while (generator := sweep.config_generator.get(item_id)) and item_id not in seen:
        seen.add(item_id)
        item_id = generator
    return item_id


def _blockers(
    db: Session,
    user_context: UserContext,
    *,
    entities: dict[uuid.UUID, Entity],
    activities: dict[uuid.UUID, Activity],
    sweep: _Sweep,
    dropped: Ids,
) -> tuple[list[DeleteBlocker], Ids]:
    """Return the blockers, and the items the user may not delete."""
    in_set = set(entities) | set(activities)
    found: list[tuple[DeleteBlockerKind, uuid.UUID | None, uuid.UUID | None]] = []

    workflows: dict[uuid.UUID, uuid.UUID] = {}
    for item_id in sorted(dropped):
        if used := sweep.uses(item_id) & in_set:
            workflows.setdefault(_workflow_root(sweep, item_id), min(used))
    found.extend(
        (DeleteBlockerKind.workflow_input, item_id, root) for root, item_id in workflows.items()
    )

    for edge in edges_by_rule(DeleteRule.block):
        assert edge.referrer is not None  # ruff: ignore[assert]
        targets = set(entities) if edge.target_table in ENTITY_TABLES else set(activities)
        if not targets:
            continue
        for referrer_id, target_id in _pairs(
            db, sa.select(edge.referrer, edge.column).where(edge.column.in_(targets))
        ):
            if referrer_id not in in_set:
                found.append((DeleteBlockerKind.used_by_entity, target_id, referrer_id))

    found.extend(
        (DeleteBlockerKind.running, activity.id, None)
        for activity in activities.values()
        if activity.status in UNFINISHED_STATUSES
    )

    db_user = get_user(db, user_context.profile.subject)
    denied = {
        row.id
        for row in [*entities.values(), *activities.values()]
        if not is_user_authorized_for_deletion(db, user_context, row, db_user=db_user)
    }
    found.extend((DeleteBlockerKind.not_allowed, item_id, None) for item_id in sorted(denied))

    if len(in_set) > MAX_DELETE_ITEMS:
        found.append((DeleteBlockerKind.too_many, None, None))

    referrers = _referrers(db, user_context, {r for _, _, r in found if r is not None})
    blockers = []
    seen = set()
    for kind, item_id, referrer_id in found:
        referrer = referrers.get(referrer_id) if referrer_id else None
        key = (kind, item_id, referrer_id if referrer is None or not referrer.hidden else None)
        if key in seen:
            continue
        seen.add(key)
        blockers.append(DeleteBlocker(kind=kind, item_id=item_id, referrer=referrer))
    return blockers, denied


def _too_many_plan(
    db: Session,
    user_context: UserContext,
    selected: Entity,
    entities: Ids,
    activities: Ids,
    roles: dict[uuid.UUID, DeleteItemRole],
) -> _Plan:
    """Return the plan of a set over the limit, without working out the rest of the set."""
    entity_rows = _load_entities(db, entities)
    return _Plan(
        selected=selected,
        entities=entity_rows,
        activities=_load_activities(db, activities),
        roles=roles,
        blockers=[DeleteBlocker(kind=DeleteBlockerKind.too_many, item_id=None)],
        selected_allowed=is_user_authorized_for_deletion(
            db, user_context, entity_rows[selected.id]
        ),
    )


def _plan(db: Session, user_context: UserContext, entity_id: uuid.UUID) -> _Plan:
    selected = db.execute(
        sa.select(Entity).where(Entity.id == entity_id, _readable(user_context, Entity))
    ).scalar_one_or_none()
    if selected is None:
        raise ApiError(
            message="Entity not found",
            error_code=ApiErrorCode.ENTITY_NOT_FOUND,
            http_status_code=HTTPStatus.NOT_FOUND,
        )

    roles: dict[uuid.UUID, DeleteItemRole] = {selected.id: DeleteItemRole.selected}
    entities: Ids = {selected.id}
    activities = _generating_runs(db, selected)
    roles |= dict.fromkeys(activities, DeleteItemRole.run)
    if activities:
        outputs = _scalars(
            db,
            sa.select(Generation.generation_entity_id).where(
                Generation.generation_activity_id.in_(activities)
            ),
        )
        for output_id in outputs - entities:
            roles[output_id] = DeleteItemRole.output
        entities |= outputs

    while True:
        owned = _owned_rows(db, entities) - entities
        for owned_id in owned:
            roles[owned_id] = DeleteItemRole.dependent
        entities |= owned
        sweep = _load_sweep(db, entities, activities)
        kept, dropped = _settle(sweep, entities | activities)
        kept_configs = kept & sweep.configs
        kept_activities = kept & sweep.activities
        if not owned and not kept:
            break
        for config_id in kept_configs:
            roles[config_id] = DeleteItemRole.config
        for activity_id in kept_activities:
            roles[activity_id] = DeleteItemRole.run
        entities |= kept_configs
        activities |= kept_activities
        if len(entities) + len(activities) > MAX_DELETE_ITEMS:
            return _too_many_plan(db, user_context, selected, entities, activities, roles)

    entity_rows = _load_entities(db, entities)
    activity_rows = _load_activities(db, activities)
    blockers, denied = _blockers(
        db,
        user_context,
        entities=entity_rows,
        activities=activity_rows,
        sweep=sweep,
        dropped=dropped,
    )
    return _Plan(
        selected=selected,
        entities=entity_rows,
        activities=activity_rows,
        roles=roles,
        blockers=blockers,
        selected_allowed=selected.id not in denied,
    )


def _plan_read(db: Session, user_context: UserContext, plan: _Plan) -> DeletePlanRead:
    """Return the plan as answered to the user, hiding the items they can't read."""
    readable = _scalars(
        db,
        sa.select(Entity.id).where(Entity.id.in_(plan.entities), _readable(user_context, Entity)),
    ) | _scalars(
        db,
        sa.select(Activity.id).where(
            Activity.id.in_(plan.activities), _readable(user_context, Activity)
        ),
    )
    items = [
        DeletePlanItem(
            id=row.id if row.id in readable else None,
            type=row.type,
            name=getattr(row, "name", None) if row.id in readable else None,
            role=plan.roles[row.id],
            authorized_public=row.authorized_public,
            hidden=row.id not in readable,
        )
        for row in [*plan.entities.values(), *plan.activities.values()]
    ]
    order = list(DeleteItemRole)
    items.sort(key=lambda item: (order.index(item.role), item.type, str(item.id)))
    blockers: list[DeleteBlocker] = []
    for blocker in plan.blockers:
        shown = (
            blocker.model_copy(update={"item_id": None})
            if blocker.item_id is not None and blocker.item_id not in readable
            else blocker
        )
        if shown not in blockers:
            blockers.append(shown)
    return DeletePlanRead(
        entity_id=plan.selected.id,
        fingerprint=plan.fingerprint,
        items=items,
        blockers=blockers,
    )


def read_delete_plan(
    db: Session, user_context: UserContext, entity_id: uuid.UUID
) -> DeletePlanRead:
    """Return what deleting the entity would delete, and what prevents it."""
    return _plan_read(db, user_context, _plan(db, user_context, entity_id))


def _points_at(db: Session, ids: Ids) -> dict[uuid.UUID, Ids]:
    """Map each entity of the set to the entities of the set it must be deleted before."""
    pairs: list[tuple[sa.Column, sa.Column]] = list(orm_association_owners())
    for edge in foreign_key_edges():
        if edge.referrer is None:
            continue
        fk = next(iter(edge.column.foreign_keys))
        # rows of an entity table always go first, so that the ORM deletes their base row; rows of
        # an association table only when the database doesn't cascade them
        if edge.table.name in ENTITY_TABLES or fk.ondelete is None:
            pairs.append((edge.referrer, edge.column))
    points_at: dict[uuid.UUID, Ids] = defaultdict(set)
    for referrer, target in pairs:
        for referrer_id, target_id in _pairs(
            db, sa.select(referrer, target).where(referrer.in_(ids), target.in_(ids))
        ):
            if referrer_id != target_id:
                points_at[referrer_id].add(target_id)
    return points_at


def _entity_layers(db: Session, entities: dict[uuid.UUID, Entity]) -> list[list[Entity]]:
    """Group the entities in layers to delete in order: a row before the rows it points at."""
    pointed_by: dict[uuid.UUID, Ids] = defaultdict(set)
    for referrer_id, targets in _points_at(db, set(entities)).items():
        for target_id in targets:
            pointed_by[target_id].add(referrer_id)

    layers = []
    remaining = set(entities)
    while remaining:
        layer = {item_id for item_id in remaining if not pointed_by[item_id] & remaining}
        if not layer:
            raise ApiError(
                message="The entities to delete point at each other in a cycle",
                error_code=ApiErrorCode.ENTITY_DELETE_BLOCKED,
                http_status_code=HTTPStatus.CONFLICT,
            )
        layers.append([entities[item_id] for item_id in sorted(layer)])
        remaining -= layer
    return layers


def _flush(db: Session) -> None:
    """Flush the deletes of one step, then expire the session.

    Relationships loaded with the plan (e.g. the calibration result of an ME-model, joined) still
    point at the rows deleted by this step: expiring them makes the ORM cascades of the next steps
    read them again instead of deleting the same rows twice.
    """
    try:
        db.flush()
        db.expire_all()
    except (IntegrityError, StaleDataError) as err:
        raise ApiError(
            message="The entity cannot be deleted because of a reference not covered by the plan",
            error_code=ApiErrorCode.ENTITY_DELETE_BLOCKED,
            http_status_code=HTTPStatus.CONFLICT,
            details=str(getattr(err, "orig", None) or err),
        ) from err


def delete_with_dependents(
    db: Session, user_context: UserContext, entity_id: uuid.UUID, fingerprint: str
) -> DeleteWithDependentsResponse:
    """Delete the entity and its dependents in the current transaction, as planned."""
    plan = _plan(db, user_context, entity_id)
    if not plan.selected_allowed:
        raise ApiError(
            message="User is not authorized to delete the entity.",
            error_code=ApiErrorCode.ENTITY_FORBIDDEN,
            http_status_code=HTTPStatus.FORBIDDEN,
        )
    if plan.fingerprint != fingerprint:
        raise ApiError(
            message="The delete plan changed since it was read",
            error_code=ApiErrorCode.ENTITY_DELETE_PLAN_CHANGED,
            http_status_code=HTTPStatus.CONFLICT,
            details=_plan_read(db, user_context, plan).model_dump(mode="json"),
        )
    if plan.blockers:
        raise ApiError(
            message="The entity cannot be deleted",
            error_code=ApiErrorCode.ENTITY_DELETE_BLOCKED,
            http_status_code=HTTPStatus.CONFLICT,
            details=[
                blocker.model_dump(mode="json")
                for blocker in _plan_read(db, user_context, plan).blockers
            ],
        )

    deleted = [
        DeletedItem(id=row.id, type=row.type)
        for row in [*plan.activities.values(), *plan.entities.values()]
    ]
    for activity in plan.activities.values():
        db.delete(activity)
    _flush(db)
    for layer in _entity_layers(db, plan.entities):
        for entity in layer:
            db.delete(entity)
        _flush(db)
    return DeleteWithDependentsResponse(deleted=deleted)
