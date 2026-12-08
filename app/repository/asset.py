"""Asset repository module."""

import uuid

import sqlalchemy as sa

from app.db.model import Asset, Entity
from app.db.types import AssetLabel, AssetStatus, EntityType
from app.repository.base import BaseRepository
from app.schemas.asset import AssetCreate


class AssetRepository(BaseRepository):
    """AssetRepository."""

    def get_entity_asset(
        self,
        entity_type: EntityType,
        entity_id: uuid.UUID,
        asset_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Asset:
        """Return a single asset, or raise an error.

        Args:
            entity_type: The type of the entity that owns the asset.
            entity_id: The entity that owns the asset.
            asset_id: The asset to return.
            for_update: Lock the asset row, not the entity row, until the transaction ends.
        """
        query = (
            sa.select(Asset)
            .join(Entity, Entity.id == Asset.entity_id)
            .where(
                Asset.entity_id == entity_id,
                Asset.id == asset_id,
                Entity.type == entity_type.name,
            )
        )
        if for_update:
            query = query.with_for_update(of=Asset)
        return self.db.execute(query).scalar_one()

    def create_entity_asset(
        self, entity_id: uuid.UUID, asset: AssetCreate, status: AssetStatus = AssetStatus.CREATED
    ) -> Asset:
        """Create an asset associated with the given entity."""
        sha256_digest = bytes.fromhex(asset.sha256_digest) if asset.sha256_digest else None
        db_asset = Asset(
            status=status,
            entity_id=entity_id,
            path=asset.path,
            full_path=asset.full_path,
            is_directory=asset.is_directory,
            content_type=asset.content_type,
            size=asset.size,
            sha256_digest=sha256_digest,
            meta=asset.meta,
            label=asset.label,
            parent_id=asset.parent_id,
            storage_type=asset.storage_type,
            created_by_id=asset.created_by_id,
            updated_by_id=asset.updated_by_id,
        )
        self.db.add(db_asset)
        self.db.flush()
        return db_asset

    def has_entity_asset_with_label(self, entity_id: uuid.UUID, label: AssetLabel) -> bool:
        """Return whether the entity has an asset with the given label."""
        query = sa.select(sa.exists().where(Asset.entity_id == entity_id, Asset.label == label))
        return bool(self.db.execute(query).scalar())

    def delete_entity_asset(
        self,
        entity_type: EntityType,
        entity_id: uuid.UUID,
        asset_id: uuid.UUID,
    ) -> Asset:
        """Delete an entity asset."""
        query = sa.select(Asset).where(
            Asset.entity_id == entity_id,
            Asset.id == asset_id,
            Entity.type == entity_type.name,
            Entity.id == Asset.entity_id,
        )
        asset = self.db.execute(query).scalar_one()
        self.db.delete(asset)
        self.db.flush()
        return asset
