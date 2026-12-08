import json

import pytest

from app.db.model import Circuit, SpikeReportFile
from app.db.types import AssetLabel, ContentType, EntityType
from app.types import EntityRoute

from .utils import (
    PROJECT_ID,
    UNRELATED_PROJECT_ID,
    USER_SUB_ID_1,
    add_all_db,
    add_db,
    assert_request,
    check_admin_create_one,
    check_authorization,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_read_response,
    check_entity_update_one,
    check_missing,
    check_pagination,
    upload_entity_asset,
)

ROUTE = f"/{EntityRoute.spike_report_file}"
ADMIN_ROUTE = f"/admin/{EntityRoute.spike_report_file}"


@pytest.fixture
def json_data(root_circuit):
    return {
        "name": "my-spikes",
        "description": "my-description",
        "node_populations": [
            {"name": "thalamus_input", "number_spikes": 1000, "number_spiking_nodes": 200},
            {"name": "cortex_input", "number_spikes": 234, "number_spiking_nodes": 100},
        ],
        "t_start": 1.5,
        "t_end": 950.0,
        "number_spikes": 1234,
        "circuit_id": str(root_circuit.id),
    }


@pytest.fixture
def public_json_data(public_root_circuit):
    return {
        "name": "my-spikes",
        "description": "my-description",
        "node_populations": [
            {"name": "thalamus_input", "number_spikes": 1000, "number_spiking_nodes": 200},
            {"name": "cortex_input", "number_spikes": 234, "number_spiking_nodes": 100},
        ],
        "t_start": 1.5,
        "t_end": 950.0,
        "number_spikes": 1234,
        "circuit_id": str(public_root_circuit.id),
    }


@pytest.fixture
def create_id(client, json_data):
    def _create_id(**kwargs):
        return assert_request(client.post, url=ROUTE, json=json_data | kwargs).json()["id"]

    return _create_id


@pytest.fixture
def model(db, user_id, json_data):
    return add_db(
        db,
        SpikeReportFile(
            **json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": False,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


def _assert_read_response(data, json_data):
    check_entity_read_response(data, json_data, EntityType.spike_report_file)

    assert data["circuit_id"] == json_data["circuit_id"]
    assert data["node_populations"] == json_data["node_populations"]
    assert data["t_start"] == json_data["t_start"]
    assert data["t_end"] == json_data["t_end"]
    assert data["number_spikes"] == json_data["number_spikes"]


def test_update_one(clients, public_json_data):
    check_entity_update_one(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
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
    data = assert_request(client_admin.get, url=f"{ADMIN_ROUTE}/{model.id}").json()
    _assert_read_response(data, json_data)


def test_read_many_1(client, model, json_data):
    data = assert_request(client.get, url=f"{ROUTE}").json()["data"]

    assert len(data) == 1

    assert data[0]["id"] == str(model.id)
    _assert_read_response(data[0], json_data)


def test_read_many_2(clients, public_json_data):
    check_entity_read_many(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
    )


def test_delete_one(db, clients, public_json_data):
    check_entity_delete_one(
        db=db,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
        expected_counts_before={
            SpikeReportFile: 1,
        },
        expected_counts_after={
            SpikeReportFile: 0,
        },
    )


def test_missing(client):
    check_missing(ROUTE, client)


def test_authorization(client_user_1, client_user_2, client_no_project, public_json_data):
    check_authorization(ROUTE, client_user_1, client_user_2, client_no_project, public_json_data)


def test_pagination(client, create_id):
    check_pagination(ROUTE, client, create_id)


@pytest.fixture
def models(db, json_data, user_id):
    objs = [
        SpikeReportFile(
            **json_data
            | {
                "name": f"s-{i}",
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            }
        )
        for i in range(3)
    ]
    return add_all_db(db, objs)


def test_filtering(client, models):
    def req(query):
        return assert_request(client.get, url=ROUTE, params=query).json()["data"]

    data = req({"created_by__id": USER_SUB_ID_1, "updated_by__id": USER_SUB_ID_1})
    assert len(data) == len(models)

    data = req({"ilike_search": "*description*"})
    assert len(data) == len(models)

    data = req({"ilike_search": "s-1"})
    assert len(data) == 1

    data = req({"circuit_id": str(models[0].circuit_id)})
    assert len(data) == len(models)

    data = req({"circuit_id": "00000000-0000-0000-0000-000000000000"})
    assert len(data) == 0

    data = req({"lifecycle_status": "active"})
    assert len(data) == len(models)


@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        ({"t_start": 10.0, "t_end": 5.0}, "t_end must not be smaller than t_start"),
        ({"node_populations": []}, "at least 1 item"),
        ({"number_spikes": -1}, "greater than or equal to 0"),
        (
            {
                "node_populations": [{"name": "", "number_spikes": 1, "number_spiking_nodes": 1}],
                "number_spikes": 1,
            },
            "at least 1 character",
        ),
        (
            {
                "node_populations": [
                    {"name": "a", "number_spikes": 1, "number_spiking_nodes": 1},
                    {"name": "a", "number_spikes": 1, "number_spiking_nodes": 1},
                ],
                "number_spikes": 2,
            },
            "must not repeat a name",
        ),
        (
            {
                "node_populations": [{"name": "a", "number_spikes": 1, "number_spiking_nodes": 2}],
                "number_spikes": 1,
            },
            "must not be greater than",
        ),
        (
            {
                "node_populations": [{"name": "a", "number_spikes": -1, "number_spiking_nodes": 0}],
                "number_spikes": -1,
            },
            "greater than or equal to 0",
        ),
        ({"number_spikes": 1}, "must be the sum"),
        ({"t_start": float("nan")}, "finite number"),
        ({"t_end": float("inf")}, "finite number"),
    ],
)
def test_create_one_invalid(client, json_data, payload, detail):
    # json.dumps writes NaN and Infinity, which the client's own encoder refuses
    response = client.post(
        ROUTE,
        content=json.dumps(json_data | payload),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert detail in response.text


def test_upload_spike_report(client, model):
    data = upload_entity_asset(
        client,
        entity_type=EntityType.spike_report_file,
        entity_id=model.id,
        files={"file": ("spikes.h5", b"spikes", "application/x-hdf5")},
        label=AssetLabel.spike_report,
    ).json()
    assert data["label"] == AssetLabel.spike_report
    assert data["content_type"] == ContentType.h5


@pytest.mark.parametrize(
    ("filename", "content_type", "label"),
    [
        ("spikes.json", "application/json", AssetLabel.spike_report),
        ("spikes.h5", "application/x-hdf5", AssetLabel.replay_spikes),
    ],
)
def test_upload_invalid_asset(client, model, filename, content_type, label):
    response = upload_entity_asset(
        client,
        entity_type=EntityType.spike_report_file,
        entity_id=model.id,
        files={"file": (filename, b"spikes", content_type)},
        label=label,
        expected_status=422,
    )
    assert response.json()["error_code"] == "ASSET_INVALID_SCHEMA"


def test_create_one_large_number_spikes(client, json_data):
    number_spikes = 2**31
    population = {"name": "a", "number_spikes": number_spikes, "number_spiking_nodes": 1}
    data = assert_request(
        client.post,
        url=ROUTE,
        json=json_data | {"number_spikes": number_spikes, "node_populations": [population]},
    )
    assert data.json()["number_spikes"] == number_spikes


def test_user_cannot_update_circuit(client, model):
    payload = {"circuit_id": "00000000-0000-0000-0000-000000000000"}
    response = client.patch(f"{ROUTE}/{model.id}", json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize("client_name", ["client", "client_admin"])
def test_update_metadata(request, model, client_name):
    client = request.getfixturevalue(client_name)
    route = ROUTE if client_name == "client" else ADMIN_ROUTE
    payload = {
        "node_populations": [{"name": "other", "number_spikes": 1, "number_spiking_nodes": 1}],
        "t_end": 2000.0,
        "number_spikes": 1,
    }
    data = assert_request(client.patch, url=f"{route}/{model.id}", json=payload).json()
    assert data["node_populations"] == payload["node_populations"]
    assert data["t_end"] == payload["t_end"]
    assert data["number_spikes"] == payload["number_spikes"]


@pytest.mark.parametrize("client_name", ["client", "client_admin"])
@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        ({"t_start": 5000.0}, "t_end must not be smaller than t_start"),
        ({"number_spikes": 1}, "must be the sum"),
        ({"number_spikes": -1}, "greater than or equal to 0"),
        ({"node_populations": []}, "at least 1 item"),
    ],
)
def test_update_metadata_invalid(request, model, json_data, client_name, payload, detail):
    client = request.getfixturevalue(client_name)
    route = ROUTE if client_name == "client" else ADMIN_ROUTE
    response = client.patch(f"{route}/{model.id}", json=payload)
    assert response.status_code == 422
    assert detail in response.text
    data = assert_request(client.get, url=f"{route}/{model.id}").json()
    assert data["t_start"] == json_data["t_start"]
    assert data["number_spikes"] == json_data["number_spikes"]


def test_create_one_with_private_circuit_of_other_project(
    db, client, json_data, root_circuit_json_data, user_id
):
    other_circuit = add_db(
        db,
        Circuit(
            **root_circuit_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": UNRELATED_PROJECT_ID,
                "authorized_public": False,
            }
        ),
    )
    response = client.post(ROUTE, json=json_data | {"circuit_id": str(other_circuit.id)})
    assert response.status_code == 403


def _upload_spike_report(client, entity_id, filename="spikes.h5", expected_status=201):
    return upload_entity_asset(
        client,
        entity_type=EntityType.spike_report_file,
        entity_id=entity_id,
        files={"file": (filename, b"spikes", "application/x-hdf5")},
        label=AssetLabel.spike_report,
        expected_status=expected_status,
    )


def test_upload_second_spike_report(client, model):
    _upload_spike_report(client, model.id)
    response = _upload_spike_report(client, model.id, filename="other.h5", expected_status=409)
    assert response.json()["error_code"] == "ASSET_DUPLICATED"


def test_user_can_replace_spike_report(client, model):
    asset_id = _upload_spike_report(client, model.id).json()["id"]
    assert_request(client.delete, url=f"{ROUTE}/{model.id}/assets/{asset_id}")
    _upload_spike_report(client, model.id, filename="other.h5")


def test_user_can_delete_entity_with_spike_report(client, model):
    _upload_spike_report(client, model.id)
    assert_request(client.delete, url=f"{ROUTE}/{model.id}")
    assert_request(client.get, url=f"{ROUTE}/{model.id}", expected_status_code=404)


def _initiate_spike_report_upload(client, entity_id, expected_status_code=200):
    return assert_request(
        client.post,
        url=f"{ROUTE}/{entity_id}/assets/multipart-upload/initiate",
        json={
            "filename": "spikes.h5",
            "filesize": 3 * 5 * 1024**2,
            "sha256_digest": "a" * 64,
            "preferred_part_count": 3,
            "label": AssetLabel.spike_report,
            "content_type": "application/x-hdf5",
        },
        expected_status_code=expected_status_code,
    )


def test_unfinished_upload_takes_the_label(client, model):
    _initiate_spike_report_upload(client, model.id)
    response = _upload_spike_report(client, model.id, expected_status=409)
    assert response.json()["error_code"] == "ASSET_DUPLICATED"


def test_user_can_delete_unfinished_upload(client, model):
    asset_id = _initiate_spike_report_upload(client, model.id).json()["id"]
    assert_request(client.delete, url=f"{ROUTE}/{model.id}/assets/{asset_id}")
    _upload_spike_report(client, model.id)
