"""Tests for app.filters.base."""

import importlib
import pkgutil
import uuid
from typing import Annotated

import pydantic
import pytest
import sqlalchemy as sa

import app.filters
from app.db.model import PlatformUser, Species
from app.dependencies.filter import _unflatten
from app.filters.base import CustomFilter, FieldPath, Prefix, flat_field_paths
from app.filters.cell_morphology import CellMorphologyFilter
from app.filters.platform_user import NestedPlatformUserFilter
from app.filters.single_neuron_synaptome_simulation import SingleNeuronSynaptomeSimulationFilter
from app.filters.workflow_run import WorkflowRunFilter


def test_without_fields():
    user_id = uuid.uuid4()
    filter_model = WorkflowRunFilter.model_validate(
        {
            "name": "run",
            "workflow_type": "memodel_build__campaign",
            "created_by": {"id": user_id, "pref_label__in": ["user"]},
        }
    )
    result = filter_model.without_fields(
        [FieldPath(node=(), field="workflow_type"), FieldPath(node=("created_by",), field="id")]
    )

    assert dict(result.filtering_fields) == {
        "name": "run",
        "created_by": {"pref_label__in": ["user"]},
    }
    assert filter_model.workflow_type == "memodel_build__campaign"
    assert filter_model.created_by.id == user_id


def test_without_fields_unset_node():
    filter_model = CellMorphologyFilter.model_validate({"name": "morph"})
    assert filter_model.subject is None

    result = filter_model.without_fields([FieldPath(node=("subject", "species"), field="name")])
    assert dict(result.filtering_fields) == {"name": "morph"}


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (FieldPath(node=("subject", "species"), field="name__in"), "subject.species"),
        (FieldPath(node=("created_by",), field="sub_id"), "created_by"),
        (FieldPath(node=(), field="workflow_type__in"), "workflow_type"),
        (FieldPath(node=(), field="name"), "name"),
    ],
)
def test_field_path_facet_key(path, expected):
    assert path.facet_key == expected


def test_platform_user_filter_remaps_sub_id():
    sub_id, other_id = uuid.uuid4(), uuid.uuid4()

    result = NestedPlatformUserFilter(sub_id=sub_id, sub_id__in=[sub_id])
    assert dict(result.filtering_fields) == {"id": sub_id, "id__in": [sub_id]}
    assert "sub_id" not in result.model_fields_set

    # id and id__in win when both are given
    result = NestedPlatformUserFilter(sub_id=sub_id, id=other_id)
    assert dict(result.filtering_fields) == {"id": other_id}
    result = NestedPlatformUserFilter(sub_id__in=[sub_id], id__in=[other_id])
    assert dict(result.filtering_fields) == {"id__in": [other_id]}

    # the filter is not changed while querying
    result = NestedPlatformUserFilter.model_validate({"sub_id": sub_id})
    fields_set = set(result.model_fields_set)
    result.filter(sa.select(PlatformUser))
    assert result.model_fields_set == fields_set
    assert dict(result.filtering_fields) == {"id": sub_id}


@pytest.mark.parametrize("value", ["user", 1])
def test_platform_user_filter_invalid_input(value):
    # the remap leaves non-dict input to the model validation
    with pytest.raises(pydantic.ValidationError, match="valid dictionary or instance"):
        WorkflowRunFilter.model_validate({"created_by": value})


def _all_filter_classes():
    for module in pkgutil.iter_modules(app.filters.__path__):
        importlib.import_module(f"app.filters.{module.name}")
    pending, found = [CustomFilter], set()
    while pending:
        for subclass in pending.pop().__subclasses__():
            if subclass not in found:
                found.add(subclass)
                pending.append(subclass)
    return sorted(
        (cls for cls in found if cls.__module__.startswith("app.filters.")),
        key=lambda c: f"{c.__module__}.{c.__qualname__}",
    )


@pytest.mark.parametrize("filter_model", _all_filter_classes(), ids=lambda c: c.__qualname__)
def test_flat_field_paths_match_parsed_fields(filter_model):
    # each query param is parsed into the field at its path, except the deprecated ones
    for name, path in flat_field_paths(filter_model).items():
        if path.deprecated:
            continue
        node = _unflatten(filter_model, {name: None})
        for part in path.node:
            node = getattr(node, part)
        assert path.field in node.model_fields_set, name


def test_flat_field_paths():
    paths = flat_field_paths(CellMorphologyFilter)
    assert paths["name__ilike"] == FieldPath(node=(), field="name__ilike")
    assert paths["subject__name"] == FieldPath(node=("subject",), field="name")
    assert paths["subject__species__name__in"] == FieldPath(
        node=("subject", "species"), field="name__in"
    )
    assert "order_by" not in paths

    # the Prefix of a nested filter is not combined with the prefix of its parent
    paths = flat_field_paths(SingleNeuronSynaptomeSimulationFilter)
    assert paths["synaptome__me_model__name"] == FieldPath(
        node=("synaptome", "me_model"), field="name"
    )
    assert paths["me_model__etype__pref_label"] == FieldPath(
        node=("synaptome", "me_model", "etype"), field="pref_label"
    )


def test_flat_field_paths_deprecated():
    paths = flat_field_paths(WorkflowRunFilter)
    assert paths["created_by__sub_id"].deprecated
    assert paths["created_by__sub_id__in"].deprecated
    assert not paths["created_by__id"].deprecated


class _NameFilter(CustomFilter):
    name: str | None = None

    class Constants(CustomFilter.Constants):
        model = Species


class _DuplicatePrefixFilter(CustomFilter):
    first: Annotated[_NameFilter | None, Prefix(value="shared")] = None
    second: Annotated[_NameFilter | None, Prefix(value="shared")] = None

    class Constants(CustomFilter.Constants):
        model = Species


def test_flat_field_paths_rejects_duplicate_query_params():
    with pytest.raises(ValueError, match="Duplicate query parameter 'shared__name'"):
        flat_field_paths(_DuplicatePrefixFilter)
