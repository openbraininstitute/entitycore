from collections import defaultdict
from dataclasses import dataclass
from operator import attrgetter
from types import UnionType
from typing import Annotated, Any, Self, cast, get_args, get_origin

from fastapi_filter.contrib.sqlalchemy import Filter
from fastapi_filter.contrib.sqlalchemy.filter import (
    _orm_operator_transformer,  # ruff:ignore[import-private-name]
)
from pydantic import field_validator
from pydantic.fields import FieldInfo
from sqlalchemy import Select, or_
from sqlalchemy.orm import DeclarativeBase

from app.queries.alias_registry import Aliases
from app.utils.pattern import convert_to_ilike_pattern

NESTED_SEPARATOR = "__"
ILIKE_SEARCH_FIELDS = ["name", "description"]
ILIKE_SEARCH_FIELD_NAME = "ilike_search"
# fields selecting the values of a facet, ignored when computing that facet
FACET_SELECTION_FIELDS = frozenset(
    {
        "id",
        "name",
        "pref_label",
        "sub_id",
        "acronym",
        "annotation_value",
    }
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Prefix:
    """Query param prefix of a nested filter field, when it must differ from the field name.

    Example: `Annotated[NestedSpeciesFilter | None, Prefix(value="subject__species")]`
    """

    value: str


def _is_filter_type(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, CustomFilter)


def nested_filter_type(annotation: Any) -> type[CustomFilter] | None:
    """Return the `CustomFilter` subclass in `T` or `T | None`, if any.

    Raises:
        TypeError: If `Annotated` wraps only the filter, because pydantic then drops `Prefix`.
    """
    if get_origin(annotation) is UnionType:
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) != 1:
            return None
        annotation = args[0]
        if get_origin(annotation) is Annotated and _is_filter_type(get_args(annotation)[0]):
            msg = f"Wrap the whole union in Annotated, not only the filter: {annotation!r}"
            raise TypeError(msg)
    return annotation if _is_filter_type(annotation) else None


def nested_prefix(field_name: str, field_info: FieldInfo) -> str:
    for meta in field_info.metadata:
        if isinstance(meta, Prefix):
            return meta.value
    return field_name


class CustomFilter[T: DeclarativeBase](Filter):
    """Custom common filter."""

    class Constants(Filter.Constants):
        ordering_model_fields: list[str]

    @field_validator("*", mode="before")
    @classmethod
    def split_str(cls, value, field):  # pyright: ignore reportIncompatibleMethodOverride  # ruff:ignore[unused-class-method-argument]
        """Prevent splitting field logic from parent class."""
        return value

    @field_validator("order_by", check_fields=False)
    @classmethod
    def restrict_sortable_fields(cls, value: list[str]):
        """Restrict sorting to fields in Constants.ordering_model_fields, stripping +/- prefix."""
        allowed_field_names = getattr(cls.Constants, "ordering_model_fields", None)
        if not allowed_field_names:
            msg = "You cannot sort by any field"
            raise ValueError(msg)

        for name in value:
            field_name = name.lstrip("+-")
            if field_name not in allowed_field_names:
                msg = f"You may only sort by: {', '.join(allowed_field_names)}"
                raise ValueError(msg)

        return value

    @field_validator("*", mode="before", check_fields=False)
    @classmethod
    def validate_order_by(cls, value, field):  # pyright: ignore reportIncompatibleMethodOverride
        """Override parent method to allow fields with __."""
        if field.field_name != cls.Constants.ordering_field_name:
            return value

        if not value:
            return None

        field_name_usages = defaultdict(list)
        duplicated_field_names = set()

        for field_name_with_direction in value:
            field_name = field_name_with_direction.lstrip("+-")

            # different than parent: fields with __ are skipped
            if NESTED_SEPARATOR not in field_name and not hasattr(cls.Constants.model, field_name):
                msg = f"{field_name} is not a valid ordering field."
                raise ValueError(msg)

            # different than parent: a check for prepending space in field name is added
            if field_name.startswith(" "):
                msg = (
                    f"Prepending space found in {field_name}. Please make sure that '+' is encoded "
                    "properly and is not converted into space."
                )
                raise ValueError(msg)

            field_name_usages[field_name].append(field_name_with_direction)
            if len(field_name_usages[field_name]) > 1:
                duplicated_field_names.add(field_name)

        if duplicated_field_names:
            ambiguous_field_names = ", ".join(
                [
                    field_name_with_direction
                    for field_name in sorted(duplicated_field_names)
                    for field_name_with_direction in field_name_usages[field_name]
                ]
            )
            msg = (
                f"Field names can appear at most once for {cls.Constants.ordering_field_name}. "
                f"The following was ambiguous: {ambiguous_field_names}."
            )
            raise ValueError(msg)

        return value

    def filter[T: DeclarativeBase](  # type:ignore[override]
        self,
        query: Select[T],
        aliases: Aliases | None = None,
        *,
        _ancestors: tuple[str, ...] = (),
    ) -> Select[T]:
        """Apply filtering, resolving aliases by dot-qualified path.

        Args:
            query: The select query to filter.
            aliases: Aliases mapping for alias resolution.
            _ancestors: Ancestor filter names leading to this node in the filter hierarchy.
        """
        model = self.Constants.model
        if _ancestors and aliases and (alias_dict := aliases.get(model)):
            model = alias_dict[".".join(_ancestors)]

        for field_name, value in self.filtering_fields:
            field_value = getattr(self, field_name)
            if isinstance(field_value, CustomFilter):
                query = field_value.filter(query, aliases, _ancestors=(*_ancestors, field_name))
            else:
                if "__" in field_name:
                    field_name, operator = field_name.split(NESTED_SEPARATOR)  # ruff:ignore[redefined-loop-name]
                    operator, value = _orm_operator_transformer[operator](value)  # ruff:ignore[redefined-loop-name]
                else:
                    operator = "__eq__"

                if field_name == self.Constants.search_field_name and hasattr(
                    self.Constants, "search_model_fields"
                ):
                    pattern = convert_to_ilike_pattern(value)
                    search_filters = [
                        getattr(model, field).ilike(pattern, escape="\\")
                        for field in self.Constants.search_model_fields
                    ]
                    query = query.filter(or_(*search_filters))
                else:
                    model_field = getattr(model, field_name)
                    query = query.filter(getattr(model_field, operator)(value))
        return query

    def sort(  # type:ignore[override]
        self, query: Select[T], aliases: Aliases | None = None
    ) -> Select[T]:
        """Sort query taking into account nested fields and aliases.

        Nested ordering fields (e.g. "me_model__etype__pref_label") are split into
        [*parts, field_name]. Each part must correspond to a nested CustomFilter field
        on the previous filter (starting from self), so that ordering and filtering use
        the same names even when the filter name differs from the DB relationship name
        (e.g. filter "etype" vs relationship "etypes").

        Aliases are resolved using the accumulated dot-path (e.g. "synaptome.me_model").

        Ordering value examples:
            - creation_date
            - subject__species__name
            - me_model__etype__pref_label
        """
        if not self.ordering_values:
            return query

        for direction, field_name in self._separate_ordering_direction_value():
            model = self.Constants.model

            if NESTED_SEPARATOR in field_name:
                original_field_name = field_name
                *parts, field_name = field_name.split(NESTED_SEPARATOR)  # ruff:ignore[redefined-loop-name]
                filter_cls: type[CustomFilter] = type(self)
                path_parts: list[str] = []

                for part in parts:
                    part_field = filter_cls.model_fields.get(part)
                    nested_cls = nested_filter_type(part_field.annotation) if part_field else None
                    if nested_cls is None:
                        msg = f"Unsupported ordering part {part!r} in {original_field_name!r}"
                        raise ValueError(msg)

                    filter_cls = nested_cls
                    model = filter_cls.Constants.model
                    path_parts.append(part)

                    if aliases and (alias_dict := aliases.get(model)):
                        qualified_key = ".".join(path_parts)
                        model = alias_dict[qualified_key]

            order_by_field = getattr(model, field_name)

            query = query.order_by(getattr(order_by_field, direction)())

        return cast("Select[T]", query)

    def _separate_ordering_direction_value(self) -> list[tuple[Filter.Direction, str]]:
        """Return list of (direction, field_name) ordering fields."""
        return [
            (
                Filter.Direction.desc if field_name.startswith("-") else Filter.Direction.asc,
                field_name.lstrip("+-"),
            )
            for field_name in self.ordering_values
        ]

    def has_filtering_fields(self) -> bool:
        """Return True if any filtering field is not None, considering also nested filters."""
        for field_name, _value in self.filtering_fields:
            field_value = getattr(self, field_name)
            if not isinstance(field_value, CustomFilter):
                return True
            if field_value.has_filtering_fields():
                return True
        return False

    def has_nested_filtering_field(self, name: str) -> bool:
        """Return True if the specified nested field is not None.

        Args:
            name: The name of the nested filtering field. It's possible to specify deeply nested
            filtering fields using the dot notation, e.g. "measurement_kind.pref_label".
        """
        attr = attrgetter(name)(self)
        # ignore nested filters because they are not valid fields
        return not isinstance(attr, CustomFilter) and attr is not None

    def get_nested_filter(self, name: str) -> CustomFilter[T] | None:
        """Return the nested filter if it has filtering fields, or None otherwise.

        Args:
            name: The name of the nested filter. It's possible to specify deeply nested filters
            using the dot notation, e.g. "measurement_annotation.measurement_kind".
        """
        attr = attrgetter(name)(self)
        if isinstance(attr, CustomFilter) and attr.has_filtering_fields():
            return attr
        return None

    @property
    def nested_ordering_fields(self) -> list[str]:
        """Nested ordering fields."""
        return [
            field_name
            for _, field_name in self._separate_ordering_direction_value()
            if NESTED_SEPARATOR in field_name
        ]

    def without_facet_filters(self, facet_key: str, *, label_field: str | None = None) -> Self:
        """Return a copy without the filters selecting the values of the given facet.

        Each facet ignores the filters on its own values, so that it lists the values that can be
        added to the selection, while the other filters still apply.

        For a nested facet, the fields of its node in `FACET_SELECTION_FIELDS` and `label_field`
        are removed, with all their operators; its other fields and nested filters are kept.
        For a facet on a column of the root filter, the fields of that column are removed.

        Args:
            facet_key: dotted path of the facet, e.g. "subject.species" or "workflow_type".
            label_field: name of the label column of the facet, e.g. "label" for ion channels.

        Example:
            With `subject__species__name="Mus musculus"` and `subject__name="foo"`, the copy
            for the facet "subject.species" keeps only `subject__name`.
        """
        result = self.model_copy(deep=True)
        node: CustomFilter | None = result
        node_cls: type[CustomFilter] = type(self)
        for part in facet_key.split("."):
            field_info = node_cls.model_fields.get(part)
            nested_cls = nested_filter_type(field_info.annotation) if field_info else None
            if nested_cls is None:
                if part == facet_key and result.clear_fields({facet_key}, check=True):
                    return result
                msg = f"Not allowed as facet_key: {facet_key!r}"
                raise RuntimeError(msg)
            node_cls = nested_cls
            node = getattr(node, part) if node is not None else None
        if node is not None:
            node.clear_fields(FACET_SELECTION_FIELDS | ({label_field} if label_field else set()))
        return result

    def clear_fields(self, names: set[str] | frozenset[str], *, check: bool = False) -> bool:
        """Set to None the non-nested fields whose name, without operator, is in `names`.

        Args:
            names: field names without operator, e.g. {"id", "name"}.
            check: if True, return False without changes when no field matches the names.

        Returns:
            True if any field of the model matches the names, False otherwise.
        """
        matching = [
            name
            for name, info in type(self).model_fields.items()
            if name.split(NESTED_SEPARATOR)[0] in names
            and name != self.Constants.ordering_field_name
            and nested_filter_type(info.annotation) is None
        ]
        if check and not matching:
            return False
        for name in matching:
            if getattr(self, name) is not None:
                setattr(self, name, None)
        return bool(matching)
