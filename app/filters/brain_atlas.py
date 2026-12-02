import uuid

from app.db.model import BrainAtlas, BrainAtlasRegion
from app.filters.base import CustomFilter
from app.filters.common import ILikeSearchFilterMixin, NameFilterMixin
from app.filters.entity import EntityFilterMixin
from app.filters.species import SpeciesFilterMixin


class BrainAtlasFilter(
    EntityFilterMixin,
    NameFilterMixin,
    SpeciesFilterMixin,
    ILikeSearchFilterMixin,
    CustomFilter,
):
    hierarchy_id: uuid.UUID | None = None
    order_by: list[str] = ["name"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = BrainAtlas
        ordering_model_fields = ["name"]  # ruff:ignore[mutable-class-default]


class BrainAtlasRegionFilter(EntityFilterMixin, CustomFilter):
    is_leaf_region: bool | None = None
    brain_atlas_id: uuid.UUID | None = None
    brain_region_id: uuid.UUID | None = None

    order_by: list[str] = ["-creation_date"]  # ruff:ignore[mutable-class-default]

    class Constants(CustomFilter.Constants):
        model = BrainAtlasRegion
        ordering_model_fields = [  # ruff:ignore[mutable-class-default]
            "creation_date",
            "update_date",
        ]
