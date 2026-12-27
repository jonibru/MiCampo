"""El reparto de un total entre varios lotes según sus ha (RF-08, RN-13, RN-14). Lo usan el panel y el bot.

Las bolsas van enteras y la base redondea para arriba lo de cada labor (decisión del 17/12/2026): con la misma dosis en
todos los lotes se puede descontar una bolsa de más por lote. Por eso un total se reparte antes, en bolsas enteras.
"""
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

PASO_CANTIDAD = Decimal("0.001")                 # los decimales de una cantidad, de un importe y del peso por bolsa
PASO_IMPORTE = Decimal("0.01")                   # en la base
_PASO_KG_POR_BOLSA = Decimal("0.01")
_PASO_HA = Decimal("0.01")


def repartir(total: Decimal, ha: list[Decimal], paso: Decimal) -> list[Decimal]:
    """`total` (múltiplo de `paso`) en partes proporcionales a las ha, en múltiplos de `paso`, que suman exactamente el
    total: lo que sobra de redondear para abajo va a las partes que más perdieron (si empatan, a la primera)."""
    unidades = int(total / paso)
    pesos = [int(h.quantize(_PASO_HA, ROUND_HALF_UP) / _PASO_HA) for h in ha]
    suma = sum(pesos)
    partes = [unidades * p // suma for p in pesos]
    restos = sorted(range(len(partes)), key=lambda n: (-(unidades * pesos[n] % suma), n))
    for n in restos[:unidades - sum(partes)]:
        partes[n] += 1
    return [parte * paso for parte in partes]


def cuanto_por_bolsa(unidad: str, kg_por_bolsa: Decimal | None, semillas_por_bolsa: int | None) -> Decimal | None:
    """Cuánto entra en una bolsa, en la unidad en que se dijo. El peso va con los decimales con que lo guarda la base.
    None si falta el dato o no es una unidad de bolsas."""
    if unidad == "bolsa":
        return Decimal(1)
    if unidad == "kg" and kg_por_bolsa is not None:
        return Decimal(kg_por_bolsa).quantize(_PASO_KG_POR_BOLSA, ROUND_HALF_UP) or None
    return Decimal(semillas_por_bolsa) if unidad == "semilla" and semillas_por_bolsa else None


def repartir_bolsas(cantidad: Decimal, por_bolsa: Decimal, ha: list[Decimal]) -> list[Decimal] | None:
    """La cantidad de cada lote, en la unidad en que se dijo (`por_bolsa`: cuánto de eso entra en una bolsa). Suman lo
    dicho y descuentan las mismas bolsas que si fuera un solo lote. None si no alcanza para una bolsa por lote."""
    total = cantidad.quantize(PASO_CANTIDAD, ROUND_HALF_UP)
    bolsas = (total / por_bolsa).quantize(PASO_CANTIDAD, ROUND_HALF_UP).to_integral_value(ROUND_CEILING)
    enteras = repartir(bolsas, ha, Decimal(1))
    if min(enteras) <= 0:
        return None
    partes = [b * por_bolsa for b in enteras]
    partes[enteras.index(max(enteras))] += total - bolsas * por_bolsa     # la última bolsa puede no ir completa
    return partes if min(partes) > 0 else None
