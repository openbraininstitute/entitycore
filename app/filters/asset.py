from app.db.model import Asset
from app.db.types import AssetLabel, AssetStatus, ContentType
from app.filters.base import CustomFilter


class AssetFilter(CustomFilter):
    path: str | None = None
    path__in: list[str] | None = None
    path__ilike: str | None = None

    label: AssetLabel | None = None
    label__in: list[AssetLabel] | None = None
    label__neq: AssetLabel | None = None
    label__not_in: list[AssetLabel] | None = None

    content_type: ContentType | None = None
    content_type__in: list[ContentType] | None = None
    content_type__neq: ContentType | None = None
    content_type__not_in: list[ContentType] | None = None

    is_directory: bool | None = None

    status: AssetStatus | None = None

    order_by: list[str] = ["-creation_date"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = Asset
        ordering_model_fields = [  # ruff:ignore[mutable-class-default]
            "creation_date",
            "update_date",
            "path",
            "size",
        ]
