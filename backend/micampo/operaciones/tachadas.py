"""Qué va en cada tachada: las cuentas de la orden del plaguero (mejoras de diciembre, punto B).

Una tachada es un tanque lleno. Rinde tanque ÷ caldo hectáreas; las llenas son las que entran enteras y la última lleva
lo que queda. De cada producto va dosis × ha de la tachada, y el agua es el caldo menos los productos líquidos (los que
van en kilos no descuentan). Se calcula con fracciones exactas y se redondea recién al final.

El panel hace la misma cuenta mientras se escribe (frontend/src/util/tachadas.ts): los dos se prueban con los mismos
casos (tests/unit/casos_tachadas.json).
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from micampo.operaciones import ErrorValidacion
from micampo.operaciones.comun import numero_legible

_CC = Decimal("0.001")                           # los productos, al cc o al gramo
_AGUA = Decimal("0.1")
_HA = Decimal("0.01")


@dataclass(frozen=True)
class Fila:
    """Cuánto va de algo. None: esa clase de tachada no existe en esta orden."""
    llena: Decimal | None
    ultima: Decimal | None
    total: Decimal


@dataclass(frozen=True)
class Tachadas:
    llenas: int
    ha_llena: Decimal | None                     # None si no hay ninguna llena
    ha_ultima: Decimal | None                    # None si las llenas alcanzan justo
    productos: list[Fila]                        # en el orden en que se dieron
    agua: Fila
    agua_ha: Decimal

    @property
    def cantidad(self) -> int:
        return self.llenas + (self.ha_ultima is not None)


def _redondo(valor: Fraction, paso: Decimal) -> Decimal:
    """A medio paso, para arriba, sin pasar por coma flotante."""
    pasos = valor / Fraction(paso)
    return Decimal(int(pasos + Fraction(1, 2))) * paso


def calcular(ha: Decimal, tanque_l: Decimal, caldo_l_ha: Decimal,
             productos: list[tuple[str, Decimal]]) -> Tachadas:
    """productos: (unidad, dosis por ha), en litros ('l') o kilos ('kg'). Rechaza los que no entran en el caldo."""
    liquidos = sum((dosis for unidad, dosis in productos if unidad == "l"), Decimal(0))
    if liquidos > caldo_l_ha:
        raise ErrorValidacion(f"Los productos suman {numero_legible(liquidos, 3)} litros por ha y el caldo es de "
                              f"{numero_legible(caldo_l_ha)}. Revisá las dosis o el caldo.", "caldo", codigo="caldo_chico")
    por_tachada = Fraction(tanque_l) / Fraction(caldo_l_ha)
    llenas = int(Fraction(ha) / por_tachada)
    resto = Fraction(ha) - llenas * por_tachada
    hay_ultima = _redondo(resto, _HA) > 0 or llenas == 0     # un resto que se lee como 0 ha no es otra tachada

    def fila(dosis: Decimal, paso: Decimal) -> Fila:
        d = Fraction(dosis)
        return Fila(_redondo(d * por_tachada, paso) if llenas else None,
                    _redondo(d * resto, paso) if hay_ultima else None, _redondo(d * Fraction(ha), paso))

    agua = caldo_l_ha - liquidos
    return Tachadas(llenas, _redondo(por_tachada, _HA) if llenas else None,
                    _redondo(resto, _HA) if hay_ultima else None,
                    [fila(dosis, _CC) for _, dosis in productos], fila(agua, _AGUA), _redondo(Fraction(agua), _AGUA))


def _cuantas(n: int, ha: Decimal) -> str:
    return f"{n} tachada{'' if n == 1 else 's'} de {numero_legible(ha)} ha"


def resumen(t: Tachadas) -> str:
    """"2 tachadas de 30 ha y 1 de 20 ha"."""
    if t.ha_ultima is None:
        return _cuantas(t.llenas, t.ha_llena)
    if not t.llenas:
        return _cuantas(1, t.ha_ultima)
    return f"{_cuantas(t.llenas, t.ha_llena)} y 1 de {numero_legible(t.ha_ultima)} ha"


def titulos(t: Tachadas) -> tuple[str | None, str | None]:
    """Los títulos de las columnas del PDF: qué número de tachada es cada una."""
    llenas = {0: None, 1: "Tachada 1", 2: "Tachadas 1 y 2 (cada una)"}.get(
        t.llenas, f"Tachadas 1 a {t.llenas} (cada una)")
    return llenas, None if t.ha_ultima is None else f"Tachada {t.llenas + 1}"
