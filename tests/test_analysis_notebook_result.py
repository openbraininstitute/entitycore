import pytest

from app.db.model import AnalysisNotebookResult
from app.db.types import EntityLifecycleStatus, EntityType

from .utils import (
    assert_request,
    check_admin_create_one,
    check_authorization,
    check_creation_fields,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_update_one,
    check_missing,
    check_pagination,
    count_db_class,
)

ROUTE = "analysis-notebook-result"
ADMIN_ROUTE = "/admin/analysis-notebook-result"
MODEL = AnalysisNotebookResult


@pytest.fixture
def json_data(analysis_notebook_result_json_data):
    return analysis_notebook_result_json_data


@pytest.fixture
def model(analysis_notebook_result):
    return analysis_notebook_result


@pytest.fixture
def create_id(client, json_data):
    def _create_id(**kwargs):
        return assert_request(client.post, url=ROUTE, json=json_data | kwargs).json()["id"]

    return _create_id


def _assert_read_response(data, json_data):
    assert "id" in data
    assert "authorized_public" in data
    assert "authorized_project_id" in data
    assert "assets" in data
    assert data["name"] == json_data["name"]
    assert data["description"] == json_data["description"]
    assert data["type"] == EntityType.analysis_notebook_result

    check_creation_fields(data)


def test_update_one(clients, json_data):
    check_entity_update_one(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=json_data,
        patch_payload={
            "name": "name",
            "description": "description",
        },
        optional_payload=None,
    )


def test_create_one(client, json_data):
    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    _assert_read_response(data, json_data)


def test_admin_create_one(db, clients, json_data, mock_virtual_lab_api):
    check_admin_create_one(
        db=db,
        clients=clients,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        json_data=json_data,
        mock_virtual_lab_api=mock_virtual_lab_api,
    )


def test_user_read_one(client, model, json_data):
    data = assert_request(client.get, url=f"{ROUTE}/{model.id}").json()
    _assert_read_response(data, json_data)


def test_admin_read_one(client_admin, model, json_data):
    data = assert_request(client_admin.get, url=f"/admin/{ROUTE}/{model.id}").json()
    _assert_read_response(data, json_data)


def test_read_many_1(client, model, json_data):
    data = assert_request(client.get, url=f"{ROUTE}").json()["data"]

    assert len(data) == 1

    assert data[0]["id"] == str(model.id)
    _assert_read_response(data[0], json_data)

    data = assert_request(client.get, url=ROUTE, params={"lifecycle_status": "active"}).json()[
        "data"
    ]
    assert len(data) == 1


def test_read_many_2(clients, json_data):
    check_entity_read_many(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=json_data,
    )


def test_delete_one(db, clients, json_data):
    check_entity_delete_one(
        db=db,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=json_data,
        expected_counts_before={
            AnalysisNotebookResult: 1,
        },
        expected_counts_after={
            AnalysisNotebookResult: 0,
        },
    )


def test_delete_one_public_draft(db, clients, json_data):
    def _create_id(client, lifecycle_status):
        data = json_data | {"authorized_public": True, "lifecycle_status": lifecycle_status}
        return assert_request(client.post, url=ROUTE, json=data).json()["id"]

    def _assert_forbidden(client, model_id):
        data = assert_request(
            client.delete, url=f"{ROUTE}/{model_id}", expected_status_code=403
        ).json()
        assert data["error_code"] == "ENTITY_FORBIDDEN"

    model_id = _create_id(clients.user_3, EntityLifecycleStatus.draft)

    # project admins may not delete public draft entities they did not create
    _assert_forbidden(clients.user_1, model_id)
    # users without access to the project may not delete public draft entities
    _assert_forbidden(clients.user_2, model_id)
    _assert_forbidden(clients.maintainer_2, model_id)

    # project members may delete public draft entities they have created
    assert_request(clients.user_3.delete, url=f"{ROUTE}/{model_id}")
    assert count_db_class(db, MODEL) == 0

    # project admins may delete public draft entities they have created
    model_id = _create_id(clients.user_1, EntityLifecycleStatus.draft)
    assert_request(clients.user_1.delete, url=f"{ROUTE}/{model_id}")
    assert count_db_class(db, MODEL) == 0

    # creators may not delete public entities that are no longer draft
    for status in (EntityLifecycleStatus.active, EntityLifecycleStatus.disqualified):
        model_id = _create_id(clients.user_3, status)
        _assert_forbidden(clients.user_3, model_id)
        _assert_forbidden(clients.user_1, model_id)


def test_missing(client):
    check_missing(ROUTE, client)


def test_authorization(client_user_1, client_user_2, client_no_project, json_data):
    check_authorization(ROUTE, client_user_1, client_user_2, client_no_project, json_data)


def test_pagination(client, create_id):
    check_pagination(ROUTE, client, create_id)
