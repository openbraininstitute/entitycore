from datetime import timedelta
from typing import Annotated

import pytest
from pydantic import AfterValidator, Field, NonNegativeInt, ValidationError
from pydantic.json_schema import SkipJsonSchema

from app.schemas.base import AuthorizationOptionalPublicMixin, Schema
from app.schemas.utils import make_update_schema


class _ExampleCreate(Schema, AuthorizationOptionalPublicMixin):
    name: str
    secret: str


def _reject_traversal(value: str) -> str:
    if ".." in value:
        msg = "traversal not allowed"
        raise ValueError(msg)
    return value


class _ConstrainedCreate(Schema):
    count: NonNegativeInt
    weight: Annotated[float | None, Field(gt=0.0)] = None
    t_start: Annotated[float, Field(allow_inf_nan=False)]
    items: Annotated[list[str], Field(min_length=1)]
    age: Annotated[timedelta | None, Field(gt=timedelta(0))] = None
    path: Annotated[str, AfterValidator(_reject_traversal)]
    hidden: SkipJsonSchema[str | None] = None
    kept: Annotated[str, Field(min_length=2)]


def test_make_update_schema_default_exclusions():
    update = make_update_schema(_ExampleCreate, "ExampleUserUpdate")
    assert "authorized_public" not in update.model_fields
    assert sorted(update.model_fields) == ["name", "secret"]
    assert update.model_config.get("extra") == "forbid"


def test_make_update_schema_empty_exclusions_opt_out():
    update = make_update_schema(_ExampleCreate, "ExampleAdminUpdate", excluded_fields=set())
    assert "authorized_public" in update.model_fields
    update.model_validate({"authorized_public": True})


def test_make_update_schema_merges_default_exclusions():
    update = make_update_schema(_ExampleCreate, "ExampleMergedUpdate", excluded_fields={"secret"})
    assert sorted(update.model_fields) == ["name"]
    assert "authorized_public" not in update.model_fields
    assert "secret" not in update.model_fields


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "x", "authorized_public": True},
        {"name": "x", "unknown": 1},
    ],
)
def test_make_update_schema_forbids_excluded_and_unknown(payload):
    update = make_update_schema(_ExampleCreate, "ExampleForbidUpdate")
    with pytest.raises(ValidationError) as exc_info:
        update.model_validate(payload)
    assert exc_info.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.parametrize(
    "payload",
    [
        {"count": -1},
        {"weight": 0.0},
        {"weight": -1.5},
        {"t_start": float("nan")},
        {"t_start": float("inf")},
        {"items": []},
        {"age": timedelta(0)},
        {"path": "../secret"},
        {"kept": "a"},
    ],
)
def test_make_update_schema_preserves_field_constraints(payload):
    update = make_update_schema(
        _ConstrainedCreate,
        "ConstrainedUpdate",
        preserved_fields={"kept"},
    )
    with pytest.raises(ValidationError):
        update.model_validate({"kept": "ok"} | payload)


def test_make_update_schema_allows_none_and_preserves_json_schema_metadata():
    update = make_update_schema(
        _ConstrainedCreate,
        "ConstrainedUpdateValid",
        preserved_fields={"kept"},
    )
    parsed = update.model_validate(
        {
            "kept": "ok",
            "count": None,
            "weight": None,
            "t_start": None,
            "items": None,
            "age": None,
            "path": None,
            "hidden": None,
        }
    )
    assert parsed.model_dump() == {
        "count": None,
        "weight": None,
        "t_start": None,
        "items": None,
        "age": None,
        "path": None,
        "hidden": None,
        "kept": "ok",
    }
    schema = update.model_json_schema()
    assert "hidden" not in schema["properties"]
    assert schema["properties"]["count"]["anyOf"][0]["minimum"] == 0
    assert schema["properties"]["weight"]["anyOf"][0]["exclusiveMinimum"] == pytest.approx(0.0)
