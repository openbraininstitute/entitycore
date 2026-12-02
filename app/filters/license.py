from app.db.model import License
from app.filters.base import CustomFilter
from app.filters.common import IdFilterMixin, ILikeSearchFilterMixin, NameFilterMixin


class LicenseFilter(IdFilterMixin, NameFilterMixin, ILikeSearchFilterMixin, CustomFilter):
    label: str | None = None
    label__ilike: str | None = None

    order_by: list[str] = ["-creation_date"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = License
        ordering_model_fields = [  # ruff:ignore[mutable-class-default]
            "creation_date",
            "update_date",
            "name",
        ]
