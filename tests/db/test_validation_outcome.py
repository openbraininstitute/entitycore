import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db.model import EModel, ValidatableEntityMixin
from app.db.types import ValidationOutcome

from tests.conftest import CreateIds
from tests.utils import assign_validation_outcomes


def test_comparator_operators(db, client, create_emodel_ids: CreateIds):
    ids_by_outcome = assign_validation_outcomes(client, create_emodel_ids(3))
    all_ids = set(ids_by_outcome.values())

    def select_ids(predicate) -> set[str]:
        query = sa.select(EModel.id).where(EModel.id.in_(all_ids), predicate)
        return {str(entity_id) for entity_id in db.scalars(query)}

    for outcome, entity_id in ids_by_outcome.items():
        assert select_ids(EModel.validation_outcome == outcome) == {entity_id}
        assert select_ids(EModel.validation_outcome != outcome) == all_ids - {entity_id}

    outcomes = [ValidationOutcome.passed, ValidationOutcome.failed]
    expected = {ids_by_outcome[outcome] for outcome in outcomes}
    assert select_ids(EModel.validation_outcome.in_(outcomes)) == expected
    assert select_ids(EModel.validation_outcome.not_in(outcomes)) == all_ids - expected
    assert select_ids(EModel.validation_outcome.in_([])) == set()
    assert select_ids(EModel.validation_outcome.not_in([])) == all_ids


def test_mixin_requires_entity():
    # use a separate declarative base, to avoid registering the table in the app metadata
    class _Base(DeclarativeBase):
        pass

    with pytest.raises(TypeError, match="should be an Entity"):

        class NotEntity(ValidatableEntityMixin, _Base):
            __tablename__ = "not_entity"
            id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
