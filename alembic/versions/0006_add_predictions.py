"""add_predictions

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on:    Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column("id",          postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id",     postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset",       sa.String(10),  nullable=False),
        sa.Column("round_slug",  sa.String(200), nullable=False),
        sa.Column("question",    sa.Text,        nullable=False),
        sa.Column("direction",   sa.String(4),   nullable=False),
        sa.Column("amount_usd",  sa.Float,       nullable=False),
        sa.Column("entry_price", sa.Float,       nullable=False),
        sa.Column("resolved",    sa.Boolean,     nullable=False, server_default=sa.false()),
        sa.Column("winner",      sa.String(4),   nullable=True),
        sa.Column("profit_usd",  sa.Float,       nullable=True),
        sa.Column("created_at",  sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_predictions_user_id", "predictions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_predictions_user_id", table_name="predictions")
    op.drop_table("predictions")
