import pytest

from app.db.model import (
    Circuit,
    Derivation,
    ExternalUrl,
    Publication,
    ScientificArtifactExternalUrlLink,
    ScientificArtifactPublicationLink,
)
from app.db.types import (
    CircuitBuildCategory,
    CircuitScale,
    DerivationType,
    EntityLifecycleStatus,
    EntityType,
    ExternalSource,
    PublicationType,
    TargetSimulator,
)
from app.filters.circuit import CircuitFilter

from .utils import (
    PROJECT_ID,
    add_all_db,
    add_db,
    assert_request,
    check_admin_create_one,
    check_authorization,
    check_creation_fields,
    check_deletion_cascades,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_update_one,
    check_missing,
    check_pagination,
)

ROUTE = "/circuit"
ADMIN_ROUTE = "/admin/circuit"


@pytest.fixture
def create_id(client, root_circuit_json_data):
    def _create_id(**kwargs):
        return assert_request(client.post, url=ROUTE, json=root_circuit_json_data | kwargs).json()[
            "id"
        ]

    return _create_id


def _assert_read_response(data, json_data):
    assert "id" in data
    assert "authorized_public" in data
    assert "authorized_project_id" in data
    assert "assets" in data
    assert data["name"] == json_data["name"]
    assert data["description"] == json_data["description"]
    assert data["subject"]["id"] == json_data["subject_id"]
    assert data["license"]["id"] == json_data["license_id"]
    assert data["root_circuit_id"] == json_data["root_circuit_id"]
    assert data["atlas_id"] == json_data["atlas_id"]
    assert data["type"] == EntityType.circuit
    assert data["has_morphologies"] == json_data["has_morphologies"]
    assert data["has_point_neurons"] == json_data["has_point_neurons"]
    assert data["has_electrical_cell_models"] == json_data["has_electrical_cell_models"]
    assert data["has_spines"] == json_data["has_spines"]
    assert data["build_category"] == json_data["build_category"]
    assert data["scale"] == json_data["scale"]
    assert data["authorized_public"] is json_data["authorized_public"]
    assert data["target_simulator"] == TargetSimulator.neuron
    assert data["lifecycle_status"] == str(json_data["lifecycle_status"])

    check_creation_fields(data)


def test_create_one(client, circuit_json_data):
    data = assert_request(client.post, url=ROUTE, json=circuit_json_data).json()
    _assert_read_response(data, circuit_json_data)


def test_admin_create_one(db, clients, circuit_json_data, mock_virtual_lab_api):
    check_admin_create_one(
        db=db,
        clients=clients,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        json_data=circuit_json_data,
        mock_virtual_lab_api=mock_virtual_lab_api,
    )


def test_update_one(clients, circuit_json_data):
    check_entity_update_one(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=circuit_json_data,
        patch_payload={
            "name": "name",
            "description": "description",
            "lifecycle_status": EntityLifecycleStatus.draft,
        },
        optional_payload={
            "number_connections": 750,
        },
    )


def test_read_one(client, client_admin, circuit, circuit_json_data):
    data = assert_request(client.get, url=f"{ROUTE}/{circuit.id}").json()
    _assert_read_response(data, circuit_json_data)
    assert len(data["contributions"]) == 1

    data = assert_request(client_admin.get, url=f"{ADMIN_ROUTE}/{circuit.id}").json()
    _assert_read_response(data, circuit_json_data)
    assert len(data["contributions"]) == 1


def test_read_many_2(clients, root_circuit_json_data):
    check_entity_read_many(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=root_circuit_json_data,
    )


def test_delete_one(db, clients, root_circuit_json_data):
    check_entity_delete_one(
        db=db,
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=root_circuit_json_data | {"lifecycle_status": EntityLifecycleStatus.active},
        expected_counts_before={
            Circuit: 1,
        },
        expected_counts_after={
            Circuit: 0,
        },
    )


@pytest.fixture
def entity_id_cascades(db, root_circuit_json_data, user_id):
    entity_id = add_db(
        db,
        Circuit(
            **root_circuit_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    ).id
    external_url_id = add_db(
        db,
        ExternalUrl(
            name="url",
            description="url-description",
            source=ExternalSource.channelpedia,
            url="https://foo.bar",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    ).id
    add_db(
        db,
        ScientificArtifactExternalUrlLink(
            scientific_artifact_id=entity_id,
            external_url_id=external_url_id,
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )
    publication_id = add_db(
        db,
        Publication(
            DOI="foo",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    ).id
    add_db(
        db,
        ScientificArtifactPublicationLink(
            scientific_artifact_id=entity_id,
            publication_id=publication_id,
            publication_type=PublicationType.entity_source,
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )
    return entity_id


def test_deletion_cascades(db, clients, entity_id_cascades):
    check_deletion_cascades(
        db=db,
        route=ROUTE,
        clients=clients,
        entity_id=entity_id_cascades,
        expected_counts_before={
            Circuit: 1,
            ExternalUrl: 1,
            Publication: 1,
            ScientificArtifactExternalUrlLink: 1,
            ScientificArtifactPublicationLink: 1,
        },
        expected_counts_after={
            Circuit: 0,
            ExternalUrl: 1,
            Publication: 1,
            ScientificArtifactExternalUrlLink: 0,
            ScientificArtifactPublicationLink: 0,
        },
    )


def test_read_many_1(client, circuit, circuit_json_data):
    data = assert_request(client.get, url=f"{ROUTE}").json()["data"]

    # circuit and root circuit
    assert len(data) == 2

    circuit_data = next(d for d in data if d["id"] == str(circuit.id))
    _assert_read_response(circuit_data, circuit_json_data)


def test_missing(client):
    check_missing(ROUTE, client)


def test_authorization(client_user_1, client_user_2, client_no_project, root_circuit_json_data):
    # using root_circuit_json_data to avoid the implication of creating two circuits
    # because of the root_circuit_id in circuit_json_data which messes up the check assumptions
    check_authorization(
        ROUTE, client_user_1, client_user_2, client_no_project, root_circuit_json_data
    )


def test_pagination(client, create_id):
    check_pagination(ROUTE, client, create_id)


@pytest.fixture
def models(db, circuit_json_data, user_id):
    booleans = [True, False, True, False, True, False]

    scales = [
        CircuitScale.single,
        CircuitScale.microcircuit,
        CircuitScale.whole_brain,
        CircuitScale.single,
        CircuitScale.microcircuit,
        CircuitScale.whole_brain,
    ]
    categories = [
        CircuitBuildCategory.computational_model,
        CircuitBuildCategory.em_reconstruction,
        CircuitBuildCategory.computational_model,
        CircuitBuildCategory.em_reconstruction,
        CircuitBuildCategory.computational_model,
        CircuitBuildCategory.em_reconstruction,
    ]
    target_simulators = [
        TargetSimulator.neuron,
        TargetSimulator.coreneuron,
        TargetSimulator.learning_engine,
        TargetSimulator.brian2,
        TargetSimulator.neuron,
        TargetSimulator.coreneuron,
    ]

    db_circuits = [
        Circuit(
            **(
                circuit_json_data
                | {
                    "name": f"circuit-{i}",
                    "description": f"circuit-description-{i}",
                    "has_morphologies": bool_value,
                    "has_point_neurons": bool_value,
                    "has_electrical_cell_models": bool_value,
                    "has_spines": bool_value,
                    "number_neurons": 10 * i + 1,
                    "number_synapses": 1000 * i + 1,
                    "number_connections": 100 * i + 1,
                    "scale": scale,
                    "build_category": category,
                    "target_simulator": target_simulator,
                    "created_by_id": user_id,
                    "updated_by_id": user_id,
                    "authorized_project_id": PROJECT_ID,
                    "published_in": f"journal-{i}",
                }
            )
        )
        for i, (bool_value, scale, category, target_simulator) in enumerate(
            zip(booleans, scales, categories, target_simulators, strict=False)
        )
    ]

    add_all_db(db, db_circuits)

    return db_circuits


def test_filtering(client, root_circuit, models):
    data = assert_request(
        client.get, url=ROUTE, params={"root_circuit_id": str(root_circuit.id)}
    ).json()["data"]
    assert len(data) == len(models)

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "has_morphologies": True,
        },
    ).json()["data"]
    assert len(data) == 3

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "has_morphologies": True,
            "has_point_neurons": False,
        },
    ).json()["data"]
    assert len(data) == 0

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "build_category": "computational_model",
            "number_neurons__lte": 11,
        },
    ).json()["data"]
    assert len(data) == 1

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "scale__in": ["single", "whole_brain"],
        },
    ).json()["data"]
    assert len(data) == 4

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "subject__species__name": "Test Species",
        },
    ).json()["data"]
    assert len(data) == len(models)

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "subject__species__name": "Unknown",
        },
    ).json()["data"]
    assert len(data) == 0

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"ilike_search": "*circuit-description*"},
    ).json()["data"]
    assert len(data) == len(models) + 1  # root circuit

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"ilike_search": "circuit-2"},
    ).json()["data"]
    assert len(data) == 1

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"published_in": "journal-0"},
    ).json()["data"]
    assert len(data) == 1

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"published_in__ilike": "journal"},
    ).json()["data"]
    assert len(data) == len(models)

    data = assert_request(
        client.get, url=ROUTE, params={"target_simulator": TargetSimulator.neuron}
    ).json()["data"]
    assert len(data) == 2  # 2 of the 6 children use NEURON; root_circuit uses CORENEURON

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "root_circuit_id": str(root_circuit.id),
            "target_simulator__in": [TargetSimulator.neuron, TargetSimulator.brian2],
        },
    ).json()["data"]
    assert len(data) == 3  # NEURON x2 + Brian2 x1 among the children

    data = assert_request(
        client.get,
        url=ROUTE,
        params={"lifecycle_status": "active", "root_circuit_id": str(root_circuit.id)},
    ).json()["data"]
    assert len(data) == len(models)


def _add_derivation(
    db,
    *,
    used_id,
    generated_id,
    user_id,
    derivation_type=DerivationType.circuit_extraction,
    label=None,
):
    return add_db(
        db,
        Derivation(
            used_id=used_id,
            generated_id=generated_id,
            derivation_type=derivation_type,
            label=label,
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )


def test_filter_by_derivation_type(db, client, root_circuit, circuit, public_circuit, user_id):
    """Filter circuits by derivation type on both the generated and used sides."""
    # circuit is derived from root_circuit via extraction; public_circuit via rewiring.
    # => root_circuit is the `used` (source) side of both derivations.
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_extraction,
    )
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=public_circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_rewiring,
    )

    def ids(params):
        return {
            d["id"] for d in assert_request(client.get, url=ROUTE, params=params).json()["data"]
        }

    # --- generated side: "how this circuit was derived"
    assert ids({"generated_derivation__derivation_type": "circuit_extraction"}) == {str(circuit.id)}
    assert ids({"generated_derivation__derivation_type": "circuit_rewiring"}) == {
        str(public_circuit.id)
    }
    matched = ids(
        {"generated_derivation__derivation_type__in": ["circuit_extraction", "circuit_rewiring"]}
    )
    assert matched == {str(circuit.id), str(public_circuit.id)}
    # the underived root_circuit is not on the generated side of any derivation
    assert str(root_circuit.id) not in matched
    assert ids({"generated_derivation__derivation_type": "circuit_customization"}) == set()

    # --- used side: "what was derived from this circuit"
    assert ids({"used_derivation__derivation_type": "circuit_extraction"}) == {str(root_circuit.id)}
    assert ids({"used_derivation__derivation_type": "circuit_rewiring"}) == {str(root_circuit.id)}
    assert ids(
        {"used_derivation__derivation_type__in": ["circuit_extraction", "circuit_rewiring"]}
    ) == {str(root_circuit.id)}
    # the derived children are not on the used side of these derivations
    assert ids({"used_derivation__derivation_type": "circuit_customization"}) == set()

    # the filter alone does not load the derivation lists: they are omitted
    data = assert_request(
        client.get,
        url=ROUTE,
        params={"generated_derivation__derivation_type": "circuit_extraction"},
    ).json()["data"]
    assert "generated_from_derivations" not in data[0]
    assert "used_by_derivations" not in data[0]


def test_filter_by_derivation_type_non_circuit_source(db, client, circuit, emodel_id, user_id):
    """The filter has no source-type restriction: an emodel->circuit derivation matches."""
    _add_derivation(
        db,
        used_id=emodel_id,
        generated_id=circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.emodel_circuit,
    )
    data = assert_request(
        client.get, url=ROUTE, params={"generated_derivation__derivation_type": "emodel_circuit"}
    ).json()["data"]
    assert {d["id"] for d in data} == {str(circuit.id)}


def test_expand_derivations(db, client, root_circuit, circuit, user_id):
    """`expand` opts into derivation lists, per direction, independently."""
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_extraction,
        label="extracted",
    )

    def get_by_id(entity_id, params=None):
        data = assert_request(client.get, url=ROUTE, params=params or {}).json()["data"]
        return next(d for d in data if d["id"] == str(entity_id))

    # no expand -> the derivation lists are not loaded and are omitted
    child = get_by_id(circuit.id)
    assert "generated_from_derivations" not in child
    assert "used_by_derivations" not in child

    # expand=generated_from_derivations -> populated on the child; other direction omitted
    child = get_by_id(circuit.id, {"expand": "generated_from_derivations"})
    assert "used_by_derivations" not in child
    assert len(child["generated_from_derivations"]) == 1
    entry = child["generated_from_derivations"][0]
    assert entry["used"]["id"] == str(root_circuit.id)
    assert entry["used"]["type"] == EntityType.circuit
    assert entry["derivation_type"] == DerivationType.circuit_extraction
    assert entry["label"] == "extracted"

    # expand=used_by_derivations -> populated on the parent; other direction omitted
    parent = get_by_id(root_circuit.id, {"expand": "used_by_derivations"})
    assert "generated_from_derivations" not in parent
    assert len(parent["used_by_derivations"]) == 1
    entry = parent["used_by_derivations"][0]
    assert entry["generated"]["id"] == str(circuit.id)
    assert entry["generated"]["type"] == EntityType.circuit
    assert entry["derivation_type"] == DerivationType.circuit_extraction
    assert entry["label"] == "extracted"

    # expand both -> a direction with no derivations is an empty list (not null)
    params = {"expand": ["generated_from_derivations", "used_by_derivations"]}
    child = get_by_id(circuit.id, params)
    parent = get_by_id(root_circuit.id, params)
    assert len(child["generated_from_derivations"]) == 1
    assert child["used_by_derivations"] == []
    assert parent["generated_from_derivations"] == []
    assert len(parent["used_by_derivations"]) == 1


def test_expand_derivations_by_type(
    db, client, clients, root_circuit, circuit, public_circuit, user_id
):
    """`expand=<direction>:<derivation_type>` narrows the expanded list, not the rows."""
    for used_id, derivation_type in [
        (root_circuit.id, DerivationType.circuit_extraction),
        (public_circuit.id, DerivationType.circuit_rewiring),
    ]:
        _add_derivation(
            db,
            used_id=used_id,
            generated_id=circuit.id,
            user_id=user_id,
            derivation_type=derivation_type,
        )

    def derivation_types(entry, direction="generated_from_derivations"):
        return sorted(d["derivation_type"] for d in entry[direction])

    def read_one(*expand, route=ROUTE, http_client=client):
        params = {"expand": list(expand)}
        return assert_request(http_client.get, url=f"{route}/{circuit.id}", params=params).json()

    extraction = "generated_from_derivations:circuit_extraction"
    rewiring = "generated_from_derivations:circuit_rewiring"

    data = read_one(extraction)
    assert derivation_types(data) == ["circuit_extraction"]
    assert data["generated_from_derivations"][0]["used"]["id"] == str(root_circuit.id)
    assert "used_by_derivations" not in data

    assert derivation_types(read_one(extraction, rewiring)) == [
        "circuit_extraction",
        "circuit_rewiring",
    ]
    # a requested type without matches is an empty list, not null
    assert (
        read_one("generated_from_derivations:circuit_customization")["generated_from_derivations"]
        == []
    )
    # the bare direction wins over the typed values
    assert (
        len(read_one(extraction, "generated_from_derivations")["generated_from_derivations"]) == 2
    )
    # each direction is narrowed independently
    data = read_one(rewiring, "used_by_derivations")
    assert derivation_types(data) == ["circuit_rewiring"]
    assert data["used_by_derivations"] == []
    # admin route
    data = read_one(extraction, route=ADMIN_ROUTE, http_client=clients.admin)
    assert derivation_types(data) == ["circuit_extraction"]

    # read_many: the filter selects the rows, the typed expand narrows the loaded derivations
    data = assert_request(
        client.get,
        url=ROUTE,
        params={"generated_derivation__derivation_type": "circuit_rewiring", "expand": extraction},
    ).json()["data"]
    assert [d["id"] for d in data] == [str(circuit.id)]
    assert derivation_types(data[0]) == ["circuit_extraction"]
    assert "used_by_derivations" not in data[0]


@pytest.mark.parametrize(
    "expand",
    [
        "generated_from_derivations:unknown_type",
        "generated_from_derivations.used",
        "used_by_derivations:",
        "measurement_annotation",
        # derivation types that can't apply to circuits
        "generated_from_derivations:em_dense_reconstruction_dataset_cell_morphology",
        "used_by_derivations:emodel_circuit",
    ],
)
def test_expand_invalid_values(client, expand):
    assert_request(client.get, url=ROUTE, params={"expand": expand}, expected_status_code=422)


def test_expand_values_of_the_clients(client):
    # sent by core-web-app for the "Derivation type" column of the circuits
    expand = [
        "generated_from_derivations:circuit_extraction",
        "generated_from_derivations:circuit_rewiring",
        "generated_from_derivations:circuit_customization",
    ]
    assert_request(client.get, url=ROUTE, params={"expand": expand})


def test_filter_and_expand_combined(db, client, root_circuit, circuit, public_circuit, user_id):
    """Filtering and expanding compose: filtered rows carry the expanded columns."""
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_extraction,
    )
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=public_circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_rewiring,
    )

    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "generated_derivation__derivation_type": "circuit_extraction",
            "expand": "generated_from_derivations",
        },
    ).json()["data"]
    assert {d["id"] for d in data} == {str(circuit.id)}
    assert data[0]["generated_from_derivations"][0]["used"]["id"] == str(root_circuit.id)
    assert "used_by_derivations" not in data[0]


def test_derivation_filter_pagination_no_duplicates(
    db, client, root_circuit, circuit, public_circuit, user_id
):
    """A circuit matching multiple derivation rows must not repeat across pages.

    root_circuit is the `used` source of two extraction derivations, so the one-to-many
    filter join yields two rows for it. Pagination must still treat it as a single circuit:
    total_items counts distinct circuits and the duplicate join row must not spill it onto a
    second page (regression for the derivation-filter pagination bug).
    """
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_extraction,
    )
    _add_derivation(
        db,
        used_id=root_circuit.id,
        generated_id=public_circuit.id,
        user_id=user_id,
        derivation_type=DerivationType.circuit_extraction,
    )

    params = {"used_derivation__derivation_type": "circuit_extraction"}

    # only root_circuit is the `used` side of an extraction derivation, despite two join rows
    first = assert_request(
        client.get, url=ROUTE, params={**params, "page": 1, "page_size": 1}
    ).json()
    assert first["pagination"]["total_items"] == 1
    assert [d["id"] for d in first["data"]] == [str(root_circuit.id)]

    # the duplicate join row must not place root_circuit on a second page too
    second = assert_request(
        client.get, url=ROUTE, params={**params, "page": 2, "page_size": 1}
    ).json()
    assert second["data"] == []


def test_ordering(client, root_circuit, models):
    base = {"root_circuit_id": str(root_circuit.id)}

    def req(params):
        return assert_request(client.get, url=ROUTE, params=base | params).json()["data"]

    # Every whitelisted ordering field is accepted (ascending and descending) and preserves
    # the row count. This also guards target_simulator, newly added to ordering_model_fields.
    for field in CircuitFilter.Constants.ordering_model_fields:
        for prefix in ("+", "-"):
            data = req({"order_by": f"{prefix}{field}"})
            assert len(data) == len(models), f"order_by={prefix}{field}"

    # Spot-check the actual order on target_simulator. It is a native Postgres enum, so it
    # sorts by enum definition order (NEURON, CORENEURON, LearningEngine, Brian2) rather than
    # lexicographically; compare via each value's index in that order.
    enum_order = list(TargetSimulator)

    def order_indices(rows):
        return [enum_order.index(TargetSimulator(row["target_simulator"])) for row in rows]

    ascending = order_indices(req({"order_by": "target_simulator"}))
    assert ascending == sorted(ascending)

    descending = order_indices(req({"order_by": "-target_simulator"}))
    assert descending == sorted(descending, reverse=True)


def test_expand_on_create_and_update(db, client, clients, root_circuit, circuit_json_data, user_id):
    """Create and update responses follow the same `expand` rule as the reads."""
    data = assert_request(client.post, url=ROUTE, json=circuit_json_data).json()
    assert "generated_from_derivations" not in data
    assert "used_by_derivations" not in data

    data = assert_request(
        client.post,
        url=ROUTE,
        json=circuit_json_data,
        params={"expand": "generated_from_derivations"},
    ).json()
    assert data["generated_from_derivations"] == []
    assert "used_by_derivations" not in data
    circuit_id = data["id"]

    _add_derivation(db, used_id=root_circuit.id, generated_id=circuit_id, user_id=user_id)
    url = f"{ROUTE}/{circuit_id}"
    data = assert_request(client.patch, url=url, json={"name": "new name"}).json()
    assert data["name"] == "new name"
    assert "generated_from_derivations" not in data

    params = {"expand": "generated_from_derivations:circuit_extraction"}
    data = assert_request(client.patch, url=url, json={"name": "other"}, params=params).json()
    assert data["generated_from_derivations"][0]["used"]["id"] == str(root_circuit.id)

    admin_url = f"{ADMIN_ROUTE}/{circuit_id}"
    params = {"expand": "used_by_derivations"}
    data = assert_request(clients.admin.patch, url=admin_url, json={}, params=params).json()
    assert data["used_by_derivations"] == []
    assert "generated_from_derivations" not in data

    assert_request(
        client.post,
        url=ROUTE,
        json=circuit_json_data,
        params={"expand": "measurement_annotation"},
        expected_status_code=422,
    )
