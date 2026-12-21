"""Tests for app.filters.base."""

import importlib
import pkgutil
import uuid

import pytest

import app.filters
from app.dependencies.filter import _flatten_fields, _unflatten
from app.filters.base import CustomFilter, FieldPath, flat_field_paths
from app.filters.cell_morphology import CellMorphologyFilter
from app.filters.single_neuron_synaptome_simulation import SingleNeuronSynaptomeSimulationFilter
from app.filters.workflow_run import WorkflowRunFilter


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
def test_flat_field_paths_match_query_params(filter_model):
    query_params = set(_flatten_fields(filter_model)) - {"order_by"}
    assert set(flat_field_paths(filter_model)) == query_params


@pytest.mark.parametrize("filter_model", _all_filter_classes(), ids=lambda c: c.__qualname__)
def test_flat_field_paths_match_parsed_fields(filter_model):
    # each query param is parsed into the field at its path
    for name, path in flat_field_paths(filter_model).items():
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
