"""Tests for app.filters.base."""

import uuid

import pytest

from app.filters.cell_morphology import CellMorphologyFilter
from app.filters.ion_channel_recording import IonChannelRecordingFilter
from app.filters.single_neuron_synaptome import SingleNeuronSynaptomeFilter
from app.filters.workflow_run import WorkflowRunFilter

from tests.utils import USER_SUB_ID_1

ME_MODEL_ID = uuid.uuid4()
HIERARCHY_ID = uuid.uuid4()


def _fields(filter_model):
    return dict(filter_model.filtering_fields)


def test_without_facet_filters_nested():
    filter_model = SingleNeuronSynaptomeFilter.model_validate(
        {
            "name": "synaptome",
            "me_model": {
                "id__in": [ME_MODEL_ID],
                "name__ilike": "me-model",
                "validation_status": "done",
                "etype": {"pref_label": "etype-0"},
            },
            "order_by": ["name"],
        }
    )
    expected_original = _fields(filter_model)

    result = filter_model.without_facet_filters("me_model", label_field="name")

    # the selection fields of the node are removed, its other fields and child nodes are kept
    assert _fields(result) == {
        "name": "synaptome",
        "me_model": {"validation_status": "done", "etype": {"pref_label": "etype-0"}},
    }
    assert result.order_by == ["name"]
    assert _fields(filter_model) == expected_original

    # a child facet keeps the fields of its parent
    result = filter_model.without_facet_filters("me_model.etype", label_field="pref_label")
    assert _fields(result)["me_model"] == {
        "id__in": [ME_MODEL_ID],
        "name__ilike": "me-model",
        "validation_status": "done",
        "etype": {},
    }


def test_without_facet_filters_brain_region():
    filter_model = CellMorphologyFilter.model_validate(
        {
            "brain_region": {
                "acronym__in": ["SSp-ll6"],
                "annotation_value": 997,
                "hierarchy_id": HIERARCHY_ID,
            }
        }
    )
    result = filter_model.without_facet_filters("brain_region", label_field="name")
    assert _fields(result) == {"brain_region": {"hierarchy_id": HIERARCHY_ID}}


def test_without_facet_filters_dotted_key():
    filter_model = CellMorphologyFilter.model_validate(
        {
            "subject": {
                "name": "subject-0",
                "species": {"name": "Mus musculus"},
                "strain": {"name": "strain-0"},
            },
            "ilike_search": "morph",
        }
    )
    result = filter_model.without_facet_filters("subject.species", label_field="name")
    assert _fields(result) == {
        "ilike_search": "morph",
        "subject": {"name": "subject-0", "species": {}, "strain": {"name": "strain-0"}},
    }


def test_without_facet_filters_label_field():
    filter_model = IonChannelRecordingFilter.model_validate(
        {"ion_channel": {"name": "Kv11.1", "label": "K<SUB>v</SUB>11.1", "gene": "KCNH2"}}
    )
    result = filter_model.without_facet_filters("ion_channel", label_field="label")
    assert _fields(result) == {"ion_channel": {"gene": "KCNH2"}}

    # without label_field, only the default selection fields are removed
    result = filter_model.without_facet_filters("ion_channel")
    assert _fields(result) == {"ion_channel": {"label": "K<SUB>v</SUB>11.1", "gene": "KCNH2"}}


def test_without_facet_filters_platform_user():
    filter_model = WorkflowRunFilter.model_validate(
        {
            "created_by": {"sub_id": USER_SUB_ID_1, "pref_label__in": ["user"]},
            "updated_by": {"pref_label": "user"},
        }
    )
    result = filter_model.without_facet_filters("created_by", label_field="pref_label")
    assert _fields(result) == {"created_by": {}, "updated_by": {"pref_label": "user"}}


def test_without_facet_filters_column():
    filter_model = WorkflowRunFilter.model_validate(
        {
            "name": "run",
            "workflow_type": "memodel_build__campaign",
            "workflow_type__in": ["circuit_extraction__campaign"],
        }
    )
    result = filter_model.without_facet_filters("workflow_type")
    assert _fields(result) == {"name": "run"}


def test_without_facet_filters_unset_node():
    filter_model = SingleNeuronSynaptomeFilter.model_validate({"name": "synaptome"})
    assert filter_model.me_model is None

    result = filter_model.without_facet_filters("me_model.etype")
    assert _fields(result) == {"name": "synaptome"}


@pytest.mark.parametrize("facet_key", ["unknown", "name.species", "me_model.unknown", "brain"])
def test_without_facet_filters_invalid_key(facet_key):
    filter_model = SingleNeuronSynaptomeFilter.model_validate({"name": "synaptome"})
    with pytest.raises(RuntimeError, match="Not allowed as facet_key"):
        filter_model.without_facet_filters(facet_key)
