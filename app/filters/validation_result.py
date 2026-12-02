import uuid

from app.db.model import ValidationResult
from app.filters.base import CustomFilter
from app.filters.common import IdFilterMixin, NameFilterMixin
from app.filters.entity import EntityFilterMixin


class NestedValidationResultFilter(IdFilterMixin, NameFilterMixin, CustomFilter):
    passed: bool | None = None

    class Constants(CustomFilter.Constants):
        model = ValidationResult


class ValidationResultFilter(
    CustomFilter,
    EntityFilterMixin,
    NameFilterMixin,
):
    passed: bool | None = None
    validated_entity_id: uuid.UUID | None = None

    order_by: list[str] = ["-creation_date"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = ValidationResult
        ordering_model_fields = [  # ruff:ignore[mutable-class-default]
            "creation_date",
            "update_date",
            "name",
        ]
