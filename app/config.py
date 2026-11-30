import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from pydantic import Field, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_core.core_schema import ValidationInfo
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.db.types import StorageType

# size aliases
KB = 1024
MB = KB * 1024
GB = MB * 1024
TB = GB * 1024

S3_PUT_OBJECT_MAX_SIZE = 5 * GB


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=True,
    )

    APP_NAME: str = "entitycore"
    APP_VERSION: str | None = None
    APP_DEBUG: bool = False
    APP_DISABLE_AUTH: bool = False
    # Fallback virtual lab id used only when APP_DISABLE_AUTH is true and no header is provided.
    APP_DISABLE_AUTH_VIRTUAL_LAB_ID: uuid.UUID = uuid.UUID("00000000-0000-0000-0000-000000000001")
    UUID_NAMESPACE: uuid.UUID = uuid.UUID("f87b7d5f-9155-4f24-9490-af32f6164ea4")

    COMMIT_SHA: str | None = None

    ENVIRONMENT: str | None = None
    DEPLOYMENT_ENV: Literal["local", "staging", "production"] = "local"

    SENTRY_DSN: str | None = None
    SENTRY_TRACES_SAMPLE_RATE: Annotated[float, Field(ge=0, le=1)] = 0.1
    SENTRY_PROFILE_SESSION_SAMPLE_RATE: Annotated[float, Field(ge=0, le=1)] = 1.0

    ROOT_PATH: str = ""
    CORS_ORIGINS: list[str] = ["*"]
    CORS_ORIGIN_REGEX: str | None = None

    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = (
        "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
    )
    LOG_SERIALIZE: bool = True
    LOG_BACKTRACE: bool = False
    LOG_DIAGNOSE: bool = False
    LOG_ENQUEUE: bool = False
    LOG_CATCH: bool = True
    LOG_STANDARD_LOGGER: dict[str, str] = {"root": "INFO", "uvicorn.access": "WARNING"}

    KEYCLOAK_URL: str = "https://staging.cell-a.openbraininstitute.org/auth/realms/SBO"
    AUTH_CACHE_MAXSIZE: int = 128  # items
    AUTH_CACHE_MAX_TTL: int = 300  # seconds
    AUTH_CACHE_INFO: bool = False

    # S3 endpoint for presigned urls, if not the service's (e.g. http://127.0.0.1:9000 in docker)
    S3_PRESIGNED_URL_ENDPOINT_URL: str | None = None
    S3_PRESIGNED_URL_EXPIRATION: int = 6 * 3600  # 6 hours
    # upload_fileobj: data flows through the service
    S3_MULTIPART_UPLOAD_THRESHOLD: int = 100 * MB
    S3_MULTIPART_UPLOAD_CHUNKSIZE: int = 10 * MB
    S3_MULTIPART_UPLOAD_MAX_CONCURRENCY: int = 10
    # copy: server-side, data stays in S3
    S3_MULTIPART_COPY_THRESHOLD: int = 5 * GB
    S3_MULTIPART_COPY_CHUNKSIZE: int = 1 * GB
    S3_MULTIPART_COPY_MAX_CONCURRENCY: int = 10

    S3_MULTIPART_UPLOAD_MAX_SIZE: int = 1 * TB
    S3_MULTIPART_UPLOAD_MIN_PART_SIZE: int = 5 * MB
    S3_MULTIPART_UPLOAD_MAX_PART_SIZE: int = 5 * GB
    S3_MULTIPART_UPLOAD_MIN_PARTS: int = 1
    S3_MULTIPART_UPLOAD_MAX_PARTS: int = 10_000
    S3_MULTIPART_UPLOAD_DEFAULT_PARTS: int = 100
    S3_MAX_WORKERS: int = 32
    S3_SINGLE_PUT_MAX_SIZE: int = 5 * GB
    S3_ADD_FILES_URL_EXPIRATION_SECONDS: int = 15 * 60
    DIRECTORY_ADD_FILES_MAX: int = 10

    API_ASSET_POST_MAX_SIZE: int = 150 * MB
    PAGINATION_DEFAULT_PAGE_SIZE: int = 30
    PAGINATION_MAX_PAGE_SIZE: int = 1000

    DB_ENGINE: str = "postgresql+psycopg"
    DB_USER: str = "entitycore"
    DB_PASS: str = "entitycore"  # ruff:ignore[hardcoded-password-string]
    DB_HOST: str = "db"
    DB_PORT: int = 5432
    DB_NAME: str = "entitycore"
    DB_URI: str = ""

    DB_POOL_SIZE: int = 30
    DB_POOL_PRE_PING: bool = False
    DB_MAX_OVERFLOW: int = 10
    # Maximum duration of a single SQL statement, 0 disables the limit. Longer statements are
    # cancelled by PostgreSQL, and the request fails with a 504 error.
    DB_STATEMENT_TIMEOUT_MS: int = 60_000
    TRACEMALLOC_ENABLED: bool = False
    TRACEMALLOC_TOP_N: int = 20
    GC_CONTROL_ENABLED: bool = True
    GC_GEN1_INTERVAL_SECONDS: float = 5.0
    GC_GEN2_INTERVAL_SECONDS: float = 600.0
    COMPRESSION_ENABLED: bool = True
    BRAIN_ATLAS_REGIONS_CACHE_MAXSIZE_BYTES: int = 64 * 1024 * 1024
    BRAIN_ATLAS_REGIONS_CACHE_TTL_SECONDS: int = 3600
    # Browser freshness lifetimes, 0 means that the browser revalidates on every use.
    # Hierarchies aren't updated, so they can be kept for longer than the atlas regions.
    HIERARCHY_BROWSER_MAX_AGE_SECONDS: int = 86400
    BRAIN_ATLAS_REGIONS_BROWSER_MAX_AGE_SECONDS: int = 600

    OPENAI_API_KEY: SecretStr | None = None

    VIRTUAL_LAB_API_URL: str = (
        "https://staging.cell-a.openbraininstitute.org/api/virtual-lab-manager"
    )

    @field_validator("DB_URI", mode="before")
    @classmethod
    def build_db_uri(cls, v: str, info: ValidationInfo) -> str:
        """Return the configured db uri, or build it from the parameters."""
        if v:
            dsn = PostgresDsn(v)
        else:
            dsn = PostgresDsn.build(
                scheme=info.data["DB_ENGINE"],
                username=quote(info.data["DB_USER"]),
                password=quote(info.data["DB_PASS"]),
                host=info.data["DB_HOST"],
                port=info.data["DB_PORT"],
                path=info.data["DB_NAME"],
            )
        return dsn.unicode_string()

    @model_validator(mode="after")
    def validate_multipart_upload_size_consistency(self):
        if (
            self.S3_MULTIPART_UPLOAD_MAX_SIZE
            > self.S3_MULTIPART_UPLOAD_MAX_PART_SIZE * self.S3_MULTIPART_UPLOAD_MAX_PARTS
        ):
            msg = "S3 multipart upload max size outside allowed limits."
            raise ValueError(msg)
        if self.API_ASSET_POST_MAX_SIZE > self.S3_MULTIPART_UPLOAD_MAX_PART_SIZE:
            # The simple POST uploads with a single PutObject, capped at 5 GiB.
            msg = "API_ASSET_POST_MAX_SIZE must not exceed S3_MULTIPART_UPLOAD_MAX_PART_SIZE"
            raise ValueError(msg)
        if self.S3_SINGLE_PUT_MAX_SIZE > S3_PUT_OBJECT_MAX_SIZE:
            msg = "S3_SINGLE_PUT_MAX_SIZE must not exceed 5 GiB, the S3 limit of one PutObject"
            raise ValueError(msg)
        return self


class AWSS3InternalConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="aws_s3_internal_",
    )
    type: Literal[StorageType.aws_s3_internal] = StorageType.aws_s3_internal
    bucket: str = "entitycore-data-dev"
    region: str = "us-east-1"
    is_open: bool = False


class AWSS3OpenConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="aws_s3_open_",
    )
    type: Literal[StorageType.aws_s3_open] = StorageType.aws_s3_open
    bucket: str = "openbluebrain"
    region: str = "us-west-2"
    is_open: bool = True


StorageUnion = AWSS3InternalConfig | AWSS3OpenConfig


settings = Settings()
storages: dict[StorageType, StorageUnion] = {
    StorageType.aws_s3_internal: AWSS3InternalConfig(),
    StorageType.aws_s3_open: AWSS3OpenConfig(),
}
