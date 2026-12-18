"""Combustible: compras de gasoil como costo del establecimiento, no como stock (decisión del 4/12/2026; RN-15).

"Hoy trajeron 5000 litros de gasoil a 2050 pesos el litro." El precio va por litro o total, en pesos por defecto o en
US$; en pesos, la base usa el tipo de cambio actual (RN-01, RN-16). No se descuenta ni se sabe cuánto queda.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero_opcional, numero

MONEDAS = ("ARS", "USD")
LITROS_MAXIMO = Decimal("9999999999")       # numeric(12, 2)
IMPORTE_MAXIMO = Decimal("999999999999")    # entra en numeric(16, 4) y numeric(18, 2)


@dataclass(frozen=True)
class DatosCombustible:
    fecha: date
    litros: Decimal
    moneda: str
    precio_litro: Decimal | None    # uno de los dos
    total: Decimal | None


def preparar_combustible(*, hoy: date, fecha: date | None, litros, precio_litro=None, total=None,
                         moneda: str | None = None) -> DatosCombustible:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md)."""
    fecha_pasada(fecha, hoy, "de la carga")
    l = numero(litros, "litros", "los litros", maximo=LITROS_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if l <= 0:                                   # la base guarda los litros con 2 decimales
        raise ErrorValidacion("Los litros tienen que ser más que cero.", "litros")
    moneda = "ARS" if moneda is None else moneda
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del precio.", "moneda")
    precio = numero_opcional(precio_litro, "precio_litro", "el precio por litro", maximo=IMPORTE_MAXIMO)
    tot = numero_opcional(total, "importe_total", "el total", maximo=IMPORTE_MAXIMO)
    if precio is not None and tot is not None:
        raise ErrorValidacion("Va el precio por litro o el total, no los dos.", "precio_litro")
    if precio is None and tot is None:
        raise ErrorValidacion("Falta el precio: por litro o total.", "precio_litro")
    if precio is not None:
        precio = precio.quantize(Decimal("0.0001"), ROUND_HALF_UP)
        if precio <= 0:
            raise ErrorValidacion("El precio por litro tiene que ser más que cero.", "precio_litro")
    if tot is not None:
        tot = tot.quantize(Decimal("0.01"), ROUND_HALF_UP)
        if tot <= 0:
            raise ErrorValidacion("El total tiene que ser más que cero.", "importe_total")
    return DatosCombustible(fecha, l, moneda, precio, tot)


def cargar_combustible(conn: psycopg.Connection, datos: DatosCombustible) -> UUID:
    """Carga la compra de gasoil. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    with errores_de_la_base(campo="moneda"):  # solo "todavía no hay tipo de cambio" o un número que desborda
        return conn.execute(
            "insert into combustible (establecimiento_id, fecha, litros, moneda, precio_litro, total) "
            "values (app.establecimiento_id(), %s, %s, %s, %s, %s) returning id",
            (datos.fecha, datos.litros, datos.moneda, datos.precio_litro, datos.total)).fetchone()[0]


@dataclass(frozen=True)
class CombustibleCargado:
    id: UUID
    fecha: date
    litros: Decimal
    moneda: str
    precio_litro: Decimal       # lo dicho o calculado (total / litros), en la moneda de la carga
    importe_total: Decimal      # en la moneda de la carga
    tipo_cambio: Decimal | None
    total_usd: Decimal
    precio_litro_usd: Decimal
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool


_CON_ANULADAS = """
    c.id, c.fecha, c.litros, c.moneda,
    coalesce(c.precio_litro, round(c.total / c.litros, 4)), coalesce(c.total, round(c.litros * c.precio_litro, 2)),
    c.tipo_cambio, c.total_usd, c.precio_litro_usd, c.origen, c.creado_por,
    case when c.origen = 'administrador' then 'Administrador' else u.nombre end, c.creado_en,
    (app.es_dueno() or c.creado_por = app.usuario_id())
  from combustible c left join usuario u on u.id = c.creado_por
  where c.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and c.anulada_en is null"


def listar_combustible(conn: psycopg.Connection, desde: date, hasta: date) -> list[CombustibleCargado]:
    """Las cargas vigentes entre dos fechas (inclusive), de la más nueva a la más vieja."""
    filas = conn.execute(
        f"select {_COLUMNAS} and c.fecha between %s and %s order by c.fecha desc, c.creado_en desc", (desde, hasta)
    ).fetchall()
    return [CombustibleCargado(*f) for f in filas]


def combustible_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[CombustibleCargado]:
    """Las cargas con esos ids, también las anuladas, sin un orden. Para el historial (operaciones/historial.py)."""
    return [CombustibleCargado(*f)
            for f in conn.execute(f"select {_CON_ANULADAS} and c.id = any(%s)", (ids,)).fetchall()]


def obtener_combustible(conn: psycopg.Connection, combustible_id: UUID) -> CombustibleCargado:
    fila = conn.execute(f"select {_COLUMNAS} and c.id = %s", (combustible_id,)).fetchone()
    if fila is None:
        raise NoExiste("La carga de combustible no existe o ya está anulada.")
    return CombustibleCargado(*fila)


@dataclass(frozen=True)
class PrecioGasoil:
    precio_litro: Decimal       # en la moneda de esa carga; si se cargó el total, total / litros
    moneda: str
    fecha: date                 # de la carga de donde sale


def precio_referencia_gasoil(conn: psycopg.Connection) -> PrecioGasoil | None:
    """El precio de referencia del gasoil: el último precio por litro cargado, sin anular (decisión del 13/12/2026).

    Mismo orden que el precio de referencia de los productos: por la fecha de la compra y, el mismo día, lo último
    cargado. None si todavía no hay ninguna carga de gasoil.
    """
    fila = conn.execute(
        "select coalesce(precio_litro, round(total / litros, 4)), moneda, fecha from combustible "
        "where establecimiento_id = app.establecimiento_id() and anulada_en is null "
        "order by fecha desc, creado_en desc limit 1").fetchone()
    return PrecioGasoil(*fila) if fila else None


def anular_combustible(conn: psycopg.Connection, combustible_id: UUID, motivo: str | None = None) -> None:
    """Anula una carga (RN-09): no se borra, queda marcada con quién, cuándo y por qué. El encargado, solo las suyas."""
    try:
        fila = conn.execute(
            "update combustible set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
            "where id = %s and anulada_en is null returning id",
            (texto_opcional(motivo, "motivo"), combustible_id),
        ).fetchone()
    except psycopg.errors.InsufficientPrivilege as e:
        if "sus propias cargas" not in (e.diag.message_primary or ""):
            raise
        raise SinPermiso("Solo podés anular las cargas de combustible que hiciste vos.") from None
    if fila is None:
        raise NoExiste("La carga de combustible no existe o ya está anulada.")
