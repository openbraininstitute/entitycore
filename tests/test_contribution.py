from unittest.mock import ANY

import pytest

from app.db.model import CellMorphology, Contribution, Organization, Role, Subject

from .utils import (
    MISSING_ID,
    MISSING_ID_COMPACT,
    add_db,
    assert_request,
    check_admin_create_one_without_project,
    check_creation_fields,
    create_cell_morphology_id,
    create_person,
)

ROUTE = "/contribution"
ADMIN_ROUTE = "/admin/contribution"
ROUTE_MORPH = "/cell-morphology"


@pytest.fixture
def json_data(client, subject_id, brain_region_id, role_id, person_id, cell_morphology_protocol_id):
    cell_morphology_id = create_cell_morphology_id(
        client,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    return {
        "agent_id": str(person_id),
        "role_id": str(role_id),
        "entity_id": str(cell_morphology_id),
    }


def test_create_contribution(
    client,
    json_data,
    person_id,
    organization_id,
    role_id,
):
    cell_morphology_id = json_data["entity_id"]

    data = assert_request(client.post, url=ROUTE, json=json_data).json()
    assert data["agent"]["id"] == str(person_id)
    assert data["agent"]["given_name"] == "Generic"
    assert data["agent"]["family_name"] == "Person"
    assert data["agent"]["pref_label"] == "generic person"
    assert data["agent"]["type"] == "person"
    assert data["role"]["id"] == str(role_id)
    assert data["role"]["name"] == "important role"
    assert data["role"]["role_id"] == "important role id"
    assert data["entity"]["id"] == cell_morphology_id
    check_creation_fields(data)

    contribution_id = data["id"]

    data = assert_request(client.get, url=f"{ROUTE}/{contribution_id}").json()
    assert data["agent"]["id"] == str(person_id)
    assert data["agent"]["given_name"] == "Generic"
    assert data["agent"]["family_name"] == "Person"
    assert data["agent"]["pref_label"] == "generic person"
    assert data["agent"]["type"] == "person"
    assert data["role"]["id"] == str(role_id)
    assert data["role"]["name"] == "important role"
    assert data["role"]["role_id"] == "important role id"
    assert data["entity"]["id"] == cell_morphology_id
    assert data["id"] == contribution_id
    check_creation_fields(data)

    data = assert_request(
        client.post, url=ROUTE, json=json_data | {"agent_id": str(organization_id)}
    ).json()
    assert data["agent"]["id"] == str(organization_id)
    assert data["agent"]["pref_label"] == "ACME"
    assert data["agent"]["alternative_name"] == "A Company Making Everything"
    assert data["agent"]["type"] == "organization"
    check_creation_fields(data)

    data = assert_request(client.get, url=ROUTE).json()["data"]
    assert len(data) == 2

    data = assert_request(client.get, url=f"{ROUTE_MORPH}/{cell_morphology_id}").json()
    assert "contributions" in data
    assert len(data["contributions"]) == 2

    resp = assert_request(client.get, url=ROUTE_MORPH, params={"with_facets": True}).json()
    data = resp["data"]
    assert len(data) == 1
    assert len(data[0]["contributions"]) == 2

    facets = resp["facets"]
    assert len(facets["contribution"]) == 2
    assert facets["contribution"] == [
        {
            "id": str(organization_id),
            "label": "ACME",
            "type": "organization",
            "count": 1,
        },
        {
            "id": str(person_id),
            "label": "generic person",
            "type": "person",
            "count": 1,
        },
    ]


def test_admin_read_one(client, client_admin, json_data):
    contribution_id = assert_request(client.post, url=ROUTE, json=json_data).json()["id"]
    data = assert_request(client_admin.get, url=f"{ADMIN_ROUTE}/{contribution_id}").json()
    assert data["id"] == contribution_id


def test_update_one(clients, json_data, organization_id, person_id):

    data = assert_request(clients.user_1.post, url=ROUTE, json=json_data).json()

    cid = data["id"]

    data = assert_request(
        clients.user_2.patch,
        url=f"{ROUTE}/{cid}",
        json={"agent_id": str(organization_id)},
        expected_status_code=404,
    ).json()
    assert data["error_code"] == "ENTITY_NOT_FOUND"

    assert_request(
        clients.user_1.patch, url=f"{ROUTE}/{cid}", json={"agent_id": str(organization_id)}
    )

    data = assert_request(clients.user_1.get, url=f"{ROUTE}/{cid}").json()
    assert data["agent"]["id"] == str(organization_id)

    # admin on regular route
    data = assert_request(
        clients.admin.patch,
        url=f"{ROUTE}/{cid}",
        json={"agent_id": str(person_id)},
        expected_status_code=404,
    ).json()
    assert data["error_code"] == "ENTITY_NOT_FOUND"

    # admin on admin route
    data = assert_request(
        clients.admin.patch, url=f"{ADMIN_ROUTE}/{cid}", json={"agent_id": str(person_id)}
    )

    data = assert_request(clients.user_1.get, url=f"{ROUTE}/{cid}").json()
    assert data["agent"]["id"] == str(person_id)


def test_read_many(
    clients,
    json_data,
    person_id,
    organization_id,
    subject_id,
    brain_region_id,
    cell_morphology_protocol_id,
):

    m1_id_pr = create_cell_morphology_id(
        clients.user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    m1_id_pu = create_cell_morphology_id(
        clients.user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )
    m2_id_pr = create_cell_morphology_id(
        clients.user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    m2_id_pu = create_cell_morphology_id(
        clients.user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )
    c1_pr = assert_request(
        clients.user_1.post,
        url=ROUTE,
        json=json_data | {"entity_id": m1_id_pr, "agent_id": str(person_id)},
    ).json()
    c1_pu = assert_request(
        clients.user_1.post,
        url=ROUTE,
        json=json_data | {"entity_id": m1_id_pu, "agent_id": str(organization_id)},
    ).json()
    c2_pr = assert_request(
        clients.user_2.post,
        url=ROUTE,
        json=json_data | {"entity_id": m2_id_pr, "agent_id": str(person_id)},
    ).json()
    c2_pu = assert_request(
        clients.user_2.post,
        url=ROUTE,
        json=json_data | {"entity_id": m2_id_pu, "agent_id": str(person_id)},
    ).json()

    data = assert_request(clients.user_1.get, url=ROUTE).json()["data"]
    assert {d["id"] for d in data} == {c1_pr["id"], c1_pu["id"], c2_pu["id"]}

    data = assert_request(clients.user_2.get, url=ROUTE).json()["data"]
    assert {d["id"] for d in data} == {c2_pr["id"], c2_pu["id"], c1_pu["id"]}

    data = assert_request(clients.admin.get, url=ROUTE).json()["data"]
    assert {d["id"] for d in data} == {c2_pu["id"], c1_pu["id"]}

    data = assert_request(clients.admin.get, url=ADMIN_ROUTE).json()["data"]
    assert {d["id"] for d in data} == {c1_pr["id"], c1_pu["id"], c2_pr["id"], c2_pu["id"]}


def test_admin_delete_one(
    client,
    client_admin,
    role_id,
    person_id,
    brain_region_id,
    subject_id,
    cell_morphology_protocol_id,
):
    morphology_id = create_cell_morphology_id(
        client,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    contribution = assert_request(
        client.post,
        url=ROUTE,
        json={
            "agent_id": str(person_id),
            "role_id": str(role_id),
            "entity_id": str(morphology_id),
        },
    ).json()

    model_id = contribution["id"]

    data = assert_request(
        client.get,
        url=f"{ROUTE_MORPH}/{morphology_id}",
    ).json()
    assert len(data["contributions"]) == 1
    assert data["contributions"][0]["id"] == str(contribution["id"])

    data = assert_request(
        client.delete, url=f"{ADMIN_ROUTE}/{model_id}", expected_status_code=403
    ).json()
    assert data["error_code"] == "NOT_AUTHORIZED"
    assert data["message"] == "Service admin role required"

    data = assert_request(client_admin.delete, url=f"{ADMIN_ROUTE}/{model_id}").json()
    assert data["id"] == str(model_id)

    data = assert_request(
        client.get,
        url=f"{ROUTE_MORPH}/{morphology_id}",
    ).json()
    assert len(data["contributions"]) == 0


def test_user_delete_one(
    clients, role_id, person_id, brain_region_id, subject_id, cell_morphology_protocol_id
):
    morphology_id = create_cell_morphology_id(
        clients.user_1,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )
    contribution = assert_request(
        clients.user_1.post,
        url=ROUTE,
        json={
            "agent_id": str(person_id),
            "role_id": str(role_id),
            "entity_id": str(morphology_id),
        },
    ).json()

    model_id = contribution["id"]

    data = assert_request(
        clients.user_1.get,
        url=f"{ROUTE_MORPH}/{morphology_id}",
    ).json()
    assert len(data["contributions"]) == 1
    assert data["contributions"][0]["id"] == str(contribution["id"])

    data = assert_request(
        clients.user_2.delete, url=f"{ROUTE}/{model_id}", expected_status_code=403
    ).json()
    assert data["error_code"] == "ENTITY_FORBIDDEN"

    data = assert_request(clients.user_1.delete, url=f"{ROUTE}/{model_id}").json()
    assert data["id"] == str(model_id)

    data = assert_request(
        clients.user_1.get,
        url=f"{ROUTE_MORPH}/{morphology_id}",
    ).json()
    assert len(data["contributions"]) == 0


def test_missing(client):
    response = client.get(f"{ROUTE}/{MISSING_ID}")
    assert response.status_code == 404

    response = client.get(f"{ROUTE}/{MISSING_ID_COMPACT}")
    assert response.status_code == 404

    response = client.get(f"{ROUTE}/42424242")
    assert response.status_code == 422

    response = client.get(f"{ROUTE}/notanumber")
    assert response.status_code == 422


def test_authorization(
    client_user_1,
    client_user_2,
    client_no_project,
    brain_region_id,
    subject_id,
    person_id,
    role_id,
    cell_morphology_protocol_id,
):
    inaccessible_entity_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=False,
    )

    response = client_user_1.post(
        ROUTE,
        json={
            "agent_id": str(person_id),
            "role_id": str(role_id),
            "entity_id": str(inaccessible_entity_id),
        },
    )
    # can't attach contributions to projects unrelated to us
    assert response.status_code == 404

    response = client_user_2.post(
        ROUTE,
        json={
            "agent_id": str(person_id),
            "role_id": str(role_id),
            "entity_id": str(inaccessible_entity_id),
        },
    )
    assert response.status_code == 200
    inaccessible_annotation_id = response.json()["id"]

    response = client_user_1.get(f"{ROUTE}/{inaccessible_annotation_id}")
    assert response.status_code == 404

    public_entity_id = create_cell_morphology_id(
        client_user_2,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )
    response = client_user_1.post(
        ROUTE,
        json={
            "agent_id": str(person_id),
            "role_id": str(role_id),
            "entity_id": str(public_entity_id),
        },
    )
    # can't attach contributions to projects unrelated to us, even if public
    assert response.status_code == 404

    public_obj = client_user_2.post(
        ROUTE,
        json={
            "agent_id": str(person_id),
            "role_id": str(role_id),
            "entity_id": str(public_entity_id),
        },
    )
    assert public_obj.status_code == 200
    public_obj = public_obj.json()

    response = client_user_1.get(f"{ROUTE}/{public_obj['id']}")
    # can get the contribution if the entity is public
    assert response.status_code == 200

    response = client_user_1.get(ROUTE)
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 1  # only public entity is available
    assert data[0]["id"] == public_obj["id"]
    assert data[0]["entity"]["id"] == public_entity_id
    assert data[0]["entity"]["authorized_public"]

    # only return public results
    response = client_no_project.get(ROUTE)
    data = response.json()["data"]
    assert len(data) == 1
    assert data[0]["id"] == public_obj["id"]


@pytest.fixture
def models(client, db, subject_id, brain_region_id, user_id, cell_morphology_protocol_id):
    person = create_person(
        db,
        given_name="GivenName",
        family_name="FamilyName",
        pref_label="person_pref_label",
        created_by_id=user_id,
    )

    person_role = add_db(
        db,
        Role(
            name="PersonRoleName",
            role_id="role_id",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )

    org = add_db(
        db,
        Organization(
            pref_label="org_pref_label",
            alternative_name="org_alt_name",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )
    org_role = add_db(
        db,
        Role(
            name="OrgRoleName",
            role_id="role_id_org",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )

    morphology_ids = []
    contribution_ids = []
    contribution_sizes = []  # len of contributions for each morphology
    for i, contributions in enumerate(
        [
            [(person, person_role), (org, org_role)],
            [(person, person_role)],
            [(person, person_role)],
            [(person, person_role)],
            [(person, person_role)],
            [(person, person_role)],
            [(person, person_role)],
            [(org, org_role)],
            [(org, org_role)],
            [(org, org_role)],
            [(person, person_role), (org, org_role)],
            [(person, person_role), (org, org_role)],
        ]
    ):
        cell_morphology_id = create_cell_morphology_id(
            client,
            subject_id=subject_id,
            brain_region_id=brain_region_id,
            name=f"TestMorphologyName{i}",
            cell_morphology_protocol_id=cell_morphology_protocol_id,
            authorized_public=False,
        )
        morphology_ids.append(cell_morphology_id)
        contribution_sizes.append(len(contributions))
        for agent, agent_role in contributions:
            res = add_db(
                db,
                Contribution(
                    agent_id=agent.id,
                    role_id=agent_role.id,
                    entity_id=cell_morphology_id,
                    created_by_id=user_id,
                    updated_by_id=user_id,
                ),
            )
            contribution_ids.append(res.id)

    assert len(morphology_ids) == 12
    assert contribution_sizes == [2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2]

    return {
        "morphology_ids": morphology_ids,
        "user_id": str(person.id),
        "contribution_sizes": contribution_sizes,
        "contribution_ids": contribution_ids,
    }


def test_contribution_facets(
    db,
    client,
    subject_id,
    brain_region_id,
    cell_morphology_protocol_id,
    models,
):
    subject = db.get(Subject, subject_id)
    species_id = str(subject.species.id)
    strain_id = str(subject.strain.id)

    agent = db.get(CellMorphology, models["morphology_ids"][0]).created_by

    response = client.get(
        f"{ROUTE_MORPH}",
        params={"with_facets": True, "contribution__pref_label": "person_pref_label"},
    )
    assert response.status_code == 200
    data = response.json()
    facets = data["facets"]
    assert facets == {
        "brain_region": [
            {"count": 9, "id": str(brain_region_id), "label": "RedRegion", "type": "brain_region"},
        ],
        # the contribution facet ignores its own filter on pref_label
        "contribution": [
            {"count": 6, "id": ANY, "label": "org_pref_label", "type": "organization"},
            {"count": 9, "id": models["user_id"], "label": "person_pref_label", "type": "person"},
        ],
        "mtype": [],
        "species": [
            {"count": 9, "id": str(species_id), "label": "Test Species", "type": "subject.species"}
        ],
        "strain": [
            {"count": 9, "id": str(strain_id), "label": "Test Strain", "type": "subject.strain"}
        ],
        "created_by": [
            {"count": 9, "id": str(agent.id), "label": agent.pref_label, "type": "created_by"}
        ],
        "updated_by": [
            {"count": 9, "id": str(agent.id), "label": agent.pref_label, "type": "updated_by"}
        ],
        "cell_morphology_protocol": [
            {
                "count": 9,
                "id": str(cell_morphology_protocol_id),
                "label": "placeholder",
                "type": "cell_morphology_protocol",
            }
        ],
    }
    assert len(data["data"]) == 9
    expected_indexes = [11, 10, 6, 5, 4, 3, 2, 1, 0]

    expected_morphology_ids = [models["morphology_ids"][i] for i in expected_indexes]
    assert [item["id"] for item in data["data"]] == expected_morphology_ids

    expected_contribution_sizes = [models["contribution_sizes"][i] for i in expected_indexes]
    assert [len(item["contributions"]) for item in data["data"]] == expected_contribution_sizes

    # the other fields of the contribution node still apply to the contribution facet
    facets = assert_request(
        client.get,
        url=ROUTE_MORPH,
        params={"with_facets": True, "contribution__type": "organization"},
    ).json()["facets"]
    assert [(f["label"], f["count"]) for f in facets["contribution"]] == [("org_pref_label", 6)]


def test_filtering(client, models):
    n_contributions = len(models["contribution_ids"])

    def req(query):
        return assert_request(client.get, url=ROUTE, params=query).json()["data"]

    data = req({"agent__pref_label": "person_pref_label"})
    assert len(data) == 9

    data = req({"agent__pref_label__ilike": "pref_label"})
    assert len(data) == n_contributions

    data = req({"entity__id__in": [models["morphology_ids"][0], models["morphology_ids"][1]]})
    assert len(data) == 3

    data = req({"agent__type": "organization", "agent__pref_label__ilike": "pref_label"})
    assert len(data) == 6


def test_admin_create_one(db, clients, json_data):
    check_admin_create_one_without_project(
        db=db, clients=clients, admin_route=ADMIN_ROUTE, json_data=json_data
    )
