"""Migrate legacy ion channel modeling to task configs

Revision ID: 665dc1239b19
Revises: 8e04365cb3eb
Create Date: 2026-12-21 14:49:39.952070

Converts the legacy ion channel modeling campaigns, configs, config generations and executions in
place into task_config and task_activity rows with the same ids. The legacy subtype rows are kept
in _legacy_ion_channel_modeling_backup for the downgrade. Assets are not touched.
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

# revision identifiers, used by Alembic.
revision: str = "665dc1239b19"
down_revision: Union[str, None] = "8e04365cb3eb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BACKUP = "_legacy_ion_channel_modeling_backup"

UPGRADE = [
    """
    LOCK TABLE ion_channel_modeling_campaign, ion_channel_modeling_config,
               ion_channel_recording__ion_channel_modeling_campaign,
               ion_channel_modeling_config_generation, ion_channel_modeling_execution
    IN EXCLUSIVE MODE
    """,
    f"""
    CREATE TABLE {BACKUP} (
      id uuid PRIMARY KEY,
      kind text NOT NULL,
      row jsonb NOT NULL,
      recording_ids uuid[] NOT NULL DEFAULT '{{}}'
    )
    """,
    f"""
    INSERT INTO {BACKUP} (id, kind, row, recording_ids)
    SELECT c.id, 'campaign', to_jsonb(c),
           ARRAY(SELECT r.ion_channel_recording_id
                 FROM ion_channel_recording__ion_channel_modeling_campaign r
                 WHERE r.ion_channel_modeling_campaign_id = c.id)
    FROM ion_channel_modeling_campaign c
    """,
    f"""
    INSERT INTO {BACKUP} (id, kind, row)
    SELECT id, 'config', to_jsonb(c) FROM ion_channel_modeling_config c
    """,
    f"""
    INSERT INTO {BACKUP} (id, kind, row)
    SELECT id, 'config_generation', to_jsonb(g) FROM ion_channel_modeling_config_generation g
    """,
    f"""
    INSERT INTO {BACKUP} (id, kind, row)
    SELECT id, 'execution', to_jsonb(e) FROM ion_channel_modeling_execution e
    """,
    """
    INSERT INTO task_config (id, task_config_type, meta, task_config_generator_id,
                             name, description, description_vector)
    SELECT id, 'ion_channel_modeling__campaign',
           jsonb_build_object('scan_parameters', scan_parameters), NULL,
           name, description, description_vector
    FROM ion_channel_modeling_campaign
    """,
    """
    INSERT INTO entity__task_config (entity_id, task_config_id)
    SELECT ion_channel_recording_id, ion_channel_modeling_campaign_id
    FROM ion_channel_recording__ion_channel_modeling_campaign
    """,
    """
    INSERT INTO task_config (id, task_config_type, meta, task_config_generator_id,
                             name, description, description_vector)
    SELECT c.id, 'ion_channel_modeling__config',
           jsonb_build_object(
             'scan_parameters', c.scan_parameters,
             'scan_multi_dim_index', COALESCE((
               SELECT jsonb_object_agg(sp.key, pos.ord - 1)
               FROM jsonb_each(c.scan_parameters) sp
               JOIN LATERAL (
                 SELECT v.ord
                 FROM jsonb_array_elements(
                        CASE WHEN jsonb_typeof(p.scan_parameters -> sp.key) = 'array'
                             THEN p.scan_parameters -> sp.key ELSE '[]'::jsonb END
                      ) WITH ORDINALITY AS v(value, ord)
                 WHERE v.value = sp.value
                 ORDER BY v.ord
                 LIMIT 1
               ) pos ON TRUE
             ), '{}'::jsonb)
           ),
           c.ion_channel_modeling_campaign_id,
           c.name, c.description, c.description_vector
    FROM ion_channel_modeling_config c
    JOIN ion_channel_modeling_campaign p ON p.id = c.ion_channel_modeling_campaign_id
    """,
    """
    INSERT INTO entity__task_config (entity_id, task_config_id)
    SELECT r.ion_channel_recording_id, c.id
    FROM ion_channel_modeling_config c
    JOIN ion_channel_recording__ion_channel_modeling_campaign r
      ON r.ion_channel_modeling_campaign_id = c.ion_channel_modeling_campaign_id
    """,
    """
    INSERT INTO task_activity (id, task_activity_type, executor, execution_id)
    SELECT id, 'ion_channel_modeling__config_generation', NULL, NULL
    FROM ion_channel_modeling_config_generation
    """,
    """
    INSERT INTO task_activity (id, task_activity_type, executor, execution_id)
    SELECT id, 'ion_channel_modeling__execution', executor, execution_id
    FROM ion_channel_modeling_execution
    """,
    f"""
    UPDATE entity e SET type = 'task_config'
    FROM {BACKUP} b
    WHERE e.id = b.id AND b.kind IN ('campaign', 'config')
    """,
    f"""
    UPDATE activity a SET type = 'task_activity'
    FROM {BACKUP} b
    WHERE a.id = b.id AND b.kind IN ('config_generation', 'execution')
    """,
    "DELETE FROM ion_channel_modeling_config",
    "DELETE FROM ion_channel_modeling_campaign",
    "DELETE FROM ion_channel_modeling_config_generation",
    "DELETE FROM ion_channel_modeling_execution",
]

DOWNGRADE = [
    f"""
    DO $$
    BEGIN
      IF EXISTS (
        SELECT 1 FROM task_config t
        WHERE t.task_config_generator_id IN (SELECT id FROM {BACKUP})
          AND t.id NOT IN (SELECT id FROM {BACKUP})
      ) OR EXISTS (
        SELECT 1 FROM usage u
        WHERE u.usage_entity_id IN (SELECT id FROM {BACKUP} WHERE kind = 'config')
          AND u.usage_activity_id NOT IN (SELECT id FROM {BACKUP})
      ) THEN
        RAISE EXCEPTION 'migrated ion channel campaigns have new configs or runs; downgrade refused';
      END IF;
    END $$
    """,
    f"""
    INSERT INTO ion_channel_modeling_campaign
    SELECT (jsonb_populate_record(NULL::ion_channel_modeling_campaign, b.row)).*
    FROM {BACKUP} b
    JOIN entity p ON p.id = b.id
    WHERE b.kind = 'campaign'
    """,
    f"""
    INSERT INTO ion_channel_recording__ion_channel_modeling_campaign
      (ion_channel_recording_id, ion_channel_modeling_campaign_id)
    SELECT r.id, c.id
    FROM {BACKUP} b
    JOIN ion_channel_modeling_campaign c ON c.id = b.id
    JOIN ion_channel_recording r ON r.id = ANY(b.recording_ids)
    WHERE b.kind = 'campaign'
    """,
    f"""
    INSERT INTO ion_channel_modeling_config
    SELECT (jsonb_populate_record(NULL::ion_channel_modeling_config, b.row)).*
    FROM {BACKUP} b
    JOIN entity p ON p.id = b.id
    WHERE b.kind = 'config'
    """,
    f"""
    INSERT INTO ion_channel_modeling_config_generation
    SELECT (jsonb_populate_record(NULL::ion_channel_modeling_config_generation, b.row)).*
    FROM {BACKUP} b
    JOIN activity p ON p.id = b.id
    WHERE b.kind = 'config_generation'
    """,
    f"""
    INSERT INTO ion_channel_modeling_execution
    SELECT (jsonb_populate_record(NULL::ion_channel_modeling_execution, b.row)).*
    FROM {BACKUP} b
    JOIN activity p ON p.id = b.id
    WHERE b.kind = 'execution'
    """,
    f"""
    DELETE FROM task_config
    WHERE id IN (SELECT id FROM {BACKUP} WHERE kind IN ('campaign', 'config'))
    """,
    f"""
    DELETE FROM task_activity
    WHERE id IN (SELECT id FROM {BACKUP} WHERE kind IN ('config_generation', 'execution'))
    """,
    f"""
    UPDATE entity e SET type = ('ion_channel_modeling_' || b.kind)::entitytype
    FROM {BACKUP} b
    WHERE e.id = b.id AND b.kind IN ('campaign', 'config')
    """,
    f"""
    UPDATE activity a SET type = ('ion_channel_modeling_' || b.kind)::activitytype
    FROM {BACKUP} b
    WHERE a.id = b.id AND b.kind IN ('config_generation', 'execution')
    """,
    f"DROP TABLE {BACKUP}",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(text(statement))
