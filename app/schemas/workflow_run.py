from app.db.types import CircuitScale, EntityType, TaskConfigType, WorkflowType
from app.schemas.base import NameDescriptionMixin
from app.schemas.entity import EntityBaseReadMixin
from app.schemas.identifiable import IdentifiableRead


class WorkflowRunRead(IdentifiableRead, EntityBaseReadMixin, NameDescriptionMixin):
    """A workflow run: a task config or a simulation campaign."""

    type: EntityType
    workflow_type: WorkflowType
    task_config_type: TaskConfigType | None
    simulated_entity_type: EntityType | None
    scale: CircuitScale | None
