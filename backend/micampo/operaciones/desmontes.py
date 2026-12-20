"""Desmonte (RF-02, RN-18): pasa ha de monte a limpias en el lote; su costo va al establecimiento, no al lote.

Solo antes de la siembra (lote sin ciclo o con el ciclo en preparación) y como máximo las ha de monte que quedan.
Al anularlo se revierte. Las reglas las aplica la base (migración 20261204210000_desmonte.sql); acá se adelantan
con el mismo mensaje para la revisión y se traducen los errores.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero

MONEDAS = ("USD", "ARS")
HA_MAXIMO = Decimal("9999999999")           # numeric(12, 2)
IMPORTE_MAXIMO = Decimal("999999999999")    # entra en numeric(16, 4) y numeric(18, 2)


def _ha_texto(valor: Decimal) -> str:
    """Como trim_scale en la base: 20.00 → "20", 12.50 → "12,5"."""
    return format(valor.normalize(), "f").replace(".", ",")


@dataclass(frozen=True)
class DatosDesmonte:
    lote_id: UUID
    fecha: date
    ha: Decimal
    moneda: str
    costo_ha: Decimal | None        # uno de los dos
    costo_total: Decimal | None


def preparar_desmonte(*, hoy: date, lote_id: UUID | None, fecha: date | None, ha, importe, por: str | None,
                      moneda: str | None = None) -> DatosDesmonte:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md)."""
    if lote_id is None:
        raise ErrorValidacion("Falta el lote.", "lote_id")
    fecha_pasada(fecha, hoy, "del desmonte")
    h = numero(ha, "ha", "las ha", maximo=HA_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if h <= 0:                                   # la base guarda las ha con 2 decimales
        raise ErrorValidacion("Las ha tienen que ser más que cero.", "ha")
    if por not in ("ha", "total"):
        raise ErrorValidacion("Elegí si el costo es por ha o total.", "costo.por")
    moneda = "USD" if moneda is None else moneda
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del costo.", "costo.moneda")
    i = numero(importe, "costo.importe", "el importe", cero=True, maximo=IMPORTE_MAXIMO)
    if por == "ha":
        return DatosDesmonte(lote_id, fecha, h, moneda, i.quantize(Decimal("0.0001"), ROUND_HALF_UP), None)
    return DatosDesmonte(lote_id, fecha, h, moneda, None, i.quantize(Decimal("0.01"), ROUND_HALF_UP))


def controlar_lote(conn: psycopg.Connection, datos: DatosDesmonte) -> None:
    """Las reglas del lote, antes de guardar (para la revisión), con los mensajes de la base."""
    lote = conn.execute(
        "select l.ha_monte, exists (select 1 from ciclo c where c.lote_id = l.id and c.estado = 'abierto') "
        "from lote l where l.id = %s", (datos.lote_id,)).fetchone()
    if lote is None:
        raise NoExiste("El lote no existe.", "lote_id")
    ha_monte, sembrado = lote
    if sembrado:
        raise ErrorValidacion("El lote ya está sembrado: el desmonte se carga antes de la siembra.", "lote_id",
                              codigo="lote_sembrado")
    if datos.ha > ha_monte:
        raise ErrorValidacion(f"El lote tiene {_ha_texto(ha_monte)} ha de monte: no se pueden desmontar "
                              f"{_ha_texto(datos.ha)}.", "ha", codigo="ha_de_monte")


_CAMPO_DEL_CODIGO = {"lote_sembrado": "lote_id", "ha_de_monte": "ha"}


def cargar_desmonte(conn: psycopg.Connection, datos: DatosDesmonte) -> UUID:
    """Carga el desmonte y pasa las ha en el lote, todo en la transacción de quien llama (RNF-01)."""
    try:
        with errores_de_la_base(no_existe="El lote no existe.", campo="costo.moneda"):
            return conn.execute(
                "insert into desmonte (establecimiento_id, lote_id, fecha, ha, moneda, costo_ha, costo_total) "
                "values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s) returning id",
                (datos.lote_id, datos.fecha, datos.ha, datos.moneda, datos.costo_ha, datos.costo_total)
            ).fetchone()[0]
    except ErrorValidacion as e:
        if e.codigo in _CAMPO_DEL_CODIGO:
            e.campo = _CAMPO_DEL_CODIGO[e.codigo]
        elif isinstance(e, NoExiste):
            e.campo = "lote_id"
        raise


@dataclass(frozen=True)
class DesmonteCargado:
    id: UUID
    lote_id: UUID
    lote_nombre: str
    campo_nombre: str
    fecha: date
    ha: Decimal
    moneda: str
    costo_ha: Decimal | None
    importe_total: Decimal          # en la moneda de la carga
    tipo_cambio: Decimal | None
    costo_usd: Decimal
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool


_CON_ANULADAS = """
    d.id, d.lote_id, l.nombre, c.nombre, d.fecha, d.ha, d.moneda, d.costo_ha,
    coalesce(d.costo_total, round(d.ha * d.costo_ha, 2)), d.tipo_cambio, d.costo_usd, d.origen, d.creado_por,
    case when d.origen = 'administrador' then 'Administrador' else u.nombre end, d.creado_en,
    (app.es_dueno() or d.creado_por = app.usuario_id())
  from desmonte d
  join lote l on l.id = d.lote_id
  join campo c on c.id = l.campo_id
  left join usuario u on u.id = d.creado_por
  where d.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and d.anulada_en is null"


def listar_desmontes(conn: psycopg.Connection, desde: date, hasta: date,
                     lote_id: UUID | None = None) -> list[DesmonteCargado]:
    """Los desmontes vigentes entre dos fechas (inclusive), del más nuevo al más viejo."""
    filas = conn.execute(
        f"select {_COLUMNAS} and d.fecha between %s and %s and (%s::uuid is null or d.lote_id = %s::uuid) "
        "order by d.fecha desc, d.creado_en desc", (desde, hasta, lote_id, lote_id)).fetchall()
    return [DesmonteCargado(*f) for f in filas]


def desmontes_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[DesmonteCargado]:
    """Los desmontes con esos ids, también los anulados, sin un orden. Para el historial (operaciones/historial.py)."""
    return [DesmonteCargado(*f) for f in conn.execute(f"select {_CON_ANULADAS} and d.id = any(%s)", (ids,)).fetchall()]


def obtener_desmonte(conn: psycopg.Connection, desmonte_id: UUID) -> DesmonteCargado:
    fila = conn.execute(f"select {_COLUMNAS} and d.id = %s", (desmonte_id,)).fetchone()
    if fila is None:
        raise NoExiste("El desmonte no existe o ya está anulado.")
    return DesmonteCargado(*fila)


def anular_desmonte(conn: psycopg.Connection, desmonte_id: UUID, motivo: str | None = None) -> None:
    """Anula el desmonte (RN-09) y la base devuelve las ha a monte. El encargado, solo los suyos."""
    try:
        with errores_de_la_base(campo="ha"):
            fila = conn.execute(
                "update desmonte set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
                "where id = %s and anulada_en is null returning id",
                (texto_opcional(motivo, "motivo"), desmonte_id),
            ).fetchone()
    except SinPermiso as e:
        if "sus propias cargas" in str(e):
            raise SinPermiso("Solo podés anular los desmontes que cargaste vos.") from None
        raise
    if fila is None:
        raise NoExiste("El desmonte no existe o ya está anulado.")
