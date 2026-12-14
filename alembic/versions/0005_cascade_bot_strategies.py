"""cascade_bot_strategies

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-05
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on:    Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("bot_strategies_bot_id_fkey", "bot_strategies", type_="foreignkey")
    op.create_foreign_key(
        "bot_strategies_bot_id_fkey", "bot_strategies", "bots",
        ["bot_id"], ["id"], ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("bot_strategies_bot_id_fkey", "bot_strategies", type_="foreignkey")
    op.create_foreign_key(
        "bot_strategies_bot_id_fkey", "bot_strategies", "bots", ["bot_id"], ["id"],
    )
