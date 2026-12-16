from app.db.delete_rules import (
    DELETE_RULES,
    EXECUTION_ACTIVITY_TYPES,
    EXECUTION_TASK_ACTIVITY_TYPES,
    TRACKED_TABLES,
    DeleteRule,
    foreign_key_edges,
)
from app.db.model import Base
from app.db.types import ActivityType, TaskActivityType

NON_EXECUTION_ACTIVITY_TYPES = {
    ActivityType.simulation_generation,
    ActivityType.validation,
    ActivityType.calibration,
    ActivityType.ion_channel_modeling_config_generation,
    ActivityType.skeletonization_config_generation,
    ActivityType.task_activity,
}

NON_EXECUTION_TASK_ACTIVITY_TYPES = {
    TaskActivityType.circuit_simulation__config_generation,
    TaskActivityType.circuit_extraction__config_generation,
    TaskActivityType.ion_channel_modeling__config_generation,
    TaskActivityType.skeletonization__config_generation,
    TaskActivityType.ion_channel_simulation__config_generation,
    TaskActivityType.em_synapse_mapping__config_generation,
    TaskActivityType.aind_ephys_preprocessing__config_generation,
    TaskActivityType.aind_ephys_spikesorting__config_generation,
    TaskActivityType.extracellular_recording_weights_calculation__config_generation,
    TaskActivityType.mesh_lod_generation__config_generation,
    TaskActivityType.efeature_extraction__config_generation,
    TaskActivityType.emodel_optimization__config_generation,
    TaskActivityType.optimized_emodel_analysis_validation__config_generation,
    TaskActivityType.circuit_synaptic_physiology_assignment__config_generation,
    TaskActivityType.circuit_simplification__config_generation,
    TaskActivityType.circuit_single_build__config_generation,
    TaskActivityType.memodel_build__config_generation,
    TaskActivityType.memodel_validation__config_generation,
}


def test_every_foreign_key_has_a_rule():
    """Fail when a foreign key to an entity or activity table has no delete rule."""
    keys = [edge.key for edge in foreign_key_edges()]
    assert len(keys) == len(set(keys))
    missing = sorted(set(keys) - set(DELETE_RULES))
    stale = sorted(set(DELETE_RULES) - set(keys))
    assert not missing, f"Foreign keys without a rule in DELETE_RULES: {missing}"
    assert not stale, f"Rules in DELETE_RULES without a foreign key: {stale}"


def test_block_and_owned_edges_know_their_referrer():
    for edge in foreign_key_edges():
        if DELETE_RULES[edge.key] in {DeleteRule.block, DeleteRule.owned}:
            assert edge.referrer is not None, edge.key


def test_owned_edges_come_from_entity_tables():
    for edge in foreign_key_edges():
        if DELETE_RULES[edge.key] == DeleteRule.owned:
            assert edge.referrer is not None
            assert edge.referrer.name == "id", edge.key


def test_association_relationships_leave_the_rows_to_the_database():
    """Fail when a relationship would delete association rows the database already cascades.

    The delete removes its rows across several flushes: the ORM would find fewer association rows
    than it loaded, and refuse the delete.
    """
    for mapper in Base.registry.mappers:
        for relationship in mapper.relationships:
            if (
                relationship.secondary is not None
                and relationship.parent is mapper
                and not relationship.viewonly
                and relationship.mapper.class_.__tablename__ in TRACKED_TABLES
            ):
                assert relationship.passive_deletes, str(relationship)


def test_activity_types_are_classified():
    """Fail when a new activity type isn't classified as execution or not."""
    groups = [EXECUTION_ACTIVITY_TYPES, NON_EXECUTION_ACTIVITY_TYPES]
    assert sum(len(group) for group in groups) == len(ActivityType)
    assert set().union(*groups) == set(ActivityType)


def test_task_activity_types_are_classified():
    """Fail when a new task activity type isn't classified as execution or not."""
    groups = [EXECUTION_TASK_ACTIVITY_TYPES, NON_EXECUTION_TASK_ACTIVITY_TYPES]
    assert sum(len(group) for group in groups) == len(TaskActivityType)
    assert set().union(*groups) == set(TaskActivityType)
