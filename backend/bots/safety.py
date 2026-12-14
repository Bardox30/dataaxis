"""
@date        2026-06-29
@area        bot
@reason      Prevenir pérdidas descontroladas y sobreoperación antes de colocar cada orden
@summary     SafetyGuard — chequea max_ops_per_hour y max_daily_loss contra la BD
@author      DataAxis
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.bot import Bot
from ..models.trade import Trade


class SafetyGuard:
    @staticmethod
    async def check(bot: Bot, db: AsyncSession) -> tuple[bool, str]:
        """
        Retorna (puede_operar, motivo).
        Se llama dentro del tick, con la misma sesión de BD.
        """
        now = datetime.now(timezone.utc)

        # ── max_ops_per_hour ──────────────────────────────────────────────────
        if bot.max_ops_per_hour is not None:
            one_hour_ago = now - timedelta(hours=1)
            count = await db.scalar(
                select(func.count()).select_from(Trade).where(
                    Trade.bot_id == bot.id,
                    Trade.executed_at >= one_hour_ago,
                )
            )
            if count >= bot.max_ops_per_hour:
                return False, (
                    f"Límite de {bot.max_ops_per_hour} ops/hora alcanzado "
                    f"({count} en la última hora)"
                )

        # ── max_daily_loss ────────────────────────────────────────────────────
        # Modelo simplificado: capital_desplegado = suma de BUY*qty en REAL hoy.
        # Si supera max_daily_loss, asumimos pérdida total potencial.
        if bot.max_daily_loss is not None:
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            rows = (await db.execute(
                select(Trade.side, Trade.price, Trade.quantity).where(
                    Trade.bot_id == bot.id,
                    Trade.mode == "REAL",
                    Trade.executed_at >= today_start,
                )
            )).all()

            deployed = sum(r.price * r.quantity for r in rows if r.side == "BUY")
            recovered = sum(r.price * r.quantity for r in rows if r.side == "SELL")
            net_exposure = deployed - recovered

            if net_exposure >= bot.max_daily_loss:
                return False, (
                    f"Límite de pérdida diaria alcanzado: "
                    f"exposición neta {net_exposure:.2f} ≥ {bot.max_daily_loss}"
                )

        return True, "OK"
