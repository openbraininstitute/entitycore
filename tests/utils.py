import functools
import json
import operator
import os
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from unittest.mock import ANY
from uuid import UUID

import botocore.exceptions
import httpx2
import sqlalchemy as sa
from httpx2 import Headers
from pydantic import TypeAdapter
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.config import storages
from app.db.model import (
    Annotation,
    BrainRegion,
    BrainRegionHierarchy,
    CellMorphology,
    Contribution,
    DataMaturityAnnotationBody,
    ElectricalCellRecording,
    ElectricalRecordingStimulus,
    EmbeddingMixin,
    Entity,
    ETypeClass,
    ETypeClassification,
    IonChannelModelingCampaign,
    IonChannelRecording,
    MeasurementAnnotation,
    MTypeClass,
    MTypeClassification,
    Person,
    SkeletonizationCampaign,
    SkeletonizationConfig,
    Species,
    Strain,
    Subject,
)
from app.db.types import (
    EntityLifecycleStatus,
    EntityType,
    ExecutorType,
    StorageType,
    ValidationOutcome,
)
from app.db.utils import RESOURCE_TYPE_TO_CLASS
from app.errors import ApiErrorCode, AuthErrorReason
from app.routers.asset import EntityRoute
from app.types import ResourceRoute
from app.utils.routers import route_to_type
from app.utils.uuid import create_uuid

DateTimeAdapter = TypeAdapter(datetime)

TEST_DATA_DIR = Path(__file__).parent / "data"
SERVICE_DIR = Path(__file__).parents[1] / "app" / "service"

ADMIN_SUB_ID = "00000000-0000-0000-0000-000000000000"
USER_SUB_ID_1 = "00000000-0000-0000-0000-000000000001"
USER_SUB_ID_2 = "00000000-0000-0000-0000-000000000002"
USER_SUB_ID_3 = "00000000-0000-0000-0000-000000000002"
ADMIN_NOT_MEMBER_SUB_ID = "00000000-0000-0000-0000-000000000004"

TOKEN_ADMIN = "I'm admin"  # ruff:ignore[hardcoded-password-string]
TOKEN_USER_1 = "I'm user 1"  # ruff:ignore[hardcoded-password-string]
TOKEN_USER_2 = "I'm user 2"  # ruff:ignore[hardcoded-password-string]
TOKEN_USER_3 = "I'm user 3"  # ruff:ignore[hardcoded-password-string]
TOKEN_MAINTAINER_1 = "I'm maintainer 1"  # ruff:ignore[hardcoded-password-string]
TOKEN_MAINTAINER_2 = "I'm maintainer 2"  # ruff:ignore[hardcoded-password-string]
TOKEN_MAINTAINER_3 = "I'm maintainer 3"  # ruff:ignore[hardcoded-password-string]
TOKEN_USER_1_TWO_PROJECTS = "I'm user 1 two projects"  # ruff:ignore[hardcoded-password-string]
TOKEN_ADMIN_NOT_MEMBER = "I'm admin not member"  # ruff:ignore[hardcoded-password-string]

AUTH_HEADER_ADMIN = {"Authorization": f"Bearer {TOKEN_ADMIN}"}
AUTH_HEADER_USER_1 = {"Authorization": f"Bearer {TOKEN_USER_1}"}
AUTH_HEADER_USER_2 = {"Authorization": f"Bearer {TOKEN_USER_2}"}
AUTH_HEADER_USER_3 = {"Authorization": f"Bearer {TOKEN_USER_3}"}
AUTH_HEADER_MAINTAINER_1 = {"Authorization": f"Bearer {TOKEN_MAINTAINER_1}"}
AUTH_HEADER_MAINTAINER_2 = {"Authorization": f"Bearer {TOKEN_MAINTAINER_2}"}
AUTH_HEADER_MAINTAINER_3 = {"Authorization": f"Bearer {TOKEN_MAINTAINER_3}"}
AUTH_HEADER_USER_1_TWO_PROJECTS = {"Authorization": f"Bearer {TOKEN_USER_1_TWO_PROJECTS}"}
AUTH_HEADER_ADMIN_NOT_MEMBER = {"Authorization": f"Bearer {TOKEN_ADMIN_NOT_MEMBER}"}

VIRTUAL_LAB_ID = "9c6fba01-2c6f-4eac-893f-f0dc665605c5"
PROJECT_ID = "ee86d4a0-eaca-48ca-9788-ddc450250b15"
UNRELATED_VIRTUAL_LAB_ID = "99999999-2c6f-4eac-893f-f0dc665605c5"
UNRELATED_PROJECT_ID = "66666666-eaca-48ca-9788-ddc450250b15"
VIRTUAL_LAB_API_TEST_URL = "https://virtual-lab-api.test"

MISSING_ID = "12345678-1234-5678-1234-567812345678"
MISSING_ID_COMPACT = MISSING_ID.replace("-", "")

PROJECT_HEADERS = {
    "virtual-lab-id": VIRTUAL_LAB_ID,
    "project-id": PROJECT_ID,
}
UNRELATED_PROJECT_HEADERS = {
    "virtual-lab-id": UNRELATED_VIRTUAL_LAB_ID,
    "project-id": UNRELATED_PROJECT_ID,
}

ROUTES = {
    CellMorphology: "/cell-morphology",
    ElectricalCellRecording: "/electrical-cell-recording",
    IonChannelRecording: "/ion-channel-recording",
    IonChannelModelingCampaign: "/ion-channel-modeling-campaign",
    SkeletonizationCampaign: "/skeletonization-campaign",
    SkeletonizationConfig: "/skeletonization-config",
}


class RequestTracer:
    """Trace and save http requests and responses."""

    def __init__(self, output_dir: str | Path | None = None) -> None:
        """Init the request tracer.

        Args:
            output_dir: the output directory where to save the traces. The content isn't
                automatically deleted, so it's recommended to provide an empty directory.
                If None or empty string, the default is `traces/latest`.
        """
        if not output_dir:
            output_dir = Path("traces") / datetime.now(UTC).isoformat()
        self._counter = 0
        self._root_path = Path(output_dir)

    @staticmethod
    def _try_json_loads(s) -> str | None:
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            pass
        return None

    def save(self, response: httpx2.Response, indent=None) -> None:
        path = self._root_path
        path.mkdir(parents=True, exist_ok=True)
        request = response.request

        (path / f"{self._counter:05}.json").write_text(
            json.dumps(
                {
                    "request": {
                        "method": request.method,
                        "url": str(request.url),
                        "headers": request.headers.multi_items(),
                        "content_text": request.content.decode("utf-8"),
                        "content_json": self._try_json_loads(request.content),
                    },
                    "response": {
                        "headers": response.headers.multi_items(),
                        "content_text": response.content.decode("utf-8"),
                        "content_json": self._try_json_loads(response.content),
                        "status_code": response.status_code,
                    },
                },
                indent=indent,
            ),
            encoding="utf-8",
        )
        self._counter += 1


class ClientProxy:
    """Proxy TestClient to pass default headers without creating a new instance.

    This can be used to avoid running the lifespan event multiple times.

    Optional env variables:

    - REQUEST_TRACER_ENABLE=1 to save requests and responses to json files.
    - REQUEST_TRACER_INDENT can be set to the desired json indentation.
    - REQUEST_TRACER_OUTPUT can be set to the desired output directory, default: traces/<timestamp>
    """

    _tracer = RequestTracer(output_dir=os.getenv("REQUEST_TRACER_OUTPUT"))

    def __init__(self, client: TestClient, headers: dict | None = None) -> None:
        self._client = client
        self._headers = headers
        self._methods = {"request", "get", "options", "head", "post", "put", "patch", "delete"}

    def __getattr__(self, name: str):
        def decorator(f):
            @functools.wraps(f)
            def wrapper(*args, headers=None, **kwargs):
                merged_headers = Headers(self._headers)
                merged_headers.update(headers)
                response = f(*args, headers=merged_headers, **kwargs)
                if os.getenv("REQUEST_TRACER_ENABLE") == "1":
                    self._tracer.save(
                        response, indent=int(os.getenv("REQUEST_TRACER_INDENT", "0")) or None
                    )
                return response

            return wrapper

        method = getattr(self._client, name)
        return decorator(method) if name in self._methods else method


class ClientProxies(NamedTuple):
    user_1: ClientProxy
    user_2: ClientProxy
    user_3: ClientProxy
    no_project: ClientProxy
    admin: ClientProxy
    admin_with_project: ClientProxy
    admin_not_member: ClientProxy
    maintainer_1: ClientProxy
    maintainer_2: ClientProxy
    maintainer_3: ClientProxy


def create_cell_morphology_id(
    client,
    subject_id,
    brain_region_id,
    cell_morphology_protocol_id,
    name="Test Morphology Name",
    description="Test Morphology Description",
    *,
    authorized_public: bool = False,
):
    response = client.post(
        ROUTES[CellMorphology],
        json={
            "name": name,
            "description": description,
            "brain_region_id": str(brain_region_id),
            "subject_id": str(subject_id),
            "location": {"x": 10, "y": 20, "z": 30},
            "legacy_id": ["Test Legacy ID"],
            "cell_morphology_protocol_id": str(cell_morphology_protocol_id),
            "authorized_public": authorized_public,
        },
    )

    assert response.status_code == 200
    return response.json()["id"]


def create_ion_channel_modeling_campaign_id(
    client,
    name="Test Ion Channel Modeling Campaign Name",
    description="Test Ion Channel Modeling Campaign Description",
    *,
    authorized_public: bool = False,
):
    response = client.post(
        ROUTES[IonChannelModelingCampaign],
        json={
            "name": name,
            "description": description,
            "authorized_public": authorized_public,
            "scan_parameters": {"foo": "bar"},
        },
    )

    assert response.status_code == 200
    return response.json()["id"]


def create_skeletonization_campaign_id(
    client,
    name="Test Skeletonization Campaign Name",
    description="Test Skeletonization Campaign Description",
    *,
    authorized_public: bool = False,
):
    response = client.post(
        ROUTES[SkeletonizationCampaign],
        json={
            "name": name,
            "description": description,
            "authorized_public": authorized_public,
            "scan_parameters": {"foo": "bar"},
        },
    )

    assert response.status_code == 200
    return response.json()["id"]


def create_skeletonization_config_id(
    client,
    skeletonization_campaign_id,
    em_cell_mesh_id,
    name="Test Skeletonization Config Name",
    description="Test Skeletonization Config Description",
    *,
    authorized_public: bool = False,
):
    response = client.post(
        ROUTES[SkeletonizationConfig],
        json={
            "name": name,
            "description": description,
            "skeletonization_campaign_id": str(skeletonization_campaign_id),
            "em_cell_mesh_id": str(em_cell_mesh_id),
            "authorized_public": authorized_public,
            "scan_parameters": {"foo": "bar"},
        },
    )

    assert response.status_code == 200
    return response.json()["id"]


def add_db(db, row):
    """Add one row to the db and flush to make it visible within the transaction."""
    db.add(row)
    db.flush()
    db.refresh(row)
    return row


def add_all_db(db: Session, rows, *, same_timestamps=False):
    """Add all the rows to the db and flush to make them visible within the transaction."""
    ts = datetime.now(UTC)
    for i, row in enumerate(rows):
        delta = timedelta(microseconds=0 if same_timestamps else i)
        row.creation_date = row.update_date = ts + delta
    db.add_all(rows)
    db.flush()
    for row in rows:
        db.refresh(row)
    return rows


def assert_response(response, expected_status_code=200, context=None):
    assert response.status_code == expected_status_code, (
        f"Request {response.request.method} {response.request.url}: "
        f"expected={expected_status_code}, actual={response.status_code}, "
        f"content={response.content}, context={context}"
    )


def assert_request(client_method, *, expected_status_code=200, context=None, **kwargs):
    response = client_method(**kwargs)
    assert_response(response, expected_status_code=expected_status_code, context=context)
    return response


def create_hiearchy_name(
    db,
    *,
    name: str,
    species_id: uuid.UUID,
    created_by_id: uuid.UUID,
    updated_by_id: uuid.UUID | None = None,
):
    row = BrainRegionHierarchy(
        name=name,
        species_id=species_id,
        created_by_id=created_by_id,
        updated_by_id=updated_by_id or created_by_id,
    )
    return add_db(db, row)


def create_brain_region(
    db,
    hierarchy_id,
    annotation_value: int,
    name: str,
    created_by_id: uuid.UUID,
    parent_id: uuid.UUID | None = None,
    updated_by_id: uuid.UUID | None = None,
):
    row = BrainRegion(
        annotation_value=annotation_value,
        acronym=f"acronym{annotation_value}",
        name=name,
        color_hex_triplet="FF0000",
        parent_structure_id=parent_id,
        hierarchy_id=hierarchy_id,
        created_by_id=created_by_id,
        updated_by_id=created_by_id or updated_by_id,
        embedding=EmbeddingMixin.SIZE * [0.1],
    )
    return add_db(db, row)


def create_mtype(db, pref_label: str, created_by_id: uuid.UUID, alt_label=None, definition=None):
    return add_db(
        db,
        MTypeClass(
            pref_label=pref_label,
            alt_label=alt_label or pref_label,
            definition=definition or "",
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


def create_mtype_classification(
    db,
    *,
    entity_id: uuid.UUID,
    mtype_class_id: uuid.UUID,
    created_by_id: uuid.UUID,
    authorized_public: bool = False,
    authorized_project_id: uuid.UUID = PROJECT_ID,
):
    return add_db(
        db,
        MTypeClassification(
            entity_id=entity_id,
            mtype_class_id=mtype_class_id,
            authorized_public=authorized_public,
            authorized_project_id=authorized_project_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


def create_etype(db, pref_label: str, created_by_id: uuid.UUID, alt_label=None, definition=None):
    return add_db(
        db,
        ETypeClass(
            pref_label=pref_label,
            alt_label=alt_label or pref_label,
            definition=definition or "",
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


def create_etype_classification(
    db,
    *,
    entity_id: uuid.UUID,
    etype_class_id: uuid.UUID,
    created_by_id: uuid.UUID,
    authorized_public: bool = False,
    authorized_project_id: uuid.UUID = PROJECT_ID,
):
    return add_db(
        db,
        ETypeClassification(
            entity_id=entity_id,
            etype_class_id=etype_class_id,
            authorized_public=authorized_public,
            authorized_project_id=authorized_project_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


def create_electrical_recording_stimulus_id(db, recording_id, created_by_id):
    return add_db(
        db,
        ElectricalRecordingStimulus(
            name="protocol",
            description="protocol-description",
            dt=0.1,
            injection_type="current_clamp",
            shape="sinusoidal",
            start_time=0.0,
            end_time=1.0,
            recording_id=recording_id,
            authorized_public=False,
            authorized_project_id=PROJECT_ID,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    ).id


def create_electrical_cell_recording_id(client, json_data):
    result = assert_request(client.post, url=ROUTES[ElectricalCellRecording], json=json_data).json()
    return uuid.UUID(result["id"])


def create_electrical_cell_recording_db(db, client, json_data):
    trace_id = create_electrical_cell_recording_id(client, json_data)
    return db.get(ElectricalCellRecording, trace_id)


def create_electrical_cell_recording_id_with_assets(db, client, tmp_path, json_data):
    trace_id = create_electrical_cell_recording_id(client, json_data)

    trace = db.get(ElectricalCellRecording, trace_id)

    # add two protocols that refer to it
    create_electrical_recording_stimulus_id(db, trace_id, created_by_id=trace.created_by_id)
    create_electrical_recording_stimulus_id(db, trace_id, created_by_id=trace.created_by_id)

    filepath = tmp_path / "trace.nwb"
    filepath.write_bytes(b"trace")

    # add an asset too
    upload_entity_asset(
        client=client,
        entity_id=trace_id,
        entity_type=EntityType.electrical_cell_recording,
        files={"file": ("my-trace.nwb", filepath.read_bytes(), "application/nwb")},
        label="nwb",
    )

    # add an etype
    etype = create_etype(
        db,
        pref_label="etype-pref-label",
        alt_label="etype-alt-label",
        definition="etype-definition",
        created_by_id=trace.created_by_id,
    )
    create_etype_classification(
        db,
        entity_id=trace_id,
        etype_class_id=etype.id,
        created_by_id=trace.created_by_id,
        authorized_public=False,
        authorized_project_id=PROJECT_ID,
    )

    return trace_id


def create_ion_channel_recording_id(client, json_data):
    result = assert_request(client.post, url=ROUTES[IonChannelRecording], json=json_data).json()
    return uuid.UUID(result["id"])


def create_ion_channel_recording_db(db, client, json_data):
    trace_id = create_ion_channel_recording_id(client, json_data)
    return db.get(IonChannelRecording, trace_id)


def create_ion_channel_recording_id_with_assets(db, client, tmp_path, json_data):
    trace_id = create_ion_channel_recording_id(client, json_data)

    trace = db.get(IonChannelRecording, trace_id)

    # add two protocols that refer to it
    create_electrical_recording_stimulus_id(db, trace_id, created_by_id=trace.created_by_id)
    create_electrical_recording_stimulus_id(db, trace_id, created_by_id=trace.created_by_id)

    filepath = tmp_path / "trace.nwb"
    filepath.write_bytes(b"trace")

    # add an asset too
    upload_entity_asset(
        client=client,
        entity_id=trace_id,
        entity_type=EntityType.ion_channel_recording,
        files={"file": ("my-trace.nwb", filepath.read_bytes(), "application/nwb")},
        label="nwb",
    )

    return trace_id


def check_missing(route, client):
    assert_request(
        client.get,
        url=f"{route}/{MISSING_ID}",
        expected_status_code=404,
    )
    assert_request(
        client.get,
        url=f"{route}/{MISSING_ID_COMPACT}",
        expected_status_code=404,
    )
    assert_request(
        client.get,
        url=f"{route}/42424242",
        expected_status_code=422,
    )
    assert_request(
        client.get,
        url=f"{route}/notanumber",
        expected_status_code=422,
    )


def check_pagination(route, client, constructor_func):
    for i in range(3):
        constructor_func(
            name=f"name-{i}",
            description=f"description-{i}",
        )

    response = assert_request(
        client.get,
        url=route,
        params={"page_size": 2},
    )
    response_json = response.json()
    assert "facets" in response_json
    assert "data" in response_json
    assert response_json["facets"] is None
    assert len(response_json["data"]) == 2


def check_authorization(
    route: str,
    client_user_1,
    client_user_2,
    client_no_project,
    json_data: dict,
    private_json_data: dict | None = None,
    private_json_data_user_2: dict | None = None,
    json_data_user_2: dict | None = None,
):
    """Check the authorization when trying to access the entities.

    Created entities:

    public_u1_0 (PROJECT_ID)
    public_u2_0 (UNRELATED_PROJECT_ID)
    private_u2_0 (UNRELATED_PROJECT_ID)
    private_u1_0 (PROJECT_ID)
    private_u1_1 (PROJECT_ID)

    Args:
        json_data: Payload for public entities of user_1. Also used as fallback for the other
            optional payloads.
        private_json_data: Payload for private entities of user_1. Required when the entity has
            must_match constraints that differ between public and private parents.
        private_json_data_user_2: Payload for private entities of user_2. Required when user_2
            cannot reuse user_1's parents (e.g. must_match constraints enforce same project).
        json_data_user_2: Payload for public entities of user_2. Same rationale as above.
    """
    if private_json_data is None:
        private_json_data = json_data
    if json_data_user_2 is None:
        json_data_user_2 = json_data
    if private_json_data_user_2 is None:
        private_json_data_user_2 = private_json_data
    # create the entities
    public_u1_0 = assert_request(
        client_user_1.post,
        url=route,
        json=json_data | {"name": "Public u1/0", "authorized_public": True},
    ).json()
    assert public_u1_0["authorized_public"] is True
    assert public_u1_0["authorized_project_id"] == PROJECT_ID

    public_u2_0 = assert_request(
        client_user_2.post,
        url=route,
        json=json_data_user_2 | {"name": "Public u2/0", "authorized_public": True},
    ).json()
    assert public_u2_0["authorized_public"] is True
    assert public_u2_0["authorized_project_id"] == UNRELATED_PROJECT_ID

    private_u2_0 = assert_request(
        client_user_2.post,
        url=route,
        json=private_json_data_user_2 | {"name": "Private u2/0", "authorized_public": False},
    ).json()
    assert private_u2_0["authorized_public"] is False
    assert private_u2_0["authorized_project_id"] == UNRELATED_PROJECT_ID

    private_u1_0 = assert_request(
        client_user_1.post,
        url=route,
        json=private_json_data | {"name": "Private u1/0", "authorized_public": False},
    ).json()
    assert private_u1_0["authorized_public"] is False
    assert private_u1_0["authorized_project_id"] == PROJECT_ID

    private_u1_1 = assert_request(
        client_user_1.post,
        url=route,
        json=private_json_data | {"name": "Private u1/1", "authorized_public": False},
    ).json()
    assert private_u1_1["authorized_public"] is False
    assert private_u1_1["authorized_project_id"] == PROJECT_ID

    # only return results that matches the desired project, and public ones
    data = assert_request(client_user_1.get, url=route).json()["data"]
    assert len(data) == 4
    assert {row["id"] for row in data} == {
        public_u1_0["id"],
        public_u2_0["id"],
        private_u1_0["id"],
        private_u1_1["id"],
    }

    # cannot access the private entity of the other user
    assert_request(
        client_user_1.get,
        url=f"{route}/{private_u2_0['id']}",
        expected_status_code=404,
    )

    # client_no_project can get public entities only
    data = assert_request(client_no_project.get, url=route).json()["data"]
    assert len(data) == 2
    assert {row["id"] for row in data} == {
        public_u1_0["id"],
        public_u2_0["id"],
    }

    # client_no_project cannot read a private entity
    result = assert_request(
        client_no_project.get,
        url=f"{route}/{private_u1_1['id']}",
        expected_status_code=404,
    ).json()
    assert result["error_code"] == "ENTITY_NOT_FOUND"

    # client_user_1 wants only public results
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": True},
    ).json()["data"]
    assert len(data) == 2
    assert {row["id"] for row in data} == {public_u1_0["id"], public_u2_0["id"]}

    # client_user_1 wants only private (and accessible) results
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": False},
    ).json()["data"]
    assert len(data) == 2
    assert {row["id"] for row in data} == {private_u1_0["id"], private_u1_1["id"]}

    # client_user_1 wants only their own entities (private or public)
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_project_id": PROJECT_ID},
    ).json()["data"]
    assert len(data) == 3
    assert {row["id"] for row in data} == {
        public_u1_0["id"],
        private_u1_0["id"],
        private_u1_1["id"],
    }

    # client_user_1 can get entities in other projects only if they are public
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_project_id": UNRELATED_PROJECT_ID},
    ).json()["data"]
    assert len(data) == 1
    assert {row["id"] for row in data} == {public_u2_0["id"]}

    # client_user_1 can get entities in other projects only if they are public (again)
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": True, "authorized_project_id": UNRELATED_PROJECT_ID},
    ).json()["data"]
    assert len(data) == 1
    assert {row["id"] for row in data} == {public_u2_0["id"]}

    # client_user_1 can get entities in other projects only if they are public (no results)
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": False, "authorized_project_id": UNRELATED_PROJECT_ID},
    ).json()["data"]
    assert len(data) == 0

    # client_user_2 wants only their own entities (private or public)
    data = assert_request(
        client_user_2.get,
        url=route,
        params={"authorized_project_id": UNRELATED_PROJECT_ID},
    ).json()["data"]
    assert len(data) == 2
    assert {row["id"] for row in data} == {public_u2_0["id"], private_u2_0["id"]}

    # client_user_1 wants only their own public entities
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": True, "authorized_project_id": PROJECT_ID},
    ).json()["data"]
    assert len(data) == 1
    assert {row["id"] for row in data} == {public_u1_0["id"]}

    # client_user_1 wants only their own private entities
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": False, "authorized_project_id": PROJECT_ID},
    ).json()["data"]
    assert len(data) == 2
    assert {row["id"] for row in data} == {private_u1_0["id"], private_u1_1["id"]}

    # client_user_1 wants only public entities from other projects
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_public": True, "authorized_project_id__neq": PROJECT_ID},
    ).json()["data"]
    assert len(data) == 1
    assert {row["id"] for row in data} == {public_u2_0["id"]}

    # client_user_1 excludes the other project: only their own entities remain
    data = assert_request(
        client_user_1.get,
        url=route,
        params={"authorized_project_id__neq": UNRELATED_PROJECT_ID},
    ).json()["data"]
    assert len(data) == 3
    assert {row["id"] for row in data} == {
        public_u1_0["id"],
        private_u1_0["id"],
        private_u1_1["id"],
    }


def check_private_only_authorization(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    json_data: dict,
    json_data_user_2: dict | None = None,
):
    """Check the authorization of the entities that must always be private.

    It replaces check_authorization and check_entity_read_many for the models with
    PrivateOnlyEntityMixin, since they can't be created as public.

    Args:
        json_data: Payload for the entities of user_1. Also used as fallback for user_2.
        json_data_user_2: Payload for the entities of user_2, if user_1's cannot be reused.
    """
    if json_data_user_2 is None:
        json_data_user_2 = json_data

    def _create(client, data):
        return assert_request(client.post, url=route, json=_unique(data)).json()

    def _ids(client, client_route, params=None):
        data = assert_request(client.get, url=client_route, params=params).json()["data"]
        return {row["id"] for row in data}

    # public entities are rejected
    data = assert_request(
        clients.user_1.post,
        url=route,
        json=json_data | {"authorized_public": True},
        expected_status_code=422,
    ).json()
    assert data["error_code"] == "INVALID_REQUEST"

    u1_0 = _create(clients.user_1, json_data | {"authorized_public": False})
    u1_1 = _create(clients.user_1, json_data)
    u2_0 = _create(clients.user_2, json_data_user_2)
    for row, project_id in [(u1_0, PROJECT_ID), (u1_1, PROJECT_ID), (u2_0, UNRELATED_PROJECT_ID)]:
        assert row["authorized_public"] is False
        assert row["authorized_project_id"] == project_id
    u1_ids = {u1_0["id"], u1_1["id"]}

    # each user can only get the entities in their project
    assert _ids(clients.user_1, route) == u1_ids
    assert _ids(clients.user_2, route) == {u2_0["id"]}
    assert _ids(clients.user_1, route, {"authorized_public": False}) == u1_ids
    assert _ids(clients.user_1, route, {"authorized_public": True}) == set()
    assert _ids(clients.user_1, route, {"authorized_project_id": PROJECT_ID}) == u1_ids
    assert _ids(clients.user_1, route, {"authorized_project_id": UNRELATED_PROJECT_ID}) == set()

    # without project, no entity is visible, including the admin on the regular route
    assert _ids(clients.no_project, route) == set()
    assert _ids(clients.admin, route) == set()

    # the entities in other projects cannot be read
    for client, entity_id in [(clients.user_1, u2_0["id"]), (clients.no_project, u1_0["id"])]:
        data = assert_request(
            client.get, url=f"{route}/{entity_id}", expected_status_code=404
        ).json()
        assert data["error_code"] == "ENTITY_NOT_FOUND"

    # only the admin can use the admin route, and get all the entities
    data = assert_request(clients.user_1.get, url=admin_route, expected_status_code=403).json()
    assert data["message"] == "Service admin role required"
    assert _ids(clients.admin, admin_route) == u1_ids | {u2_0["id"]}


def check_brain_region_filter(route, client, db, brain_region_hierarchy_id, create_model_function):
    db_hierarchy = db.get(BrainRegionHierarchy, brain_region_hierarchy_id)

    brain_region_ids = [
        create_brain_region(
            db,
            brain_region_hierarchy_id,
            annotation_value=i,
            name=f"region-{i}",
            created_by_id=db_hierarchy.created_by_id,
        ).id
        for i in range(2)
    ]

    _ = [
        add_db(db, create_model_function(db, name=f"name-{i}", brain_region_id=brain_region_id))
        for i, brain_region_id in enumerate(brain_region_ids)
    ]
    data = assert_request(
        client.get,
        url=route,
        params={"brain_region__name": "region-0", "with_facets": True},
    ).json()
    assert len(data["data"]) == 1
    assert data["facets"]["brain_region"] == [
        {"id": ANY, "label": "region-0", "count": 1, "type": "brain_region"},
    ]


def with_creation_fields(d):
    return d | {
        "creation_date": ANY,
        "update_date": ANY,
        "id": ANY,
    }


def add_brain_region_hierarchy(db, hierarchy, hierarchy_id):
    regions = []

    db_hierarchy = db.get(BrainRegionHierarchy, hierarchy_id)

    def recurse(i, parent_id):
        children = []
        item = i | {"children": children}
        for child in i["children"]:
            children.append(child["id"])
            recurse(child, item["id"])
        regions.append((item, parent_id))

    recurse(hierarchy, None)

    ids = {None: None}
    for region, parent_id in reversed(regions):
        row = BrainRegion(
            annotation_value=region["id"],
            acronym=region["acronym"],
            name=region["name"],
            color_hex_triplet=region.get("color_hex_triplet", "BFDAE3"),
            parent_structure_id=ids[parent_id],
            hierarchy_id=hierarchy_id,
            created_by_id=db_hierarchy.created_by_id,
            updated_by_id=db_hierarchy.created_by_id,
            embedding=EmbeddingMixin.SIZE * [0.1],
        )
        db_br = add_db(db, row)
        db.flush()
        ids[region["id"]] = db_br.id

    ret = {
        row.acronym: row
        for row in db.execute(
            sa.select(BrainRegion).where(BrainRegion.hierarchy_id == hierarchy_id)
        ).scalars()
    }
    return ret


def _entity_type_to_route(entity_type: EntityType) -> EntityRoute:
    return EntityRoute[entity_type.name]


def route(entity_type: EntityType) -> str:
    return f"/{_entity_type_to_route(entity_type)}"


def upload_entity_asset(
    client,
    entity_type: EntityType,
    entity_id: UUID,
    files: dict[str, tuple],
    label: str,
    expected_status: int | None = 201,
):
    """Attach a file to an entity

    files maps to: (filename, file (or bytes), content_type, headers)
    """
    assert label
    data = {"label": label}
    response = client.post(f"{route(entity_type)}/{entity_id}/assets", files=files, data=data)
    if expected_status:
        assert response.status_code == expected_status
    return response


def create_person(
    db,
    *,
    pref_label: str,
    given_name: str | None = None,
    family_name: str | None = None,
    created_by_id: uuid.UUID | None = None,
):
    agent_id = create_uuid()

    row = Person(
        id=agent_id,
        given_name=given_name,
        family_name=family_name,
        pref_label=pref_label,
        created_by_id=created_by_id or agent_id,
        updated_by_id=created_by_id or agent_id,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return row


def check_creation_fields(data: dict):
    assert data["creation_date"] == ANY
    assert data["update_date"] == ANY
    assert data["created_by"]["id"] == ANY
    assert data["updated_by"]["id"] == ANY


def add_contribution(db, entity_id, agent_id, role_id, created_by_id):
    return add_db(
        db,
        Contribution(
            agent_id=agent_id,
            role_id=role_id,
            entity_id=entity_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


def add_annotation(db, *, entity_id, created_by_id, annotation_body_id=None):
    if not annotation_body_id:
        annotation_body_id = add_db(
            db,
            DataMaturityAnnotationBody(
                pref_label="annotation_body",
                created_by_id=created_by_id,
                updated_by_id=created_by_id,
            ),
        ).id
    return add_db(
        db,
        Annotation(
            entity_id=entity_id,
            annotation_body_id=annotation_body_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


def add_measurement_annotation(db, *, entity_id, created_by_id):
    return add_db(
        db,
        MeasurementAnnotation(
            entity_id=entity_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
            measurement_kinds=[],
        ),
    )


def count_db_class(db, db_class):
    return db.execute(sa.select(sa.func.count()).select_from(db_class)).scalar()


def count_persons_by_sub_id(db, sub_id):
    query = sa.select(sa.func.count()).select_from(Person).where(Person.sub_id == sub_id)
    return db.execute(query).scalar_one()


def check_db_counts(db, expected):
    fails = []
    for db_cls, expected_count in expected.items():
        count = count_db_class(db, db_cls)
        if count != expected_count:
            fails.append((db_cls, count, expected_count))

    assert not fails, "Count mismatches (Model, Actual, Expected):\n\n".join(
        f"{db_cls}, {actual}, {expected}" for db_cls, actual, expected in fails
    )


def delete_entity_contributions(client_admin, entity_route, entity_id):
    data = assert_request(
        client_admin.get,
        url=f"{entity_route}/{entity_id}",
    ).json()

    for contribution in data["contributions"]:
        contribution_id = contribution["id"]
        assert_request(
            client_admin.delete,
            url=f"/admin/contribution/{contribution_id}",
        ).json()


def delete_entity_assets(client_admin, entity_route, entity_id):
    data = assert_request(
        client_admin.get,
        url=f"{entity_route}/{entity_id}",
    ).json()

    for json_asset in data["assets"]:
        asset_id = json_asset["id"]
        assert_request(
            client_admin.delete,
            url=f"/admin{entity_route}/{entity_id}/assets/{asset_id}",
        ).json()


def delete_entity_classifications(client, client_admin, entity_id):
    mtype_classifications = assert_request(
        client.get, url="/mtype-classification", params={"entity_id": str(entity_id)}
    ).json()["data"]

    if mtype_classifications:
        for classification in mtype_classifications:
            classification_id = classification["id"]
            assert_request(
                client_admin.delete,
                url=f"/admin/mtype-classification/{classification_id}",
            )

    etype_classifications = assert_request(
        client.get, url="/etype-classification", params={"entity_id": str(entity_id)}
    ).json()["data"]

    if etype_classifications:
        for classification in etype_classifications:
            classification_id = classification["id"]
            assert_request(
                client_admin.delete,
                url=f"/admin/etype-classification/{classification_id}",
            )


def check_sort_by_field(items, field_name, how="ascending"):
    op = {
        "ascending": operator.le,
        "descending": operator.ge,
    }[how]
    assert all(
        op(
            items[i][field_name],
            items[i + 1][field_name],
        )
        for i in range(len(items) - 1)
    ), f"Items not sorted {how} by {field_name}"


def create_subject_ids(db, *, created_by_id, n):
    strain_ids = []
    species_ids = []
    subject_ids = []

    for i in range(n):
        species_id = str(
            add_db(
                db,
                Species(
                    name=f"TestSpecies{i}",
                    taxonomy_id=f"{i}",
                    created_by_id=created_by_id,
                    updated_by_id=created_by_id,
                    embedding=[0.1] * EmbeddingMixin.SIZE,
                ),
            ).id
        )
        strain_id = str(
            add_db(
                db,
                Strain(
                    name=f"TestStrain{i}",
                    taxonomy_id=f"{i + 2}",
                    species_id=species_id,
                    created_by_id=created_by_id,
                    updated_by_id=created_by_id,
                    embedding=[0.1] * EmbeddingMixin.SIZE,
                ),
            ).id
        )
        subject_id = str(
            add_db(
                db,
                Subject(
                    name=f"test-subject-{i}",
                    description=f"test-description-{i}",
                    species_id=species_id,
                    strain_id=strain_id,
                    age_value=timedelta(days=14),
                    age_period="postnatal",
                    sex="female",
                    weight=1.5,
                    authorized_public=False,
                    authorized_project_id=PROJECT_ID,
                    created_by_id=str(created_by_id),
                    updated_by_id=str(created_by_id),
                ),
            ).id
        )
        strain_ids.append(strain_id)
        species_ids.append(species_id)
        subject_ids.append(subject_id)

    return subject_ids, species_ids, strain_ids


def check_global_read_one(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    json_data: dict,
    validator: Callable[[dict, dict], None],
):
    model_id = assert_request(clients.admin.post, url=route, json=json_data).json()["id"]

    def _req(client, client_route):
        data = assert_request(client.get, url=f"{client_route}/{model_id}").json()
        validator(data, json_data)

    # user that created the resource can read it
    _req(clients.user_1, route)

    # but cannot use the admin endpoint
    data = assert_request(
        clients.user_1.get,
        url=f"{admin_route}/{model_id}",
        expected_status_code=403,
    ).json()
    assert data["message"] == "Service admin role required"

    # any other user can read it too because it is global
    _req(clients.user_2, route)

    # but cannot use the admin endpoint
    data = assert_request(
        clients.user_2.get,
        url=f"{admin_route}/{model_id}",
        expected_status_code=403,
    ).json()
    assert data["message"] == "Service admin role required"

    # service admins can read from both regular and admin routes
    _req(clients.admin, route)
    _req(clients.admin, admin_route)


def check_global_read_many(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    json_data: dict,
    validator: Callable[[dict, dict], None],
):
    model_id = assert_request(clients.admin.post, url=route, json=json_data).json()["id"]

    def _req(client, client_route):
        data = assert_request(client.get, url=client_route).json()["data"]
        assert len(data) == 1
        assert data[0]["id"] == str(model_id)
        validator(data[0], json_data)

    # user that created the resource can read it
    _req(clients.user_1, route)

    # but cannot use the admin endpoint
    data = assert_request(
        clients.user_1.get,
        url=admin_route,
        expected_status_code=403,
    ).json()
    assert data["message"] == "Service admin role required"

    # any other user can read it too because it is global
    _req(clients.user_2, route)

    # but cannot use the admin endpoint
    data = assert_request(
        clients.user_2.get,
        url=admin_route,
        expected_status_code=403,
    ).json()
    assert data["message"] == "Service admin role required"

    # service admins can read from both regular and admin routes
    _req(clients.admin, route)
    _req(clients.admin, admin_route)


def _assert_update_rejects_extra_fields(client, url: str, *, extra_payload: dict | None = None):
    """Update schemas use extra='forbid'; unknown/excluded fields must return 422."""
    assert_request(
        client.patch,
        url=url,
        json={"__unknown_field__": "x"},
        expected_status_code=422,
    )
    if extra_payload:
        assert_request(
            client.patch,
            url=url,
            json=extra_payload,
            expected_status_code=422,
        )


def check_global_update_one(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    json_data: dict,
    patch_payload: dict,
):
    def _patch_compare(method, url, patch_data):
        data = assert_request(method, url=url, json=patch_data).json()
        for key, value in patch_data.items():
            assert data[key] == value, f"Key: {key} Expected: {value} Actual: {data[key]}"

    data = assert_request(clients.admin.post, url=route, json=json_data).json()
    model_id = data["id"]

    old_values = {k: data[k] for k in patch_payload}

    # global resource update endpoint requires admin client
    data = assert_request(
        clients.user_1.patch,
        url=f"{route}/{model_id}",
        json=patch_payload,
        expected_status_code=403,
    ).json()
    assert data["message"] == "Service admin role required"

    _assert_update_rejects_extra_fields(clients.admin, f"{route}/{model_id}")

    # update using admin client and regular route
    _patch_compare(clients.admin.patch, f"{route}/{model_id}", patch_payload)

    # revert
    _patch_compare(clients.admin.patch, f"{route}/{model_id}", old_values)

    # global resource admin endpoint requires admin client
    data = assert_request(
        clients.user_1.patch,
        url=f"{admin_route}/{model_id}",
        json=patch_payload,
        expected_status_code=403,
    ).json()
    assert data["message"] == "Service admin role required"

    _assert_update_rejects_extra_fields(clients.admin, f"{admin_route}/{model_id}")

    # update using admin client and admin route
    _patch_compare(clients.admin.patch, f"{admin_route}/{model_id}", patch_payload)

    # revert
    _patch_compare(clients.admin.patch, f"{admin_route}/{model_id}", old_values)


def _is_list_of_dicts(lst) -> bool:
    return isinstance(lst, list) and len(lst) > 0 and isinstance(lst[0], dict)


def _check_dict(actual_data, expected_data):
    """Compare the given dicts recursively, ignoring non-significant keys."""
    ignored_keys = {"id", "updated_by", "updated_by_id", "update_date"}
    assert set(actual_data) - ignored_keys == set(expected_data) - ignored_keys, (
        "Actual != Expected"
    )
    for key, new_value in actual_data.items():
        if key in ignored_keys:
            continue
        expected_value = expected_data[key]
        if isinstance(new_value, dict):
            _check_dict(new_value, expected_value)
        elif _is_list_of_dicts(new_value) and _is_list_of_dicts(expected_value):
            assert len(new_value) == len(expected_value)
            for v1, v2 in zip(new_value, expected_value, strict=True):
                _check_dict(v1, v2)
        else:
            assert new_value == expected_value, (
                f"Key {key} mismatch. Expected: {expected_value}, Actual: {new_value}"
            )


def check_nested_entity_read_response(
    data,
    json_data,
    *,
    expected_entity_type,
    expected_entity_id: UUID = ANY,
    expected_authorized_public: bool = ANY,
    expected_authorized_project_id: UUID = ANY,
    expected_lifecycle_status: EntityLifecycleStatus = ANY,
):
    assert data["id"] == expected_entity_id
    assert data["authorized_public"] == expected_authorized_public
    assert data["authorized_project_id"] == expected_authorized_project_id

    if "name" in json_data:
        assert data["name"] == json_data["name"]
    if "description" in json_data:
        assert data["description"] == json_data["description"]

    assert data["type"] == expected_entity_type
    assert data["lifecycle_status"] == expected_lifecycle_status


def check_entity_read_response(
    data,
    json_data,
    expected_entity_type,
    *,
    expected_entity_id: UUID = ANY,
    expected_authorized_public: bool = ANY,
    expected_authorized_project_id: UUID = ANY,
    expected_lifecycle_status: EntityLifecycleStatus = ANY,
):
    check_nested_entity_read_response(
        data=data,
        json_data=json_data,
        expected_entity_id=expected_entity_id,
        expected_entity_type=expected_entity_type,
        expected_authorized_public=expected_authorized_public,
        expected_authorized_project_id=expected_authorized_project_id,
        expected_lifecycle_status=expected_lifecycle_status,
    )

    assert "assets" in data
    assert "contributions" in data

    check_creation_fields(data)


def _unique(data: dict) -> dict:
    """Append a unique suffix to the name field to avoid unique constraint violations."""
    if "name" in data:
        return data | {"name": f"{data['name']}-{uuid.uuid4().hex[:8]}"}
    return data


def check_entity_read_many(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    json_data: dict,
    private_json_data: dict | None = None,
    private_json_data_user_2: dict | None = None,
    json_data_user_2: dict | None = None,
):
    """Check that read-many respects project and visibility boundaries.

    Args:
        json_data: Payload for public entities of user_1. Also used as fallback for the other
            optional payloads.
        private_json_data: Payload for private entities of user_1. Required when the entity has
            must_match constraints that differ between public and private parents.
        private_json_data_user_2: Payload for private entities of user_2. Required when user_2
            cannot reuse user_1's parents (e.g. must_match constraints enforce same project).
        json_data_user_2: Payload for public entities of user_2. Same rationale as above.
    """
    if private_json_data is None:
        private_json_data = json_data
    if json_data_user_2 is None:
        json_data_user_2 = json_data
    if private_json_data_user_2 is None:
        private_json_data_user_2 = private_json_data

    # register entities with users in different projects
    u1_private = assert_request(
        clients.user_1.post,
        url=route,
        json=_unique(private_json_data) | {"authorized_public": False},
    ).json()
    u1_public = assert_request(
        clients.user_1.post, url=route, json=_unique(json_data) | {"authorized_public": True}
    ).json()
    u2_private = assert_request(
        clients.user_2.post,
        url=route,
        json=_unique(private_json_data_user_2) | {"authorized_public": False},
    ).json()
    u2_public = assert_request(
        clients.user_2.post, url=route, json=_unique(json_data_user_2) | {"authorized_public": True}
    ).json()

    def req(client, client_route, expected_status_code=200):
        return assert_request(
            client.get, url=client_route, expected_status_code=expected_status_code
        ).json()

    # user1 can get their entities and user2's public
    results = req(clients.user_1, route)["data"]
    assert {r["id"] for r in results} == {u1_private["id"], u1_public["id"], u2_public["id"]}

    # user not allowed using admin route
    data = req(clients.user_1, admin_route, expected_status_code=403)
    assert data["message"] == "Service admin role required"

    # same for user2
    results = req(clients.user_2, route)["data"]
    assert {r["id"] for r in results} == {u2_private["id"], u2_public["id"], u1_public["id"]}

    # user not allowed using admin route
    data = req(clients.user_2, admin_route, expected_status_code=403)
    assert data["message"] == "Service admin role required"

    # admin using the user route has access only to public entities (no project headers)
    results = req(clients.admin, route)["data"]
    assert all(r["authorized_public"] for r in results)

    # admin on admin route can get them all
    results = req(clients.admin, admin_route)["data"]
    assert {r["id"] for r in results} == {
        u1_private["id"],
        u1_public["id"],
        u2_private["id"],
        u2_public["id"],
    }


def check_entity_update_one(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    json_data: dict,
    patch_payload: dict,
    optional_payload: dict | None,
    private_json_data: dict | None = None,
    private_only: bool = False,
):
    """Check that update operations respect authorization rules.

    Args:
        json_data: Payload for public entities.
        private_json_data: Payload for private entities. Required when the entity has must_match
            constraints that differ between public and private parents.
        private_only: True if the entity must always be private (PrivateOnlyEntityMixin).
            No public entity is created, and authorized_public must be rejected also for admins.
    """
    if private_json_data is None:
        private_json_data = json_data

    def _create(client, json_data):
        return assert_request(client.post, url=route, json=json_data).json()

    def _patch_compare(client, url, patch_data):
        old_data = assert_request(client.get, url=url).json()
        new_data = assert_request(client.patch, url=url, json=patch_data).json()
        # Filter out keys that are in old_data but not in new_data, since the read_one endpoint
        # might return expanded data that aren't returned by update_one
        # Examples: emodel, ion_channel_model
        expected_data = {k: v for k, v in old_data.items() if k in new_data} | patch_data
        _check_dict(new_data, expected_data)
        # check that the timestamp is updated only when the data is different
        is_updated = any(old_data[k] != new_data[k] for k in new_data)
        if is_updated:
            assert old_data["update_date"] < new_data["update_date"]
        else:
            assert old_data["update_date"] == new_data["update_date"]

    public_1_id = None
    if not private_only:
        public_1_data = _create(clients.user_1, json_data | {"authorized_public": True})
        assert public_1_data["authorized_public"] is True
        public_1_id = public_1_data["id"]
    private_1_data = _create(clients.user_1, private_json_data | {"authorized_public": False})
    private_1_old_values = {k: private_1_data[k] for k in patch_payload}
    assert private_1_data["authorized_public"] is False
    private_1_id = private_1_data["id"]

    # user updates resource
    _patch_compare(clients.user_1, f"{route}/{private_1_id}", patch_payload)

    # user restores resource
    _patch_compare(clients.user_1, f"{route}/{private_1_id}", private_1_old_values)

    # Test setting and unsetting optional fields
    if optional_payload:
        _patch_compare(clients.user_1, f"{route}/{private_1_id}", optional_payload)
        _patch_compare(clients.user_1, f"{route}/{private_1_id}", dict.fromkeys(optional_payload))

    # user update schema forbids unknown fields and default-excluded fields
    _assert_update_rejects_extra_fields(
        clients.user_1,
        f"{route}/{private_1_id}",
        extra_payload={"authorized_public": True},
    )

    # only admin client can hit admin endpoint
    data = assert_request(
        clients.user_1.patch,
        url=f"{admin_route}/{private_1_id}",
        json={},
        expected_status_code=403,
    ).json()
    assert data["error_code"] == "NOT_AUTHORIZED"
    assert data["message"] == "Service admin role required"

    if private_only:
        # admin update schema forbids unknown fields and authorized_public
        _assert_update_rejects_extra_fields(
            clients.admin,
            f"{admin_route}/{private_1_id}",
            extra_payload={"authorized_public": True},
        )
    else:
        # admin update schema forbids unknown fields but allows authorized_public
        _assert_update_rejects_extra_fields(clients.admin, f"{admin_route}/{private_1_id}")
        _patch_compare(clients.admin, f"{admin_route}/{private_1_id}", {"authorized_public": True})
        _patch_compare(clients.admin, f"{admin_route}/{private_1_id}", {"authorized_public": False})

    _patch_compare(clients.admin, f"{admin_route}/{private_1_id}", patch_payload)

    # admin is treated as regular user for regular route (no authorized project ids)
    data = assert_request(
        clients.admin.patch,
        url=f"{route}/{private_1_id}",
        json={},
        expected_status_code=404,
    ).json()
    assert data["error_code"] == "ENTITY_NOT_FOUND"

    if private_only:
        # a service maintainer with access to the project can update a private resource
        _patch_compare(clients.maintainer_1, f"{route}/{private_1_id}", private_1_old_values)

        # a service maintainer without access to the project cannot update a private resource
        data = assert_request(
            clients.maintainer_2.patch,
            url=f"{route}/{private_1_id}",
            json={},
            expected_status_code=404,
        ).json()
        assert data["error_code"] == "ENTITY_NOT_FOUND"
        return

    # user should not be allowed to update a public resource
    data = assert_request(
        clients.user_1.patch,
        url=f"{route}/{public_1_id}",
        json={},
        expected_status_code=404,
    ).json()
    assert data["error_code"] == "ENTITY_NOT_FOUND"

    # a service admin can update any public resource using the admin route
    _patch_compare(clients.admin, f"{admin_route}/{public_1_id}", patch_payload)

    # a service maintainer with access to the project can update a public resource
    _patch_compare(clients.maintainer_1, f"{route}/{public_1_id}", patch_payload)
    _patch_compare(clients.maintainer_3, f"{route}/{public_1_id}", patch_payload)

    # a service maintainer without access to the project cannot update a public resource
    data = assert_request(
        clients.maintainer_2.patch,
        url=f"{route}/{public_1_id}",
        json={},
        expected_status_code=404,
    ).json()
    assert data["error_code"] == "ENTITY_NOT_FOUND"


def check_entity_delete_one(
    db,
    clients: ClientProxies,
    route: str,
    admin_route: str,
    json_data: dict,
    expected_counts_before: dict,
    expected_counts_after: dict,
    private_json_data: dict | None = None,
    *,
    private_only: bool = False,
):
    """Check that delete operations respect authorization rules.

    Args:
        json_data: Payload for public entities.
        private_json_data: Payload for private entities. Required when the entity has must_match
            constraints that differ between public and private parents.
        private_only: True if the entity must always be private (PrivateOnlyEntityMixin).
            No public entity is created.
    """
    if private_json_data is None:
        private_json_data = json_data

    def _assert_found(client, model_id):
        assert_request(client.get, url=f"{route}/{model_id}")

    def _create_model_id(client, data):
        data = assert_request(client.post, url=route, json=data).json()
        return data["id"]

    def _assert_forbidden(client, model_id):
        data = assert_request(
            client.delete, url=f"{route}/{model_id}", expected_status_code=403
        ).json()
        assert data["error_code"] == "ENTITY_FORBIDDEN"

    def _assert_no_admin_access(client, model_id):
        data = assert_request(
            client.delete, url=f"{admin_route}/{model_id}", expected_status_code=403
        ).json()
        assert data["error_code"] == "NOT_AUTHORIZED"
        assert data["message"] == "Service admin role required"

    def _req_count(client, client_route, model_id):
        for db_class, count in expected_counts_before.items():
            assert count_db_class(db, db_class) == count

        data = assert_request(client.delete, url=f"{client_route}/{model_id}").json()
        assert data["id"] == str(model_id)

        for db_class, count in expected_counts_after.items():
            assert count_db_class(db, db_class) == count

    model_id = _create_model_id(clients.user_1, private_json_data | {"authorized_public": False})

    # project admins cannot delete private resources in projects they have no access
    _assert_forbidden(clients.user_2, model_id)

    # service maintainers cannot delete private resources in projects they have no access
    _assert_forbidden(clients.maintainer_2, model_id)

    # project members cannot delete private resource they did not create
    _assert_forbidden(clients.user_3, model_id)

    # project admins can delete private resources they have access
    _req_count(clients.user_1, route, model_id)

    model_id = _create_model_id(clients.user_1, private_json_data | {"authorized_public": False})

    # service maintainers can delete private resources in projects they have access
    _req_count(clients.maintainer_1, route, model_id)

    model_id = _create_model_id(clients.user_1, private_json_data | {"authorized_public": False})

    # project admins cannot use admin route
    _assert_no_admin_access(clients.user_1, model_id)

    # project members cannot use admin route
    _assert_no_admin_access(clients.user_3, model_id)

    # service maintainers cannot use admin route
    _assert_no_admin_access(clients.maintainer_1, model_id)
    _assert_no_admin_access(clients.maintainer_2, model_id)

    # service admins can delete via admin route
    _req_count(clients.admin, admin_route, model_id)

    if private_only:
        return

    model_id = _create_model_id(clients.user_1, json_data | {"authorized_public": True})

    # project admins may not delete public resources
    _assert_forbidden(clients.user_1, model_id)

    # service admins may delete public resources
    _req_count(clients.admin, admin_route, model_id)

    model_id = _create_model_id(clients.user_1, json_data | {"authorized_public": True})

    # service maintainers may not delete public resources they have no access
    _assert_forbidden(clients.maintainer_2, model_id)

    # project members may not delete public resources they did not create
    _assert_forbidden(clients.user_3, model_id)

    # service maintainers may delete authorized public resources (project header)
    _req_count(clients.maintainer_1, route, model_id)

    model_id = _create_model_id(clients.user_1, json_data | {"authorized_public": True})

    # service maintainers may delete authorized public resources (user_project_ids)
    _req_count(clients.maintainer_3, route, model_id)

    model_id = _create_model_id(clients.user_3, private_json_data | {"authorized_public": False})

    # project members may delete private resources they have created
    _req_count(clients.user_3, route, model_id)

    model_id = _create_model_id(clients.user_3, json_data | {"authorized_public": True})

    # project members may not delete public resources they have created
    _assert_forbidden(clients.user_3, model_id)


# so far they don't differ
check_activity_delete_one = check_entity_delete_one


def check_deletion_cascades(
    db, entity_id, clients, route, expected_counts_before, expected_counts_after
):
    check_db_counts(db, expected_counts_before)
    assert_request(clients.admin.delete, url=f"/admin{route}/{entity_id}")
    check_db_counts(db, expected_counts_after)


def check_global_delete_one(
    db, clients, route, admin_route, json_data, expected_counts_before, expected_counts_after
):
    def _req_count(client, client_route, model_id):
        for db_class, count in expected_counts_before.items():
            assert count_db_class(db, db_class) == count

        data = assert_request(client.delete, url=f"{client_route}/{model_id}").json()
        assert data["id"] == str(model_id)

        for db_class, count in expected_counts_after.items():
            assert count_db_class(db, db_class) == count

    model_id = assert_request(clients.admin.post, url=route, json=json_data).json()["id"]

    # user cannot use regular or admin delete routes because resource is global
    data = assert_request(
        clients.user_1.delete, url=f"{route}/{model_id}", expected_status_code=403
    ).json()
    assert data["error_code"] == "NOT_AUTHORIZED"
    assert data["message"] == "Service admin role required"

    data = assert_request(
        clients.user_1.delete, url=f"{route}/{model_id}", expected_status_code=403
    ).json()
    assert data["error_code"] == "NOT_AUTHORIZED"
    assert data["message"] == "Service admin role required"

    # admin can use both regular and admin endpoints
    _req_count(clients.admin, route, model_id)

    model_id = assert_request(clients.admin.post, url=route, json=json_data).json()["id"]
    _req_count(clients.admin, admin_route, model_id)


def _get_entity(db, entity_id) -> Entity:
    q = sa.select(Entity).where(Entity.id == entity_id)
    return db.execute(q).scalars().one()


def check_activity_create_one__unauthorized_entities(
    db,
    route,
    client_user_1,
    json_data,
    u1_private_entity_id,
    u2_private_entity_id,
    u2_public_entity_id,
):
    """Do not allow associations with entities that are not authorized to the user."""

    # sanity check to ensure that authorized_project_id and authorized_public are consistent
    e1 = _get_entity(db, entity_id=u1_private_entity_id)
    e2 = _get_entity(db, entity_id=u2_private_entity_id)
    e3 = _get_entity(db, entity_id=u2_public_entity_id)
    assert e1.authorized_public is False
    assert e2.authorized_public is False
    assert e3.authorized_public is True
    assert e1.authorized_project_id != e2.authorized_project_id
    assert e2.authorized_project_id == e3.authorized_project_id

    # user1 is forbidden to create Usage association with entity created by user2
    unauthorized_used = json_data | {
        "used_ids": [str(u2_private_entity_id)],
        "generated_ids": [str(u1_private_entity_id)],
    }
    assert_request(client_user_1.post, url=route, json=unauthorized_used, expected_status_code=404)

    # user1 is forbidden to create Generation association with entity created by user2
    unauthorized_used = json_data | {
        "used_ids": [str(u1_private_entity_id)],
        "generated_ids": [str(u2_private_entity_id)],
    }
    assert_request(client_user_1.post, url=route, json=unauthorized_used, expected_status_code=404)

    # user1 is forbidden to create both associations with entities created by user 2
    unauthorized_used = json_data | {
        "used_ids": [str(u2_private_entity_id)],
        "generated_ids": [str(u2_private_entity_id)],
    }
    assert_request(client_user_1.post, url=route, json=unauthorized_used, expected_status_code=404)

    # user 1 is allowed to create Usage with public entity created by user2
    authorized_used = json_data | {
        "used_ids": [str(u2_public_entity_id)],
        "generated_ids": [str(u1_private_entity_id)],
    }
    assert_request(client_user_1.post, url=route, json=authorized_used, expected_status_code=200)

    # user 1 is allowed to create Generation with public entity created by user2
    authorized_used = json_data | {
        "used_ids": [str(u1_private_entity_id)],
        "generated_ids": [str(u2_public_entity_id)],
    }
    assert_request(client_user_1.post, url=route, json=authorized_used, expected_status_code=200)

    # user 1 is allowed to create both with public entity created by user2
    authorized_used = json_data | {
        "used_ids": [str(u2_public_entity_id)],
        "generated_ids": [str(u2_public_entity_id)],
    }
    assert_request(client_user_1.post, url=route, json=authorized_used, expected_status_code=200)


def check_activity_update_one(
    client, client_admin, route, admin_route, used_id, generated_id, constructor_func
):
    entity_id = constructor_func(
        used_ids=[str(used_id)],
        generated_ids=[],
    )

    end_time_1 = datetime.now(UTC)
    end_time_2 = datetime.now(UTC)

    # if not in the same project, nobody can update the activity in regular route
    data = assert_request(
        client_admin.patch,
        url=f"{route}/{entity_id}",
        json={"end_time": str(end_time_1)},
        expected_status_code=404,
    ).json()
    assert data["error_code"] == "ENTITY_NOT_FOUND"
    assert "not found" in data["message"]

    # regular user cannot hit admin endpoint
    data = assert_request(
        client.patch,
        url=f"{admin_route}/{entity_id}",
        json={"end_time": str(end_time_1)},
        expected_status_code=403,
    ).json()
    assert data["error_code"] == "NOT_AUTHORIZED"
    assert data["message"] == "Service admin role required"

    entity_id = constructor_func(
        used_ids=[str(used_id)],
        generated_ids=[],
    )

    # user can update the activity in regular route
    data = assert_request(
        client.patch,
        url=f"{route}/{entity_id}",
        json={"end_time": str(end_time_1)},
    ).json()
    assert DateTimeAdapter.validate_python(data["end_time"]) == end_time_1
    assert len(data["generated"]) == 0

    # admin can update the activity in admin route
    data = assert_request(
        client_admin.patch,
        url=f"{admin_route}/{entity_id}",
        json={
            "end_time": str(end_time_2),
            "generated_ids": [str(generated_id)],
        },
    ).json()

    assert DateTimeAdapter.validate_python(data["end_time"]) == end_time_2
    assert len(data["generated"]) == 1
    assert data["generated"][0]["id"] == str(generated_id)


def check_activity_update_one__fail_if_generated_ids_unauthorized(
    db,
    route,
    client_user_1,
    json_data,
    u1_private_entity_id,
    u2_private_entity_id,
):
    """Test that it is not allowed to update generated_ids with unauthorized entities."""
    # sanity check to ensure that authorized_project_id and authorized_public are consistent
    e1 = _get_entity(db, entity_id=u1_private_entity_id)
    e2 = _get_entity(db, entity_id=u2_private_entity_id)
    assert e1.authorized_public is False
    assert e2.authorized_public is False
    assert e1.authorized_project_id != e2.authorized_project_id

    json_data |= {
        "used_ids": [str(u1_private_entity_id)],
        "generated_ids": [],
    }

    data = assert_request(client_user_1.post, url=route, json=json_data).json()

    update_json = {
        "generated_ids": [str(u2_private_entity_id)],
    }
    data = assert_request(
        client_user_1.patch, url=f"{route}/{data['id']}", json=update_json, expected_status_code=404
    ).json()
    assert data["details"] == f"Cannot access entities {u2_private_entity_id}"


def check_activity_update_one__fail_if_generated_ids_exists(
    client, route, entity_id_1, entity_id_2, constructor_func
):
    gen1 = constructor_func(
        used_ids=[str(entity_id_1)],
        generated_ids=[str(entity_id_2)],
    )
    update_json = {
        "generated_ids": [str(entity_id_1)],
    }
    data = assert_request(
        client.patch, url=f"{route}/{gen1}", json=update_json, expected_status_code=409
    ).json()
    assert data["details"] == "It is forbidden to update generated_ids if they exist."


def check_activity_read_many(
    *,
    route: str,
    admin_route: str,
    clients: ClientProxies,
    extra_json_data: dict | None = None,
):
    json_data = {
        "start_time": str(datetime.now(UTC)),
        "end_time": str(datetime.now(UTC)),
        "used_ids": [],
        "status": "done",
        "executor": str(ExecutorType.distributed_job),
        "execution_id": "1739b817-26bb-4dad-93f4-0279a1b2cf6e",
    }

    if extra_json_data:
        json_data |= extra_json_data

    # register entities with users in different projects
    u1_private = assert_request(
        clients.user_1.post, url=route, json=json_data | {"authorized_public": False}
    ).json()
    u1_public = assert_request(
        clients.user_1.post, url=route, json=json_data | {"authorized_public": True}
    ).json()
    u2_private = assert_request(
        clients.user_2.post, url=route, json=json_data | {"authorized_public": False}
    ).json()
    u2_public = assert_request(
        clients.user_2.post, url=route, json=json_data | {"authorized_public": True}
    ).json()

    def req(client, client_route, expected_status_code=200):
        return assert_request(
            client.get, url=client_route, expected_status_code=expected_status_code
        ).json()

    # user1 can get their entities and user2's public
    results = req(clients.user_1, route)["data"]
    assert {r["id"] for r in results} == {u1_private["id"], u1_public["id"], u2_public["id"]}

    # user not allowed using admin route
    data = req(clients.user_1, admin_route, expected_status_code=403)
    assert data["message"] == "Service admin role required"

    # same for user2
    results = req(clients.user_2, route)["data"]
    assert {r["id"] for r in results} == {u2_private["id"], u2_public["id"], u1_public["id"]}

    # user not allowed using admin route
    data = req(clients.user_2, admin_route, expected_status_code=403)
    assert data["message"] == "Service admin role required"

    # admin using the user route has access only to public entities (no project headers)
    results = req(clients.admin, route)["data"]
    assert all(r["authorized_public"] for r in results)

    # admin on admin route can get them all
    results = req(clients.admin, admin_route)["data"]
    assert {r["id"] for r in results} == {
        u1_private["id"],
        u1_public["id"],
        u2_private["id"],
        u2_public["id"],
    }


def check_entity_update_one__fail_if_nested_ids_unauthorized(
    db,
    route,
    client_user_1,
    json_data,
    u2_private_entity_id,
    relationship_key,
):
    """Test that it is not allowed to update nested ids with unauthorized entities."""
    # sanity check to ensure that authorized_project_id and authorized_public are consistent
    e2 = _get_entity(db, entity_id=u2_private_entity_id)
    assert e2.authorized_public is False

    # create an entity without relationships
    json_data |= {
        relationship_key: [],
    }
    data = assert_request(client_user_1.post, url=route, json=json_data).json()

    # update the entity with invalid relationships
    update_json = {
        relationship_key: [{"id": str(u2_private_entity_id)}],
    }
    data = assert_request(
        client_user_1.patch, url=f"{route}/{data['id']}", json=update_json, expected_status_code=404
    ).json()
    assert data["details"] == f"Cannot access entities {u2_private_entity_id}"


def check_entity_update_one__fail_if_nested_ids_exists(
    db,
    route,
    client_user_1,
    json_data,
    u1_private_entity_id,
    relationship_key,
):
    # sanity check to ensure that authorized_project_id and authorized_public are consistent
    e1 = _get_entity(db, entity_id=u1_private_entity_id)
    assert e1.authorized_public is False

    # create an entity with valid relationships
    json_data |= {
        relationship_key: [{"id": str(u1_private_entity_id)}],
    }
    data = assert_request(client_user_1.post, url=route, json=json_data).json()

    # update the entity when the nested relationships exist already
    update_json = {
        relationship_key: [{"id": str(u1_private_entity_id)}],
    }
    data = assert_request(
        client_user_1.patch, url=f"{route}/{data['id']}", json=update_json, expected_status_code=409
    ).json()
    assert data["details"] == f"It is forbidden to update {relationship_key} if they exist."


def s3_key_exists(s3_client, key: str, storage_type=StorageType.aws_s3_internal) -> bool:
    bucket = storages[storage_type].bucket

    try:
        s3_client.head_object(Bucket=bucket, Key=key)
    except botocore.exceptions.ClientError as e:
        if e.response["Error"]["Code"] == "404":
            return False
        msg = "Unexpected error"
        raise RuntimeError(msg) from e

    return True


def s3_multipart_upload_exists(s3_client, upload_id, bucket):
    response = s3_client.list_multipart_uploads(Bucket=bucket)
    upload_ids = {u["UploadId"] for u in response.get("Uploads", [])}
    return upload_id in upload_ids


def check_admin_create_one(
    *,
    db,
    clients: ClientProxies,
    route: str,
    admin_route: str,
    json_data: dict,
    mock_virtual_lab_api,
) -> dict:
    """Check the admin create in PROJECT_ID by an admin who isn't a member of the project.

    Args:
        db: the database session.
        clients: the test clients.
        route: the user route, used to check that the created resource is readable.
        admin_route: the admin route.
        json_data: the payload of the user create, valid for a resource in PROJECT_ID.
        mock_virtual_lab_api: the fixture mocking virtual-lab-manager.

    Returns:
        the created resource.
    """
    mock_virtual_lab_api(PROJECT_ID, VIRTUAL_LAB_ID)
    mock_virtual_lab_api(MISSING_ID, status_code=403)
    admin = clients.admin_not_member
    admin_json_data = json_data | {"authorized_project_id": PROJECT_ID}

    data = assert_request(
        clients.user_1.post,
        url=admin_route,
        json=admin_json_data,
        headers=PROJECT_HEADERS,
        expected_status_code=403,
    ).json()
    assert data["message"] == AuthErrorReason.ADMIN_REQUIRED

    # the project is required in the payload, also when given in the headers
    data = assert_request(
        admin.post,
        url=admin_route,
        json=json_data,
        headers=PROJECT_HEADERS,
        expected_status_code=422,
    ).json()
    assert data["error_code"] == ApiErrorCode.INVALID_REQUEST

    data = assert_request(
        admin.post,
        url=admin_route,
        json=json_data | {"authorized_project_id": MISSING_ID},
        expected_status_code=422,
    ).json()
    assert data["error_code"] == ApiErrorCode.PROJECT_NOT_FOUND

    # the project headers are ignored
    data = assert_request(
        admin.post, url=admin_route, json=admin_json_data, headers=UNRELATED_PROJECT_HEADERS
    ).json()
    row = _check_created_by_admin_not_member(db, admin_route, data)
    assert str(row.authorized_project_id) == PROJECT_ID

    read_data = assert_request(clients.user_1.get, url=f"{route}/{data['id']}").json()
    assert read_data["id"] == data["id"]
    return data


def check_admin_create_one_without_project(
    *,
    db,
    clients: ClientProxies,
    admin_route: str,
    json_data: dict,
) -> dict:
    """Check the admin create of a resource without a project, ignoring the project headers.

    Used for the global resources, and for the associations to entities in any project.

    Args:
        db: the database session.
        clients: the test clients.
        admin_route: the admin route.
        json_data: the payload.

    Returns:
        the created resource.
    """
    data = assert_request(
        clients.user_1.post, url=admin_route, json=json_data, expected_status_code=403
    ).json()
    assert data["message"] == AuthErrorReason.ADMIN_REQUIRED

    data = assert_request(
        clients.admin_not_member.post,
        url=admin_route,
        json=json_data,
        headers=UNRELATED_PROJECT_HEADERS,
    ).json()
    row = _check_created_by_admin_not_member(db, admin_route, data)
    assert not hasattr(row, "authorized_project_id")
    return data


def _check_created_by_admin_not_member(db, admin_route: str, data: dict):
    """Check in the db that the admin is the creator, since not all the responses include it."""
    route = ResourceRoute(admin_route.removeprefix("/admin/"))
    row = db.get(RESOURCE_TYPE_TO_CLASS[route_to_type(route)], uuid.UUID(data["id"]))
    assert str(row.created_by_id) == ADMIN_NOT_MEMBER_SUB_ID
    assert str(row.updated_by_id) == ADMIN_NOT_MEMBER_SUB_ID
    return row


def add_validation_results(client, entity_id, passed_values: list[bool]) -> None:
    """Add one validation result to the entity for each value in passed_values."""
    for i, passed in enumerate(passed_values):
        assert_request(
            client.post,
            url="/validation-result",
            json={
                "name": f"validation-{i}",
                "description": "test",
                "passed": passed,
                "validated_entity_id": str(entity_id),
                "authorized_public": False,
            },
        )


def assign_validation_outcomes(client, entity_ids: list[str]) -> dict[ValidationOutcome, str]:
    """Add validation results to 3 entities, so that each one has a different outcome."""
    not_validated_id, passed_id, failed_id = entity_ids
    add_validation_results(client, passed_id, [True, True])
    add_validation_results(client, failed_id, [True, False])
    return {
        ValidationOutcome.not_validated: not_validated_id,
        ValidationOutcome.passed: passed_id,
        ValidationOutcome.failed: failed_id,
    }


def check_validation_outcome(client, route: str, ids_by_outcome: dict[ValidationOutcome, str]):
    """Check the validation outcome returned and filtered by the endpoints of the given route."""
    all_ids = list(ids_by_outcome.values())

    for outcome, entity_id in ids_by_outcome.items():
        data = assert_request(client.get, url=f"{route}/{entity_id}").json()
        assert data["validation_outcome"] == outcome

    data = assert_request(client.get, url=route, params={"id__in": all_ids}).json()["data"]
    assert {d["id"]: d["validation_outcome"] for d in data} == {
        entity_id: outcome for outcome, entity_id in ids_by_outcome.items()
    }

    for outcome, entity_id in ids_by_outcome.items():
        response = assert_request(
            client.get, url=route, params={"id__in": all_ids, "validation_outcome": outcome}
        ).json()
        assert [d["id"] for d in response["data"]] == [entity_id]
        assert response["pagination"]["total_items"] == 1

    outcomes = [ValidationOutcome.passed, ValidationOutcome.failed]
    data = assert_request(
        client.get, url=route, params={"id__in": all_ids, "validation_outcome__in": outcomes}
    ).json()["data"]
    assert {d["id"] for d in data} == {ids_by_outcome[outcome] for outcome in outcomes}
