import pytest
import sqlalchemy as sa

from app.db import delete_rules
from app.db.model import (
    Activity,
    Entity,
    EntityToTaskConfig,
    IonChannelModelToEModel,
    MEModel,
    TaskActivity,
    TaskConfig,
)
from app.db.types import EntityType
from app.service import entity_delete

from .utils import (
    PROJECT_ID,
    UNRELATED_PROJECT_ID,
    add_db,
    assert_request,
    s3_key_exists,
    upload_entity_asset,
)


def _plan(client, entity_id, expected_status_code=200):
    return assert_request(
        client.get,
        url=f"/entity/{entity_id}/delete-plan",
        expected_status_code=expected_status_code,
    ).json()


def _delete(client, entity_id, fingerprint, expected_status_code=200):
    return assert_request(
        client.delete,
        url=f"/entity/{entity_id}",
        params={"fingerprint": fingerprint},
        expected_status_code=expected_status_code,
    ).json()


def _plan_and_delete(client, entity_id):
    plan = _plan(client, entity_id)
    assert plan["blockers"] == []
    return plan, _delete(client, entity_id, plan["fingerprint"])


def _roles(plan) -> dict[str, str]:
    return {item["id"]: item["role"] for item in plan["items"]}


def _exists(db, model, item_id) -> bool:
    db.expire_all()
    return db.execute(sa.select(model.id).where(model.id == item_id)).first() is not None


def _validation_result(client, entity_id, name="vr", *, public=False):
    return assert_request(
        client.post,
        url="/validation-result",
        json={
            "name": name,
            "description": "",
            "passed": True,
            "validated_entity_id": str(entity_id),
            "authorized_public": public,
        },
    ).json()["id"]


def _task_config(client, task_config_type, *, inputs=(), generator_id=None, name="config"):
    return assert_request(
        client.post,
        url="/task-config",
        json={
            "name": name,
            "description": "",
            "task_config_type": task_config_type,
            "meta": {},
            "inputs": [{"id": str(input_id)} for input_id in inputs],
            "task_config_generator_id": str(generator_id) if generator_id else None,
        },
    ).json()["id"]


def _task_activity(client, task_activity_type, *, used=(), generated=(), status="done"):
    return assert_request(
        client.post,
        url="/task-activity",
        json={
            "task_activity_type": task_activity_type,
            "used_ids": [str(i) for i in used],
            "generated_ids": [str(i) for i in generated],
            "status": status,
        },
    ).json()["id"]


def _task_result(client, name="result"):
    return assert_request(
        client.post,
        url="/task-result",
        json={
            "name": name,
            "description": "",
            "task_result_type": "circuit_extraction__circuit",
        },
    ).json()["id"]


def _upload_pdf(client, entity_type, entity_id) -> str:
    """Upload a figure to the entity and return its storage path."""
    return upload_entity_asset(
        client=client,
        entity_type=entity_type,
        entity_id=entity_id,
        files={"file": ("figure.pdf", b"%PDF-1.4", "application/pdf")},
        label="validation_result_figure",
    ).json()["full_path"]


def test_memodel_with_results(
    db, client, s3, memodel_id, morphology_id, emodel_id, memodel_calibration_result_id
):
    calibration_id = memodel_calibration_result_id
    validation_ids = [_validation_result(client, memodel_id, f"vr-{i}") for i in range(2)]
    unrelated_id = _validation_result(client, morphology_id, "unrelated")
    asset_path = _upload_pdf(client, EntityType.validation_result, validation_ids[0])
    assert s3_key_exists(s3, key=asset_path)

    plan, deleted = _plan_and_delete(client, memodel_id)

    assert _roles(plan) == {
        memodel_id: "selected",
        calibration_id: "dependent",
        validation_ids[0]: "dependent",
        validation_ids[1]: "dependent",
    }
    assert {item["id"] for item in deleted["deleted"]} == set(_roles(plan))
    for item_id in [memodel_id, calibration_id, *validation_ids]:
        assert not _exists(db, Entity, item_id)
    for item_id in [unrelated_id, morphology_id, emodel_id]:
        assert _exists(db, Entity, item_id)
    assert not s3_key_exists(s3, key=asset_path)


def test_generating_run_takes_its_outputs(db, client, memodel_id, emodel_id, morphology_id):
    config_id = _task_config(client, "emodel_optimization__config", inputs=[morphology_id])
    result_id = _task_result(client)
    run_id = _task_activity(
        client,
        "emodel_optimization__execution",
        used=[config_id],
        generated=[memodel_id, emodel_id, result_id],
    )

    plan, _ = _plan_and_delete(client, memodel_id)

    assert _roles(plan) == {
        memodel_id: "selected",
        emodel_id: "output",
        result_id: "output",
        run_id: "run",
    }
    assert not _exists(db, Activity, run_id)
    for item_id in [memodel_id, emodel_id, result_id]:
        assert not _exists(db, Entity, item_id)
    assert _exists(db, Entity, config_id)
    assert _exists(db, Entity, morphology_id)


def test_run_that_changed_the_entity_in_place_is_not_deleted(client, em_cell_mesh):
    config_id = _task_config(client, "em_cell_mesh_conversion__config", inputs=[em_cell_mesh.id])
    result_id = _task_result(client)
    run_id = _task_activity(
        client,
        "em_cell_mesh_conversion__execution",
        used=[config_id],
        generated=[em_cell_mesh.id, result_id],
    )

    plan = _plan(client, em_cell_mesh.id)

    assert run_id not in _roles(plan)
    assert result_id not in _roles(plan)
    assert [b["kind"] for b in plan["blockers"]] == ["workflow_input"]
    assert plan["blockers"][0]["referrer"]["id"] == config_id


def test_dependent_does_not_take_its_generating_run(db, client, memodel_id, emodel_id):
    validation_id = _validation_result(client, memodel_id)
    run_id = _task_activity(
        client,
        "emodel_optimization__execution",
        generated=[memodel_id, emodel_id, validation_id],
    )

    plan, _ = _plan_and_delete(client, validation_id)

    assert _roles(plan) == {validation_id: "selected"}
    assert not _exists(db, Entity, validation_id)
    for item_id in [memodel_id, emodel_id]:
        assert _exists(db, Entity, item_id)
    run = db.get(TaskActivity, run_id)
    assert run is not None
    assert {str(entity.id) for entity in run.generated} == {memodel_id, emodel_id}


def _campaign(client, mesh_id):
    campaign_id = _task_config(
        client, "skeletonization__campaign", inputs=[mesh_id], name="campaign"
    )
    config_id = _task_config(
        client,
        "skeletonization__config",
        inputs=[mesh_id],
        generator_id=campaign_id,
        name="config",
    )
    generation_id = _task_activity(
        client,
        "skeletonization__config_generation",
        used=[campaign_id],
        generated=[config_id],
    )
    return campaign_id, config_id, generation_id


def test_campaign_that_never_ran_is_deleted_with_its_input(db, client, em_cell_mesh):
    campaign_id, config_id, generation_id = _campaign(client, em_cell_mesh.id)

    plan, _ = _plan_and_delete(client, em_cell_mesh.id)

    assert _roles(plan) == {
        str(em_cell_mesh.id): "selected",
        campaign_id: "config",
        config_id: "config",
        generation_id: "run",
    }
    for item_id in [em_cell_mesh.id, campaign_id, config_id]:
        assert not _exists(db, Entity, item_id)
    assert not _exists(db, Activity, generation_id)


def test_campaign_with_outputs_blocks_once(db, client, em_cell_mesh, morphology_id):
    campaign_id, config_id, _ = _campaign(client, em_cell_mesh.id)
    other_config_id = _task_config(
        client,
        "skeletonization__config",
        inputs=[em_cell_mesh.id],
        generator_id=campaign_id,
        name="other config",
    )
    _task_activity(
        client, "skeletonization__execution", used=[config_id], generated=[morphology_id]
    )

    plan = _plan(client, em_cell_mesh.id)

    assert _roles(plan) == {str(em_cell_mesh.id): "selected"}
    assert plan["blockers"] == [
        {
            "kind": "workflow_input",
            "item_id": str(em_cell_mesh.id),
            "referrer": {
                "id": campaign_id,
                "type": "task_config",
                "name": "campaign",
                "hidden": False,
            },
        }
    ]
    error = _delete(client, em_cell_mesh.id, plan["fingerprint"], expected_status_code=409)
    assert error["error_code"] == "ENTITY_DELETE_BLOCKED"
    for item_id in [em_cell_mesh.id, campaign_id, config_id, other_config_id]:
        assert _exists(db, Entity, item_id)


def test_campaign_blocked_by_its_child_config(db, client, em_cell_mesh, morphology_id):
    campaign_id, config_id, generation_id = _campaign(client, em_cell_mesh.id)
    _task_activity(
        client, "skeletonization__execution", used=[config_id], generated=[morphology_id]
    )

    plan = _plan(client, campaign_id)

    assert _roles(plan) == {campaign_id: "selected"}
    assert plan["blockers"] == [
        {
            "kind": "workflow_input",
            "item_id": campaign_id,
            "referrer": {
                "id": config_id,
                "type": "task_config",
                "name": "config",
                "hidden": False,
            },
        }
    ]
    for item_id in [campaign_id, config_id]:
        assert _exists(db, Entity, item_id)
    assert _exists(db, Activity, generation_id)


@pytest.mark.parametrize(("status", "blocked"), [("done", False), ("running", True)])
def test_mesh_conversion(db, client, em_cell_mesh, status, blocked):
    config_id = _task_config(client, "em_cell_mesh_conversion__config", inputs=[em_cell_mesh.id])
    run_id = _task_activity(
        client, "em_cell_mesh_conversion__execution", used=[config_id], status=status
    )

    plan = _plan(client, em_cell_mesh.id)

    assert _roles(plan) == {str(em_cell_mesh.id): "selected", config_id: "config", run_id: "run"}
    if blocked:
        assert plan["blockers"] == [{"kind": "running", "item_id": run_id, "referrer": None}]
        return
    _delete(client, em_cell_mesh.id, plan["fingerprint"])
    assert not _exists(db, Entity, config_id)
    assert not _exists(db, Activity, run_id)


def test_used_by_entity(client, morphology_id, memodel_id, emodel_id):
    plan = _plan(client, morphology_id)

    assert {(b["kind"], b["item_id"], b["referrer"]["id"]) for b in plan["blockers"]} == {
        ("used_by_entity", morphology_id, memodel_id),
        ("used_by_entity", morphology_id, emodel_id),
    }
    assert {b["referrer"]["name"] for b in plan["blockers"]} == {"0"}


def test_hidden_referrer(db, clients, memodel_id, public_morphology_id, public_emodel_id, user_id):
    memodel = db.get(MEModel, memodel_id)
    hidden_ids = [
        add_db(
            db,
            MEModel(
                name=name,
                description="",
                brain_region_id=memodel.brain_region_id,
                species_id=memodel.species_id,
                strain_id=memodel.strain_id,
                morphology_id=public_morphology_id,
                emodel_id=public_emodel_id,
                authorized_public=False,
                authorized_project_id=UNRELATED_PROJECT_ID,
                created_by_id=user_id,
                updated_by_id=user_id,
                validation_status="created",
            ),
        ).id
        for name in ["hidden", "hidden too"]
    ]

    plan = _plan(clients.maintainer_1, public_morphology_id)

    assert [b["referrer"] for b in plan["blockers"]] == [
        {"id": public_emodel_id, "type": "emodel", "name": "name", "hidden": False},
        {"id": None, "type": None, "name": None, "hidden": True},
    ]
    error = _delete(
        clients.maintainer_1, public_morphology_id, plan["fingerprint"], expected_status_code=409
    )
    for answer in [plan, error]:
        for hidden_id in hidden_ids:
            assert str(hidden_id) not in str(answer)
        assert "memodel" not in str(answer)


def test_hidden_item(db, clients, public_em_cell_mesh, user_id):
    config_ids = []
    for name in ["other project config", "another one"]:
        config_id = add_db(
            db,
            TaskConfig(
                name=name,
                description="",
                task_config_type="em_cell_mesh_conversion__config",
                meta={},
                authorized_public=False,
                authorized_project_id=UNRELATED_PROJECT_ID,
                created_by_id=user_id,
                updated_by_id=user_id,
            ),
        ).id
        add_db(db, EntityToTaskConfig(entity_id=public_em_cell_mesh.id, task_config_id=config_id))
        config_ids.append(config_id)

    plan = _plan(clients.maintainer_1, public_em_cell_mesh.id)

    assert _roles(plan) == {str(public_em_cell_mesh.id): "selected"}
    assert plan["hidden_items"] == 2
    assert plan["blockers"] == [{"kind": "not_allowed", "item_id": None, "referrer": None}]
    error = _delete(
        clients.maintainer_1, public_em_cell_mesh.id, plan["fingerprint"], expected_status_code=409
    )
    for answer in [plan, error]:
        for config_id in config_ids:
            assert str(config_id) not in str(answer)
        assert "task_config" not in str(answer)


def test_run_with_other_outputs_blocks(client, em_cell_mesh, morphology_id):
    run_id = _task_activity(
        client, "skeletonization__execution", used=[em_cell_mesh.id], generated=[morphology_id]
    )

    plan = _plan(client, em_cell_mesh.id)

    assert _roles(plan) == {str(em_cell_mesh.id): "selected"}
    assert plan["blockers"] == [
        {
            "kind": "workflow_input",
            "item_id": str(em_cell_mesh.id),
            "referrer": {"id": run_id, "type": "task_activity", "name": None, "hidden": False},
        }
    ]


def test_cascading_link_blocks(db, client, ion_channel_model_id, emodel_id):
    db.add(IonChannelModelToEModel(ion_channel_model_id=ion_channel_model_id, emodel_id=emodel_id))
    db.commit()

    plan = _plan(client, ion_channel_model_id)

    assert [(b["kind"], b["referrer"]["id"]) for b in plan["blockers"]] == [
        ("used_by_entity", emodel_id)
    ]
    _delete(client, ion_channel_model_id, plan["fingerprint"], expected_status_code=409)
    assert db.execute(
        sa.select(IonChannelModelToEModel).where(
            IonChannelModelToEModel.ion_channel_model_id == ion_channel_model_id
        )
    ).first()


def test_permissions(db, clients, memodel_id, public_morphology_id):
    private_id = _validation_result(clients.user_1, memodel_id, "private")
    public_id = _validation_result(clients.user_1, public_morphology_id, "public", public=True)

    member_plan = _plan(clients.user_3, private_id)
    assert member_plan["blockers"] == [
        {"kind": "not_allowed", "item_id": private_id, "referrer": None}
    ]
    _delete(clients.user_3, private_id, member_plan["fingerprint"], expected_status_code=403)
    _plan(clients.user_2, private_id, expected_status_code=404)

    admin_plan = _plan(clients.user_1, public_id)
    assert [b["kind"] for b in admin_plan["blockers"]] == ["not_allowed"]
    assert admin_plan["items"][0]["authorized_public"] is True

    _plan_and_delete(clients.maintainer_1, public_id)
    _plan_and_delete(clients.user_1, private_id)
    assert not _exists(db, Entity, public_id)
    assert not _exists(db, Entity, private_id)


def test_plan_changed(db, client, memodel_id):
    plan = _plan(client, memodel_id)
    validation_id = _validation_result(client, memodel_id)

    error = _delete(client, memodel_id, plan["fingerprint"], expected_status_code=409)

    assert error["error_code"] == "ENTITY_DELETE_PLAN_CHANGED"
    assert validation_id in _roles(error["details"])
    assert error["details"]["fingerprint"] != plan["fingerprint"]
    assert _exists(db, Entity, memodel_id)
    assert _exists(db, Entity, validation_id)


def test_missing_rule_rolls_everything_back(db, client, s3, monkeypatch, memodel_id, morphology_id):
    validation_id = _validation_result(client, morphology_id)
    asset_path = _upload_pdf(client, EntityType.validation_result, validation_id)
    monkeypatch.delitem(delete_rules.DELETE_RULES, ("memodel", "morphology_id"))
    monkeypatch.delitem(delete_rules.DELETE_RULES, ("emodel", "exemplar_morphology_id"))

    plan = _plan(client, morphology_id)
    assert plan["blockers"] == []
    error = _delete(client, morphology_id, plan["fingerprint"], expected_status_code=409)

    assert error["error_code"] == "ENTITY_DELETE_BLOCKED"
    assert error["details"] is None
    assert "constraint" not in str(error)
    assert _exists(db, Entity, morphology_id)
    assert _exists(db, Entity, validation_id)
    assert _exists(db, Entity, memodel_id)
    assert s3_key_exists(s3, key=asset_path)


def test_cycle_rolls_everything_back(db, client, monkeypatch, memodel_id):
    validation_id = _validation_result(client, memodel_id)
    monkeypatch.setattr(
        entity_delete,
        "_pointed_by",
        lambda _db, entities: {item_id: set(entities) - {item_id} for item_id in entities},
    )

    plan = _plan(client, memodel_id)
    error = _delete(client, memodel_id, plan["fingerprint"], expected_status_code=409)

    assert error["error_code"] == "ENTITY_DELETE_BLOCKED"
    for item_id in [memodel_id, validation_id]:
        assert _exists(db, Entity, item_id)


def test_not_found(db, client, memodel_id):
    _plan(client, PROJECT_ID, expected_status_code=404)
    _delete(client, PROJECT_ID, "0" * 64, expected_status_code=404)
    assert_request(
        client.delete,
        url=f"/entity/{memodel_id}",
        expected_status_code=422,
    )
    assert _exists(db, Entity, memodel_id)


def test_too_many_workflows(db, client, monkeypatch, em_cell_mesh, morphology_id):
    for _ in range(3):
        _task_activity(
            client, "skeletonization__execution", used=[em_cell_mesh.id], generated=[morphology_id]
        )
    monkeypatch.setattr(entity_delete, "MAX_SWEEP_ITEMS", 2)

    plan = _plan(client, em_cell_mesh.id)

    assert _roles(plan) == {str(em_cell_mesh.id): "selected"}
    assert plan["blockers"] == [{"kind": "too_many", "item_id": None, "referrer": None}]
    error = _delete(client, em_cell_mesh.id, plan["fingerprint"], expected_status_code=409)
    assert error["error_code"] == "ENTITY_DELETE_BLOCKED"
    assert _exists(db, Entity, em_cell_mesh.id)


def test_too_many(db, client, monkeypatch, memodel_id):
    validation_ids = [_validation_result(client, memodel_id, f"vr-{i}") for i in range(3)]
    monkeypatch.setattr(entity_delete, "MAX_DELETE_ITEMS", 2)

    plan = _plan(client, memodel_id)

    assert plan["blockers"] == [{"kind": "too_many", "item_id": None, "referrer": None}]
    error = _delete(client, memodel_id, plan["fingerprint"], expected_status_code=409)
    assert error["error_code"] == "ENTITY_DELETE_BLOCKED"
    for item_id in [memodel_id, *validation_ids]:
        assert _exists(db, Entity, item_id)
