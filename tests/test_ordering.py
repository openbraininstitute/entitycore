import importlib
import pkgutil
from unittest.mock import ANY

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import ColumnProperty

from app import filters as filters_package
from app.application import app
from app.db.model import CellMorphology, License
from app.filters.base import NESTED_SEPARATOR, CustomFilter, nested_filter_type
from app.filters.cell_morphology import CellMorphologyFilter
from app.filters.subject import NestedSubjectFilter

from tests.utils import PROJECT_ID, add_all_db, check_sort_by_field

ROUTE_LICENSE = "/license"
ROUTE_MORPHOLOGY = "/cell-morphology"


def test_license_ordering(db, client, user_id):
    count = 10
    items = [
        {"name": f"name_{i}", "label": f"label_{i}", "description": f"description_{i}"}
        for i in range(count)
    ]
    add_all_db(
        db,
        [License(**item | {"created_by_id": user_id, "updated_by_id": user_id}) for item in items],
        same_timestamps=True,
    )

    response = client.get(ROUTE_LICENSE)
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == count
    assert all(d["creation_date"] == data[0]["creation_date"] for d in data)
    check_sort_by_field(data, "id")


def test_cell_morphology_ordering(
    db, client, subject_id, license_id, brain_region_id, user_id, cell_morphology_protocol_id
):
    count = 10
    items = [
        {
            "name": f"name_{i}" if i < count / 2 else f"name_to_find_{i}",
            "description": f"description_{i}",
            "brain_region_id": str(brain_region_id),
            "cell_morphology_protocol_id": str(cell_morphology_protocol_id),
            "subject_id": str(subject_id),
            "location": {"x": 10, "y": 20, "z": 30},
            "license_id": str(license_id),
            "legacy_id": ["Test Legacy ID"],
            "created_by_id": user_id,
            "updated_by_id": user_id,
            "authorized_project_id": PROJECT_ID,
        }
        for i in range(count)
    ]

    add_all_db(
        db,
        [CellMorphology(**item) for item in items],
        same_timestamps=True,
    )

    response = client.get(ROUTE_MORPHOLOGY)
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == count
    assert all(d["creation_date"] == data[0]["creation_date"] for d in data)
    check_sort_by_field(data, "id")

    response = client.get(ROUTE_MORPHOLOGY, params={"name__ilike": "to_find"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == count // 2
    check_sort_by_field(data, "id")

    response = client.get(ROUTE_MORPHOLOGY, params={"name__ilike": "to_find", "order_by": "name"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == count // 2
    check_sort_by_field(data, "name")

    response = client.get(ROUTE_MORPHOLOGY, params={"name__ilike": "to_find", "order_by": "-name"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == count // 2
    check_sort_by_field(data, "name", how="descending")


def test_order_by_openapi_schema():
    """Test the full OpenAPI schema shape for order_by, including enum expansion and description."""
    schema = app.openapi()
    params = {p["name"]: p for p in schema["paths"]["/cell-morphology"]["get"]["parameters"]}

    assert params["order_by"] == {
        "name": "order_by",
        "in": "query",
        "required": False,
        "schema": {
            "type": "array",
            "items": {"type": "string", "enum": ANY},
            "default": ["-creation_date"],
            "title": "Order By",
        },
    }
    assert params["order_by"]["schema"]["items"]["enum"] == [
        f"{prefix}{f}"
        for prefix in ("", "+", "-")
        for f in CellMorphologyFilter.Constants.ordering_model_fields
    ]


def test_sort_unsupported_nested_ordering_part():
    """Test that sorting by a nested field with an unsupported intermediate part raises an error."""

    # Use model_construct to bypass the ordering_model_fields validator
    invalid_filter = CellMorphologyFilter.model_construct(
        order_by=["subject__bad_part__name"],
        subject=NestedSubjectFilter(),
    )
    with pytest.raises(
        ValueError,
        match="Unsupported ordering part 'bad_part' in 'subject__bad_part__name'",
    ):
        invalid_filter.sort(sa.select(CellMorphology))


def _all_filters() -> list[type[CustomFilter]]:
    for module in pkgutil.iter_modules(filters_package.__path__):
        importlib.import_module(f"{filters_package.__name__}.{module.name}")
    result, stack = [], [CustomFilter]
    while stack:
        cls = stack.pop()
        for subclass in cls.__subclasses__():
            stack.append(subclass)
            if getattr(subclass.Constants, "ordering_model_fields", None):
                result.append(subclass)
    return sorted(set(result), key=lambda c: f"{c.__module__}.{c.__qualname__}")


def _resolve_ordering_field(filter_cls: type[CustomFilter], field: str):
    *parts, field_name = field.split(NESTED_SEPARATOR)
    for part in parts:
        part_field = filter_cls.model_fields.get(part)
        nested_cls = nested_filter_type(part_field.annotation) if part_field else None
        assert nested_cls is not None, f"{part!r} is not a nested filter of {filter_cls}"
        filter_cls = nested_cls
    model = filter_cls.Constants.model
    attribute = getattr(model, field_name, None)
    assert attribute is not None, f"{model.__name__} has no attribute {field_name!r}"
    return attribute


@pytest.mark.parametrize("filter_cls", _all_filters(), ids=lambda c: c.__qualname__)
def test_ordering_model_fields(filter_cls):
    """Check that every sortable field of every filter resolves to a column."""
    ordering_fields = filter_cls.Constants.ordering_model_fields
    assert len(ordering_fields) == len(set(ordering_fields))

    for field in ordering_fields:
        attribute = _resolve_ordering_field(filter_cls, field)
        prop = getattr(attribute, "property", None)
        # hybrid properties used for sorting expose an SQL expression instead of a mapper property
        assert isinstance(prop, ColumnProperty) or prop is None, (
            f"{filter_cls.__qualname__}: {field!r} is not a column"
        )
        assert isinstance(attribute.__clause_element__(), sa.ColumnElement), field

    # pydantic doesn't validate defaults, so a wrong default order_by would only fail at query time
    order_by_field = filter_cls.model_fields.get(filter_cls.Constants.ordering_field_name)
    if order_by_field and order_by_field.default:
        for value in order_by_field.default:
            assert value.lstrip("+-") in ordering_fields, value
