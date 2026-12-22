import uuid
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.db.model import (
    Asset,
    Circuit,
    Entity,
    PlatformUser,
    Simulation,
    SimulationCampaign,
    SimulationExecution,
    SingleNeuronSimulation,
    TaskActivity,
    TaskConfig,
    WorkflowRun,
)
from app.db.types import (
    ActivityStatus,
    AssetLabel,
    AssetStatus,
    CircuitScale,
    ContentType,
    EntityLifecycleStatus,
    StorageType,
    TaskActivityType,
    TaskConfigType,
    WorkflowType,
)

from .utils import (
    PROJECT_ID,
    UNRELATED_PROJECT_ID,
    USER_SUB_ID_2,
    add_db,
    assert_request,
)

ROUTE = "/entity/workflow-run"
SIMULATION_PREFIX = "simulation_campaign__"
BASE_DATE = datetime(2026, 1, 1, tzinfo=UTC)

# The task config types representing a workflow run, deliberately not listed yet.
UNLISTED_TASK_CONFIG_TYPES = {
    TaskConfigType.circuit_simulation__campaign,
    TaskConfigType.ion_channel_simulation__campaign,
    TaskConfigType.aind_ephys_preprocessing__campaign,
    TaskConfigType.aind_ephys_spikesorting__campaign,
    TaskConfigType.mesh_lod_generation__campaign,
    TaskConfigType.memodel_validation__campaign,
    TaskConfigType.em_cell_mesh_conversion__config,
}
# The task config types of the children of a campaign, never listed.
CAMPAIGN_CHILD_TASK_CONFIG_TYPES = {
    TaskConfigType.circuit_simulation__config,
    TaskConfigType.circuit_extraction__config,
    TaskConfigType.ion_channel_modeling__config,
    TaskConfigType.skeletonization__config,
    TaskConfigType.ion_channel_simulation__config,
    TaskConfigType.em_synapse_mapping__config,
    TaskConfigType.aind_ephys_preprocessing__config,
    TaskConfigType.aind_ephys_spikesorting__config,
    TaskConfigType.extracellular_recording_weights_calculation__config,
    TaskConfigType.mesh_lod_generation__config,
    TaskConfigType.efeature_extraction__config,
    TaskConfigType.emodel_optimization__config,
    TaskConfigType.optimized_emodel_analysis_validation__config,
    TaskConfigType.circuit_synaptic_physiology_assignment__config,
    TaskConfigType.circuit_simplification__config,
    TaskConfigType.circuit_single_build__config,
    TaskConfigType.memodel_build__config,
    TaskConfigType.memodel_validation__config,
}
# The scales of the circuit simulations deliberately not listed yet.
UNLISTED_CIRCUIT_SCALES = {CircuitScale.system}


def _workflow_task_config_types() -> set[TaskConfigType]:
    return {TaskConfigType(t) for t in WorkflowType if not t.startswith(SIMULATION_PREFIX)}


def _facet_id(prefix: str, value: str) -> str:
    return str(uuid.uuid5(settings.UUID_NAMESPACE, f"{prefix}/{value}"))


def test_task_config_types_are_classified():
    """Fail when a new task config type isn't listed, unlisted or a campaign child."""
    groups = [
        _workflow_task_config_types(),
        UNLISTED_TASK_CONFIG_TYPES,
        CAMPAIGN_CHILD_TASK_CONFIG_TYPES,
    ]
    assert sum(len(group) for group in groups) == len(TaskConfigType)
    assert set().union(*groups) == set(TaskConfigType)


def test_workflow_types_of_simulation_campaigns():
    assert {t for t in WorkflowType if t.startswith(SIMULATION_PREFIX)} == {
        "simulation_campaign__memodel",
        "simulation_campaign__ion_channel_model",
        *(
            f"simulation_campaign__circuit__{scale}"
            for scale in set(CircuitScale) - UNLISTED_CIRCUIT_SCALES
        ),
    }


def test_workflow_run_not_in_metadata():
    assert "workflow_run" not in WorkflowRun.metadata.tables


@pytest.fixture
def user_2_id(db):
    uid = uuid.UUID(USER_SUB_ID_2)
    db.execute(
        insert(PlatformUser).values(id=uid, pref_label="other user").on_conflict_do_nothing()
    )
    db.flush()
    return uid


def _auth(user_id, *, minutes, project_id=PROJECT_ID, public=False):
    return {
        "created_by_id": user_id,
        "updated_by_id": user_id,
        "authorized_project_id": project_id,
        "authorized_public": public,
        "creation_date": BASE_DATE + timedelta(minutes=minutes),
        "update_date": BASE_DATE + timedelta(minutes=minutes),
    }


@pytest.fixture
def add_task_config(db, user_id):
    def _add(name, task_config_type, *, minutes=0, generator_id=None, **kwargs):
        return add_db(
            db,
            TaskConfig(
                name=name,
                description=f"{name} description",
                task_config_type=task_config_type,
                task_config_generator_id=generator_id,
                meta={},
                **_auth(kwargs.pop("created_by_id", user_id), minutes=minutes, **kwargs),
            ),
        ).id

    return _add


@pytest.fixture
def add_simulation_campaign(db, user_id):
    def _add(name, entity_id, *, minutes=0, **kwargs):
        return add_db(
            db,
            SimulationCampaign(
                name=name,
                description=f"{name} description",
                entity_id=entity_id,
                **_auth(kwargs.pop("created_by_id", user_id), minutes=minutes, **kwargs),
            ),
        ).id

    return _add


@pytest.fixture
def workflows(
    db,
    user_id,
    user_2_id,
    circuit,
    root_circuit,
    memodel_id,
    ion_channel_model_id,
    emodel_id,
    brain_region_id,
    ion_channel_modeling_campaign_id,
    add_task_config,
    add_simulation_campaign,
):
    """Create the workflows, and other entities that must not be listed.

    The listed ones are returned by name, ordered by creation date.
    """
    listed = {
        "memodel-build": add_task_config(
            "memodel-build", TaskConfigType.memodel_build__campaign, minutes=1
        ),
        "mesh-extraction": add_task_config(
            "mesh-extraction",
            TaskConfigType.circuit_extraction__campaign,
            minutes=2,
            created_by_id=user_2_id,
        ),
        "sim-microcircuit": add_simulation_campaign("sim-microcircuit", circuit.id, minutes=3),
        "sim-whole-brain": add_simulation_campaign(
            "sim-whole-brain", root_circuit.id, minutes=4, public=True
        ),
        "sim-memodel": add_simulation_campaign("sim-memodel", memodel_id, minutes=5),
        "sim-ion-channel": add_simulation_campaign(
            "sim-ion-channel", ion_channel_model_id, minutes=6
        ),
    }
    # child config, unlisted types, invalid simulated entity type, legacy entity
    add_task_config("memodel-build-config", TaskConfigType.memodel_build__config, minutes=7)
    add_task_config("circuit-sim", TaskConfigType.circuit_simulation__campaign, minutes=8)
    add_task_config("mesh-conversion", TaskConfigType.em_cell_mesh_conversion__config, minutes=8)
    add_simulation_campaign("sim-emodel", emodel_id, minutes=9)
    add_db(
        db,
        SingleNeuronSimulation(
            name="legacy",
            description="legacy",
            seed=1,
            me_model_id=memodel_id,
            brain_region_id=brain_region_id,
            **_auth(user_id, minutes=10),
        ),
    )
    assert ion_channel_modeling_campaign_id
    return {name: str(id_) for name, id_ in listed.items()}


def _names(data):
    return [row["name"] for row in data]


def test_read_many(client, workflows, user_id):
    response = assert_request(client.get, url=ROUTE).json()
    assert response["pagination"] == {"page": 1, "page_size": 30, "total_items": 6}
    assert response["facets"] is None
    data = response["data"]
    assert _names(data) == list(reversed(workflows))

    rows = {row["name"]: row for row in data}
    assert rows["memodel-build"] == {
        "id": workflows["memodel-build"],
        "type": "task_config",
        "workflow_type": "memodel_build__campaign",
        "task_config_type": "memodel_build__campaign",
        "simulated_entity_type": None,
        "scale": None,
        "name": "memodel-build",
        "description": "memodel-build description",
        "lifecycle_status": "active",
        "authorized_project_id": PROJECT_ID,
        "authorized_public": False,
        "creation_date": "2026-01-01T00:01:00Z",
        "update_date": "2026-01-01T00:01:00Z",
        "created_by": rows["memodel-build"]["created_by"],
        "updated_by": rows["memodel-build"]["updated_by"],
        "execution_status_counts": {},
    }
    assert all(row["execution_status_counts"] == {} for row in data)
    assert rows["memodel-build"]["created_by"]["id"] == str(user_id)
    assert rows["memodel-build"]["updated_by"]["id"] == str(user_id)
    assert rows["mesh-extraction"]["workflow_type"] == "circuit_extraction__campaign"
    assert rows["mesh-extraction"]["created_by"]["pref_label"] == "other user"

    sim = rows["sim-microcircuit"]
    assert sim["type"] == "simulation_campaign"
    assert sim["workflow_type"] == "simulation_campaign__circuit__microcircuit"
    assert sim["task_config_type"] is None
    assert sim["simulated_entity_type"] == "circuit"
    assert sim["scale"] == "microcircuit"
    assert sim["description"] == "sim-microcircuit description"
    assert rows["sim-whole-brain"]["workflow_type"] == "simulation_campaign__circuit__whole_brain"
    assert rows["sim-whole-brain"]["scale"] == "whole_brain"
    assert rows["sim-memodel"]["workflow_type"] == "simulation_campaign__memodel"
    assert rows["sim-memodel"]["scale"] is None
    assert rows["sim-ion-channel"]["workflow_type"] == "simulation_campaign__ion_channel_model"
    assert rows["sim-ion-channel"]["simulated_entity_type"] == "ion_channel_model"


def test_pagination(client, workflows):
    names = list(reversed(workflows))
    for page in (1, 2, 3):
        response = assert_request(
            client.get, url=ROUTE, params={"page": page, "page_size": 2}
        ).json()
        assert _names(response["data"]) == names[(page - 1) * 2 : page * 2]
        assert response["pagination"]["total_items"] == 6


def test_authorization(clients, add_task_config):
    add_task_config("private-1", TaskConfigType.memodel_build__campaign, minutes=1)
    add_task_config("public-1", TaskConfigType.memodel_build__campaign, minutes=2, public=True)
    add_task_config(
        "private-2",
        TaskConfigType.memodel_build__campaign,
        minutes=3,
        project_id=UNRELATED_PROJECT_ID,
    )
    add_task_config(
        "public-2",
        TaskConfigType.memodel_build__campaign,
        minutes=4,
        project_id=UNRELATED_PROJECT_ID,
        public=True,
    )

    def names(client, **params):
        return _names(assert_request(client.get, url=ROUTE, params=params).json()["data"])

    assert names(clients.user_1) == ["public-2", "public-1", "private-1"]
    assert names(clients.user_2) == ["public-2", "private-2", "public-1"]
    assert names(clients.no_project) == ["public-2", "public-1"]
    assert names(clients.user_1, with_facets=True) == ["public-2", "public-1", "private-1"]

    facets = assert_request(clients.no_project.get, url=ROUTE, params={"with_facets": True}).json()[
        "facets"
    ]
    assert [(f["label"], f["count"]) for f in facets["workflow_type"]] == [
        ("memodel_build__campaign", 2)
    ]


@pytest.mark.usefixtures("workflows")
def test_filtering(client, subtests):
    # subtests instead of parametrize, to build the workflows fixture once
    cases = [
        ({"name": "sim-memodel"}, ["sim-memodel"]),
        ({"name__in": ["sim-memodel", "memodel-build"]}, ["sim-memodel", "memodel-build"]),
        ({"name__ilike": "%memodel%"}, ["sim-memodel", "memodel-build"]),
        ({"ilike_search": "*extraction desc*"}, ["mesh-extraction"]),
        ({"ilike_search": "*microcircuit*"}, ["sim-microcircuit"]),
        ({"workflow_type": "simulation_campaign__memodel"}, ["sim-memodel"]),
        (
            {
                "workflow_type__in": [
                    "circuit_extraction__campaign",
                    "simulation_campaign__ion_channel_model",
                ]
            },
            ["sim-ion-channel", "mesh-extraction"],
        ),
        ({"workflow_type": "simulation_campaign__circuit__whole_brain"}, ["sim-whole-brain"]),
        (
            {
                "workflow_type__in": [
                    "circuit_extraction__campaign",
                    "simulation_campaign__circuit__microcircuit",
                ]
            },
            ["sim-microcircuit", "mesh-extraction"],
        ),
        ({"created_by__pref_label__in": ["other user"]}, ["mesh-extraction"]),
        ({"created_by__pref_label__ilike": "%other%"}, ["mesh-extraction"]),
        ({"updated_by__pref_label": "other user"}, ["mesh-extraction"]),
        ({"authorized_public": True}, ["sim-whole-brain"]),
        ({"lifecycle_status": "active", "name": "sim-memodel"}, ["sim-memodel"]),
        ({"lifecycle_status__in": ["draft", "disqualified"]}, []),
        ({"creation_date__lte": "2026-01-01T00:02:00Z"}, ["mesh-extraction", "memodel-build"]),
    ]
    for params, expected in cases:
        with subtests.test(params=params):
            data = assert_request(client.get, url=ROUTE, params=params).json()["data"]
            assert _names(data) == expected


def test_filtering_by_id(client, workflows):
    ids = [workflows["sim-memodel"], workflows["memodel-build"]]
    data = assert_request(client.get, url=ROUTE, params={"id__in": ids}).json()["data"]
    assert _names(data) == ["sim-memodel", "memodel-build"]
    data = assert_request(client.get, url=ROUTE, params={"id": ids[0]}).json()["data"]
    assert _names(data) == ["sim-memodel"]


def test_unlisted_circuit_scale(db, client, workflows, root_circuit):
    db.execute(
        sa.update(Circuit).where(Circuit.id == root_circuit.id).values(scale=CircuitScale.system)
    )
    data = assert_request(client.get, url=ROUTE).json()["data"]
    assert "sim-whole-brain" not in _names(data)
    assert len(data) == len(workflows) - 1


def test_lifecycle_status(db, client, workflows):
    db.execute(
        sa.update(Entity)
        .where(Entity.id == uuid.UUID(workflows["memodel-build"]))
        .values(lifecycle_status=EntityLifecycleStatus.draft)
    )
    data = assert_request(client.get, url=ROUTE, params={"lifecycle_status": "draft"}).json()
    assert _names(data["data"]) == ["memodel-build"]
    assert data["data"][0]["lifecycle_status"] == "draft"


@pytest.mark.usefixtures("workflows")
def test_ordering(client, subtests):
    # subtests instead of parametrize, to build the workflows fixture once
    cases = [
        (
            "name",
            [
                "memodel-build",
                "mesh-extraction",
                "sim-ion-channel",
                "sim-memodel",
                "sim-microcircuit",
                "sim-whole-brain",
            ],
        ),
        (
            "-name",
            [
                "sim-whole-brain",
                "sim-microcircuit",
                "sim-memodel",
                "sim-ion-channel",
                "mesh-extraction",
                "memodel-build",
            ],
        ),
        (
            "creation_date",
            [
                "memodel-build",
                "mesh-extraction",
                "sim-microcircuit",
                "sim-whole-brain",
                "sim-memodel",
                "sim-ion-channel",
            ],
        ),
        (
            "-update_date",
            [
                "sim-ion-channel",
                "sim-memodel",
                "sim-whole-brain",
                "sim-microcircuit",
                "mesh-extraction",
                "memodel-build",
            ],
        ),
    ]
    for order_by, expected in cases:
        with subtests.test(order_by=order_by):
            data = assert_request(client.get, url=ROUTE, params={"order_by": order_by}).json()
            assert _names(data["data"]) == expected


@pytest.mark.parametrize(
    "params",
    [
        {"workflow_type": "simulation_campaign__emodel"},
        {"workflow_type__in": ["memodel_build__config"]},
        {"workflow_type": "circuit_simulation__campaign"},
        {"workflow_type": "em_cell_mesh_conversion__config"},
        {"workflow_type": "simulation_campaign__circuit"},
        {"workflow_type": "simulation_campaign__circuit__huge"},
        {"workflow_type": "simulation_campaign__circuit__system"},
        {"scale": "microcircuit"},
        {"order_by": "scale"},
        {"order_by": "workflow_type"},
    ],
)
def test_invalid_params(client, params):
    assert_request(client.get, url=ROUTE, params=params, expected_status_code=422)


@pytest.mark.usefixtures("workflows")
def test_facets(client, user_id):
    response = assert_request(client.get, url=ROUTE, params={"with_facets": True}).json()
    facets = response["facets"]
    assert set(facets) == {"workflow_type", "created_by"}
    assert facets["workflow_type"] == [
        {
            "id": _facet_id("workflow_type", value),
            "label": value,
            "count": 1,
            "type": "workflow_type",
        }
        for value in [
            "circuit_extraction__campaign",
            "memodel_build__campaign",
            "simulation_campaign__circuit__microcircuit",
            "simulation_campaign__circuit__whole_brain",
            "simulation_campaign__ion_channel_model",
            "simulation_campaign__memodel",
        ]
    ]
    assert [(f["id"], f["label"], f["count"]) for f in facets["created_by"]] == [
        (str(user_id), "jd courcol", 5),
        (USER_SUB_ID_2, "other user", 1),
    ]

    # the facets follow the other filters
    facets = assert_request(
        client.get, url=ROUTE, params={"with_facets": True, "created_by__pref_label": "other user"}
    ).json()["facets"]
    assert [(f["label"], f["count"]) for f in facets["workflow_type"]] == [
        ("circuit_extraction__campaign", 1)
    ]
    assert [(f["label"], f["count"]) for f in facets["created_by"]] == [("other user", 1)]


@pytest.mark.usefixtures("workflows")
def test_facets_facet_exclude(client):
    def get(params):
        return assert_request(client.get, url=ROUTE, params={"with_facets": True, **params}).json()

    def counts(facet):
        return [(f["label"], f["count"]) for f in facet]

    # each facet ignores its own excluded filters, the results and the other facets apply them
    response = get(
        {
            "created_by__pref_label__in": ["jd courcol"],
            "workflow_type__in": ["memodel_build__campaign", "circuit_extraction__campaign"],
            "facet_exclude": ["created_by__pref_label__in", "workflow_type__in"],
        }
    )
    assert _names(response["data"]) == ["memodel-build"]
    assert response["pagination"]["total_items"] == 1
    assert counts(response["facets"]["workflow_type"]) == [
        ("memodel_build__campaign", 1),
        ("simulation_campaign__circuit__microcircuit", 1),
        ("simulation_campaign__circuit__whole_brain", 1),
        ("simulation_campaign__ion_channel_model", 1),
        ("simulation_campaign__memodel", 1),
    ]
    assert counts(response["facets"]["created_by"]) == [("jd courcol", 1), ("other user", 1)]

    # a filter not in facet_exclude, e.g. a scope set by the client, applies to every facet
    response = get(
        {
            "workflow_type__in": ["memodel_build__campaign", "simulation_campaign__memodel"],
            "workflow_type": "memodel_build__campaign",
            "facet_exclude": "workflow_type",
        }
    )
    assert _names(response["data"]) == ["memodel-build"]
    assert counts(response["facets"]["workflow_type"]) == [
        ("memodel_build__campaign", 1),
        ("simulation_campaign__memodel", 1),
    ]

    # the deprecated sub_id can be excluded too
    # TODO: remove this case when the deprecated sub_id filters are removed
    response = get({"created_by__sub_id": USER_SUB_ID_2, "facet_exclude": "created_by__sub_id"})
    assert response["pagination"]["total_items"] == 1
    assert counts(response["facets"]["workflow_type"]) == [("circuit_extraction__campaign", 1)]
    assert counts(response["facets"]["created_by"]) == [("jd courcol", 5), ("other user", 1)]


@pytest.mark.parametrize("facet_exclude", ["unknown", "name", "updated_by__pref_label"])
def test_facets_facet_exclude_invalid(client, facet_exclude):
    error = assert_request(
        client.get,
        url=ROUTE,
        params={"with_facets": True, "facet_exclude": facet_exclude},
        expected_status_code=422,
    ).json()
    assert error["error_code"] == "INVALID_REQUEST"
    assert error["details"]["invalid_values"] == [facet_exclude]
    assert "workflow_type__in" in error["details"]["allowed_values"]
    assert "created_by__pref_label" in error["details"]["allowed_values"]


def test_facets_facet_exclude_without_with_facets(client):
    error = assert_request(
        client.get,
        url=ROUTE,
        params={"facet_exclude": "workflow_type"},
        expected_status_code=422,
    ).json()
    assert error["message"] == "`facet_exclude` requires `with_facets=true`"
    assert error["details"] == {"facet_exclude": ["workflow_type"]}


def test_entity_routes_not_shadowed(client, workflows):
    entity_id = workflows["memodel-build"]
    data = assert_request(client.get, url=f"/entity/{entity_id}").json()
    assert data["id"] == entity_id
    data = assert_request(client.get, url="/entity/counts", params={"types": ["circuit"]}).json()
    assert data["circuit"] == 2


@pytest.fixture
def add_execution(db, user_id):
    def _add(model, child_id, status, *, minutes, project_id=PROJECT_ID, public=False, **kwargs):
        return add_db(
            db,
            model(
                status=status,
                used=[db.get(Entity, child_id)],
                **kwargs,
                **_auth(user_id, minutes=minutes, project_id=project_id, public=public),
            ),
        ).id

    return _add


@pytest.fixture
def add_task_execution(add_execution):
    def _add(child_id, status, *, minutes=0, **kwargs):
        return add_execution(
            TaskActivity,
            child_id,
            status,
            minutes=minutes,
            task_activity_type=TaskActivityType.memodel_build__execution,
            **kwargs,
        )

    return _add


@pytest.fixture
def add_asset(db, user_id):
    def _add(entity_id, label, *, status=AssetStatus.CREATED, is_directory=False, parent_id=None):
        path = f"{label}-{uuid.uuid4()}"
        return add_db(
            db,
            Asset(
                path=path,
                full_path=f"private/{entity_id}/{path}",
                status=status,
                is_directory=is_directory,
                content_type=ContentType.directory if is_directory else ContentType.json,
                size=1,
                sha256_digest=None,
                meta={},
                entity_id=entity_id,
                label=label,
                parent_id=parent_id,
                storage_type=StorageType.aws_s3_internal,
                created_by_id=user_id,
                updated_by_id=user_id,
            ),
        ).id

    return _add


@pytest.fixture
def add_simulation(db, user_id, add_asset):
    def _add(campaign_id, circuit_id, *, config_status, **kwargs):
        simulation_id = add_db(
            db,
            Simulation(
                name="simulation",
                description="simulation",
                entity_id=circuit_id,
                simulation_campaign_id=campaign_id,
                scan_parameters={},
                number_neurons=1,
                **_auth(user_id, minutes=0, **kwargs),
            ),
        ).id
        if config_status is not None:
            add_asset(simulation_id, AssetLabel.sonata_simulation_config, status=config_status)
        return simulation_id

    return _add


def _counts(client, **params):
    data = assert_request(client.get, url=ROUTE, params=params).json()["data"]
    return {row["name"]: row["execution_status_counts"] for row in data}


def test_execution_status_counts_of_task_config_campaign(
    client, add_task_config, add_task_execution
):
    campaign_id = add_task_config("campaign", TaskConfigType.memodel_build__campaign, minutes=1)
    add_task_config("no-children", TaskConfigType.memodel_build__campaign, minutes=2)

    def add_child(**kwargs):
        return add_task_config(
            "child", TaskConfigType.memodel_build__config, generator_id=campaign_id, **kwargs
        )

    add_child()
    add_task_execution(add_child(), ActivityStatus.running)
    rerun_done = add_child()
    add_task_execution(rerun_done, ActivityStatus.error, minutes=1)
    add_task_execution(rerun_done, ActivityStatus.done, minutes=2)
    rerun_error = add_child()
    add_task_execution(rerun_error, ActivityStatus.done, minutes=1)
    add_task_execution(rerun_error, ActivityStatus.error, minutes=2)
    # the executions of other projects are counted only if public
    add_task_execution(add_child(), ActivityStatus.done, project_id=UNRELATED_PROJECT_ID)
    add_task_execution(
        add_child(), ActivityStatus.done, project_id=UNRELATED_PROJECT_ID, public=True
    )

    assert _counts(client) == {
        "no-children": {},
        "campaign": {"created": 2, "running": 1, "done": 2, "error": 1},
    }


def test_execution_status_counts_of_simulation_campaign(
    client,
    circuit,
    memodel_id,
    add_simulation_campaign,
    add_simulation,
    add_execution,
    add_asset,
):
    campaign_id = add_simulation_campaign("campaign", circuit.id, minutes=1)
    add_simulation_campaign("no-children", memodel_id, minutes=2)

    def add_child(*, config_status=AssetStatus.CREATED, status=None):
        simulation_id = add_simulation(campaign_id, circuit.id, config_status=config_status)
        for minutes, execution_status in enumerate(status or []):
            add_execution(SimulationExecution, simulation_id, execution_status, minutes=minutes)
        return simulation_id

    add_child()
    # without a downloadable simulation config, a simulation can't run
    add_child(config_status=None)
    add_child(config_status=AssetStatus.UPLOADING)
    add_child(config_status=None, status=[ActivityStatus.done])
    add_asset(add_child(config_status=None), AssetLabel.custom_node_sets)
    # a file in a directory isn't a simulation config, whatever its label
    directory_simulation_id = add_child(config_status=None)
    add_asset(
        directory_simulation_id,
        AssetLabel.sonata_simulation_config,
        parent_id=add_asset(
            directory_simulation_id, AssetLabel.custom_node_sets, is_directory=True
        ),
    )
    add_child(status=[ActivityStatus.done, ActivityStatus.error])
    add_child(status=[ActivityStatus.pending])

    assert _counts(client) == {
        "no-children": {},
        "campaign": {"created": 1, "pending": 1, "done": 1, "error": 5},
    }


def test_execution_status_counts_latest_readable_execution(
    client, add_task_config, add_task_execution
):
    campaign_id = add_task_config("campaign", TaskConfigType.memodel_build__campaign)
    child_id = add_task_config(
        "child", TaskConfigType.memodel_build__config, generator_id=campaign_id
    )
    add_task_execution(child_id, ActivityStatus.done, minutes=1)
    add_task_execution(child_id, ActivityStatus.error, minutes=2, project_id=UNRELATED_PROJECT_ID)

    assert _counts(client) == {"campaign": {"done": 1}}


def test_execution_status_counts_same_creation_date(client, add_task_config, add_task_execution):
    """The execution with the highest id wins, to make the status deterministic."""
    campaign_id = add_task_config("campaign", TaskConfigType.memodel_build__campaign)
    child_id = add_task_config(
        "child", TaskConfigType.memodel_build__config, generator_id=campaign_id
    )
    add_task_execution(child_id, ActivityStatus.error, id=uuid.UUID(int=2))
    add_task_execution(child_id, ActivityStatus.cancelled, id=uuid.UUID(int=3))
    add_task_execution(child_id, ActivityStatus.done, id=uuid.UUID(int=1))

    assert _counts(client) == {"campaign": {"cancelled": 1}}


def test_execution_status_counts_activity_type(
    client,
    circuit,
    add_task_config,
    add_task_execution,
    add_simulation_campaign,
    add_simulation,
    add_execution,
):
    task_campaign_id = add_task_config(
        "task-campaign", TaskConfigType.memodel_build__campaign, minutes=1
    )
    child_id = add_task_config(
        "child", TaskConfigType.memodel_build__config, generator_id=task_campaign_id
    )
    add_task_execution(child_id, ActivityStatus.done, minutes=1)
    add_execution(SimulationExecution, child_id, ActivityStatus.error, minutes=2)

    simulation_campaign_id = add_simulation_campaign("simulation-campaign", circuit.id, minutes=2)
    simulation_id = add_simulation(
        simulation_campaign_id, circuit.id, config_status=AssetStatus.CREATED
    )
    add_execution(SimulationExecution, simulation_id, ActivityStatus.done, minutes=1)
    add_task_execution(simulation_id, ActivityStatus.error, minutes=2)

    assert _counts(client) == {
        "simulation-campaign": {"done": 1},
        "task-campaign": {"done": 1},
    }


def test_execution_status_counts_visibility(
    clients,
    root_circuit,
    add_task_config,
    add_task_execution,
    add_simulation_campaign,
    add_simulation,
    add_execution,
):
    """Only the children and the executions readable in the project of the headers are counted."""
    task_campaign_id = add_task_config(
        "task-campaign", TaskConfigType.memodel_build__campaign, minutes=1, public=True
    )

    def add_task_child(**kwargs):
        return add_task_config(
            "child", TaskConfigType.memodel_build__config, generator_id=task_campaign_id, **kwargs
        )

    add_task_execution(add_task_child(public=True), ActivityStatus.done)
    add_task_child()
    add_task_child(project_id=UNRELATED_PROJECT_ID)

    simulation_campaign_id = add_simulation_campaign(
        "simulation-campaign", root_circuit.id, minutes=2, public=True
    )

    def add_simulation_child(**kwargs):
        return add_simulation(
            simulation_campaign_id, root_circuit.id, config_status=AssetStatus.CREATED, **kwargs
        )

    add_execution(
        SimulationExecution, add_simulation_child(public=True), ActivityStatus.done, minutes=0
    )
    add_simulation_child()
    add_simulation_child(project_id=UNRELATED_PROJECT_ID)

    assert _counts(clients.user_1) == {
        "simulation-campaign": {"created": 1, "done": 1},
        "task-campaign": {"created": 1, "done": 1},
    }
    assert _counts(clients.user_2) == {
        "simulation-campaign": {"created": 2},
        "task-campaign": {"created": 2},
    }
    assert _counts(clients.no_project) == {
        "simulation-campaign": {"created": 1},
        "task-campaign": {"created": 1},
    }


def test_execution_status_counts_without_data(client, add_task_config, add_task_execution):
    campaign_id = add_task_config("campaign", TaskConfigType.memodel_build__campaign)
    add_task_execution(
        add_task_config("child", TaskConfigType.memodel_build__config, generator_id=campaign_id),
        ActivityStatus.done,
    )
    response = assert_request(
        client.get, url=ROUTE, params={"page_size": 0, "with_facets": True}
    ).json()
    assert response["data"] == []
    assert response["pagination"]["total_items"] == 1
