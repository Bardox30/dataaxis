"""add_api_passphrase

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on:    Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "connector_accounts",
        sa.Column("api_passphrase_enc", sa.Text, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("connector_accounts", "api_passphrase_enc")
