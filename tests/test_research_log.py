import base64
import hashlib
import json
import mimetypes
import urllib.parse
import uuid
from datetime import datetime
from unittest.mock import Mock

import boto3
import pytest
import requests
import sqlalchemy as sa
from botocore.exceptions import ClientError
from moto.core import enable_iam_authentication

from app.config import settings
from app.db.model import Asset, Derivation, ResearchLog
from app.db.types import (
    AssetLabel,
    AssetStatus,
    ContentType,
    DerivationType,
    EntityType,
    LabelRequirements,
    StorageType,
)
from app.schemas.types import HeaderKey

from .utils import (
    PROJECT_ID,
    assert_request,
    check_admin_create_one,
    check_authorization,
    check_creation_fields,
    check_entity_delete_one,
    check_entity_read_many,
    check_entity_update_one,
    check_missing,
    check_pagination,
    count_db_class,
    upload_entity_asset,
)

ROUTE = "research-log"
ADMIN_ROUTE = "/admin/research-log"


@pytest.fixture
def json_data(research_log_json_data):
    return research_log_json_data


@pytest.fixture
def model(research_log):
    return research_log


@pytest.fixture
def create_id(client, json_data):
    def _create_id(**kwargs):
        return assert_request(client.post, url=ROUTE, json=json_data | kwargs).json()["id"]

    return _create_id


def _assert_read_response(data, json_data):
    assert "id" in data
    assert "authorized_public" in data
    assert "authorized_project_id" in data
    assert "assets" in data
    assert data["name"] == json_data["name"]
    assert data["description"] == json_data["description"]
    assert data["type"] == EntityType.research_log

    check_creation_fields(data)


def _create_derivation(client, *, used_id, generated_id, derivation_type):
    return assert_request(
        client.post,
        url="/derivation",
        json={
            "used_id": str(used_id),
            "generated_id": str(generated_id),
            "derivation_type": derivation_type,
        },
    ).json()


def test_update_one(clients, json_data):
    check_entity_update_one(
        route=ROUTE,
        admin_route=ADMIN_ROUTE,
        clients=clients,
        json_data=json_data,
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


def test_read_many(client, model, json_data):
    data = assert_request(client.get, url=ROUTE).json()["data"]
    assert len(data) == 1
    assert data[0]["id"] == str(model.id)
    _assert_read_response(data[0], json_data)


def test_read_many_search(client, create_id):
    research_log_id = create_id(name="spines analysis", description="spine density per layer")
    create_id(name="other", description="connectivity")

    data = assert_request(client.get, url=ROUTE, params={"search": "spine"}).json()["data"]
    assert [d["id"] for d in data] == [research_log_id]


def test_read_many_check(clients, json_data):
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
        expected_counts_before={ResearchLog: 1},
        expected_counts_after={ResearchLog: 0},
    )


def test_missing(client):
    check_missing(ROUTE, client)


def test_authorization(client_user_1, client_user_2, client_no_project, json_data):
    check_authorization(ROUTE, client_user_1, client_user_2, client_no_project, json_data)


def test_pagination(client, create_id):
    check_pagination(ROUTE, client, create_id)


def test_upload_document(client, model):
    response = upload_entity_asset(
        client,
        entity_type=EntityType.research_log,
        entity_id=model.id,
        files={"file": ("log.md", b"# Research log\n", "text/markdown")},
        label=AssetLabel.research_log_document,
    )
    data = response.json()
    assert data["label"] == AssetLabel.research_log_document
    assert data["content_type"] == ContentType.markdown
    assert data["path"] == "log.md"


def test_upload_document_with_invalid_content_type(client, model):
    response = upload_entity_asset(
        client,
        entity_type=EntityType.research_log,
        entity_id=model.id,
        files={"file": ("log.txt", b"Research log", "text/plain")},
        label=AssetLabel.research_log_document,
        expected_status=422,
    )
    assert response.json()["error_code"] == "ASSET_INVALID_SCHEMA"


def test_upload_files_directory(client, model):
    data = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/directory/upload",
        json={
            "files": ["figures/fig1.png", "data/table.csv"],
            "meta": None,
            "label": AssetLabel.research_log_files,
            "directory_name": "files",
        },
    ).json()
    assert data["asset"]["is_directory"] is True
    assert data["asset"]["label"] == AssetLabel.research_log_files
    assert set(data["files"]) == {"figures/fig1.png", "data/table.csv"}


def _files_directory(client, model) -> dict:
    return assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/directory/upload",
        json={
            "files": ["figures/fig1.png"],
            "meta": None,
            "label": AssetLabel.research_log_files,
            "directory_name": "files",
        },
    ).json()["asset"]


def _file(path: str, content: bytes = b"x") -> dict:
    return {
        "path": path,
        "size": len(content),
        "sha256_digest": hashlib.sha256(content).hexdigest(),
    }


def test_add_files_to_directory(clients, model, s3, s3_internal_bucket):
    client = clients.user_1
    directory = _files_directory(client, model)
    s3.put_object(
        Bucket=s3_internal_bucket, Key=f"{directory['full_path']}/figures/fig1.png", Body=b"png"
    )
    add_url = f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add"

    data = assert_request(
        client.post,
        url=add_url,
        json={"files": [_file("figures/fig2.png"), _file("results/rates.csv")]},
    ).json()
    assert data["asset"]["id"] == directory["id"]
    assert set(data["files"]) == {"figures/fig2.png", "results/rates.csv"}
    assert f"{directory['full_path']}/results/rates.csv" in data["files"]["results/rates.csv"]
    query = urllib.parse.parse_qs(urllib.parse.urlparse(data["files"]["results/rates.csv"]).query)
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]

    s3.put_object(
        Bucket=s3_internal_bucket, Key=f"{directory['full_path']}/results/rates.csv", Body=b"a,b"
    )
    listed = assert_request(client.get, url=f"{ROUTE}/{model.id}/assets/{directory['id']}/list")
    assert set(listed.json()["files"]) == {"figures/fig1.png", "results/rates.csv"}

    error = assert_request(
        client.post,
        url=add_url,
        json={"files": [_file("figures/fig3.png"), _file("figures/fig1.png")]},
        expected_status_code=409,
    ).json()
    assert error["error_code"] == "ASSET_DIRECTORY_FILE_DUPLICATED"
    assert error["details"] == {"existing": ["figures/fig1.png"]}

    document = upload_entity_asset(
        client,
        entity_type=EntityType.research_log,
        entity_id=model.id,
        files={"file": ("log.md", b"# Research log\n", "text/markdown")},
        label=AssetLabel.research_log_document,
    ).json()
    error = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{document['id']}/directory/add",
        json={"files": [_file("x.png")]},
        expected_status_code=422,
    ).json()
    assert error["error_code"] == "ASSET_NOT_A_DIRECTORY"

    assert_request(
        clients.user_2.post, url=add_url, json={"files": [_file("x.png")]}, expected_status_code=404
    )


def test_add_files_upload_is_enforced_by_s3(client, model, s3, s3_internal_bucket):
    directory = _files_directory(client, model)
    add_url = f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add"
    content = b"\x89PNG plot"
    file = _file("figures/rate.png", content)

    data = assert_request(client.post, url=add_url, json={"files": [file]}).json()
    checksum = base64.b64encode(bytes.fromhex(file["sha256_digest"])).decode()
    assert data["headers"] == {
        "figures/rate.png": {
            "If-None-Match": "*",
            "Content-Length": str(len(content)),
            "Content-Type": "image/png",
            "Content-Disposition": "inline; filename*=UTF-8''rate.png",
            "x-amz-checksum-sha256": checksum,
        }
    }
    signed = urllib.parse.parse_qs(urllib.parse.urlparse(data["files"]["figures/rate.png"]).query)
    assert signed["X-Amz-SignedHeaders"] == [
        "content-disposition;content-length;content-type;host;if-none-match;x-amz-checksum-sha256"
    ]
    assert signed["X-Amz-Expires"] == ["900"]

    url, headers = data["files"]["figures/rate.png"], data["headers"]["figures/rate.png"]
    assert requests.put(url, data=content, headers=headers, timeout=10).status_code == 200
    again = requests.put(url, data=content, headers=headers, timeout=10)
    assert again.status_code == 412
    key = f"{directory['full_path']}/figures/rate.png"
    stored = s3.get_object(Bucket=s3_internal_bucket, Key=key)
    assert stored["Body"].read() == content
    assert stored["ContentType"] == "image/png"
    assert stored["ContentDisposition"] == "inline; filename*=UTF-8''rate.png"

    error = assert_request(
        client.post, url=add_url, json={"files": [file]}, expected_status_code=409
    ).json()
    assert error["details"] == {"existing": ["figures/rate.png"]}

    for files in [
        [_file("a.png"), _file("a.png", b"y")],
        ["a.png"],
        [{**_file("a.png"), "sha256_digest": "abc"}],
        [{**_file("a.png"), "size": -1}],
        [_file(f"f{i}.png") for i in range(settings.DIRECTORY_ADD_FILES_MAX + 1)],
        [_file("a"), _file("a/b.png")],
        [_file("a\x00b.png")],
        [_file("a\nb.png")],
        [_file("x" * 1024)],
    ]:
        assert_request(client.post, url=add_url, json={"files": files}, expected_status_code=422)


def test_add_files_to_a_multipart_directory(clients, model, s3, s3_internal_bucket):
    client = clients.user_1
    initiated = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/directory/multipart-upload/initiate",
        json={
            "directory_name": "files",
            "label": AssetLabel.research_log_files,
            "files": [{**_file("a.png", b"a"), "filename": "a.png", "filesize": 1}],
        },
    ).json()
    directory, child = initiated["asset"], initiated["files"][0]
    add_url = f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add"
    error = assert_request(
        client.post, url=add_url, json={"files": [_file("b.png")]}, expected_status_code=409
    ).json()
    assert error["message"] == "The directory is still uploading"
    part_url = child["upload_meta"]["parts"][0]["url"]
    assert requests.put(part_url, data=b"a", timeout=10).status_code == 200
    assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/multipart-upload/complete",
    )

    data = assert_request(client.post, url=add_url, json={"files": [_file("b.png", b"b")]}).json()
    response = requests.put(
        data["files"]["b.png"], data=b"b", headers=data["headers"]["b.png"], timeout=10
    )
    assert response.status_code == 200

    listed = assert_request(client.get, url=f"{ROUTE}/{model.id}/assets/{directory['id']}/list")
    assert set(listed.json()["files"]) == {"a.png", "b.png"}

    assert_request(clients.admin.post, url=f"/admin/publish-project/{PROJECT_ID}?dry_run=false")
    public = assert_request(
        clients.admin.get, url=f"{ADMIN_ROUTE}/{model.id}/assets/{directory['id']}"
    ).json()["full_path"]
    keys = s3.list_objects_v2(Bucket=s3_internal_bucket, Prefix=f"{public}/")["Contents"]
    assert {k["Key"] for k in keys} == {f"{public}/a.png", f"{public}/b.png"}

    assert_request(clients.admin.delete, url=f"{ADMIN_ROUTE}/{model.id}/assets/{directory['id']}")
    assert "Contents" not in s3.list_objects_v2(Bucket=s3_internal_bucket, Prefix=public)


def test_add_files_refuses_paths_that_clash_with_folders(client, model, s3, s3_internal_bucket):
    directory = _files_directory(client, model)
    s3.put_object(
        Bucket=s3_internal_bucket, Key=f"{directory['full_path']}/figures/fig1.png", Body=b"png"
    )
    add_url = f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add"

    for path in ["figures", "figures/fig1.png/x"]:
        error = assert_request(
            client.post,
            url=add_url,
            json={"files": [_file(path), _file("ok.png")]},
            expected_status_code=409,
        ).json()
        assert error["details"] == {"existing": [path]}


def test_add_files_to_public_entity(db, client, model):
    directory = _files_directory(client, model)
    model.authorized_public = True
    db.commit()

    error = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add",
        json={"files": [_file("x.png")]},
        expected_status_code=403,
    ).json()

    assert error["error_code"] == "ENTITY_FORBIDDEN"


def test_add_files_when_s3_check_fails(client, model, monkeypatch):
    directory = _files_directory(client, model)

    def fail(*_args, **_kwargs):
        raise ClientError({"Error": {"Code": "400"}}, "HeadObject")

    monkeypatch.setattr("app.service.asset.check_object", fail)

    error = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add",
        json={"files": [_file("x.png")]},
        expected_status_code=502,
    ).json()

    assert error["error_code"] == "GENERIC_ERROR"


def test_add_files_when_signing_fails(client, model, monkeypatch):
    directory = _files_directory(client, model)

    def fail(*_args, **_kwargs):
        raise ClientError({"Error": {"Code": "500"}}, "PutObject")

    monkeypatch.setattr("app.service.asset.generate_presigned_put_url_for_bytes", fail)

    error = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add",
        json={"files": [_file("x.png")]},
        expected_status_code=422,
    ).json()

    assert error["error_code"] == "S3_CANNOT_CREATE_PRESIGNED_URL"


def test_add_files_to_open_storage_directory(client, model, s3, s3_open_bucket):
    s3.put_object(Bucket=s3_open_bucket, Key="open/data/a.csv", Body=b"a")
    directory = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/register",
        json={
            "path": "files",
            "full_path": "open/data",
            "is_directory": True,
            "content_type": "application/vnd.directory",
            "label": AssetLabel.research_log_files,
            "storage_type": "aws_s3_open",
        },
        expected_status_code=201,
    ).json()
    error = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add",
        json={"files": [_file("b.csv")]},
        expected_status_code=409,
    ).json()
    assert error["error_code"] == "ASSET_NOT_APPENDABLE"
    assert error["message"] == "Files can be added only to a directory on internal storage"


@pytest.mark.parametrize(
    ("path", "content_type", "disposition"),
    [
        ("fig.png", "image/png", "inline"),
        ("doc.pdf", "application/pdf", "inline"),
        ("notes.md", "text/markdown", "inline"),
        ("page.html", "text/html", "attachment"),
        ("logo.svg", "image/svg+xml", "attachment"),
        ("app.js", "text/javascript", "attachment"),
        ("data.bin", "application/octet-stream", "attachment"),
    ],
)
def test_add_files_shows_only_safe_types_inline(client, model, path, content_type, disposition):
    directory = _files_directory(client, model)

    data = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add",
        json={"files": [_file(path)]},
    ).json()

    assert data["headers"][path]["Content-Type"] == content_type
    assert data["headers"][path]["Content-Disposition"] == (
        f"{disposition}; filename*=UTF-8''{path}"
    )


def test_add_files_ignores_the_host_mime_types(client, model, monkeypatch):
    # the host's mime.types must not change the type
    monkeypatch.setattr(mimetypes, "guess_type", lambda *_args, **_kwargs: ("text/html", None))
    directory = _files_directory(client, model)

    data = assert_request(
        client.post,
        url=f"{ROUTE}/{model.id}/assets/{directory['id']}/directory/add",
        json={"files": [_file("fig.png")]},
    ).json()

    assert data["headers"]["fig.png"]["Content-Type"] == "image/png"


def _upload_document(client, model, content: bytes = b"# Log\n") -> dict:
    return upload_entity_asset(
        client,
        entity_type=EntityType.research_log,
        entity_id=model.id,
        files={"file": ("log.md", content, "text/markdown")},
        label=AssetLabel.research_log_document,
    ).json()


def _replace(client, url: str, content: bytes, if_match: str | None, expected: int = 200):
    return assert_request(
        client.put,
        url=url,
        files={"file": ("log.md", content, "text/markdown")},
        headers={} if if_match is None else {HeaderKey.if_match: if_match},
        expected_status_code=expected,
    )


def test_replace_document(clients, model, s3, s3_internal_bucket):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    new_content = b"# Log\n\nResting potential **-68 mV**.\n"

    response = _replace(clients.admin, url, new_content, f'"{first["sha256_digest"].upper()}"')
    replaced = response.json()
    assert replaced["id"] == first["id"]
    assert replaced["path"] == first["path"]
    assert replaced["full_path"] == first["full_path"]
    assert replaced["size"] == len(new_content)
    assert replaced["sha256_digest"] == hashlib.sha256(new_content).hexdigest()
    assert replaced["creation_date"] == first["creation_date"]
    assert datetime.fromisoformat(replaced["update_date"]) > datetime.fromisoformat(
        first["update_date"]
    )
    assert response.headers[HeaderKey.etag] == f'"{replaced["sha256_digest"]}"'
    head = s3.head_object(Bucket=s3_internal_bucket, Key=first["full_path"])
    assert head["ContentType"] == "text/markdown"
    body = s3.get_object(Bucket=s3_internal_bucket, Key=first["full_path"])["Body"].read()
    assert body == new_content
    saved = assert_request(clients.admin.get, url=url).json()
    assert saved["sha256_digest"] == replaced["sha256_digest"]

    error = assert_request(
        clients.admin.put,
        url=url,
        files={"file": ("log.json", b"{}", "application/json")},
        headers={HeaderKey.if_match: replaced["sha256_digest"]},
        expected_status_code=422,
    ).json()
    assert error["error_code"] == "ASSET_INVALID_CONTENT_TYPE"

    folder = assert_request(
        clients.user_1.post,
        url=f"{ROUTE}/{model.id}/assets/directory/upload",
        json={
            "files": ["a.png"],
            "meta": None,
            "label": AssetLabel.research_log_files,
            "directory_name": "files",
        },
    ).json()["asset"]
    error = _replace(
        clients.admin,
        f"{ADMIN_ROUTE}/{model.id}/assets/{folder['id']}",
        new_content,
        "0" * 64,
        409,
    ).json()
    assert error["error_code"] == "ASSET_NOT_REPLACEABLE"
    assert error["message"] == "A directory cannot be replaced"

    _replace(clients.user_1, url, b"x", replaced["sha256_digest"], 403)
    _replace(
        clients.admin,
        f"{ADMIN_ROUTE}/{model.id}/assets/00000000-0000-0000-0000-000000000000",
        b"x",
        replaced["sha256_digest"],
        404,
    )
    body = s3.get_object(Bucket=s3_internal_bucket, Key=first["full_path"])["Body"].read()
    assert body == new_content


def test_replace_document_needs_the_version_read(clients, model, s3, s3_internal_bucket):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"

    alice = _replace(clients.admin, url, b"# Log\n\nAlice\n", first["sha256_digest"]).json()
    error = _replace(clients.admin, url, b"# Log\n\nBob\n", first["sha256_digest"], 412).json()
    assert error["error_code"] == "ASSET_VERSION_MISMATCH"
    assert error["details"] == {"sha256_digest": alice["sha256_digest"]}
    body = s3.get_object(Bucket=s3_internal_bucket, Key=first["full_path"])["Body"].read()
    assert body == b"# Log\n\nAlice\n"

    assert _replace(clients.admin, url, b"x", None, 422).json()["error_code"] == "INVALID_REQUEST"
    for bad in [f'W/"{alice["sha256_digest"]}"', "*", f"{alice['sha256_digest']}, abc", "abc"]:
        assert _replace(clients.admin, url, b"x", bad, 422).json()["error_code"] == (
            "INVALID_REQUEST"
        )
    saved = assert_request(clients.admin.get, url=url).json()
    assert saved["sha256_digest"] == alice["sha256_digest"]


def test_replace_document_with_an_empty_file(clients, model, s3, s3_internal_bucket):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"

    cleared = _replace(clients.admin, url, b"", first["sha256_digest"]).json()

    assert cleared["size"] == 0
    assert cleared["sha256_digest"] == hashlib.sha256(b"").hexdigest()
    body = s3.get_object(Bucket=s3_internal_bucket, Key=first["full_path"])["Body"].read()
    assert body == b""


def test_replace_document_of_a_public_log(db, clients, model, s3, s3_internal_bucket):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    model.authorized_public = True
    db.commit()

    error = _replace(clients.admin, url, b"# changed\n", first["sha256_digest"], 403).json()

    assert error["error_code"] == "ENTITY_FORBIDDEN"
    body = s3.get_object(Bucket=s3_internal_bucket, Key=first["full_path"])["Body"].read()
    assert body == b"# Log\n"


def test_replace_document_heals_after_a_failed_transaction(
    clients, model, s3, s3_internal_bucket, monkeypatch
):
    first = _upload_document(clients.user_1, model, b"# old\n")
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    key = first["full_path"]

    def fail_after_the_s3_write(*_args, **_kwargs):
        msg = "database down"
        raise RuntimeError(msg)

    with monkeypatch.context() as patched:
        patched.setattr("app.service.asset.get_or_create_user", fail_after_the_s3_write)
        with pytest.raises(RuntimeError, match="database down"):
            _replace(clients.admin, url, b"# new\n", first["sha256_digest"])
    assert s3.get_object(Bucket=s3_internal_bucket, Key=key)["Body"].read() == b"# new\n"
    saved = assert_request(clients.admin.get, url=url).json()
    assert saved["sha256_digest"] == first["sha256_digest"]

    replaced = _replace(clients.admin, url, b"# newer\n", first["sha256_digest"]).json()
    assert replaced["sha256_digest"] == hashlib.sha256(b"# newer\n").hexdigest()
    assert s3.get_object(Bucket=s3_internal_bucket, Key=key)["Body"].read() == b"# newer\n"


def test_replace_document_while_uploading(db, clients, model):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    db.execute(sa.update(Asset).where(Asset.id == first["id"]).values(status=AssetStatus.UPLOADING))
    db.commit()

    error = _replace(clients.admin, url, b"# x\n", first["sha256_digest"], 409).json()

    assert error["error_code"] == "ASSET_UPLOAD_INCOMPLETE"


def test_replace_document_when_s3_fails(clients, model, monkeypatch):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    monkeypatch.setattr("app.service.asset.upload_to_s3_single_part", lambda *_a, **_k: None)

    _replace(clients.admin, url, b"# x\n", first["sha256_digest"], 500)

    saved = assert_request(clients.admin.get, url=url).json()
    assert saved["sha256_digest"] == first["sha256_digest"]


def test_replace_document_when_deleting_the_previous_version_fails(
    clients, model, s3, s3_internal_bucket, monkeypatch
):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    monkeypatch.setattr("app.service.asset.delete_version", lambda *_a, **_k: False)

    replaced = _replace(clients.admin, url, b"# x\n", first["sha256_digest"]).json()

    # The new content counts; only the previous version stays behind.
    saved = assert_request(clients.admin.get, url=url).json()
    assert saved["sha256_digest"] == replaced["sha256_digest"]
    versions = s3.list_object_versions(Bucket=s3_internal_bucket, Prefix=first["full_path"])
    assert len(versions["Versions"]) == 2


def test_replace_document_when_s3_cannot_be_read(
    clients, model, s3, s3_internal_bucket, monkeypatch
):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    denied = ClientError({"Error": {"Code": "403"}}, "HeadObject")
    monkeypatch.setattr("app.service.asset.current_version_id", Mock(side_effect=denied))

    _replace(clients.admin, url, b"# x\n", first["sha256_digest"], 500)

    saved = assert_request(clients.admin.get, url=url).json()
    assert saved["sha256_digest"] == first["sha256_digest"]
    body = s3.get_object(Bucket=s3_internal_bucket, Key=first["full_path"])["Body"].read()
    assert body == b"# Log\n"


def test_publish_after_a_replace_leaves_no_old_text(clients, model, s3, s3_internal_bucket):
    first = _upload_document(clients.user_1, model, b"# secret v1\n")
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    _replace(clients.admin, url, b"# v2\n", first["sha256_digest"])

    assert_request(clients.admin.post, url=f"/admin/publish-project/{PROJECT_ID}?dry_run=false")

    versions = s3.list_object_versions(Bucket=s3_internal_bucket, Prefix=first["full_path"])
    assert versions.get("Versions", []) == []
    public = assert_request(clients.admin.get, url=url).json()["full_path"]
    assert s3.get_object(Bucket=s3_internal_bucket, Key=public)["Body"].read() == b"# v2\n"


def test_replace_and_publish_with_the_task_role_policy(
    clients, model, s3, s3_internal_bucket, monkeypatch
):
    # The S3 actions of entitycore's task role in AWS: no ListBucketVersions.
    actions = [
        "s3:AbortMultipartUpload",
        "s3:PutObject",
        "s3:GetObject",
        "s3:DeleteObject",
        "s3:DeleteObjectVersion",
        "s3:ListBucket",
    ]
    bucket = f"arn:aws:s3:::{s3_internal_bucket}"
    policy = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": actions, "Resource": [bucket, f"{bucket}/*"]}],
    }
    iam = boto3.client("iam")
    user = f"entitycore-task-{uuid.uuid4().hex[:8]}"
    iam.create_user(UserName=user)
    iam.put_user_policy(UserName=user, PolicyName="s3-access", PolicyDocument=json.dumps(policy))
    key = iam.create_access_key(UserName=user)["AccessKey"]
    task_s3 = boto3.client(
        "s3", aws_access_key_id=key["AccessKeyId"], aws_secret_access_key=key["SecretAccessKey"]
    )
    monkeypatch.setattr("app.dependencies.s3.get_s3_client", lambda _storage: task_s3)
    first = _upload_document(clients.user_1, model, b"# secret v1\n")
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"

    with enable_iam_authentication():
        second = _replace(clients.admin, url, b"# v2\n", first["sha256_digest"]).json()
        _replace(clients.admin, url, b"# v3\n", second["sha256_digest"])
        assert_request(clients.admin.post, url=f"/admin/publish-project/{PROJECT_ID}?dry_run=false")

    versions = s3.list_object_versions(Bucket=s3_internal_bucket, Prefix=first["full_path"])
    assert versions.get("Versions", []) == []
    public = assert_request(clients.admin.get, url=url).json()["full_path"]
    assert s3.get_object(Bucket=s3_internal_bucket, Key=public)["Body"].read() == b"# v3\n"


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"sha256_digest": None}, "The asset has no sha256_digest to compare with If-Match"),
        (
            {"storage_type": StorageType.aws_s3_open},
            "Only an asset on internal storage can be replaced",
        ),
    ],
)
def test_replace_document_not_replaceable(db, clients, model, values, message):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    db.execute(sa.update(Asset).where(Asset.id == first["id"]).values(**values))
    db.commit()

    error = _replace(clients.admin, url, b"# x\n", first["sha256_digest"], 409).json()

    assert error["error_code"] == "ASSET_NOT_REPLACEABLE"
    assert error["message"] == message


def test_replace_document_needs_one_if_match(clients, model):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    digest = first["sha256_digest"]

    for headers in [
        [(HeaderKey.if_match, "0" * 64), (HeaderKey.if_match, digest)],
        [(HeaderKey.if_match, f'"{digest}')],
        [(HeaderKey.if_match, f'{digest}"')],
    ]:
        response = clients.admin.put(
            url, files={"file": ("log.md", b"# x\n", "text/markdown")}, headers=headers
        )
        assert response.status_code == 422, headers


def test_replace_needs_the_matching_requirement_to_opt_in(clients, model, monkeypatch):
    first = _upload_document(clients.user_1, model)
    url = f"{ADMIN_ROUTE}/{model.id}/assets/{first['id']}"
    requirements = [
        LabelRequirements(content_type=ContentType.json, is_directory=False, is_replaceable=True),
        LabelRequirements(content_type=ContentType.markdown, is_directory=False),
    ]
    monkeypatch.setattr(
        "app.service.asset.allowed_asset_labels_for",
        lambda _entity: {AssetLabel.research_log_document: requirements},
    )

    error = _replace(clients.admin, url, b"# x\n", first["sha256_digest"], 409).json()

    assert error["error_code"] == "ASSET_NOT_REPLACEABLE"
    assert error["message"] == (
        "Label research_log_document doesn't allow replacing text/markdown files"
    )


def test_derivations(db, client, model, root_circuit, circuit):
    # root_circuit is a public input, circuit is a private output of the same project
    _create_derivation(
        client,
        used_id=root_circuit.id,
        generated_id=model.id,
        derivation_type=DerivationType.research_log_input,
    )
    _create_derivation(
        client,
        used_id=circuit.id,
        generated_id=model.id,
        derivation_type=DerivationType.research_log_output,
    )

    def _linked_ids(url, expand):
        data = assert_request(client.get, url=url, params={"expand": expand}).json()
        direction, _, _ = expand.partition(":")
        side = "used" if direction == "generated_from_derivations" else "generated"
        return [d[side]["id"] for d in data[direction]]

    # from the ResearchLog
    url = f"{ROUTE}/{model.id}"
    assert _linked_ids(url, "generated_from_derivations:research_log_input") == [
        str(root_circuit.id)
    ]
    assert _linked_ids(url, "generated_from_derivations:research_log_output") == [str(circuit.id)]

    # from the linked entities
    assert _linked_ids(f"/circuit/{root_circuit.id}", "used_by_derivations:research_log_input") == [
        str(model.id)
    ]
    assert _linked_ids(f"/circuit/{circuit.id}", "used_by_derivations:research_log_output") == [
        str(model.id)
    ]

    # search the ResearchLogs that used an entity
    data = assert_request(
        client.get,
        url=ROUTE,
        params={
            "generated_derivation__used_id": str(root_circuit.id),
            "generated_derivation__derivation_type": DerivationType.research_log_input,
        },
    ).json()["data"]
    assert [d["id"] for d in data] == [str(model.id)]

    # deleting the ResearchLog deletes the derivations, but not the linked entities
    assert count_db_class(db, Derivation) == 2
    assert_request(client.delete, url=f"{ROUTE}/{model.id}")
    assert count_db_class(db, Derivation) == 0
    assert_request(client.get, url=f"/circuit/{root_circuit.id}")
    assert_request(client.get, url=f"/circuit/{circuit.id}")


@pytest.mark.parametrize(
    "derivation_type", [DerivationType.research_log_input, DerivationType.research_log_output]
)
def test_derivation_generated_must_be_research_log(client, model, circuit, derivation_type):
    data = assert_request(
        client.post,
        url="/derivation",
        json={
            "used_id": str(model.id),
            "generated_id": str(circuit.id),
            "derivation_type": derivation_type,
        },
        expected_status_code=422,
    ).json()
    assert data["error_code"] == "INVALID_REQUEST"
    assert "requires generated entity type" in data["details"][0]
