"""El reparto de un total en bolsas entre varios lotes (RF-08, RN-13, RN-14; decisión del 17/12/2026).

Las bolsas van enteras y la base redondea para arriba lo de cada labor: con la misma dosis en todos los lotes se puede
descontar una bolsa de más por lote. Por eso un total se reparte antes, en bolsas enteras según las ha.
"""
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

_PASO_CANTIDAD = Decimal("0.001")                # los decimales de una cantidad en la base


def repartir_enteros(total: int, ha: list[Decimal]) -> list[int]:
    """`total` en partes enteras proporcionales a las ha, que suman exactamente el total: lo que sobra de redondear para
    abajo va a las partes que más perdieron (si empatan, a la primera)."""
    pesos = [int(h.quantize(Decimal("0.01"), ROUND_HALF_UP) * 100) for h in ha]
    suma = sum(pesos)
    partes = [total * p // suma for p in pesos]
    restos = sorted(range(len(partes)), key=lambda n: (-(total * pesos[n] % suma), n))
    for n in restos[:total - sum(partes)]:
        partes[n] += 1
    return partes


def repartir_bolsas(cantidad: Decimal, por_bolsa: Decimal, ha: list[Decimal]) -> list[Decimal] | None:
    """La cantidad de cada lote, en la unidad en que se dijo (`por_bolsa`: cuánto de eso entra en una bolsa). Suman lo
    dicho y descuentan las mismas bolsas que si fuera un solo lote. None si no alcanza para una bolsa por lote."""
    total = cantidad.quantize(_PASO_CANTIDAD, ROUND_HALF_UP)
    bolsas = int((total / por_bolsa).quantize(_PASO_CANTIDAD, ROUND_HALF_UP).to_integral_value(ROUND_CEILING))
    enteras = repartir_enteros(bolsas, ha)
    if min(enteras) <= 0:
        return None
    partes = [b * por_bolsa for b in enteras]
    partes[enteras.index(max(enteras))] += total - bolsas * por_bolsa     # la última bolsa puede no ir completa
    return partes if min(partes) > 0 else None
