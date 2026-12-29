"""¿Cuánto me deja?: las cuentas de la calculadora de margen (mejoras de diciembre, punto 2).

De cada kilo queda el neto: el precio menos el flete y la comisión. Con campo propio o alquilado en kilos, el margen por ha
es (rinde − kilos del alquiler) × neto − gastos − cosecha; alquilado en porcentaje, rinde × (1 − %) × neto − gastos −
cosecha. Se calcula con fracciones exactas y se redondea recién al final. Es una estimación: no cambia costos ni stock.

El panel hace la misma cuenta mientras se escribe (frontend/src/util/margen.ts): los dos se prueban con los mismos casos
(tests/unit/casos_margen.json).
"""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

CAMPOS = ("propio", "alquilado_kg", "alquilado_pct")


@dataclass(frozen=True)
class Partes:
    """Cómo se llega al margen de un lote, en US$: lo que entra menos cada costo."""
    entra: Decimal
    flete: Decimal
    alquiler: Decimal
    gastos: Decimal
    cosecha: Decimal
    queda: Decimal


@dataclass(frozen=True)
class Cuenta:
    precio_t: Decimal
    flete_t: Decimal                             # flete y comisión
    gastos_ha: Decimal                           # lo gastado más lo que falta, o todo a mano
    cosecha_ha: Decimal
    campo: str                                   # uno de CAMPOS
    alquiler: Decimal | None = None              # kg por ha o %, según el campo

    def por_ha(self, rinde: Decimal) -> Decimal:
        return _centavos(self._margen(rinde))

    def del_lote(self, rinde: Decimal, ha: Decimal) -> Decimal:
        return _centavos(self._margen(rinde) * Fraction(ha))

    def partes(self, rinde: Decimal, ha: Decimal) -> Partes:
        """La misma cuenta que del_lote, abierta. El alquiler en kilos vale lo que queda de ellos después del flete."""
        r, ha = Fraction(rinde), Fraction(ha)
        neto = (Fraction(self.precio_t) - Fraction(self.flete_t)) / 1000
        alquiler = (self._kilos_alquiler() * neto if self.campo == "alquilado_kg" else
                    r * neto * Fraction(self.alquiler) / 100 if self.campo == "alquilado_pct" else Fraction(0))
        return Partes(*(_centavos(x * ha) for x in (r * Fraction(self.precio_t) / 1000, r * Fraction(self.flete_t) / 1000,
                                                    alquiler, Fraction(self.gastos_ha), Fraction(self.cosecha_ha),
                                                    self._margen(rinde))))

    def para_no_perder(self) -> Decimal | None:
        """El rinde que deja el margen en cero, en kilos enteros para arriba. None si no hay rinde que alcance."""
        mio = self._queda_por_kg()
        if mio <= 0:
            return None
        return _para_arriba((self._costos() + self._kilos_alquiler() * mio) / mio)

    def _margen(self, rinde: Decimal) -> Fraction:
        return (Fraction(rinde) - self._kilos_alquiler()) * self._queda_por_kg() - self._costos()

    def _costos(self) -> Fraction:
        return Fraction(self.gastos_ha) + Fraction(self.cosecha_ha)

    def _kilos_alquiler(self) -> Fraction:
        return Fraction(self.alquiler) if self.campo == "alquilado_kg" else Fraction(0)

    def _queda_por_kg(self) -> Fraction:
        return _queda_por_kg(self.precio_t, self.flete_t, self.alquiler if self.campo == "alquilado_pct" else None)


def kilos_para_pagar(costo_ha: Decimal, precio_t: Decimal, flete_t: Decimal,
                     alquiler_pct: Decimal | None = None) -> Decimal | None:
    """Cuántos kilos de más por ha pagan una labor, en kilos enteros para arriba. None si no hay rinde que alcance."""
    mio = _queda_por_kg(precio_t, flete_t, alquiler_pct)
    return _para_arriba(Fraction(costo_ha) / mio) if mio > 0 else None


def _queda_por_kg(precio_t: Decimal, flete_t: Decimal, alquiler_pct: Decimal | None) -> Fraction:
    return (Fraction(precio_t) - Fraction(flete_t)) / 1000 * (1 - Fraction(alquiler_pct or 0) / 100)


def _centavos(valor: Fraction) -> Decimal:
    """Al centavo; el medio, para afuera (−0,005 es −0,01)."""
    centavos = int(abs(valor) * 100 + Fraction(1, 2))
    return Decimal(-centavos if valor < 0 else centavos) / 100


def _para_arriba(valor: Fraction) -> Decimal:
    return Decimal(-(-valor.numerator // valor.denominator))
