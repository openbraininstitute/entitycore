# Migrate legacy ion channel modeling rows to task configs

- Status: Draft
- Date: 2026-12-21
- Author: @pgetta
- Issues:
- Pull requests:

## Context

Ion channel model building first used its own types: the entities `IonChannelModelingCampaign` and `IonChannelModelingConfig`, and the activities `IonChannelModelingConfigGeneration` and `IonChannelModelingExecution`. Builds now use the generic task types: `TaskConfig` with `task_config_type` `ion_channel_modeling__campaign` or `ion_channel_modeling__config`, and `TaskActivity` with `ion_channel_modeling__config_generation` or `ion_channel_modeling__execution`. New builds create only task rows, and clients read only those, so builds made with the legacy types no longer show next to the new ones. The models they produced are still there, but not where users look for their builds.

The goal is that users find their old builds where they find the new ones, with the same ids, names, dates, creators, provenance and files.

In scope:

- The legacy rows: campaigns, configs, their recording links, config generations and executions.

Out of scope:

- Files. The legacy JSON files stay on their rows. An operator uploads a converted `task_config` file next to each one through the admin API after the deploy, and removes the legacy files later.
- Dropping the legacy tables, routes, schemas and enum values. A cleanup revision does it once the legacy files are gone.

## Decision

One Alembic revision converts the rows in place, in one transaction.

| Legacy row | Becomes |
|---|---|
| campaign | `task_config` `ion_channel_modeling__campaign`, `meta = {scan_parameters}`, no generator, inputs = its linked recordings |
| config | `task_config` `ion_channel_modeling__config`, `meta = {scan_parameters, scan_multi_dim_index}`, generator = its campaign, inputs = the campaign's recordings |
| config generation | `task_activity` `ion_channel_modeling__config_generation` |
| execution | `task_activity` `ion_channel_modeling__execution`, `executor` and `execution_id` copied |

| Choice | Why |
|---|---|
| The upgrade first locks the legacy tables against writes; reads go on. Only the rows it backed up are retyped. | During a rolling deploy, old pods still serve the legacy routes. A legacy row written while the upgrade runs would otherwise be retyped or deleted without a backup. |
| The ids stay. `entity.type` and `activity.type` are updated in place, the subtype rows move to the task tables. | The `entity` and `activity` rows, `usage`, `generation`, assets, contributions and dates don't change. Every reference to an old id keeps working, including the provenance of the models the runs produced. |
| `scan_multi_dim_index` is the 0-based position of the config's value in the campaign's list, per parameter. | It is what new configs store. A config whose value isn't in the list gets no index for that parameter. |
| A config's inputs are its campaign's recordings. | New configs list the recordings they fit. The legacy config has no link of its own. |
| The legacy subtype rows are kept as `jsonb` in `_legacy_ion_channel_modeling_backup` (`id`, `kind`, `row`, `recording_ids`). The leading underscore keeps autogenerate from proposing to drop it. | The downgrade needs the rows the upgrade deletes. One table with the row as `jsonb` replaces a copy of each legacy table, and `jsonb_populate_record` restores them column for column. |
| The downgrade refuses when a new config or run hangs off a migrated campaign or config, and skips rows deleted since the upgrade. | Undoing would lose the new work, or hit a foreign key on a row that no longer exists. |
| Assets are not touched. | Listing and downloading through the task-config routes don't check labels, so the legacy files stay readable. New files on migrated rows use the `task_config` label, as on new configs. |

## Alternatives considered

- Create new task configs through the admin API and delete the legacy rows. The ids change, so every reference to an old id, the models' provenance and the assets would have to be rewritten, and the dates and creators set by hand.
- Convert at read time in each client. Every client keeps the legacy shape and the legacy routes forever.
- A script that writes to the database directly, project by project. It needs write access outside migrations, has no single transaction and no tested undo. The revision has both, and the per-project control matters for the files, which the admin API step handles project by project.

## Consequences

- After the upgrade the legacy routes list nothing and return 404 for migrated ids. Clients that still call them see no builds.
- Migrated configs list all the campaign's recordings as inputs.
- The downgrade restores the migrated rows as they were at the upgrade, so later edits to them (name, description, inputs) are lost.

## Follow-ups

- Operator step: upload a converted `task_config` file next to each legacy file, then remove the legacy files.
- Cleanup revision: drop the backup table, the legacy tables, routes, schemas and enum values, and the test of this revision (it seeds through the legacy routes).
- entitysdk: remove the legacy models and routes.
