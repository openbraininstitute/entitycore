import pytest

from app.dependencies.common import WithFacets, facets_query
from app.errors import ApiError


def test_with_facets_defaults():
    assert WithFacets().facet_exclude == []
    assert WithFacets(with_facets=True).facet_exclude == []
    assert facets_query() == WithFacets()


def test_with_facets_facet_exclude():
    result = facets_query(with_facets=True, facet_exclude=["workflow_type"])
    assert result == WithFacets(with_facets=True, facet_exclude=["workflow_type"])

    with pytest.raises(ApiError, match="requires `with_facets=true`"):
        WithFacets(facet_exclude=["workflow_type"])
