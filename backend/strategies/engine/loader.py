"""
@date        2026-06-28
@area        strategy
@reason      Validar y registrar de forma segura archivos .py subidos por el usuario
@summary     StrategyLoader: AST security check → import dinámico → dry-run en sandbox → StrategyMeta
@author      DataAxis
"""
import ast
import asyncio
import importlib.util
import os
from dataclasses import dataclass, field


class StrategyValidationError(Exception):
    pass


@dataclass
class StrategyMeta:
    name:           str
    filename:       str
    filepath:       str
    entry_function: str           # "get_signal" | "get_signals"
    direction_type: str           # "LONG_SHORT" | "YES_NO"
    markets:        list[str]
    has_score:      bool


_PROHIBITED_IMPORTS = {"subprocess", "socket"}
_PROHIBITED_CALLS   = {"eval", "exec", "__import__"}


class StrategyLoader:
    def __init__(self, upload_dir: str, sandbox_timeout: int = 10):
        self.upload_dir      = upload_dir
        self.sandbox_timeout = sandbox_timeout

    # ── Seguridad ─────────────────────────────────────────────────────────────

    def _security_check(self, source: str) -> list[str]:
        violations = []
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            return [f"SyntaxError en línea {exc.lineno}: {exc.msg}"]

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in _PROHIBITED_IMPORTS:
                        violations.append(f"Import prohibido '{alias.name}' (línea {node.lineno})")

            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root in _PROHIBITED_IMPORTS:
                    violations.append(f"Import prohibido '{node.module}' (línea {node.lineno})")

            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    if node.func.id in _PROHIBITED_CALLS:
                        violations.append(f"Llamada prohibida '{node.func.id}()' (línea {node.lineno})")
                elif isinstance(node.func, ast.Attribute):
                    parent = getattr(node.func.value, "id", "")
                    if parent == "os" and node.func.attr == "system":
                        violations.append(f"Llamada prohibida 'os.system()' (línea {node.lineno})")

        return violations

    # ── Detección de función de entrada ───────────────────────────────────────

    def _detect_entry(self, module) -> tuple[str, str]:
        if hasattr(module, "get_signals"):
            return "get_signals", "YES_NO"
        if hasattr(module, "get_signal"):
            return "get_signal", "LONG_SHORT"
        raise StrategyValidationError(
            "La estrategia debe definir 'get_signal(session)' o 'get_signals(session)'"
        )

    # ── Detección de campo score ──────────────────────────────────────────────

    def _has_score(self, source: str) -> bool:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "score":
                return True
        return False

    # ── Dry-run en sandbox ────────────────────────────────────────────────────

    async def _dry_run(self, module, entry_fn: str) -> None:
        from ..sandbox.runner import SandboxSession

        mock_session = SandboxSession()

        async def _execute():
            fn = getattr(module, entry_fn)
            result = await fn(mock_session)
            signals = [result] if entry_fn == "get_signal" else (result or [])
            signals = [s for s in signals if s is not None]

            for sig in signals:
                if not hasattr(sig, "direction"):
                    raise StrategyValidationError("Signal no tiene campo 'direction'")
                if not hasattr(sig, "strategy"):
                    raise StrategyValidationError("Signal no tiene campo 'strategy'")
                if not hasattr(sig, "reason"):
                    raise StrategyValidationError("Signal no tiene campo 'reason'")

        await asyncio.wait_for(_execute(), timeout=self.sandbox_timeout)

    # ── Punto de entrada principal ────────────────────────────────────────────

    async def load(self, filename: str, content: bytes, user_id: str) -> StrategyMeta:
        source = content.decode("utf-8")

        violations = self._security_check(source)
        if violations:
            raise StrategyValidationError("Violaciones de seguridad:\n" + "\n".join(violations))

        user_dir = os.path.join(self.upload_dir, user_id)
        os.makedirs(user_dir, exist_ok=True)
        filepath = os.path.join(user_dir, filename)

        with open(filepath, "wb") as fh:
            fh.write(content)

        spec   = importlib.util.spec_from_file_location(filename.removesuffix(".py"), filepath)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            os.remove(filepath)
            raise StrategyValidationError(f"Error al importar: {exc}")

        try:
            entry_fn, direction_type = self._detect_entry(module)
        except StrategyValidationError:
            os.remove(filepath)
            raise

        try:
            await self._dry_run(module, entry_fn)
        except asyncio.TimeoutError:
            os.remove(filepath)
            raise StrategyValidationError(f"Dry-run superó el tiempo límite ({self.sandbox_timeout}s)")
        except StrategyValidationError:
            os.remove(filepath)
            raise
        except Exception as exc:
            os.remove(filepath)
            raise StrategyValidationError(f"Dry-run falló: {exc}")

        markets = ["binance"] if direction_type == "LONG_SHORT" else ["polymarket"]

        return StrategyMeta(
            name           = filename.removesuffix(".py"),
            filename       = filename,
            filepath       = filepath,
            entry_function = entry_fn,
            direction_type = direction_type,
            markets        = markets,
            has_score      = self._has_score(source),
        )
