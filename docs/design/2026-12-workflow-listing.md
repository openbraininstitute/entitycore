# Listing of the workflows across types

- Status: Implemented
- Date: 2026-12-10
- Author: @GianlucaFicarelli
- Issues:
- Pull requests: [#794](https://github.com/openbraininstitute/entitycore/pull/794), [#795](https://github.com/openbraininstitute/entitycore/pull/795), [#796](https://github.com/openbraininstitute/entitycore/pull/796)

## Context

The Workflows page of the web app lists the workflow runs of a project in a table, one workflow type at a time: the user selects a category (Build, Simulate, Extract, ...) and a type, and the app calls the endpoint of that type, e.g. `/task-config?task_config_type=memodel_build__campaign` or `/simulation-campaign?circuit__scale=microcircuit`. The new page shows all the workflows in one table, with the category and the type as filters. That needs one endpoint: merging the results of several endpoints in the client can't paginate or sort them consistently.

A workflow run is represented by one of two entities:

- a `TaskConfig` "campaign", for the workflows using the generic task pattern (`TaskConfig`, `TaskActivity`, `TaskResult`). Its `task_config_type` names the workflow (e.g. `circuit_extraction__campaign`). The campaign generates one child `TaskConfig` per scan coordinate (e.g. `circuit_extraction__config`), each executed by a `TaskActivity`.
- a `SimulationCampaign`, for the simulations. It generates one `Simulation` per scan coordinate, each executed by a `SimulationExecution`. The simulated entity (`SimulationCampaign.entity_id`) is a circuit, an ME-model or an ion channel model.

### In scope

- `TaskConfig`s whose type is a `__campaign` type, and the `__config` types of workflows without a campaign type (today only `em_cell_mesh_conversion__config`, a run without scan), restricted to the types the web app supports (see Workflow type).
- `SimulationCampaign`s of a circuit, an ME-model or an ion channel model, restricted to the circuit scales the web app supports (see Workflow type).

### Excluded

- Legacy workflows, superseded by the task pattern or by `SimulationCampaign`, and not shown on the new page:
  - `single_neuron_simulation` and `single_neuron_synaptome_simulation` (425 and 262 rows in production), superseded by the simulation campaigns of ME-models and of single neuron circuits.
  - `single_neuron_synaptome`, a model built outside of any workflow.
  - `ion_channel_modeling_campaign` and `ion_channel_modeling_config` (382 and 361 rows in production, none created after 2026-09-30), superseded by `ion_channel_modeling__campaign`.
  - `skeletonization_campaign` and `skeletonization_config`, without rows in staging and production, superseded by `skeletonization__campaign`.
- The child `__config` task configs: they are the scan coordinates of a campaign, not separate runs.
- Simulation campaigns of other entity types. They are data errors: 3 in production (on 2 e-models and 1 single neuron synaptome), and 3 in staging (1 on a single neuron synaptome and 2 on task configs).

Removing the legacy models is a separate change.

## Decision

### Endpoint

`GET /entity/workflow-run`, read-only, with the authorization of the other list endpoints: the public rows and the rows of the project in the headers. There is no admin route. The route is under `/entity` because a workflow isn't a new resource: each row is an existing entity, with its own endpoint for reading, updating and deleting it.

### Workflow type

Each row has a `workflow_type`, which the client maps to a category and a type:

- the `task_config_type` of a task config, e.g. `circuit_extraction__campaign`;
- `simulation_campaign__circuit__<scale of the circuit>` for a simulation campaign of a circuit, e.g. `simulation_campaign__circuit__microcircuit`;
- `simulation_campaign__<type of the simulated entity>` for the other simulation campaigns: `simulation_campaign__memodel` or `simulation_campaign__ion_channel_model`.

The values are built from existing enum values, so entitycore doesn't own any frontend naming. Each type of the web app maps to exactly one workflow type, so any selection of types is one `workflow_type__in` filter, and the `workflow_type` facet gives the count of each type. A test checks that each `CircuitScale` has a workflow type or is explicitly unlisted, so that a new scale isn't silently unlisted.

The visible types are an explicit allowlist, the `WorkflowType` enum, and the endpoint returns only rows of these types. A new `TaskConfigType` is therefore not visible until it's added to `WorkflowType`, so that a workflow doesn't appear on the page before the web app can handle it. A test classifies every `TaskConfigType` explicitly as listed (in `WorkflowType`), unlisted, or the config of a campaign child, and fails when a type is in none or in more than one of these groups, so that every new type is classified when it's added. The classification doesn't rely on the `__campaign` and `__config` suffixes, because nothing enforces that naming. Initially, the unlisted types are:

- `circuit_simulation__campaign` and `ion_channel_simulation__campaign`: the simulations use `SimulationCampaign`, and these types have no rows.
- `aind_ephys_preprocessing__campaign`, `aind_ephys_spikesorting__campaign`, `mesh_lod_generation__campaign`, `memodel_validation__campaign` and `em_cell_mesh_conversion__config`: the web app has no type for them yet. Each is moved to `WorkflowType` when the web app supports it.
- The simulation campaigns of circuits of scale `system`: the web app has no type for them (Brain systems is disabled). `simulation_campaign__circuit__system` is added to `WorkflowType` when the web app supports it.

### Mapping of the workflows of the web app

The workflows offered by the web app today (category and type, as shown in the table of the Workflows page), how entitycore stores them, and their workflow type. A type is selected with `workflow_type`. "Feature flag" marks the types shown only to some users.

| Category | Type in the web app | Entity type | Classification in entitycore | `workflow_type` | Listed |
|---|---|---|---|---|---|
| Build | Ion channel | `task_config` | `task_config_type=ion_channel_modeling__campaign` | `ion_channel_modeling__campaign` | yes |
| Build | Single neuron | `task_config` | `task_config_type=memodel_build__campaign` | `memodel_build__campaign` | yes |
| Build | Synaptome | `task_config` | `task_config_type=circuit_single_build__campaign` | `circuit_single_build__campaign` | yes |
| Build | Electron microscopy circuit | `task_config` | `task_config_type=em_synapse_mapping__campaign` | `em_synapse_mapping__campaign` | yes |
| Build | Extracellular recording array (feature flag) | `task_config` | `task_config_type=extracellular_recording_weights_calculation__campaign` | `extracellular_recording_weights_calculation__campaign` | yes |
| Build | Circuit synaptic physiology | `task_config` | `task_config_type=circuit_synaptic_physiology_assignment__campaign` | `circuit_synaptic_physiology_assignment__campaign` | yes |
| Build | Single neuron synaptome (legacy) | `single_neuron_synaptome` | | | no, legacy |
| Build | Ion channel (legacy) | `ion_channel_modeling_campaign` | | | no, legacy |
| Simulate | Ion channel simulation | `simulation_campaign` | simulated entity `ion_channel_model` | `simulation_campaign__ion_channel_model` | yes |
| Simulate | Single neuron | `simulation_campaign` | simulated entity `memodel` | `simulation_campaign__memodel` | yes |
| Simulate | Synaptome | `simulation_campaign` | simulated entity `circuit`, `scale=single` | `simulation_campaign__circuit__single` | yes |
| Simulate | Paired neurons | `simulation_campaign` | simulated entity `circuit`, `scale=pair` | `simulation_campaign__circuit__pair` | yes |
| Simulate | Small microcircuit | `simulation_campaign` | simulated entity `circuit`, `scale=small` | `simulation_campaign__circuit__small` | yes |
| Simulate | Microcircuit | `simulation_campaign` | simulated entity `circuit`, `scale=microcircuit` | `simulation_campaign__circuit__microcircuit` | yes |
| Simulate | Brain region (feature flag) | `simulation_campaign` | simulated entity `circuit`, `scale=region` | `simulation_campaign__circuit__region` | yes |
| Simulate | Whole brain | `simulation_campaign` | simulated entity `circuit`, `scale=whole_brain` | `simulation_campaign__circuit__whole_brain` | yes |
| Simulate | Single neuron (legacy) | `single_neuron_simulation` | | | no, legacy |
| Simulate | Synaptome (legacy) | `single_neuron_synaptome_simulation` | | | no, legacy |
| Extract | Circuit | `task_config` | `task_config_type=circuit_extraction__campaign` | `circuit_extraction__campaign` | yes |
| Extract | Intracellular E-features | `task_config` | `task_config_type=efeature_extraction__campaign` | `efeature_extraction__campaign` | yes |
| Process data | Circuit simplification (feature flag) | `task_config` | `task_config_type=circuit_simplification__campaign` | `circuit_simplification__campaign` | yes |
| Process data | EM mesh skeletonization | `task_config` | `task_config_type=skeletonization__campaign` | `skeletonization__campaign` | yes |
| Optimize | E-model | `task_config` | `task_config_type=emodel_optimization__campaign` | `emodel_optimization__campaign` | yes |
| Validate (feature flag) | E-model | `task_config` | `task_config_type=optimized_emodel_analysis_validation__campaign` | `optimized_emodel_analysis_validation__campaign` | yes |

Types without a matching type in the web app:

| Entity type | Classification in entitycore | `workflow_type` | Rows (staging / production) | Listed |
|---|---|---|---|---|
| `task_config` | `task_config_type=aind_ephys_preprocessing__campaign` | `aind_ephys_preprocessing__campaign` | 2 / 0 | no, unlisted until supported |
| `task_config` | `task_config_type=aind_ephys_spikesorting__campaign` | `aind_ephys_spikesorting__campaign` | 3 / 0 | no, unlisted until supported |
| `task_config` | `task_config_type=mesh_lod_generation__campaign` | `mesh_lod_generation__campaign` | 0 / 0 | no, unlisted until supported |
| `task_config` | `task_config_type=memodel_validation__campaign` | `memodel_validation__campaign` | 0 / 0 (new type) | no, unlisted until supported |
| `task_config` | `task_config_type=em_cell_mesh_conversion__config` | `em_cell_mesh_conversion__config` | 4 / 10 | no, unlisted until supported |
| `simulation_campaign` | simulated entity `circuit`, `scale=system` | `simulation_campaign__circuit__system` | 0 / 0 | no, unlisted until supported |
| `task_config` | `task_config_type=circuit_simulation__campaign` | | 0 / 0 | no, unlisted |
| `task_config` | `task_config_type=ion_channel_simulation__campaign` | | 0 / 0 | no, unlisted |
| `task_config` | the `__config` children of a campaign type, e.g. `memodel_build__config` | | | no, scan coordinates of a campaign |
| `simulation_campaign` | simulated entity `emodel`, `single_neuron_synaptome` or `task_config` | | 3 / 3 | no, data errors |

### Response

Each row has:

- `id`, `type` (`task_config` or `simulation_campaign`), `workflow_type`;
- `task_config_type` (null for simulation campaigns), `simulated_entity_type` and `scale` (null for task configs, and `scale` also for the campaigns not on a circuit);
- `name`, `description`, `lifecycle_status`, `authorized_public`, `authorized_project_id`, `creation_date`, `update_date`, `created_by`, `updated_by`;
- `execution_status_counts` (see Execution status).

The client uses `type` and `id` to fetch the details from the endpoint of the entity.

<details>
<summary>Example: <code>GET /entity/workflow-run?workflow_type__in=memodel_build__campaign&amp;workflow_type__in=simulation_campaign__circuit__microcircuit&amp;workflow_type__in=simulation_campaign__circuit__whole_brain&amp;order_by=name&amp;page_size=2&amp;with_facets=true</code></summary>

The rows are the ones of the tests, with illustrative `execution_status_counts`.

```json
{
  "data": [
    {
      "name": "memodel-build",
      "description": "memodel-build description",
      "authorized_project_id": "ee86d4a0-eaca-48ca-9788-ddc450250b15",
      "authorized_public": false,
      "lifecycle_status": "active",
      "creation_date": "2026-01-01T00:01:00Z",
      "update_date": "2026-01-01T00:01:00Z",
      "id": "ca9d3c72-3aab-41ce-a365-c7d8eba0e535",
      "created_by": {
        "creation_date": "2026-12-11T13:44:21.918676Z",
        "update_date": "2026-12-11T13:44:21.918676Z",
        "pref_label": "John Doe",
        "id": "00000000-0000-0000-0000-000000000001"
      },
      "updated_by": {
        "creation_date": "2026-12-11T13:44:21.918676Z",
        "update_date": "2026-12-11T13:44:21.918676Z",
        "pref_label": "John Doe",
        "id": "00000000-0000-0000-0000-000000000001"
      },
      "type": "task_config",
      "workflow_type": "memodel_build__campaign",
      "task_config_type": "memodel_build__campaign",
      "simulated_entity_type": null,
      "scale": null,
      "execution_status_counts": {"done": 2, "error": 1}
    },
    {
      "name": "sim-microcircuit",
      "description": "sim-microcircuit description",
      "authorized_project_id": "ee86d4a0-eaca-48ca-9788-ddc450250b15",
      "authorized_public": false,
      "lifecycle_status": "active",
      "creation_date": "2026-01-01T00:03:00Z",
      "update_date": "2026-01-01T00:03:00Z",
      "id": "207bfba0-58a5-4119-b820-e251db84c970",
      "created_by": {
        "creation_date": "2026-12-11T13:44:21.918676Z",
        "update_date": "2026-12-11T13:44:21.918676Z",
        "pref_label": "John Doe",
        "id": "00000000-0000-0000-0000-000000000001"
      },
      "updated_by": {
        "creation_date": "2026-12-11T13:44:21.918676Z",
        "update_date": "2026-12-11T13:44:21.918676Z",
        "pref_label": "John Doe",
        "id": "00000000-0000-0000-0000-000000000001"
      },
      "type": "simulation_campaign",
      "workflow_type": "simulation_campaign__circuit__microcircuit",
      "task_config_type": null,
      "simulated_entity_type": "circuit",
      "scale": "microcircuit",
      "execution_status_counts": {"created": 1, "running": 3}
    }
  ],
  "pagination": {
    "page": 1,
    "page_size": 2,
    "total_items": 3
  },
  "facets": {
    "workflow_type": [
      {
        "id": "5a1cdde0-0ed7-5660-99b6-b7a8feb23122",
        "label": "memodel_build__campaign",
        "count": 1,
        "type": "workflow_type"
      },
      {
        "id": "4c0988b9-de29-5a07-9edd-e6c8711d8d78",
        "label": "simulation_campaign__circuit__microcircuit",
        "count": 1,
        "type": "workflow_type"
      },
      {
        "id": "7c345698-4f0e-525c-b194-9f9efa340d30",
        "label": "simulation_campaign__circuit__whole_brain",
        "count": 1,
        "type": "workflow_type"
      }
    ],
    "created_by": [
      {
        "id": "00000000-0000-0000-0000-000000000001",
        "label": "John Doe",
        "count": 3,
        "type": "created_by"
      }
    ]
  }
}
```

</details>

### Filters, ordering and facets

The filters are the ones the web app sends to the per-type endpoints today, so that the same table works with the new endpoint: `id`, `name` (equal, in, ilike), `ilike_search` on name and description, `lifecycle_status`, `created_by` and `updated_by`, `authorized_public`, `authorized_project_id`, the creation and update dates, plus `workflow_type` (equal and in). A filter on several workflow types returns the rows of any of them, so a category, or any selection of types across categories, is selected with one request.

The ordering is on `name`, `creation_date` (default, descending) or `update_date`.

The facets are `workflow_type` and `created_by`. The ids of the facets of `workflow_type` are deterministic UUIDv5 built from their value, as for the existing `release_version` facet, so the facet schema doesn't change.

### Implementation

`WorkflowRun` is a read-only ORM class mapped on a select of `entity`, outer joined with `task_config`, `simulation_campaign`, the simulated entity and its circuit. The name and the description are taken from the table of each type. Mapping a class lets the listing reuse the shared query, filter, facet and authorization code unchanged. The select isn't part of the metadata, so it needs no migration.

```mermaid
flowchart LR
  E["entity<br/>type IN (task_config, simulation_campaign)"] -->|LEFT JOIN on id| TC[task_config]
  E -->|LEFT JOIN on id| SC[simulation_campaign]
  SC -->|LEFT JOIN on entity_id| T["entity AS target<br/>(simulated entity)"]
  SC -->|LEFT JOIN on entity_id| C["circuit<br/>(scale)"]
  E & TC & SC & T & C --> W["WorkflowRun<br/>id, type, workflow_type, task_config_type,<br/>simulated_entity_type, scale, name, description,<br/>lifecycle_status, authorization, dates, created_by, updated_by"]
  W -->|"workflow_type IN WorkflowType<br/>+ authorization, filters, ordering, facets"| API["GET /entity/workflow-run"]
```

The computed columns:

- `workflow_type`: `task_config.task_config_type` for a task config, `'simulation_campaign__circuit__' || circuit.scale` for a simulation campaign of a circuit, else `'simulation_campaign__' || target.type`.
- `name`, `description`: `coalesce(task_config.<column>, simulation_campaign.<column>)`.
- `simulated_entity_type`: `target.type`; `scale`: `circuit.scale`, null when the simulated entity isn't a circuit.

### Execution status

The table shows the execution status of each run: the number of child configs or simulations by status of their latest execution. The web app computed it with 2 to 4 requests per row. The response has it in `execution_status_counts`, computed with one query per page.

`execution_status_counts` is an object mapping each `ActivityStatus` to the number of children in that status; statuses without children are omitted, and the order of the keys isn't defined. For example, a simulation campaign with 6 simulations, of which 2 were never executed, 1 is running and 3 ran successfully, has:

```json
"execution_status_counts": {"created": 2, "running": 1, "done": 3}
```

The web app shows it as the status badge of the row (e.g. "2 created, 1 running, 3 done"), as it does today from the counts it computes.

The rules, matching the status badge the web app computes today (`Task.status`, and `getSimulationStatusMap` for the simulation campaigns):

| Row | Children | Executions |
|---|---|---|
| Task config campaign | the task configs with the campaign as `task_config_generator_id` | the task activities using the child, of any `task_activity_type` |
| Simulation campaign | the simulations of the campaign (`simulation_campaign_id`) | the simulation executions using the simulation |

- The status of a child is the status of its latest execution, by creation date, then by id to make it deterministic.
- Every child is counted, whatever its `lifecycle_status` (`draft` and `disqualified` too) and its type. The web app doesn't filter them either, and a disqualified child may have been executed. A child that is itself a listed campaign is counted by its parent, and has its own counts in its row. In the local copy of production, all the children are `active`, and none is a campaign.
- A child without execution is `created`, except a simulation without a top-level `sonata_simulation_config` asset (not in a directory) in status `created`, which is `error`, since it can't run. The web app applies the same rule (`getSimulationStatusFromExecutions`), but checks only the label of the asset; an asset in status `uploading` (multipart uploads) can't be downloaded yet. In the local copy of production, all the `sonata_simulation_config` assets are in status `created`.
- The executions of a task config aren't filtered by `task_activity_type`: in the local copy of production, the child configs are used only by `__execution` activities, and the `__config_generation` activities use the campaign. Filtering would depend on the naming of the types.
- Only the children and the executions the user can read are counted: the public ones and the ones of the project in the headers, as in every request of the web app. In production, 6 executions of public simulations were run from another project and are private, so they're counted only in that project.
- A config type without campaign (today only `em_cell_mesh_conversion__config`, unlisted) would be its own only child. The rule is added with the type, when the web app supports it.

The status badge finds the children of a task config campaign through `task_config_generator_id`. The page of a campaign (`useTaskRunner`) finds them instead as the entities generated by the config generation activity using the campaign. In staging, 17 child configs have no `task_config_generator_id`. They were created between 2026-07-28 and 2026-08-28 while these workflows were developed, mostly before the generator id was set. 15 of them aren't linked to any campaign. The other 2 are linked only by their config generation activity, so they're shown on the page of the campaign but not counted. Production has none, and in both environments `task_config_generator_id` always matches the campaign used by the config generation activity. So `task_config_generator_id` is enough, and the records don't need to be fixed.

The query finds the executions of each child through `usage`, by entity id. It needs the primary key of `usage` (#795), lost in an earlier migration. Measured with `EXPLAIN ANALYZE` on 2026-12-14, for the project with the most rows, median of 5 runs, in ms (on the local copy of production, the primary key was added in a transaction rolled back after the measure):

| Page | Production, without primary key | Local copy, without primary key | Local copy, with primary key |
|---|---|---|---|
| First 30 runs, default order (30 children) | 7.1 | 6.1 | 0.3 |
| 30 runs with the most children (1956 children) | 438.9 | 390.5 | 12.6 |
| 100 runs with the most children (4224 children) | 951.7 | 871.4 | 117.3 |

Measured on the local copy with the primary key on 2026-12-14, up to the maximum page size of 1000, with the final query:

| Page | Time | Of which JIT compilation |
|---|---|---|
| First 30 runs, default order (30 children) | 0.2 | |
| 30 runs with the most children (1956 children) | 8.6 | |
| 100 runs with the most children (4224 children) | 116.8 | 37.8 |
| 300 runs with the most children (6504 children) | 117.8 | |
| First 1000 runs, default order (5399 children) | 123.7 | |
| 1000 runs with the most children (7387 children) | 128.2 | 48.2 |

From 100 runs, PostgreSQL scans `entity` and `asset` instead of looking up each child, and compiles the query (JIT). The time then grows slowly with the number of runs, since most of it is the scans. This doesn't affect the default page size of 30.

## Alternatives considered

- **A union of one query per type.** Every filter, sort field and facet would have to be written for each part of the union, and adding a type means another branch. The outer joins on `entity` express the same rows with one query, and the shared code applies to it.
- **Migrating the simulation campaigns to task configs.** It would leave only one table to list, but it means migrating the data and the services writing it, for a listing that the outer join on `entity` already provides. The `Simulation` columns that have no place in `TaskConfig` (e.g. `number_neurons`) are on the simulations, not on the campaigns, so they don't affect the listing.
- **Separate filters on the entity type and the task config type.** Combined filters are an AND, so they can't select the rows of a task config type together with some simulation campaigns, e.g. a whole category, in one request.
- **The scale as a separate filter and facet**, with a single `simulation_campaign__circuit` workflow type. Combined filters are an AND and the scale is null for the other rows, so a scale filter removes every row that isn't a circuit simulation: e.g. the circuit extraction campaigns can't be selected together with the microcircuit simulations. The `scale` field is still returned, for display.
- **A list of hidden types instead of an allowlist.** New workflow types would be visible as soon as they have rows, possibly before the web app supports them.
- **Facet ids as strings.** It changes the facet schema of every endpoint; deterministic UUIDs keep it.
- **A database view.** PostgreSQL inlines a view into the query, so the plan is the same as with the mapped select. It would only help if shared code needed a real table, or if the listing had to be queried outside the app, and it needs a migration for every change of the query. A materialized view would return stale rows until refreshed.
- **Keeping the execution status in the web app.** It costs several requests per row and page, which the "All" table would make worse.

## Consequences

- Simulation campaigns on other entity types are not listed, without error. They should be prevented when created (see Follow-ups).
- A new workflow type is not listed until it's added to `WorkflowType`.
- The query reads every task config and simulation campaign, then filters on the computed `workflow_type`. The filters and the ordering on the computed columns (`workflow_type`, `name`) can't use indexes. Measured with `EXPLAIN ANALYZE` on 2026-12-10, for the project with the most rows, median of 5 runs, in ms:

  | | Production | Staging | Local copy |
  |---|---|---|---|
  | RDS instance class | db.m7g.2xlarge | db.t4g.medium | |
  | Task configs and simulation campaigns read | 4320 | 16168 | 3186 |
  | Rows of the largest project | 1219 | 2633 | 1219 |
  | Data, default order | 2.4 | 5.4 | 0.5 |
  | Data, `order_by=name` | 8.7 | 38.8 | 5.0 |
  | Count | 6.2 | 29.8 | 2.8 |
  | Each facet (`workflow_type`, `created_by`) | 6.9 to 8.5 | 30.9 to 36.7 | 2.3 to 3.1 |
  | Total with `with_facets=true` (4 queries) | 24 | 102 | 7 |

  Filtering `task_config.task_config_type` inside the select, to drop the child configs before the joins, made no difference on staging and production, and made the default data query slower (2.4 to 6.4 ms in production, 0.6 to 4.1 ms locally), because the planner switched from scanning `entity` by creation date to a hash join on all the task configs. It isn't used. The cost grows with the total number of task configs and simulation campaigns; if it becomes a problem, the workflow type needs to be stored in a column that can be indexed.
- No change to the existing endpoints and tables.

## Follow-ups

- Web app: the "All" view of the Workflows page, using the new endpoint.
- Remove the legacy models listed above.
- Reject simulation campaigns of entity types other than circuit, ME-model and ion channel model.

## Open questions

- Should `circuit_simulation__campaign` and `ion_channel_simulation__campaign` stay unlisted, or be removed from `TaskConfigType`?
