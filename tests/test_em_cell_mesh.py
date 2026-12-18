from unittest.mock import ANY

import pytest

from app.db.model import EMCellMesh
from app.db.types import EntityType

from .utils import (
    PROJECT_ID,
    USER_SUB_ID_1,
    add_all_db,
    assert_request,
    check_admin_create_one,
    check_authorization,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_read_response,
    check_missing,
    check_pagination,
)

ROUTE = "/em-cell-mesh"
ADMIN_ROUTE = "/admin/em-cell-mesh"
MODEL = EMCellMesh


@pytest.fixture
def json_data(em_cell_mesh_json_data):
    return em_cell_mesh_json_data


@pytest.fixture
def model(em_cell_mesh):
    return em_cell_mesh


@pytest.fixture
def create_id(client, json_data):
    def _create_id(**kwargs):
        return assert_request(client.post, url=ROUTE, json=json_data | kwargs).json()["id"]

    return _create_id


def _assert_read_response(data, json_data):
    check_entity_read_response(
        data=data,
        json_data=json_data,
        expected_entity_type=EntityType.em_cell_mesh,
    )
    assert data["name"] == json_data["name"]
    assert data["description"] == json_data["description"]
    assert (
        data["em_dense_reconstruction_dataset"]["id"]
        == json_data["em_dense_reconstruction_dataset_id"]
    )
    assert (
        data["em_dense_reconstruction_dataset"]["type"]
        == EntityType.em_dense_reconstruction_dataset
    )
    assert data["mtypes"] == []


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


def test_read_one(client, model, json_data):
    data = assert_request(client.get, url=f"{ROUTE}/{model.id}").json()
    _assert_read_response(data, json_data)

    data = assert_request(client.get, url=f"{ROUTE}").json()["data"]
    assert len(data) == 1
    _assert_read_response(data[0], json_data)

    params = {"expand": "measurement_annotation"}
    data = assert_request(client.get, url=f"{ROUTE}/{model.id}", params=params).json()
    _assert_read_response(data, json_data)
    assert "measurement_annotation" in data
    assert data["measurement_annotation"] is None

    params = {"expand": ["measurement_annotation", "used_by_derivations:unspecified"]}
    for data in (
        assert_request(client.get, url=f"{ROUTE}/{model.id}", params=params).json(),
        assert_request(client.get, url=ROUTE, params=params).json()["data"][0],
    ):
        assert data["measurement_annotation"] is None
        assert data["used_by_derivations"] == []
        assert "generated_from_derivations" not in data


def test_admin_read_one(clients, model, json_data):
    data = assert_request(clients.admin.get, url=f"{ADMIN_ROUTE}/{model.id}").json()
    _assert_read_response(data, json_data)

    params = {"expand": "measurement_annotation"}
    data = assert_request(clients.admin.get, url=f"{ADMIN_ROUTE}/{model.id}", params=params).json()
    _assert_read_response(data, json_data)
    assert "measurement_annotation" in data
    assert data["measurement_annotation"] is None


def test_missing(client):
    check_missing(ROUTE, client)


def test_authorization(client_user_1, client_user_2, client_no_project, json_data):
    check_authorization(ROUTE, client_user_1, client_user_2, client_no_project, json_data)


def test_pagination(client, create_id):
    check_pagination(ROUTE, client, create_id)


@pytest.fixture
def models(db, json_data, user_id):
    db_models = [
        MODEL(
            **(
                json_data
                | {
                    "name": f"mesh-{i}",
                    "description": f"desc-{i}",
                    "level_of_detail": i,
                    "release_version": i,
                    "dense_reconstruction_cell_id": i,
                    "mesh_type": ["static", "dynamic"][i % 2],
                    "created_by_id": user_id,
                    "updated_by_id": user_id,
                    "authorized_project_id": PROJECT_ID,
                }
            )
        )
        for i in range(4)
    ]

    add_all_db(db, db_models)

    return db_models


def test_filtering(client, models, brain_region_id, species_id, strain_id):
    params = {"name": "mesh-2"}
    data = assert_request(client.get, url=ROUTE, params=params).json()["data"]
    assert len(data) == 1
    assert data[0]["name"] == "mesh-2"

    params = {"em_dense_reconstruction_dataset__name__ilike": "microns"}
    data = assert_request(client.get, url=ROUTE, params=params).json()["data"]
    assert len(data) == len(models)

    params = {"em_dense_reconstruction_dataset__name__ilike": "unknown"}
    data = assert_request(client.get, url=ROUTE, params=params).json()["data"]
    assert len(data) == 0

    params = {"level_of_detail": 0, "with_facets": True}
    response = assert_request(client.get, url=ROUTE, params=params).json()
    data = response["data"]
    facets = response["facets"]
    assert len(data) == 1
    assert data[0]["level_of_detail"] == 0
    assert facets == {
        "brain_region": [
            {
                "count": 1,
                "id": brain_region_id,
                "label": "RedRegion",
                "type": "brain_region",
            },
        ],
        "em_dense_reconstruction_dataset": [
            {
                "count": 1,
                "id": str(models[0].em_dense_reconstruction_dataset_id),
                "label": "MICrONS",
                "type": "em_dense_reconstruction_dataset",
            },
        ],
        "species": [
            {
                "count": 1,
                "id": species_id,
                "label": "Test Species",
                "type": "subject.species",
            },
        ],
        "strain": [
            {
                "count": 1,
                "id": strain_id,
                "label": "Test Strain",
                "type": "subject.strain",
            },
        ],
        "created_by": [
            {
                "count": 1,
                "id": ANY,
                "label": ANY,
                "type": "created_by",
            },
        ],
        "updated_by": [
            {
                "count": 1,
                "id": ANY,
                "label": ANY,
                "type": "updated_by",
            },
        ],
        "mtype": [],
        "release_version": [
            {
                "count": 1,
                "id": ANY,
                "label": "0",
                "type": "release_version",
            },
        ],
    }

    response = assert_request(
        client.get,
        url=ROUTE,
        params={"release_version__in": [1, 2], "with_facets": True},
    ).json()
    assert sorted(d["release_version"] for d in response["data"]) == [1, 2]
    # the release_version facet ignores its own filter, the other facets apply it
    facets = response["facets"]
    assert [(f["label"], f["count"]) for f in facets["release_version"]] == [
        ("0", 1),
        ("1", 1),
        ("2", 1),
        ("3", 1),
    ]
    assert [f["count"] for f in facets["species"]] == [2]

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"created_by__id": USER_SUB_ID_1, "updated_by__id": USER_SUB_ID_1},
    ).json()["data"]
    assert len(data) == len(models)

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"order_by": "level_of_detail", "page_size": 100},
    ).json()["data"]
    assert [d["level_of_detail"] for d in data] == sorted(d["level_of_detail"] for d in data)

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"order_by": "-dense_reconstruction_cell_id", "page_size": 100},
    ).json()["data"]
    assert [d["dense_reconstruction_cell_id"] for d in data] == sorted(
        (d["dense_reconstruction_cell_id"] for d in data), reverse=True
    )

    data = assert_request(client.get, url=ROUTE, params={"lifecycle_status": "active"}).json()[
        "data"
    ]
    assert len(data) == len(models)


def test_read_many(clients, json_data):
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
            EMCellMesh: 1,
        },
        expected_counts_after={
            EMCellMesh: 0,
        },
    )
