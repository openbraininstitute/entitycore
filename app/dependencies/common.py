import uuid
from http import HTTPStatus
from typing import Annotated, Any, Protocol

import sqlalchemy as sa
from fastapi import Depends, Header, Query
from fastapi.dependencies.models import Dependant
from pydantic import BaseModel, BeforeValidator, Field, model_validator
from sqlalchemy.orm import DeclarativeBase, InstrumentedAttribute, Session
from starlette.requests import Request

from app.db.model import Identifiable
from app.db.types import DerivationType
from app.errors import ApiError, ApiErrorCode
from app.filters.brain_region import WithinBrainRegionDirection, filter_by_region
from app.queries.expand import EXPAND_DESCRIPTION, ExpandPaths, SchemaSpec, expand_enum
from app.queries.types import FacetQueryParamsMap
from app.schemas.asset import Sha256Digest
from app.schemas.types import Facet, Facets, HeaderKey, PaginationRequest


class BuildFacetQuery(Protocol):
    """Build a facet query with the given facet key."""

    def __call__(self, *, facet_key: str) -> sa.Select: ...


def forbid_extra_query_params(
    request: Request,
    *,
    allow_extra_params: Annotated[bool, Query(include_in_schema=False)] = False,
) -> None:
    """Forbid extra query parameters.

    If needed, this can be disabled per request by setting the param `allow_extra_params=true`,
    but this option is intended for internal use, and it might be removed in the future.
    """

    def traverse(dependant: Dependant, params: dict[str, bool]) -> dict[str, bool]:
        """Update params from the query_params of all the dependencies.

        Return a dict of all the known params and the boolean values of `include_in_schema`.
        """
        params.update(
            (param.alias, getattr(param.field_info, "include_in_schema", True))
            for param in dependant.query_params
        )
        for dependency in dependant.dependencies:
            traverse(dependency, params)
        return params

    if allow_extra_params:
        return

    # possible improvement: cache allowed_params by request.scope["method"], request.scope["path"]
    allowed_params = traverse(request.scope["route"].dependant, params={})
    query_params = set(request.query_params.keys())
    if unknown_params := query_params.difference(allowed_params):
        raise ApiError(
            message="Unknown query parameters",
            error_code=ApiErrorCode.INVALID_REQUEST,
            http_status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            details={
                "unknown_params": sorted(unknown_params),
                "allowed_params": sorted(
                    param
                    for param, include_in_schema in allowed_params.items()
                    if include_in_schema
                ),
            },
        )


def _get_facets(
    db: Session,
    build_facet_query: BuildFacetQuery,
    name_to_facet_query_params: FacetQueryParamsMap,
    count_distinct_field: sa.SQLColumnExpression,
) -> Facets:
    facets = {}
    groupby_keys = ["id", "label", "type"]
    orderby_keys = ["label"]
    for facet_type, fields in name_to_facet_query_params.items():
        groupby_fields = {"type": sa.literal(facet_type), **fields}
        groupby_columns = [groupby_fields[key].label(key) for key in groupby_keys]  # type: ignore[attr-defined]
        # literal_column renders inline ordinals (GROUP BY 1, 2, 3); sa.literal emits bound params
        groupby_ids = [sa.literal_column(str(i + 1)) for i in range(len(groupby_columns))]
        facet_q = build_facet_query(facet_key=facet_type)
        # ensure that only the required columns are selected
        facet_q = (
            facet_q.with_only_columns(
                *groupby_columns,
                sa.func.count(sa.func.distinct(count_distinct_field)).label("count"),
            )
            .group_by(*groupby_ids)
            .order_by(*orderby_keys)
        )

        # use only the inner name as the key, in case of nested filters
        facets[facet_type.rsplit(".", maxsplit=1)[-1]] = [
            Facet.model_validate(row, from_attributes=True)
            for row in db.execute(facet_q).all()
            if row.id is not None  # exclude null rows if present
        ]

    return facets


class WithFacets(BaseModel):
    with_facets: bool = False
    facet_exclude: list[str] = []

    @model_validator(mode="after")
    def check_facet_exclude(self):
        """Check that facet_exclude is used only with with_facets."""
        if self.facet_exclude and not self.with_facets:
            raise ApiError(
                message="`facet_exclude` requires `with_facets=true`",
                error_code=ApiErrorCode.INVALID_REQUEST,
                http_status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                details={"facet_exclude": self.facet_exclude},
            )
        return self

    def __call__(
        self,
        db: Session,
        build_facet_query: BuildFacetQuery,
        name_to_facet_query_params: FacetQueryParamsMap,
        count_distinct_field: sa.SQLColumnExpression,
    ):
        if not self.with_facets:
            return None

        return _get_facets(
            db,
            build_facet_query,
            name_to_facet_query_params,
            count_distinct_field,
        )


def facets_query(
    *,
    with_facets: bool = False,
    facet_exclude: Annotated[
        tuple[str, ...],
        Query(
            description=(
                "Filter ignored by its own facet, e.g. `mtype__pref_label__in`. Repeatable, "
                "requires `with_facets=true`."
            ),
        ),
    ] = (),
) -> WithFacets:
    """Return the facet query params."""
    return WithFacets(with_facets=with_facets, facet_exclude=list(facet_exclude))


class Search[T: DeclarativeBase](BaseModel):
    search: str | None = None

    def __call__(self, q: sa.Select[T], vector_col: InstrumentedAttribute):
        if not self.search:
            return q

        return q.where(vector_col.match(self.search))


class InBrainRegionQuery(BaseModel):
    """Handle parameters for within_brain_region_* query params.

    The parameters `within_brain_region_direction` and `within_brain_region_brain_region_id` can be
    both specified at the same time, or both left unspecified to not filter.

    The parameter `within_brain_region_hierarchy_id` is deprecated, and is
    not used or verified: see https://github.com/openbraininstitute/entitycore/issues/567
    It will be removed in a future version.
    """

    within_brain_region_brain_region_id: uuid.UUID | None = None
    within_brain_region_direction: WithinBrainRegionDirection | None = None

    # only for backwards compat; ignored
    # Not using Annotated syntax because apparently not showing the deprecated flag in openapi
    within_brain_region_hierarchy_id: uuid.UUID | None = Field(Query(None, deprecated=True))

    @model_validator(mode="after")
    def check_brain_region_id_and_direction(self):
        """Check within_brain_region_direction and within_brain_region_brain_region_id.

        They need to be both None, or both not None.
        """
        brain_region_id = self.within_brain_region_brain_region_id
        direction = self.within_brain_region_direction

        if brain_region_id is not None and direction is None:
            raise ApiError(
                message=(
                    "Need to specify `within_brain_region_direction` "
                    "when `within_brain_region_brain_region_id` is specified"
                ),
                error_code=ApiErrorCode.INVALID_REQUEST,
                http_status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                details={
                    "within_brain_region_brain_region_id": f"{brain_region_id}",
                    "within_brain_region_direction": f"{direction}",
                },
            )

        if brain_region_id is None and direction is not None:
            raise ApiError(
                message=(
                    "Need to specify `within_brain_region_brain_region_id` "
                    "when `within_brain_region_direction` is specified"
                ),
                error_code=ApiErrorCode.INVALID_REQUEST,
                http_status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                details={
                    "within_brain_region_brain_region_id": f"{brain_region_id}",
                    "within_brain_region_direction": f"{direction}",
                },
            )
        return self

    def __call__(self, query: sa.Select, db_model_class):
        if (
            self.within_brain_region_brain_region_id is None
            and self.within_brain_region_direction is None
        ):
            return query

        # this was already checked by model_validator; adding asserts so typing is happy
        assert self.within_brain_region_brain_region_id  # ruff:ignore[assert]
        assert self.within_brain_region_direction  # ruff:ignore[assert]

        return filter_by_region(
            query=query,
            model=db_model_class,
            brain_region_id=self.within_brain_region_brain_region_id,
            direction=self.within_brain_region_direction,
        )


class DerivationQuery(BaseModel):
    used_id: uuid.UUID
    generated_id: uuid.UUID
    derivation_type: DerivationType


PaginationQuery = Annotated[PaginationRequest, Depends(PaginationRequest)]
FacetsDep = Annotated[WithFacets, Depends(facets_query)]
SearchDep = Annotated[Search, Depends()]
InBrainRegionDep = Annotated[InBrainRegionQuery, Depends()]
DerivationQueryDep = Annotated[DerivationQuery, Depends()]


def _strip_quotes(value: str) -> str:
    value = value.strip()
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] == '"' else value


def get_if_match(
    if_match: Annotated[
        list[Annotated[Sha256Digest, BeforeValidator(_strip_quotes)]],
        Header(
            alias=HeaderKey.if_match,
            min_length=1,
            max_length=1,
            description="The sha256_digest you last read, quoted or not, in one field.",
        ),
    ],
) -> str:
    """Return the sha256 sent in ``If-Match``, in lowercase.

    Args:
        if_match: The ``If-Match`` header: one field with one sha256, quoted or not.
    """
    return if_match[0].lower()


IfMatchDep = Annotated[str, Depends(get_if_match)]


def expand_query(schema: SchemaSpec, db_model_class: type[Identifiable]) -> Any:
    """Return the dependency of the `expand` query param, for endpoints returning schema.

    The allowed values are an enum named after the schema, documented in OpenAPI; invalid values
    return 422.

    Example:
        >>> ExpandDep = Annotated[ExpandPaths, expand_query(CircuitRead, Circuit)]
        >>> def read_one(..., expand: ExpandDep = frozenset()) -> CircuitRead: ...
    """
    expand_values = expand_enum(schema, db_model_class)

    def parse_expand(
        expand: Annotated[
            set[expand_values] | None,  # pyright: ignore[reportInvalidTypeForm]
            Query(description=EXPAND_DESCRIPTION),
        ] = None,
    ) -> ExpandPaths:
        return frozenset(expand or ())

    return Depends(parse_expand)
