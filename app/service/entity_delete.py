"""Delete an entity together with what depends on it.

See `docs/design/2026-12-entity-delete-plan.md`.
"""

import functools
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
from app.errors import ApiError, ApiErrorCode, ensure_result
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
MAX_SWEEP_ITEMS = 2000
"""Task configs and activities touching the set that one plan may look at, not less than above."""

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

    @functools.cached_property
    def fingerprint(self) -> str:
        rows = [*self.entities.values(), *self.activities.values()]
        keys = sorted(f"{row.type}:{row.id}" for row in rows)
        return hashlib.sha256("\n".join(keys).encode()).hexdigest()


@dataclass
class _Sweep:
    """Task configs and activities touching the set.

    `uses` holds what a config or activity uses: inputs and generator config, or used entities.
    `touches` adds what else points at it or comes from it: child configs and runs, or outputs.
    """

    configs: Ids = field(default_factory=set)
    activities: Ids = field(default_factory=set)
    uses: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))
    touches: dict[uuid.UUID, Ids] = field(default_factory=lambda: defaultdict(set))
    config_generator: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)

    def add_use(self, item_id: uuid.UUID, used_id: uuid.UUID) -> None:
        self.uses[item_id].add(used_id)
        self.touches[item_id].add(used_id)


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
        sweep.add_use(config_id, input_id)
    for config_id, generator_id in _pairs(
        db,
        sa.select(TaskConfig.id, TaskConfig.task_config_generator_id).where(
            TaskConfig.id.in_(configs), TaskConfig.task_config_generator_id.is_not(None)
        ),
    ):
        sweep.add_use(config_id, generator_id)
        sweep.config_generator[config_id] = generator_id
    for child_id, config_id in _pairs(
        db,
        sa.select(TaskConfig.id, TaskConfig.task_config_generator_id).where(
            TaskConfig.task_config_generator_id.in_(configs)
        ),
    ):
        sweep.touches[config_id].add(child_id)
        children.add(child_id)
    for activity_id, config_id in _pairs(
        db,
        sa.select(Usage.usage_activity_id, Usage.usage_entity_id).where(
            Usage.usage_entity_id.in_(configs)
        ),
    ):
        sweep.touches[config_id].add(activity_id)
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
        sweep.add_use(activity_id, entity_id)
    generated: Ids = set()
    for activity_id, entity_id in _pairs(
        db,
        sa.select(Generation.generation_activity_id, Generation.generation_entity_id).where(
            Generation.generation_activity_id.in_(activities)
        ),
    ):
        sweep.touches[activity_id].add(entity_id)
        generated.add(entity_id)
    if not generated:
        return set()
    return _scalars(db, sa.select(TaskConfig.id).where(TaskConfig.id.in_(generated)))


def _load_sweep(db: Session, entities: Ids, activities: Ids) -> _Sweep | None:
    """Collect the task configs and activities touching the set, and what they touch.

    Return None as soon as there are more than `MAX_SWEEP_ITEMS`, before querying what they touch.
    """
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
        if len(sweep.configs) + len(sweep.activities) > MAX_SWEEP_ITEMS:
            return None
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
            if not sweep.touches[item_id] <= allowed:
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


def _readable_ids(db: Session, user_context: UserContext, ids: Iterable[uuid.UUID]) -> Ids:
    ids = set(ids)
    if not ids:
        return set()
    return _scalars(
        db, sa.select(Entity.id).where(Entity.id.in_(ids), _readable(user_context, Entity))
    ) | _scalars(
        db, sa.select(Activity.id).where(Activity.id.in_(ids), _readable(user_context, Activity))
    )


_HIDDEN_REFERRER = DeleteReferrer(id=None, type=None, name=None, hidden=True)


def _referrers(db: Session, user_context: UserContext, ids: Ids) -> dict[uuid.UUID, DeleteReferrer]:
    """Describe entities and activities outside the set; the ones the user can't read are hidden."""
    readable = _readable_ids(db, user_context, ids)
    rows = [*_load_entities(db, readable).values(), *_load_activities(db, readable).values()]
    described = {
        row.id: DeleteReferrer(
            id=row.id, type=row.type, name=getattr(row, "name", None), hidden=False
        )
        for row in rows
    }
    return {item_id: described.get(item_id, _HIDDEN_REFERRER) for item_id in ids}


def _tables_of(rows: Iterable[Entity | Activity]) -> dict[str, Ids]:
    """Group the ids by every table of their joined inheritance chain."""
    tables: dict[str, Ids] = defaultdict(set)
    for row in rows:
        for mapper in sa.inspect(row).mapper.iterate_to_root():
            tables[mapper.class_.__tablename__].add(row.id)
    return tables


def _workflow_root(sweep: _Sweep, item_id: uuid.UUID, in_set: Ids) -> uuid.UUID:
    """Return the outermost config outside the set of a dropped config or activity.

    An activity without such a config is its own root.
    """
    if item_id in sweep.activities:
        configs = sweep.touches[item_id] & sweep.configs
        if not configs:
            return item_id
        item_id = min(configs)
    seen = set()
    while (
        (generator := sweep.config_generator.get(item_id))
        and generator not in in_set
        and item_id not in seen
    ):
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
        if used := sweep.uses[item_id] & in_set:
            workflows.setdefault(_workflow_root(sweep, item_id, in_set), min(used))
    found.extend(
        (DeleteBlockerKind.workflow_input, item_id, root) for root, item_id in workflows.items()
    )

    tables = _tables_of([*entities.values(), *activities.values()])
    for edge in edges_by_rule(DeleteRule.block):
        assert edge.referrer is not None  # ruff: ignore[assert]
        if not (targets := tables.get(edge.target_table)):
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

    referrers = _referrers(db, user_context, {r for _, _, r in found if r is not None})
    blockers = []
    seen = set()
    for kind, item_id, referrer_id in found:
        referrer = referrers[referrer_id] if referrer_id else None
        key = (kind, item_id, referrer.id if referrer else None)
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
    return _Plan(
        selected=selected,
        entities=_load_entities(db, entities),
        activities=_load_activities(db, activities),
        roles=roles,
        blockers=[DeleteBlocker(kind=DeleteBlockerKind.too_many, item_id=None)],
        selected_allowed=is_user_authorized_for_deletion(db, user_context, selected),
    )


def _plan(db: Session, user_context: UserContext, entity_id: uuid.UUID) -> _Plan:
    with ensure_result("Entity not found"):
        selected = db.execute(
            sa.select(Entity).where(Entity.id == entity_id, _readable(user_context, Entity))
        ).scalar_one()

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
        roles |= dict.fromkeys(outputs - entities, DeleteItemRole.output)
        entities |= outputs

    while True:
        if len(entities) + len(activities) > MAX_DELETE_ITEMS:
            return _too_many_plan(db, user_context, selected, entities, activities, roles)
        owned = _owned_rows(db, entities) - entities
        roles |= dict.fromkeys(owned, DeleteItemRole.dependent)
        entities |= owned
        sweep = _load_sweep(db, entities, activities)
        if sweep is None:
            return _too_many_plan(db, user_context, selected, entities, activities, roles)
        kept, dropped = _settle(sweep, entities | activities)
        if not owned and not kept:
            break
        roles |= dict.fromkeys(kept & sweep.configs, DeleteItemRole.config)
        roles |= dict.fromkeys(kept & sweep.activities, DeleteItemRole.run)
        entities |= kept & sweep.configs
        activities |= kept & sweep.activities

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
    readable = _readable_ids(db, user_context, [*plan.entities, *plan.activities])
    rows = [*plan.entities.values(), *plan.activities.values()]
    items = [
        DeletePlanItem(
            id=row.id,
            type=row.type,
            name=getattr(row, "name", None),
            role=plan.roles[row.id],
            authorized_public=row.authorized_public,
        )
        for row in rows
        if row.id in readable
    ]
    order = list(DeleteItemRole)
    items.sort(key=lambda item: (order.index(item.role), item.type, str(item.id)))
    blockers: list[DeleteBlocker] = []
    seen = set()
    for blocker in plan.blockers:
        item_id = blocker.item_id if blocker.item_id in readable else None
        referrer = blocker.referrer
        key = (blocker.kind, item_id, referrer.id if referrer else None)
        if key not in seen:
            seen.add(key)
            blockers.append(blocker.model_copy(update={"item_id": item_id}))
    return DeletePlanRead(
        entity_id=plan.selected.id,
        fingerprint=plan.fingerprint,
        items=items,
        hidden_items=len(rows) - len(items),
        blockers=blockers,
    )


def read_delete_plan(
    db: Session, user_context: UserContext, entity_id: uuid.UUID
) -> DeletePlanRead:
    """Return what deleting the entity would delete, and what prevents it."""
    return _plan_read(db, user_context, _plan(db, user_context, entity_id))


def _pointed_by(db: Session, entities: dict[uuid.UUID, Entity]) -> dict[uuid.UUID, Ids]:
    """Map each entity of the set to the entities of the set that must be deleted before it."""
    pointed_by: dict[uuid.UUID, Ids] = defaultdict(set)
    if len(entities) < 2:  # ruff: ignore[magic-value-comparison]
        return pointed_by
    tables = _tables_of(entities.values())
    pairs: list[tuple[sa.Column, sa.Column]] = []
    for edge in foreign_key_edges():
        if edge.referrer is None or edge.target_table not in tables:
            continue
        fk = next(iter(edge.column.foreign_keys))
        # rows of an entity table always go first, so that the ORM deletes their base row; rows of
        # an association table only when the database doesn't cascade them
        if edge.table.name in ENTITY_TABLES:
            if edge.table.name in tables:
                pairs.append((edge.referrer, edge.column))
        elif fk.ondelete is None:
            pairs.append((edge.referrer, edge.column))
    for referrer, target in pairs:
        for referrer_id, target_id in _pairs(
            db,
            sa.select(referrer, target).where(
                referrer.in_(entities), target.in_(entities), referrer != target
            ),
        ):
            pointed_by[target_id].add(referrer_id)
    return pointed_by


def _entity_layers(db: Session, entities: dict[uuid.UUID, Entity]) -> list[list[Entity]]:
    """Group the entities in layers to delete in order: a row before the rows it points at."""
    pointed_by = _pointed_by(db, entities)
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

    A database error is logged with the 409 as its cause, not returned: its text names tables and
    ids the plan may hide from the user.
    """
    try:
        db.flush()
        db.expire_all()
    except (IntegrityError, StaleDataError) as err:
        raise ApiError(
            message="The entity cannot be deleted because of a reference not covered by the plan",
            error_code=ApiErrorCode.ENTITY_DELETE_BLOCKED,
            http_status_code=HTTPStatus.CONFLICT,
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
