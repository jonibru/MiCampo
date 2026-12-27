"""IVA de los insumos y del gasoil (pedido del 26/12/2026; RN-01, RN-10, RB-18).

Los costos se guardan y se suman siempre sin IVA. El IVA no se guarda sumado: se calcula acá, al mostrarlo, sobre lo que ya
está guardado. Por eso prenderlo o apagarlo no cambia ningún costo, y el mismo IVA no se cuenta dos veces:

- La compra muestra el IVA de lo comprado; el lote, solo el de los insumos que se aplicaron, siempre aparte del total.
- El gasoil lo lleva en la compra. Lo que trajeron no suma otra vez y nada de eso entra al lote (RN-11).

Alícuotas: 10,5% los fertilizantes y 21% el resto de los insumos y el gasoil. La semilla de uso propio no se compra: no
lleva. Los servicios, los desmontes y el embolsado, tampoco.

Lo muestra solo el establecimiento que lo tiene prendido (establecimiento.muestra_iva, apagado al empezar) y a quien ve
costos (muestra_iva). Si no, las operaciones devuelven `iva` en None y ni el panel ni el bot dicen nada de IVA.
"""
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones.comun import errores_de_la_base, ve_costos

GENERAL = Decimal("21")
REDUCIDA = Decimal("10.5")
CERO = Decimal("0.00")

# La alícuota de un producto (con el alias p), nula si no lleva IVA. La única definición: la usan todas las consultas.
ALICUOTA_SQL = f"""case when p.categoria = 'fertilizante' then {REDUCIDA}
    when p.categoria = 'semilla' and strpos(app.normalizar(p.nombre), 'uso propio') > 0 then null
    else {GENERAL} end"""


@dataclass(frozen=True)
class LineaIva:
    """El IVA de una alícuota. Los importes en pesos, solo en una carga en pesos."""
    alicuota: Decimal
    base_usd: Decimal | None         # None al revisar un gasoil en pesos: todavía no hay tipo de cambio
    iva_usd: Decimal | None
    base_ars: Decimal | None = None
    iva_ars: Decimal | None = None


@dataclass(frozen=True)
class Iva:
    """Una línea por alícuota, primero la general; vacío si nada de lo que se muestra lleva IVA."""
    lineas: tuple[LineaIva, ...] = ()

    def sumar(self, campo: str) -> Decimal | None:
        """La suma de un importe de las líneas («iva_usd»); None si alguna no lo tiene."""
        importes = [getattr(x, campo) for x in self.lineas]
        return None if None in importes else sum(importes, CERO)


def iva_prendido(conn: psycopg.Connection) -> bool:
    """Si el establecimiento usa el IVA, lo pueda ver esta persona o no: cómo se guarda un precio dicho no depende de quién
    lo carga."""
    fila = conn.execute("select muestra_iva from establecimiento where id = app.establecimiento_id()").fetchone()
    return bool(fila and fila[0])


def muestra_iva(conn: psycopg.Connection) -> bool:
    """Si a esta persona se le muestra el IVA: está prendido y ve costos (RB-18)."""
    return ve_costos(conn) and iva_prendido(conn)


def fijar_muestra_iva(conn: psycopg.Connection, muestra) -> bool:
    """Prende o apaga el IVA en el panel y en el bot. Solo el dueño."""
    if not isinstance(muestra, bool):
        raise ErrorValidacion("Decí si querés ver el IVA o no.", "muestra_iva")
    with errores_de_la_base():
        fila = conn.execute("update establecimiento set muestra_iva = %s where id = app.establecimiento_id() "
                            "returning id", (muestra,)).fetchone()
    if fila is None:                             # la política de la base deja cambiarlo solo al dueño
        raise SinPermiso("Solo el dueño puede prender o apagar el IVA.")
    return muestra


def _centavos(importe: Decimal) -> Decimal:
    return importe.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _del(base: Decimal, alicuota: Decimal) -> Decimal:
    return base * alicuota / 100


def sin_iva(precio: Decimal, alicuota: Decimal | None) -> Decimal:
    """Un precio con el IVA adentro, sin IVA y con los 8 decimales que guarda la base."""
    if alicuota is None:
        return precio
    return (precio / (1 + alicuota / 100)).quantize(Decimal("0.00000001"), ROUND_HALF_UP)


def iva_de_bases(bases: Iterable[tuple[Decimal | None, Decimal | None]]) -> Iva:
    """El IVA de varios importes sin IVA en US$, cada uno con su alícuota (nula: no lleva). Se suman las bases y se redondea
    una sola vez por alícuota: el resultado no depende de cómo se agrupen."""
    juntas: dict[Decimal, Decimal] = {}
    for alicuota, base in bases:
        if alicuota is not None and base:
            juntas[alicuota] = juntas.get(alicuota, CERO) + base
    return Iva(tuple(LineaIva(a, _centavos(b), _centavos(_del(b, a))) for a, b in sorted(juntas.items(), reverse=True)))


def iva_de_compra(items: Iterable, tipo_cambio: Decimal | None) -> Iva:
    """El IVA de los renglones de compras (ItemCargado). Si el precio se dijo con IVA, es la diferencia con lo que se dijo,
    así el total da lo que se pagó."""
    juntas: dict[Decimal, list[Decimal]] = {}
    for i in items:
        if i.alicuota is None or not i.precio_unitario or not i.precio_unitario_usd:
            continue
        base, base_usd = i.cantidad * i.precio_unitario, i.cantidad * i.precio_unitario_usd
        if i.precio_con_iva is None:
            iva, iva_usd = _del(base, i.alicuota), _del(base_usd, i.alicuota)
        else:
            con = i.cantidad * i.precio_con_iva
            iva, iva_usd = con - base, con / (tipo_cambio or 1) - base_usd
        suma = juntas.setdefault(i.alicuota, [CERO] * 4)
        for n, importe in enumerate((base_usd, iva_usd, base, iva)):
            suma[n] += importe
    lineas = []
    for alicuota, suma in sorted(juntas.items(), reverse=True):
        base_usd, iva_usd, base, iva = map(_centavos, suma)
        lineas.append(LineaIva(alicuota, base_usd, iva_usd, *((base, iva) if tipo_cambio else (None, None))))
    return Iva(tuple(lineas))


def iva_de_gasoil(total: Decimal, total_usd: Decimal | None, con_iva: bool, en_pesos: bool) -> Iva:
    """El IVA de una compra de gasoil, a partir del importe que se dijo."""
    def partir(importe: Decimal | None) -> tuple[Decimal | None, Decimal | None]:
        if importe is None:
            return None, None
        if not con_iva:
            return importe, _centavos(_del(importe, GENERAL))
        base = _centavos(importe / (1 + GENERAL / 100))
        return base, importe - base
    return Iva((LineaIva(GENERAL, *partir(total_usd), *(partir(total) if en_pesos else (None, None))),))


def juntar(ivas: Iterable[Iva | None]) -> Iva:
    """El de varias cargas, en US$: la suma de lo que muestra cada una."""
    juntas: dict[Decimal, list[Decimal]] = {}
    for linea in (x for i in ivas if i is not None for x in i.lineas):
        suma = juntas.setdefault(linea.alicuota, [CERO, CERO])
        suma[0] += linea.base_usd
        suma[1] += linea.iva_usd
    return Iva(tuple(LineaIva(a, *suma) for a, suma in sorted(juntas.items(), reverse=True)))
