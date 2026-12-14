"""
@date        2026-06-28
@area        strategy
@reason      Ejecutar cualquier estrategia registrada de forma uniforme
@summary     StrategyRunner: carga el módulo por filepath y normaliza score si la estrategia no lo provee
@author      DataAxis
"""
import importlib.util
from dataclasses import asdict
from typing import Any


class StrategyRunner:
    """
    Interfaz uniforme para ejecutar estrategias, independientemente de si usan
    get_signal o get_signals, y de si incluyen campo score o no.
    """

    @staticmethod
    async def run(
        filepath:       str,
        entry_function: str,
        session:        Any,             # aiohttp.ClientSession real o mock
    ) -> list[dict]:
        """
        Retorna lista de señales como dicts normalizados.
        Si la señal no tiene score, se asigna 75.0 (señal activa) o 0.0 (NONE).
        """
        spec   = importlib.util.spec_from_file_location("_strategy_run", filepath)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        fn = getattr(module, entry_function)
        raw = await fn(session)

        if entry_function == "get_signal":
            signals = [raw] if raw is not None else []
        else:
            signals = raw or []

        result = []
        for sig in signals:
            sig_dict = asdict(sig) if hasattr(sig, "__dataclass_fields__") else vars(sig)
            if "score" not in sig_dict:
                sig_dict["score"] = 75.0 if sig_dict.get("direction", "NONE") != "NONE" else 0.0
            result.append(sig_dict)

        return result
