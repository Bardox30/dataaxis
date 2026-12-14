"""
@date        2026-06-28
@area        strategy
@reason      Combinar señales de múltiples estrategias asignadas a un bot
@summary     StrategyAggregator — modos CONSENSUS, ANY, WEIGHTED según spec
@author      DataAxis
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class AggregatedSignal:
    action:    str            # "LONG" | "SHORT" | "YES" | "NO" | "NONE"
    score:     float          # score resultante
    signals:   list[dict]     # señales originales que contribuyeron
    reason:    str


class StrategyAggregator:
    """
    Combina una lista de señales normalizadas (dicts con direction + score)
    usando el modo de agregación configurado en el bot.
    """

    @staticmethod
    def consensus(signals: list[dict]) -> AggregatedSignal:
        """
        Actúa solo si TODAS las señales activas coinciden en dirección.
        Una señal con direction=NONE cuenta como discordante.
        """
        active = [s for s in signals if s.get("direction", "NONE") != "NONE"]
        if not active:
            return AggregatedSignal("NONE", 0.0, signals, "Sin señales activas")

        directions = {s["direction"] for s in active}
        if len(directions) == 1 and len(active) == len(signals):
            direction = directions.pop()
            avg_score = sum(s["score"] for s in active) / len(active)
            return AggregatedSignal(direction, round(avg_score, 1), signals, f"CONSENSUS {direction}")

        return AggregatedSignal("NONE", 0.0, signals, f"No hay consensus: {directions}")

    @staticmethod
    def any_signal(signals: list[dict]) -> AggregatedSignal:
        """
        Actúa si AL MENOS UNA señal da dirección distinta de NONE.
        Usa la señal con mayor score como referencia.
        """
        active = [s for s in signals if s.get("direction", "NONE") != "NONE"]
        if not active:
            return AggregatedSignal("NONE", 0.0, signals, "Ninguna señal activa")

        best = max(active, key=lambda s: s["score"])
        return AggregatedSignal(best["direction"], best["score"], signals, f"ANY → {best['strategy']}")

    @staticmethod
    def weighted(signals: list[dict], threshold: float = 65.0) -> AggregatedSignal:
        """
        Actúa si el score promedio de todas las señales supera el umbral.
        Las señales NONE contribuyen con score=0.
        """
        if not signals:
            return AggregatedSignal("NONE", 0.0, signals, "Sin señales")

        avg_score = sum(s.get("score", 0.0) for s in signals) / len(signals)
        avg_score = round(avg_score, 1)

        if avg_score < threshold:
            return AggregatedSignal("NONE", avg_score, signals, f"Score {avg_score} < umbral {threshold}")

        active = [s for s in signals if s.get("direction", "NONE") != "NONE"]
        if not active:
            return AggregatedSignal("NONE", avg_score, signals, "Score suficiente pero todas NONE")

        best = max(active, key=lambda s: s["score"])
        return AggregatedSignal(best["direction"], avg_score, signals, f"WEIGHTED score={avg_score}")

    @classmethod
    def aggregate(
        cls,
        signals:   list[dict],
        mode:      str,
        threshold: float = 65.0,
    ) -> AggregatedSignal:
        """Punto de entrada unificado. mode: 'CONSENSUS' | 'ANY' | 'WEIGHTED'."""
        if mode == "CONSENSUS":
            return cls.consensus(signals)
        if mode == "ANY":
            return cls.any_signal(signals)
        if mode == "WEIGHTED":
            return cls.weighted(signals, threshold)
        raise ValueError(f"Modo desconocido: '{mode}'. Usar CONSENSUS | ANY | WEIGHTED")
