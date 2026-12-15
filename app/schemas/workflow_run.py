from app.db.types import ActivityStatus, CircuitScale, EntityType, TaskConfigType, WorkflowType
from app.schemas.base import NameDescriptionMixin
from app.schemas.entity import EntityBaseReadMixin
from app.schemas.identifiable import IdentifiableRead


class WorkflowRunBaseRead(IdentifiableRead, EntityBaseReadMixin, NameDescriptionMixin):
    """The columns of a workflow run read from the database."""

    type: EntityType
    workflow_type: WorkflowType
    task_config_type: TaskConfigType | None
    simulated_entity_type: EntityType | None
    scale: CircuitScale | None


class WorkflowRunRead(WorkflowRunBaseRead):
    """A workflow run: a task config or a simulation campaign.

    `execution_status_counts` maps each status to the number of children (child task configs or
    simulations) whose latest execution has that status. Statuses without children are omitted.
    """

    execution_status_counts: dict[ActivityStatus, int]
