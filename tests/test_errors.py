import uuid

import pytest
import sqlalchemy as sa
from psycopg.errors import ForeignKeyViolation
from sqlalchemy.exc import IntegrityError

from app import errors as test_module
from app.db.model import License, Subject

from tests.utils import MISSING_ID


def test_errors():
    error = test_module.ApiError(
        message="Test error",
        error_code=test_module.ApiErrorCode.INVALID_REQUEST,
    )

    assert isinstance(error, Exception)
    assert error.message == "Test error"
    assert error.error_code == "INVALID_REQUEST"
    assert error.http_status_code == 400
    assert error.details is None
    assert error.log_level == "WARNING"

    assert repr(error) == (
        "ApiError(message='Test error', error_code=INVALID_REQUEST, "
        "http_status_code=400, details=None)"
    )
    assert str(error) == (
        "message='Test error' error_code=INVALID_REQUEST http_status_code=400 details=None"
    )


def test_ensure_result(db):
    with (
        pytest.raises(test_module.ApiError) as exc_info,
        test_module.ensure_result(error_message="Custom error"),
    ):
        db.execute(sa.select(Subject)).scalar_one()

    assert exc_info.value.http_status_code == 404
    assert exc_info.value.error_code == test_module.ApiErrorCode.ENTITY_NOT_FOUND
    assert exc_info.value.message == "Custom error"
    assert exc_info.value.log_level == "INFO"


def test_ensure_uniqueness(db, user_id):
    query = sa.insert(License).values(
        id=MISSING_ID,
        name="Test License",
        description="a license description",
        label="test label",
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    db.execute(query)
    with (
        pytest.raises(test_module.ApiError) as exc_info,
        test_module.ensure_uniqueness(error_message="Custom error"),
    ):
        db.execute(query)

    assert exc_info.value.http_status_code == 409
    assert exc_info.value.error_code == test_module.ApiErrorCode.ENTITY_DUPLICATED
    assert exc_info.value.message == "Custom error"


def test_suppress_unique_violation(db, user_id):
    query = sa.insert(License).values(
        id=MISSING_ID,
        name="Test License",
        description="a license description",
        label="test label",
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    db.execute(query)
    with test_module.suppress_unique_violation(), db.begin_nested():
        db.execute(query)

    with (
        pytest.raises(IntegrityError) as exc_info,
        test_module.suppress_unique_violation(),
        db.begin_nested(),
    ):
        db.execute(query.values(id=uuid.uuid4(), name="Other License", created_by_id=MISSING_ID))

    assert isinstance(exc_info.value.orig, ForeignKeyViolation)
