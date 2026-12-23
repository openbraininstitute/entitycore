# Facets ignoring the filters selected in them

- Status: Implemented
- Date: 2026-12-18
- Author: @GianlucaFicarelli
- Issues:
- Pull requests: [#800](https://github.com/openbraininstitute/entitycore/pull/800)

## Context

List endpoints return facets with `with_facets=true`: for each facet, the values found in the results and their counts. The web app uses them as the options of its column filters, e.g. the species picker of the cell morphology table, and the Type picker of the new Workflows page.

Every facet applies all the filters of the request. Once a value is picked in a column, the facet of that column lists only the picked values, so the user can't see or add the other ones (multi-select pickers), or switch to another one (single-select pickers). The web app works around it by requesting the facets again without the column's own filter.

The usual solution, disjunctive facets, is that each facet ignores the filters selected in it, and applies all the others. Only the client knows which filters those are: the same field can be the user's pick or a scope set by the page. The web app sets scopes on fields that facets would otherwise ignore, e.g. `ion_channel_model__id` on the e-models related to an ion channel model, `cell_morphology_protocol__generation_type__not_in` on the experimental morphologies, and the Workflows category as a `workflow_type__in`.

Deferred: a parameter to request only some facets.

## Decision

A new query param of the list endpoints with facets, `facet_exclude`, lists the filters that their own facet ignores, e.g. `facet_exclude=mtype__pref_label__in`. It's repeated for several filters, like the other list params.

- Each listed filter is ignored by its own facet, and still applies to the results and to the other facets.
- A filter belongs to the facet of its nested filter (`subject__species__name__in` to the `subject.species` facet, returned as `species`), or, for a facet on a column, to the facet of that column (`workflow_type__in` to `workflow_type`). The ownership is derived from the facet keys, which are already the paths of the nested filters, so no facet needs its own declaration.
- A value that isn't a filter of the endpoint, or that doesn't belong to one of its facets, returns 422, with the allowed values in the details.
- `facet_exclude` without `with_facets=true` returns 422, because it would have no effect.
- Without `facet_exclude`, the facets don't change.
- Filters not listed, `search` and `within_brain_region_*` apply to every facet.

The client lists the filters picked in each facet picker, e.g. the core-web-app grid lists the params of the column filters whose options come from a facet. The scopes set by a page, the category of the Workflows page and the pickers with static options aren't listed, so they keep restricting every facet.

The deprecated `created_by__sub_id` and `updated_by__sub_id` (and their `__in` variants) are not accepted in `facet_exclude`: they are replaced by the `id` filters when the request is parsed, so the client has to exclude `created_by__id` or `created_by__id__in` instead (`updated_by__id` or `updated_by__id__in`).

## Alternatives considered

- Each facet ignores the filters on its own values by default, inferred from the field names (`id`, `name`, `pref_label`, the facet label, ...), as first proposed in [#799](https://github.com/openbraininstitute/entitycore/pull/799). The scopes set by the web app on the same fields would be ignored too: on the e-models related to an ion channel model, the ion channel model picker would list the models of every e-model, and picking one would return no results.
- The same, but keeping the exclusion operators (`__not_in`, `__neq`) applied, as scopes: it fixes only the scopes using an exclusion, and breaks a picker of values to exclude.
- An operator in the key (e.g. `mtype__pref_label__in__facet`) or a marker in the value: it would double the filter params in OpenAPI, or break the validation of typed values.
- A param listing the scopes instead of the picks: the facets would change for every client by default, and a client forgetting a scope would get wrong facets silently.
- Tags on the filters and per-facet exclusions, as in Solr (`excludeTags`): more general, but it needs per-facet params, and no client needs a filter ignored by another facet than its own.

## Consequences

- No change for requests without `facet_exclude`.
- The web app can show the other values of a picker with one request, and remove the second facets request of the Workflows page.
- The old entitycore rejects unknown query params with 422, so this version must be deployed before or with the web app sending `facet_exclude`.
- A facet ignoring its filter is computed on more rows, so it can be slower on the largest tables. Its query is the same as that facet in the request without that filter, already used today. On staging (124k cell morphologies, December 2026), such a facet became 1.2 to 4 times slower: e.g. the `species` facet went from about 600 to 800 ms with a species filter, and the `mtype` facet from about 160 to 650 ms with a species and an mtype filter. The facet queries run one after the other, so the extra time adds up when several facets ignore their filters.
- A param can't be both a scope and a pick in the same request; no page needs that.

## Follow-ups

- core-web-app: send `facet_exclude` for the column filters with facet options, and update `FILTERS.md` ([core-web-app#2269](https://github.com/openbraininstitute/core-web-app/pull/2269)); use it on the new Workflows page, without a second facets request ([core-web-app#2248](https://github.com/openbraininstitute/core-web-app/pull/2248), based on #2269).
- A parameter to request only some facets.
