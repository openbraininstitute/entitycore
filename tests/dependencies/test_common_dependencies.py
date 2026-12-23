import pytest

from app.dependencies import common as test_module
from app.errors import ApiError


def test_with_facets_defaults():
    assert test_module.WithFacets().facet_exclude == []
    assert test_module.WithFacets(with_facets=True).facet_exclude == []
    assert test_module.facets_query() == test_module.WithFacets()


def test_with_facets_facet_exclude():
    result = test_module.facets_query(with_facets=True, facet_exclude=["workflow_type"])
    assert result == test_module.WithFacets(with_facets=True, facet_exclude=["workflow_type"])

    with pytest.raises(ApiError, match="requires `with_facets=true`"):
        test_module.WithFacets(facet_exclude=["workflow_type"])
