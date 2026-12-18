import itertools as it
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.model import Derivation, EModel
from app.db.types import DerivationType, EntityType

from .conftest import CreateIds, EModelIds
from .utils import (
    TEST_DATA_DIR,
    USER_SUB_ID_1,
    add_db,
    assert_request,
    check_admin_create_one,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_update_one,
    create_cell_morphology_id,
    upload_entity_asset,
)

FILE_EXAMPLE_PATH = TEST_DATA_DIR / "example.json"
ROUTE = "/emodel"
ADMIN_ROUTE = "/admin/emodel"


@pytest.fixture
def json_data(species_id, strain_id, brain_region_id, morphology_id):
    return {
        "brain_region_id": str(brain_region_id),
        "species_id": species_id,
        "strain_id": strain_id,
        "description": "Test EModel Description",
        "name": "Test EModel Name",
        "iteration": "test iteration",
        "score": -1,
        "seed": -1,
        "exemplar_morphology_id": morphology_id,
    }


@pytest.fixture
def public_json_data(json_data, public_morphology_id):
    return json_data | {"exemplar_morphology_id": str(public_morphology_id)}


def test_create_emodel(client: TestClient, species_id, strain_id, brain_region_id, json_data):
    response = client.post(ROUTE, json=json_data)
    assert response.status_code == 200, f"Failed to create emodel: {response.text}"
    data = response.json()
    assert data["brain_region"]["id"] == str(brain_region_id), (
        f"Failed to get id for emodel: {data}"
    )
    assert data["species"]["id"] == species_id, f"Failed to get species_id for emodel: {data}"
    assert data["strain"]["id"] == strain_id, f"Failed to get strain_id for emodel: {data}"
    assert data["created_by"]["id"] == data["updated_by"]["id"]
    assert data["authorized_public"] is False
    assert data["ion_channel_models"] == []

    response = client.get(f"{ROUTE}/{data['id']}")
    assert response.status_code == 200, f"Failed to get emodel: {response.text}"
    data = response.json()
    assert data["created_by"]["id"] == data["updated_by"]["id"]
    assert data["ion_channel_models"] == []


def test_create_emodel_with_nested_ion_channel_models(
    client: TestClient, json_data, ion_channel_models
):
    json_data["ion_channel_models"] = [
        {"id": str(ion_channel_model.id)} for ion_channel_model in ion_channel_models
    ]
    check_keys = ["id", "type"]
    expected = [{k: str(getattr(item, k)) for k in check_keys} for item in ion_channel_models]

    response = client.post(ROUTE, json=json_data)
    assert response.status_code == 200, f"Failed to create emodel: {response.text}"
    data = response.json()
    entity_id = data["id"]

    assert len(data["ion_channel_models"]) == len(ion_channel_models)
    assert [{k: item[k] for k in check_keys} for item in data["ion_channel_models"]] == expected

    # retrieve the entity created
    response = client.get(f"{ROUTE}/{entity_id}")
    assert response.status_code == 200, f"Failed to get emodel: {response.text}"
    data = response.json()

    assert len(data["ion_channel_models"]) == len(ion_channel_models)
    assert [{k: item[k] for k in check_keys} for item in data["ion_channel_models"]] == expected

    # delete the entity created, including nested associations
    response = client.delete(f"{ROUTE}/{entity_id}")
    assert response.status_code == 200, f"Failed to delete emodel: {response.text}"
    data = response.json()

    assert data == {"id": entity_id}


def test_read_many(clients, public_json_data):
    check_entity_read_many(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
    )


def test_update_one(clients, public_json_data):
    check_entity_update_one(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        json_data=public_json_data,
        clients=clients,
        patch_payload={
            "name": "name",
            "description": "description",
        },
        optional_payload=None,
    )


def test_get_emodel(client: TestClient, emodel_id: str):
    with FILE_EXAMPLE_PATH.open("rb") as f:
        upload_entity_asset(
            client,
            EntityType.emodel,
            uuid.UUID(emodel_id),
            files={"file": ("c.json", f, "application/json")},
            label="emodel_optimization_output",
        )

    response = client.get(f"{ROUTE}/{emodel_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == emodel_id
    assert "assets" in data
    assert len(data["assets"]) == 1
    assert "ion_channel_models" in data
    assert data["created_by"]["id"] == data["updated_by"]["id"]


def test_delete_one(db, clients, public_json_data):
    check_entity_delete_one(
        db=db,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=public_json_data,
        expected_counts_before={
            EModel: 1,
        },
        expected_counts_after={
            EModel: 0,
        },
    )


def test_missing(client):
    response = client.get(f"{ROUTE}/{uuid.uuid4()}")
    assert response.status_code == 404

    response = client.get(f"{ROUTE}/notauuid")
    assert response.status_code == 422


def test_query_emodel(client: TestClient, create_emodel_ids: CreateIds):
    count = 11
    create_emodel_ids(count)

    response = client.get(ROUTE, params={"page_size": 10})
    assert response.status_code == 200
    response_json = response.json()
    assert "facets" in response_json
    assert "data" in response_json
    assert response_json["facets"] is None
    assert len(response_json["data"]) == 10

    response = client.get(ROUTE, params={"page_size": 100})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 11

    assert "assets" in data[0]
    assert "ion_channel_models" in data[0]

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"created_by__id": USER_SUB_ID_1, "updated_by__id": USER_SUB_ID_1},
    ).json()["data"]
    assert len(data) == count


def test_emodels_sorted(client: TestClient, create_emodel_ids: CreateIds):
    count = 11
    emodel_ids = create_emodel_ids(count)

    response = client.get(ROUTE, params={"order_by": "+creation_date", "page_size": 100})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == count
    assert all(
        elem["creation_date"] > prev_elem["creation_date"] for prev_elem, elem in it.pairwise(data)
    )

    response = client.get(ROUTE, params={"order_by": "-creation_date"})
    assert response.status_code == 200
    data = response.json()["data"]

    assert all(
        elem["creation_date"] < prev_elem["creation_date"] for prev_elem, elem in it.pairwise(data)
    )

    response = client.get(ROUTE, params={"order_by": "+creation_date", "page": 1, "page_size": 3})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 3
    assert [row["id"] for row in data] == [str(id_) for id_ in emodel_ids][:3]


def test_facets(client: TestClient, faceted_emodel_ids: EModelIds, ion_channel_models):
    ids = faceted_emodel_ids
    response = client.get(ROUTE, params={"with_facets": True})
    assert response.status_code == 200
    data = response.json()

    assert "facets" in data
    facets = data["facets"]

    created_by = facets.pop("created_by")
    updated_by = facets.pop("updated_by")
    assert len(created_by) == len(updated_by) == 1
    assert [{k: v for k, v in e.items() if k != "type"} for e in created_by] == [
        {k: v for k, v in e.items() if k != "type"} for e in updated_by
    ]

    assert facets == {
        "mtype": [],
        "etype": [],
        "species": [
            {"id": ids.species_ids[0], "label": "TestSpecies0", "count": 4, "type": "species"},
            {"id": ids.species_ids[1], "label": "TestSpecies1", "count": 4, "type": "species"},
        ],
        "contribution": [],
        "brain_region": [
            {
                "id": str(ids.brain_region_ids[0]),
                "label": "region0",
                "count": 4,
                "type": "brain_region",
            },
            {
                "id": str(ids.brain_region_ids[1]),
                "label": "region1",
                "count": 4,
                "type": "brain_region",
            },
        ],
        "exemplar_morphology": [
            {
                "id": ids.morphology_ids[0],
                "label": "test exemplar morphology 0",
                "count": 4,
                "type": "exemplar_morphology",
            },
            {
                "id": ids.morphology_ids[1],
                "label": "test exemplar morphology 1",
                "count": 4,
                "type": "exemplar_morphology",
            },
        ],
        "ion_channel_model": [
            {
                "count": 8,
                "id": str(ion_channel_models[0].id),
                "label": "i-0",
                "type": "ion_channel_model",
            },
            {
                "count": 8,
                "id": str(ion_channel_models[1].id),
                "label": "i-1",
                "type": "ion_channel_model",
            },
        ],
    }

    response = client.get(ROUTE, params={"species__name": "TestSpecies0", "with_facets": True})
    assert response.status_code == 200
    data = response.json()

    assert "facets" in data
    facets = data["facets"]

    created_by = facets.pop("created_by")
    updated_by = facets.pop("updated_by")
    assert len(created_by) == len(updated_by) == 1
    assert [{k: v for k, v in e.items() if k != "type"} for e in created_by] == [
        {k: v for k, v in e.items() if k != "type"} for e in updated_by
    ]

    assert facets == {
        "mtype": [],
        "etype": [],
        # the species facet ignores its own filter, the other facets apply it
        "species": [
            {
                "id": ids.species_ids[0],
                "label": "TestSpecies0",
                "count": 4,
                "type": "species",
            },
            {
                "id": ids.species_ids[1],
                "label": "TestSpecies1",
                "count": 4,
                "type": "species",
            },
        ],
        "contribution": [],
        "brain_region": [
            {
                "id": str(ids.brain_region_ids[0]),
                "label": "region0",
                "count": 2,
                "type": "brain_region",
            },
            {
                "id": str(ids.brain_region_ids[1]),
                "label": "region1",
                "count": 2,
                "type": "brain_region",
            },
        ],
        "exemplar_morphology": [
            {
                "id": ids.morphology_ids[0],
                "label": "test exemplar morphology 0",
                "count": 2,
                "type": "exemplar_morphology",
            },
            {
                "id": ids.morphology_ids[1],
                "label": "test exemplar morphology 1",
                "count": 2,
                "type": "exemplar_morphology",
            },
        ],
        "ion_channel_model": [
            {
                "count": 4,
                "id": str(ion_channel_models[0].id),
                "label": "i-0",
                "type": "ion_channel_model",
            },
            {
                "count": 4,
                "id": str(ion_channel_models[1].id),
                "label": "i-1",
                "type": "ion_channel_model",
            },
        ],
    }

    response = client.get(ROUTE, params={"brain_region__name": "region0", "with_facets": True})
    assert response.status_code == 200
    data = response.json()

    assert "facets" in data
    assert len(data["data"]) == 4
    facets = data["facets"]
    assert facets["brain_region"] == [
        {
            "id": str(ids.brain_region_ids[0]),
            "label": "region0",
            "count": 4,
            "type": "brain_region",
        },
        {
            "id": str(ids.brain_region_ids[1]),
            "label": "region1",
            "count": 4,
            "type": "brain_region",
        },
    ]
    assert [(f["label"], f["count"]) for f in facets["species"]] == [
        ("TestSpecies0", 2),
        ("TestSpecies1", 2),
    ]


def test_authorization(
    client_user_1,
    client_user_2,
    client_no_project,
    species_id,
    strain_id,
    subject_id,
    brain_region_id,
    morphology_id,
    cell_morphology_protocol_id,
):
    public_morphology_id = create_cell_morphology_id(
        client_user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )

    emodel_json = {
        "brain_region_id": str(brain_region_id),
        "description": "morph description",
        "legacy_id": "Test Legacy ID",
        "name": "Test Morphology Name",
        "species_id": species_id,
        "strain_id": strain_id,
        "exemplar_morphology_id": morphology_id,
        "score": 0,
        "iteration": "0",
        "seed": 0,
    }

    public_emodel = client_user_1.post(
        ROUTE,
        json=emodel_json
        | {"exemplar_morphology_id": public_morphology_id}
        | {
            "name": "public emodel",
            "authorized_public": True,
        },
    )
    assert public_emodel.status_code == 200
    public_emodel = public_emodel.json()

    unauthorized_exemplar_morphology = client_user_2.post(ROUTE, json=emodel_json)

    assert unauthorized_exemplar_morphology.status_code == 403

    unauthorized_public_with_private_exemplar_morphology = client_user_1.post(
        ROUTE, json=emodel_json | {"authorized_public": True}
    )

    assert unauthorized_public_with_private_exemplar_morphology.status_code == 403

    exemplar_morphology_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )

    inaccessible_obj = client_user_2.post(
        ROUTE,
        json=emodel_json
        | {"name": "inaccessible emodel", "exemplar_morphology_id": exemplar_morphology_id},
    )

    assert inaccessible_obj.status_code == 200

    inaccessible_obj = inaccessible_obj.json()

    # Public Morphology reference authorized from private emodel
    private_emodel0 = client_user_1.post(
        ROUTE,
        json=emodel_json
        | {"name": "private emodel 0", "exemplar_morphology_id": public_morphology_id},
    )
    assert private_emodel0.status_code == 200
    private_emodel0 = private_emodel0.json()

    private_emodel1 = client_user_1.post(ROUTE, json=emodel_json | {"name": "private emodel 1"})
    assert private_emodel1.status_code == 200
    private_emodel1 = private_emodel1.json()

    # only return results that matches the desired project, and public ones
    response = client_user_1.get(ROUTE)
    data = response.json()["data"]
    assert len(data) == 3

    ids = {row["id"] for row in data}
    assert ids == {
        public_emodel["id"],
        private_emodel0["id"],
        private_emodel1["id"],
    }

    response = client_user_1.get(f"{ROUTE}/{inaccessible_obj['id']}")
    assert response.status_code == 404

    # only return public results
    response = client_no_project.get(ROUTE)
    data = response.json()["data"]
    assert len(data) == 1
    assert data[0]["id"] == public_emodel["id"]


def test_pagination(client, create_emodel_ids):
    total_items = 3
    create_emodel_ids(total_items)

    response = client.get(ROUTE, params={"page_size": total_items + 1})

    assert response.status_code == 200
    assert len(response.json()["data"]) == total_items

    for i in range(1, total_items + 1):
        expected_items = i
        response = client.get(ROUTE, params={"page_size": expected_items})

        assert response.status_code == 200
        data = response.json()["data"]
        assert len(data) == expected_items

        assert [int(d["name"]) for d in data] == list(
            range(total_items - 1, total_items - expected_items - 1, -1)
        )

    items = []
    for i in range(1, total_items + 1):
        response = client.get(ROUTE, params={"page": i, "page_size": 1})

        assert response.status_code == 200
        data = response.json()["data"]
        assert len(data) == 1
        items.append(data[0])

    assert len(items) == total_items
    data_ids = [int(i["name"]) for i in items]
    assert list(reversed(data_ids)) == list(range(total_items))


def test_filtering_ordering(client, faceted_emodel_ids, ion_channel_models):
    n_models = len(faceted_emodel_ids.emodel_ids)

    def req(query):
        return assert_request(client.get, url=ROUTE, params=query).json()["data"]

    data = req(
        {
            "exemplar_morphology__name": "test exemplar morphology 1",
            "order_by": "exemplar_morphology__name",
        }
    )
    assert [d["exemplar_morphology"]["name"] for d in data] == ["test exemplar morphology 1"] * (
        n_models // 2
    )

    data = req({"name__in": ["e-2", "e-3"], "order_by": "-score"})
    assert [d["name"] for d in data] == ["e-3", "e-2"]
    assert [d["score"] for d in data] == [30.0, 20.0]

    data = req({"order_by": "brain_region__acronym"})
    assert [d["brain_region"]["acronym"] for d in data] == [
        "acronym0",
        "acronym0",
        "acronym0",
        "acronym0",
        "acronym1",
        "acronym1",
        "acronym1",
        "acronym1",
    ]

    data = req({"name__in": ["e-1", "e-2"], "order_by": "mtype__pref_label"})
    assert len(data) == 2

    data = req({"name__in": ["e-1", "e-2"], "order_by": "etype__pref_label"})
    assert len(data) == 2

    data = req({"ion_channel_model__id": str(ion_channel_models[0].id)})
    assert len(data) == n_models

    data = req({"ion_channel_model__id": str(ion_channel_models[1].id)})
    assert len(data) == n_models

    data = req({"ilike_search": "*desc*"})
    assert len(data) == n_models

    data = req({"lifecycle_status": "active"})
    assert len(data) == n_models


def test_derivation_filter_and_expand(db, client, create_emodel_ids, user_id):
    """Derivation filters + expand are inherited by every entity, here proven on /emodel.

    Covers both directions, the derivation_type filter, the related-entity-id filter, and the
    expand read lists on both read_many and read_one.
    """
    used_id, generated_id = create_emodel_ids(2)
    add_db(
        db,
        Derivation(
            used_id=uuid.UUID(used_id),
            generated_id=uuid.UUID(generated_id),
            derivation_type=DerivationType.circuit_extraction,
            label="gen",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )

    def ids(params):
        return {
            d["id"] for d in assert_request(client.get, url=ROUTE, params=params).json()["data"]
        }

    # filter by derivation_type, both directions (+ __in)
    assert ids({"generated_derivation__derivation_type": "circuit_extraction"}) == {generated_id}
    assert ids({"used_derivation__derivation_type": "circuit_extraction"}) == {used_id}
    assert ids({"generated_derivation__derivation_type__in": ["circuit_extraction"]}) == {
        generated_id
    }

    # filter by the related entity id (the added requirement), both directions (+ __in)
    assert ids({"generated_derivation__used_id": used_id}) == {generated_id}
    assert ids({"used_derivation__generated_id": generated_id}) == {used_id}
    assert ids({"generated_derivation__used_id__in": [used_id]}) == {generated_id}

    # default read: derivation lists are not loaded, serialize as null
    plain = assert_request(client.get, url=f"{ROUTE}/{generated_id}").json()
    assert "generated_from_derivations" not in plain
    assert "used_by_derivations" not in plain

    # expand on read_one, per direction
    expanded = assert_request(
        client.get, url=f"{ROUTE}/{generated_id}", params={"expand": "generated_from_derivations"}
    ).json()
    assert "used_by_derivations" not in expanded
    assert len(expanded["generated_from_derivations"]) == 1
    entry = expanded["generated_from_derivations"][0]
    assert entry["used"]["id"] == used_id
    assert entry["used"]["type"] == EntityType.emodel
    assert entry["derivation_type"] == DerivationType.circuit_extraction
    assert entry["label"] == "gen"

    # expand on read_many for the source side
    src = next(
        d
        for d in assert_request(
            client.get, url=ROUTE, params={"expand": "used_by_derivations"}
        ).json()["data"]
        if d["id"] == used_id
    )
    assert "generated_from_derivations" not in src
    assert len(src["used_by_derivations"]) == 1
    assert src["used_by_derivations"][0]["generated"]["id"] == generated_id


def test_admin_create_one(db, clients, json_data, mock_virtual_lab_api):
    check_admin_create_one(
        db=db,
        clients=clients,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        json_data=json_data,
        mock_virtual_lab_api=mock_virtual_lab_api,
    )
