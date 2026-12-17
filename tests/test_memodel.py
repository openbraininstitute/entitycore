import operator as op
import uuid
from unittest.mock import ANY

import pytest
from fastapi.testclient import TestClient

from app.db.model import (
    CellMorphology,
    Derivation,
    EModel,
    ETypeClass,
    ETypeClassification,
    MEModel,
    MTypeClass,
    MTypeClassification,
)
from app.db.types import DerivationType, ValidationOutcome
from app.filters.memodel import MEModelFilter
from app.schemas.me_model import MEModelRead

from .conftest import CreateIds, MEModels
from .utils import (
    PROJECT_ID,
    add_db,
    assert_request,
    assign_validation_outcomes,
    check_admin_create_one,
    check_brain_region_filter,
    check_deletion_cascades,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_update_one,
    check_validation_outcome,
    create_cell_morphology_id,
)

ROUTE = "/memodel"
ADMIN_ROUTE = "/admin/memodel"


@pytest.fixture
def json_data(brain_region_id, species_id, strain_id, morphology_id, emodel_id):
    return {
        "brain_region_id": str(brain_region_id),
        "species_id": species_id,
        "strain_id": strain_id,
        "description": "Test MEModel Description",
        "name": "Test MEModel Name",
        "morphology_id": morphology_id,
        "emodel_id": emodel_id,
        "authorized_public": False,
    }


@pytest.fixture
def public_json_data(
    brain_region_id, species_id, strain_id, public_morphology_id, public_emodel_id
):
    return {
        "brain_region_id": str(brain_region_id),
        "species_id": species_id,
        "strain_id": strain_id,
        "description": "Test MEModel Description",
        "name": "Test MEModel Name",
        "morphology_id": str(public_morphology_id),
        "emodel_id": str(public_emodel_id),
        "authorized_public": False,
    }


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


def test_get_memodel(client: TestClient, memodel_id):
    response = client.get(f"{ROUTE}/{memodel_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == memodel_id
    assert "morphology" in data
    assert "emodel" in data
    assert "brain_region" in data
    assert "species" in data
    assert "strain" in data
    assert "mtypes" in data
    assert "etypes" in data
    MEModelRead.model_validate(data)


def test_missing(client):
    response = client.get(f"{ROUTE}/{uuid.uuid4()}")
    assert response.status_code == 404

    response = client.get(f"{ROUTE}/notauuid")
    assert response.status_code == 422


def _assert_read_response(data, json_data):
    assert data["brain_region"]["id"] == json_data["brain_region_id"]
    assert data["species"]["id"] == json_data["species_id"]
    assert data["strain"]["id"] == json_data["strain_id"]
    assert "assets" in data["emodel"]
    assert "assets" in data["morphology"]
    assert data["created_by"]["id"] == data["updated_by"]["id"]
    assert data["authorized_public"] is json_data["authorized_public"]


def test_create_memodel(
    client: TestClient,
    json_data,
):
    response = client.post(ROUTE, json=json_data)
    assert response.status_code == 200, f"Failed to create memodel: {response.text}"
    data = response.json()
    _assert_read_response(data, json_data)

    response = client.get(f"{ROUTE}/{data['id']}")
    assert response.status_code == 200, f"Failed to get morphologys: {response.text}"
    data = response.json()
    _assert_read_response(data, json_data)

    response = client.get(ROUTE)
    assert response.status_code == 200, f"Failed to get morphologys: {response.text}"
    data = response.json()["data"][0]
    _assert_read_response(data, json_data)


def test_read_many(clients, public_json_data):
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
            MEModel: 1,
            EModel: 1,
            CellMorphology: 1,
        },
        expected_counts_after={
            MEModel: 0,
            EModel: 1,
            CellMorphology: 1,
        },
    )


def test_deletion_cascades_classifications(db, clients, memodel_id):
    check_deletion_cascades(
        db=db,
        route=ROUTE,
        clients=clients,
        entity_id=memodel_id,
        expected_counts_before={
            MEModel: 1,
            EModel: 1,
            CellMorphology: 1,
            MTypeClass: 1,
            ETypeClass: 1,
            MTypeClassification: 2,  # 1 on morphology
            ETypeClassification: 2,  # 1 on emodel
        },
        expected_counts_after={
            MEModel: 0,
            EModel: 1,
            CellMorphology: 1,
            MTypeClass: 1,
            ETypeClass: 1,
            MTypeClassification: 1,
            ETypeClassification: 1,
        },
    )


def test_facets(client: TestClient, faceted_memodels: MEModels):
    ids = faceted_memodels

    response = client.get(
        ROUTE,
        params={"with_facets": True},
    )
    assert response.status_code == 200
    data = response.json()

    assert "facets" in data
    facets = data["facets"]

    assert facets == {
        "mtype": [],
        "etype": [],
        "strain": [],
        "species": [
            {
                "id": ids.species_ids[0],
                "label": "TestSpecies0",
                "count": 8,
                "type": "species",
            },
            {
                "id": ids.species_ids[1],
                "label": "TestSpecies1",
                "count": 8,
                "type": "species",
            },
        ],
        "contribution": [
            {
                "id": ids.agent_ids[0],
                "label": "test_organization_1",
                "count": 16,
                "type": "organization",
            },
            {
                "id": ids.agent_ids[1],
                "label": "test_person_1",
                "count": 16,
                "type": "person",
            },
        ],
        "brain_region": [
            {
                "id": str(ids.brain_region_ids[0]),
                "label": "region0",
                "count": 8,
                "type": "brain_region",
            },
            {
                "id": str(ids.brain_region_ids[1]),
                "label": "region1",
                "count": 8,
                "type": "brain_region",
            },
        ],
        "morphology": [
            {
                "id": ids.morphology_ids[0],
                "label": "test morphology 0",
                "count": 8,
                "type": "morphology",
            },
            {
                "id": ids.morphology_ids[1],
                "label": "test morphology 1",
                "count": 8,
                "type": "morphology",
            },
        ],
        "emodel": [
            {
                "id": ids.emodel_ids[0],
                "label": "0",
                "count": 8,
                "type": "emodel",
            },
            {
                "id": ids.emodel_ids[1],
                "label": "1",
                "count": 8,
                "type": "emodel",
            },
        ],
        "created_by": [{"id": ANY, "label": "jd courcol", "count": 16, "type": "created_by"}],
        "updated_by": [{"id": ANY, "label": "jd courcol", "count": 16, "type": "updated_by"}],
    }


def test_filtered_facets(client: TestClient, faceted_memodels: MEModels):
    ids = faceted_memodels

    response = client.get(
        ROUTE,
        params={
            "species__id": ids.species_ids[0],
            "emodel__name__ilike": "%0%",
            "with_facets": True,
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert "facets" in data
    facets = data["facets"]
    assert facets == {
        "mtype": [],
        "etype": [],
        "species": [
            {
                "id": ids.species_ids[0],
                "label": "TestSpecies0",
                "count": 4,
                "type": "species",
            }
        ],
        "strain": [],
        "contribution": [
            {
                "id": ids.agent_ids[0],
                "label": "test_organization_1",
                "count": 4,
                "type": "organization",
            },
            {
                "id": ids.agent_ids[1],
                "label": "test_person_1",
                "count": 4,
                "type": "person",
            },
        ],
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
        "morphology": [
            {
                "id": ids.morphology_ids[0],
                "label": "test morphology 0",
                "count": 2,
                "type": "morphology",
            },
            {
                "id": ids.morphology_ids[1],
                "label": "test morphology 1",
                "count": 2,
                "type": "morphology",
            },
        ],
        "emodel": [
            {
                "id": ids.emodel_ids[0],
                "label": "0",
                "count": 4,
                "type": "emodel",
            }
        ],
        "created_by": [{"id": ANY, "label": "jd courcol", "count": 4, "type": "created_by"}],
        "updated_by": [{"id": ANY, "label": "jd courcol", "count": 4, "type": "updated_by"}],
    }


def test_facets_with_search(client: TestClient, faceted_memodels: MEModels):
    ids = faceted_memodels

    response = client.get(
        ROUTE,
        params={"search": "foo", "with_facets": True},
    )
    assert response.status_code == 200
    data = response.json()

    assert "facets" in data
    facets = data["facets"]
    assert facets == {
        "mtype": [],
        "etype": [],
        "species": [
            {
                "id": ids.species_ids[0],
                "label": "TestSpecies0",
                "count": 8,
                "type": "species",
            }
        ],
        "strain": [],
        "contribution": [
            {
                "id": ids.agent_ids[0],
                "label": "test_organization_1",
                "count": 8,
                "type": "organization",
            },
            {
                "id": ids.agent_ids[1],
                "label": "test_person_1",
                "count": 8,
                "type": "person",
            },
        ],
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
        "morphology": [
            {
                "id": ids.morphology_ids[0],
                "label": "test morphology 0",
                "count": 4,
                "type": "morphology",
            },
            {
                "id": ids.morphology_ids[1],
                "label": "test morphology 1",
                "count": 4,
                "type": "morphology",
            },
        ],
        "emodel": [
            {
                "id": ids.emodel_ids[0],
                "label": "0",
                "count": 4,
                "type": "emodel",
            },
            {
                "id": ids.emodel_ids[1],
                "label": "1",
                "count": 4,
                "type": "emodel",
            },
        ],
        "created_by": [{"id": ANY, "label": "jd courcol", "count": 8, "type": "created_by"}],
        "updated_by": [{"id": ANY, "label": "jd courcol", "count": 8, "type": "updated_by"}],
    }


def test_pagination(client, create_memodel_ids: CreateIds):
    total_items = 3
    create_memodel_ids(total_items)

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


def test_query_memodel(client: TestClient, create_memodel_ids: CreateIds):
    count = 11
    create_memodel_ids(count)

    response = client.get(
        ROUTE,
        params={"page_size": 10},
    )
    assert response.status_code == 200
    response_json = response.json()
    assert "facets" in response_json
    assert "data" in response_json
    assert response_json["facets"] is None
    assert len(response_json["data"]) == 10

    response = client.get(
        ROUTE,
        params={"page_size": 100},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 11
    assert data == sorted(data, key=op.itemgetter("creation_date"), reverse=True)


def test_sorted(client: TestClient, create_memodel_ids: CreateIds):
    count = 10
    create_memodel_ids(count)

    response = client.get(
        ROUTE,
        params={"order_by": "-name"},
    )
    assert response.status_code == 200
    data = response.json()["data"]

    assert data == sorted(data, key=op.itemgetter("name"), reverse=True)


def test_filter_memodel(client: TestClient, faceted_memodels: MEModels):
    morphologys = faceted_memodels

    response = client.get(
        ROUTE,
        params={
            "species__id": morphologys.species_ids[0],
            "emodel__name__ilike": "%0%",
        },
    )
    assert response.status_code == 200
    response_json = response.json()
    assert response_json["facets"] is None
    assert "data" in response_json

    data = response_json["data"]

    assert all(d["species"]["id"] == morphologys.species_ids[0] for d in data)
    assert all(d["emodel"]["name"] == "0" for d in data)


def test_memodel_search(client: TestClient, faceted_memodels: MEModels):  # ruff:ignore[unused-function-argument]
    response = client.get(
        ROUTE,
        params={"search": "foo"},
    )
    assert response.status_code == 200
    response_json = response.json()
    assert response_json["facets"] is None
    assert "data" in response_json

    data = response_json["data"]

    assert all(d["description"] == "foo" for d in data)


def test_authorization(
    client_user_1: TestClient,
    client_user_2: TestClient,
    species_id,
    strain_id,
    brain_region_id,
    morphology_id,
    subject_id,
    emodel_id,
    cell_morphology_protocol_id,
):
    public_morphology_id = create_cell_morphology_id(
        client_user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )

    # Different user but public accessible
    public_emodel_id = client_user_2.post(
        "/emodel",
        json={
            "brain_region_id": str(brain_region_id),
            "description": "morph description",
            "legacy_id": "Test Legacy ID",
            "name": "Test Morphology Name",
            "species_id": species_id,
            "strain_id": strain_id,
            "exemplar_morphology_id": public_morphology_id,
            "score": 0,
            "iteration": "0",
            "seed": 0,
            "authorized_public": True,
        },
    ).json()["id"]

    json = {
        "brain_region_id": str(brain_region_id),
        "description": "description",
        "legacy_id": "Test Legacy ID",
        "name": "Test name",
        "species_id": species_id,
        "strain_id": strain_id,
        "emodel_id": emodel_id,
        "morphology_id": morphology_id,
    }

    public_obj = client_user_1.post(
        ROUTE,
        json=json
        | {"emodel_id": public_emodel_id, "morphology_id": public_morphology_id}
        | {
            "name": "public obj",
            "authorized_public": True,
        },
    )
    assert public_obj.status_code == 200
    public_obj = public_obj.json()

    unauthorized_relations = client_user_2.post(
        ROUTE,
        json=json,
    )

    assert unauthorized_relations.status_code == 403

    unauthorized_public_with_private_relations = client_user_1.post(
        ROUTE,
        json=json | {"authorized_public": True},
    )

    assert unauthorized_public_with_private_relations.status_code == 403

    morphology_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )

    unauthorized_emodel = client_user_2.post(
        ROUTE,
        json=json | {"morphology_id": morphology_id},
    )

    assert unauthorized_emodel.status_code == 403

    morphology_id_2 = (
        client_user_2.post(
            "/cell-morphology",
            json={
                "name": "test",
                "description": "test",
                "subject_id": str(subject_id),
                "brain_region_id": str(brain_region_id),
                "cell_morphology_protocol_id": str(cell_morphology_protocol_id),
                "location": None,
                "legacy_id": None,
                "authorized_public": True,
            },
        )
    ).json()["id"]

    emodel_id = (
        client_user_2.post(
            "/emodel",
            json={
                "brain_region_id": str(brain_region_id),
                "species_id": species_id,
                "exemplar_morphology_id": morphology_id_2,
                "description": "test",
                "name": "test",
                "iteration": "test",
                "seed": 0,
                "score": 0,
                "authorized_public": True,
            },
        )
    ).json()["id"]

    inaccessible_obj = client_user_2.post(
        ROUTE,
        json=json | {"morphology_id": morphology_id_2, "emodel_id": emodel_id},
    )

    assert inaccessible_obj.status_code == 200

    inaccessible_obj = inaccessible_obj.json()

    # Public reference from private entity authorized
    private_obj0 = client_user_1.post(
        ROUTE,
        json=json
        | {
            "name": "private obj 0",
            "morphology_id": public_morphology_id,
            "emodel_id": public_emodel_id,
        },
    )
    assert private_obj0.status_code == 200
    private_obj0 = private_obj0.json()

    private_obj1 = client_user_1.post(
        ROUTE,
        json=json
        | {
            "name": "private obj 1",
        },
    )
    assert private_obj1.status_code == 200
    private_obj1 = private_obj1.json()

    public_obj_diff_project = client_user_1.post(
        ROUTE,
        json=json
        | {
            "morphology_id": morphology_id_2,
            "emodel_id": emodel_id,
            "authorized_public": True,
        },
    )

    assert public_obj_diff_project.status_code == 200

    public_obj_diff_project = public_obj_diff_project.json()

    # only return results that matches the desired project, and public ones
    response = client_user_1.get(ROUTE)
    data = response.json()["data"]
    assert len(data) == 4

    ids = {row["id"] for row in data}
    assert ids == {
        public_obj["id"],
        private_obj0["id"],
        private_obj1["id"],
        public_obj_diff_project["id"],
    }

    response = client_user_1.get(f"{ROUTE}/{inaccessible_obj['id']}")

    assert response.status_code == 404


def test_brain_region_filter(
    db, client, brain_region_hierarchy_id, species_id, morphology_id, emodel_id, user_id
):
    def create_model_function(_db, name, brain_region_id):
        return MEModel(
            name=name,
            brain_region_id=brain_region_id,
            species_id=species_id,
            strain_id=None,
            description="Test MEModel Description",
            morphology_id=morphology_id,
            emodel_id=emodel_id,
            authorized_project_id=PROJECT_ID,
            created_by_id=user_id,
            updated_by_id=user_id,
            validation_status="created",
        )

    check_brain_region_filter(ROUTE, client, db, brain_region_hierarchy_id, create_model_function)


def test_sorting_filtering(client, faceted_memodels, user_id):
    n_models = len(faceted_memodels.memodels)

    def req(query):
        return assert_request(client.get, url=ROUTE, params=query).json()["data"]

    for ordering_field in MEModelFilter.Constants.ordering_model_fields:
        data = req({"name__in": ["m-2", "m-3"], "order_by": f"+{ordering_field}"})
        assert len(data) == 2

        data = req({"name__in": ["m-2", "m-3"], "order_by": f"-{ordering_field}"})
        assert len(data) == 2

        data = req({"created_by__pref_label": "jd courcol", "order_by": ordering_field})
        assert len(data) == n_models

        data = req({"created_by__pref_label": "", "order_by": ordering_field})
        assert len(data) == 0

        data = req({"brain_region__name": "region0", "order_by": ordering_field})
        assert all(d["brain_region"]["name"] == "region0" for d in data)

        data = req({"brain_region__name": "", "order_by": ordering_field})
        assert len(data) == 0

        data = req({"brain_region__acronym": "acronym1", "order_by": ordering_field})
        assert all(d["brain_region"]["acronym"] == "acronym1" for d in data)

        data = req({"brain_region__acronym": "", "order_by": ordering_field})
        assert len(data) == 0

        data = req({"created_by__id": str(user_id), "updated_by__id": str(user_id)})
        assert len(data) == n_models

    data = req({"brain_region__name": "region0", "order_by": "-name"})
    assert all(d["brain_region"]["name"] == "region0" for d in data)
    assert [d["name"] for d in data] == ["m-9", "m-8", "m-3", "m-2", "m-11", "m-10", "m-1", "m-0"]

    data = req({"ilike_search": "foo"})
    assert {d["description"] for d in data} == {"foo"}

    data = req({"lifecycle_status": "active"})
    assert len(data) == n_models


EM_TYPE = DerivationType.em_dense_reconstruction_dataset_cell_morphology
MORPH_DERIVATION = "morphology__generated_derivation"


def _derive(db, user_id, used_id, generated_id, derivation_type):
    return add_db(
        db,
        Derivation(
            used_id=uuid.UUID(str(used_id)),
            generated_id=uuid.UUID(str(generated_id)),
            derivation_type=derivation_type,
            label="d",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )


def _ids(client, params):
    return {d["id"] for d in assert_request(client.get, url=ROUTE, params=params).json()["data"]}


def _of_morphology(faceted_memodels, i):
    return {
        str(m.id)
        for m in faceted_memodels.memodels
        if str(m.morphology_id) == (faceted_memodels.morphology_ids[i])
    }


def test_filter_by_morphology_derivation(client, db, user_id, faceted_memodels: MEModels):
    x, y = faceted_memodels.emodel_ids  # any entity id can be a derivation "used" entity
    m0, m1 = faceted_memodels.morphology_ids
    _derive(db, user_id, x, m0, EM_TYPE)
    _derive(db, user_id, y, m1, DerivationType.unspecified)
    of0, of1 = _of_morphology(faceted_memodels, 0), _of_morphology(faceted_memodels, 1)
    assert len(of0) == len(of1) == 8

    assert _ids(client, {f"{MORPH_DERIVATION}__used_id": x}) == of0
    assert _ids(client, {f"{MORPH_DERIVATION}__used_id": str(uuid.uuid4())}) == set()
    assert _ids(client, {f"{MORPH_DERIVATION}__derivation_type": EM_TYPE.value}) == of0
    assert _ids(client, {f"{MORPH_DERIVATION}__derivation_type": "unspecified"}) == of1
    both = {f"{MORPH_DERIVATION}__derivation_type__in": [EM_TYPE.value, "unspecified"]}
    assert _ids(client, both) == of0 | of1
    assert _ids(client, {f"{MORPH_DERIVATION}__used_id__in": [x, y]}) == of0 | of1
    # used_id and derivation_type must match the SAME derivation row
    same_row = {
        f"{MORPH_DERIVATION}__used_id": x,
        f"{MORPH_DERIVATION}__derivation_type": "unspecified",
    }
    assert _ids(client, same_row) == set()
    exact = {
        f"{MORPH_DERIVATION}__used_id": x,
        f"{MORPH_DERIVATION}__derivation_type": EM_TYPE.value,
    }
    assert _ids(client, exact) == of0


def test_morphology_derivation_with_filters_and_pagination(
    client, db, user_id, faceted_memodels: MEModels
):
    x = faceted_memodels.emodel_ids[0]
    _derive(db, user_id, x, faceted_memodels.morphology_ids[0], EM_TYPE)
    params = {
        f"{MORPH_DERIVATION}__used_id": x,
        "species__id": faceted_memodels.species_ids[0],
    }
    expected = {
        str(m.id)
        for m in faceted_memodels.memodels
        if str(m.morphology_id) == faceted_memodels.morphology_ids[0]
        and str(m.species_id) == faceted_memodels.species_ids[0]
    }
    assert len(expected) == 4
    page_size = 3
    seen = []
    for page in range(1, 3):
        body = assert_request(
            client.get,
            url=ROUTE,
            params=params | {"page": page, "page_size": page_size, "order_by": "-name"},
        ).json()
        assert body["pagination"]["total_items"] == len(expected)
        seen += [d["id"] for d in body["data"]]
        assert len(body["data"]) == min(page_size, len(expected) - (page - 1) * page_size)
    assert len(seen) == len(set(seen))
    assert set(seen) == expected


def test_morphology_derivation_does_not_duplicate_memodels(
    client, db, user_id, faceted_memodels: MEModels
):
    x = faceted_memodels.emodel_ids[0]
    m0 = faceted_memodels.morphology_ids[0]
    _derive(db, user_id, x, m0, EM_TYPE)
    _derive(db, user_id, x, m0, DerivationType.unspecified)
    expected = _of_morphology(faceted_memodels, 0)
    params = {f"{MORPH_DERIVATION}__used_id": x}
    assert _ids(client, params) == expected
    seen = []
    for page in (1, 2, 3):
        body = assert_request(
            client.get, url=ROUTE, params=params | {"page": page, "page_size": 3}
        ).json()
        assert body["pagination"]["total_items"] == 8
        seen += [d["id"] for d in body["data"]]
    assert len(seen) == 8
    assert set(seen) == expected


def test_morphology_derivation_with_facets(client, db, user_id, faceted_memodels: MEModels):
    x = faceted_memodels.emodel_ids[0]
    m0 = faceted_memodels.morphology_ids[0]
    _derive(db, user_id, x, m0, EM_TYPE)
    _derive(db, user_id, x, m0, DerivationType.unspecified)
    body = assert_request(
        client.get,
        url=ROUTE,
        params={f"{MORPH_DERIVATION}__used_id": x, "with_facets": True},
    ).json()
    assert body["pagination"]["total_items"] == 8
    assert [(f["id"], f["count"]) for f in body["facets"]["morphology"]] == [(m0, 8)]
    assert sum(f["count"] for f in body["facets"]["species"]) == 8


def test_memodel_own_and_morphology_derivation_filters_are_independent(
    client, db, user_id, faceted_memodels: MEModels
):
    x = faceted_memodels.emodel_ids[0]
    memodel = faceted_memodels.memodels[0]
    _derive(db, user_id, x, memodel.id, EM_TYPE)
    assert _ids(client, {"generated_derivation__used_id": x}) == {str(memodel.id)}
    assert _ids(client, {f"{MORPH_DERIVATION}__used_id": x}) == set()


def test_admin_create_one(db, clients, json_data, mock_virtual_lab_api):
    check_admin_create_one(
        db=db,
        clients=clients,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        json_data=json_data,
        mock_virtual_lab_api=mock_virtual_lab_api,
    )


def test_admin_create_one_expand(
    db,
    client,
    client_admin,
    json_data,
    morphology_id,
    emodel_id,
    user_id,
    mock_virtual_lab_project_mapping,  # ruff:ignore[unused-function-argument]
):
    # the expanded derivations are filtered with the project of the created row, as for a user
    _derive(db, user_id, morphology_id, emodel_id, DerivationType.unspecified)
    params = {"expand": "emodel.generated_from_derivations"}
    user_data = assert_request(client.post, url=ROUTE, json=json_data, params=params).json()
    admin_data = assert_request(
        client_admin.post,
        url=ADMIN_ROUTE,
        json=json_data | {"authorized_project_id": PROJECT_ID},
        params=params,
    ).json()
    for data in (user_data, admin_data):
        derivations = data["emodel"]["generated_from_derivations"]
        assert [d["used"]["id"] for d in derivations] == [morphology_id]


@pytest.fixture
def memodel_ids_by_outcome(client, create_memodel_ids: CreateIds):
    return assign_validation_outcomes(client, create_memodel_ids(3))


def test_validation_outcome(client, json_data, memodel_ids_by_outcome):
    check_validation_outcome(client, ROUTE, memodel_ids_by_outcome)

    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    assert data["validation_outcome"] == ValidationOutcome.not_validated
    assert data["emodel"]["validation_outcome"] == ValidationOutcome.not_validated

    memodel_id = memodel_ids_by_outcome[ValidationOutcome.failed]
    data = assert_request(
        client.patch, url=f"{ROUTE}/{memodel_id}", json={"name": "updated"}
    ).json()
    assert data["validation_outcome"] == ValidationOutcome.failed


@pytest.mark.parametrize(
    ("route", "extra_json"),
    [
        ("/single-neuron-synaptome", {"seed": 1}),
        (
            "/single-neuron-simulation",
            {"seed": 1, "injection_location": ["soma[0]"], "recording_location": ["soma[0]_0.5"]},
        ),
    ],
)
def test_validation_outcome_nested(
    client, brain_region_id, memodel_ids_by_outcome, route, extra_json
):
    ids_by_outcome = {
        outcome: assert_request(
            client.post,
            url=route,
            json={
                "name": f"name-{outcome}",
                "description": "test",
                "me_model_id": str(memodel_id),
                "brain_region_id": str(brain_region_id),
                "authorized_public": False,
            }
            | extra_json,
        ).json()["id"]
        for outcome, memodel_id in memodel_ids_by_outcome.items()
    }
    for outcome, entity_id in ids_by_outcome.items():
        data = assert_request(client.get, url=f"{route}/{entity_id}").json()
        assert data["me_model"]["validation_outcome"] == outcome

    data = assert_request(client.get, url=route).json()["data"]
    assert {d["id"]: d["me_model"]["validation_outcome"] for d in data} == {
        entity_id: outcome for outcome, entity_id in ids_by_outcome.items()
    }

    if route == "/single-neuron-synaptome":
        data = assert_request(
            client.get, url=route, params={"me_model__validation_outcome": "failed"}
        ).json()["data"]
        assert [d["id"] for d in data] == [ids_by_outcome[ValidationOutcome.failed]]
