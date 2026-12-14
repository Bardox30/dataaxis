"""
@date        2026-07-05
@area        analytics
@reason      Predicciones simuladas de Joel sobre rondas Up/Down — sin apostar real,
             usando las cuotas (probabilidades) reales del mercado al momento de predecir
@summary     compute_profit: shares = monto/precio_entrada; si acierta, cada share vale $1
@author      DataAxis
"""


def compute_profit(direction: str, entry_price: float, amount_usd: float, winner: str) -> float:
    """
    Ganancia/pérdida de una predicción ya resuelta, simulando comprar shares al precio
    de mercado vigente cuando Joel predijo (no un pago 1:1 arbitrario).

    Si acierta: shares = amount_usd / entry_price (cada share paga $1 al resolver) →
    profit = shares - amount_usd (positivo si entry_price < 1, como corresponde).
    Si falla: pierde todo el monto apostado.
    """
    if direction == winner:
        shares = amount_usd / entry_price
        return round(shares - amount_usd, 4)
    return -amount_usd
