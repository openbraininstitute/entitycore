"""Tests for app.queries.filter."""

from unittest.mock import MagicMock

import pytest

from app.errors import ApiError
from app.filters.base import FieldPath
from app.filters.cell_morphology import CellMorphologyFilter
from app.filters.workflow_run import WorkflowRunFilter
from app.queries.filter import filter_from_db, resolve_facet_exclude


def test_filter_from_db_raises_on_invalid_facet_key():
    """Facet key not present in join_specs must raise."""
    query = MagicMock()
    filter_model = MagicMock()
    with pytest.raises(RuntimeError, match="Not allowed as facet_key"):
        filter_from_db(query, filter_model, join_specs={}, facet_key="nonexistent")


def test_resolve_facet_exclude():
    result = resolve_facet_exclude(
        CellMorphologyFilter,
        facet_keys=["subject.species", "brain_region", "mtype"],
        names=["subject__species__name__in", "brain_region__acronym", "subject__species__id"],
    )
    assert result == {
        "subject.species": [
            FieldPath(node=("subject", "species"), field="name__in"),
            FieldPath(node=("subject", "species"), field="id"),
        ],
        "brain_region": [FieldPath(node=("brain_region",), field="acronym")],
    }

    result = resolve_facet_exclude(
        WorkflowRunFilter,
        facet_keys=["workflow_type", "created_by"],
        names=["workflow_type__in", "workflow_type__in", "created_by__id"],
    )
    assert result == {
        "workflow_type": [FieldPath(node=(), field="workflow_type__in")],
        "created_by": [FieldPath(node=("created_by",), field="id")],
    }


@pytest.mark.parametrize(
    "names",
    [
        ["unknown"],
        ["name"],  # a filter without facet
        ["subject__name"],  # the facet is subject.species, not subject
        ["order_by"],
    ],
)
def test_resolve_facet_exclude_invalid(names):
    with pytest.raises(ApiError) as exc_info:
        resolve_facet_exclude(
            CellMorphologyFilter, facet_keys=["subject.species", "mtype"], names=names
        )
    error = exc_info.value
    assert error.http_status_code == 422
    assert error.details["invalid_values"] == names
    assert "subject__species__name__in" in error.details["allowed_values"]
    assert "mtype__pref_label" in error.details["allowed_values"]
    assert "subject__name" not in error.details["allowed_values"]


def test_resolve_facet_exclude_deprecated():
    # the deprecated sub_id filters belong to the created_by facet, but are not accepted
    for name in ["created_by__sub_id", "created_by__sub_id__in"]:
        with pytest.raises(ApiError) as exc_info:
            resolve_facet_exclude(WorkflowRunFilter, facet_keys=["created_by"], names=[name])
        allowed_values = exc_info.value.details["allowed_values"]
        assert exc_info.value.details["invalid_values"] == [name]
        assert "created_by__id" in allowed_values
        assert "created_by__id__in" in allowed_values
        assert not any("sub_id" in value for value in allowed_values)

    result = resolve_facet_exclude(
        WorkflowRunFilter, facet_keys=["created_by"], names=["created_by__id"]
    )
    assert result == {"created_by": [FieldPath(node=("created_by",), field="id")]}
