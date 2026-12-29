import uuid
from datetime import datetime, timedelta
from typing import Any, ClassVar, cast

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    LargeBinary,
    MetaData,
    SQLColumnExpression,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    MappedColumn,
    declared_attr,
    foreign,
    mapped_column,
    relationship,
    validates,
)
from sqlalchemy.types import TypeEngine

from app.db.comparators import ValidationOutcomeComparator
from app.db.types import (
    BIGINT,
    JSON_DICT,
    STRING_LIST,
    ActivityStatus,
    ActivityType,
    AgentType,
    AgePeriod,
    AnalysisScale,
    AnnotationBodyType,
    AssetLabel,
    AssetStatus,
    AssociationType,
    CellMorphologyGenerationType,
    CellMorphologyProtocolDesign,
    CircuitBuildCategory,
    CircuitScale,
    ContentType,
    DerivationType,
    ElectricalRecordingOrigin,
    ElectricalRecordingStimulusShape,
    ElectricalRecordingStimulusType,
    ElectricalRecordingType,
    ElectrodeType,
    EMCellMeshGenerationMethod,
    EMCellMeshType,
    EntityLifecycleStatus,
    EntityType,
    ExecutorType,
    ExternalSource,
    GlobalType,
    ImagingModality,
    MeasurementStatistic,
    MeasurementUnit,
    OpticalRecordingOrigin,
    PointLocation,
    PointLocationType,
    PublicationType,
    RepairPipelineType,
    Sex,
    SlicingDirectionType,
    StainingType,
    StorageType,
    StructuralDomain,
    TargetSimulator,
    TaskActivityType,
    TaskConfigType,
    TaskResultType,
    ValidationOutcome,
    ValidationStatus,
)
from app.schemas.publication import Author
from app.schemas.spike_report_file import NodePopulationSpikes
from app.utils.events import register_model_events
from app.utils.uuid import create_uuid


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, type[TypeEngine[Any]] | TypeEngine[Any]]] = {
        datetime: DateTime(timezone=True),
        PointLocation: PointLocationType,
    }
    # See https://alembic.sqlalchemy.org/en/latest/naming.html
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class TimestampMixin:
    creation_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.statement_timestamp(),
        index=True,
    )
    update_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.statement_timestamp(),
    )


class LegacyMixin:
    legacy_id: Mapped[STRING_LIST | None] = mapped_column(index=True)
    legacy_self: Mapped[STRING_LIST | None]


class PlatformUser(TimestampMixin, Base):
    """Platform user, identified by their Keycloak subject UUID."""

    __tablename__ = "platform_user"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # == Keycloak sub_id
    pref_label: Mapped[str] = mapped_column(index=True)


class Identifiable(TimestampMixin, Base):
    __abstract__ = True  # This class is abstract and not directly mapped to a table
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=create_uuid)

    @declared_attr
    @classmethod
    def created_by_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(ForeignKey("platform_user.id"), index=True)

    @declared_attr
    @classmethod
    def created_by(cls) -> Mapped[PlatformUser]:
        return relationship(
            "PlatformUser",
            primaryjoin=lambda: cls.created_by_id == foreign(PlatformUser.id),
            uselist=False,
            viewonly=True,
        )

    @declared_attr
    @classmethod
    def updated_by_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(ForeignKey("platform_user.id"), index=True)

    @declared_attr
    @classmethod
    def updated_by(cls) -> Mapped[PlatformUser]:
        return relationship(
            "PlatformUser",
            primaryjoin=lambda: cls.updated_by_id == foreign(PlatformUser.id),
            uselist=False,
            viewonly=True,
        )


class NameDescriptionVectorMixin(Base):
    __abstract__ = True
    name: Mapped[str] = mapped_column(index=True)
    description: Mapped[str]
    description_vector: Mapped[str | None] = mapped_column(TSVECTOR)

    @declared_attr.directive
    @classmethod
    def __table_args__(cls):  # ruff:ignore[undocumented-magic-method, bad-dunder-method-name]
        super_table_args = getattr(super(), "__table_args__", ())
        # add the index only to the same table where the Mixin is defined, not subclasses
        attr = getattr(cls, "description_vector", None)
        if isinstance(attr, MappedColumn):
            return (
                Index(
                    f"ix_{cls.__tablename__}_description_vector",
                    cls.description_vector,
                    postgresql_using="gin",
                ),
                *super_table_args,
            )
        return super_table_args


class UniqueNameDescriptionVectorMixin(NameDescriptionVectorMixin):
    __abstract__ = True
    name: Mapped[str] = mapped_column(index=True, unique=True)


class EmbeddingMixin(Base):
    """Mixin class that provides an embedding field for vector similarity search.

    The embedding field uses Vector(1536) which corresponds to the dimension
    of embeddings generated by OpenAI's text-embedding-3-small model.
    """

    SIZE = 1536

    __abstract__ = True
    embedding: Mapped[Vector] = mapped_column(Vector(1536), nullable=False, deferred=True)


class Species(EmbeddingMixin, Identifiable):
    __tablename__ = GlobalType.species.value
    name: Mapped[str] = mapped_column(unique=True, index=True)
    taxonomy_id: Mapped[str] = mapped_column(unique=True, index=True)


class Strain(EmbeddingMixin, Identifiable):
    __tablename__ = GlobalType.strain.value

    name: Mapped[str] = mapped_column(unique=True, index=True)
    taxonomy_id: Mapped[str] = mapped_column(unique=True, index=True)
    species_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("species.id"), index=True)
    species: Mapped[Species] = relationship("Species", uselist=False)

    __table_args__ = (
        # needed for the composite foreign key in SpeciesMixin
        UniqueConstraint("id", "species_id", name="uq_strain_id_species_id"),
    )


class License(LegacyMixin, Identifiable, NameDescriptionVectorMixin):
    __tablename__ = GlobalType.license.value
    name: Mapped[str] = mapped_column(unique=True, index=True)
    description: Mapped[str]
    label: Mapped[str]


class LicensedMixin:
    license_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("license.id"), index=True)

    @declared_attr
    @classmethod
    def license(cls) -> Mapped[License | None]:
        return relationship("License", uselist=False)


class LocationMixin:
    brain_region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brain_region.id"), index=True)

    @declared_attr
    @classmethod
    def brain_region(cls) -> Mapped[BrainRegion]:
        return relationship("BrainRegion", uselist=False, foreign_keys=[cls.brain_region_id])


class SpeciesMixin(Base):
    __abstract__ = True
    species_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("species.id"), index=True)

    @declared_attr
    @classmethod
    def species(cls) -> Mapped[Species]:
        return relationship("Species", uselist=False)

    # not defined as ForeignKey to avoid ambiguities with the composite foreign key
    strain_id: Mapped[uuid.UUID | None] = mapped_column(index=True)

    @declared_attr
    @classmethod
    def strain(cls) -> Mapped[Strain | None]:
        # primaryjoin is needed to ignore species_id from the ForeignKeyConstraint
        return relationship("Strain", uselist=False, primaryjoin=cls.strain_id == Strain.id)

    @declared_attr.directive
    @classmethod
    def __table_args__(cls):  # ruff:ignore[undocumented-magic-method, bad-dunder-method-name]
        # ensure that species_id and strain.species_id are have the same value
        return (
            ForeignKeyConstraint(
                ["strain_id", "species_id"],
                ["strain.id", "strain.species_id"],
                name=f"fk_{cls.__tablename__}_strain_id_species_id",
            ),
            *getattr(super(), "__table_args__", ()),
        )


class BrainRegionHierarchy(SpeciesMixin, Identifiable):
    __tablename__ = GlobalType.brain_region_hierarchy.value

    name: Mapped[str] = mapped_column(unique=True, index=True)


class BrainRegion(EmbeddingMixin, Identifiable):
    __tablename__ = GlobalType.brain_region.value

    annotation_value: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str] = mapped_column(index=True)
    acronym: Mapped[str] = mapped_column(index=True)
    color_hex_triplet: Mapped[str] = mapped_column(String(6))
    parent_structure_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brain_region.id"), index=True, nullable=True
    )

    hierarchy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brain_region_hierarchy.id"), index=True
    )

    species: Mapped[Species | None] = relationship(
        "Species",
        secondary=BrainRegionHierarchy.__table__,
        primaryjoin="BrainRegion.hierarchy_id == BrainRegionHierarchy.id",
        secondaryjoin="BrainRegionHierarchy.species_id == Species.id",
        viewonly=True,
        uselist=False,
    )

    strain: Mapped[Strain | None] = relationship(
        "Strain",
        secondary=BrainRegionHierarchy.__table__,
        primaryjoin="BrainRegion.hierarchy_id == BrainRegionHierarchy.id",
        secondaryjoin="BrainRegionHierarchy.strain_id == Strain.id",
        viewonly=True,
        uselist=False,
    )


class Agent(LegacyMixin, Identifiable):
    __tablename__ = "agent"
    type: Mapped[AgentType]
    pref_label: Mapped[str] = mapped_column(index=True)
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }


class Person(Agent):
    __tablename__ = AgentType.person.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent.id"), primary_key=True)
    given_name: Mapped[str | None]
    family_name: Mapped[str | None]
    sub_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("platform_user.id"), unique=True, index=True
    )
    orcid: Mapped[str | None] = mapped_column(String(37), unique=True, index=True)

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_load": "selectin",
    }


class Organization(Agent):
    __tablename__ = AgentType.organization.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent.id"), primary_key=True)
    # what is the difference between name and label here ?
    alternative_name: Mapped[str]

    ror_id: Mapped[str | None] = mapped_column(
        String(25),
        unique=True,
        index=True,
    )

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_load": "selectin",
    }


class Consortium(Agent):
    __tablename__ = AgentType.consortium.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent.id"), primary_key=True)
    # what is the difference between name and label here ?
    alternative_name: Mapped[str]

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_load": "selectin",
    }


class Usage(Base):
    """Association table linking entities that are *used* by activities.

    Represents the PROV concept of *Usage* (an activity's utilization of an entity).
    When an activity uses an entity, a row is created in this table connecting them.

    see https://www.w3.org/TR/prov-dm/#term-Usage

    Attributes:
        usage_entity_id: Foreign key referencing the used entity (Entity.id).
        usage_activity_id: Foreign key referencing the using activity (Activity.id).
    """

    __tablename__ = "usage"
    __table_args__ = (
        Index(
            "ix_usage_activity_entity",
            "usage_activity_id",
            "usage_entity_id",
        ),
    )
    usage_entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id"),
        primary_key=True,
    )
    usage_activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity.id", ondelete="CASCADE"), primary_key=True
    )


class Generation(Base):
    """Association table linking entities that are *generated* by activities.

    Represents the PROV concept of *Generation* (an entity's creation by an activity).
    When an activity generates an entity, a row is created in this table connecting them.

    see https://www.w3.org/TR/prov-dm/#term-Generation

    Attributes:
        generation_entity_id: Foreign key referencing the generated entity (Entity.id).
        generation_activity_id: Foreign key referencing the generating activity (Activity.id).
    """

    __tablename__ = "generation"
    __table_args__ = (
        Index(
            "ix_generation_activity_entity",
            "generation_activity_id",
            "generation_entity_id",
        ),
    )
    generation_entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"),
        primary_key=True,
    )
    generation_activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity.id", ondelete="CASCADE"),
        primary_key=True,
    )


class Activity(Identifiable):
    """Represents a base class for activities in the system.

    see https://www.w3.org/TR/prov-dm/#term-Activity

    Attributes:
        authorized_project_id: The UUID of the project this activity belongs to.
        authorized_public: Whether this activity is publicly accessible.
        type: The type of the activity.
        start_time: The start time of the activity, or None if not set.
        end_time: The end time of the activity, or None if not set.
        used: Entities used by this activity (view only).
        generated: Entities generated by this activity (view only).
    """

    __tablename__ = "activity"

    authorized_project_id: Mapped[uuid.UUID]
    authorized_public: Mapped[bool] = mapped_column(default=False)
    type: Mapped[ActivityType]
    status: Mapped[ActivityStatus]
    start_time: Mapped[datetime | None]
    end_time: Mapped[datetime | None]

    used: Mapped[list[Entity]] = relationship(
        "Entity",
        secondary="usage",
        secondaryjoin="Entity.id == usage.c.usage_entity_id",
        primaryjoin="Activity.id == usage.c.usage_activity_id",
        uselist=True,
        passive_deletes=True,  # rely on PostgreSQL ON DELETE CASCADE to remove association rows
    )
    generated: Mapped[list[Entity]] = relationship(
        "Entity",
        secondary="generation",
        secondaryjoin="Entity.id == generation.c.generation_entity_id",
        primaryjoin="Activity.id == generation.c.generation_activity_id",
        uselist=True,
        passive_deletes=True,  # rely on PostgreSQL ON DELETE CASCADE to remove association rows
    )
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }


class ExecutionActivityMixin:
    """Metatdata on the where the execution took place.

    executor: What executed the activity
    execution_id: The ID stored by whatever executed
    """

    executor: Mapped[ExecutorType | None]
    execution_id: Mapped[uuid.UUID | None]


class AnnotationBody(LegacyMixin, Identifiable):
    __tablename__ = "annotation_body"
    type: Mapped[AnnotationBodyType]
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }


class AnnotationMixin:
    pref_label: Mapped[str] = mapped_column(unique=True, index=True)
    definition: Mapped[str]
    alt_label: Mapped[str | None]


class MTypeClass(AnnotationMixin, LegacyMixin, Identifiable):
    __tablename__ = GlobalType.mtype_class.value


class ETypeClass(AnnotationMixin, LegacyMixin, Identifiable):
    __tablename__ = GlobalType.etype_class.value


class MTypeClassification(Identifiable):
    __tablename__ = AssociationType.mtype_classification.value

    authorized_project_id: Mapped[uuid.UUID]
    authorized_public: Mapped[bool] = mapped_column(default=False)

    mtype_class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mtype_class.id"), index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )

    __table_args__ = (UniqueConstraint("entity_id", "mtype_class_id", name="uq_mtype_per_entity"),)


class ETypeClassification(Identifiable):
    __tablename__ = AssociationType.etype_classification.value

    authorized_project_id: Mapped[uuid.UUID]
    authorized_public: Mapped[bool] = mapped_column(default=False)

    etype_class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("etype_class.id"), index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )

    __table_args__ = (UniqueConstraint("entity_id", "etype_class_id", name="uq_etype_per_entity"),)


class MTypesMixin:
    @declared_attr
    @classmethod
    def mtypes(cls) -> Mapped[list[MTypeClass]]:
        if not issubclass(cls, Entity):
            msg = f"{cls} should be an Entity"
            raise TypeError(msg)

        return relationship(
            primaryjoin=f"{cls.__name__}.id == MTypeClassification.entity_id",
            secondary="mtype_classification",
            uselist=True,
            order_by="MTypeClass.pref_label",
            passive_deletes=True,
        )


class ETypesMixin:
    @declared_attr
    @classmethod
    def etypes(cls) -> Mapped[list[ETypeClass]]:
        if not issubclass(cls, Entity):
            msg = f"{cls} should be an Entity"
            raise TypeError(msg)

        return relationship(
            primaryjoin=f"{cls.__name__}.id == ETypeClassification.entity_id",
            secondary="etype_classification",
            uselist=True,
            order_by="ETypeClass.pref_label",
            passive_deletes=True,
        )


class DataMaturityAnnotationBody(AnnotationBody):
    __tablename__ = AnnotationBodyType.datamaturity_annotation_body.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("annotation_body.id"), primary_key=True)
    pref_label: Mapped[str] = mapped_column(unique=True, index=True)
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
    }


class Annotation(LegacyMixin, Identifiable):
    __tablename__ = "annotation"
    note: Mapped[str | None]
    entity: Mapped[Entity] = relationship(
        "Entity", back_populates="annotations", passive_deletes=True
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )
    annotation_body_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("annotation_body.id"), index=True
    )
    annotation_body: Mapped[AnnotationBody] = relationship("AnnotationBody", uselist=False)


class ValidatableEntityMixin:
    """Mixin for the entities that can be validated, i.e. referenced by `ValidationResult`.

    Validation results can be created only for the entities with this mixin.
    """

    @declared_attr
    @classmethod
    def validation_results(cls) -> Mapped[list[ValidationResult]]:
        if not issubclass(cls, Entity):
            msg = f"{cls} should be an Entity"
            raise TypeError(msg)

        return relationship(
            "ValidationResult",
            primaryjoin=lambda: cls.id == ValidationResult.validated_entity_id,
            foreign_keys=lambda: [ValidationResult.validated_entity_id],
            viewonly=True,
        )

    @hybrid_property
    def validation_outcome(self) -> ValidationOutcome:
        """Outcome of the validation, derived from the validation results of the entity.

        - `not_validated`: the entity has no validation results.
        - `failed`: at least one validation result has `passed=False`.
        - `passed`: the entity has validation results, and all of them have `passed=True`.

        On instances, it requires `validation_results` to be loaded. In queries, it can be
        filtered with `==`, `!=`, `in_` and `not_in`, without loading the validation results,
        e.g. `MEModel.validation_outcome == ValidationOutcome.failed`.
        """
        if not self.validation_results:
            return ValidationOutcome.not_validated
        if all(result.passed for result in self.validation_results):
            return ValidationOutcome.passed
        return ValidationOutcome.failed

    @validation_outcome.inplace.comparator
    @classmethod
    def _validation_outcome_comparator(cls) -> ValidationOutcomeComparator:
        return ValidationOutcomeComparator(
            cast("type[Entity]", cls).id,
            validated_entity_id=ValidationResult.validated_entity_id,
            passed=ValidationResult.passed,
        )


class Entity(LegacyMixin, Identifiable):
    __tablename__ = "entity"

    type: Mapped[EntityType]
    lifecycle_status: Mapped[EntityLifecycleStatus] = mapped_column(
        nullable=False,
        default=EntityLifecycleStatus.active,
        server_default=EntityLifecycleStatus.active,
    )
    annotations: Mapped[list[Annotation]] = relationship(
        "Annotation", back_populates="entity", passive_deletes=True
    )

    authorized_project_id: Mapped[uuid.UUID]
    authorized_public: Mapped[bool] = mapped_column(default=False)

    @declared_attr.directive
    @classmethod
    def __table_args__(cls):  # ruff:ignore[undocumented-magic-method, bad-dunder-method-name]
        args = getattr(super(), "__table_args__", ()) or ()
        if cls.__tablename__ == "entity":
            return (
                Index(
                    "ix_entity_public_creation_date_id",
                    sa.literal_column("creation_date DESC"),
                    "id",
                    postgresql_where=sa.text("authorized_public = true"),
                ),
                # used when listing the entities of a given type, ordered by creation date
                Index(
                    "ix_entity_type_creation_date_id",
                    "type",
                    sa.literal_column("creation_date DESC"),
                    "id",
                ),
                *args,
            )
        return args

    contributions: Mapped[list[Contribution]] = relationship(
        "Contribution", uselist=True, passive_deletes=True, back_populates="entity"
    )
    assets: Mapped[list[Asset]] = relationship(
        "Asset",
        uselist=True,
        primaryjoin=lambda: sa.and_(
            Entity.id == Asset.entity_id,
            Asset.parent_id.is_(None),  # exclude children
        ),
        cascade="all, delete-orphan",  # triggers ORM cascade for events
        passive_deletes=False,
    )

    # derivations where this entity is the generated side, returned with `expand`
    generated_from_derivations: Mapped[list[Derivation]] = relationship(
        "Derivation",
        primaryjoin=lambda: Entity.id == Derivation.generated_id,
        foreign_keys=lambda: [Derivation.generated_id],
        viewonly=True,
        overlaps="generated",
    )
    # derivations where this entity is the used side, returned with `expand`
    used_by_derivations: Mapped[list[Derivation]] = relationship(
        "Derivation",
        primaryjoin=lambda: Entity.id == Derivation.used_id,
        foreign_keys=lambda: [Derivation.used_id],
        viewonly=True,
        overlaps="used",
    )

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }


class Subject(NameDescriptionVectorMixin, SpeciesMixin, Entity):
    __tablename__ = EntityType.subject.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    age_value: Mapped[timedelta | None]
    age_min: Mapped[timedelta | None]
    age_max: Mapped[timedelta | None]
    age_period: Mapped[AgePeriod | None]
    sex: Mapped[Sex]
    weight: Mapped[float | None]  # in grams

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SubjectMixin:
    subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subject.id"), index=True)

    @declared_attr
    @classmethod
    def subject(cls) -> Mapped[Subject | None]:
        return relationship("Subject", uselist=False, foreign_keys=cls.subject_id)


class Publication(Identifiable):
    """Represents a scientific publication entity in the database.

    Attributes:
        id (uuid.UUID): Primary key.
        DOI (str): Digital Object Identifier for the publication.
        title (str | None): Title of the publication.
        authors (list[Author] | None): List of authors associated with the publication.
        publication_year (int | None): Year the publication was released.
        abstract (str | None): Abstract or summary of the publication.

    """

    __tablename__ = GlobalType.publication.value
    DOI: Mapped[str] = mapped_column()  # explicit for the case insensitive index
    title: Mapped[str | None]
    authors: Mapped[list[Author] | None] = mapped_column(JSONB)
    publication_year: Mapped[int | None]
    abstract: Mapped[str | None]

    __table_args__ = (Index("ix_publication_doi_normalized", func.lower(DOI), unique=True),)


class ExternalUrl(Identifiable, NameDescriptionVectorMixin):
    """Represents a web page on an external data source.

    Attributes:
        id (uuid.UUID): Primary key.
        source (ExternalSource): Name of the external data source, e.g. channelpedia.
        url (str): URL of the webpage, e.g. "https://channelpedia.epfl.ch/wikipages/189".
    """

    __tablename__ = EntityType.external_url.value
    source: Mapped[ExternalSource]
    url: Mapped[str] = mapped_column(String, index=True, unique=True)


class ScientificArtifact(Entity, SubjectMixin, LocationMixin, LicensedMixin):
    """Represents a scientific artifact entity in the database.

    Attributes:
        __tablename__ (str): Name of the database table for scientific artifacts.
        id (uuid.UUID): Primary key, references the base entity ID.
        experiment_date (datetime | None): Date of the experiment associated with the artifact.
        contact_email (str | None): Optional string of a contact person's e-mail address.
        published_in (str | None): Optional string with short version of the source publication(s).
        notice_text (str | None): Text provided by the data creators to inform users about data
            caveats, limitations, or required attribution practices.

    Mapper Args:
        polymorphic_identity (str): Used for SQLAlchemy polymorphic inheritance.
    """

    __tablename__ = EntityType.scientific_artifact.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    experiment_date: Mapped[datetime | None]
    contact_email: Mapped[str | None]
    published_in: Mapped[str | None]
    notice_text: Mapped[str | None]

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }

    @declared_attr.directive
    @classmethod
    def __table_args__(cls):  # ruff:ignore[undocumented-magic-method, bad-dunder-method-name]
        args = getattr(super(), "__table_args__", ()) or ()
        if cls.__tablename__ == EntityType.scientific_artifact.value:
            return (
                Index(
                    "ix_scientific_artifact_brain_region_id_id",
                    "brain_region_id",
                    "id",
                ),
                *args,
            )
        return args


class AnalysisSoftwareSourceCode(NameDescriptionVectorMixin, Entity):
    __tablename__ = EntityType.analysis_software_source_code.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    # TODO: identify what is mandatory
    branch: Mapped[str] = mapped_column(default="")
    codeRepository: Mapped[str] = mapped_column(default="")
    command: Mapped[str] = mapped_column(default="")
    commit: Mapped[str] = mapped_column(default="")
    # TODO: understand what is this
    # configurationTemplate: Mapped[str] = mapped_column(default="")
    subdirectory: Mapped[str] = mapped_column(default="")
    # TODO: foreign key to entity
    targetEntity: Mapped[str] = mapped_column(default="")
    # TODO: should be enum
    programmingLanguage: Mapped[str] = mapped_column(default="")
    # TODO: should be enum
    runtimePlatform: Mapped[str] = mapped_column(default="")
    version: Mapped[str] = mapped_column(default="")

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class Contribution(Identifiable):
    __tablename__ = AssociationType.contribution.value
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent.id"), index=True)
    agent: Mapped[Agent] = relationship("Agent", uselist=False, foreign_keys=agent_id)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("role.id"), index=True)
    role: Mapped[Role] = relationship("Role", uselist=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )
    entity: Mapped[Entity] = relationship(
        "Entity", uselist=False, back_populates="contributions", passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("entity_id", "role_id", "agent_id", name="unique_contribution_1"),
    )


class EModel(
    ValidatableEntityMixin,
    MTypesMixin,
    ETypesMixin,
    SpeciesMixin,
    LocationMixin,
    NameDescriptionVectorMixin,
    Entity,
):
    __tablename__ = EntityType.emodel.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    # what is this
    eModel: Mapped[str] = mapped_column(default="")
    # what is this
    eType: Mapped[str] = mapped_column(default="")
    # what is this
    iteration: Mapped[str] = mapped_column(default="")
    score: Mapped[float] = mapped_column(default=-1)
    seed: Mapped[int] = mapped_column(default=-1)

    exemplar_morphology_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.cell_morphology}.id")
    )

    exemplar_morphology: Mapped[CellMorphology] = relationship(
        "CellMorphology", foreign_keys=[exemplar_morphology_id], uselist=False
    )

    ion_channel_models: Mapped[list[IonChannelModel]] = relationship(
        primaryjoin="EModel.id == IonChannelModelToEModel.emodel_id",
        secondary="ion_channel_model__emodel",
        uselist=True,
        viewonly=True,
        order_by="IonChannelModel.creation_date",
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class MEModel(
    ValidatableEntityMixin,
    MTypesMixin,
    ETypesMixin,
    SpeciesMixin,
    LocationMixin,
    NameDescriptionVectorMixin,
    Entity,
):
    __tablename__ = EntityType.memodel.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    validation_status: Mapped[ValidationStatus] = mapped_column(
        Enum(ValidationStatus, name="me_model_validation_status"),
        default=ValidationStatus.created,
    )

    morphology_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{EntityType.cell_morphology}.id"))

    morphology: Mapped[CellMorphology] = relationship(
        "CellMorphology", foreign_keys=[morphology_id], uselist=False
    )

    emodel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{EntityType.emodel}.id"))

    emodel: Mapped[EModel] = relationship("EModel", foreign_keys=[emodel_id], uselist=False)

    calibration_result: Mapped[MEModelCalibrationResult | None] = relationship(
        "MEModelCalibrationResult",
        uselist=False,
        foreign_keys="MEModelCalibrationResult.calibrated_entity_id",
        lazy="joined",
        cascade="all, delete-orphan",
        single_parent=True,
        passive_deletes=False,
        back_populates="calibrated_entity",
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class MeasurableEntityMixin:
    """Abstract class for measurable entities."""

    @declared_attr
    @classmethod
    def measurement_annotation(cls) -> Mapped[MeasurementAnnotation | None]:
        return relationship(
            "MeasurementAnnotation",
            foreign_keys="MeasurementAnnotation.entity_id",
            uselist=False,
            viewonly=True,
        )


class PrivateOnlyEntityMixin:
    """Marker class for the entities that must always be private.

    The entities can't be created as public, and they are skipped when a project is made public.

    Adding or removing the mixin requires:
    - a migration of the check constraint `ck_entity_private_only_types` on the entity table,
      written manually because check constraints aren't detected by autogenerate. The type is
      cast to text, because new enum values can't be used in the transaction that adds them.
    - a create schema inheriting from `PrivateEntityCreate`.
    """


class CellMorphologyProtocol(Entity, UniqueNameDescriptionVectorMixin):
    __tablename__ = EntityType.cell_morphology_protocol.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    protocol_document: Mapped[str | None]
    protocol_design: Mapped[CellMorphologyProtocolDesign | None]
    generation_type: Mapped[CellMorphologyGenerationType]

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "generation_type",
        "with_polymorphic": "*",  # pull in automatically all the attributes of the subclasses
    }


class DigitalReconstructionCellMorphologyProtocol(CellMorphologyProtocol):
    staining_type: Mapped[StainingType | None]
    slicing_thickness: Mapped[float] = mapped_column(nullable=True)
    slicing_direction: Mapped[SlicingDirectionType | None]
    magnification: Mapped[float | None]
    tissue_shrinkage: Mapped[float | None]
    corrected_for_shrinkage: Mapped[bool | None]

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": CellMorphologyGenerationType.digital_reconstruction.value,
    }


class ModifiedReconstructionCellMorphologyProtocol(CellMorphologyProtocol):
    method_type: Mapped[str] = mapped_column(nullable=True, use_existing_column=True)

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": CellMorphologyGenerationType.modified_reconstruction.value,
    }


class ComputationallySynthesizedCellMorphologyProtocol(CellMorphologyProtocol):
    method_type: Mapped[str] = mapped_column(nullable=True, use_existing_column=True)

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": CellMorphologyGenerationType.computationally_synthesized.value,
    }


class PlaceholderCellMorphologyProtocol(CellMorphologyProtocol):
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": CellMorphologyGenerationType.placeholder.value,
    }


class CellMorphology(
    ScientificArtifact,
    MTypesMixin,
    NameDescriptionVectorMixin,
    MeasurableEntityMixin,
):
    __tablename__ = EntityType.cell_morphology.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)

    location: Mapped[PointLocation | None]
    repair_pipeline_state: Mapped[RepairPipelineType | None]
    cell_morphology_protocol_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cell_morphology_protocol.id"), index=True
    )

    cell_morphology_protocol: Mapped[CellMorphologyProtocol] = relationship(
        "CellMorphologyProtocol",
        foreign_keys=[cell_morphology_protocol_id],
        uselist=False,
    )

    has_segmented_spines: Mapped[bool] = mapped_column(default=False, server_default="false")

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class MeasurementAnnotation(LegacyMixin, Identifiable):
    __tablename__ = GlobalType.measurement_annotation.value
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True, unique=True
    )
    entity: Mapped[Entity] = relationship(
        foreign_keys=[entity_id],
        primaryjoin=entity_id == Entity.id,
        lazy="raise",
        passive_deletes=True,
    )
    measurement_kinds: Mapped[list[MeasurementKind]] = relationship(
        back_populates="measurement_annotation",
        passive_deletes=True,
        cascade="all, delete-orphan",
        single_parent=True,
    )

    @hybrid_property
    def entity_type(self) -> str:
        """Return the type of the associated Entity as a string.

        This is a hybrid property that can be used in Python expressions.
        """
        return str(self.entity.type)

    @entity_type.inplace.expression
    @classmethod
    def _entity_type(cls) -> SQLColumnExpression[str]:
        """SQL expression for the entity_type hybrid property.

        Allow the use of entity_type in SQL queries by selecting the type of the associated Entity.
        """
        return (
            sa.select(Entity.type)
            .where(Entity.id == cls.entity_id)
            .correlate(cls)
            .scalar_subquery()
        )


class MeasurementLabel(Identifiable):
    __tablename__ = GlobalType.measurement_label.value

    entity_type: Mapped[EntityType]
    pref_label: Mapped[str] = mapped_column(index=True)
    definition: Mapped[str] = mapped_column(default="", server_default="")
    alt_label: Mapped[str | None]

    __table_args__ = (
        Index(
            f"ix_{__tablename__}_entity_type_pref_label",
            "entity_type",
            "pref_label",
            unique=True,
        ),
    )


class MeasurementKind(Base):
    __tablename__ = "measurement_kind"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    structural_domain: Mapped[StructuralDomain]
    measurement_label_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("measurement_label.id"), index=True
    )
    measurement_annotation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("measurement_annotation.id", ondelete="CASCADE"),
        index=True,
    )
    measurement_label: Mapped[MeasurementLabel] = relationship(
        foreign_keys=[measurement_label_id],
        viewonly=True,
    )
    measurement_annotation: Mapped[MeasurementAnnotation] = relationship(
        back_populates="measurement_kinds",
        passive_deletes=True,
    )
    measurement_items: Mapped[list[MeasurementItem]] = relationship(
        back_populates="measurement_kind",
        passive_deletes=True,
        cascade="all, delete-orphan",
        single_parent=True,
    )

    @hybrid_property
    def pref_label(self) -> str:
        return self.measurement_label.pref_label

    @pref_label.inplace.expression
    @classmethod
    def _pref_label(cls) -> SQLColumnExpression[str]:
        """SQL expression for the pref_label hybrid property.

        Allow the use of pref_label in SQL queries if joined correctly with MeasurementLabel.
        """
        return MeasurementLabel.pref_label

    __table_args__ = (
        UniqueConstraint(
            "measurement_annotation_id",
            "measurement_label_id",
            "structural_domain",
            name=f"uq_{__tablename__}_measurement_annotation_id",
        ),
        Index(
            f"ix_{__tablename__}_annotation_id_structural_domain",
            "measurement_annotation_id",
            "structural_domain",
        ),
    )


class MeasurementItem(Base):
    __tablename__ = "measurement_item"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[MeasurementStatistic]
    unit: Mapped[MeasurementUnit]
    value: Mapped[float] = mapped_column(index=True)
    measurement_kind_id: Mapped[int] = mapped_column(
        ForeignKey("measurement_kind.id", ondelete="CASCADE"), index=True
    )
    measurement_kind: Mapped[MeasurementKind] = relationship(
        back_populates="measurement_items",
        passive_deletes=True,
    )
    __table_args__ = (
        UniqueConstraint(
            "measurement_kind_id",
            "name",
            name=f"uq_{__tablename__}_measurement_kind_id",
        ),
        Index(
            f"ix_{__tablename__}_kind_id_name_value",
            "measurement_kind_id",
            "name",
            "value",
        ),
    )


class Role(LegacyMixin, Identifiable):
    __tablename__ = GlobalType.role.value
    name: Mapped[str] = mapped_column(unique=True, index=True)
    role_id: Mapped[str] = mapped_column(unique=True, index=True)


class ElectricalRecordingStimulus(Entity, NameDescriptionVectorMixin):
    __tablename__ = EntityType.electrical_recording_stimulus.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    dt: Mapped[float | None]
    injection_type: Mapped[ElectricalRecordingStimulusType]
    shape: Mapped[ElectricalRecordingStimulusShape]
    start_time: Mapped[float | None]
    end_time: Mapped[float | None]

    recording_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("electrical_recording.id"),
        index=True,
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ElectricalRecording(
    ScientificArtifact,
    NameDescriptionVectorMixin,
):
    """Base table for all the electrical recordings."""

    __tablename__ = EntityType.electrical_recording.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)
    recording_type: Mapped[ElectricalRecordingType]
    recording_origin: Mapped[ElectricalRecordingOrigin]
    recording_location: Mapped[STRING_LIST]
    ljp: Mapped[float] = mapped_column(default=0.0)
    temperature: Mapped[float | None]
    comment: Mapped[str] = mapped_column(default="")

    stimuli: Mapped[list[ElectricalRecordingStimulus]] = relationship(
        uselist=True,
        foreign_keys="ElectricalRecordingStimulus.recording_id",
        passive_deletes=True,
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ElectricalCellRecording(
    ElectricalRecording,
    ETypesMixin,
):
    __tablename__ = EntityType.electrical_cell_recording.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("electrical_recording.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class IonChannel(NameDescriptionVectorMixin, Identifiable):
    __tablename__ = GlobalType.ion_channel.value

    label: Mapped[str] = mapped_column(unique=True, index=True)
    gene: Mapped[str]
    synonyms: Mapped[STRING_LIST]


class IonChannelRecording(
    ValidatableEntityMixin,
    ElectricalRecording,
):
    __tablename__ = EntityType.ion_channel_recording.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("electrical_recording.id"), primary_key=True)
    cell_line: Mapped[str]
    ion_channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ion_channel.id"),
        index=True,
    )
    ion_channel: Mapped[IonChannel] = relationship(
        "IonChannel",
        uselist=False,
        foreign_keys=[ion_channel_id],
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ExtracellularRecording(ScientificArtifact, NameDescriptionVectorMixin):
    """Extracellular recording with one or more probes or electrode arrays, e.g. Neuropixels.

    Attributes:
        id (uuid.UUID): Primary key, referencing the scientific artifact ID.
        sampling_frequency (float): Sampling frequency of the raw traces, in Hz.
        duration (float): Duration of the recording, in seconds.

    Assets:
        - an NWB file with label `nwb`, with the voltage traces and the electrodes table.
    """

    __tablename__ = EntityType.extracellular_recording.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)
    sampling_frequency: Mapped[float]
    duration: Mapped[float]

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class OpticalPhysiologyRecording(ScientificArtifact, NameDescriptionVectorMixin):
    """Optical physiology recording, e.g. calcium, voltage or neurotransmitter-sensor imaging.

    One entity corresponds to one NWB ophys file, usually one field of view or session.

    Attributes:
        id (uuid.UUID): Primary key, referencing the scientific artifact ID.
        sampling_frequency (float): Frame rate per imaging plane, in Hz.
        duration (float): Duration of the recording, in seconds.
        imaging_modality (ImagingModality): Imaging technique, e.g. two-photon or widefield.
        recording_origin (OpticalRecordingOrigin): Origin of the recording, e.g. in vivo.

    Assets:
        - an NWB file with label `nwb`, with ROI masks, fluorescence and ΔF/F traces,
          imaging plane metadata and stimulus tables.
    """

    __tablename__ = EntityType.optical_physiology_recording.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)
    sampling_frequency: Mapped[float]
    duration: Mapped[float]
    imaging_modality: Mapped[ImagingModality]
    recording_origin: Mapped[OpticalRecordingOrigin]

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class GenericDataset(
    Entity, SubjectMixin, LicensedMixin, NameDescriptionVectorMixin, PrivateOnlyEntityMixin
):
    """Dataset in any format, for data that doesn't fit any other entity type.

    Used to share data within a project (e.g. between notebooks), or to keep the original files
    of an entity converted to a supported format, for provenance. It isn't meant as input of
    workflows, and the naming conventions are up to the project.

    Attributes:
        id (uuid.UUID): Primary key, referencing the entity ID.
        subject_id (uuid.UUID | None): Optional subject, also defining the species and strain.
        brain_region_id (uuid.UUID | None): Optional brain region.
        license_id (uuid.UUID | None): Optional license.

    Assets:
        - a directory with label `generic_dataset_files`, with any content.
        - an optional readme with label `generic_dataset_readme`, in markdown or plain text.
    """

    __tablename__ = EntityType.generic_dataset.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    brain_region_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("brain_region.id"), index=True
    )
    brain_region: Mapped[BrainRegion | None] = relationship(
        "BrainRegion", uselist=False, foreign_keys=[brain_region_id]
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SingleNeuronSynaptome(LocationMixin, NameDescriptionVectorMixin, Entity):
    __tablename__ = EntityType.single_neuron_synaptome.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    seed: Mapped[int]
    me_model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.memodel}.id"), index=True
    )
    me_model: Mapped[MEModel] = relationship("MEModel", uselist=False, foreign_keys=[me_model_id])
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SingleNeuronSimulation(LocationMixin, NameDescriptionVectorMixin, Entity):
    __tablename__ = EntityType.single_neuron_simulation.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    seed: Mapped[int]
    injection_location: Mapped[STRING_LIST] = mapped_column(default=[])
    recording_location: Mapped[STRING_LIST] = mapped_column(default=[])
    # TODO: called used ?
    me_model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.memodel}.id"), index=True
    )
    me_model: Mapped[MEModel] = relationship("MEModel", uselist=False, foreign_keys=[me_model_id])
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SingleNeuronSynaptomeSimulation(LocationMixin, NameDescriptionVectorMixin, Entity):
    __tablename__ = EntityType.single_neuron_synaptome_simulation.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    seed: Mapped[int]
    injection_location: Mapped[STRING_LIST] = mapped_column(default=[])
    recording_location: Mapped[STRING_LIST] = mapped_column(default=[])
    synaptome_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.single_neuron_synaptome}.id"), index=True
    )
    synaptome: Mapped[SingleNeuronSynaptome] = relationship(
        "SingleNeuronSynaptome", uselist=False, foreign_keys=[synaptome_id]
    )
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class Measurement(Base):
    __tablename__ = "measurement_record"

    id: Mapped[BIGINT] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[MeasurementStatistic]
    unit: Mapped[MeasurementUnit]
    value: Mapped[float]
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )

    __table_args__ = (
        # Deferred so that SQLAlchemy's INSERT-before-DELETE ordering
        # doesn't violate the constraint when replacing measurements.
        UniqueConstraint(
            "entity_id",
            "name",
            name="uq_measurement_entity_id_name",
            deferrable=True,
            initially="deferred",
        ),
    )


class MeasurementsMixin:
    @declared_attr
    @classmethod
    def measurements(cls) -> Mapped[list[Measurement]]:
        return relationship(
            "Measurement",
            foreign_keys=Measurement.entity_id,
            uselist=True,
            cascade="all, delete-orphan",  # automatic deletion in case of reassignment
            single_parent=True,  # ensures each Measurement belongs to exactly one parent
            passive_deletes=True,  # rely on PostgreSQL ON DELETE CASCADE to remove measurement rows
        )


class ExperimentalNeuronDensity(
    NameDescriptionVectorMixin,
    MeasurementsMixin,
    MTypesMixin,
    ETypesMixin,
    LocationMixin,
    SubjectMixin,
    LicensedMixin,
    Entity,
):
    __tablename__ = EntityType.experimental_neuron_density.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ExperimentalBoutonDensity(
    NameDescriptionVectorMixin,
    MeasurementsMixin,
    MTypesMixin,
    LocationMixin,
    LicensedMixin,
    SubjectMixin,
    Entity,
):
    __tablename__ = EntityType.experimental_bouton_density.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ExperimentalSynapsesPerConnection(
    NameDescriptionVectorMixin,
    MeasurementsMixin,
    SubjectMixin,
    LocationMixin,
    LicensedMixin,
    Entity,
):
    __tablename__ = EntityType.experimental_synapses_per_connection.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    pre_mtype_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mtype_class.id"), index=True)
    pre_mtype: Mapped[MTypeClass] = relationship(uselist=False, foreign_keys=[pre_mtype_id])

    post_mtype_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mtype_class.id"), index=True)
    post_mtype: Mapped[MTypeClass] = relationship(uselist=False, foreign_keys=[post_mtype_id])

    pre_region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brain_region.id"), index=True)
    pre_region: Mapped[BrainRegion] = relationship(uselist=False, foreign_keys=[pre_region_id])

    post_region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brain_region.id"), index=True)
    post_region: Mapped[BrainRegion] = relationship(uselist=False, foreign_keys=[post_region_id])

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class Ion(Identifiable):
    __tablename__ = GlobalType.ion.value
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=create_uuid)
    name: Mapped[str] = mapped_column(unique=True, index=True)
    ontology_id: Mapped[str | None] = mapped_column(nullable=True, unique=True, index=True)

    @validates("name")
    def _normalize_name(self, key: str, value: str | None) -> str | None:  # ruff:ignore[no-self-use, unused-method-argument]
        return value.lower() if value else value


class IonChannelModel(NameDescriptionVectorMixin, ScientificArtifact):
    __tablename__ = EntityType.ion_channel_model.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)

    is_ljp_corrected: Mapped[bool] = mapped_column(default=False)
    is_temperature_dependent: Mapped[bool] = mapped_column(default=False)
    temperature_celsius: Mapped[float | None]
    is_stochastic: Mapped[bool] = mapped_column(default=False)
    nmodl_suffix: Mapped[str]
    neuron_block: Mapped[JSON_DICT]
    conductance_name: Mapped[str | None]
    max_permeability_name: Mapped[str | None]

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class IonChannelModelToEModel(Base):
    __tablename__ = "ion_channel_model__emodel"

    ion_channel_model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.ion_channel_model}.id", ondelete="CASCADE"), primary_key=True
    )
    emodel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.emodel}.id", ondelete="CASCADE"), primary_key=True
    )


class IonChannelRecordingToIonChannelModelingCampaign(Base):
    __tablename__ = "ion_channel_recording__ion_channel_modeling_campaign"

    ion_channel_recording_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.ion_channel_recording}.id", ondelete="CASCADE"), primary_key=True
    )
    ion_channel_modeling_campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.ion_channel_modeling_campaign}.id", ondelete="CASCADE"),
        primary_key=True,
    )


class IonChannelModelingCampaign(
    NameDescriptionVectorMixin,
    Entity,
):
    """Represents an ion channel modeling campaign entity in the database.

    An ion channel modeling campaign represents the specification of a set of
    ion channel model building tasks.

    It has an asset which is the ion channel modeling campaign configuration file.

    Attributes:
        id (uuid.UUID): Primary key for the ion channel modeling campaign,
            referencing the entity ID.
    """

    __tablename__ = EntityType.ion_channel_modeling_campaign.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    # input_recording_ids: Mapped[list[uuid.UUID]]
    input_recordings: Mapped[list[IonChannelRecording]] = relationship(
        "IonChannelRecording",
        primaryjoin=(
            "IonChannelModelingCampaign.id == "
            "IonChannelRecordingToIonChannelModelingCampaign.ion_channel_modeling_campaign_id"
        ),
        secondary="ion_channel_recording__ion_channel_modeling_campaign",
    )

    ion_channel_modeling_configs: Mapped[list[IonChannelModelingConfig]] = relationship(
        "IonChannelModelingConfig",
        uselist=True,
        foreign_keys="IonChannelModelingConfig.ion_channel_modeling_campaign_id",
    )
    scan_parameters: Mapped[JSON_DICT] = mapped_column(
        default={},
        nullable=False,
        server_default="{}",
    )
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "inherit_condition": id == Entity.id,
    }


class IonChannelModelingConfig(Entity, NameDescriptionVectorMixin):
    """Represents an ion channel model building entity in the database.

    It represents the definition / configuration of a ion channel modeling.
    It has an asset which is an obi-one ion channel modeling configuration file.

    Attributes:
        id (uuid.UUID): Primary key for the simulation, referencing the entity ID.
        ion_channel_modeling_campaign_id (uuid.UUID): Foreign key referencing
            the ion channel modeling campaign ID.
        scan_parameters (JSON_DICT): Scan parameters for the simulation.
    """

    __tablename__ = EntityType.ion_channel_modeling_config.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    ion_channel_modeling_campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ion_channel_modeling_campaign.id"), index=True
    )
    scan_parameters: Mapped[JSON_DICT] = mapped_column(
        default={},
        nullable=False,
        server_default="{}",
    )

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "inherit_condition": id == Entity.id,
    }


class IonChannelModelingExecution(Activity, ExecutionActivityMixin):
    """Represents the execution of an ion channel modeling.

    It stores the execution status of an ion channel modeling.

    Attributes:
        id (uuid.UUID): Primary key for the an ion channel modeling execution,
            referencing the ion channel recording IDs.
    """

    __tablename__ = ActivityType.ion_channel_modeling_execution.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class IonChannelModelingConfigGeneration(Activity):
    """Represents an ion channel modeling generation activity in the database.

    A ion channel modeling generation activity is responsible for generating
    the configuration files for each ion channel modeling part of an ion channel modeling campaign.

    Attributes:
        id (uuid.UUID): Primary key for the ion channel modeling generation,
            referencing the activity ID.
    """

    __tablename__ = ActivityType.ion_channel_modeling_config_generation.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ValidationResult(NameDescriptionVectorMixin, Entity):
    __tablename__ = EntityType.validation_result.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    passed: Mapped[bool] = mapped_column(default=False)

    validated_entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )
    validated_entity: Mapped[Entity] = relationship(
        "Entity",
        uselist=False,
        foreign_keys=[validated_entity_id],
    )

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "inherit_condition": id == Entity.id,
    }


class MEModelCalibrationResult(Entity):
    __tablename__ = EntityType.memodel_calibration_result.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    holding_current: Mapped[float]
    threshold_current: Mapped[float]
    rin: Mapped[float | None]
    calibrated_entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("memodel.id", ondelete="CASCADE"), index=True
    )
    calibrated_entity: Mapped[MEModel] = relationship(
        "MEModel",
        uselist=False,
        foreign_keys=[calibrated_entity_id],
        back_populates="calibration_result",
    )

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "inherit_condition": id == Entity.id,
    }


class Asset(Identifiable):
    """Asset table."""

    __tablename__ = "asset"
    status: Mapped[AssetStatus]
    path: Mapped[str]  # relative path
    full_path: Mapped[str]  # full path on S3
    is_directory: Mapped[bool]
    content_type: Mapped[ContentType] = mapped_column(
        sa.Enum(ContentType, values_callable=lambda x: [i.value for i in x])
    )
    size: Mapped[BIGINT]
    sha256_digest: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    meta: Mapped[JSON_DICT]
    label: Mapped[AssetLabel]
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id"),  # Asset deletion cascades through ORM app.db.events
        index=True,
    )
    storage_type: Mapped[StorageType]
    upload_meta: Mapped[JSON_DICT | None]
    # parent_id should be set only for files that are children of a directory asset
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("asset.id"), index=True)

    children: Mapped[list[Asset]] = relationship(
        foreign_keys=[parent_id],
        cascade="all, delete-orphan",  # triggers ORM cascade for events
        passive_deletes=False,
        lazy="selectin",
    )

    __table_args__ = (
        Index("ix_asset_full_path", "full_path", unique=True),
        Index("uq_asset_entity_id_path", "path", "entity_id", unique=True),
    )


class METypeDensity(
    NameDescriptionVectorMixin, LocationMixin, SpeciesMixin, MTypesMixin, ETypesMixin, Entity
):
    __tablename__ = EntityType.me_type_density.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class BrainAtlas(NameDescriptionVectorMixin, SpeciesMixin, Entity):
    __tablename__ = EntityType.brain_atlas.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    hierarchy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brain_region_hierarchy.id"), index=True
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class BrainAtlasRegion(Entity, LocationMixin):
    __tablename__ = EntityType.brain_atlas_region.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    # only the volume for leaf nodes is saved; the consumer must calculate
    # volumes depending on which view of the hierarchy they are using
    volume: Mapped[float | None]
    is_leaf_region: Mapped[bool] = mapped_column(default=False)

    brain_atlas_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brain_atlas.id"), index=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class CellComposition(NameDescriptionVectorMixin, LocationMixin, SpeciesMixin, Entity):
    __tablename__ = EntityType.cell_composition.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SimulationCampaign(
    NameDescriptionVectorMixin,
    Entity,
):
    """Represents a simulation campaign entity in the database.

    A simulation campaign represents the specification of a set of simulations.

    it has an asset which is the simulation campaign configuration file.

    Attributes:
        id (uuid.UUID): Primary key for the simulation campaign, referencing the entity ID.
    """

    __tablename__ = EntityType.simulation_campaign.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    entity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), index=True)

    simulations: Mapped[list[Simulation]] = relationship(
        "Simulation",
        uselist=True,
        back_populates="simulation_campaign",
        foreign_keys="Simulation.simulation_campaign_id",
    )
    scan_parameters: Mapped[JSON_DICT] = mapped_column(
        default={},
        nullable=False,
        server_default="{}",
    )
    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "inherit_condition": id == Entity.id,
    }


class SimulatableExtracellularRecordingArrayToSimulation(Base):
    __tablename__ = "simulatable_extracellular_recording_array__simulation"

    simulatable_extracellular_recording_array_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            f"{EntityType.simulatable_extracellular_recording_array}.id", ondelete="CASCADE"
        ),
        primary_key=True,
    )
    simulation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.simulation}.id", ondelete="CASCADE"),
        primary_key=True,
    )


class Simulation(Entity, NameDescriptionVectorMixin):
    """Represents a simulation entity in the database.

    It represents the definition / configuration of a simulation. It has an asset which is
    the SONATA simulation configuration file.

    Attributes:
        id (uuid.UUID): Primary key for the simulation, referencing the entity ID.
        simulation_campaign_id (uuid.UUID): Foreign key referencing the simulation campaign ID.
        simulation_campaign (SimulationCampaign): The simulation campaign this simulation
          belongs to.
        entity_id (uuid.UUID): Foreign key referencing the entity ID.
        entity (Entity): The entity this simulation is associated with.
        number_neurons (int): Number of neurons to be simulated
        number_synapses (int): Number of synapses onto the simulated neurons, 0 if not counted.
        number_synapses_in_replay (int): Number of those synapses whose source neuron spikes in a
            replay input (estimated), 0 if not counted.
        number_spikes_in_replay (int): Number of spikes in the replay inputs, 0 if not counted.
        scan_parameters (JSON_DICT): Scan parameters for the simulation.
        recording_arrays: Simulatable extracellular recording arrays used by this simulation.
    """

    __tablename__ = EntityType.simulation.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    simulation_campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("simulation_campaign.id"), index=True
    )
    simulation_campaign: Mapped[SimulationCampaign] = relationship(
        "SimulationCampaign",
        uselist=False,
        foreign_keys=[simulation_campaign_id],
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), index=True)
    entity: Mapped[Entity] = relationship(
        "Entity",
        uselist=False,
        foreign_keys=[entity_id],
    )
    number_neurons: Mapped[int] = mapped_column(BigInteger)
    number_synapses: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    number_synapses_in_replay: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0"
    )
    number_spikes_in_replay: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    scan_parameters: Mapped[JSON_DICT] = mapped_column(
        default={},
        nullable=False,
        server_default="{}",
    )
    recording_arrays: Mapped[list[SimulatableExtracellularRecordingArray]] = relationship(
        "SimulatableExtracellularRecordingArray",
        primaryjoin=(
            "Simulation.id == SimulatableExtracellularRecordingArrayToSimulation.simulation_id"
        ),
        secondary="simulatable_extracellular_recording_array__simulation",
    )

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "inherit_condition": id == Entity.id,
    }


class SimulationExecution(Activity, ExecutionActivityMixin):
    """Represents the execution of a simulation.

    It stores the execution status of a simulation.

    Attributes:
        id: Primary key for the simulation execution, referencing the entity ID.
    """

    __tablename__ = ActivityType.simulation_execution.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class TaskResult(Entity, NameDescriptionVectorMixin):
    __tablename__ = EntityType.task_result.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    task_result_type: Mapped[TaskResultType]
    data_payload: Mapped[JSON_DICT] = mapped_column(default={}, nullable=False, server_default="{}")

    __mapper_args__ = {"polymorphic_identity": EntityType.task_result.value}  # ruff:ignore[mutable-class-default]


class SimulationResult(Entity, NameDescriptionVectorMixin):
    """Represents the results generated by the execution of a simulation.

    it has a directory asset which in the SONATA format.

    Attributes:
        id (uuid.UUID): Primary key for the simulation result.
    """

    __tablename__ = EntityType.simulation_result.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    simulation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("simulation.id"), index=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SimulationGeneration(Activity):
    """Represents a simulation generation activity in the database.

    A simulation generation activity is responsible for generating the configuration files for each
    simulation part of a simulation campaign.

    Attributes:
        id (uuid.UUID): Primary key for the simulation generation, referencing the activity ID.
    """

    __tablename__ = ActivityType.simulation_generation.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class Validation(Activity):
    __tablename__ = ActivityType.validation.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }


class Calibration(Activity):
    __tablename__ = ActivityType.calibration.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {  # ruff:ignore[mutable-class-default]
        "polymorphic_identity": __tablename__,
        "polymorphic_on": "type",
    }


class Derivation(Identifiable):
    __tablename__ = AssociationType.derivation.value
    used_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), index=True)
    generated_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )
    used: Mapped[Entity] = relationship(foreign_keys=[used_id])
    generated: Mapped[Entity] = relationship(foreign_keys=[generated_id], passive_deletes=True)
    derivation_type: Mapped[DerivationType] = mapped_column(index=True)
    label: Mapped[str | None]

    __table_args__ = (
        UniqueConstraint(
            "used_id",
            "generated_id",
            "derivation_type",
            name="uq_used_id_generated_id_derivation_type",
        ),
    )


class ScientificArtifactPublicationLink(Identifiable):
    """Represents the association between a scientific artifact and a publication in the database.

    This model links a scientific artifact to a publication, specifying the type of publication.
    It enforces uniqueness on the combination of publication and scientific artifact, ensuring that
    each artifact-publication pair is unique. The publication type determines if the artefact was
    used by the publication, or if the publication is used to generate the artifact or if the
    artefact is a result of the publication.

    Attributes:
        publication_id (UUID): Foreign key referencing the associated publication.
        publication_type (PublicationType): Enum indicating the nature of the relationship.
        scientific_artifact_id (UUID): Foreign key referencing the associated scientific artifact.
        publication (Publication): Relationship to the Publication model.
        scientific_artifact (ScientificArtifact): Relationship to the ScientificArtifact model.

    Table:
        Unique constraint on (publication_id, scientific_artifact_id).
    """

    __tablename__ = AssociationType.scientific_artifact_publication_link.value
    publication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publication.id"), index=True)
    publication_type: Mapped[PublicationType]
    scientific_artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scientific_artifact.id", ondelete="CASCADE"), index=True
    )

    publication: Mapped[Publication] = relationship(
        "Publication",
        foreign_keys=[publication_id],
        uselist=False,
    )
    scientific_artifact: Mapped[ScientificArtifact] = relationship(
        "ScientificArtifact",
        foreign_keys=[scientific_artifact_id],
        uselist=False,
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("publication_id", "scientific_artifact_id", name="uq_publishedin_ids"),
    )


class ScientificArtifactExternalUrlLink(Identifiable):
    """Represents the association between a scientific artifact and an external url.

    It enforces uniqueness on the combination of external url and scientific artifact,
    ensuring that each (scientific_artifact, external_url) pair is unique.

    Attributes:
        external_url_id (UUID): Foreign key referencing the associated external url.
        scientific_artifact_id (UUID): Foreign key referencing the associated scientific artifact.
        external_url (ExternalUrl): Relationship to the ExternalUrl model.
        scientific_artifact (ScientificArtifact): Relationship to the ScientificArtifact model.

    Table:
        Unique constraint on (external_url_id, scientific_artifact_id).
    """

    __tablename__ = AssociationType.scientific_artifact_external_url_link.value
    external_url_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_url.id"), index=True)
    scientific_artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scientific_artifact.id", ondelete="CASCADE"), index=True
    )

    external_url: Mapped[ExternalUrl] = relationship(
        "ExternalUrl",
        foreign_keys=[external_url_id],
        uselist=False,
    )
    scientific_artifact: Mapped[ScientificArtifact] = relationship(
        "ScientificArtifact",
        foreign_keys=[scientific_artifact_id],
        uselist=False,
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "external_url_id",
            "scientific_artifact_id",
            name="uq_scientific_artifact_external_url_link",
        ),
    )


class Circuit(ScientificArtifact, NameDescriptionVectorMixin):
    """Represents a neural circuit as a scientific artifact.

       It can be a single neuron up to a whole brain model.

    Attributes:
        id (uuid.UUID): Primary key.
        root_circuit_id (uuid.UUID | None): Optional reference to the root circuit
            (self-referential).
        root_circuit (Circuit | None): Relationship to the root Circuit instance. A root
            circuit does not derive from another circuit.
        atlas_id (uuid.UUID | None): Optional reference to the associated BrainAtlas.
        atlas (BrainAtlas | None): Relationship to the BrainAtlas instance.
        build_category (CircuitBuildCategory): Category describing how the circuit was built.
        scale (CircuitScale): Scale of the circuit (e.g., microcircuit, mesocircuit).
        has_morphologies (bool): Indicates if the circuit includes morphologies.
        has_point_neurons (bool): Indicates if the circuit includes point neurons.
        has_electrical_cell_models (bool): Indicates if the circuit includes electrical cell models.
        has_spines (bool): Indicates if the circuit includes spines.
        number_neurons (int): Number of neurons in the circuit (see notes).
        number_synapses (int): Number of synapses in the circuit (see notes).
        number_connections (int | None): Number of connections in the circuit, if available (see
            notes).

    Notes:
        - Inherits additional attributes from ScientificArtifact (e.g., name, description,
          brain_region).
        - number_neurons should only include intrinsic neurons and no extrinsic (virtual) neurons.
        - number_synapses should only include intrinsic synapses, except for circuit of scale
              'single' in which case it should in particular include extrinsic synapses.
        - number_connections should only include intrinsic connections, except for circuit of scale
              'single' in which case it should in particular include extrinsic connections.

    Assets:
        - sonata_circuit ... Folder containing SONATA circuit files including circuit_config.json
        - compressed_sonata_circuit ... Compressed circuit folder
        - circuit_connectivity_matrices ... Connectivity matrix folder including matrix_config.json
        - circuit_analysis_data ... Analysis data folder including analysis_config.json
        - circuit_figures ... Figure folder including figure_config.json
        - circuit_visualization ... Main circuit visualization
        - node_stats ... Node statistics figure
        - network_stats_a, network_stats_b ... Network statistics figures
        - simulation_designer_image ... Simulation designer image
    """

    __tablename__ = EntityType.circuit.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)

    root_circuit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("circuit.id"), index=True)
    atlas_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("brain_atlas.id"), index=True)

    build_category: Mapped[CircuitBuildCategory]
    scale: Mapped[CircuitScale]

    has_morphologies: Mapped[bool]
    has_point_neurons: Mapped[bool]
    has_electrical_cell_models: Mapped[bool]
    has_spines: Mapped[bool]

    number_neurons: Mapped[int] = mapped_column(BigInteger)
    number_synapses: Mapped[int] = mapped_column(BigInteger)
    number_connections: Mapped[int | None] = mapped_column(BigInteger)

    target_simulator: Mapped[TargetSimulator] = mapped_column(
        sa.Enum(TargetSimulator, values_callable=lambda x: [i.value for i in x]),
        nullable=False,
        server_default=TargetSimulator.neuron,
    )  # sqlalchemy by default uses enum names instead of its values

    # May be added later:
    # version: Mapped[str] = mapped_column(default="")

    # building_workflow_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("building_workflow.id")
    # , index=True, nullable=False, default=None)
    # building_workflow: Mapped[BuildingWorkflow] = relationship("BuildingWorkflow", uselist=False,i
    #  foreign_keys=[building_workflow_id])

    # flatmap_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("flatmap.id"), index=True,i
    #  nullable=True, default=None)
    # flatmap: Mapped[FlatMap] = relationship("FlatMap", uselist=False, foreign_keys=[flatmap_id])

    # calibration_data (multiple entities): ...

    @declared_attr.directive
    @classmethod
    def __table_args__(cls):  # ruff:ignore[undocumented-magic-method, bad-dunder-method-name]
        args = getattr(super(), "__table_args__", ()) or ()
        return (Index("ix_circuit_scale_id", "scale", "id"), *args)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class EMDenseReconstructionDataset(ScientificArtifact, NameDescriptionVectorMixin):
    """Dense EM reconstruction released in format compatible with 'Neuronglancer' and 'CAVE'.

    Attributes:
        id (uuid.UUID): Primary key.

        [related to core EM methodology]
        protocol_document: (str) A link to a document giving a detailed description of the tissue
            preparation protocol.
        fixation: (str) The method and chemicals used for fixing the tissue
            (e.g., 4% paraformaldehyde).
        staining_type: (str) The stains or labels used to visualize specific structures or molecules
            (e.g., heavy metal stains for EM).
        slicing_thickness: (float) The thickness of the tissue sections.
        tissue_shrinkage: (float) Any tissue shrinkage that occurred during processing and whether
            it was corrected.
        microscope_type: (str). The specific type of electron microscope used
            (e.g., Transmission EM, Scanning EM, Serial Block-Face SEM).
        detector: (str) The type of detector used
        slicing_direction: (SlicingDirectionType) The biological slicing direction of the image,
            such as left-to-right, anterior-to-posterior, or dorsal-to-ventral.
        landmarks: (str) The names and coordinates of any anatomical landmarks in the image.
        voltage (float): The technical settings used during imaging -- Voltage
        current (float): The technical settings used during imaging -- Current
        dose (float): The technical settings used during imaging -- Dose
        temperature: (float) The temperature of the sample during imaging.

        [important for analyses]
        volume_resolution_x_nm (float): The x-width of a single voxel of the imaging stack
        volume_resolution_y_nm (float): The y-width of a single voxel of the imaging stack
        volume_resolution_z_nm (float): The z-width of a single voxel of the imaging stack
        release_url (str): A link to the main webpage of the data release
        cave_client_url (str): A url to be used for programmatic access to the data using CAVEclient
        cave_datastack (str): Name of the datastack under that url that contains the data
        precomputed_mesh_url (str): Url that can be used to access precomputed cell meshes
        cell_identifying_property (str): Name of a property (column of a table of the release) that
            can be used to uniquely identify a cell in the data. Often "pt_root_id".

    Notes:
        - Has no assets. Data access all through the specified URLs.
    """

    __tablename__ = EntityType.em_dense_reconstruction_dataset.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)

    protocol_document: Mapped[str | None]
    fixation: Mapped[str | None]
    staining_type: Mapped[str | None]  # TODO: controlled vocabulary?
    slicing_thickness: Mapped[float | None]
    tissue_shrinkage: Mapped[float | None]
    microscope_type: Mapped[str | None]  # TODO: controlled vocabulary
    detector: Mapped[str | None]
    slicing_direction: Mapped[SlicingDirectionType | None]
    landmarks: Mapped[str | None]
    voltage: Mapped[float | None]
    current: Mapped[float | None]
    dose: Mapped[float | None]
    temperature: Mapped[float | None]

    volume_resolution_x_nm: Mapped[float]
    volume_resolution_y_nm: Mapped[float]
    volume_resolution_z_nm: Mapped[float]
    release_url: Mapped[str | None]
    cave_client_url: Mapped[str | None]
    cave_datastack: Mapped[str | None]
    precomputed_mesh_url: Mapped[str | None]
    cell_identifying_property: Mapped[str | None]

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class EMCellMesh(
    ScientificArtifact,
    MTypesMixin,
    NameDescriptionVectorMixin,
    MeasurableEntityMixin,
):
    """Cell surface mesh created from a dense EM reconstruction.

    Attributes:
        id (uuid.UUID): Primary key.
        em_dense_reconstruction_dataset_id (uuid.UUID): The id of the dense em reconstruction
            dataset that the mesh originates from.
        release_version (int): Version of the em reconstruction dataset that was used.
        dense_reconstruction_cell_id (int): An identifier of the cell within the em
            reconstruction dataset. Often it's 'pt_root_id'.
        generation_method (EMMeshGenerationMethod): The algorithm used to generate the
            mesh from volumetric data.
        level_of_detail (int): The level of detail parameter used during mesh generation.
        generation_parameters (str): Any additional parameters of relevance.
        mesh_type (EMMeshType): One of "static" or "dynamic". Static meshes are precomputed,
            dynamic ones are generated when the em reconstruction dataset is queried.

    Notes:
        - Asset: A cell surface mesh in .h5 format.
    """

    __tablename__ = EntityType.em_cell_mesh.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scientific_artifact.id"), primary_key=True)
    em_dense_reconstruction_dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("em_dense_reconstruction_dataset.id"), index=True
    )
    release_version: Mapped[int]
    dense_reconstruction_cell_id: Mapped[BIGINT]
    generation_method: Mapped[EMCellMeshGenerationMethod]
    level_of_detail: Mapped[int]
    generation_parameters: Mapped[JSON_DICT | None]
    mesh_type: Mapped[EMCellMeshType]

    em_dense_reconstruction_dataset: Mapped[EMDenseReconstructionDataset] = relationship(
        foreign_keys=[em_dense_reconstruction_dataset_id],
        uselist=False,
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class AnalysisNotebookTemplate(Entity, NameDescriptionVectorMixin):
    """Represents a notebook template that offers to analyze one or more types of entities.

    Attributes:
        id: (uuid.UUID): Primary key, referencing the entity ID.
        scale: The overall scale of the analysis in the notebook. Used for filtering.
        specifications: Definitions of required python version and inputs,
            with schema AnalysisNotebookTemplateSpecifications.
        assignment_id: Maps the notebook to an assignment in OBI Grading service.

    Assets:
        - a .ipynb file.
        - requirements.txt produced with `pip freeze` if possible.
        - an optional zip archive with label `notebook_required_files`.
    """

    __tablename__ = EntityType.analysis_notebook_template.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    scale: Mapped[AnalysisScale]
    specifications: Mapped[JSON_DICT | None]
    assignment_id: Mapped[str | None] = mapped_column(String(255), index=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class AnalysisNotebookEnvironment(Entity):
    """Represents the environment of the AnalysisNotebookExecution.

    Attributes:
        id: (uuid.UUID): Primary key, referencing the entity ID.
        runtime_info: runtime variables associated with the environment,
            with schema RuntimeInfo.

    Assets:
        - requirements.txt produced with `pip freeze`.
    """

    __tablename__ = EntityType.analysis_notebook_environment.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    runtime_info: Mapped[JSON_DICT | None]

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class AnalysisNotebookExecution(Activity, ExecutionActivityMixin):
    """Represents the execution of a Jupyter notebook to analyze entities and create a result.

    Inputs (used):
        - Analyzed entities
    Outputs (generated):
        - AnalysisNotebookResult

    Attributes:
        id (uuid.UUID): Primary key, referencing the activity ID.
        analysis_notebook_template_id: References the AnalysisNotebookTemplate that was used.
        analysis_notebook_environment_id: References the corresponding AnalysisNotebookEnvironment.
    """

    __tablename__ = ActivityType.analysis_notebook_execution.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)
    analysis_notebook_template_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analysis_notebook_template.id")
    )
    analysis_notebook_environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analysis_notebook_environment.id")
    )

    analysis_notebook_template: Mapped[AnalysisNotebookTemplate | None] = relationship(
        foreign_keys=[analysis_notebook_template_id],
        uselist=False,
    )
    analysis_notebook_environment: Mapped[AnalysisNotebookEnvironment] = relationship(
        foreign_keys=[analysis_notebook_environment_id],
        uselist=False,
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class AnalysisNotebookResult(Entity, NameDescriptionVectorMixin):
    """Represents the result of an analysis notebook in a digested format.

    It should be associated with a .ipynb notebook, containing any number of results.
    Valuable additional info is in the AnalysisNotebookExecution associated with this entity.

    Attributes:
        id (uuid.UUID): Primary key, referencing the entity ID.

    Assets:
        - a .ipynb file.
        - an optional zip archive with label `notebook_required_files`.
    """

    __tablename__ = EntityType.analysis_notebook_result.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class EmCellMeshToSkeletonizationCampaign(Base):
    __tablename__ = "em_cell_mesh__skeletonization_campaign"

    em_cell_mesh_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.em_cell_mesh}.id", ondelete="CASCADE"),
        primary_key=True,
    )
    skeletonization_campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.skeletonization_campaign}.id", ondelete="CASCADE"),
        primary_key=True,
    )


class SkeletonizationCampaign(
    NameDescriptionVectorMixin,
    Entity,
):
    """Represents a skeletonization campaign entity in the database.

    Assets:
        - skeletonization campaign configuration file

    Attributes:
        id (uuid.UUID): Primary key referencing the entity ID.
        scan_parameters (JSON_DICT): Scan parameters for the skeletonization campaign.
    """

    __tablename__ = EntityType.skeletonization_campaign.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    scan_parameters: Mapped[JSON_DICT] = mapped_column(default={}, server_default="{}")

    input_meshes: Mapped[list[EMCellMesh]] = relationship(
        primaryjoin=(
            "SkeletonizationCampaign.id == "
            "EmCellMeshToSkeletonizationCampaign.skeletonization_campaign_id"
        ),
        secondary="em_cell_mesh__skeletonization_campaign",
    )

    skeletonization_configs: Mapped[list[SkeletonizationConfig]] = relationship(
        uselist=True,
        foreign_keys="SkeletonizationConfig.skeletonization_campaign_id",
    )
    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SkeletonizationConfig(Entity, NameDescriptionVectorMixin):
    """Represents the configuration of a skeletonization in the database.

    Assets:
        - An obi-one skeletonization configuration file.

    Attributes:
        id (uuid.UUID): Primary key referencing the entity ID.
        scan_parameters (JSON_DICT): Scan parameters for the skeletonization.
        skeletonization_campaign_id: id of the campaign that generated the config.
        em_cell_mesh_id: id of the mesh used by this config.
    """

    __tablename__ = EntityType.skeletonization_config.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    scan_parameters: Mapped[JSON_DICT] = mapped_column(default={}, server_default="{}")
    skeletonization_campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.skeletonization_campaign}.id"), index=True
    )
    em_cell_mesh_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.em_cell_mesh}.id"), index=True
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SkeletonizationConfigGeneration(Activity):
    """Represents an activity generating the skeletonization configurations.

    Inputs (used):
        - SkeletonizationCampaign
    Outputs (generated):
        - SkeletonizationConfig

    Attributes:
        id (uuid.UUID): Primary key referencing the activity ID.
    """

    __tablename__ = ActivityType.skeletonization_config_generation.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SkeletonizationExecution(Activity, ExecutionActivityMixin):
    """Represents the execution of the skeletonization.

    Inputs (used):
        - SkeletonizationConfig
    Outputs (generated):
        - CellMorphology

    Attributes:
        id (uuid.UUID): Primary key referencing the activity ID.
    """

    __tablename__ = ActivityType.skeletonization_execution.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class EntityToTaskConfig(Base):
    """Represents the many-to-many associations between entities used as input and task configs."""

    __tablename__ = "entity__task_config"

    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"),
        primary_key=True,
    )
    task_config_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.task_config}.id", ondelete="CASCADE"),
        primary_key=True,
    )


class TaskConfig(NameDescriptionVectorMixin, Entity):
    """Represents the configuration of a generic task.

    Assets:
        - task configuration file.

    Attributes:
        id (uuid.UUID): Primary key referencing the entity ID.
        task_config_type: Type of task config.
        meta (JSON_DICT): Meta parameters for the task.
        task_config_generator_id: id of the task that generated this task config.
        inputs: entities used as input for the task.
    """

    __tablename__ = EntityType.task_config.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    task_config_type: Mapped[TaskConfigType] = mapped_column(index=True)
    meta: Mapped[JSON_DICT] = mapped_column(default={}, server_default="{}")
    task_config_generator_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{EntityType.task_config}.id"), index=True
    )
    inputs: Mapped[list[Entity]] = relationship(
        primaryjoin="TaskConfig.id == EntityToTaskConfig.task_config_id",
        secondary="entity__task_config",
    )

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class TaskActivity(Activity, ExecutionActivityMixin):
    """Represents a generic task activity.

    Inputs (used):
        - TaskConfig (one)
    Outputs (generated):
        - Entity (many)

    Attributes:
        id (uuid.UUID): Primary key referencing the activity ID.
        task_activity_type: Type of task config.
    """

    __tablename__ = ActivityType.task_activity.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id"), primary_key=True)
    task_activity_type: Mapped[TaskActivityType] = mapped_column(index=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SimulatableExtracellularRecordingArray(Entity, NameDescriptionVectorMixin):
    __tablename__ = EntityType.simulatable_extracellular_recording_array

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    electrode_type: Mapped[ElectrodeType]

    circuit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{EntityType.circuit}.id"))

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class SpikeReportFile(Entity, NameDescriptionVectorMixin):
    """SONATA spike file of a circuit, e.g. to replay its spikes in a simulation.

    Attributes:
        id (uuid.UUID): Primary key, referencing the entity ID.
        circuit_id (uuid.UUID): Circuit whose node populations the spikes belong to.
        node_populations (list[NodePopulationSpikes]): Per node population of the file: its
          name, number of spikes and number of distinct spiking nodes.
        t_start (float): Time of the first spike, in ms.
        t_end (float): Time of the last spike, in ms.
        number_spikes (int): Number of spikes in the file, over all populations.

    Assets:
        - an HDF5 file with label `spike_report`, in the SONATA spike file format.
    """

    __tablename__ = EntityType.spike_report_file.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    circuit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{EntityType.circuit}.id"), index=True
    )
    node_populations: Mapped[list[NodePopulationSpikes]] = mapped_column(JSONB)
    t_start: Mapped[float]
    t_end: Mapped[float]
    number_spikes: Mapped[int] = mapped_column(BigInteger)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


class ResearchLog(Entity, NameDescriptionVectorMixin):
    """Represents the logbook of a research session, e.g. produced by an agent in a sandbox.

    The entities used and produced during the session are linked with derivations of type
    `research_log_input` and `research_log_output`, where the ResearchLog is the generated entity.

    Attributes:
        id (uuid.UUID): Primary key, referencing the entity ID.

    Assets:
        - a markdown file with label `research_log_document`.
        - an optional directory with label `research_log_files`, containing the files embedded
          or referenced by the logbook.
    """

    __tablename__ = EntityType.research_log.value

    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)

    __mapper_args__ = {"polymorphic_identity": __tablename__}  # ruff:ignore[mutable-class-default]


def _workflow_run_select() -> sa.Select:
    """Return the select of the entities listed as workflow runs, with their common columns."""
    entity = Entity.__table__
    task_config = TaskConfig.__table__
    simulation_campaign = SimulationCampaign.__table__
    circuit = Circuit.__table__
    target = Entity.__table__.alias("workflow_target")
    workflow_type = sa.case(
        (task_config.c.id.is_not(None), sa.cast(task_config.c.task_config_type, String)),
        (
            circuit.c.id.is_not(None),
            sa.literal("simulation_campaign__circuit__", String) + sa.cast(circuit.c.scale, String),
        ),
        else_=sa.literal("simulation_campaign__", String) + sa.cast(target.c.type, String),
    )
    return (
        sa.select(
            entity.c.id,
            entity.c.type,
            workflow_type.label("workflow_type"),
            task_config.c.task_config_type,
            target.c.type.label("simulated_entity_type"),
            circuit.c.scale,
            func.coalesce(task_config.c.name, simulation_campaign.c.name).label("name"),
            func.coalesce(task_config.c.description, simulation_campaign.c.description).label(
                "description"
            ),
            entity.c.lifecycle_status,
            entity.c.authorized_project_id,
            entity.c.authorized_public,
            entity.c.creation_date,
            entity.c.update_date,
            entity.c.created_by_id,
            entity.c.updated_by_id,
        )
        .select_from(entity)
        .outerjoin(task_config, task_config.c.id == entity.c.id)
        .outerjoin(simulation_campaign, simulation_campaign.c.id == entity.c.id)
        .outerjoin(target, target.c.id == simulation_campaign.c.entity_id)
        .outerjoin(circuit, circuit.c.id == simulation_campaign.c.entity_id)
        .where(
            entity.c.type.in_(
                sa.bindparam(
                    None,
                    [EntityType.task_config, EntityType.simulation_campaign],
                    expanding=True,
                    literal_execute=True,
                )
            )
        )
    )


class WorkflowRun(Base):
    """Read-only view of the entities representing a workflow run, used by `/entity/workflow-run`.

    It's mapped on a select, not on a table: it isn't in the metadata, and it can't be written.
    The rows are the task configs and the simulation campaigns; the service restricts them to
    the types in `WorkflowType`.

    Attributes:
        id (uuid.UUID): The id of the task config or simulation campaign.
        type (EntityType): `task_config` or `simulation_campaign`.
        workflow_type (str): The task config type, or `simulation_campaign__<simulated type>`.
        task_config_type (TaskConfigType | None): The task config type, for task configs.
        simulated_entity_type (EntityType | None): The type of the simulated entity, for
            simulation campaigns.
        scale (CircuitScale | None): The scale of the simulated circuit, if any.
    """

    __tablename__ = "workflow_run"
    __table__ = _workflow_run_select().subquery("workflow_run")
    __mapper_args__ = {"primary_key": [__table__.c.id]}  # ruff:ignore[mutable-class-default]

    id: Mapped[uuid.UUID]
    type: Mapped[EntityType]
    workflow_type: Mapped[str]
    task_config_type: Mapped[TaskConfigType | None]
    simulated_entity_type: Mapped[EntityType | None]
    scale: Mapped[CircuitScale | None]
    name: Mapped[str]
    description: Mapped[str]
    lifecycle_status: Mapped[EntityLifecycleStatus]
    authorized_project_id: Mapped[uuid.UUID]
    authorized_public: Mapped[bool]
    creation_date: Mapped[datetime]
    update_date: Mapped[datetime]
    created_by_id: Mapped[uuid.UUID]
    updated_by_id: Mapped[uuid.UUID]

    created_by: Mapped[PlatformUser] = relationship(
        "PlatformUser",
        primaryjoin=lambda: foreign(WorkflowRun.created_by_id) == PlatformUser.id,
        uselist=False,
        viewonly=True,
    )
    updated_by: Mapped[PlatformUser] = relationship(
        "PlatformUser",
        primaryjoin=lambda: foreign(WorkflowRun.updated_by_id) == PlatformUser.id,
        uselist=False,
        viewonly=True,
    )


register_model_events()
