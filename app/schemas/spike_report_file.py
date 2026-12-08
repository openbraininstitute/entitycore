import uuid
from typing import Annotated, Self, TypedDict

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
    "node_populations",
    "t_start",
    "t_end",
    "number_spikes",
}


class NodePopulationSpikes(TypedDict):
    """The spikes of one node population of a spike report file."""

    name: Annotated[str, Field(min_length=1)]
    number_spikes: NonNegativeInt
    number_spiking_nodes: NonNegativeInt


class SpikeReportFileBaseMixin(NameDescriptionMixin):
    circuit_id: uuid.UUID
    node_populations: Annotated[list[NodePopulationSpikes], Field(min_length=1)]
    t_start: FiniteFloat
    t_end: FiniteFloat
    number_spikes: NonNegativeInt


class SpikeReportFileCreate(SpikeReportFileBaseMixin, EntityCreate):
    @model_validator(mode="after")
    def check_metadata(self) -> Self:
        if self.t_end < self.t_start:
            msg = "t_end must not be smaller than t_start"
            raise ValueError(msg)
        names = [population["name"] for population in self.node_populations]
        if len(set(names)) != len(names):
            msg = "node_populations must not repeat a name"
            raise ValueError(msg)
        if any(p["number_spiking_nodes"] > p["number_spikes"] for p in self.node_populations):
            msg = "number_spiking_nodes must not be greater than number_spikes"
            raise ValueError(msg)
        if sum(population["number_spikes"] for population in self.node_populations) != (
            self.number_spikes
        ):
            msg = "number_spikes must be the sum of the number_spikes of the node_populations"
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
