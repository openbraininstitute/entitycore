# Delete an entity together with what depends on it

- Status: Draft
- Date: 2026-12-14
- Author: @pgetta
- Issues:
- Pull requests: [#798](https://github.com/openbraininstitute/entitycore/pull/798)

## Context

A user who deletes an entity from its detail page expects the things that only exist because of it to go too: its validation and calibration results, the run that produced it, and the configs of a workflow that only used it. Today every entity has its own `DELETE /{route}/{id}`, which deletes one row and refuses with 409 when another row still points at it. A client that wants "this entity and what depends on it" has to rebuild the foreign key graph itself, delete in the right order with many requests, and accept that a missed key is found only after part of the set is gone.

Three facts make that hard to do well outside entitycore:

- 56 foreign keys point at entity or activity tables, and new ones arrive with each new entity type.
- Some of them are `ON DELETE CASCADE` association tables (`entity__task_config`, `ion_channel_model__emodel`, `em_cell_mesh__skeletonization_campaign`, `ion_channel_recording__ion_channel_modeling_campaign`, `simulatable_extracellular_recording_array__simulation`). Deleting the entity silently removes it from the other side instead of failing.
- `validation_result.validated_entity_id` cascades on the subtype table only. Deleting the validated entity removes the `validation_result` row but leaves its base `entity` row, and the result's assets never reach the storage cleanup. Adding `_entity_exists` checks to `tests/test_cascade_calibration_validation.py` shows it for every case with validation results, for ME-models and E-models.

In scope:

- A read-only plan for one entity: what would be deleted, and what prevents it.
- Deleting that set in one transaction, for a user with the usual deletion rights.

Out of scope:

- Changing the per-type `DELETE` routes or the existing cascades.
- Admin routes and deleting several selected entities at once.

## Decision

Two routes on the generic entity router:

```
GET    /entity/{id}/delete-plan
DELETE /entity/{id}?fingerprint=<from the plan>
```

The plan returns the items the user can read (`id`, `type`, `name`, `role`: selected, dependent, output, config, run, and `authorized_public`) and the number of the others (`hidden_items`), the blockers (`kind`: used_by_entity, workflow_input, running, not_allowed, too_many; the blocked item, null when the user cannot read it; and the referrer, or only `hidden: true` when the user cannot read it), and a fingerprint of the whole set, hidden items included: the sha256 of the sorted `type:id` list. The `fingerprint` is required: a bare `DELETE /entity/{id}` answers 422, so nothing is deleted without reading the plan first. The delete works the plan out again in the same transaction. It answers 403 when the user may not delete the selected entity itself, 409 `ENTITY_DELETE_PLAN_CHANGED` with the new plan when the fingerprint differs, 409 `ENTITY_DELETE_BLOCKED` with the blockers when anything blocks, and otherwise deletes every item and returns their ids.

Like `GET /entity/{id}`, both routes ignore the project headers: the selected entity must be public or in one of the user's projects, and the same rule decides which referrers are named. `is_user_authorized_for_deletion` already works across the user's projects, so the plan doesn't depend on the project the client happens to send.

The set is a closure over four rules:

| Rule | Why |
|---|---|
| **Owned rows.** A row whose key is marked owned joins the set: validation results, calibration results and recording stimuli of anything in the set. | They have no meaning without their entity, and the existing cascades already delete most of them. |
| **Generating runs.** An execution activity (a `task_activity` of an `__execution` type, or one of the older `*_execution` activities) that generated the selected entity joins the set, with every other entity it generated, unless it also used that entity, directly or through its config. The rule does not apply when the selected entity is itself an owned row (a result or a stimulus): deleting it removes only that row. | A run is the unit of provenance. Keeping a run whose output is gone, or outputs whose run is gone, leaves half a record. This is the choice most open to debate; see the alternatives. The exception exists because results are often registered as outputs of the run that made their entity: without it, deleting one validation result would delete the model it validates. |
| **Sweep.** A task config or activity that touches the set joins it when everything it touches is in the set too: its inputs, its generator, its child configs, the runs that used it and what they generated. Computed as a greatest fixed point, so a campaign and its single configs are settled together. A config or activity that fails the test and uses something in the set blocks, once per workflow. One that only generated something in the set stays, and loses only that link. | One rule covers a never-run campaign that only used the entity and a mesh's own conversion config, with no case per task type. A workflow that produced something outside the set keeps its input. |
| **Blocking keys.** Any other row outside the set that points into it blocks. | The same answer a per-type delete gives today, but up front and for the whole set. |

Each of the 56 keys has one of four classes in `app/db/delete_rules.py`: owned, block, a link row removed by the database or the ORM, or a provenance or config edge used by the rules above. A test builds the key list from `Base.metadata` and fails when a key has no class, so a new foreign key cannot reach production without a decision.

Every item must pass `is_user_authorized_for_deletion`. An activity that is created, pending or running blocks. More than 1000 items block, and so do more than 2000 task configs and activities touching the set: the plan stops there, so reading it for a much-used public entity stays cheap.

The delete uses `db.delete` on each row, in order: activities first, then configs (children before their generator), then entities in the topological order of the keys between them. Rows go through the ORM so the base rows of joined subtypes and the storage cleanup of assets work as for a single delete. Any integrity error rolls the whole set back and answers 409, without the database message, which can name rows the plan hides.

## Alternatives considered

- **A client-side plan and many deletes.** This is what exists today in one client. The graph drifts with every new key, and a missed key is found after part of the set is gone.
- **`dry_run=true` on the delete, rolled back to a savepoint** (as `publish-project` does). A dry run is only needed to catch a missed key, and the transaction already makes that harmless. A rolled-back delete also locks every row each time a user opens the delete menu. And unless `after_rollback` also fires for a savepoint, the queued asset files would still be deleted when the request commits, with the rows kept.
- **Reading the classes from `ondelete` alone.** The database says who points at what, not whether that row should go, block or be left alone; the cascade association tables above are the counter-example.
- **Keeping the generating run until its last output is deleted.** It avoids deleting sibling outputs, at the cost of runs whose outputs are partly gone, and of users who must delete every output to remove a run. Open for review.

## Consequences

- Clients delete an entity and its dependents with two requests, and a failure leaves nothing half-deleted.
- Deleting an entity can delete other entities generated by the same run. The plan lists them, and clients must show the list before confirming.
- A config that never ran and only uses the entity is deleted with it.
- Service maintainers can delete public items through this route, as they can through the per-type routes.
- Validation results deleted through this route go through the ORM, so their base `entity` row and their assets go too. The per-type cascade keeps its current behaviour.
- `TaskConfig.inputs`, `Simulation.recording_arrays`, `SkeletonizationCampaign.input_meshes` and `IonChannelModelingCampaign.input_recordings` leave their association rows to the database cascade, as `Activity.used` and `generated` do. The per-type deletes remove the same rows as before.
- A migration adds indexes on referencing columns the plan queries in reverse: `memodel.emodel_id`, `memodel.morphology_id`, `emodel.exemplar_morphology_id`, `simulatable_extracellular_recording_array.circuit_id`, the two `analysis_notebook_execution` keys, and `entity__task_config.task_config_id` (the second column of its primary key, used to read the inputs of a config).
- No change for existing clients.

## Follow-ups

- Web client: replace its own plan and per-type deletes with the two routes.
- Bulk delete of selected entities on the same rules.
- Whether the per-type routes should refuse instead of silently cascading through the association tables listed above.

## Open questions

- Generating runs: delete sibling outputs (proposed), or keep the run until its last output goes?
- Should the children of the older campaigns (`simulation`, `skeletonization_config`, `ion_channel_modeling_config`) and `brain_atlas_region` be owned by their campaign or atlas, or block? Suggested, to match the sweep rule: a campaign owns its children (`simulation.simulation_campaign_id` owned), while their results block (`simulation_result.simulation_id`). A campaign that never ran is then deleted with its simulations, and one with results blocks.
- Route shape: a required `fingerprint` on `DELETE /entity/{id}` (proposed, since the required fingerprint keeps it from being taken for a single-row delete), or a separate path such as `/entity/{id}/with-dependents`?
- A task config campaign selected directly is blocked by its own child configs, whether they ran or not: their inputs are outside the set. Should a campaign take its child configs that never ran? Left as is for now.
