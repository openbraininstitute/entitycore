import uuid
from collections.abc import Callable, Iterable
from http import HTTPStatus

import sqlalchemy as sa
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.sql import operators

from app.db.auth import (
    constrain_to_readable_entities_by_project,
    constrain_to_writable_entities,
)
from app.db.model import Activity, Entity, Identifiable
from app.db.utils import (
    get_authorized_project_id_declaring_class,
    get_entity_types,
    load_db_model_from_pydantic,
    relationships_of_columns,
    update_model,
)
from app.dependencies.common import (
    InBrainRegionQuery,
    PaginationQuery,
    Search,
    WithFacets,
)
from app.errors import (
    ApiError,
    ApiErrorCode,
    ensure_authorized_references,
    ensure_foreign_keys_integrity,
    ensure_result,
    ensure_uniqueness,
)
from app.filters.base import CustomFilter
from app.queries import crud
from app.queries.alias_registry import Aliases
from app.queries.constants import NESTED_RELATIONSHIPS_MAP
from app.queries.expand import ExpandPaths, apply_expand, unrequested_loaded_attrs
from app.queries.expand_loaders import ExpandContext
from app.queries.filter import filter_from_db, resolve_facet_exclude
from app.queries.types import (
    ApplyOperations,
    FacetQueryParamsMap,
    JoinSpecMap,
    SupportsModelValidate,
)
from app.queries.utils import (
    create_associations_to_entities,
    get_or_create_user,
    is_user_authorized_for_deletion,
)
from app.schemas.activity import ActivityCreate, ActivityUpdate
from app.schemas.auth import UserContext, UserContextWithProjectId
from app.schemas.base import Schema
from app.schemas.routers import DeleteResponse
from app.schemas.types import ListResponse, PaginationResponse


def router_read_one[T: Schema, I: Identifiable](
    *,
    id_: uuid.UUID,
    db: Session,
    db_model_class: type[I],
    user_context: UserContext | None,
    response_schema_class: SupportsModelValidate[T],
    apply_operations: ApplyOperations[I] | None,
    expand: ExpandPaths | None = None,
) -> T:
    """Read a model from the database.

    Args:
        id_: id of the entity to read.
        db: database session.
        db_model_class: database model class.
        user_context: the user context with project id and user information.
        response_schema_class: Pydantic schema class for the returned data.
        apply_operations: transformer function that modifies the select query.
        expand: optional expand values (see app.queries.expand).

    Returns:
        the model data as a Pydantic model.
    """
    query = sa.select(db_model_class).where(db_model_class.id == id_)
    if user_context and (
        id_model_class := get_authorized_project_id_declaring_class(db_model_class)
    ):
        query = constrain_to_readable_entities_by_project(
            query=query,
            project_id=user_context.project_id,
            db_model_class=id_model_class,
        )
    if apply_operations:
        query = apply_operations(query)
    expand_context = ExpandContext(
        check_authorized_project=user_context is not None,
        project_id=user_context.project_id if user_context else None,
    )
    query = apply_expand(
        query, db_model_class, response_schema_class, expand, context=expand_context
    )
    with ensure_result(error_message=f"{db_model_class.__name__} not found"):
        row = db.execute(query).unique().scalar_one()
    return response_schema_class.model_validate(row)


def router_create_activity_one[T: Schema, I: Activity](
    *,
    db: Session,
    db_model_class: type[I],
    user_context: UserContext | UserContextWithProjectId,
    json_model: ActivityCreate,
    response_schema_class: SupportsModelValidate[T],
    apply_operations: ApplyOperations | None = None,
):
    nested_relationships = NESTED_RELATIONSHIPS_MAP[Activity]
    created_by_id = updated_by_id = project_id = None

    db_user = get_or_create_user(db, user_context.profile)
    created_by_id = updated_by_id = db_user.id
    project_id = user_context.project_id

    # do not inlcude used_ids/generated_ids because they are relationships and need to be added in
    # the respective Usage/Generation tables
    db_model_instance = load_db_model_from_pydantic(
        json_model,
        db_model_class,
        created_by_id=created_by_id,
        updated_by_id=updated_by_id,
        authorized_project_id=project_id,
        ignore_attributes=set(nested_relationships),
    )

    with (
        ensure_foreign_keys_integrity("One or more foreign keys do not exist in the db"),
        ensure_uniqueness(f"{db_model_class.__name__} already exists or breaks unique constraints"),
        ensure_authorized_references(
            f"One of the entities referenced by {db_model_class.__name__} "
            f"is not public or not owned by the user"
        ),
    ):
        db.add(db_model_instance)
        db.flush()

    create_associations_to_entities(
        db=db,
        parent=db_model_instance,
        json_model=json_model,
        nested_relationships=nested_relationships,
        project_id=db_model_instance.authorized_project_id,
        action="create",
    )

    if apply_operations:
        q = sa.select(db_model_class).where(db_model_class.id == db_model_instance.id)
        q = apply_operations(q)
        db_model_instance = db.execute(q).unique().scalar_one()
    else:
        db.refresh(db_model_instance)
    return response_schema_class.model_validate(db_model_instance)


def _read_again[I: Identifiable](
    *,
    db: Session,
    db_model_class: type[I],
    id_: uuid.UUID,
    apply_operations: ApplyOperations | None,
    response_schema_class: SupportsModelValidate,
    expand: ExpandPaths | None,
    expand_context: ExpandContext,
) -> I:
    """Read again an item of the session, with the loader options of the service and expand."""
    query = sa.select(db_model_class).where(db_model_class.id == id_)
    if apply_operations:
        query = apply_operations(query)
    query = apply_expand(
        query, db_model_class, response_schema_class, expand, context=expand_context
    )
    return db.execute(query).unique().scalar_one()


def router_create_one[T: Schema, I: Identifiable](
    *,
    db: Session,
    db_model_class: type[I],
    user_context: UserContext | UserContextWithProjectId,
    json_model: BaseModel,
    response_schema_class: SupportsModelValidate[T],
    apply_operations: ApplyOperations | None = None,
    embedding: list[float] | None = None,
    expand: ExpandPaths | None = None,
) -> T:
    """Create a model in the database.

    Args:
        db: database session.
        db_model_class: database model class.
        user_context: the user context with project id and user information.
        json_model: instance of the Pydantic model.
        response_schema_class: Pydantic schema class for the returned data.
        apply_operations: transformer function that modifies the select query.
        embedding: optional embedding vector to attach to the model.
        expand: optional expand values (see app.queries.expand).

    Returns:
        the written model data as a Pydantic model.
    """
    nested_relationships = NESTED_RELATIONSHIPS_MAP.get(db_model_class)
    created_by_id = updated_by_id = project_id = None

    db_user = get_or_create_user(db, user_context.profile)
    created_by_id = updated_by_id = db_user.id

    project_id = (
        user_context.project_id
        if get_authorized_project_id_declaring_class(db_model_class)
        else None
    )

    db_model_instance = load_db_model_from_pydantic(
        json_model,
        db_model_class,
        created_by_id=created_by_id,
        updated_by_id=updated_by_id,
        authorized_project_id=project_id,
        ignore_attributes=set(nested_relationships) if nested_relationships else None,
    )

    if embedding is not None and hasattr(db_model_instance, "embedding"):
        db_model_instance.embedding = embedding  # type: ignore[attr-defined]

    with (
        ensure_foreign_keys_integrity("One or more foreign keys do not exist in the db"),
        ensure_uniqueness(f"{db_model_class.__name__} already exists or breaks unique constraints"),
        ensure_authorized_references(
            f"One of the entities referenced by {db_model_class.__name__} "
            f"is not public or not owned by the user"
        ),
    ):
        db.add(db_model_instance)
        db.flush()

    if nested_relationships:
        create_associations_to_entities(
            db=db,
            parent=db_model_instance,
            json_model=json_model,
            nested_relationships=nested_relationships,
            project_id=getattr(db_model_instance, "authorized_project_id", None),
            action="create",
        )

    if apply_operations or expand:
        # the project of the created row, also for the admin create that has no context project
        expand_context = ExpandContext(
            check_authorized_project=True,
            project_id=getattr(db_model_instance, "authorized_project_id", None)
            or user_context.project_id,
        )
        db_model_instance = _read_again(
            db=db,
            db_model_class=db_model_class,
            id_=db_model_instance.id,
            apply_operations=apply_operations,
            response_schema_class=response_schema_class,
            expand=expand,
            expand_context=expand_context,
        )
    else:
        db.refresh(db_model_instance)

    return response_schema_class.model_validate(db_model_instance)


def _with_subquery[I: Identifiable](
    data_query: sa.Select[I],
    db_model_class: type[I],
) -> sa.Select[I]:
    """Build and return a new data_query using a subquery.

    This is more performant when:

    - using pagination and requesting a large offset, and
    - needing many columns for building the results, but not all of them are needed for filtering.
    """
    order_by_clauses = data_query._order_by_clauses  # ruff:ignore[private-member-access]
    # dict of modifiers as found in UnaryExpression.
    modifiers = {
        operators.desc_op: lambda x: x.desc(),
        operators.asc_op: lambda x: x.asc(),
    }

    # list of (label_name, element, modifier)
    labeled_sort_columns = []
    for i, ob in enumerate(order_by_clauses):
        # element is the plain column needed in the subquery, without ASC/DESC if UnaryExpression
        element = getattr(ob, "element", ob)
        # modifier contains the ASC/DESC ordering
        modifier = getattr(ob, "modifier", None)
        # label_name is needed for ordering the outer query even in case of BinaryExpression
        label_name = f"_s{i}"
        labeled_sort_columns.append((label_name, element, modifier))

    select_cols = [db_model_class.id] + [
        element.label(label_name) for (label_name, element, _) in labeled_sort_columns
    ]
    # DISTINCT collapses the duplicate id rows that a one-to-many filter join produces
    # (e.g. the derivation-type filters, where a circuit can match several Derivation rows).
    # Without it, OFFSET/LIMIT would page over the duplicated rows while total_items uses
    # count(distinct id), so a circuit could repeat across pages or be skipped. Every ORDER BY
    # element is included in the select list above, so SELECT DISTINCT is always valid here.
    subq = data_query.with_only_columns(*select_cols).distinct().subquery()

    outer_order_bys = []
    for label_name, _, modifier in labeled_sort_columns:
        sub_col = subq.c[label_name]
        if modifier:
            sub_col = modifiers[modifier](sub_col)
        outer_order_bys.append(sub_col)

    # build the final query
    return (
        sa.select(db_model_class)
        .join(subq, subq.c.id == db_model_class.id)
        .order_by(*outer_order_bys)
    )


def _retrieve_rows[I: Identifiable](
    *,
    db: Session,
    db_model_class: type[I],
    aliases: Aliases | None,
    apply_data_query_operations: ApplyOperations[I] | None,
    pagination_request: PaginationQuery,
    filter_model: CustomFilter[I],
    embedding: list[float] | None = None,
    expand: ExpandPaths | None = None,
    expand_context: ExpandContext,
    response_schema_class: SupportsModelValidate,
    filter_query: sa.Select[I],
) -> Iterable[I]:
    """Execute the data query and return matching rows, or an empty list if page_size is 0."""
    if pagination_request.page_size <= 0:
        return []

    ensure_stable_sorting = [db_model_class.creation_date.desc(), db_model_class.id]

    data_query = (
        filter_model.sort(filter_query, aliases=aliases)
        .order_by(*ensure_stable_sorting)
        .with_only_columns(db_model_class)
        .offset(pagination_request.offset)
        .limit(pagination_request.page_size)
    )

    # Add semantic similarity ordering if embedding is provided and model has embedding field
    if embedding is not None and hasattr(db_model_class, "embedding"):
        # Remove existing ordering clauses
        data_query._order_by_clauses = ()  # ruff:ignore[private-member-access]

        # Order by L2 distance first, then by ID to guarantee uniqueness
        data_query = data_query.order_by(
            db_model_class.embedding.l2_distance(embedding),  # type: ignore[attr-defined]
            *ensure_stable_sorting,
        )

    if apply_data_query_operations:
        data_query = _with_subquery(data_query=data_query, db_model_class=db_model_class)
        data_query = apply_data_query_operations(data_query)

    data_query = apply_expand(
        data_query, db_model_class, response_schema_class, expand, context=expand_context
    )

    # unique is needed b/c it contains results that include joined eager loads against collections
    return db.execute(data_query).scalars().unique()


def _facet_filter_model_factory[I: Identifiable](
    filter_model: CustomFilter[I],
    *,
    facets: WithFacets | None,
    name_to_facet_query_params: FacetQueryParamsMap | None,
) -> Callable[[str], CustomFilter[I]]:
    """Return a function giving the filter model of each facet, without its `facet_exclude`."""
    facet_exclude = (
        resolve_facet_exclude(
            type(filter_model), name_to_facet_query_params or {}, facets.facet_exclude
        )
        if facets and facets.facet_exclude
        else {}
    )
    if not facet_exclude:
        return lambda _facet_key: filter_model

    # copied before filtering, because NestedPlatformUserFilter.filter replaces sub_id in place
    # TODO: when the deprecated `sub_id` filters are removed, drop this copy and this factory,
    # and use `filter_model.without_fields(paths)` directly in `_apply_filters`.
    original = filter_model.model_copy(deep=True)

    def get_filter_model(facet_key: str) -> CustomFilter[I]:
        if paths := facet_exclude.get(facet_key):
            return original.without_fields(paths)
        return filter_model

    return get_filter_model


def router_read_many[T: Schema, I: Identifiable](  # ruff:ignore[too-many-arguments]
    *,
    db: Session,
    db_model_class: type[I],
    authorized_project_id: uuid.UUID | None,
    with_search: Search[I] | None,
    with_in_brain_region: InBrainRegionQuery | None,
    facets: WithFacets | None,
    aliases: Aliases | None,
    apply_filter_query_operations: ApplyOperations[I] | None,
    apply_data_query_operations: ApplyOperations[I] | None,
    pagination_request: PaginationQuery,
    response_schema_class: SupportsModelValidate[T],
    name_to_facet_query_params: FacetQueryParamsMap | None,
    filter_model: CustomFilter[I],
    join_specs: JoinSpecMap | None = None,
    embedding: list[float] | None = None,
    check_authorized_project: bool = True,
    expand: ExpandPaths | None = None,
) -> ListResponse[T]:
    """Read multiple models from the database.

    Args:
        db: database session.
        db_model_class: database model class.
        authorized_project_id: project id for filtering the resources.
        with_search: search query (str).
        with_in_brain_region: enable family queries based on BrainRegion
        facets: facet query (bool).
        aliases: Aliases mapping for the filter query, or None.
        apply_filter_query_operations: optional callable to transform the filter query.
        apply_data_query_operations: optional callable to transform the data query.
        pagination_request: pagination.
        response_schema_class: Pydantic schema class for the returned data.
        name_to_facet_query_params: dict of FacetQueryParams for building the facets.
        filter_model: instance of CustomFilter for filtering and sorting data.
        join_specs: mapping of filter/facet names to JoinSpec. The keys should match both:
            - the nested filters attributes, to choose which joins should be applied for filtering.
            - the keys in `name_to_facet_query_params`, for retrieving the facets.
        embedding: optional list of floats representing an embedding vector for semantic search.
        check_authorized_project: Whether to constrain or not to authorized entities
        expand: optional expand values (see app.queries.expand).

    Returns:
        the list of model data, pagination, and facets as a Pydantic model.
    """
    filter_query = sa.select(db_model_class)

    if check_authorized_project and (
        id_model_class := get_authorized_project_id_declaring_class(db_model_class)
    ):
        filter_query = constrain_to_readable_entities_by_project(
            query=filter_query,
            project_id=authorized_project_id,
            db_model_class=id_model_class,
        )

    if issubclass(db_model_class, Entity) and db_model_class is not Entity:
        # Redundant with the joined-table inheritance, but it allows using the indexes on
        # entity that start with the type, instead of scanning the entities of all the types.
        # The types are rendered as literals: psycopg prepares the statements executed several
        # times, and PostgreSQL may then use a generic plan, estimated without knowing the types.
        filter_query = filter_query.where(
            Entity.type.in_(
                sa.bindparam(
                    None,
                    get_entity_types(db_model_class),
                    expanding=True,
                    literal_execute=True,
                )
            )
        )

    if apply_filter_query_operations:
        filter_query = apply_filter_query_operations(filter_query)

    # Save the base query before joins, to rebuild per-facet queries independently.
    base_query = filter_query
    description_vector = getattr(db_model_class, "description_vector", None)

    facet_filter_model = _facet_filter_model_factory(
        filter_model, facets=facets, name_to_facet_query_params=name_to_facet_query_params
    )

    def _apply_filters(q: sa.Select, *, facet_key: str | None = None) -> sa.Select:
        model = facet_filter_model(facet_key) if facet_key else filter_model
        if join_specs:
            q = filter_from_db(q, model, join_specs, facet_key=facet_key)
        q = model.filter(q, aliases=aliases)
        if with_search and description_vector:
            q = with_search(q, description_vector)
        if with_in_brain_region:
            q = with_in_brain_region(q, db_model_class)
        return q

    filter_query = _apply_filters(base_query)

    data = _retrieve_rows(
        db=db,
        db_model_class=db_model_class,
        aliases=aliases,
        apply_data_query_operations=apply_data_query_operations,
        pagination_request=pagination_request,
        filter_model=filter_model,
        embedding=embedding,
        expand=expand,
        expand_context=ExpandContext(
            check_authorized_project=check_authorized_project,
            project_id=authorized_project_id,
        ),
        response_schema_class=response_schema_class,
        filter_query=filter_query,
    )

    total_items = db.execute(
        filter_query.with_only_columns(
            sa.func.count(sa.func.distinct(db_model_class.id)).label("count")
        )
    ).scalar_one()

    facets_result = None
    if facets and name_to_facet_query_params:
        facets_result = facets(
            db,
            build_facet_query=lambda facet_key: _apply_filters(base_query, facet_key=facet_key),
            name_to_facet_query_params=name_to_facet_query_params,
            count_distinct_field=db_model_class.id,
        )
    return ListResponse[T](
        data=[response_schema_class.model_validate(row) for row in data],
        pagination=PaginationResponse(
            page=pagination_request.page,
            page_size=pagination_request.page_size,
            total_items=total_items,
        ),
        facets=facets_result,
    )


def router_update_one[T: Schema, I: Identifiable](
    *,
    id_: uuid.UUID,
    db: Session,
    db_model_class: type[I],
    user_context: UserContext,
    json_model: BaseModel,
    response_schema_class: SupportsModelValidate[T],
    apply_operations: ApplyOperations | None = None,
    check_authorized_project: bool,
    expand: ExpandPaths | None = None,
):
    nested_relationships = NESTED_RELATIONSHIPS_MAP.get(db_model_class, {})
    query = (
        sa.select(db_model_class).where(db_model_class.id == id_).with_for_update(of=db_model_class)
    )
    if check_authorized_project:
        id_model_class = get_authorized_project_id_declaring_class(db_model_class)

        if id_model_class is None:
            raise ApiError(
                message=f"No authorized_project_id found for {db_model_class} or upstream.",
                error_code=ApiErrorCode.GENERIC_ERROR,
                http_status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

        query = constrain_to_writable_entities(
            query=query,
            user_context=user_context,
            db_model_class=id_model_class,
        )
    if apply_operations:
        query = apply_operations(query)

    with (
        ensure_result(error_message=f"{db_model_class.__name__} not found"),
    ):
        db_model_instance = db.execute(query).unique().scalar_one()
    item_project_id = getattr(db_model_instance, "authorized_project_id", None)

    update_data = json_model.model_dump(exclude_unset=True, exclude=set(nested_relationships))
    db_model_instance = update_model(model=db_model_instance, data=update_data)

    if db.is_modified(db_model_instance):
        db_user = get_or_create_user(db, user_context.profile)
        db_model_instance.updated_by_id = db_user.id
        db_model_instance.update_date = sa.func.statement_timestamp()

    create_associations_to_entities(
        db=db,
        parent=db_model_instance,
        json_model=json_model,
        nested_relationships=nested_relationships,
        project_id=item_project_id,
        action="update",
    )

    with ensure_uniqueness(f"{db_model_class.__name__} breaks unique constraints"):
        db.flush()

    relationship_names = [v["relationship_name"] for v in nested_relationships.values()]
    # expandable fields are returned only if requested, also when set by the update
    unrequested_names = unrequested_loaded_attrs(db_model_instance, response_schema_class, expand)
    db.expire(
        db_model_instance,
        attribute_names=["update_date", "updated_by", *relationship_names, *unrequested_names],
    )
    # relationships joined through updated foreign keys would return the old values.
    # refresh loads them also when they cannot be lazy loaded (lazy="raise")
    if stale_names := relationships_of_columns(db_model_class, set(update_data)):
        db.refresh(db_model_instance, attribute_names=stale_names)

    if expand:
        # the expanded entities are filtered by the item's project, known only after the write check
        expand_context = ExpandContext(
            check_authorized_project=check_authorized_project,
            project_id=item_project_id,
        )
        db_model_instance = _read_again(
            db=db,
            db_model_class=db_model_class,
            id_=id_,
            apply_operations=apply_operations,
            response_schema_class=response_schema_class,
            expand=expand,
            expand_context=expand_context,
        )

    return response_schema_class.model_validate(db_model_instance)


def router_user_delete_one[T: Schema, I: Identifiable](
    *,
    id_: uuid.UUID,
    db: Session,
    db_model_class: type[I],
    user_context: UserContext,
) -> DeleteResponse:
    """Delete a model from the database.

    Args:
        id_: id of the entity to read.
        db: database session.
        db_model_class: database model class.
        user_context: the user context
    """
    obj = crud.get_identifiable_one(db=db, db_model_class=db_model_class, id_=id_)

    if not is_user_authorized_for_deletion(db, user_context, obj):
        raise ApiError(
            message="User is not authorized to access resource.",
            error_code=ApiErrorCode.ENTITY_FORBIDDEN,
            http_status_code=HTTPStatus.FORBIDDEN,
        )

    crud.delete_one(db=db, row=obj)

    return DeleteResponse(id=id_)


def router_admin_delete_one[T: Schema, I: Identifiable](
    *,
    id_: uuid.UUID,
    db: Session,
    db_model_class: type[I],
) -> DeleteResponse:
    """Delete a model from the database as admin.

    Args:
        id_: id of the entity to read.
        db: database session.
        db_model_class: database model class.
    """
    obj = crud.get_identifiable_one(db=db, db_model_class=db_model_class, id_=id_)
    crud.delete_one(db=db, row=obj)
    return DeleteResponse(id=id_)


def router_update_activity_one[T: BaseModel, I: Activity](
    *,
    id_: uuid.UUID,
    db: Session,
    db_model_class: type[I],
    user_context: UserContext,
    json_model: ActivityUpdate,
    response_schema_class: SupportsModelValidate[T],
    apply_operations: ApplyOperations | None = None,
    check_authorized_project: bool,
) -> T:
    nested_relationships = NESTED_RELATIONSHIPS_MAP[Activity]
    query = sa.select(db_model_class).where(db_model_class.id == id_)
    if check_authorized_project:
        id_model_class = get_authorized_project_id_declaring_class(db_model_class)

        if id_model_class is None:
            raise ApiError(
                message=f"No authorized_project_id found for {db_model_class} or upstream.",
                error_code=ApiErrorCode.GENERIC_ERROR,
                http_status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

        query = constrain_to_writable_entities(
            query=query,
            user_context=user_context,
            db_model_class=id_model_class,
        )
    if apply_operations:
        query = apply_operations(query)

    with ensure_result(error_message=f"{db_model_class.__name__} not found"):
        db_model_instance = db.execute(query).unique().scalar_one()

    update_data = json_model.model_dump(
        exclude_unset=True,
        exclude_none=True,
        exclude=set(nested_relationships),
        exclude_defaults=True,
    )

    for key, value in update_data.items():
        setattr(db_model_instance, key, value)

    if db.is_modified(db_model_instance):
        db_user = get_or_create_user(db, user_context.profile)
        db_model_instance.updated_by_id = db_user.id
        db_model_instance.update_date = sa.func.statement_timestamp()

    create_associations_to_entities(
        db=db,
        parent=db_model_instance,
        json_model=json_model,
        nested_relationships=nested_relationships,
        project_id=db_model_instance.authorized_project_id,
        action="update",
    )

    db.flush()
    relationship_names = [v["relationship_name"] for v in nested_relationships.values()]
    db.expire(db_model_instance, attribute_names=["update_date", "updated_by", *relationship_names])
    # relationships joined through updated foreign keys would return the old values.
    # refresh loads them also when they cannot be lazy loaded (lazy="raise")
    if stale_names := relationships_of_columns(db_model_class, set(update_data)):
        db.refresh(db_model_instance, attribute_names=stale_names)

    return response_schema_class.model_validate(db_model_instance)
