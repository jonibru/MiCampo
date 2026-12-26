"""Lo que se sabe de antemano para «¿Cuánto me deja?» (RF-47; pedido del 24/12/2026, decisiones del 26/12/2026).

  * Por cultivo: el rinde malo, el normal y el bueno, la cosecha y el gasto total por ha que se esperan, y el precio de venta y el
    flete y comisión del grano (valores.py). Lo que el dueño no puso es lo predeterminado de la tabla cultivo.
  * Por campo y campaña: si es propio o alquilado, y cuánto se paga: kilos por ha de un grano o % de lo que se cosecha. Sin
    cargar está sin definir: no se toma como propio.

Un cambio es una fila nueva y rige la última (RN-29). Los carga solo el dueño y los ve quien ve todo: son parte de un margen
(RB-18).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.comun import errores_de_la_base, es_dueno, numero, numero_opcional, ve_todo
from micampo.operaciones.gastos import campana_actual
from micampo.operaciones.margen import CAMPOS
from micampo.operaciones.proyecciones import IMPORTE_MAXIMO, RINDE_MAXIMO, RINDES, _a, _mas_que_cero, _vacio, validar_rindes
from micampo.operaciones.valores import cambiar_precio_grano, precios_del_grano

SIN_PERMISO = "No tenés permiso para ver estos valores. Pedile al dueño que te los habilite."
SOLO_DUENO = "Solo el dueño puede cambiar los valores de referencia."


def _controlar(conn: psycopg.Connection) -> None:
    if not ve_todo(conn):
        raise SinPermiso(SIN_PERMISO)


# Por cultivo ----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Referencia:
    cultivo_id: UUID
    cultivo: str
    malo: Decimal | None                         # kg por ha; los tres o ninguno
    normal: Decimal | None
    bueno: Decimal | None
    cosecha_ha: Decimal | None                   # US$ por ha
    precio_t: Decimal | None                     # de venta, US$ por tonelada
    precio_desde: date | None                    # cuándo se cargó
    flete_t: Decimal | None                      # flete y comisión, US$ por tonelada
    gasto_total_ha: Decimal | None               # US$ por ha, sin la cosecha ni el alquiler
    vigente_desde: date | None                   # None: el dueño todavía no puso los suyos


def referencias(conn: psycopg.Connection) -> list[Referencia]:
    """La de cada cultivo que rige hoy, en el orden de siempre."""
    _controlar(conn)
    precios = precios_del_grano(conn)
    return [Referencia(*f[:6], (p := precios[f[0]]).precio_t, p.precio_desde, p.flete_t, *f[6:]) for f in conn.execute(
        """select c.id, c.nombre, coalesce(r.rinde_malo, c.rinde_malo), coalesce(r.rinde_normal, c.rinde_normal),
                  coalesce(r.rinde_bueno, c.rinde_bueno), coalesce(r.cosecha_usd_ha, c.cosecha_usd_ha), r.gasto_total_usd_ha, r.vigente_desde
             from cultivo c left join lateral (
               select * from referencia_cultivo x
                where x.establecimiento_id = app.establecimiento_id() and x.cultivo_id = c.id
                order by x.orden desc limit 1) r on true
            order by c.codigo""").fetchall()]


def guardar_referencia(conn: psycopg.Connection, cultivo_id: UUID, *, malo=None, normal=None, bueno=None, cosecha=None,
                       precio=None, flete=None, gasto_total=None, hoy: date) -> None:
    """Lo que se espera de un cultivo. Los rindes van los tres o ninguno. Lo que falta vuelve a lo predeterminado, si hay. Solo
    el dueño."""
    if not es_dueno(conn):
        raise SinPermiso(SOLO_DUENO)
    rindes = (malo, normal, bueno)
    precio_t = None if _vacio(precio) else _mas_que_cero(
        _a(numero(precio, "precio", "el precio de venta", maximo=IMPORTE_MAXIMO), 4), "precio", "el precio de venta")
    r = dict.fromkeys(RINDES) if all(map(_vacio, rindes)) else validar_rindes(*rindes)
    cosecha_ha, flete_t, gasto_ha = (
        n if n is None else _a(n, 4) for n in (
            numero_opcional(cosecha, "cosecha", "la cosecha", cero=True, maximo=IMPORTE_MAXIMO),
            numero_opcional(flete, "flete", "el flete y comisión", cero=True, maximo=IMPORTE_MAXIMO),
            numero_opcional(gasto_total, "gasto_total", "el gasto total", cero=True, maximo=IMPORTE_MAXIMO)))
    with errores_de_la_base(no_existe="Ese cultivo no existe."):
        conn.execute("insert into referencia_cultivo (establecimiento_id, cultivo_id, rinde_malo, rinde_normal, rinde_bueno, "
                     "cosecha_usd_ha, gasto_total_usd_ha) values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s)",
                     (cultivo_id, *r.values(), cosecha_ha, gasto_ha))
    antes = precios_del_grano(conn)[cultivo_id]
    if precio_t is None and antes.precio_t is not None:
        raise ErrorValidacion("Falta el precio de venta.", "precio")
    if flete_t is None and antes.flete_t is not None:
        flete_t = conn.execute("select flete_comision_usd_t from cultivo where id = %s", (cultivo_id,)).fetchone()[0]
        if flete_t is None:
            raise ErrorValidacion("Falta el flete y comisión. Si no pagás, poné 0.", "flete")
    cambiar_precio_grano(conn, cultivo_id, campana_actual(hoy), precio_t, None if flete_t == antes.flete_t else flete_t)


# Por campo y campaña --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Alquiler:
    campo_id: UUID
    campana_anio: int
    modo: str                                    # uno de margen.CAMPOS
    alquiler: Decimal | None                     # kg por ha o %, según el modo
    cultivo_id: UUID | None                      # el grano en que se pagan los kilos
    cultivo: str | None


def alquileres(conn: psycopg.Connection) -> list[Alquiler]:
    """Lo que rige en cada campo y campaña. Lo que no está, está sin definir."""
    _controlar(conn)
    return [Alquiler(*f) for f in conn.execute(
        """select distinct on (a.campo_id, a.campana_anio) a.campo_id, a.campana_anio, a.modo, coalesce(a.kg_ha, a.pct),
                  a.cultivo_id, c.nombre
             from alquiler_campo a left join cultivo c on c.id = a.cultivo_id
            where a.establecimiento_id = app.establecimiento_id()
            order by a.campo_id, a.campana_anio desc, a.orden desc""").fetchall()]


def guardar_alquiler(conn: psycopg.Connection, campo_id: UUID, *, campana_anio, modo, alquiler=None,
                     cultivo_id: UUID | None = None) -> None:
    """Si el campo es propio o alquilado en esa campaña. Solo el dueño."""
    if not es_dueno(conn):
        raise SinPermiso("Solo el dueño puede cambiar el alquiler de un campo.")
    if isinstance(campana_anio, bool) or not isinstance(campana_anio, int) or not 2000 <= campana_anio <= 2100:
        raise ErrorValidacion("Esa campaña no existe.", "campana")
    if modo not in CAMPOS:
        raise ErrorValidacion("Elegí si el campo es propio o alquilado.", "modo")
    pago = None
    if modo != "propio":
        pago = _mas_que_cero(_a(numero(alquiler, "alquiler", "el alquiler", maximo=RINDE_MAXIMO), 2), "alquiler", "el alquiler")
        if modo == "alquilado_pct" and pago > 100:
            raise ErrorValidacion("El alquiler no puede pasar del 100 %.", "alquiler")
        if modo == "alquilado_kg" and cultivo_id is None:
            raise ErrorValidacion("Elegí en qué grano se paga.", "cultivo_id")
    if conn.execute("select 1 from campo where id = %s", (campo_id,)).fetchone() is None:
        raise NoExiste("El campo no existe.")
    en_kilos = modo == "alquilado_kg"
    with errores_de_la_base(no_existe="Ese cultivo no existe."):
        conn.execute("insert into alquiler_campo (establecimiento_id, campo_id, campana_anio, modo, kg_ha, cultivo_id, pct) "
                     "values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s)",
                     (campo_id, campana_anio, modo, pago if en_kilos else None, cultivo_id if en_kilos else None,
                      None if en_kilos else pago))
