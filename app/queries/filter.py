from collections import defaultdict
from collections.abc import Iterable, Set as AbstractSet
from http import HTTPStatus
from itertools import chain

import sqlalchemy as sa

from app.db.model import Identifiable
from app.errors import ApiError, ApiErrorCode
from app.filters.base import NESTED_SEPARATOR, CustomFilter, FieldPath, flat_field_paths
from app.logger import L
from app.queries.types import JoinSpecMap
from app.queries.utils import expand_dotted_key


def _underscores_to_dots(names: list[str]) -> list[str]:
    """Convert double underscore string into dot-separated strings without field name.

    Examples:
        subject__species__name -> subject.species
    """
    return [".".join(name.split(NESTED_SEPARATOR)[:-1]) for name in names]


def filter_from_db[I: Identifiable](
    query: sa.Select,
    filter_model: CustomFilter[I],
    join_specs: JoinSpecMap,
    *,
    facet_key: str | None = None,
) -> sa.Select:
    """Apply the required joins based on the filter.

    For filtering: uses spec.apply_filter_join (inner join).
    For sorting: uses spec.apply_join (outer join).
    For facets: uses spec.apply_facet_join for the facet key and its ancestors.

    Args:
        query: select query.
        filter_model: filter model instance.
        join_specs: dict of names to JoinSpec. The names should be valid names of nested filters,
            and it's possible to specify deeply nested filters using the dot notation,
            e.g. "measurement_annotation.measurement_kind".
        facet_key: optional facet key whose joins must be applied for computing the facet label.
            Expanded to include ancestor keys (e.g. "subject.species" -> {"subject",
            "subject.species"}). Takes priority over filter/sort joins for the same key.
    """
    facet_keys = set(expand_dotted_key(facet_key)) if facet_key else set()
    if diff := facet_keys.difference(join_specs):
        msg = f"Not allowed as facet_key: {diff}"
        raise RuntimeError(msg)

    ordering_joins = set(
        chain.from_iterable(
            expand_dotted_key(s) for s in _underscores_to_dots(filter_model.nested_ordering_fields)
        )
    )

    for name, spec in join_specs.items():
        is_filter = filter_model.get_nested_filter(name) or filter_model.has_nested_filtering_field(
            name
        )
        is_sort = name in ordering_joins
        is_facet = name in facet_keys
        if is_facet:
            L.debug("Applying facet join for {!r}", name)
            query = spec.apply_facet_join(query)
        elif is_filter:
            L.debug("Applying filter join for {!r}", name)
            query = spec.apply_filter_join(query)
        elif is_sort:
            L.debug("Applying sort join for {!r}", name)
            query = spec.apply_join(query)
    return query


def _facet_key_of(path: FieldPath, facet_keys: AbstractSet[str]) -> str | None:
    node_path, field_name = path
    key = ".".join(node_path) if node_path else field_name.split(NESTED_SEPARATOR)[0]
    return key if key in facet_keys else None


def resolve_facet_exclude(
    filter_model: type[CustomFilter],
    facet_keys: Iterable[str],
    names: Iterable[str],
) -> dict[str, list[FieldPath]]:
    """Group by facet key the filter fields that their own facet must ignore.

    A field of a nested filter belongs to the facet of that nested filter, e.g.
    "subject__species__name__in" to "subject.species"; a field of the root filter belongs to the
    facet of its column, e.g. "workflow_type__in" to "workflow_type".

    Args:
        filter_model: filter class of the endpoint.
        facet_keys: facet keys of the endpoint.
        names: query param names of the filters, as passed in `facet_exclude`.

    Raises:
        ApiError: if a name is not a filter of the endpoint, or it doesn't belong to a facet.
    """
    keys = set(facet_keys)
    paths = flat_field_paths(filter_model)
    allowed = {
        name: facet_key for name, path in paths.items() if (facet_key := _facet_key_of(path, keys))
    }
    names = list(dict.fromkeys(names))
    if invalid := [name for name in names if name not in allowed]:
        raise ApiError(
            message="Invalid facet_exclude values",
            error_code=ApiErrorCode.INVALID_REQUEST,
            http_status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            details={"invalid_values": invalid, "allowed_values": sorted(allowed)},
        )
    result: defaultdict[str, list[FieldPath]] = defaultdict(list)
    for name in names:
        result[allowed[name]].append(paths[name])
    return dict(result)
