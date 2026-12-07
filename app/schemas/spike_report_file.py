import uuid
from typing import Annotated, Self

from pydantic import Field, NonNegativeInt, model_validator

from app.schemas.base import (
    AuthorizedProjectIdMixin,
    NameDescriptionMixin,
)
from app.schemas.entity import EntityCreate, EntityRead, NestedEntityRead
from app.schemas.utils import make_update_schema

FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]

FILE_METADATA_FIELDS = {
    "circuit_id",
    "node_population_names",
    "t_start",
    "t_end",
    "number_spikes",
}


class SpikeReportFileBaseMixin(NameDescriptionMixin):
    circuit_id: uuid.UUID
    node_population_names: Annotated[list[Annotated[str, Field(min_length=1)]], Field(min_length=1)]
    t_start: FiniteFloat
    t_end: FiniteFloat
    number_spikes: NonNegativeInt


class SpikeReportFileCreate(SpikeReportFileBaseMixin, EntityCreate):
    @model_validator(mode="after")
    def check_metadata(self) -> Self:
        if self.t_end < self.t_start:
            msg = "t_end must not be smaller than t_start"
            raise ValueError(msg)
        if len(set(self.node_population_names)) != len(self.node_population_names):
            msg = "node_population_names must not contain duplicates"
            raise ValueError(msg)
        return self


class SpikeReportFileAdminCreate(AuthorizedProjectIdMixin, SpikeReportFileCreate):
    pass


SpikeReportFileUserUpdate = make_update_schema(
    SpikeReportFileCreate, "SpikeReportFileUserUpdate", excluded_fields=FILE_METADATA_FIELDS
)  # pyright: ignore [reportInvalidTypeForm]

SpikeReportFileAdminUpdate = make_update_schema(
    SpikeReportFileCreate,
    "SpikeReportFileAdminUpdate",
    excluded_fields=set(),
)  # pyright : ignore [reportInvalidTypeForm]


class NestedSpikeReportFileRead(SpikeReportFileBaseMixin, NestedEntityRead):
    pass


class SpikeReportFileRead(SpikeReportFileBaseMixin, EntityRead):
    pass
