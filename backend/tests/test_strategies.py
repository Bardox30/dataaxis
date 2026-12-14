"""
@date        2026-06-28
@area        tests
@reason      Verificar StrategyLoader, StrategyRunner y StrategyAggregator
@author      DataAxis
"""
import pytest

from backend.strategies.engine.aggregator import StrategyAggregator
from backend.strategies.engine.loader import StrategyLoader, StrategyValidationError


# ── StrategyAggregator ────────────────────────────────────────────────────────

LONG_HIGH  = {"strategy": "A", "direction": "LONG",  "score": 80.0, "reason": "ok"}
LONG_LOW   = {"strategy": "B", "direction": "LONG",  "score": 60.0, "reason": "ok"}
SHORT_SIG  = {"strategy": "C", "direction": "SHORT", "score": 70.0, "reason": "ok"}
NONE_SIG   = {"strategy": "D", "direction": "NONE",  "score": 0.0,  "reason": "no signal"}


def test_consensus_all_long():
    result = StrategyAggregator.consensus([LONG_HIGH, LONG_LOW])
    assert result.action == "LONG"
    assert result.score  == 70.0


def test_consensus_mixed():
    result = StrategyAggregator.consensus([LONG_HIGH, SHORT_SIG])
    assert result.action == "NONE"


def test_consensus_with_none():
    result = StrategyAggregator.consensus([LONG_HIGH, LONG_LOW, NONE_SIG])
    assert result.action == "NONE"   # NONE cuenta como discordante


def test_any_picks_highest_score():
    result = StrategyAggregator.any_signal([LONG_HIGH, SHORT_SIG, NONE_SIG])
    assert result.action == "LONG"
    assert result.score  == 80.0


def test_any_all_none():
    result = StrategyAggregator.any_signal([NONE_SIG])
    assert result.action == "NONE"


def test_weighted_above_threshold():
    # scores: 80 + 60 + 70 = 210 / 3 = 70.0 > 65
    result = StrategyAggregator.weighted([LONG_HIGH, LONG_LOW, SHORT_SIG], threshold=65.0)
    assert result.action != "NONE"
    assert result.score  == 70.0


def test_weighted_below_threshold():
    # scores: 80 + 0 + 0 = 80 / 3 = 26.7 < 65
    result = StrategyAggregator.weighted([LONG_HIGH, NONE_SIG, NONE_SIG], threshold=65.0)
    assert result.action == "NONE"


def test_aggregate_dispatch():
    result = StrategyAggregator.aggregate([LONG_HIGH, LONG_LOW], "CONSENSUS")
    assert result.action == "LONG"


def test_aggregate_invalid_mode():
    with pytest.raises(ValueError, match="INVALID"):
        StrategyAggregator.aggregate([], "INVALID")


# ── StrategyLoader — security check ──────────────────────────────────────────

@pytest.fixture
def loader(tmp_path):
    return StrategyLoader(upload_dir=str(tmp_path), sandbox_timeout=5)


def test_loader_rejects_subprocess(loader):
    source = "import subprocess\nsubprocess.run(['ls'])"
    violations = loader._security_check(source)
    assert any("subprocess" in v for v in violations)


def test_loader_rejects_eval(loader):
    source = "eval('print(1)')"
    violations = loader._security_check(source)
    assert any("eval" in v for v in violations)


def test_loader_accepts_clean_source(loader):
    source = "import aiohttp\nasync def get_signal(s): return None"
    violations = loader._security_check(source)
    assert violations == []


@pytest.mark.asyncio
async def test_loader_rejects_missing_entry(loader, tmp_path):
    content = b"x = 1\n"
    with pytest.raises(StrategyValidationError, match="get_signal"):
        await loader.load("no_entry.py", content, "user_1")
