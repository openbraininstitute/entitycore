import uuid

from app.db.types import CircuitBuildCategory, CircuitScale, TargetSimulator
from app.schemas.base import AuthorizedProjectIdMixin, NameDescriptionMixin
from app.schemas.scientific_artifact import ScientificArtifactCreate, ScientificArtifactRead
from app.schemas.utils import make_update_schema


class CircuitBaseMixin(NameDescriptionMixin):
    has_morphologies: bool = False
    has_point_neurons: bool = False
    has_electrical_cell_models: bool = False
    has_spines: bool = False

    number_neurons: int
    number_synapses: int
    number_connections: int | None = None

    scale: CircuitScale
    build_category: CircuitBuildCategory

    root_circuit_id: uuid.UUID | None = None
    atlas_id: uuid.UUID | None = None
    target_simulator: TargetSimulator = TargetSimulator.neuron


class CircuitRead(CircuitBaseMixin, ScientificArtifactRead):
    pass


class CircuitCreate(CircuitBaseMixin, ScientificArtifactCreate):
    pass


class CircuitAdminCreate(AuthorizedProjectIdMixin, CircuitCreate):
    pass


CircuitUserUpdate = make_update_schema(CircuitCreate, "CircuitUserUpdate")  # pyright: ignore [reportInvalidTypeForm]
CircuitAdminUpdate = make_update_schema(
    CircuitCreate,
    "CircuitAdminUpdate",
    excluded_fields=set(),
)  # pyright : ignore [reportInvalidTypeForm]
