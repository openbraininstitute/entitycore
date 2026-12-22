import uuid
from typing import Any

from fastapi import Query
from pydantic import Field, model_validator

from app.db.model import PlatformUser
from app.filters.base import CustomFilter
from app.filters.common import IdFilterMixin, PrefLabelMixin


class NestedPlatformUserFilter(IdFilterMixin, PrefLabelMixin, CustomFilter):
    sub_id: uuid.UUID | None = Field(Query(None, deprecated=True))
    sub_id__in: list[uuid.UUID] | None = Field(Query(None, deprecated=True))

    class Constants(CustomFilter.Constants):
        model = PlatformUser

    @model_validator(mode="before")
    @classmethod
    def remap_sub_id(cls, data: Any) -> Any:
        """Remap the deprecated sub_id/sub_id__in to id/id__in, unless id/id__in are given."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for old, new in (("sub_id", "id"), ("sub_id__in", "id__in")):
            value = data.pop(old, None)
            if value is not None and data.get(new) is None:
                data[new] = value
        return data


class CreatorFilterMixin:
    created_by: NestedPlatformUserFilter | None = None
    updated_by: NestedPlatformUserFilter | None = None
