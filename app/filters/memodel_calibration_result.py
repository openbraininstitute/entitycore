import uuid

from app.db.model import MEModelCalibrationResult
from app.filters.base import CustomFilter
from app.filters.entity import EntityFilterMixin


class MEModelCalibrationResultFilter(
    CustomFilter,
    EntityFilterMixin,
):
    calibrated_entity_id: uuid.UUID | None = None

    order_by: list[str] = ["-creation_date"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = MEModelCalibrationResult
        ordering_model_fields = [  # ruff:ignore[mutable-class-default]
            "creation_date",
            "update_date",
            "calibrated_entity_id",
        ]
