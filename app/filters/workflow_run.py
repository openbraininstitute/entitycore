from app.db.model import WorkflowRun
from app.db.types import CircuitScale, EntityLifecycleStatus, WorkflowType
from app.filters.base import CustomFilter
from app.filters.common import (
    AuthorizedFilterMixin,
    CreationFilterMixin,
    IdFilterMixin,
    ILikeSearchFilterMixin,
    NameFilterMixin,
)
from app.filters.platform_user import CreatorFilterMixin


class WorkflowRunFilter(
    NameFilterMixin,
    IdFilterMixin,
    AuthorizedFilterMixin,
    CreatorFilterMixin,
    CreationFilterMixin,
    CustomFilter,
    ILikeSearchFilterMixin,
):
    lifecycle_status: EntityLifecycleStatus | None = None
    lifecycle_status__in: list[EntityLifecycleStatus] | None = None
    workflow_type: WorkflowType | None = None
    workflow_type__in: list[WorkflowType] | None = None
    scale: CircuitScale | None = None
    scale__in: list[CircuitScale] | None = None

    order_by: list[str] = ["-creation_date"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = WorkflowRun
        ordering_model_fields = ["creation_date", "update_date", "name"]  # ruff:ignore[mutable-class-default]
