import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.model import ValidationResult

from .utils import (
    PROJECT_ID,
    USER_SUB_ID_1,
    assert_request,
    check_admin_create_one,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_update_one,
)

MODEL = ValidationResult
ROUTE = "/validation-result"
ADMIN_ROUTE = "/admin/validation-result"


@pytest.fixture
def json_data(emodel_id):
    return {
        "passed": True,
        "validated_entity_id": str(emodel_id),
        "name": "test_validation_result",
        "description": "Step at 130% of rheobase.",
        "authorized_public": False,
    }


@pytest.fixture
def public_json_data(public_emodel_id):
    return {
        "passed": True,
        "validated_entity_id": str(public_emodel_id),
        "name": "test_validation_result",
        "description": "Step at 130% of rheobase.",
        "authorized_public": True,
    }


@pytest.fixture
def create(client, json_data):
    def _create(**kwargs):
        return assert_request(client.post, url=ROUTE, json=json_data | kwargs).json()

    return _create


@pytest.fixture
def model(create):
    return create()


def _assert_read_response(data, json_data):
    assert data["name"] == json_data["name"]
    assert data["passed"] == json_data["passed"]
    assert data["validated_entity_id"] == json_data["validated_entity_id"]
    assert data["description"] == json_data["description"]
    assert data["created_by"]["id"] == data["updated_by"]["id"]
    assert data["creation_date"] == data["update_date"]
    assert "assets" in data


def test_update_one(clients, public_json_data):
    check_entity_update_one(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
        patch_payload={
            "name": "name",
            "passed": False,
            "description": "Step at 130% of rheobase for 1350 ms.",
        },
        optional_payload=None,
    )


def test_read_one(client, client_admin, validation_result_id, json_data):
    data = assert_request(client.get, url=f"{ROUTE}/{validation_result_id}").json()
    _assert_read_response(data, json_data)
    assert data["id"] == validation_result_id

    data = assert_request(client_admin.get, url=f"{ADMIN_ROUTE}/{validation_result_id}").json()
    _assert_read_response(data, json_data)
    assert data["id"] == validation_result_id


def test_read_many(clients, public_json_data):
    check_entity_read_many(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
    )


def test_create_one(client: TestClient, json_data):
    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    _assert_read_response(data, json_data)
    assert data["authorized_public"] is False

    data = assert_request(client.get, url=f"{ROUTE}/{data['id']}").json()
    _assert_read_response(data, json_data)
    assert data["authorized_public"] is False

    data = assert_request(client.get, url=ROUTE).json()["data"][0]
    _assert_read_response(data, json_data)
    assert data["authorized_public"] is False


def test_create_one__description(client, json_data):
    payload = json_data | {
        "description": (
            "Holds the cell at its calibrated holding current for 500 ms, then applies "
            "a step of 200% of rheobase for 1350 ms."
        )
    }
    data = assert_request(client.post, url=ROUTE, json=payload).json()
    _assert_read_response(data, payload)

    data = assert_request(client.get, url=f"{ROUTE}/{data['id']}").json()
    _assert_read_response(data, payload)


def test_create_one__missing_description(client, json_data):
    payload = {key: value for key, value in json_data.items() if key != "description"}
    assert_request(client.post, url=ROUTE, json=payload, expected_status_code=422)


def test_create_one__null_description(client, json_data):
    assert_request(
        client.post,
        url=ROUTE,
        json=json_data | {"description": None},
        expected_status_code=422,
    )


def test_search_description(client, create):
    create(name="spiking", description="Step at 130% of rheobase.")
    create(name="rebound", description="Hyperpolarizing pulse after a long hold.")

    data = assert_request(client.get, url=ROUTE, params={"search": "hyperpolarizing"}).json()

    assert [item["name"] for item in data["data"]] == ["rebound"]


def test_admin_create_one(db, clients, json_data, mock_virtual_lab_api):
    check_admin_create_one(
        db=db,
        clients=clients,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        json_data=json_data,
        mock_virtual_lab_api=mock_virtual_lab_api,
    )


def test_create_one__public(client, public_json_data):
    json_data = public_json_data
    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    _assert_read_response(data, json_data)
    assert data["authorized_public"] is True

    data = assert_request(client.get, url=f"{ROUTE}/{data['id']}").json()
    _assert_read_response(data, json_data)
    assert data["authorized_public"] is True

    data = assert_request(client.get, url=ROUTE).json()["data"][0]
    _assert_read_response(data, json_data)
    assert data["authorized_public"] is True


def test_delete_one(db, clients, public_json_data):
    check_entity_delete_one(
        db=db,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
        expected_counts_before={
            ValidationResult: 1,
        },
        expected_counts_after={
            ValidationResult: 0,
        },
    )


def test_missing(client):
    response = client.get(f"{ROUTE}/{uuid.uuid4()}")
    assert response.status_code == 404

    response = client.get(f"{ROUTE}/notauuid")
    assert response.status_code == 422


def test_filtering__one_entry(client, validation_result_id, emodel_id):
    # no results expected for unrelated id
    data = assert_request(
        client.get,
        url=ROUTE,
        params={"validated_entity_id": str(validation_result_id)},
    ).json()["data"]

    assert len(data) == 0

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"validated_entity_id": str(emodel_id)},
    ).json()["data"]

    assert len(data) == 1
    assert data[0]["validated_entity_id"] == str(emodel_id)


@pytest.fixture
def models(create, ion_channel_recording_id_minimal, emodel_id):
    return [
        create(
            name="m1",
            passed=True,
            validated_entity_id=str(ion_channel_recording_id_minimal),
        ),
        create(
            name="m2",
            passed=False,
            validated_entity_id=str(ion_channel_recording_id_minimal),
        ),
        create(
            name="e1",
            passed=True,
            validated_entity_id=str(emodel_id),
        ),
        create(
            name="e2",
            passed=False,
            validated_entity_id=str(emodel_id),
        ),
    ]


def test_filtering__many_entries(client, models, ion_channel_recording_id_minimal, emodel_id):
    data = assert_request(
        client.get,
        url=ROUTE,
        params={"validated_entity_id": str(ion_channel_recording_id_minimal)},
    ).json()["data"]

    assert len(data) == 2
    assert data[0]["validated_entity_id"] == models[0]["validated_entity_id"]
    assert data[1]["validated_entity_id"] == models[1]["validated_entity_id"]

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"validated_entity_id": str(emodel_id)},
    ).json()["data"]

    assert len(data) == 2
    assert data[0]["validated_entity_id"] == models[2]["validated_entity_id"]
    assert data[1]["validated_entity_id"] == models[3]["validated_entity_id"]

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"created_by__id": USER_SUB_ID_1, "updated_by__id": USER_SUB_ID_1},
    ).json()["data"]
    assert len(data) == len(models)

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "lifecycle_status": "active",
            "created_by__id": USER_SUB_ID_1,
            "updated_by__id": USER_SUB_ID_1,
        },
    ).json()["data"]
    assert len(data) == len(models)


@pytest.mark.parametrize("field", ["creation_date", "update_date"])
def test_sorting(client, models, field):
    expected_ids = [m["id"] for m in models]

    data = assert_request(client.get, url=ROUTE, params={"order_by": field}).json()["data"]
    assert [d["id"] for d in data] == expected_ids

    data = assert_request(client.get, url=ROUTE, params={"order_by": f"-{field}"}).json()["data"]
    assert [d["id"] for d in data] == expected_ids[::-1]


def test_sorting__default(client, models):
    data = assert_request(client.get, url=ROUTE).json()["data"]
    assert [d["id"] for d in data] == [m["id"] for m in reversed(models)]


@pytest.mark.usefixtures("models")
def test_sorting__by_name(client):
    data = assert_request(client.get, url=ROUTE, params={"order_by": "name"}).json()["data"]
    assert [d["name"] for d in data] == ["e1", "e2", "m1", "m2"]

    data = assert_request(client.get, url=ROUTE, params={"order_by": "-name"}).json()["data"]
    assert [d["name"] for d in data] == ["m2", "m1", "e2", "e1"]


def test_sorting__invalid_field(client):
    response = client.get(ROUTE, params={"order_by": "passed"})
    assert response.status_code == 422


@pytest.mark.parametrize("route", [ROUTE, ADMIN_ROUTE])
def test_create_one__entity_type_not_validatable(
    clients,
    json_data,
    morphology_id,
    route,
    mock_virtual_lab_api,
):
    client = clients.admin if route == ADMIN_ROUTE else clients.user_1
    payload = json_data | {"validated_entity_id": str(morphology_id)}
    if route == ADMIN_ROUTE:
        mock_virtual_lab_api()
        payload |= {"authorized_project_id": PROJECT_ID}
    response = assert_request(client.post, url=route, json=payload, expected_status_code=422)
    assert response.json()["error_code"] == "INVALID_REQUEST"
    assert "cell_morphology" in response.json()["message"]


@pytest.mark.parametrize("route", [ROUTE, ADMIN_ROUTE])
def test_update_one__entity_type_not_validatable(
    clients, validation_result_id, morphology_id, route
):
    client = clients.admin if route == ADMIN_ROUTE else clients.user_1
    response = assert_request(
        client.patch,
        url=f"{route}/{validation_result_id}",
        json={"validated_entity_id": str(morphology_id)},
        expected_status_code=422,
    )
    assert response.json()["error_code"] == "INVALID_REQUEST"


def test_create_one__validatable_entity_types(
    client, json_data, emodel_id, memodel_id, ion_channel_recording_id_minimal
):
    for entity_id in (emodel_id, memodel_id, ion_channel_recording_id_minimal):
        data = assert_request(
            client.post, url=ROUTE, json=json_data | {"validated_entity_id": str(entity_id)}
        ).json()
        assert data["validated_entity_id"] == str(entity_id)


def test_create_one__unreadable_entity_not_checked_for_type(clients, json_data, morphology_id):
    # the type of an entity that the user cannot read is not disclosed by the type check
    response = clients.user_2.post(
        ROUTE, json=json_data | {"validated_entity_id": str(morphology_id)}
    )
    assert response.status_code == 403
    assert "not public or not owned by the user" in response.json()["message"]
