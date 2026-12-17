import uuid
from collections.abc import Iterable
from typing import cast

import sqlalchemy as sa
from sqlalchemy import SQLColumnExpression
from sqlalchemy.ext.hybrid import Comparator

from app.db.types import ValidationOutcome


class ValidationOutcomeComparator(Comparator[ValidationOutcome]):
    """Compare the validation outcome of an entity using EXISTS predicates.

    Each outcome is translated to EXISTS / NOT EXISTS predicates on the validation results,
    instead of comparing the CASE expression, so that PostgreSQL can plan them as semi/anti joins
    using the index on the column referencing the validated entity.
    """

    def __init__(
        self,
        entity_id: SQLColumnExpression[uuid.UUID],
        *,
        validated_entity_id: SQLColumnExpression[uuid.UUID],
        passed: SQLColumnExpression[bool],
    ) -> None:
        """Init the comparator, using the CASE expression for selecting and ordering.

        Args:
            entity_id: id of the validated entity, in the outer query.
            validated_entity_id: column of the validation results referencing the entity.
            passed: column of the validation results with the result of the validation.
        """
        self.entity_id = entity_id
        self.validated_entity_id = validated_entity_id
        self.passed = passed
        super().__init__(self._case())

    # defining __eq__ would set __hash__ to None, so keep the hash of the parent, as SQLAlchemy does
    __hash__ = Comparator.__hash__

    def _exists(self, *, failed_only: bool) -> sa.Exists:
        """Return EXISTS on the validation results of the entity.

        Args:
            failed_only: if True, consider only the validation results with `passed=False`.
        """
        query = sa.exists().where(self.validated_entity_id == self.entity_id)
        if failed_only:
            query = query.where(self.passed.is_(False))
        return query

    def _case(self) -> sa.ColumnElement[ValidationOutcome]:
        """Return the CASE expression evaluating to the validation outcome of the entity."""
        case = sa.case(
            (~self._exists(failed_only=False), ValidationOutcome.not_validated.value),
            (self._exists(failed_only=True), ValidationOutcome.failed.value),
            else_=ValidationOutcome.passed.value,
        )
        # sa.case infers the type from the literals (str), while the values are ValidationOutcome
        return cast("sa.ColumnElement[ValidationOutcome]", case)

    def _predicate(self, outcome: object) -> sa.ColumnElement[bool]:
        """Return the predicate matching the given outcome.

        Args:
            outcome: the validation outcome, as enum or string. Other values raise ValueError
                when converted to ValidationOutcome.
        """
        match ValidationOutcome(outcome):
            case ValidationOutcome.not_validated:
                return ~self._exists(failed_only=False)
            case ValidationOutcome.failed:
                return self._exists(failed_only=True)
            case ValidationOutcome.passed:  # pragma: no branch
                return sa.and_(self._exists(failed_only=False), ~self._exists(failed_only=True))

    def __eq__(self, other: object) -> sa.ColumnElement[bool]:
        """Return the predicate matching the given outcome, e.g. `outcome == "failed"`."""
        return self._predicate(other)

    def __ne__(self, other: object) -> sa.ColumnElement[bool]:
        """Return the predicate not matching the given outcome, e.g. `outcome != "failed"`."""
        return sa.not_(self._predicate(other))

    # narrower than SQLCoreOperations.in_: only outcome values, no bind parameters or subqueries
    def in_(self, other: Iterable[ValidationOutcome | str]) -> sa.ColumnElement[bool]:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Return the predicate matching any of the given outcomes.

        Args:
            other: the validation outcomes. If empty, the predicate is always false.
        """
        return sa.or_(sa.false(), *(self._predicate(outcome) for outcome in other))

    # narrower than SQLCoreOperations.not_in: only outcome values, no bind parameters or subqueries
    def not_in(self, other: Iterable[ValidationOutcome | str]) -> sa.ColumnElement[bool]:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Return the predicate matching none of the given outcomes.

        Args:
            other: the validation outcomes. If empty, the predicate is always true.
        """
        return sa.not_(self.in_(other))
