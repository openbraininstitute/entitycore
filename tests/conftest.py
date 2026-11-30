import itertools as it
import os
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

import boto3
import botocore.client
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.requests import Request
from types_boto3_s3 import S3Client

import app.dependencies.db as db_module
from app.application import app
from app.config import settings, storages
from app.db.model import (
    Agent,
    AnalysisNotebookEnvironment,
    AnalysisNotebookResult,
    AnalysisNotebookTemplate,
    BrainAtlas,
    CellMorphology,
    Circuit,
    Contribution,
    EmbeddingMixin,
    EMCellMesh,
    EMDenseReconstructionDataset,
    EModel,
    ETypeClass,
    ETypeClassification,
    ExternalUrl,
    IonChannel,
    IonChannelModel,
    MEModel,
    MTypeClass,
    MTypeClassification,
    Organization,
    PlaceholderCellMorphologyProtocol,
    PlatformUser,
    Publication,
    ResearchLog,
    Role,
    Simulation,
    SimulationCampaign,
    SimulationResult,
    Subject,
    TaskResult,
)
from app.db.types import (
    CellMorphologyGenerationType,
    EntityLifecycleStatus,
    EntityType,
    StorageType,
    TargetSimulator,
    TaskResultType,
)
from app.dependencies import auth
from app.logger import configure_logging
from app.schemas.auth import UserContext, UserProfile, UserProjectGroup
from app.schemas.external_url import ExternalUrlCreate

from . import utils
from .utils import (
    ADMIN_NOT_MEMBER_SUB_ID,
    ADMIN_SUB_ID,
    AUTH_HEADER_ADMIN,
    AUTH_HEADER_ADMIN_NOT_MEMBER,
    AUTH_HEADER_MAINTAINER_1,
    AUTH_HEADER_MAINTAINER_2,
    AUTH_HEADER_MAINTAINER_3,
    AUTH_HEADER_USER_1,
    AUTH_HEADER_USER_1_TWO_PROJECTS,
    AUTH_HEADER_USER_2,
    AUTH_HEADER_USER_3,
    PROJECT_HEADERS,
    PROJECT_ID,
    TOKEN_ADMIN,
    TOKEN_ADMIN_NOT_MEMBER,
    TOKEN_MAINTAINER_1,
    TOKEN_MAINTAINER_2,
    TOKEN_MAINTAINER_3,
    TOKEN_USER_1,
    TOKEN_USER_1_TWO_PROJECTS,
    TOKEN_USER_2,
    TOKEN_USER_3,
    UNRELATED_PROJECT_HEADERS,
    UNRELATED_PROJECT_ID,
    UNRELATED_VIRTUAL_LAB_ID,
    USER_SUB_ID_1,
    USER_SUB_ID_2,
    USER_SUB_ID_3,
    VIRTUAL_LAB_API_TEST_URL,
    VIRTUAL_LAB_ID,
    ClientProxies,
    ClientProxy,
    add_contribution,
    add_db,
    assert_request,
    create_electrical_cell_recording_id_with_assets,
    create_ion_channel_recording_id_with_assets,
)

if TYPE_CHECKING:
    from app.db.session import DatabaseSessionManager


@pytest.fixture(scope="session", autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _setup_env_variables():
    # Mock AWS Credentials for moto
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"  # ruff:ignore[hardcoded-password-string]
    os.environ["AWS_SECURITY_TOKEN"] = "testing"  # ruff:ignore[hardcoded-password-string]
    os.environ["AWS_SESSION_TOKEN"] = "testing"  # ruff:ignore[hardcoded-password-string]


@pytest.fixture(scope="session", autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _configure_logging():
    configure_logging()


@pytest.fixture(scope="session")
def s3():
    """Return a mocked S3 client, signing with SigV4 as the clients of `get_s3_client`."""
    with mock_aws():
        yield boto3.client("s3", config=botocore.client.Config(signature_version="s3v4"))


@pytest.fixture(scope="session")
def s3_internal_bucket():
    return storages[StorageType.aws_s3_internal].bucket


@pytest.fixture(scope="session")
def s3_open_bucket():
    return storages[StorageType.aws_s3_open].bucket


@pytest.fixture(scope="session")
def _create_buckets(s3: S3Client, s3_internal_bucket, s3_open_bucket):
    s3.create_bucket(Bucket=s3_internal_bucket)
    s3.put_bucket_versioning(
        Bucket=s3_internal_bucket,
        VersioningConfiguration={"Status": "Enabled"},
    )
    s3.create_bucket(Bucket=s3_open_bucket, ACL="public-read")


@pytest.fixture
def user_context_admin():
    """Admin authenticated user."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(ADMIN_SUB_ID),
            name="Admin User",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=True,
        virtual_lab_id=None,
        project_id=None,
    )


@pytest.fixture
def user_context_admin_with_project():
    """Admin authenticated user with project-id."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(ADMIN_SUB_ID),
            name="Admin User With Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=True,
        virtual_lab_id=UUID(VIRTUAL_LAB_ID),
        project_id=UUID(PROJECT_ID),
        user_project_groups=[
            UserProjectGroup(
                virtual_lab_id=VIRTUAL_LAB_ID,
                project_id=PROJECT_ID,
                role="admin",
            ),
        ],
    )


@pytest.fixture
def user_context_user_1():
    """Regular authenticated user with project-id."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_1),
            name="Regular User With Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        virtual_lab_id=UUID(VIRTUAL_LAB_ID),
        project_id=UUID(PROJECT_ID),
        user_project_groups=[
            UserProjectGroup(
                virtual_lab_id=VIRTUAL_LAB_ID,
                project_id=PROJECT_ID,
                role="admin",
            ),
        ],
    )


@pytest.fixture
def user_context_user_1_two_projects():
    """User with admin role in both PROJECT_ID and UNRELATED_PROJECT_ID."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_1),
            name="User 1 Admin Two Projects",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        virtual_lab_id=UUID(VIRTUAL_LAB_ID),
        project_id=UUID(PROJECT_ID),
        user_project_groups=[
            UserProjectGroup(
                virtual_lab_id=VIRTUAL_LAB_ID,
                project_id=PROJECT_ID,
                role="admin",
            ),
            UserProjectGroup(
                virtual_lab_id=UNRELATED_VIRTUAL_LAB_ID,
                project_id=UNRELATED_PROJECT_ID,
                role="admin",
            ),
        ],
    )


@pytest.fixture
def user_context_user_1_two_projects_no_project(user_context_user_1_two_projects):
    """User with admin role in two projects, without project-id."""
    return user_context_user_1_two_projects.model_copy(
        update={"virtual_lab_id": None, "project_id": None}
    )


@pytest.fixture
def user_context_user_2():
    """Regular authenticated user with different project-id."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_2),
            name="Regular User With Different Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        virtual_lab_id=UUID(UNRELATED_VIRTUAL_LAB_ID),
        project_id=UUID(UNRELATED_PROJECT_ID),
    )


@pytest.fixture
def user_context_user_3():
    """Regular authenticated user with same project as user 1 but a member."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_3),
            name="Regular User With Different Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        virtual_lab_id=UUID(VIRTUAL_LAB_ID),
        project_id=UUID(PROJECT_ID),
        user_project_groups=[
            UserProjectGroup(
                virtual_lab_id=VIRTUAL_LAB_ID,
                project_id=PROJECT_ID,
                role="member",
            ),
        ],
    )


@pytest.fixture
def user_context_no_project():
    """Regular authenticated user without project-id."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(int=3),
            name="Regular User Without Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        virtual_lab_id=None,
        project_id=None,
    )


@pytest.fixture
def user_context_maintainer_1():
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_1),
            name="Maintainer With Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        is_service_maintainer=True,
        virtual_lab_id=UUID(VIRTUAL_LAB_ID),
        project_id=UUID(PROJECT_ID),
        user_project_groups=[
            UserProjectGroup(
                virtual_lab_id=VIRTUAL_LAB_ID,
                project_id=PROJECT_ID,
                role="admin",
            ),
        ],
    )


@pytest.fixture
def user_context_maintainer_2():
    """Maintainer with different project-id."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_2),
            name="Maintainer With Different Project Id",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        is_service_maintainer=True,
        virtual_lab_id=UUID(UNRELATED_VIRTUAL_LAB_ID),
        project_id=UUID(UNRELATED_PROJECT_ID),
    )


@pytest.fixture
def user_context_maintainer_3():
    """Maintainer ony with user_project_ids."""
    return UserContext(
        profile=UserProfile(
            subject=UUID(USER_SUB_ID_1),
            name="Maintainer With Project id from Groups",
        ),
        expiration=None,
        is_authorized=True,
        is_service_admin=False,
        is_service_maintainer=True,
        user_project_groups=[
            UserProjectGroup(
                virtual_lab_id=VIRTUAL_LAB_ID,
                project_id=PROJECT_ID,
                role="admin",
            ),
        ],
    )


def _without_project(user_context: UserContext) -> UserContext:
    """Return the context of the same user, authenticated without project headers."""
    return user_context.model_copy(update={"virtual_lab_id": None, "project_id": None})


# an admin without project groups: used only on the admin routes, which ignore the headers
ADMIN_NOT_MEMBER_CONTEXT = UserContext(
    profile=UserProfile(subject=UUID(ADMIN_NOT_MEMBER_SUB_ID), name="Admin Not Member"),
    expiration=None,
    is_authorized=True,
    is_service_admin=True,
)


@pytest.fixture
def _override_check_user_info(
    monkeypatch,
    user_context_admin,
    user_context_admin_with_project,
    user_context_user_1,
    user_context_user_1_two_projects,
    user_context_user_1_two_projects_no_project,
    user_context_user_2,
    user_context_user_3,
    user_context_no_project,
    user_context_maintainer_1,
    user_context_maintainer_2,
    user_context_maintainer_3,
):
    # map (token, project-id) to the expected user_context.
    # The admin routes ignore the project headers, so every token needs an entry without project.
    mapping = {
        (TOKEN_ADMIN, None): user_context_admin,
        (TOKEN_ADMIN, UUID(PROJECT_ID)): user_context_admin_with_project,
        (TOKEN_USER_1, None): user_context_no_project,
        (TOKEN_USER_1, UUID(PROJECT_ID)): user_context_user_1,
        (TOKEN_USER_1_TWO_PROJECTS, UUID(PROJECT_ID)): user_context_user_1_two_projects,
        (TOKEN_USER_1_TWO_PROJECTS, None): user_context_user_1_two_projects_no_project,
        (TOKEN_USER_2, UUID(UNRELATED_PROJECT_ID)): user_context_user_2,
        (TOKEN_USER_2, None): _without_project(user_context_user_2),
        (TOKEN_USER_3, UUID(PROJECT_ID)): user_context_user_3,
        (TOKEN_USER_3, None): _without_project(user_context_user_3),
        (TOKEN_MAINTAINER_1, UUID(PROJECT_ID)): user_context_maintainer_1,
        (TOKEN_MAINTAINER_1, None): _without_project(user_context_maintainer_1),
        (TOKEN_MAINTAINER_2, UUID(UNRELATED_PROJECT_ID)): user_context_maintainer_2,
        (TOKEN_MAINTAINER_2, None): _without_project(user_context_maintainer_2),
        (TOKEN_MAINTAINER_3, None): user_context_maintainer_3,
        (TOKEN_ADMIN_NOT_MEMBER, None): ADMIN_NOT_MEMBER_CONTEXT,
    }

    def mock_check_user_info(*, project_context, token, http_client):  # ruff:ignore[unused-function-argument]
        return mapping[token.credentials, project_context.project_id]

    monkeypatch.setattr(auth, "_check_user_info", mock_check_user_info)


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _override_embedding_generation(monkeypatch):
    """Mock the embedding generation to avoid making actual OpenAI API calls during tests."""

    def mock_generate_embedding(text: str, model: str = "text-embedding-3-small") -> list[float]:  # ruff:ignore[unused-function-argument]
        """Return a fixed-size embedding vector filled with 0.1 values."""
        return [0.1] * EmbeddingMixin.SIZE

    # Patch the function in each service module where it's used
    monkeypatch.setattr("app.service.species.generate_embedding", mock_generate_embedding)
    monkeypatch.setattr("app.service.strain.generate_embedding", mock_generate_embedding)
    monkeypatch.setattr("app.service.brain_region.generate_embedding", mock_generate_embedding)


@pytest.fixture
def virtual_lab_api_url(monkeypatch):
    monkeypatch.setattr(settings, "VIRTUAL_LAB_API_URL", VIRTUAL_LAB_API_TEST_URL)
    return VIRTUAL_LAB_API_TEST_URL


@pytest.fixture
def mock_virtual_lab_api(httpx2_mock, virtual_lab_api_url):
    """Return a function mocking the virtual lab of a project in virtual-lab-manager."""

    def _mock(project_id=PROJECT_ID, virtual_lab_id=VIRTUAL_LAB_ID, status_code=200):
        url = f"{virtual_lab_api_url}/virtual-labs/projects/{project_id}/virtual-lab"
        json = {"data": {"project_id": str(project_id), "virtual_lab_id": str(virtual_lab_id)}}
        return httpx2_mock.get(url).respond(status_code, json=json)

    return _mock


@pytest.fixture
def mock_virtual_lab_project_mapping(mock_virtual_lab_api):
    return mock_virtual_lab_api()


@pytest.fixture(scope="session")
def session_client(_create_buckets) -> Iterator[TestClient]:
    """Run the lifespan events.

    The fixture is session-scoped so that the lifespan events are executed only once per session.
    """
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client_no_auth(session_client, _override_check_user_info):
    """Return a web client instance, not authenticated."""
    return session_client


@pytest.fixture
def client_admin(client_no_auth):
    """Return a web client instance, authenticated as service admin without a project-id."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_ADMIN)


@pytest.fixture
def client_admin_with_project(client_no_auth):
    """Return a web client instance, authenticated as service admin with a project-id."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_ADMIN | PROJECT_HEADERS)


@pytest.fixture
def client_admin_not_member(client_no_auth):
    """Return a web client instance, authenticated as service admin without project groups."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_ADMIN_NOT_MEMBER)


@pytest.fixture
def client_user_1(client_no_auth):
    """Return a web client instance, authenticated as regular user with a specific project-id."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_USER_1 | PROJECT_HEADERS)


@pytest.fixture
def client_user_1_two_projects(client_no_auth):
    """User 1 authenticated as admin of both PROJECT_ID and UNRELATED_PROJECT_ID."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_USER_1_TWO_PROJECTS | PROJECT_HEADERS)


@pytest.fixture
def client_user_1_two_projects_no_project(client_no_auth):
    """User 1 authenticated as admin of two projects, without a project-id."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_USER_1_TWO_PROJECTS)


@pytest.fixture
def client_user_2(client_no_auth):
    """Return a web client instance, authenticated as regular user with different project-id."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_USER_2 | UNRELATED_PROJECT_HEADERS)


@pytest.fixture
def client_user_3(client_no_auth):
    """Return a web client instance, authenticated as regular user with a member role."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_USER_3 | PROJECT_HEADERS)


@pytest.fixture
def client_no_project(client_no_auth):
    """Return a web client instance, authenticated as regular user without a project-id."""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_USER_1)


@pytest.fixture
def client_maintainer_1(client_no_auth):
    """Return a web client instance, authenticated as maintainer with a project-id"""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_MAINTAINER_1 | PROJECT_HEADERS)


@pytest.fixture
def client_maintainer_2(client_no_auth):
    """Return a web client instance, authenticated as maintainer with a project-id"""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_MAINTAINER_2 | UNRELATED_PROJECT_HEADERS)


@pytest.fixture
def client_maintainer_3(client_no_auth):
    """Return a web client instance, authenticated as maintainer with a project-id"""
    return ClientProxy(client_no_auth, headers=AUTH_HEADER_MAINTAINER_3)


@pytest.fixture
def client(client_user_1):
    return client_user_1


@pytest.fixture
def clients(
    client_user_1,
    client_user_2,
    client_user_3,
    client_no_project,
    client_admin,
    client_admin_with_project,
    client_admin_not_member,
    client_maintainer_1,
    client_maintainer_2,
    client_maintainer_3,
):
    return ClientProxies(
        user_1=client_user_1,
        user_2=client_user_2,
        user_3=client_user_3,
        no_project=client_no_project,
        admin=client_admin,
        admin_with_project=client_admin_with_project,
        admin_not_member=client_admin_not_member,
        maintainer_1=client_maintainer_1,
        maintainer_2=client_maintainer_2,
        maintainer_3=client_maintainer_3,
    )


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def db(session_client, monkeypatch) -> Iterator[Session]:
    """Yield a session that shares a transaction with all app requests for this test.

    The session is bound to a connection with an open transaction.
    join_transaction_mode="create_savepoint" allows the session to call commit()/rollback()
    without error even though it's joined to an external transaction. The outer transaction
    is rolled back in teardown, cleaning up all test data without needing TRUNCATE.

    monkeypatch.setattr on _get_session is used instead of app.dependency_overrides because
    a non-empty dependency_overrides causes FastAPI to re-analyze the full dependency graph
    on every request (get_dependant called ~10x more), almost doubling the test suite runtime.
    To switch back to dependency_overrides, replace the monkeypatch with:
        monkeypatch.setitem(app.dependency_overrides, db_module.get_db, _patched_get_session)
    """
    manager: DatabaseSessionManager = session_client.app.state.database_session_manager
    with manager.engine.connect() as connection:
        transaction = connection.begin()
        session = Session(
            connection,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
            join_transaction_mode="create_savepoint",
        )

        def _patched_get_session(request: Request):  # ruff:ignore[unused-function-argument]
            # expire before each request so objects inserted by test setup are reloaded
            # fresh from DB, preventing stale cached relationships (e.g. selectin) from
            # being seen by the request handler
            session.expire_all()
            with session.begin_nested():
                yield session

        monkeypatch.setattr(db_module, "_get_session", _patched_get_session)

        yield session
        session.close()
        transaction.rollback()


@pytest.fixture
def user_id(db):
    uid = UUID(USER_SUB_ID_1)
    db.execute(
        insert(PlatformUser)
        .values(
            id=uid,
            pref_label="jd courcol",
        )
        .on_conflict_do_nothing()
    )
    db.flush()
    return uid


@pytest.fixture
def person_id(db, user_id):
    return utils.create_person(
        db,
        pref_label="generic person",
        given_name="Generic",
        family_name="Person",
        created_by_id=user_id,
    ).id


@pytest.fixture
def organization_id(db, user_id):
    row = Organization(
        pref_label="ACME",
        alternative_name="A Company Making Everything",
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return row.id


@pytest.fixture
def role_id(db, user_id):
    row = Role(
        name="important role",
        role_id="important role id",
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return row.id


@pytest.fixture
def species_id(client_admin, user_id):
    response = client_admin.post(
        "/species",
        json={
            "name": "Test Species",
            "taxonomy_id": "12345",
            "created_by_id": str(user_id),
            "updated_by_id": str(user_id),
        },
    )
    assert response.status_code == 200, f"Failed to create species: {response.text}"
    data = response.json()
    assert data["name"] == "Test Species"
    assert "id" in data, f"Failed to get id for species: {data}"
    return data["id"]


@pytest.fixture
def strain_id(client_admin, species_id, user_id):
    response = client_admin.post(
        "/strain",
        json={
            "name": "Test Strain",
            "taxonomy_id": "Taxonomy ID",
            "species_id": species_id,
            "created_by_id": str(user_id),
            "updated_by_id": str(user_id),
        },
    )
    assert response.status_code == 200, f"Failed to create strain: {response.text}"
    data = response.json()
    assert data["taxonomy_id"] == "Taxonomy ID"
    assert "id" in data, f"Failed to get id for strain: {data}"
    return data["id"]


@pytest.fixture
def subject_id(db, species_id, user_id, strain_id):
    return str(
        add_db(
            db,
            Subject(
                name="my-subject",
                description="my-description",
                species_id=species_id,
                strain_id=strain_id,
                age_value=timedelta(days=14),
                age_period="postnatal",
                sex="female",
                weight=1.5,
                authorized_public=True,
                authorized_project_id=PROJECT_ID,
                created_by_id=str(user_id),
                updated_by_id=str(user_id),
            ),
        ).id
    )


@pytest.fixture
def license_id(client_admin, user_id):
    response = client_admin.post(
        "/license",
        json={
            "name": "Test License",
            "description": "a license description",
            "label": "test label",
            "created_by_id": str(user_id),
            "updated_by_id": str(user_id),
        },
    )
    assert response.status_code == 200, f"Failed to create license: {response.text}"
    data = response.json()
    assert "id" in data, f"Failed to get id for license: {data}"
    return data["id"]


@pytest.fixture
def brain_region_hierarchy_id(db, user_id, species_id):
    return utils.create_hiearchy_name(
        db, name="AIBS", species_id=species_id, created_by_id=user_id
    ).id


@pytest.fixture
def brain_region_id(db, brain_region_hierarchy_id, user_id):
    return str(
        utils.create_brain_region(
            db, brain_region_hierarchy_id, 64, "RedRegion", created_by_id=user_id
        ).id
    )


@pytest.fixture
def brain_atlas_id(db, brain_region_hierarchy_id, user_id, species_id):
    return add_db(
        db,
        BrainAtlas(
            name="test brain atlas",
            description="test brain atlas description",
            species_id=species_id,
            hierarchy_id=brain_region_hierarchy_id,
            authorized_project_id=PROJECT_ID,
            authorized_public=True,
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    ).id


@pytest.fixture
def morphology_id(db, client, subject_id, brain_region_id, user_id, cell_morphology_protocol_id):
    model_id = utils.create_cell_morphology_id(
        client,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        authorized_public=False,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
    )
    mtype = add_db(
        db,
        MTypeClass(
            pref_label="m1",
            alt_label="m1",
            definition="m1d",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )
    add_db(
        db,
        MTypeClassification(
            entity_id=model_id,
            mtype_class_id=mtype.id,
            created_by_id=user_id,
            updated_by_id=user_id,
            authorized_public=False,
            authorized_project_id=PROJECT_ID,
        ),
    )
    return model_id


@pytest.fixture
def public_morphology_id(client, subject_id, brain_region_id, cell_morphology_protocol_id):
    model_id = utils.create_cell_morphology_id(
        client,
        subject_id=subject_id,
        brain_region_id=brain_region_id,
        cell_morphology_protocol_id=cell_morphology_protocol_id,
        authorized_public=True,
    )
    return model_id


@pytest.fixture
def mtype_class_id(db, user_id):
    return str(
        add_db(
            db,
            MTypeClass(
                pref_label="mtype-pref-label",
                alt_label="mtype-alt-label",
                definition="mtype-definition",
                created_by_id=str(user_id),
                updated_by_id=str(user_id),
            ),
        ).id
    )


@pytest.fixture
def validation_result_id(client, morphology_id, user_id):
    return assert_request(
        client.post,
        url="/validation-result",
        json={
            "name": "test_validation_result",
            "description": "Step at 130% of rheobase.",
            "passed": True,
            "validated_entity_id": str(morphology_id),
            "authorized_public": False,
            "created_by_id": str(user_id),
            "updated_by_id": str(user_id),
        },
    ).json()["id"]


@pytest.fixture
def memodel_calibration_result_id(client, memodel_id):
    return assert_request(
        client.post,
        url="/memodel-calibration-result",
        json={
            "name": "test_memodel_calibration_result",
            "calibrated_entity_id": str(memodel_id),
            "authorized_public": False,
            "threshold_current": 0.8,
            "holding_current": 0.2,
            "rin": 100.0,  # Optional field, can be None
        },
    ).json()["id"]


CreateIds = Callable[[int], list[str]]


@pytest.fixture
def agents(db: Session, user_id):
    organization_1 = add_db(
        db,
        Organization(
            pref_label="test_organization_1",
            alternative_name="alt name 1",
            created_by_id=user_id,
            updated_by_id=user_id,
        ),
    )
    person_1 = utils.create_person(
        db,
        pref_label="test_person_1",
        given_name="given name 1",
        family_name="family name 1",
        created_by_id=user_id,
    )
    role = add_db(
        db, Role(role_id=1, name="test role", created_by_id=user_id, updated_by_id=user_id)
    )

    return organization_1, person_1, role


def add_contributions(
    db: Session, agents: tuple[Agent, Agent, Role], entity_id: uuid.UUID, created_by_id: UUID
):
    agent_1, agent_2, role = agents
    add_db(
        db,
        Contribution(
            agent_id=agent_1.id,
            role_id=role.id,
            entity_id=entity_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )
    add_db(
        db,
        Contribution(
            agent_id=agent_2.id,
            role_id=role.id,
            entity_id=entity_id,
            created_by_id=created_by_id,
            updated_by_id=created_by_id,
        ),
    )


@pytest.fixture
def create_emodel_ids(
    client, db, morphology_id, brain_region_id, species_id, strain_id, agents, user_id
) -> CreateIds:
    def _create_emodels(count: int) -> list[str]:
        emodel_ids: list[str] = []
        for i in range(count):
            emodel_id = assert_request(
                client.post,
                url="/emodel",
                json={
                    "name": f"{i}",
                    "brain_region_id": str(brain_region_id),
                    "description": f"{i}_description",
                    "species_id": str(species_id),
                    "strain_id": str(strain_id),
                    "iteration": "test iteration",
                    "score": 10 * i,
                    "seed": -1,
                    "exemplar_morphology_id": str(morphology_id),
                    "authorized_public": False,
                },
            ).json()["id"]

            add_contributions(db, agents, emodel_id, created_by_id=user_id)
            etype = add_db(
                db,
                ETypeClass(
                    pref_label=f"etype-emodel-{i}",
                    alt_label=f"etype-emodel-{i}",
                    definition="e1d",
                    created_by_id=user_id,
                    updated_by_id=user_id,
                ),
            )
            add_db(
                db,
                ETypeClassification(
                    entity_id=emodel_id,
                    etype_class_id=etype.id,
                    created_by_id=user_id,
                    updated_by_id=user_id,
                    authorized_public=False,
                    authorized_project_id=PROJECT_ID,
                ),
            )

            emodel_ids.append(str(emodel_id))

        return emodel_ids

    return _create_emodels


@pytest.fixture
def emodel_id(create_emodel_ids: CreateIds) -> str:
    return create_emodel_ids(1)[0]


@pytest.fixture
def public_emodel_id(client, brain_region_id, species_id, strain_id, public_morphology_id):
    return assert_request(
        client.post,
        url="/emodel",
        json={
            "name": "name",
            "brain_region_id": str(brain_region_id),
            "description": "description",
            "species_id": str(species_id),
            "strain_id": str(strain_id),
            "iteration": "test iteration",
            "score": 10,
            "seed": -1,
            "exemplar_morphology_id": str(public_morphology_id),
            "authorized_public": True,
        },
    ).json()["id"]


@pytest.fixture
def create_memodel_ids(
    db, morphology_id, brain_region_id, species_id, strain_id, emodel_id, agents, user_id
) -> CreateIds:
    def _create_memodel_ids(count: int) -> list[str]:
        memodel_ids: list[str] = []
        for i in range(count):
            memodel_id = add_db(
                db,
                MEModel(
                    name=f"{i}",
                    description=f"{i}_description",
                    brain_region_id=brain_region_id,
                    species_id=species_id,
                    strain_id=strain_id,
                    morphology_id=morphology_id,
                    emodel_id=emodel_id,
                    authorized_public=False,
                    authorized_project_id=PROJECT_ID,
                    created_by_id=user_id,
                    updated_by_id=user_id,
                    validation_status="created",
                ),
            ).id

            add_contributions(db, agents, memodel_id, created_by_id=user_id)

            emodel = db.get(EModel, emodel_id)
            morphology = db.get(CellMorphology, morphology_id)

            add_db(
                db,
                MTypeClassification(
                    entity_id=memodel_id,
                    mtype_class_id=morphology.mtypes[0].id,
                    created_by_id=user_id,
                    updated_by_id=user_id,
                    authorized_public=False,
                    authorized_project_id=PROJECT_ID,
                ),
            )
            add_db(
                db,
                ETypeClassification(
                    entity_id=memodel_id,
                    etype_class_id=emodel.etypes[0].id,
                    created_by_id=user_id,
                    updated_by_id=user_id,
                    authorized_public=False,
                    authorized_project_id=PROJECT_ID,
                ),
            )

            memodel_ids.append(str(memodel_id))

        return memodel_ids

    return _create_memodel_ids


@pytest.fixture
def memodel_id(create_memodel_ids: CreateIds) -> str:
    return create_memodel_ids(1)[0]


@pytest.fixture
def public_memodel_id(
    client, brain_region_id, species_id, strain_id, public_morphology_id, public_emodel_id
):
    return assert_request(
        client.post,
        url="/memodel",
        json={
            "name": "name",
            "brain_region_id": str(brain_region_id),
            "description": "description",
            "species_id": str(species_id),
            "strain_id": str(strain_id),
            "morphology_id": str(public_morphology_id),
            "emodel_id": str(public_emodel_id),
            "authorized_public": True,
        },
    ).json()["id"]


class EModelIds(BaseModel):
    emodel_ids: list[str]
    species_ids: list[str]
    brain_region_ids: list[uuid.UUID]
    morphology_ids: list[str]


@dataclass
class MEModels:
    memodels: list[MEModel]
    species_ids: list[str]
    brain_region_ids: list[uuid.UUID]
    morphology_ids: list[str]
    emodel_ids: list[str]
    agent_ids: list[str]


@pytest.fixture
def ion_channel_model_id(client, brain_region_id, subject_id):
    data = assert_request(
        client.post,
        url="/ion-channel-model",
        json={
            "name": "ion-channel-model",
            "description": "Test ICM Description",
            "nmodl_suffix": "test_icm",
            "temperature_celsius": 0,
            "neuron_block": {},
            "brain_region_id": brain_region_id,
            "subject_id": subject_id,
        },
    ).json()
    return data["id"]


@pytest.fixture
def ion_channel_models(db, user_id, brain_region_id, subject_id):
    return [
        add_db(
            db,
            IonChannelModel(
                description="Test ICM Description",
                name=f"i-{i}",
                nmodl_suffix="test_icm",
                temperature_celsius=0,
                neuron_block={},
                brain_region_id=str(brain_region_id),
                subject_id=str(subject_id),
                authorized_public=False,
                created_by_id=str(user_id),
                updated_by_id=str(user_id),
                authorized_project_id=PROJECT_ID,
            ),
        )
        for i in range(2)
    ]


@pytest.fixture
def faceted_emodel_ids(
    db: Session,
    client,
    user_id,
    species_id,
    ion_channel_models,
    cell_morphology_protocol_id,
):
    subject_ids, species_ids, _ = utils.create_subject_ids(db, created_by_id=user_id, n=2)

    hierarchy_name = utils.create_hiearchy_name(
        db, name="test_hier", species_id=species_id, created_by_id=user_id
    )
    brain_region_ids = [
        utils.create_brain_region(
            db,
            hierarchy_id=hierarchy_name.id,
            annotation_value=i,
            name=f"region{i}",
            created_by_id=user_id,
        ).id
        for i in range(2)
    ]

    morphology_ids = [
        str(
            utils.create_cell_morphology_id(
                client,
                subject_id=subject_ids[i],
                brain_region_id=brain_region_ids[i],
                cell_morphology_protocol_id=cell_morphology_protocol_id,
                authorized_public=False,
                name=f"test exemplar morphology {i}",
            )
        )
        for i in range(2)
    ]

    emodel_ids = []
    for i, (local_species_id, brain_region_id, morphology_id) in enumerate(
        it.product(species_ids, brain_region_ids, morphology_ids)
    ):
        emodel_id = assert_request(
            client.post,
            url="/emodel",
            json={
                "name": f"e-{i}",
                "brain_region_id": str(brain_region_id),
                "description": f"emodel-desc-{i}",
                "species_id": str(local_species_id),
                "iteration": "test iteration",
                "score": 10 * i,
                "seed": -1,
                "exemplar_morphology_id": str(morphology_id),
                "authorized_public": False,
                "created_by_id": str(user_id),
                "updated_by_id": str(user_id),
                "ion_channel_models": [
                    {"id": str(ion_channel_model.id)} for ion_channel_model in ion_channel_models
                ],
            },
        ).json()["id"]

        emodel_ids.append(str(emodel_id))

    return EModelIds(
        emodel_ids=emodel_ids,
        species_ids=species_ids,
        brain_region_ids=brain_region_ids,
        morphology_ids=morphology_ids,
    )


@pytest.fixture
def faceted_memodels(
    db: Session,
    client: TestClient,
    species_id,
    agents: tuple[Agent, Agent, Role],
    cell_morphology_protocol_id,
    user_id,
):
    subject_ids, species_ids, _ = utils.create_subject_ids(db, created_by_id=user_id, n=2)

    hierarchy_name = utils.create_hiearchy_name(
        db, name="test_hier", species_id=species_id, created_by_id=user_id
    )
    brain_region_ids = [
        utils.create_brain_region(db, hierarchy_name.id, i, f"region{i}", created_by_id=user_id).id
        for i in range(2)
    ]

    morphology_ids = [
        str(
            utils.create_cell_morphology_id(
                client,
                subject_id=subject_ids[i],
                brain_region_id=brain_region_ids[i],
                cell_morphology_protocol_id=cell_morphology_protocol_id,
                authorized_public=False,
                name=f"test morphology {i}",
            )
        )
        for i in range(2)
    ]

    emodel_ids = [
        str(
            add_db(
                db,
                EModel(
                    name=f"{i}",
                    description=f"description-{i}",
                    brain_region_id=brain_region_ids[i],
                    species_id=species_ids[i],
                    exemplar_morphology_id=morphology_ids[i],
                    authorized_public=False,
                    authorized_project_id=PROJECT_ID,
                    created_by_id=user_id,
                    updated_by_id=user_id,
                ),
            ).id
        )
        for i in range(2)
    ]

    agent_ids = [str(agents[0].id), str(agents[1].id)]

    memodels = []

    for i, (local_species_id, brain_region_id, morphology_id, emodel_id) in enumerate(
        it.product(species_ids, brain_region_ids, morphology_ids, emodel_ids)
    ):
        memodel = add_db(
            db,
            MEModel(
                name=f"m-{i}",
                description="foo" if local_species_id == species_ids[0] else "bar",
                brain_region_id=brain_region_id,
                species_id=local_species_id,
                strain_id=None,
                morphology_id=morphology_id,
                emodel_id=emodel_id,
                authorized_public=False,
                authorized_project_id=PROJECT_ID,
                created_by_id=user_id,
                updated_by_id=user_id,
                validation_status="created",
            ),
        )

        add_contributions(db, agents, memodel.id, created_by_id=user_id)

        memodels.append(memodel)

    return MEModels(
        memodels=memodels,
        emodel_ids=emodel_ids,
        morphology_ids=morphology_ids,
        species_ids=species_ids,
        brain_region_ids=brain_region_ids,
        agent_ids=agent_ids,
    )


@pytest.fixture
def electrical_cell_recording_json_data(brain_region_id, subject_id, license_id):
    return {
        "name": "my-name",
        "description": "my-description",
        "subject_id": subject_id,
        "brain_region_id": str(brain_region_id),
        "license_id": str(license_id),
        "recording_location": ["soma[0]_0.5"],
        "recording_type": "intracellular",
        "recording_origin": "in_vivo",
        "ljp": 11.5,
        "authorized_public": False,
    }


@pytest.fixture
def trace_id_minimal(client, electrical_cell_recording_json_data):
    return utils.create_electrical_cell_recording_id(client, electrical_cell_recording_json_data)


@pytest.fixture
def public_trace_id_minimal(client, electrical_cell_recording_json_data):
    return utils.create_electrical_cell_recording_id(
        client, electrical_cell_recording_json_data | {"authorized_public": True}
    )


@pytest.fixture
def trace_id_minimal_user_2(client_user_2, electrical_cell_recording_json_data):
    return utils.create_electrical_cell_recording_id(
        client_user_2, electrical_cell_recording_json_data | {"authorized_public": False}
    )


@pytest.fixture
def public_trace_id_minimal_user_2(client_user_2, electrical_cell_recording_json_data):
    return utils.create_electrical_cell_recording_id(
        client_user_2, electrical_cell_recording_json_data | {"authorized_public": True}
    )


@pytest.fixture
def trace_id_with_assets(db, client, tmp_path, electrical_cell_recording_json_data):
    return create_electrical_cell_recording_id_with_assets(
        db, client, tmp_path, electrical_cell_recording_json_data
    )


@pytest.fixture
def extracellular_recording_json_data(brain_region_id, subject_id, license_id):
    return {
        "name": "my-name",
        "description": "my-description",
        "subject_id": subject_id,
        "brain_region_id": str(brain_region_id),
        "license_id": str(license_id),
        "sampling_frequency": 30000.0,
        "duration": 600.0,
        "authorized_public": False,
    }


@pytest.fixture
def optical_physiology_recording_json_data(brain_region_id, subject_id, license_id):
    return {
        "name": "my-name",
        "description": "my-description",
        "subject_id": subject_id,
        "brain_region_id": str(brain_region_id),
        "license_id": str(license_id),
        "sampling_frequency": 9.0,
        "duration": 600.0,
        "imaging_modality": "widefield",
        "recording_origin": "in_vitro",
        "authorized_public": False,
    }


@pytest.fixture
def generic_dataset_json_data():
    return {
        "name": "my-dataset",
        "description": "my-description",
        "authorized_public": False,
    }


@pytest.fixture
def ion_channel_json_data():
    return {
        "name": "KCa1.1",
        "description": "ion-channel-description",
        "label": "K<sub>Ca</sub>1.1",
        "gene": "Kcnma1",
        "synonyms": ["BK channel", "BK channel alpha subunit"],
    }


@pytest.fixture
def ion_channel(db, ion_channel_json_data, user_id):
    return add_db(
        db,
        IonChannel(
            **ion_channel_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
            }
        ),
    )


@pytest.fixture
def ion_channel_recording_json_data(brain_region_id, subject_id, license_id, ion_channel):
    return {
        "name": "my-name",
        "description": "my-description",
        "subject_id": subject_id,
        "brain_region_id": str(brain_region_id),
        "license_id": str(license_id),
        "recording_location": ["soma[0]_0.5"],
        "recording_type": "intracellular",
        "recording_origin": "in_vivo",
        "ljp": 11.5,
        "cell_line": "CHO",
        "comment": "test comment",
        "authorized_public": False,
        "ion_channel_id": str(ion_channel.id),
    }


@pytest.fixture
def ion_channel_recording_id_minimal(client, ion_channel_recording_json_data):
    return utils.create_ion_channel_recording_id(client, ion_channel_recording_json_data)


@pytest.fixture
def ion_channel_recording_id_with_assets(db, client, tmp_path, ion_channel_recording_json_data):
    return create_ion_channel_recording_id_with_assets(
        db, client, tmp_path, ion_channel_recording_json_data
    )


@pytest.fixture
def root_circuit_json_data(brain_atlas_id, subject_id, brain_region_id, license_id):
    return {
        "name": "root-circuit",
        "description": "root-circuit-description",
        "number_neurons": 10_000_000,
        "number_synapses": 1_000_000_000,
        "number_connections": 100_000_000,
        "has_morphologies": True,
        "has_point_neurons": True,
        "has_spines": True,
        "has_electrical_cell_models": True,
        "scale": "whole_brain",
        "root_circuit_id": None,
        "atlas_id": str(brain_atlas_id),
        "subject_id": str(subject_id),
        "build_category": "em_reconstruction",
        "authorized_project_id": PROJECT_ID,
        "authorized_public": True,
        "brain_region_id": str(brain_region_id),
        "license_id": str(license_id),
        "target_simulator": TargetSimulator.coreneuron,
        "lifecycle_status": EntityLifecycleStatus.draft,
    }


@pytest.fixture
def root_circuit(db, root_circuit_json_data, user_id):
    return add_db(
        db,
        Circuit(
            **root_circuit_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )


@pytest.fixture
def public_root_circuit(db, root_circuit_json_data, user_id):
    return add_db(
        db,
        Circuit(
            **root_circuit_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
                "authorized_public": True,
            }
        ),
    )


@pytest.fixture
def circuit_json_data(brain_atlas_id, root_circuit, subject_id, brain_region_id, license_id):
    return {
        "name": "my-circuit",
        "description": "My Circuit",
        "has_morphologies": True,
        "has_point_neurons": False,
        "has_electrical_cell_models": True,
        "has_spines": False,
        "number_neurons": 5,
        "number_synapses": 100,
        "number_connections": 10,
        "scale": "microcircuit",
        "build_category": "computational_model",
        "atlas_id": str(brain_atlas_id),
        "root_circuit_id": str(root_circuit.id),
        "subject_id": str(subject_id),
        "brain_region_id": str(brain_region_id),
        "license_id": str(license_id),
        "authorized_public": False,
        "lifecycle_status": EntityLifecycleStatus.active,
    }


@pytest.fixture
def circuit(db, circuit_json_data, user_id, person_id, role_id):
    circuit = add_db(
        db,
        Circuit(
            **circuit_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": False,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )
    add_contribution(db, circuit.id, person_id, role_id, user_id)
    return circuit


@pytest.fixture
def public_circuit(db, circuit_json_data, user_id, person_id, role_id):
    circuit = add_db(
        db,
        Circuit(
            **circuit_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": True,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )
    add_contribution(db, circuit.id, person_id, role_id, user_id)
    return circuit


@pytest.fixture
def simulation_campaign_json_data(circuit):
    return {
        "name": "simulation-campaign",
        "description": "simulation-campaign-description",
        "scan_parameters": {"foo1": "bar2"},
        "entity_id": str(circuit.id),
    }


@pytest.fixture
def public_simulation_campaign_json_data(public_circuit):
    return {
        "name": "simulation-campaign",
        "description": "simulation-campaign-description",
        "scan_parameters": {"foo1": "bar2"},
        "entity_id": str(public_circuit.id),
    }


@pytest.fixture
def simulation_campaign(db, simulation_campaign_json_data, user_id):
    return add_db(
        db,
        SimulationCampaign(
            **simulation_campaign_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": False,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )


@pytest.fixture
def public_simulation_campaign(db, public_simulation_campaign_json_data, user_id):
    return add_db(
        db,
        SimulationCampaign(
            **public_simulation_campaign_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": True,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )


@pytest.fixture
def simulation_json_data(simulation_campaign, circuit):
    return {
        "name": "simulation",
        "description": "simulation-description",
        "entity_id": str(circuit.id),
        "simulation_campaign_id": str(simulation_campaign.id),
        "scan_parameters": {"foo1": "bar1", "foo2": "bar2"},
        "number_neurons": 10,
        "number_synapses": 1000,
        "number_synapses_in_replay": 50,
        "number_spikes_in_replay": 20,
    }


@pytest.fixture
def public_simulation_json_data(public_simulation_campaign, public_circuit):
    return {
        "name": "simulation",
        "description": "simulation-description",
        "entity_id": str(public_circuit.id),
        "simulation_campaign_id": str(public_simulation_campaign.id),
        "scan_parameters": {"foo1": "bar1", "foo2": "bar2"},
        "number_neurons": 10,
        "number_synapses": 1000,
        "number_synapses_in_replay": 50,
        "number_spikes_in_replay": 20,
    }


@pytest.fixture
def simulation(db, simulation_json_data, user_id):
    return add_db(
        db,
        Simulation(
            **simulation_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": False,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )


@pytest.fixture
def public_simulation(db, public_simulation_json_data, user_id):
    return add_db(
        db,
        Simulation(
            **public_simulation_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": True,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )


@pytest.fixture
def simulation_result_json_data(simulation):
    return {
        "name": "simulation-result",
        "description": "simulation-result-description",
        "simulation_id": str(simulation.id),
    }


@pytest.fixture
def public_simulation_result_json_data(public_simulation):
    return {
        "name": "simulation-result",
        "description": "simulation-result-description",
        "simulation_id": str(public_simulation.id),
    }


@pytest.fixture
def simulation_result(db, simulation_result_json_data, user_id):
    return add_db(
        db,
        SimulationResult(
            **simulation_result_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": False,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def public_simulation_result(db, public_simulation_result_json_data, user_id):
    return add_db(
        db,
        SimulationResult(
            **public_simulation_result_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": True,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def task_result_json_data():
    return {
        "name": "task-result",
        "description": "task-result-description",
        "task_result_type": TaskResultType.circuit_extraction__circuit,
    }


@pytest.fixture
def public_task_result_json_data():
    return {
        "name": "task-result",
        "description": "task-result-description",
        "authorized_public": True,
    }


@pytest.fixture
def task_result(db, task_result_json_data, user_id):
    return add_db(
        db,
        TaskResult(
            **task_result_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": False,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def publication_json_data():
    return {
        "DOI": "10.1080/10509585.2015.1092083",
        "title": "my-title",
        "authors": [
            {
                "given_name": "John",
                "family_name": "Smith",
            },
            {
                "given_name": "Joanne",
                "family_name": "Smith",
            },
        ],
        "publication_year": 2024,
        "abstract": "my-abstract",
    }


@pytest.fixture
def publication(db, publication_json_data, user_id):
    return add_db(
        db,
        Publication(
            **publication_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
            }
        ),
    )


@pytest.fixture
def external_url_json_data():
    return {
        "source": "channelpedia",
        "source_name": "Channelpedia",
        "url": "https://channelpedia.epfl.ch/wikipages/188",
        "name": "Potassium channel page on Channelpedia",
        "description": "Contains description of potassium channels...",
    }


@pytest.fixture
def external_url(db, external_url_json_data, user_id):
    data = ExternalUrlCreate.model_validate(external_url_json_data).model_dump() | {
        "created_by_id": user_id,
        "updated_by_id": user_id,
    }
    return add_db(db, ExternalUrl(**data))


@pytest.fixture
def em_dense_reconstruction_dataset_json_data(subject_id, brain_region_id):
    return {
        "name": "MICrONS",
        "description": "",
        "subject_id": str(subject_id),
        "brain_region_id": str(brain_region_id),
        "volume_resolution_x_nm": 4.0,
        "volume_resolution_y_nm": 4.0,
        "volume_resolution_z_nm": 40.0,
        "release_url": "http://microns-explorer.org",
        "cave_client_url": "https://global.daf-apis.com",
        "cave_datastack": "minnie65_public",
        "precomputed_mesh_url": "precomputed://gs://iarpa_microns/minnie/minnie65/seg_m1300/",
        "cell_identifying_property": "pt_root_id",
    }


@pytest.fixture
def em_dense_reconstruction_dataset(db, em_dense_reconstruction_dataset_json_data, user_id):
    return add_db(
        db,
        EMDenseReconstructionDataset(
            **em_dense_reconstruction_dataset_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_public": True,
                "authorized_project_id": PROJECT_ID,
            }
        ),
    )


@pytest.fixture
def em_cell_mesh_json_data(em_dense_reconstruction_dataset, subject_id, brain_region_id):
    return {
        "name": "mesh-name",
        "description": "mesh-description",
        "subject_id": str(subject_id),
        "brain_region_id": str(brain_region_id),
        "release_version": 1,
        "dense_reconstruction_cell_id": 2**63 - 1,  # max signed bigint
        "generation_method": "marching_cubes",
        "level_of_detail": 10,
        "mesh_type": "static",
        "em_dense_reconstruction_dataset_id": str(em_dense_reconstruction_dataset.id),
    }


@pytest.fixture
def em_cell_mesh(db, em_cell_mesh_json_data, user_id):
    return add_db(
        db,
        EMCellMesh(
            **em_cell_mesh_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
                "authorized_public": False,
            }
        ),
    )


@pytest.fixture
def public_em_cell_mesh(db, em_cell_mesh_json_data, user_id):
    return add_db(
        db,
        EMCellMesh(
            **em_cell_mesh_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
                "authorized_public": True,
            }
        ),
    )


@pytest.fixture
def cell_morphology_protocol_json_data():
    return {
        "name": "Placeholder Protocol Test",
        "description": "Description Test",
        "type": EntityType.cell_morphology_protocol,
        "generation_type": CellMorphologyGenerationType.placeholder,
    }


@pytest.fixture
def cell_morphology_protocol(db, cell_morphology_protocol_json_data, user_id):
    return add_db(
        db,
        PlaceholderCellMorphologyProtocol(
            **cell_morphology_protocol_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
                "authorized_public": True,
            }
        ),
    )


@pytest.fixture
def cell_morphology_protocol_id(cell_morphology_protocol):
    return str(cell_morphology_protocol.id)


@pytest.fixture
def analysis_notebook_template_json_data():
    return {
        "name": "analysis-notebook-template",
        "description": "analysis-notebook-template-description",
        "scale": "cellular",
        "assignment_id": str(uuid.uuid4()),
        "specifications": {
            "python": {"version": ">=3.10"},
            "docker": {
                "image_repository": "obi-notebook-image",
            },
            "inputs": [
                {
                    "name": "my-simulation-campaign",
                    "entity_type": "simulation_campaign",
                },
                {
                    "name": "my-circuit",
                    "entity_type": "circuit",
                    "is_list": True,
                    "count_min": 1,
                    "count_max": 3,
                },
            ],
        },
    }


@pytest.fixture
def analysis_notebook_template(db, analysis_notebook_template_json_data, user_id):
    return add_db(
        db,
        AnalysisNotebookTemplate(
            **analysis_notebook_template_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def analysis_notebook_environment_json_data():
    return {
        "runtime_info": {
            "python": {
                "version": "3.13.7",
                "implementation": "CPython",
                "executable": "/opt/homebrew/opt/python@3.13/bin/python3.13",
            },
            "docker": {
                "image_repository": "obi-notebook-image",
                "image_tag": ">=2025.09.24-2",
            },
            "os": {
                "system": "Darwin",
                "release": "24.5.0",
                "version": "Darwin Kernel Version 24.5.0...",
                "machine": "arm64",
                "processor": "arm",
            },
        },
    }


@pytest.fixture
def analysis_notebook_environment(db, analysis_notebook_environment_json_data, user_id):
    return add_db(
        db,
        AnalysisNotebookEnvironment(
            **analysis_notebook_environment_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def analysis_notebook_result_json_data():
    return {
        "name": "analysis-notebook-result",
        "description": "analysis-notebook-result-description",
    }


@pytest.fixture
def analysis_notebook_result(db, analysis_notebook_result_json_data, user_id):
    return add_db(
        db,
        AnalysisNotebookResult(
            **analysis_notebook_result_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def research_log_json_data():
    return {
        "name": "research-log",
        "description": "research-log-description",
    }


@pytest.fixture
def research_log(db, research_log_json_data, user_id):
    return add_db(
        db,
        ResearchLog(
            **research_log_json_data
            | {
                "created_by_id": user_id,
                "updated_by_id": user_id,
                "authorized_project_id": PROJECT_ID,
            },
        ),
    )


@pytest.fixture
def ion_channel_modeling_campaign_json_data():
    return {
        "name": "ion-channel-modeling-campaign",
        "description": "my-ion-channel-modeling-campaign",
        "scan_parameters": {"foo": "bar"},
    }


@pytest.fixture
def ion_channel_modeling_campaign_id(client, ion_channel_modeling_campaign_json_data):
    data = assert_request(
        client.post,
        url="/ion-channel-modeling-campaign",
        json=ion_channel_modeling_campaign_json_data,
    ).json()
    return data["id"]


@pytest.fixture
def public_ion_channel_modeling_campaign_id(client, ion_channel_modeling_campaign_json_data):
    data = assert_request(
        client.post,
        url="/ion-channel-modeling-campaign",
        json=ion_channel_modeling_campaign_json_data | {"authorized_public": True},
    ).json()
    return data["id"]


@pytest.fixture
def ion_channel_modeling_config_json_data(public_ion_channel_modeling_campaign_id):
    return {
        "name": "ion-channel-modeling-config",
        "description": "my-ion-channel-modeling-config",
        "ion_channel_modeling_campaign_id": public_ion_channel_modeling_campaign_id,
        "scan_parameters": {"foo": "bar"},
    }


@pytest.fixture
def ion_channel_modeling_config_id(client, ion_channel_modeling_config_json_data):
    data = assert_request(
        client.post,
        url="/ion-channel-modeling-config",
        json=ion_channel_modeling_config_json_data,
    ).json()
    return data["id"]


@pytest.fixture
def circuit_extraction_campaign_json_data():
    return {
        "name": "circuit-extraction-campaign",
        "description": "circuit-extraction-campaign",
        "scan_parameters": {"foo": "bar"},
    }


@pytest.fixture
def circuit_extraction_campaign_id(client, circuit_extraction_campaign_json_data):
    data = assert_request(
        client.post,
        url="/circuit-extraction-campaign",
        json=circuit_extraction_campaign_json_data,
    ).json()
    return data["id"]


@pytest.fixture
def circuit_extraction_config_json_data(root_circuit):
    return {
        "name": "extraction-config",
        "description": "extraction-config-description",
        "circuit_id": str(root_circuit.id),
        "scan_parameters": {"foo": "bar"},
    }


@pytest.fixture
def circuit_extraction_config_id(client, circuit_extraction_config_json_data):
    data = assert_request(
        client.post,
        url="/circuit-extraction-config",
        json=circuit_extraction_config_json_data,
    ).json()
    return data["id"]


@pytest.fixture
def skeletonization_campaign_json_data():
    return {
        "name": "skeletonization-campaign",
        "description": "my-skeletonization-campaign",
        "scan_parameters": {"foo": "bar"},
    }


@pytest.fixture
def skeletonization_campaign_id(client, skeletonization_campaign_json_data):
    data = assert_request(
        client.post,
        url="/skeletonization-campaign",
        json=skeletonization_campaign_json_data | {"authorized_public": False},
    ).json()
    return data["id"]


@pytest.fixture
def public_skeletonization_campaign_id(client, skeletonization_campaign_json_data):
    data = assert_request(
        client.post,
        url="/skeletonization-campaign",
        json=skeletonization_campaign_json_data | {"authorized_public": True},
    ).json()
    return data["id"]


@pytest.fixture
def skeletonization_config_json_data(public_skeletonization_campaign_id, public_em_cell_mesh):
    return {
        "name": "skeletonization-config",
        "description": "skeletonization-config-description",
        "skeletonization_campaign_id": public_skeletonization_campaign_id,
        "em_cell_mesh_id": str(public_em_cell_mesh.id),
        "scan_parameters": {"foo": "bar"},
    }


@pytest.fixture
def skeletonization_config_id(client, skeletonization_config_json_data):
    data = assert_request(
        client.post,
        url="/skeletonization-config",
        json=skeletonization_config_json_data,
    ).json()
    return data["id"]


@pytest.fixture
def campaign_json_data():
    return {
        "name": "campaign",
        "description": "campaign-description",
        "meta": {"foo": "bar"},
        "task_config_type": "skeletonization__campaign",
    }


@pytest.fixture
def campaign_with_nested_relationships_json_data(campaign_json_data, em_cell_mesh):
    return campaign_json_data | {
        "inputs": [{"id": str(em_cell_mesh.id)}],
    }


@pytest.fixture
def campaign_id(client, campaign_json_data):
    data = assert_request(
        client.post,
        url="/task-config",
        json=campaign_json_data | {"authorized_public": False},
    ).json()
    return data["id"]


@pytest.fixture
def public_campaign_id(client, campaign_json_data):
    data = assert_request(
        client.post,
        url="/task-config",
        json=campaign_json_data | {"authorized_public": True},
    ).json()
    return data["id"]


@pytest.fixture
def task_config_json_data():
    return {
        "name": "task-config",
        "description": "task-config-description",
        "meta": {"foo": "bar"},
        "task_config_type": "skeletonization__config",
    }


@pytest.fixture
def task_config_with_parent_json_data(task_config_json_data, public_campaign_id):
    return task_config_json_data | {
        "task_config_generator_id": public_campaign_id,
    }


@pytest.fixture
def task_config_with_nested_relationships_json_data(task_config_json_data, em_cell_mesh):
    return task_config_json_data | {
        "inputs": [{"id": str(em_cell_mesh.id)}],
    }


@pytest.fixture
def task_config_id(client, task_config_json_data):
    data = assert_request(
        client.post,
        url="/task-config",
        json=task_config_json_data,
    ).json()
    return data["id"]
