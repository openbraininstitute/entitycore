from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter

from app.db.model import CellMorphology, EModel, Generation, SimulationExecution, Usage
from app.db.types import ActivityType, EntityType, ExecutorType

from .utils import (
    PROJECT_ID,
    USER_SUB_ID_1,
    assert_request,
    check_activity_create_one__unauthorized_entities,
    check_activity_delete_one,
    check_activity_read_many,
    check_activity_update_one,
    check_activity_update_one__fail_if_generated_ids_exists,
    check_activity_update_one__fail_if_generated_ids_unauthorized,
    check_admin_create_one,
    check_creation_fields,
    check_missing,
    check_nested_entity_read_response,
    check_pagination,
    create_cell_morphology_id,
)

DateTimeAdapter = TypeAdapter(datetime)

ROUTE = "/simulation-execution"
ADMIN_ROUTE = "/admin/simulation-execution"
MODEL = SimulationExecution


@pytest.fixture
def json_data(morphology_id, emodel_id):
    return {
        "start_time": str(datetime.now(UTC)),
        "end_time": str(datetime.now(UTC)),
        "used_ids": [str(morphology_id)],
        "generated_ids": [str(emodel_id)],
        "status": "done",
        "executor": str(ExecutorType.distributed_job),
        "execution_id": "1739b817-26bb-4dad-93f4-0279a1b2cf6e",
    }


@pytest.fixture
def create_id(client, json_data):
    def _create_id(**kwargs):
        return assert_request(client.post, url=ROUTE, json=json_data | kwargs).json()["id"]

    return _create_id


def _assert_read_response(data, json_data, *, empty_ids: bool = False):
    assert "id" in data

    if empty_ids:
        assert data["used"] == []
        assert data["generated"] == []
    else:
        assert len(data["used"]) == 1
        check_nested_entity_read_response(
            data=data["used"][0],
            json_data={},
            expected_entity_id=json_data["used_ids"][0],
            expected_entity_type=str(EntityType.cell_morphology),
            expected_authorized_project_id=PROJECT_ID,
            expected_authorized_public=False,
        )
        assert len(data["generated"]) == 1
        check_nested_entity_read_response(
            data=data["generated"][0],
            json_data={},
            expected_entity_id=json_data["generated_ids"][0],
            expected_entity_type=str(EntityType.emodel),
            expected_authorized_project_id=PROJECT_ID,
            expected_authorized_public=False,
        )
    check_creation_fields(data)
    assert DateTimeAdapter.validate_python(data["start_time"]) == DateTimeAdapter.validate_python(
        json_data["start_time"]
    )
    assert DateTimeAdapter.validate_python(data["end_time"]) == DateTimeAdapter.validate_python(
        json_data["end_time"]
    )
    assert data["type"] == ActivityType.simulation_execution
    assert data["status"] == json_data["status"]


def test_create_one(client, client_admin, json_data):
    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    _assert_read_response(data, json_data)

    data = assert_request(client.get, url=f"{ROUTE}/{data['id']}").json()
    _assert_read_response(data, json_data)

    data = assert_request(client.get, url=ROUTE).json()["data"][0]
    _assert_read_response(data, json_data)

    data = assert_request(client_admin.get, url=f"{ADMIN_ROUTE}/{data['id']}").json()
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


def test_create_one__empty_ids(client, client_admin, json_data):
    json_data = {k: v for k, v in json_data.items() if k not in {"used_ids", "generated_ids"}}

    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    _assert_read_response(data, json_data, empty_ids=True)

    data = assert_request(client.get, url=f"{ROUTE}/{data['id']}").json()
    _assert_read_response(data, json_data, empty_ids=True)

    data = assert_request(client.get, url=ROUTE).json()["data"][0]
    _assert_read_response(data, json_data, empty_ids=True)

    data = assert_request(client_admin.get, url=f"{ADMIN_ROUTE}/{data['id']}").json()
    _assert_read_response(data, json_data, empty_ids=True)


def test_read_many(clients):
    check_activity_read_many(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
    )


def test_create_one__unauthorized_entities(
    db,
    client_user_1,
    client_user_2,
    json_data,
    subject_id,
    brain_region_id,
    cell_morphology_protocol_id,
):
    """Do not allow associations with entities that are not authorized to the user."""

    user1_morph_id = create_cell_morphology_id(
        client_user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    user2_morph_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    user2_public_morph_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )
    check_activity_create_one__unauthorized_entities(
        db=db,
        route=ROUTE,
        client_user_1=client_user_1,
        json_data=json_data,
        u1_private_entity_id=user1_morph_id,
        u2_private_entity_id=user2_morph_id,
        u2_public_entity_id=user2_public_morph_id,
    )


def test_missing(client):
    check_missing(ROUTE, client)


def test_pagination(client, create_id):
    check_pagination(ROUTE, client, create_id)


@pytest.fixture
def models(morphology_id, root_circuit, simulation_result, create_id):
    return [
        create_id(
            used_ids=[str(root_circuit.id)],
            generated_ids=[],
            status="done",
        ),
        create_id(
            used_ids=[str(root_circuit.id)],
            generated_ids=[str(root_circuit.id)],
            status="done",
        ),
        create_id(
            used_ids=[str(root_circuit.id)],
            generated_ids=[str(simulation_result.id)],
            status="error",
        ),
        create_id(
            used_ids=[str(root_circuit.id), str(simulation_result.id)],
            generated_ids=[str(root_circuit.id), str(simulation_result.id)],
            status="pending",
        ),
        create_id(
            used_ids=[str(morphology_id), str(root_circuit.id)],
            generated_ids=[str(simulation_result.id)],
            status="pending",
        ),
    ]


def test_filtering(client, models, root_circuit, simulation_result):
    data = assert_request(client.get, url=ROUTE).json()["data"]
    assert len(data) == len(models)

    data = assert_request(client.get, url=ROUTE, params={"used__id": str(root_circuit.id)}).json()[
        "data"
    ]
    assert len(data) == 5

    data = assert_request(
        client.get, url=ROUTE, params={"generated__id": str(root_circuit.id)}
    ).json()["data"]
    assert len(data) == 2

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"used__id": str(root_circuit.id), "generated__id": str(root_circuit.id)},
    ).json()["data"]
    assert len(data) == 2

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"used__id": str(root_circuit.id), "status": "error"},
    ).json()["data"]
    assert len(data) == 1

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"generated__id": str(simulation_result.id), "status": "pending"},
    ).json()["data"]
    assert len(data) == 2

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"used__id__in": [str(root_circuit.id), str(simulation_result.id)]},
    ).json()["data"]
    assert len(data) == 5

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"generated__id__in": [str(root_circuit.id), str(simulation_result.id)]},
    ).json()["data"]
    assert len(data) == 4

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"created_by__id": USER_SUB_ID_1, "updated_by__id": USER_SUB_ID_1},
    ).json()["data"]
    assert len(data) == len(models)

    for executor, count in (
        (ExecutorType.jupyter_notebook, 0),
        (ExecutorType.distributed_job, len(models)),
    ):
        data = assert_request(
            client.get,
            url=ROUTE,
            params={"executor": str(executor)},
        ).json()["data"]
        assert len(data) == count


def test_delete_one(db, clients, json_data):
    check_activity_delete_one(
        db=db,
        clients=clients,
        json_data=json_data,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        expected_counts_before={
            CellMorphology: 1,
            EModel: 1,
            Usage: 1,
            Generation: 1,
            SimulationExecution: 1,
        },
        expected_counts_after={
            CellMorphology: 1,
            EModel: 1,
            Usage: 0,
            Generation: 0,
            SimulationExecution: 0,
        },
    )


def test_update_one(client, client_admin, root_circuit, simulation_result, create_id):
    check_activity_update_one(
        client=client,
        client_admin=client_admin,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        used_id=root_circuit.id,
        generated_id=simulation_result.id,
        constructor_func=create_id,
    )


def test_update_one__fail_if_generated_ids_unauthorized(
    db,
    client_user_1,
    client_user_2,
    json_data,
    subject_id,
    brain_region_id,
    cell_morphology_protocol_id,
):
    """Test that it is not allowed to update generated_ids with unauthorized entities."""

    user1_morph_id = create_cell_morphology_id(
        client_user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    user2_morph_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    check_activity_update_one__fail_if_generated_ids_unauthorized(
        db=db,
        route=ROUTE,
        client_user_1=client_user_1,
        json_data=json_data,
        u1_private_entity_id=user1_morph_id,
        u2_private_entity_id=user2_morph_id,
    )


def test_update_one__fail_if_generated_ids_exists(
    client, root_circuit, simulation_result, create_id
):
    """Test activity Generation associations cannot be updated if they already exist."""
    check_activity_update_one__fail_if_generated_ids_exists(
        client=client,
        route=ROUTE,
        entity_id_1=root_circuit.id,
        entity_id_2=simulation_result.id,
        constructor_func=create_id,
    )


def test_facet_exclude_without_facets(client):
    # the endpoint accepts with_facets, but has no facets, so no filter can be excluded
    error = assert_request(
        client.get,
        url=ROUTE,
        params={"with_facets": True, "facet_exclude": "created_by__pref_label"},
        expected_status_code=422,
    ).json()
    assert error["details"] == {
        "invalid_values": ["created_by__pref_label"],
        "allowed_values": [],
    }
