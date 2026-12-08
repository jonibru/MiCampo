"""Configuración de las labores: tipos, cultivos, equipos propios y valores de referencia (RF-37, RN-11, RN-29).

Valores del piloto 1: el servicio por ha de cada labor sin equipo, la pulverización por equipo (mosquito, dron,
avión), en US$, y el pago por día de un temporal de la carpida, en pesos (por defecto) o en US$. Precio de grano,
flete y embolsado son del piloto 2.

Un valor en pesos lo pasa a US$ la base al cargarlo, con el tipo de cambio vigente ese día (RN-01, RN-16; decisión
del 4/12/2026): todo lo que lo usa lo lee en US$.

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
# Orden en que la migración cargó los tipos de labor (todos tienen la misma fecha de creación).
ORDEN_TIPOS = ("siembra", "pulverizacion_mosquito", "pulverizacion_dron", "pulverizacion_avion", "fertilizacion",
               "carpidor", "disco", "rastra_cadena", "rolo_picador", "carpida", "otra")


@dataclass(frozen=True)
class TipoLabor:
    id: UUID
    codigo: str
    nombre: str
    equipo: str | None
    costeo: str                                  # 'por_ha' o 'temporales'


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
class VigenteEnMoneda:
    """Un valor que se carga en pesos o en US$: lo dicho, y en US$ (lo que usan los costos)."""
    valor: Decimal | None                        # lo dicho, en `moneda`; None: todavía no se cargó
    moneda: str | None
    valor_usd: Decimal | None
    tipo_cambio: Decimal | None                  # solo en pesos
    vigente_desde: date | None


@dataclass(frozen=True)
class ValoresVigentes:
    servicios: list[tuple[TipoLabor, Vigente]]   # uno por tipo de labor con precio por ha
    pago_dia_temporal: VigenteEnMoneda


def listar_tipos_labor(conn: psycopg.Connection) -> list[TipoLabor]:
    tipos = [TipoLabor(*f) for f in conn.execute("select id, codigo, nombre, equipo, costeo from tipo_labor")]
    return sorted(tipos, key=lambda t: (ORDEN_TIPOS.index(t.codigo) if t.codigo in ORDEN_TIPOS else 99, t.nombre))


def listar_cultivos(conn: psycopg.Connection) -> list[Cultivo]:
    return [Cultivo(*f) for f in conn.execute("select id, codigo, nombre from cultivo order by codigo")]


def valores_vigentes(conn: psycopg.Connection, fecha: date) -> ValoresVigentes:
    """El valor que rige en una fecha para cada labor con precio por ha y para los temporales."""
    servicios = [(t, _vigente(conn, "pulverizacion" if t.equipo else "servicio_labor", fecha, t.id))
                 for t in listar_tipos_labor(conn) if t.costeo == "por_ha"]
    fila = conn.execute(
        "select coalesce(r.valor_ars, r.valor), r.moneda, r.valor, r.tipo_cambio, r.vigente_desde "
        "from app.valor_referencia_vigente('pago_dia_temporal', %s) v join valor_referencia r on r.id = v.id",
        (fecha,)).fetchone()
    return ValoresVigentes(servicios, VigenteEnMoneda(*fila) if fila else VigenteEnMoneda(None, None, None, None, None))


def _vigente(conn, concepto: str, fecha: date, tipo_labor_id: UUID | None) -> Vigente:
    fila = conn.execute(
        "select v.valor, r.vigente_desde from app.valor_referencia_vigente(%s, %s, %s) v "
        "join valor_referencia r on r.id = v.id", (concepto, fecha, tipo_labor_id)).fetchone()
    return Vigente(*fila) if fila else Vigente(None, None)


@dataclass(frozen=True)
class ValorNuevo:
    concepto: str
    valor: object
    tipo_labor: str | None = None
    moneda: str | None = None                    # solo en el pago por día de los temporales; por defecto, pesos


def cargar_valores(conn: psycopg.Connection, valores: list[ValorNuevo]) -> None:
    """Carga varios valores juntos (la pantalla de alta los manda todos), en la misma transacción. Solo el dueño."""
    if not valores:
        raise ErrorValidacion("No hay ningún valor para guardar.", "valores")
    # La base también lo frena, pero en pesos antes busca el tipo de cambio: sin este control, al encargado le
    # llegaría "no hay tipo de cambio" en vez de que no puede.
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
            if v.tipo_labor is not None:
                raise ErrorValidacion("Los temporales no van con un tipo de labor.", f"{campo}.tipo_labor")
            concepto, tipo_id = v.concepto, None
        else:
            raise ErrorValidacion("Ese valor de referencia no existe.", f"{campo}.concepto")
        moneda = v.moneda if v.moneda is not None else ("ARS" if concepto == "pago_dia_temporal" else "USD")
        if moneda not in ("USD", "ARS"):
            raise ErrorValidacion("Elegí la moneda del valor.", f"{campo}.moneda")
        if moneda == "ARS" and concepto != "pago_dia_temporal":
            raise ErrorValidacion("Este valor va en US$.", f"{campo}.moneda")
        valor = numero(v.valor, f"{campo}.valor", "el valor", cero=True, maximo=VALOR_MAXIMO)
        filas.append((campo, concepto, tipo_id, moneda, valor))
    try:
        for campo, concepto, tipo_id, moneda, valor in filas:
            # En pesos se manda solo lo dicho: la base pone el tipo de cambio del día y el valor en US$.
            with errores_de_la_base(campo=f"{campo}.valor"):
                conn.execute(
                    "insert into valor_referencia (establecimiento_id, concepto, tipo_labor_id, moneda, valor, "
                    "valor_ars) values (app.establecimiento_id(), %s, %s, %s, %s, %s)",
                    (concepto, tipo_id, moneda, None if moneda == "ARS" else valor,
                     valor if moneda == "ARS" else None))
    except SinPermiso:
        raise SinPermiso("Solo el dueño puede cambiar los valores de referencia.") from None


def equipos_propios(conn: psycopg.Connection) -> list[str]:
    return list(conn.execute("select equipos_pulverizacion from establecimiento "
                             "where id = app.establecimiento_id()").fetchone()[0])


def fijar_equipos_propios(conn: psycopg.Connection, equipos: list[str]) -> list[str]:
    """Los equipos de pulverización que tiene el establecimiento (RN-11); vacío: todo se contrata. Solo el dueño."""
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
