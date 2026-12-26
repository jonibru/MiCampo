"""Configuración de las labores: tipos, cultivos, equipos propios y valores de referencia (RF-37, RN-11, RN-29).

Valores del piloto 1, todos en US$: el servicio por ha de cada labor sin equipo (carpida manual incluida) y la
pulverización por equipo (mosquito, dron, avión). "Otra" no tiene valor: se costea con lo que dice el usuario. El pago
por día de los temporales ya no existe (decisión del 17/12/2026): sus filas quedaron archivadas en la base. Precio de
grano y flete y comisión los usa la calculadora de margen (24/12/2026); el flete por camión y el embolsado son del
piloto 2.

Un cambio es una fila nueva que rige desde el día en que se carga; la base pone esa fecha y deja cargar solo al
dueño. Al cargarse, la base completa las labores que habían quedado con costo incompleto por falta de ese valor
(RN-10). Los valores de referencia los ve también el encargado, aunque no vea costos (RB-18; decisión del 4/12/2026).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones.comun import errores_de_la_base, es_dueno, numero

EQUIPOS = ("mosquito", "dron", "avion")
VALOR_MAXIMO = Decimal("9999999999.9999")
# Orden en que se muestran los tipos de labor.
ORDEN_TIPOS = ("siembra", "pulverizacion_mosquito", "pulverizacion_dron", "pulverizacion_avion",
               "pulverizacion_selectiva", "fertilizacion", "carpidor", "disco", "rastra_cadena", "rolo_picador",
               "rolo_desterronador", "carpida", "otra")


@dataclass(frozen=True)
class TipoLabor:
    id: UUID
    codigo: str
    nombre: str
    equipo: str | None
    costeo: str                                  # 'por_ha' o 'costo_dicho' (solo "otra")


@dataclass(frozen=True)
class Cultivo:
    id: UUID
    codigo: int
    nombre: str


@dataclass(frozen=True)
class Vigente:
    valor: Decimal | None                        # None: todavía no se cargó
    vigente_desde: date | None


@dataclass(frozen=True)
class ValoresVigentes:
    servicios: list[tuple[TipoLabor, Vigente]]   # uno por tipo de labor con precio por ha


def listar_tipos_labor(conn: psycopg.Connection) -> list[TipoLabor]:
    tipos = [TipoLabor(*f) for f in conn.execute("select id, codigo, nombre, equipo, costeo from tipo_labor")]
    return sorted(tipos, key=lambda t: (ORDEN_TIPOS.index(t.codigo) if t.codigo in ORDEN_TIPOS else 99, t.nombre))


def listar_cultivos(conn: psycopg.Connection) -> list[Cultivo]:
    return [Cultivo(*f) for f in conn.execute("select id, codigo, nombre from cultivo order by codigo")]


def valores_vigentes(conn: psycopg.Connection, fecha: date) -> ValoresVigentes:
    """El valor que rige en una fecha para cada labor con precio por ha."""
    return ValoresVigentes([(t, _vigente(conn, "pulverizacion" if t.equipo else "servicio_labor", fecha, t.id))
                            for t in listar_tipos_labor(conn) if t.costeo == "por_ha"])


def _vigente(conn, concepto: str, fecha: date, tipo_labor_id: UUID | None) -> Vigente:
    fila = conn.execute(
        "select v.valor, r.vigente_desde from app.valor_referencia_vigente(%s, %s, %s) v "
        "join valor_referencia r on r.id = v.id", (concepto, fecha, tipo_labor_id)).fetchone()
    return Vigente(*fila) if fila else Vigente(None, None)


def valor_de_labor(conn: psycopg.Connection, tipo_labor: str, fecha: date) -> Decimal | None:
    """El precio por ha que rige en una fecha para un tipo de labor. None si no se cargó."""
    t = next(t for t in listar_tipos_labor(conn) if t.codigo == tipo_labor)
    return _vigente(conn, "pulverizacion" if t.equipo else "servicio_labor", fecha, t.id).valor


# El precio del grano --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class PrecioGrano:
    precio_t: Decimal | None                     # US$ por tonelada
    flete_t: Decimal | None                      # flete y comisión, US$ por tonelada


def precios_del_grano(conn: psycopg.Connection) -> dict[UUID, PrecioGrano]:
    """Por cultivo, el último precio y el último flete y comisión cargados, sean de la campaña que sean (RN-24). Mientras el
    dueño no cargó su flete vale el predeterminado del cultivo (26/12/2026)."""
    propios, nada = _cargados(conn), PrecioGrano(None, None)
    return {cultivo: PrecioGrano(p.precio_t, flete if p.flete_t is None else p.flete_t)
            for cultivo, flete in conn.execute("select id, flete_comision_usd_t from cultivo").fetchall()
            for p in [propios.get(cultivo, nada)]}


def _cargados(conn: psycopg.Connection) -> dict[UUID, PrecioGrano]:
    ultimos = {(cultivo, concepto): valor for cultivo, concepto, valor in conn.execute(
        "select distinct on (cultivo_id, concepto) cultivo_id, concepto, valor from valor_referencia "
        "where establecimiento_id = app.establecimiento_id() and concepto in ('precio_grano', 'flete_comision') "
        "and archivado_en is null order by cultivo_id, concepto, orden desc").fetchall()}
    return {cultivo: PrecioGrano(ultimos.get((cultivo, "precio_grano")), ultimos.get((cultivo, "flete_comision")))
            for cultivo, _ in ultimos}


def precios_al_cierre(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> dict[UUID, PrecioGrano]:
    """Por ciclo cerrado, el precio y el flete de su grano que regían el día del cierre. Si el primero se cargó después (un
    cierre con fecha anterior), ese."""
    precios: dict[UUID, dict[str, Decimal]] = {}
    for ciclo_id, concepto, valor in conn.execute(
            """select c.id, k.concepto, v.valor
                 from ciclo c cross join unnest(array['precio_grano', 'flete_comision']) k(concepto)
                 cross join lateral (
                   select r.valor from valor_referencia r
                    where r.establecimiento_id = c.establecimiento_id and r.concepto = k.concepto
                      and r.cultivo_id = c.cultivo_id and r.archivado_en is null
                    order by r.vigente_desde > c.fecha_cierre,
                             case when r.vigente_desde <= c.fecha_cierre then r.orden end desc, r.orden limit 1) v
                where c.establecimiento_id = app.establecimiento_id() and c.id = any(%s) and c.fecha_cierre is not null""",
            (ciclo_ids,)).fetchall():
        precios.setdefault(ciclo_id, {})[concepto] = valor
    return {ciclo: PrecioGrano(p.get("precio_grano"), p.get("flete_comision")) for ciclo, p in precios.items()}


def cambiar_precio_grano(conn: psycopg.Connection, cultivo_id: UUID, campana_anio: int, precio_t: Decimal | None,
                         flete_t: Decimal | None) -> None:
    """Carga una fila nueva por cada valor que cambió; None no cambia nada. Vale para todos los lotes de ese grano. El flete
    predeterminado también se carga: queda fijo para la cuenta de un ciclo cerrado. Solo el dueño (la base)."""
    hoy = _cargados(conn).get(cultivo_id, PrecioGrano(None, None))
    for concepto, antes, valor in (("precio_grano", hoy.precio_t, precio_t), ("flete_comision", hoy.flete_t, flete_t)):
        if valor is not None and valor != antes:
            with errores_de_la_base():
                conn.execute("insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor) "
                             "values (app.establecimiento_id(), %s, %s, %s, %s)", (concepto, cultivo_id, campana_anio, valor))


@dataclass(frozen=True)
class ValorNuevo:
    concepto: str
    valor: object
    tipo_labor: str | None = None
    moneda: str | None = None                    # solo US$ (u omitida)


def cargar_valores(conn: psycopg.Connection, valores: list[ValorNuevo]) -> None:
    """Carga varios valores juntos (la pantalla de alta los manda todos), en la misma transacción. Solo el dueño."""
    if not valores:
        raise ErrorValidacion("No hay ningún valor para guardar.", "valores")
    if not es_dueno(conn):
        raise SinPermiso("Solo el dueño puede cambiar los valores de referencia.")
    tipos = {t.codigo: t for t in listar_tipos_labor(conn)}
    filas = []
    for n, v in enumerate(valores):
        campo = f"valores.{n}"
        if v.concepto in ("servicio_labor", "pulverizacion"):
            t = tipos.get(v.tipo_labor) if isinstance(v.tipo_labor, str) else None
            if t is None:
                raise ErrorValidacion("Ese tipo de labor no existe.", f"{campo}.tipo_labor")
            if t.costeo != "por_ha":
                raise ErrorValidacion("Ese tipo de labor no tiene precio por ha.", f"{campo}.tipo_labor")
            concepto, tipo_id = ("pulverizacion" if t.equipo else "servicio_labor"), t.id
            if v.concepto != concepto:
                raise ErrorValidacion("Ese tipo de labor va como " + ("pulverización." if t.equipo else "servicio."),
                                      f"{campo}.concepto")
        elif v.concepto == "pago_dia_temporal":
            raise ErrorValidacion("El pago por día de los temporales ya no se carga: la carpida manual va con su "
                                  "precio por ha.", f"{campo}.concepto")
        else:
            raise ErrorValidacion("Ese valor de referencia no existe.", f"{campo}.concepto")
        if v.moneda is not None and v.moneda != "USD":
            raise ErrorValidacion("Este valor va en US$.", f"{campo}.moneda")
        valor = numero(v.valor, f"{campo}.valor", "el valor", cero=True, maximo=VALOR_MAXIMO)
        filas.append((campo, concepto, tipo_id, valor))
    try:
        for campo, concepto, tipo_id, valor in filas:
            with errores_de_la_base(campo=f"{campo}.valor"):
                conn.execute(
                    "insert into valor_referencia (establecimiento_id, concepto, tipo_labor_id, valor) "
                    "values (app.establecimiento_id(), %s, %s, %s)", (concepto, tipo_id, valor))
    except SinPermiso:
        raise SinPermiso("Solo el dueño puede cambiar los valores de referencia.") from None


def equipos_propios(conn: psycopg.Connection) -> list[str]:
    return list(conn.execute("select equipos_pulverizacion from establecimiento "
                             "where id = app.establecimiento_id()").fetchone()[0])


def fijar_equipos_propios(conn: psycopg.Connection, equipos: list[str]) -> list[str]:
    """Los equipos de pulverización que tiene el establecimiento. Informativo: no limita qué se carga (RN-11, decidido el
    15/12/2026). Solo el dueño."""
    if not isinstance(equipos, list):
        raise ErrorValidacion("Los equipos tienen que ir en una lista.", "equipos")
    if any(e not in EQUIPOS for e in equipos):
        raise ErrorValidacion("Ese equipo no existe.", "equipos")
    ordenados = [e for e in EQUIPOS if e in equipos]
    with errores_de_la_base():
        fila = conn.execute("update establecimiento set equipos_pulverizacion = %s "
                            "where id = app.establecimiento_id() returning id", (ordenados,)).fetchone()
    if fila is None:                             # la política de la base deja cambiarlo solo al dueño
        raise SinPermiso("Solo el dueño puede cambiar los equipos propios.")
    return ordenados
