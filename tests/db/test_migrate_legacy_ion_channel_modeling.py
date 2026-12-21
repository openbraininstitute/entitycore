from datetime import UTC, datetime

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.types import EntityType, TaskActivityType, TaskConfigType

from tests.utils import assert_request, upload_entity_asset

REVISION = "665dc1239b19"

SNAPSHOT_TABLES = {
    "entity": "id",
    "activity": "id",
    "ion_channel_modeling_campaign": None,
    "ion_channel_modeling_config": None,
    "ion_channel_recording__ion_channel_modeling_campaign": None,
    "ion_channel_modeling_config_generation": None,
    "ion_channel_modeling_execution": None,
    "task_config": "id",
    "entity__task_config": "task_config_id",
    "task_activity": "id",
    "usage": "usage_activity_id",
    "generation": "generation_activity_id",
    "asset": "entity_id",
}


@pytest.fixture(scope="module")
def migration():
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(REVISION)
    assert script
    return script.module


def _run(db, step):
    with Operations.context(MigrationContext.configure(db.connection())):
        step()


def _snapshot(db, ids):
    snapshot = {}
    for table, column in SNAPSHOT_TABLES.items():
        query = f"SELECT to_jsonb(t) FROM {table} t"  # ruff: ignore[hardcoded-sql-expression]
        if column:
            query += f" WHERE {column}::text = ANY(:ids)"
        rows = db.execute(text(query), {"ids": ids} if column else {}).scalars()
        snapshot[table] = sorted(rows, key=lambda r: str(sorted(r.items())))
    return snapshot


def _backup_table_exists(db, migration):
    return db.execute(text(f"SELECT to_regclass('{migration.BACKUP}') IS NOT NULL")).scalar()


def _campaign(client, name, recording_ids=(), scan_parameters=None):
    return assert_request(
        client.post,
        url="/ion-channel-modeling-campaign",
        json={
            "name": name,
            "description": f"{name} description",
            "scan_parameters": scan_parameters or {},
            "input_recordings": [{"id": str(i)} for i in recording_ids],
        },
    ).json()["id"]


def _config(client, campaign_id, name, scan_parameters=None):
    return assert_request(
        client.post,
        url="/ion-channel-modeling-config",
        json={
            "name": name,
            "description": f"{name} description",
            "ion_channel_modeling_campaign_id": campaign_id,
            "scan_parameters": scan_parameters or {},
        },
    ).json()["id"]


def _activity(client, route, used_ids, generated_ids=(), status="done"):
    return assert_request(
        client.post,
        url=f"/{route}",
        json={
            "start_time": str(datetime.now(UTC)),
            "end_time": str(datetime.now(UTC)),
            "used_ids": [str(i) for i in used_ids],
            "generated_ids": [str(i) for i in generated_ids],
            "status": status,
        },
    ).json()["id"]


def _upload(client, entity_type, entity_id, name, label):
    return upload_entity_asset(
        client,
        entity_type,
        entity_id,
        files={"file": (name, b"{}", "application/json")},
        label=label,
    ).json()


def _read(client, route, id_):
    return assert_request(client.get, url=f"/{route}/{id_}").json()


@pytest.fixture
def legacy(db, client, migration, ion_channel_recording_id_minimal, ion_channel_model_id):
    if db.execute(text("SELECT version_num FROM alembic_version")).scalar() != REVISION:
        pytest.skip("runs the revision's SQL on its own schema; a later revision is at head")
    # the test DB is at head, where the revision already ran on an empty DB
    _run(db, migration.downgrade)
    assert not _backup_table_exists(db, migration)

    recording_id = str(ion_channel_recording_id_minimal)
    linked = _campaign(client, "linked", [recording_id])
    linked_config = _config(client, linked, "linked config")
    _upload(
        client,
        EntityType.ion_channel_modeling_campaign,
        linked,
        "obi_one_scan.json",
        "campaign_generation_config",
    )
    _upload(
        client,
        EntityType.ion_channel_modeling_config,
        linked_config,
        "obi_one_coordinate.json",
        "ion_channel_modeling_generation_config",
    )
    generation = _activity(
        client, "ion-channel-modeling-config-generation", [linked], [linked_config]
    )
    done = _activity(
        client, "ion-channel-modeling-execution", [linked_config], [ion_channel_model_id]
    )
    error = _activity(client, "ion-channel-modeling-execution", [linked_config], status="error")

    unlinked = _campaign(client, "unlinked")
    unlinked_config = _config(client, unlinked, "unlinked config")
    empty = _campaign(client, "empty", [recording_id])
    scanned = _campaign(client, "scanned", scan_parameters={"x": [10, 20]})
    scanned_configs = [_config(client, scanned, f"scanned config {x}", {"x": x}) for x in (10, 20)]
    return {
        "recording": recording_id,
        "model": str(ion_channel_model_id),
        "linked": linked,
        "linked_config": linked_config,
        "generation": generation,
        "done": done,
        "error": error,
        "unlinked": unlinked,
        "unlinked_config": unlinked_config,
        "empty": empty,
        "scanned": scanned,
        "scanned_configs": scanned_configs,
        "all": [
            linked,
            linked_config,
            generation,
            done,
            error,
            unlinked,
            unlinked_config,
            empty,
            scanned,
            *scanned_configs,
        ],
    }


def test_upgrade(db, client, migration, legacy):
    before = _snapshot(db, legacy["all"])
    _run(db, migration.upgrade)
    assert _backup_table_exists(db, migration)

    linked = _read(client, "task-config", legacy["linked"])
    assert linked["task_config_type"] == TaskConfigType.ion_channel_modeling__campaign
    assert linked["meta"] == {"scan_parameters": {}}
    assert linked["task_config_generator_id"] is None
    assert [i["id"] for i in linked["inputs"]] == [legacy["recording"]]
    assert linked["name"] == "linked"

    config = _read(client, "task-config", legacy["linked_config"])
    assert config["task_config_type"] == TaskConfigType.ion_channel_modeling__config
    assert config["meta"] == {"scan_parameters": {}, "scan_multi_dim_index": {}}
    assert config["task_config_generator_id"] == legacy["linked"]
    assert [i["id"] for i in config["inputs"]] == [legacy["recording"]]

    assert _read(client, "task-config", legacy["unlinked"])["inputs"] == []
    assert _read(client, "task-config", legacy["unlinked_config"])["inputs"] == []
    assert [i["id"] for i in _read(client, "task-config", legacy["empty"])["inputs"]] == [
        legacy["recording"]
    ]
    assert [
        _read(client, "task-config", i)["meta"]["scan_multi_dim_index"]
        for i in legacy["scanned_configs"]
    ] == [{"x": 0}, {"x": 1}]

    generation = _read(client, "task-activity", legacy["generation"])
    assert (
        generation["task_activity_type"] == TaskActivityType.ion_channel_modeling__config_generation
    )
    assert [e["id"] for e in generation["used"]] == [legacy["linked"]]
    assert [e["id"] for e in generation["generated"]] == [legacy["linked_config"]]

    done = _read(client, "task-activity", legacy["done"])
    assert done["task_activity_type"] == TaskActivityType.ion_channel_modeling__execution
    assert done["status"] == "done"
    assert [e["id"] for e in done["used"]] == [legacy["linked_config"]]
    assert [e["id"] for e in done["generated"]] == [legacy["model"]]
    error = _read(client, "task-activity", legacy["error"])
    assert error["status"] == "error"
    assert error["generated"] == []

    listed = assert_request(
        client.get,
        url="/task-config",
        params={"task_config_type": TaskConfigType.ion_channel_modeling__campaign},
    ).json()["data"]
    assert {e["id"] for e in listed} == {
        legacy["linked"],
        legacy["unlinked"],
        legacy["empty"],
        legacy["scanned"],
    }

    assets_url = f"/task-config/{legacy['linked']}/assets"
    assets = assert_request(client.get, url=assets_url).json()["data"]
    assert [a["label"] for a in assets] == ["campaign_generation_config"]
    assert_request(
        client.get,
        url=f"{assets_url}/{assets[0]['id']}/download",
        expected_status_code=307,
        follow_redirects=False,
    )
    converted = _upload(
        client,
        EntityType.task_config,
        legacy["linked"],
        "obi_one_scan.migrated.json",
        "task_config",
    )
    assets = assert_request(client.get, url=assets_url).json()["data"]
    assert sorted(a["label"] for a in assets) == ["campaign_generation_config", "task_config"]
    assert_request(client.delete, url=f"{assets_url}/{converted['id']}")

    assert_request(
        client.get,
        url=f"/ion-channel-modeling-campaign/{legacy['linked']}",
        expected_status_code=404,
    )
    legacy_listed = assert_request(client.get, url="/ion-channel-modeling-campaign").json()
    assert legacy_listed["data"] == []

    after = _snapshot(db, legacy["all"])
    assert {e["id"]: e["update_date"] for e in after["entity"]} == {
        e["id"]: e["update_date"] for e in before["entity"]
    }
    assert after["asset"] == before["asset"]
    assert after["usage"] == before["usage"]
    assert after["generation"] == before["generation"]


@pytest.mark.usefixtures("legacy")
def test_upgrade_blocks_legacy_writes(db, migration):
    _run(db, migration.upgrade)
    with db.connection().engine.connect() as other, pytest.raises(DBAPIError, match="lock"):
        other.execute(
            text("LOCK TABLE ion_channel_modeling_execution IN ROW EXCLUSIVE MODE NOWAIT")
        )


def test_downgrade_restores_the_legacy_rows(db, client, migration, legacy):
    before = _snapshot(db, legacy["all"])
    _run(db, migration.upgrade)
    upgraded = _snapshot(db, legacy["all"])

    _run(db, migration.downgrade)
    assert not _backup_table_exists(db, migration)
    assert _snapshot(db, legacy["all"]) == before
    campaign = _read(client, "ion-channel-modeling-campaign", legacy["linked"])
    assert [r["id"] for r in campaign["input_recordings"]] == [legacy["recording"]]

    _run(db, migration.upgrade)
    assert _snapshot(db, legacy["all"]) == upgraded


def test_downgrade_after_deleted_rows(db, clients, migration, legacy):
    _run(db, migration.upgrade)
    for route, id_ in (
        ("task-config", legacy["unlinked_config"]),
        ("task-activity", legacy["error"]),
        ("ion-channel-recording", legacy["recording"]),
    ):
        assert_request(clients.admin.delete, url=f"/admin/{route}/{id_}")

    _run(db, migration.downgrade)
    assert not _backup_table_exists(db, migration)
    after = _snapshot(db, legacy["all"])
    configs = {r["id"] for r in after["ion_channel_modeling_config"]}
    assert legacy["unlinked_config"] not in configs
    assert legacy["linked_config"] in configs
    assert [r["id"] for r in after["ion_channel_modeling_execution"]] == [legacy["done"]]
    assert after["ion_channel_recording__ion_channel_modeling_campaign"] == []


@pytest.mark.parametrize("generator", ["linked", "linked_config"])
def test_downgrade_refused_after_new_config(db, client, migration, legacy, generator):
    _run(db, migration.upgrade)
    assert_request(
        client.post,
        url="/task-config",
        json={
            "name": "new config",
            "description": "made after the migration",
            "task_config_type": TaskConfigType.ion_channel_modeling__config,
            "meta": {},
            "task_config_generator_id": legacy[generator],
            "inputs": [],
        },
    )
    with pytest.raises(DBAPIError, match="downgrade refused"), db.begin_nested():
        _run(db, migration.downgrade)
