"""What happens to the rows pointing at an entity or activity when it's deleted with its dependents.

See `docs/design/2026-12-entity-delete-plan.md`.
"""

import functools
from dataclasses import dataclass
from enum import StrEnum, auto

import sqlalchemy as sa

from app.db.model import Activity, Base, Entity
from app.db.types import ActivityType, TaskActivityType


class DeleteRule(StrEnum):
    """Class of a foreign key pointing at an entity or activity table.

    - owned: the referencing row is deleted with its target and listed in the plan.
    - block: a referencing row outside the deleted set prevents the delete.
    - row: a link or annotation row, removed by the database or the ORM with its target.
    - provenance: a usage or generation row, handled by the generating runs and sweep rules.
    - config_input: an input of a task config, handled by the sweep rule.
    - config_generator: the campaign of a task config, handled by the sweep rule.
    """

    owned = auto()
    block = auto()
    row = auto()
    provenance = auto()
    config_input = auto()
    config_generator = auto()


DELETE_RULES: dict[tuple[str, str], DeleteRule] = {
    ("analysis_notebook_execution", "analysis_notebook_environment_id"): DeleteRule.block,
    ("analysis_notebook_execution", "analysis_notebook_template_id"): DeleteRule.block,
    ("annotation", "entity_id"): DeleteRule.row,
    ("asset", "entity_id"): DeleteRule.row,
    ("brain_atlas_region", "brain_atlas_id"): DeleteRule.block,
    ("cell_morphology", "cell_morphology_protocol_id"): DeleteRule.block,
    ("circuit", "atlas_id"): DeleteRule.block,
    ("circuit", "root_circuit_id"): DeleteRule.block,
    ("contribution", "entity_id"): DeleteRule.row,
    ("derivation", "generated_id"): DeleteRule.row,
    ("derivation", "used_id"): DeleteRule.block,
    ("electrical_recording_stimulus", "recording_id"): DeleteRule.owned,
    ("em_cell_mesh", "em_dense_reconstruction_dataset_id"): DeleteRule.block,
    ("em_cell_mesh__skeletonization_campaign", "em_cell_mesh_id"): DeleteRule.block,
    ("em_cell_mesh__skeletonization_campaign", "skeletonization_campaign_id"): DeleteRule.row,
    ("emodel", "exemplar_morphology_id"): DeleteRule.block,
    ("entity__task_config", "entity_id"): DeleteRule.config_input,
    ("entity__task_config", "task_config_id"): DeleteRule.row,
    ("etype_classification", "entity_id"): DeleteRule.row,
    ("experimental_bouton_density", "subject_id"): DeleteRule.block,
    ("experimental_neuron_density", "subject_id"): DeleteRule.block,
    ("experimental_synapses_per_connection", "subject_id"): DeleteRule.block,
    ("generation", "generation_activity_id"): DeleteRule.row,
    ("generation", "generation_entity_id"): DeleteRule.provenance,
    ("generic_dataset", "subject_id"): DeleteRule.block,
    ("ion_channel_model__emodel", "emodel_id"): DeleteRule.row,
    ("ion_channel_model__emodel", "ion_channel_model_id"): DeleteRule.block,
    ("ion_channel_modeling_config", "ion_channel_modeling_campaign_id"): DeleteRule.block,
    (
        "ion_channel_recording__ion_channel_modeling_campaign",
        "ion_channel_modeling_campaign_id",
    ): DeleteRule.row,
    (
        "ion_channel_recording__ion_channel_modeling_campaign",
        "ion_channel_recording_id",
    ): DeleteRule.block,
    ("measurement_annotation", "entity_id"): DeleteRule.row,
    ("measurement_record", "entity_id"): DeleteRule.row,
    ("memodel", "emodel_id"): DeleteRule.block,
    ("memodel", "morphology_id"): DeleteRule.block,
    ("memodel_calibration_result", "calibrated_entity_id"): DeleteRule.owned,
    ("mtype_classification", "entity_id"): DeleteRule.row,
    ("scientific_artifact", "subject_id"): DeleteRule.block,
    ("scientific_artifact_external_url_link", "scientific_artifact_id"): DeleteRule.row,
    ("scientific_artifact_publication_link", "scientific_artifact_id"): DeleteRule.row,
    ("simulatable_extracellular_recording_array", "circuit_id"): DeleteRule.block,
    (
        "simulatable_extracellular_recording_array__simulation",
        "simulatable_extracellular_recording_array_id",
    ): DeleteRule.block,
    ("simulatable_extracellular_recording_array__simulation", "simulation_id"): DeleteRule.row,
    ("simulation", "entity_id"): DeleteRule.block,
    ("simulation", "simulation_campaign_id"): DeleteRule.block,
    ("simulation_campaign", "entity_id"): DeleteRule.block,
    ("simulation_result", "simulation_id"): DeleteRule.block,
    ("single_neuron_simulation", "me_model_id"): DeleteRule.block,
    ("single_neuron_synaptome", "me_model_id"): DeleteRule.block,
    ("single_neuron_synaptome_simulation", "synaptome_id"): DeleteRule.block,
    ("skeletonization_config", "em_cell_mesh_id"): DeleteRule.block,
    ("skeletonization_config", "skeletonization_campaign_id"): DeleteRule.block,
    ("spike_report_file", "circuit_id"): DeleteRule.block,
    ("task_config", "task_config_generator_id"): DeleteRule.config_generator,
    ("usage", "usage_activity_id"): DeleteRule.row,
    ("usage", "usage_entity_id"): DeleteRule.provenance,
    ("validation_result", "validated_entity_id"): DeleteRule.owned,
}

EXECUTION_ACTIVITY_TYPES: frozenset[ActivityType] = frozenset(
    {
        ActivityType.analysis_notebook_execution,
        ActivityType.ion_channel_modeling_execution,
        ActivityType.simulation_execution,
        ActivityType.skeletonization_execution,
    }
)
"""Activity types, other than `task_activity`, that execute a configuration and produce outputs."""

EXECUTION_TASK_ACTIVITY_TYPES: frozenset[TaskActivityType] = frozenset(
    {
        TaskActivityType.circuit_simulation__execution,
        TaskActivityType.circuit_extraction__execution,
        TaskActivityType.ion_channel_modeling__execution,
        TaskActivityType.skeletonization__execution,
        TaskActivityType.ion_channel_simulation__execution,
        TaskActivityType.em_synapse_mapping__execution,
        TaskActivityType.aind_ephys_preprocessing__execution,
        TaskActivityType.aind_ephys_spikesorting__execution,
        TaskActivityType.extracellular_recording_weights_calculation__execution,
        TaskActivityType.mesh_lod_generation__execution,
        TaskActivityType.efeature_extraction__execution,
        TaskActivityType.emodel_optimization__execution,
        TaskActivityType.optimized_emodel_analysis_validation__execution,
        TaskActivityType.circuit_synaptic_physiology_assignment__execution,
        TaskActivityType.circuit_simplification__execution,
        TaskActivityType.circuit_single_build__execution,
        TaskActivityType.memodel_build__execution,
        TaskActivityType.memodel_validation__execution,
        TaskActivityType.em_cell_mesh_conversion__execution,
    }
)
"""Task activity types that execute a task config, as opposed to generating the configs."""


def _subclass_tables(root: type) -> set[str]:
    tables = set()
    stack = list(root.__subclasses__())
    while stack:
        cls = stack.pop()
        stack.extend(cls.__subclasses__())
        table = cls.__dict__.get("__table__")
        if isinstance(table, sa.Table):
            tables.add(table.name)
    return tables


ENTITY_TABLES: frozenset[str] = frozenset({"entity"} | _subclass_tables(Entity))
ACTIVITY_TABLES: frozenset[str] = frozenset({"activity"} | _subclass_tables(Activity))


@dataclass(frozen=True, kw_only=True)
class ForeignKeyEdge:
    """A foreign key pointing at an entity or activity table.

    `referrer` is the column holding the id of the entity or activity that points at the target:
    the `id` of an entity or activity table, or the other side of an association table. It's None
    for tables that point at an entity without being attached to another one (e.g. `asset`).
    """

    table: sa.Table
    column: sa.Column
    target_table: str
    referrer: sa.Column | None

    @property
    def key(self) -> tuple[str, str]:
        return self.table.name, self.column.name


def _referrer_column(table: sa.Table, column: sa.Column) -> sa.Column | None:
    if table.name in ENTITY_TABLES | ACTIVITY_TABLES:
        return table.c.id
    others = [
        fk.parent
        for fk in table.foreign_keys
        if fk.parent is not column and fk.column.table.name in ENTITY_TABLES | ACTIVITY_TABLES
    ]
    return others[0] if len(others) == 1 else None


@functools.cache
def foreign_key_edges() -> tuple[ForeignKeyEdge, ...]:
    """Return the foreign keys pointing at an entity or activity table.

    The `id` primary keys of the joined subtype tables are excluded: they are the inheritance link
    to the `entity` or `activity` row, not a reference.
    """
    tracked = ENTITY_TABLES | ACTIVITY_TABLES
    edges = []
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            target_table = fk.column.table.name
            if target_table not in tracked:
                continue
            column = fk.parent
            if column.primary_key and column.name == "id" and table.name in tracked:
                continue
            edges.append(
                ForeignKeyEdge(
                    table=table,
                    column=column,
                    target_table=target_table,
                    referrer=_referrer_column(table, column),
                )
            )
    return tuple(sorted(edges, key=lambda edge: edge.key))


def edges_by_rule(rule: DeleteRule) -> list[ForeignKeyEdge]:
    return [edge for edge in foreign_key_edges() if DELETE_RULES.get(edge.key) == rule]


@functools.cache
def orm_association_owners() -> tuple[tuple[sa.Column, sa.Column], ...]:
    """Return the association rows that the ORM deletes itself when their owner is deleted.

    Each pair is (column pointing at the owner, column pointing at the other side). The owner must
    be deleted before the other side: otherwise the database cascade removes the rows first, and
    the ORM finds fewer rows than it loaded.
    """
    pairs = []
    for mapper in Base.registry.mappers:
        for relationship in mapper.relationships:
            if (
                relationship.secondary is None
                or relationship.viewonly
                or relationship.passive_deletes
                or relationship.parent is not mapper
            ):
                continue
            owner = [column for _, column in relationship.synchronize_pairs]
            other = [column for _, column in relationship.secondary_synchronize_pairs or []]
            if len(owner) == 1 and len(other) == 1:
                pairs.append((owner[0], other[0]))
    return tuple(sorted(pairs, key=lambda pair: (pair[0].table.name, pair[0].name)))
