# app/db/types.py

import re
from enum import StrEnum, auto
from typing import Annotated, Any, TypedDict

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import ARRAY, BigInteger
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import mapped_column
from sqlalchemy.types import VARCHAR, TypeDecorator

from app.utils.enum import combine_str_enums


class RepairPipelineType(StrEnum):
    raw = auto()
    curated = auto()
    unraveled = auto()
    repaired = auto()


class ModifiedMorphologyMethodType(StrEnum):
    cloned = auto()
    mix_and_match = auto()
    mousified = auto()
    ratified = auto()


class CellMorphologyGenerationType(StrEnum):
    digital_reconstruction = auto()
    modified_reconstruction = auto()
    computationally_synthesized = auto()
    placeholder = auto()


class CellMorphologyProtocolDesign(StrEnum):
    electron_microscopy = auto()
    cell_patch = auto()
    fluorophore = auto()
    topological_synthesis = auto()


class SlicingDirectionType(StrEnum):
    coronal = auto()
    sagittal = auto()
    horizontal = auto()
    custom = auto()


class StainingType(StrEnum):
    golgi = auto()
    nissl = auto()
    luxol_fast_blue = auto()
    fluorescent_nissl = auto()
    fluorescent_dyes = auto()
    fluorescent_protein_expression = auto()
    immunohistochemistry = auto()
    other = auto()


class PointLocationBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    x: float
    y: float
    z: float


class PointLocationType(TypeDecorator):
    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value, dialect):  # ruff:ignore[unused-method-argument, no-self-use]
        if value is None:
            return None

        if isinstance(value, dict):
            return value

        return value.model_dump()

    def process_result_value(self, value, dialect):  # ruff:ignore[unused-method-argument, no-self-use]
        if value is None:
            return None

        return PointLocationBase(**value)


PointLocation = Annotated[PointLocationType, "PointLocation"]

BIGINT = Annotated[int, mapped_column(BigInteger)]
JSON_DICT = Annotated[dict[str, Any], mapped_column(JSONB)]
STRING_LIST = Annotated[list[str], mapped_column(ARRAY(VARCHAR))]


class StorageType(StrEnum):
    """Storage type."""

    aws_s3_internal = auto()
    aws_s3_open = auto()


class EntityLifecycleStatus(StrEnum):
    draft = auto()
    active = auto()
    disqualified = auto()


class EntityType(StrEnum):
    """Entity types."""

    analysis_software_source_code = auto()
    brain_atlas = auto()
    brain_atlas_region = auto()
    cell_composition = auto()
    cell_morphology = auto()
    cell_morphology_protocol = auto()
    electrical_cell_recording = auto()
    electrical_recording = auto()
    electrical_recording_stimulus = auto()
    emodel = auto()
    task_result = auto()
    experimental_bouton_density = auto()
    experimental_neuron_density = auto()
    experimental_synapses_per_connection = auto()
    external_url = auto()
    ion_channel_model = auto()
    ion_channel_modeling_campaign = auto()
    ion_channel_modeling_config = auto()
    ion_channel_recording = auto()
    memodel = auto()
    memodel_calibration_result = auto()
    me_type_density = auto()
    simulation = auto()
    simulation_campaign = auto()
    simulation_result = auto()
    scientific_artifact = auto()
    single_neuron_simulation = auto()
    single_neuron_synaptome = auto()
    single_neuron_synaptome_simulation = auto()
    simulatable_extracellular_recording_array = auto()
    subject = auto()
    validation_result = auto()
    circuit = auto()
    em_dense_reconstruction_dataset = auto()
    em_cell_mesh = auto()
    analysis_notebook_template = auto()
    analysis_notebook_environment = auto()
    analysis_notebook_result = auto()
    skeletonization_config = auto()
    skeletonization_campaign = auto()
    task_config = auto()
    research_log = auto()
    extracellular_recording = auto()
    generic_dataset = auto()
    optical_physiology_recording = auto()
    spike_report_file = auto()


class TaskResultType(StrEnum):
    circuit_simulation__result = auto()
    circuit_extraction__circuit = auto()
    ion_channel_modeling__result = auto()
    skeletonization__morphology = auto()
    ion_channel_simulation__result = auto()
    em_synapse_mapping__result = auto()
    aind_ephys_preprocessing__result = auto()
    aind_ephys_spikesorting__result = auto()
    extracellular_recording_weights_calculation__result = auto()
    mesh_lod_generation__result = auto()
    efeature_extraction__result = auto()
    emodel_optimization__result = auto()
    optimized_emodel_analysis_validation__result = auto()
    circuit_synaptic_physiology_assignment__result = auto()


class TaskConfigType(StrEnum):
    """Task config types."""

    circuit_simulation__campaign = auto()
    circuit_simulation__config = auto()
    circuit_extraction__campaign = auto()
    circuit_extraction__config = auto()
    ion_channel_modeling__campaign = auto()
    ion_channel_modeling__config = auto()
    skeletonization__campaign = auto()
    skeletonization__config = auto()
    ion_channel_simulation__campaign = auto()
    ion_channel_simulation__config = auto()
    em_synapse_mapping__campaign = auto()
    em_synapse_mapping__config = auto()
    aind_ephys_preprocessing__campaign = auto()
    aind_ephys_preprocessing__config = auto()
    aind_ephys_spikesorting__campaign = auto()
    aind_ephys_spikesorting__config = auto()
    extracellular_recording_weights_calculation__campaign = auto()
    extracellular_recording_weights_calculation__config = auto()
    mesh_lod_generation__campaign = auto()
    mesh_lod_generation__config = auto()
    efeature_extraction__campaign = auto()
    efeature_extraction__config = auto()
    emodel_optimization__campaign = auto()
    emodel_optimization__config = auto()
    optimized_emodel_analysis_validation__campaign = auto()
    optimized_emodel_analysis_validation__config = auto()
    circuit_synaptic_physiology_assignment__campaign = auto()
    circuit_synaptic_physiology_assignment__config = auto()
    circuit_simplification__campaign = auto()
    circuit_simplification__config = auto()
    circuit_single_build__campaign = auto()
    circuit_single_build__config = auto()
    memodel_build__campaign = auto()
    memodel_build__config = auto()
    memodel_validation__campaign = auto()
    memodel_validation__config = auto()
    em_cell_mesh_conversion__config = auto()


class WorkflowType(StrEnum):
    """Types of the workflows listed by `/entity/workflow`.

    It's the allowlist of the visible types: the task config types of the campaigns, the config
    types without campaign, and the simulation campaigns by type of the simulated entity.
    """

    circuit_extraction__campaign = auto()
    ion_channel_modeling__campaign = auto()
    skeletonization__campaign = auto()
    em_synapse_mapping__campaign = auto()
    extracellular_recording_weights_calculation__campaign = auto()
    efeature_extraction__campaign = auto()
    emodel_optimization__campaign = auto()
    optimized_emodel_analysis_validation__campaign = auto()
    circuit_synaptic_physiology_assignment__campaign = auto()
    circuit_simplification__campaign = auto()
    circuit_single_build__campaign = auto()
    memodel_build__campaign = auto()
    simulation_campaign__circuit = auto()
    simulation_campaign__memodel = auto()
    simulation_campaign__ion_channel_model = auto()


# Lets the classification test tell a deliberately hidden type from a new unclassified one.
UNLISTED_TASK_CONFIG_TYPES: frozenset[TaskConfigType] = frozenset(
    {
        TaskConfigType.circuit_simulation__campaign,
        TaskConfigType.ion_channel_simulation__campaign,
        TaskConfigType.aind_ephys_preprocessing__campaign,
        TaskConfigType.aind_ephys_spikesorting__campaign,
        TaskConfigType.mesh_lod_generation__campaign,
        TaskConfigType.memodel_validation__campaign,
        TaskConfigType.em_cell_mesh_conversion__config,
    }
)


def get_workflow_candidate_task_config_types() -> set[TaskConfigType]:
    """Return the task config types that represent a workflow run.

    They are the campaign types, and the config types of the workflows without campaign type.

    Example:
        >>> TaskConfigType.em_cell_mesh_conversion__config in (
        ...     get_workflow_candidate_task_config_types()
        ... )
        True
    """
    campaign_suffix, config_suffix = "__campaign", "__config"
    campaign_prefixes = {
        t.removesuffix(campaign_suffix) for t in TaskConfigType if t.endswith(campaign_suffix)
    }
    return {
        t
        for t in TaskConfigType
        if t.endswith(campaign_suffix)
        or (t.endswith(config_suffix) and t.removesuffix(config_suffix) not in campaign_prefixes)
    }


class TaskActivityType(StrEnum):
    """Task activity types."""

    circuit_simulation__config_generation = auto()
    circuit_simulation__execution = auto()
    circuit_extraction__config_generation = auto()
    circuit_extraction__execution = auto()
    ion_channel_modeling__config_generation = auto()
    ion_channel_modeling__execution = auto()
    skeletonization__config_generation = auto()
    skeletonization__execution = auto()
    ion_channel_simulation__config_generation = auto()
    ion_channel_simulation__execution = auto()
    em_synapse_mapping__config_generation = auto()
    em_synapse_mapping__execution = auto()
    aind_ephys_preprocessing__config_generation = auto()
    aind_ephys_preprocessing__execution = auto()
    aind_ephys_spikesorting__config_generation = auto()
    aind_ephys_spikesorting__execution = auto()
    extracellular_recording_weights_calculation__config_generation = auto()
    extracellular_recording_weights_calculation__execution = auto()
    mesh_lod_generation__config_generation = auto()
    mesh_lod_generation__execution = auto()
    efeature_extraction__config_generation = auto()
    efeature_extraction__execution = auto()
    emodel_optimization__config_generation = auto()
    emodel_optimization__execution = auto()
    optimized_emodel_analysis_validation__config_generation = auto()
    optimized_emodel_analysis_validation__execution = auto()
    circuit_synaptic_physiology_assignment__config_generation = auto()
    circuit_synaptic_physiology_assignment__execution = auto()
    circuit_simplification__config_generation = auto()
    circuit_simplification__execution = auto()
    circuit_single_build__config_generation = auto()
    circuit_single_build__execution = auto()
    memodel_build__config_generation = auto()
    memodel_build__execution = auto()
    memodel_validation__config_generation = auto()
    memodel_validation__execution = auto()
    em_cell_mesh_conversion__execution = auto()


class AgentType(StrEnum):
    """Agent types.

    - person: Individual person
    - organization: Individual organization or institution
    - consortium: Group of individual persons (or organizations) formally joined together
    """

    person = auto()
    organization = auto()
    consortium = auto()


class GlobalType(StrEnum):
    """Global resource types."""

    brain_region_hierarchy = auto()
    brain_region = auto()
    species = auto()
    strain = auto()
    license = auto()
    mtype_class = auto()
    etype_class = auto()
    publication = auto()
    role = auto()
    ion = auto()
    ion_channel = auto()
    measurement_annotation = auto()
    measurement_label = auto()


class AssociationType(StrEnum):
    etype_classification = auto()
    mtype_classification = auto()
    contribution = auto()
    derivation = auto()
    scientific_artifact_publication_link = auto()
    scientific_artifact_external_url_link = auto()


class ActivityType(StrEnum):
    """Activity types."""

    simulation_execution = auto()
    simulation_generation = auto()
    validation = auto()
    calibration = auto()
    analysis_notebook_execution = auto()
    ion_channel_modeling_execution = auto()
    ion_channel_modeling_config_generation = auto()
    skeletonization_execution = auto()
    skeletonization_config_generation = auto()
    task_activity = auto()


class DerivationType(StrEnum):
    """Represents the type of derivation relationship between two entities.

    Attributes:
        circuit_customization: Indicates that a circuit entity was derived from another circuit by
          customizing certain components. The optional ``label`` field specifies the type of
          customization, as one of the values of ``CircuitCustomizationLabel``.
        circuit_extraction: Indicates that the entity was derived by extracting a set of nodes from
         a circuit.
        circuit_rewiring: Indicates that the entity was derived by rewiring the connectivity of
          a circuit.
        emodel_circuit: Indicates that an emodel (used) was assigned to neurons of a circuit
          (generated). The optional ``label`` field on the derivation carries the SONATA
          ``model_template`` entry, by convention ``hoc:<template_name>``
          (e.g. ``hoc:cADpyr_L5TPC``, ``hoc:bAC_L23BC``).
        em_dense_reconstruction_dataset_cell_morphology: Indicates that a cell morphology
          (generated) was reconstructed from an EM dense reconstruction dataset (used).
        circuit_simplification: Indicates that a circuit entity was derived by simplifying
          the biophysical complexity of another circuit while preserving network connectivity.
        research_log_input: Indicates that an entity (used) was an input of the research session
          described by a ResearchLog (generated).
        research_log_output: Indicates that an entity (used) was produced during the research
          session described by a ResearchLog (generated).
        unspecified: Indicates a derivation that does not require a specific type.

    The entity types and labels allowed for each derivation type are defined in
    ``DERIVATION_TYPE_RULES``.
    """

    circuit_customization = auto()
    circuit_extraction = auto()
    circuit_rewiring = auto()
    emodel_circuit = auto()
    em_dense_reconstruction_dataset_cell_morphology = auto()
    circuit_simplification = auto()
    research_log_input = auto()
    research_log_output = auto()
    unspecified = auto()


class CircuitCustomizationLabel(StrEnum):
    """Labels of circuit_customization derivations, for the type of customization."""

    synaptic_modification = auto()
    emodel_addition = auto()
    emodel_modification = auto()
    population_modification = auto()


class DerivationLabelRule(BaseModel):
    """Labels allowed for a derivation type.

    Attributes:
        pattern: regular expression that the whole label must match.
        description: description of the allowed labels, used in error messages.
    """

    model_config = ConfigDict(frozen=True)

    pattern: re.Pattern[str]
    description: str


class DerivationTypeRules(BaseModel):
    """Entity types and labels allowed for a derivation type.

    A value of None means that any entity type, or any label, is allowed.
    """

    model_config = ConfigDict(frozen=True)

    used: frozenset[EntityType] | None
    generated: frozenset[EntityType] | None
    label: DerivationLabelRule | None = None


DERIVATION_TYPE_RULES: dict[DerivationType, DerivationTypeRules] = {
    DerivationType.circuit_customization: DerivationTypeRules(
        used=frozenset({EntityType.circuit}),
        generated=frozenset({EntityType.circuit}),
        label=DerivationLabelRule(
            pattern=re.compile("|".join(re.escape(label) for label in CircuitCustomizationLabel)),
            description=f"one of {sorted(label.value for label in CircuitCustomizationLabel)}",
        ),
    ),
    DerivationType.circuit_extraction: DerivationTypeRules(
        used=frozenset({EntityType.circuit}),
        generated=frozenset({EntityType.circuit}),
    ),
    DerivationType.circuit_rewiring: DerivationTypeRules(
        used=frozenset({EntityType.circuit}),
        generated=frozenset({EntityType.circuit}),
    ),
    DerivationType.circuit_simplification: DerivationTypeRules(
        used=frozenset({EntityType.circuit}),
        generated=frozenset({EntityType.circuit}),
    ),
    DerivationType.emodel_circuit: DerivationTypeRules(
        used=frozenset({EntityType.emodel}),
        generated=frozenset({EntityType.circuit}),
        label=DerivationLabelRule(
            pattern=re.compile(r"hoc:[A-Za-z0-9_]+"),
            description="'hoc:<template_name>' (e.g. 'hoc:cADpyr_L5TPC')",
        ),
    ),
    DerivationType.em_dense_reconstruction_dataset_cell_morphology: DerivationTypeRules(
        used=frozenset({EntityType.em_dense_reconstruction_dataset}),
        generated=frozenset({EntityType.cell_morphology}),
    ),
    DerivationType.research_log_input: DerivationTypeRules(
        used=None,
        generated=frozenset({EntityType.research_log}),
    ),
    DerivationType.research_log_output: DerivationTypeRules(
        used=None,
        generated=frozenset({EntityType.research_log}),
    ),
    # placeholder used by existing derivations, to be replaced by dedicated derivation types
    DerivationType.unspecified: DerivationTypeRules(used=None, generated=None),
}


ResourceType = combine_str_enums(
    "ResourceType",
    (EntityType, AssociationType, GlobalType, AgentType, ActivityType),
)


class AnnotationBodyType(StrEnum):
    """AnnotationBody types."""

    datamaturity_annotation_body = auto()


class AssetStatus(StrEnum):
    CREATED = auto()
    UPLOADING = auto()


class ValidationStatus(StrEnum):
    # TODO: To be removed once validation_status is removed
    created = auto()
    initialized = auto()
    running = auto()
    done = auto()
    error = auto()


class ActivityStatus(StrEnum):
    created = auto()
    pending = auto()
    running = auto()
    done = auto()
    error = auto()
    cancelled = auto()


class Sex(StrEnum):
    male = auto()
    female = auto()
    unknown = auto()


class ElectricalRecordingType(StrEnum):
    intracellular = auto()
    extracellular = auto()
    both = auto()
    unknown = auto()


class ElectricalRecordingStimulusType(StrEnum):
    voltage_clamp = auto()
    current_clamp = auto()
    conductance_clamp = auto()
    extracellular = auto()
    other = auto()
    unknown = auto()


class ElectricalRecordingStimulusShape(StrEnum):
    cheops = auto()
    constant = auto()
    pulse = auto()
    step = auto()
    ramp = auto()
    noise = auto()
    sinusoidal = auto()
    other = auto()
    two_steps = auto()
    unknown = auto()


class ElectricalRecordingOrigin(StrEnum):
    in_vivo = auto()
    in_vitro = auto()
    in_silico = auto()
    unknown = auto()


class OpticalRecordingOrigin(StrEnum):
    in_vivo = auto()
    in_vitro = auto()
    in_silico = auto()
    unknown = auto()


class ImagingModality(StrEnum):
    widefield = auto()  # one-photon epifluorescence
    confocal = auto()
    two_photon = auto()
    three_photon = auto()
    light_sheet = auto()
    miniscope = auto()
    fiber_photometry = auto()
    other = auto()


class AgePeriod(StrEnum):
    prenatal = auto()
    postnatal = auto()
    unknown = auto()


class MeasurementStatistic(StrEnum):
    mean = auto()
    median = auto()
    mode = auto()
    variance = auto()
    data_point = auto()
    sample_size = auto()
    standard_error = auto()
    standard_deviation = auto()
    raw = auto()
    minimum = auto()
    maximum = auto()
    sum = auto()


class MeasurementUnit(StrEnum):
    dimensionless = auto()
    linear_density__1_um = "1/μm"
    area_density__1_um2 = "1/μm²"
    volume_density__1_mm3 = "1/mm³"
    linear__um = "μm"
    area__um2 = "μm²"
    volume__um3 = "μm³"
    angle__radian = "radian"


class StructuralDomain(StrEnum):
    apical_dendrite = auto()
    basal_dendrite = auto()
    axon = auto()
    soma = auto()
    neuron_morphology = auto()
    not_applicable = auto()


class ContentType(StrEnum):
    json = "application/json"
    swc = "application/swc"
    nrrd = "application/nrrd"
    obj = "application/obj"
    hoc = "application/hoc"
    asc = "application/asc"
    abf = "application/abf"
    nwb = "application/nwb"
    h5 = "application/x-hdf5"
    text = "text/plain"
    directory = "application/vnd.directory"
    mod = "application/mod"
    pdf = "application/pdf"
    png = "image/png"
    jpg = "image/jpeg"
    gltf_binary = "model/gltf-binary"
    gzip = "application/gzip"
    webp = "image/webp"
    ipynb = "application/x-ipynb+json"
    zip = "application/zip"
    markdown = "text/markdown"
    other = "application/octet-stream"


class AssetLabel(StrEnum):
    """See docs/asset-labels.md."""

    directory_child = auto()
    morphology = auto()
    morphology_with_spines = auto()
    cell_composition_summary = auto()
    cell_composition_volumes = auto()
    single_neuron_synaptome_config = auto()
    single_neuron_synaptome_simulation_data = auto()
    single_neuron_simulation_data = auto()
    sonata_circuit = auto()
    compressed_sonata_circuit = auto()
    circuit_figures = auto()
    circuit_analysis_data = auto()
    circuit_connectivity_matrices = auto()
    task_result = auto()
    nwb = auto()
    neuron_hoc = auto()
    electrode_locations = auto()
    emodel_optimization_output = auto()
    emodel_optimisation_checkpoint = auto()
    emodel_analysis_figures = auto()
    emodel_analysis_summary = auto()
    sonata_simulation_config = auto()
    simulation_generation_config = auto()
    ion_channel_modeling_generation_config = auto()
    custom_node_sets = auto()
    compartment_sets = auto()
    campaign_generation_config = auto()
    campaign_summary = auto()
    replay_spikes = auto()
    voltage_report = auto()
    spike_report = auto()
    lfp_report = auto()
    neuron_mechanisms = auto()
    brain_atlas_annotation = auto()
    brain_atlas_region_mesh = auto()
    voxel_densities = auto()
    validation_result_figure = auto()
    validation_result_details = auto()
    simulation_designer_image = auto()
    circuit_visualization = auto()
    node_stats = auto()
    network_stats_a = auto()
    network_stats_b = auto()
    circuit_morphology_pack = auto()
    cell_surface_mesh = auto()
    jupyter_notebook = auto()
    requirements = auto()
    notebook_required_files = auto()
    ion_channel_model_figure = auto()
    ion_channel_model_figure_summary_json = auto()
    ion_channel_model_thumbnail = auto()
    circuit_extraction_config = auto()
    skeletonization_config = auto()
    task_config = auto()
    lod_mesh_block = auto()
    electrode_array_weight_matrix = auto()
    electrode_array_image = auto()
    efeature_extraction_features = auto()
    efeature_extraction_figures = auto()
    efeature_extraction_cells = auto()
    efeature_extraction_protocols = auto()
    current_report = auto()
    research_log_document = auto()
    research_log_files = auto()
    recording_summary = auto()
    generic_dataset_files = auto()
    generic_dataset_readme = auto()


class LabelRequirements(BaseModel):
    content_type: ContentType | None
    is_directory: bool
    description: str = ""
    is_appendable: bool = False
    is_replaceable: bool = False

    @model_validator(mode="after")
    def validate_directory_content_type(self):
        if self.is_directory and self.content_type is not None:
            msg = "content_type must be None when is_directory is True"
            raise ValueError(msg)
        if self.is_appendable and not self.is_directory:
            msg = "is_appendable must be False when is_directory is False"
            raise ValueError(msg)
        if self.is_replaceable and self.is_directory:
            msg = "is_replaceable must be False when is_directory is True"
            raise ValueError(msg)
        return self


CONTENT_TYPE_TO_SUFFIX: dict[ContentType, tuple[str, ...]] = {
    ContentType.json: (".json",),
    ContentType.swc: (".swc",),
    ContentType.nrrd: (".nrrd",),
    ContentType.obj: (".obj",),
    ContentType.hoc: (".hoc",),
    ContentType.asc: (".asc",),
    ContentType.abf: (".adf",),
    ContentType.nwb: (".nwb",),
    ContentType.h5: (".h5",),
    ContentType.text: (".txt",),
    ContentType.directory: (),
    ContentType.mod: (".mod",),
    ContentType.pdf: (".pdf",),
    ContentType.png: (".png",),
    ContentType.jpg: (
        ".jpg",
        ".jpeg",
    ),
    ContentType.gltf_binary: (".glb",),
    ContentType.gzip: (
        ".gz",
        ".gzip",
        ".tgz",
    ),
    ContentType.webp: (".webp",),
    ContentType.ipynb: (".ipynb",),
    ContentType.zip: (".zip",),
    ContentType.markdown: (
        ".md",
        ".markdown",
    ),
    ContentType.other: (),
}


ALLOWED_ASSET_LABELS_PER_ENTITY: dict[
    EntityType, dict[AssetLabel, list[LabelRequirements]] | None
] = {
    EntityType.analysis_notebook_template: {
        AssetLabel.jupyter_notebook: [
            LabelRequirements(
                content_type=ContentType.ipynb,
                is_directory=False,
                description="Jupyter notebook file.",
            )
        ],
        AssetLabel.notebook_required_files: [
            LabelRequirements(
                content_type=ContentType.zip,
                is_directory=False,
                description=(
                    "Optional archive for additional required files not available as entities."
                ),
            )
        ],
        AssetLabel.requirements: [
            LabelRequirements(
                content_type=ContentType.text,
                is_directory=False,
                description=(
                    "File `requirements.txt` containing the required packages, frozen if possible."
                ),
            )
        ],
    },
    EntityType.analysis_notebook_environment: {
        AssetLabel.requirements: [
            LabelRequirements(
                content_type=ContentType.text,
                is_directory=False,
                description="File `requirements.txt` containing the frozen packages.",
            )
        ],
    },
    EntityType.analysis_notebook_result: {
        AssetLabel.jupyter_notebook: [
            LabelRequirements(
                content_type=ContentType.ipynb,
                is_directory=False,
                description="Jupyter notebook file.",
            )
        ],
        AssetLabel.notebook_required_files: [
            LabelRequirements(
                content_type=ContentType.zip,
                is_directory=False,
                description=(
                    "Optional archive for additional required files not available as entities."
                ),
            )
        ],
    },
    EntityType.brain_atlas: {
        AssetLabel.brain_atlas_annotation: [
            LabelRequirements(
                content_type=ContentType.nrrd,
                is_directory=False,
                description="Brain atlas annotation nrrd volume.",
            )
        ],
    },
    EntityType.brain_atlas_region: {
        AssetLabel.brain_atlas_region_mesh: [
            LabelRequirements(
                content_type=ContentType.obj,
                is_directory=False,
                description="Brain atlas region mesh geometry object.",
            ),
            LabelRequirements(
                content_type=ContentType.gltf_binary,
                is_directory=False,
                description="Brain atlas region mesh binary geometry object.",
            ),
        ],
    },
    EntityType.cell_composition: {
        AssetLabel.cell_composition_summary: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Region/mtype/etype densities summary.",
            )
        ],
        AssetLabel.cell_composition_volumes: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Mtype/etype voxel densities composition.",
            )
        ],
    },
    EntityType.circuit: {
        AssetLabel.sonata_circuit: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "SONATA circuit, with a circuit_config.json in the root of the directory."
                ),
            ),
        ],
        AssetLabel.compressed_sonata_circuit: [
            LabelRequirements(
                content_type=ContentType.gzip,
                is_directory=False,
                description="Compressed SONATA circuit in tarred gzip format.",
            ),
        ],
        AssetLabel.circuit_figures: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "Circuit figures with a figure_config.json in the root of the directory."
                ),
            ),
        ],
        AssetLabel.circuit_analysis_data: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "Circuit analysis data with an analysis_config.json "
                    "in the root of the directory."
                ),
            ),
        ],
        AssetLabel.circuit_connectivity_matrices: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "Connectivity matrices in ConnectomeUtilities format, "
                    "with a matrix_config.json in the root of the directory."
                ),
            ),
        ],
        AssetLabel.simulation_designer_image: [
            LabelRequirements(
                content_type=ContentType.png,
                is_directory=False,
                description="Circuit image used by simulation designer GUI.",
            )
        ],
        AssetLabel.circuit_visualization: [
            LabelRequirements(
                content_type=ContentType.webp,
                is_directory=False,
                description="Circuit visualization image.",
            )
        ],
        AssetLabel.node_stats: [
            LabelRequirements(
                content_type=ContentType.webp,
                is_directory=False,
                description="Circuit node statistics image.",
            )
        ],
        AssetLabel.network_stats_a: [
            LabelRequirements(
                content_type=ContentType.webp,
                is_directory=False,
                description=(
                    "Circuit network statistics image A "
                    "with global network statistics or visualizations."
                ),
            )
        ],
        AssetLabel.network_stats_b: [
            LabelRequirements(
                content_type=ContentType.webp,
                is_directory=False,
                description=(
                    "Circuit network statistics image B with pathway statistics or visualizations."
                ),
            )
        ],
        AssetLabel.circuit_morphology_pack: [
            LabelRequirements(
                content_type=ContentType.other,
                is_directory=False,
                description=(
                    "Morphologies of the circuit's biophysical neurons, simplified at several "
                    "levels of detail and cut into chunks of space, for a viewer to stream."
                ),
            )
        ],
    },
    EntityType.electrical_cell_recording: {
        AssetLabel.nwb: [
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description="Electrophysiological timeseries data.",
            ),
        ],
        AssetLabel.recording_summary: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description=(
                    "Per-protocol current amplitudes (nA), keyed by stimulus name, and the "
                    "rheobase, computed from the NWB file."
                ),
            ),
        ],
    },
    EntityType.emodel: {
        AssetLabel.emodel_optimization_output: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description=(
                    "Electrical model optimized parameters, and electrical feature: "
                    "values and scores."
                ),
            )
        ],
        AssetLabel.neuron_hoc: [
            LabelRequirements(
                content_type=ContentType.hoc,
                is_directory=False,
                description="Electrical model NEURON template.",
            )
        ],
    },
    EntityType.extracellular_recording: {
        AssetLabel.nwb: [
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description="Extracellular voltage traces, with the electrodes table.",
            ),
        ],
    },
    EntityType.optical_physiology_recording: {
        AssetLabel.nwb: [
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description=(
                    "ROI masks, fluorescence and ΔF/F traces with timestamps, "
                    "imaging plane metadata, and stimulus tables."
                ),
            ),
        ],
    },
    EntityType.generic_dataset: {
        AssetLabel.generic_dataset_files: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description="Directory with the files of the dataset, with any content.",
            ),
        ],
        AssetLabel.generic_dataset_readme: [
            LabelRequirements(
                content_type=ContentType.markdown,
                is_directory=False,
                description="Optional description of the dataset, in markdown.",
            ),
            LabelRequirements(
                content_type=ContentType.text,
                is_directory=False,
                description="Optional description of the dataset, in plain text.",
            ),
        ],
    },
    EntityType.ion_channel_model: {
        AssetLabel.neuron_mechanisms: [
            LabelRequirements(
                content_type=ContentType.mod,
                is_directory=False,
                description="Ionic mechanisms file.",
            )
        ],
        AssetLabel.ion_channel_model_figure: [
            LabelRequirements(
                content_type=ContentType.pdf,
                is_directory=False,
                description="Ionic mechanism activation protocol responses.",
            )
        ],
        AssetLabel.ion_channel_model_thumbnail: [
            LabelRequirements(
                content_type=ContentType.png,
                is_directory=False,
                description="Thumbnail showing activation protocol responses.",
            )
        ],
        AssetLabel.ion_channel_model_figure_summary_json: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Figure summary for page ordering.",
            )
        ],
    },
    EntityType.ion_channel_modeling_config: {
        AssetLabel.ion_channel_modeling_generation_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Obi-One model generation workflow configuration.",
            )
        ],
    },
    EntityType.ion_channel_modeling_campaign: {
        AssetLabel.campaign_generation_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Obi-One modeling campaign configuration.",
            )
        ],
        AssetLabel.campaign_summary: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Obi-One modeling campaign summary.",
            )
        ],
    },
    EntityType.ion_channel_recording: {
        AssetLabel.nwb: [
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description="Ion channel experimental electrophysiology recording.",
            ),
        ]
    },
    EntityType.me_type_density: {
        AssetLabel.voxel_densities: [
            LabelRequirements(
                content_type=ContentType.nrrd,
                is_directory=False,
                description="Morpho-electric cell voxel densities.",
            )
        ],
    },
    EntityType.cell_morphology: {
        AssetLabel.morphology: [
            LabelRequirements(
                content_type=ContentType.asc,
                is_directory=False,
                description="Morphology in Neurolucida ASCII format.",
            ),
            LabelRequirements(
                content_type=ContentType.swc,
                is_directory=False,
                description="Morphology in SWC format.",
            ),
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="Morphology in HDF5 format.",
            ),
        ],
        AssetLabel.morphology_with_spines: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description=(
                    "H5 file containing mesh and skeletons of spines. "
                    "Also includes soma mesh, and morphology skeleton."
                ),
            ),
        ],
        AssetLabel.cell_surface_mesh: [
            LabelRequirements(
                content_type=ContentType.gltf_binary,
                is_directory=False,
                description=("A triangle mesh describing the surface of a cell in glb format."),
            ),
        ],
    },
    EntityType.simulatable_extracellular_recording_array: {
        AssetLabel.electrode_array_weight_matrix: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description=(
                    "File with matrix of N electrodes X M weights. "
                    "Weights sum the activity of M compartments in the circuit."
                ),
            ),
        ],
        AssetLabel.electrode_array_image: [
            LabelRequirements(
                content_type=ContentType.png,
                is_directory=False,
                description=(
                    "Image representing the layout of the electrode array relative to the circuit."
                ),
            ),
        ],
        AssetLabel.electrode_locations: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="File with electrode locations.",
            )
        ],
    },
    EntityType.spike_report_file: {
        AssetLabel.spike_report: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="SONATA spike file, with the spikes of one or more node populations.",
            )
        ],
    },
    EntityType.simulation: {
        AssetLabel.custom_node_sets: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Node set groups for regions, mtypes, etc.",
            )
        ],
        AssetLabel.compartment_sets: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="SONATA compartment sets for explicit morphology locations.",
            )
        ],
        AssetLabel.replay_spikes: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="SONATA spike report used for spike replay during simulation.",
            )
        ],
        AssetLabel.simulation_generation_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Single simulation generation configuration.",
            )
        ],
        AssetLabel.sonata_simulation_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Simulation SONATA configuration.",
            )
        ],
    },
    EntityType.simulation_campaign: {
        AssetLabel.campaign_generation_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Campaign configuration.",
            )
        ],
        AssetLabel.campaign_summary: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Summary of generated campaign listing all created simulation configs.",
            )
        ],
    },
    EntityType.simulation_result: {
        AssetLabel.current_report: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="Simulation current report.",
            ),
        ],
        AssetLabel.spike_report: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="Simulation spikes report.",
            )
        ],
        AssetLabel.voltage_report: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="Simulation voltage report.",
            ),
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description="Simulation voltage report in NWB format.",
            ),
        ],
        AssetLabel.lfp_report: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="Simulation LFP report.",
            )
        ],
    },
    EntityType.single_neuron_synaptome: {
        AssetLabel.single_neuron_synaptome_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Single neuron synaptome configuration.",
            )
        ]
    },
    EntityType.single_neuron_synaptome_simulation: {
        AssetLabel.single_neuron_synaptome_simulation_data: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description=(
                    "Single neuron synaptome simulation configuration and timeseries output."
                ),
            )
        ]
    },
    EntityType.single_neuron_simulation: {
        AssetLabel.single_neuron_simulation_data: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Single neuron simulation configuration and timeseries output.",
            )
        ]
    },
    EntityType.validation_result: {
        AssetLabel.validation_result_figure: [
            LabelRequirements(
                content_type=ContentType.pdf,
                is_directory=False,
                description="Validation result figure, pdf.",
            ),
            LabelRequirements(
                content_type=ContentType.png,
                is_directory=False,
                description="Validation result figure, png (legacy).",
            ),
        ],
        AssetLabel.validation_result_details: [
            LabelRequirements(
                content_type=ContentType.text,
                is_directory=False,
                description="Log and details about the validation execution.",
            )
        ],
    },
    EntityType.em_cell_mesh: {
        AssetLabel.cell_surface_mesh: [
            LabelRequirements(
                content_type=ContentType.obj,
                is_directory=False,
                description="A triangle mesh describing the surface of a cell in obj format.",
            ),
            LabelRequirements(
                content_type=ContentType.gltf_binary,
                is_directory=False,
                description="A triangle mesh describing the surface of a cell in glb format.",
            ),
        ],
        AssetLabel.lod_mesh_block: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description="A directory containing all the LOD mesh blocks in glb format.",
            ),
        ],
    },
    EntityType.research_log: {
        AssetLabel.research_log_document: [
            LabelRequirements(
                content_type=ContentType.markdown,
                is_directory=False,
                description="Logbook of the research session, in markdown.",
                is_replaceable=True,
            )
        ],
        AssetLabel.research_log_files: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description="Optional directory with the files referenced by the logbook.",
                is_appendable=True,
            )
        ],
    },
    EntityType.skeletonization_campaign: {
        AssetLabel.campaign_generation_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Skeletonization campaign configuration.",
            )
        ],
    },
    EntityType.skeletonization_config: {
        AssetLabel.skeletonization_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Single skeletonization configuration.",
            )
        ],
    },
    EntityType.task_config: {
        AssetLabel.task_config: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Generic task configuration.",
            )
        ],
    },
}
ALLOWED_ASSET_LABELS_PER_ENTITY |= {
    k: None for k in EntityType if k not in ALLOWED_ASSET_LABELS_PER_ENTITY
}


ALLOWED_ASSET_LABELS_PER_TASK_RESULT = {
    TaskResultType.circuit_simulation__result: ALLOWED_ASSET_LABELS_PER_ENTITY[
        EntityType.simulation_result
    ],
    TaskResultType.circuit_extraction__circuit: ALLOWED_ASSET_LABELS_PER_ENTITY[EntityType.circuit],
    TaskResultType.ion_channel_modeling__result: ALLOWED_ASSET_LABELS_PER_ENTITY[
        EntityType.ion_channel_modeling_campaign
    ],
    TaskResultType.skeletonization__morphology: ALLOWED_ASSET_LABELS_PER_ENTITY[
        EntityType.cell_morphology
    ],
    TaskResultType.ion_channel_simulation__result: ALLOWED_ASSET_LABELS_PER_ENTITY[
        EntityType.simulation_result
    ],
    TaskResultType.em_synapse_mapping__result: None,
    TaskResultType.aind_ephys_preprocessing__result: {
        AssetLabel.task_result: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "AIND ephys preprocessing output: SpikeInterface binary folders of the "
                    "preprocessed recordings, the files that reload them and motion estimates."
                ),
            )
        ],
        AssetLabel.nwb: [
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description="Preprocessed extracellular recording in NWB format.",
            )
        ],
    },
    TaskResultType.aind_ephys_spikesorting__result: {
        AssetLabel.task_result: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "Output of AIND ephys spike sorting and the steps after it: SpikeInterface "
                    "sortings, sorting analyzers and unit labels."
                ),
            )
        ],
        AssetLabel.nwb: [
            LabelRequirements(
                content_type=ContentType.nwb,
                is_directory=False,
                description="Sorted units in NWB format.",
            )
        ],
    },
    TaskResultType.extracellular_recording_weights_calculation__result: ALLOWED_ASSET_LABELS_PER_ENTITY[  # ruff:ignore[line-too-long]
        EntityType.simulatable_extracellular_recording_array
    ],
    TaskResultType.mesh_lod_generation__result: ALLOWED_ASSET_LABELS_PER_ENTITY[
        EntityType.em_cell_mesh
    ],
    TaskResultType.efeature_extraction__result: {
        AssetLabel.efeature_extraction_features: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="Extracted e-features JSON (FitnessCalculatorConfiguration).",
            ),
        ],
        AssetLabel.efeature_extraction_figures: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description=(
                    "Directory of per-protocol/per-feature PDF extraction"
                    " figures with manifest.json."
                ),
            ),
        ],
        AssetLabel.efeature_extraction_cells: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="BluePyEfe cells data as HDF5.",
            ),
        ],
        AssetLabel.efeature_extraction_protocols: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="BluePyEfe protocols data as HDF5.",
            ),
        ],
    },
    TaskResultType.emodel_optimization__result: {
        AssetLabel.emodel_optimisation_checkpoint: [
            LabelRequirements(
                content_type=ContentType.h5,
                is_directory=False,
                description="EModel optimisation output checkpoint.",
            )
        ],
        AssetLabel.emodel_analysis_figures: [
            LabelRequirements(
                content_type=None,
                is_directory=True,
                description="EModel analysis generated figures.",
            )
        ],
        AssetLabel.emodel_analysis_summary: [
            LabelRequirements(
                content_type=ContentType.json,
                is_directory=False,
                description="EModel analysis generated final.json output.",
            )
        ],
    },
    TaskResultType.optimized_emodel_analysis_validation__result: ALLOWED_ASSET_LABELS_PER_ENTITY[
        EntityType.validation_result
    ],
    TaskResultType.circuit_synaptic_physiology_assignment__result: None,
}


class CircuitBuildCategory(StrEnum):
    """Information about how/from what source a circuit was built.

    - computational_model: Any type of data-driven or statistical model
    - em_reconstruction: Reconstruction from EM
    (More categories may be added later, if needed).
    """

    computational_model = auto()
    em_reconstruction = auto()


class CircuitScale(StrEnum):
    """Scale of the circuit.

    - single: Single neuron + extrinsic connectivity
    - pair: Two connected neurons + intrinsic connectivity + extrinsic connectivity
    - small: Small microcircuit (3-20 neurons) + intrinsic connectivity + extrinsic connectivity;
      usually containing specific connectivity motifs
    - microcircuit: Any circuit larger than 20 neurons but not being a region, system, or
      whole-brain circuit; may be atlas-based or not
    - region: Atlas-based continuous volume of an entire brain region or a set of continuous
      sub-regions
    - system: Non-continuous circuit consisting of at least two microcircuits/regions that are
      connected by inter-region connectivity
    - whole_brain: Circuit representing an entire brain.
    """

    single = auto()
    pair = auto()
    small = auto()
    microcircuit = auto()
    region = auto()
    system = auto()
    whole_brain = auto()


class PublicationType(StrEnum):
    """The type of of the relation between publication and a scientific artifact.

    entity_source: The artefact is published with this publication.
    component_source: The publication is used to generate the artifact.
    application: The publication uses the artifact.
    """

    entity_source = auto()
    component_source = auto()
    application = auto()


class ExternalSource(StrEnum):
    """External sources that can be used for external urls."""

    channelpedia = auto()
    modeldb = auto()
    icgenealogy = auto()


class ExternalSourceInfo(TypedDict):
    """Additional information for the external source."""

    name: str
    allowed_url: str


EXTERNAL_SOURCE_INFO: dict[ExternalSource, ExternalSourceInfo] = {
    ExternalSource.channelpedia: {
        "name": "Channelpedia",
        "allowed_url": "https://channelpedia.epfl.ch/",
    },
    ExternalSource.icgenealogy: {
        "name": "ICGenealogy",
        "allowed_url": "https://icg.neurotheory.ox.ac.uk/",
    },
    ExternalSource.modeldb: {
        "name": "ModelDB",
        "allowed_url": "https://modeldb.science/",
    },
}


class EMCellMeshType(StrEnum):
    """How an EM cell mesh was created.

    static: The mesh was precomputed at a given level of detail.
    dynamic: The mesh was dynamically generated at query time.
    """

    static = auto()
    dynamic = auto()


class EMCellMeshGenerationMethod(StrEnum):
    """The algorithm generating the mesh from a volume.

    marching_cubes: The marching cubes algorithm.
    """

    marching_cubes = auto()


class AnalysisScale(StrEnum):
    """Rough scale that an activity takes place in. Note: Not equal to CircuitScale."""

    subcellular = auto()
    cellular = auto()
    circuit = auto()
    system = auto()


class ExecutorType(StrEnum):
    single_node_job = auto()
    distributed_job = auto()
    jupyter_notebook = auto()


class TargetSimulator(StrEnum):
    """Target simulator values as used in libsonata.

    See: https://sonata-extension.readthedocs.io/en/latest/sonata_config.html#target-simulator

    Ensure the list is in alphabetical order to guarantee correct ordering.
    """

    brian2 = "Brian2"
    coreneuron = "CORENEURON"
    learning_engine = "LearningEngine"
    nest = "NEST"
    neuron = "NEURON"


class ElectrodeType(StrEnum):
    neuropixels_v1 = auto()
    neuropixels_v2 = auto()
    neuropixels_ultra = auto()
    custom = auto()
