"""Restore the primary keys of usage and generation

Revision ID: 8e04365cb3eb
Revises: 4fb4e00af33d
Create Date: 2026-12-14 14:09:18.340141

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8e04365cb3eb"
down_revision: Union[str, None] = "4fb4e00af33d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The primary keys were dropped with the old columns in 51f50b48bf7d, when the columns were
    # renamed. Autogenerate doesn't compare primary keys, so this migration is written manually.
    op.create_primary_key("pk_usage", "usage", ["usage_entity_id", "usage_activity_id"])
    op.create_primary_key(
        "pk_generation", "generation", ["generation_entity_id", "generation_activity_id"]
    )


def downgrade() -> None:
    op.drop_constraint("pk_generation", "generation", type_="primary")
    op.drop_constraint("pk_usage", "usage", type_="primary")
