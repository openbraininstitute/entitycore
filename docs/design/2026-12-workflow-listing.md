# Listing of the workflows across types

- Status: Draft
- Date: 2026-12-10
- Author: @GianlucaFicarelli
- Issues:
- Pull requests:

## Context

The Workflows page of the web app lists the workflow runs of a project in a table, one workflow type at a time: the user selects a category (Build, Simulate, Extract, ...) and a type, and the app calls the endpoint of that type, e.g. `/task-config?task_config_type=memodel_build__campaign` or `/simulation-campaign?circuit__scale=microcircuit`. The new page shows all the workflows in one table, with the category and the type as filters. That needs one endpoint: merging the results of several endpoints in the client can't paginate or sort them consistently.

A workflow run is represented by one of two entities:

- a `TaskConfig` "campaign", for the workflows using the generic task pattern (`TaskConfig`, `TaskActivity`, `TaskResult`). Its `task_config_type` names the workflow (e.g. `circuit_extraction__campaign`). The campaign generates one child `TaskConfig` per scan coordinate (e.g. `circuit_extraction__config`), each executed by a `TaskActivity`.
- a `SimulationCampaign`, for the simulations. It generates one `Simulation` per scan coordinate, each executed by a `SimulationExecution`. The simulated entity (`SimulationCampaign.entity_id`) is a circuit, an ME-model or an ion channel model.

### In scope

- `TaskConfig`s whose type is a `__campaign` type, and the `__config` types of workflows without a campaign type (today only `em_cell_mesh_conversion__config`, a run without scan).
- `SimulationCampaign`s of a circuit, an ME-model or an ion channel model.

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

`GET /entity/workflow`, read-only, with the authorization of the other list endpoints: the public rows and the rows of the project in the headers. There is no admin route. The route is under `/entity` because a workflow isn't a new resource: each row is an existing entity, with its own endpoint for reading, updating and deleting it.

### Workflow type

Each row has a `workflow_type`, which the client maps to a category and a type:

- the `task_config_type` of a task config, e.g. `circuit_extraction__campaign`;
- `simulation_campaign__<type of the simulated entity>` for a simulation campaign: `simulation_campaign__circuit`, `simulation_campaign__memodel` or `simulation_campaign__ion_channel_model`.

The values are built from existing enum values, so entitycore doesn't own any frontend naming. The circuit simulations are further split by the scale of the circuit, returned as a separate `scale` field and filter: putting it into the workflow type would add one value per scale for no gain, since `scale__in` already selects them.

The visible types are an explicit allowlist, the `WorkflowType` enum, and the endpoint returns only rows of these types. A new `TaskConfigType` is therefore not visible until it's added to `WorkflowType`, so that a workflow doesn't appear on the page before the web app can handle it. The candidate task config types that are deliberately not listed are kept in `UNLISTED_TASK_CONFIG_TYPES`. A test fails when a candidate type is in neither set, so that every new type is classified when it's added. Initially, `circuit_simulation__campaign` and `ion_channel_simulation__campaign` are not listed: the simulations use `SimulationCampaign`, and these types have no rows.

### Response

Each row has:

- `id`, `type` (`task_config` or `simulation_campaign`), `workflow_type`;
- `task_config_type` (null for simulation campaigns), `simulated_entity_type` and `scale` (null for task configs, and `scale` also for the campaigns not on a circuit);
- `name`, `description`, `lifecycle_status`, `authorized_public`, `authorized_project_id`, `creation_date`, `update_date`, `created_by`, `updated_by`.

The client uses `type` and `id` to fetch the details from the endpoint of the entity.

### Filters, ordering and facets

The filters are the ones the web app sends to the per-type endpoints today, so that the same table works with the new endpoint: `id`, `name` (equal, in, ilike), `ilike_search` on name and description, `lifecycle_status`, `created_by` and `updated_by`, `authorized_public`, `authorized_project_id`, the creation and update dates, plus `workflow_type` and `scale` (equal and in). A filter on several workflow types returns the rows of any of them, so a category is selected with one request.

The ordering is on `name`, `creation_date` (default, descending) or `update_date`.

The facets are `workflow_type`, `scale` and `created_by`. The ids of the facets of `workflow_type` and `scale` are deterministic UUIDv5 built from their value, as for the existing `release_version` facet, so the facet schema doesn't change.

### Implementation

`Workflow` is a read-only ORM class mapped on a select of `entity`, outer joined with `task_config`, `simulation_campaign`, the simulated entity and its circuit. The name and the description are taken from the table of each type. Mapping a class lets the listing reuse the shared query, filter, facet and authorization code unchanged. The select isn't part of the metadata, so it needs no migration.

### Execution status

The table shows the execution status of each run: the number of child configs or simulations by status of their latest execution. The web app computes it now with 2 to 4 requests per row. A later change adds `execution_status_counts` to the response, computed with one query per page. The rules, matching what the web app computes today:

| Row | Children | Executions |
|---|---|---|
| Task config campaign | the task configs generated by the campaign (`task_config_generator_id`) | the task activities using the child |
| Config type without campaign | the row itself | the task activities using it |
| Simulation campaign | the simulations of the campaign | the simulation executions using the simulation |

The status of a child is the status of its latest execution, or `created` without execution. The rules are confirmed against the data and the web app before implementing it.

## Alternatives considered

- **A union of one query per type.** Every filter, sort field and facet would have to be written for each part of the union, and adding a type means another branch. The outer joins on `entity` express the same rows with one query, and the shared code applies to it.
- **Migrating the simulation campaigns to task configs.** It would leave only one table to list, but it means migrating the data and the services writing it, for a listing that the outer join on `entity` already provides. The `Simulation` columns that have no place in `TaskConfig` (e.g. `number_neurons`) are on the simulations, not on the campaigns, so they don't affect the listing.
- **Separate filters on the entity type and the task config type.** Combined filters are an AND, so they can't select the rows of a task config type together with some simulation campaigns, e.g. a whole category, in one request.
- **The scale in the workflow type** (e.g. `simulation_campaign__circuit__microcircuit`). It saves one parameter but adds a value per scale; the separate `scale` filter and facet give the same selections and counts.
- **A list of hidden types instead of an allowlist.** New workflow types would be visible as soon as they have rows, possibly before the web app supports them.
- **Facet ids as strings.** It changes the facet schema of every endpoint; deterministic UUIDs keep it.
- **A database view.** It needs a migration for every change of the query, and to be excluded from autogenerate. It remains the fallback if the mapped select can't be used.
- **Keeping the execution status in the web app.** It costs several requests per row and page, which the "All" table would make worse.

## Consequences

- Simulation campaigns on other entity types are not listed, without error. They should be prevented when created (see Follow-ups).
- A new workflow type is not listed until it's added to `WorkflowType`.
- The filters and the ordering on the computed columns (`workflow_type`, `name`) can't use indexes. With about 5000 rows of the listed types in production, this is acceptable.
- No change to the existing endpoints and tables.

## Follow-ups

- Web app: the "All" view of the Workflows page, using the new endpoint.
- Remove the legacy models listed above.
- Reject simulation campaigns of entity types other than circuit, ME-model and ion channel model.
- Add `execution_status_counts` (see Execution status).

## Open questions

- Should `circuit_simulation__campaign` and `ion_channel_simulation__campaign` stay unlisted, or be removed from `TaskConfigType`?
