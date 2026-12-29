import uuid

from app.db.types import ValidationOutcome
from app.schemas.activity import ActivityCreate, ActivityRead, ActivityUpdate
from app.schemas.base import AuthorizedProjectIdMixin, NameDescriptionMixin, Schema
from app.schemas.entity import EntityCreate, EntityRead
from app.schemas.utils import make_update_schema


class ValidationCreate(ActivityCreate):
    pass


class ValidationAdminCreate(AuthorizedProjectIdMixin, ValidationCreate):
    pass


class ValidationRead(ActivityRead):
    pass


class ValidationUserUpdate(ActivityUpdate):
    pass


class ValidationResultBaseMixin(NameDescriptionMixin):
    passed: bool
    validated_entity_id: uuid.UUID


class ValidationResultRead(
    ValidationResultBaseMixin,
    EntityRead,
):
    pass


class ValidationResultCreate(ValidationResultBaseMixin, EntityCreate):
    pass


class ValidationResultAdminCreate(AuthorizedProjectIdMixin, ValidationResultCreate):
    pass


ValidationResultUserUpdate = make_update_schema(
    ValidationResultCreate, "ValidationResultUserUpdate"
)  # pyright: ignore [reportInvalidTypeForm]

ValidationResultAdminUpdate = make_update_schema(
    ValidationResultCreate,
    "ValidationResultAdminUpdate",
    excluded_fields=set(),
)  # pyright : ignore [reportInvalidTypeForm]

ValidationAdminUpdate = make_update_schema(
    ValidationCreate,
    "ValidationAdminUpdate",
    excluded_fields=set(),
)  # pyright : ignore [reportInvalidTypeForm]


class ValidationOutcomeReadMixin(Schema):
    """Validation outcome of the entities with `ValidatableEntityMixin`.

    The services must load `validation_results`, e.g. with `selectinload(...).load_only(...)`.
    """

    validation_outcome: ValidationOutcome
