"""
@date        2026-07-05
@area        tests
@reason      Cobertura de backend/analytics/predictions.py — payout de predicciones simuladas
@author      DataAxis
"""
from backend.analytics.predictions import compute_profit


def test_compute_profit_correct_direction_wins_shares_minus_stake():
    # entry_price 0.5 -> shares = 100/0.5 = 200 -> profit = 200 - 100 = 100
    assert compute_profit("UP", 0.5, 100.0, "UP") == 100.0


def test_compute_profit_wrong_direction_loses_full_stake():
    assert compute_profit("UP", 0.5, 100.0, "DOWN") == -100.0


def test_compute_profit_high_entry_price_smaller_gain():
    # entry_price 0.9 -> shares = 100/0.9 = 111.11 -> profit = 11.11
    assert compute_profit("DOWN", 0.9, 100.0, "DOWN") == 11.1111


def test_compute_profit_low_entry_price_bigger_gain():
    # entry_price 0.1 (long-shot correcto) -> shares = 100/0.1 = 1000 -> profit = 900
    assert compute_profit("UP", 0.1, 100.0, "UP") == 900.0
