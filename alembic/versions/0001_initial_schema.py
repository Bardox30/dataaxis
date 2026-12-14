"""initial_schema

Revision ID: 0001
Revises:
Create Date: 2026-06-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on:    Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── connector_accounts ────────────────────────────────────────────────────
    op.create_table(
        "connector_accounts",
        sa.Column("id",             postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id",        postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("platform",       sa.String(50),  nullable=False),
        sa.Column("account_label",  sa.String(200), nullable=False),
        sa.Column("account_id",     sa.String(200), nullable=False),
        sa.Column("api_key_enc",    sa.Text,        nullable=False),
        sa.Column("api_secret_enc", sa.Text,        nullable=False),
        sa.Column("is_active",      sa.Boolean,     nullable=False, server_default=sa.true()),
        sa.Column("status",         sa.String(20),  nullable=False, server_default="disconnected"),
        sa.Column("error_msg",      sa.Text,        nullable=True),
        sa.Column("created_at",     sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",     sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_connector_accounts_user_id", "connector_accounts", ["user_id"])

    # ── strategy_registry ────────────────────────────────────────────────────
    op.create_table(
        "strategy_registry",
        sa.Column("id",             postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id",        postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name",           sa.String(200), nullable=False),
        sa.Column("filename",       sa.String(200), nullable=False),
        sa.Column("filepath",       sa.Text,        nullable=False),
        sa.Column("entry_function", sa.String(20),  nullable=False),
        sa.Column("direction_type", sa.String(20),  nullable=False),
        sa.Column("markets",        postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("has_score",      sa.Boolean,     nullable=False, server_default=sa.false()),
        sa.Column("version",        sa.Integer,     nullable=False, server_default="1"),
        sa.Column("parent_id",      postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active",      sa.Boolean,     nullable=False, server_default=sa.true()),
        sa.Column("uploaded_at",    sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_strategy_registry_user_id", "strategy_registry", ["user_id"])

    # ── bots ─────────────────────────────────────────────────────────────────
    op.create_table(
        "bots",
        sa.Column("id",                   postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id",              postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name",                 sa.String(200), nullable=False),
        sa.Column("platform",             sa.String(50),  nullable=False),
        sa.Column("symbol",               sa.String(50),  nullable=False),
        sa.Column("mode",                 sa.String(20),  nullable=False),
        sa.Column("aggregation_mode",     sa.String(20),  nullable=False),
        sa.Column("weighted_threshold",   sa.Float,   nullable=False, server_default="65.0"),
        sa.Column("max_daily_loss",       sa.Float,   nullable=True),
        sa.Column("max_ops_per_hour",     sa.Integer, nullable=True),
        sa.Column("connector_account_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("connector_accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tick_interval_sec",    sa.Integer, nullable=False, server_default="60"),
        sa.Column("quantity",             sa.Float,   nullable=False, server_default="0.001"),
        sa.Column("status",               sa.String(20), nullable=False, server_default="stopped"),
        sa.Column("error_msg",            sa.Text,    nullable=True),
        sa.Column("created_at",           sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_bots_user_id", "bots", ["user_id"])

    # ── bot_strategies ───────────────────────────────────────────────────────
    op.create_table(
        "bot_strategies",
        sa.Column("bot_id",      postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("bots.id"),             primary_key=True),
        sa.Column("strategy_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("strategy_registry.id"), primary_key=True),
        sa.Column("is_active",   sa.Boolean, nullable=False, server_default=sa.true()),
    )

    # ── trades ───────────────────────────────────────────────────────────────
    op.create_table(
        "trades",
        sa.Column("id",           postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("bot_id",       postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("bots.id"), nullable=False),
        sa.Column("symbol",       sa.String(50),  nullable=False),
        sa.Column("side",         sa.String(10),  nullable=False),
        sa.Column("quantity",     sa.Float,       nullable=False),
        sa.Column("price",        sa.Float,       nullable=False),
        sa.Column("order_id",     sa.String(100), nullable=False),
        sa.Column("order_type",   sa.String(20),  nullable=False),
        sa.Column("mode",         sa.String(20),  nullable=False),
        sa.Column("signals_json", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("executed_at",  sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_trades_bot_id", "trades", ["bot_id"])

    # ── backtest_runs ────────────────────────────────────────────────────────
    op.create_table(
        "backtest_runs",
        sa.Column("id",              postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("strategy_id",     postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("strategy_registry.id"), nullable=False),
        sa.Column("symbol",          sa.String(50),  nullable=False),
        sa.Column("interval",        sa.String(10),  nullable=False),
        sa.Column("from_ts",         sa.BigInteger,  nullable=False),
        sa.Column("to_ts",           sa.BigInteger,  nullable=False),
        sa.Column("initial_capital", sa.Float,       nullable=False),
        sa.Column("quantity",        sa.Float,       nullable=False),
        sa.Column("candles_used",    sa.Integer,     nullable=False, server_default="0"),
        sa.Column("total_trades",    sa.Integer,     nullable=False, server_default="0"),
        sa.Column("winning_trades",  sa.Integer,     nullable=False, server_default="0"),
        sa.Column("losing_trades",   sa.Integer,     nullable=False, server_default="0"),
        sa.Column("win_rate",        sa.Float,       nullable=False, server_default="0"),
        sa.Column("loss_rate",       sa.Float,       nullable=False, server_default="0"),
        sa.Column("total_return",    sa.Float,       nullable=False, server_default="0"),
        sa.Column("profit_factor",   sa.Float,       nullable=False, server_default="0"),
        sa.Column("max_drawdown",    sa.Float,       nullable=False, server_default="0"),
        sa.Column("sharpe_ratio",    sa.Float,       nullable=False, server_default="0"),
        sa.Column("avg_trade_pnl",   sa.Float,       nullable=False, server_default="0"),
        sa.Column("trades_json",  postgresql.JSON(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("equity_curve", postgresql.JSON(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("ran_at",       sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_backtest_runs_strategy_id", "backtest_runs", ["strategy_id"])


def downgrade() -> None:
    op.drop_table("backtest_runs")
    op.drop_table("trades")
    op.drop_table("bot_strategies")
    op.drop_table("bots")
    op.drop_table("strategy_registry")
    op.drop_table("connector_accounts")
