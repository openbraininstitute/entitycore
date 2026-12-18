# Disjunctive facets

- Status: Implemented
- Date: 2026-12-18
- Author: @GianlucaFicarelli
- Issues:
- Pull requests: [#799](https://github.com/openbraininstitute/entitycore/pull/799)

## Context

List endpoints return facets with `with_facets=true`: for each facet, the values found in the results and their counts. The web app uses them as the options of the column filters, e.g. the species picker of the cell morphology table.

Until now every facet applied all the filters of the request. Once a value was picked in a column, the facet of that column listed only that value, so the user couldn't see or add the other values. To show the other values, a client had to request the facets again without the column's own filter.

In scope: the counts of the facets of every list endpoint. Deferred: a parameter to request only some facets.

## Decision

Each facet ignores the filters selecting its own values, and applies all the other filters.

- Facet on a related entity (e.g. `subject.species`, `mtype`, `me_model`, `created_by`): the filters on `id`, `name`, `pref_label` and on the facet label column of that entity are ignored, with all their operators. For brain regions, `acronym` and `annotation_value` are ignored too, because each of them also picks a region. The label column covers the facets labelled by another field: `label` for ion channels, `generation_type` for cell morphology protocols. `sub_id`, the deprecated alias of `created_by__id` and `updated_by__id`, is ignored too.
- Facet on a column of the entity (`workflow_type`, `release_version`): the filters on that column are ignored.

The other filters on the same related entity still apply to its facet, e.g. `circuit__scale`, `brain_region__hierarchy_id`, `ion_channel__gene` or `morphology__has_segmented_spines`. They filter an attribute of the entity rather than picking it, and some of them are separate columns in the web app. The filters of nested entities are separate facets: `me_model__etype__pref_label` applies to the `me_model` facet, and `me_model__name` to the `me_model.etype` facet.

`search`, `within_brain_region_*`, the project scope and the filters without facet apply to every facet. `within_brain_region_*` is the brain region selected in the sidebar of the web app, and it is also applied to the rows: a brain region outside of it would select no rows.

The ignored fields are derived from the facet key, which is already the path of the nested filter (`subject.species` is `filter.subject.species`), and from the label column of the facet. No facet needs its own declaration.

The rows, `total_items` and the pagination don't change.

## Alternatives considered

- Ignore all the fields of the facet's entity: with `circuit__scale=small`, the `circuit` facet would list circuits of every scale, which aren't in the results.
- Declare the ignored fields of each facet: the same result for every facet today, with a list to keep in sync.
- Ignore `within_brain_region_*` in the `brain_region` facet: it would list regions outside the selected one.

## Consequences

- The counts of a facet with an active filter change: they no longer sum to `total_items`. Requests without filters on the facet's own values return the same facets.
- A client that sets a filter on a facet's own values to restrict the scope, rather than as the user's pick, gets that facet without the restriction. The Workflows page of the web app sends its Category filter as `workflow_type__in`, so it has to restrict the Type options itself.
- In a request, `NestedPlatformUserFilter.filter` moves `sub_id` to `id` while the rows are queried, before the facet copies are made. `sub_id` is still in the ignored fields, so that the copy doesn't depend on that order.
- Only the filters of the facet's entity are ignored. On simulations and simulation campaigns, `entity_id` and `entity_id__in` also pick circuits, but they are filters of the simulation, so they still apply to the `circuit` facet. The web app doesn't use them as a facet filter.
- A facet with an active filter on its own values is computed on more rows, so it can be slower on the largest tables. Its query is the same as the one of that facet in the request without that filter, which is already used today. On staging (124k cell morphologies, December 2026), the affected facet went from about 120–700 ms to 170–900 ms. The facet queries run one after the other, so the extra time adds up when several facets are filtered on their own values.

## Follow-ups

- core-web-app: update `FILTERS.md`, which describes the previous behaviour, restrict the Workflows Type options to the picked Category, and remove the second request of the facets without the Type filter.
- A parameter to request only some facets.
