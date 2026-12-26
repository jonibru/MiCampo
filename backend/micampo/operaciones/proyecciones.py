"""Calculadora de margen, «¿Cuánto me deja?» (mejoras de diciembre, punto 2; decisiones D3, D8 y del 24/12/2026).

Una por lote y campaña: cultivo, campaña y ha salen del ciclo en curso. Al cerrar el lote la cuenta guardada queda para mirarla,
con el precio que regía el día del cierre, y no se cambia más (pedido del 24/12/2026). La persona pone tres rindes, el precio, el flete, lo
que falta gastar, la cosecha y el alquiler; lo ya gastado sale de las labores (gastos.py). Se guarda lo que puso, no el
resultado, que se calcula cada vez (margen.py). Es una estimación: no cambia costos ni stock.

El precio y el flete y comisión son del grano: se cambian en cualquier lote y valen para todos (valores.py). La guarda solo
el dueño; la ve quien ve todo, porque es un margen (RB-18).
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones import gastos, valores
from micampo.operaciones.campos import Lote, listar_campos, obtener_lote
from micampo.operaciones.comun import errores_de_la_base, es_dueno, numero, ve_todo
from micampo.operaciones.margen import CAMPOS, Cuenta, kilos_para_pagar
from micampo.operaciones.ordenes import OrdenCargada

SIN_PERMISO = "No tenés permiso para ver los márgenes. Pedile al dueño que te los habilite."
SIN_CULTIVO = "Este lote todavía no tiene cultivo: se le pone al cargar la siembra."
RINDES = ("malo", "normal", "bueno")
RINDE_MAXIMO = Decimal(100000)                   # kg por ha
IMPORTE_MAXIMO = Decimal(9999999)


# Lo que se guarda -----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Datos:
    ciclo_id: UUID
    malo: Decimal                                # los rindes, en kg por ha
    normal: Decimal
    bueno: Decimal
    precio_t: Decimal
    flete_t: Decimal
    gastos_a_mano_ha: Decimal | None             # reemplaza a lo ya gastado y a lo que falta
    falta_gastar_ha: Decimal | None
    cosecha_ha: Decimal
    campo: str                                   # uno de margen.CAMPOS
    alquiler: Decimal | None                     # kg por ha o %, según el campo


def _a(n: Decimal, decimales: int) -> Decimal:
    return n.quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP)


def _vacio(valor) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _importe_o_cero(valor, campo: str, nombre: str, ayuda: str) -> Decimal:
    if _vacio(valor):
        raise ErrorValidacion(f"Falta {nombre}. {ayuda}, poné 0.", campo)
    return _a(numero(valor, campo, nombre, cero=True, maximo=IMPORTE_MAXIMO), 4)


def _mas_que_cero(n: Decimal, campo: str, nombre: str) -> Decimal:
    if n <= 0:                                   # al redondear a los decimales de la base
        raise ErrorValidacion(f"{nombre[:1].upper()}{nombre[1:]} tiene que ser más que cero.", campo)
    return n


def validar_rindes(malo, normal, bueno) -> dict[str, Decimal]:
    """Los tres, en kg por ha, de menor a mayor."""
    r = {k: _a(numero(v, k, f"el rinde {k}", cero=True, maximo=RINDE_MAXIMO), 2)
         for k, v in zip(RINDES, (malo, normal, bueno))}
    if r["malo"] > r["normal"]:
        raise ErrorValidacion("El rinde malo no puede ser más que el normal.", "malo")
    if r["bueno"] < r["normal"]:
        raise ErrorValidacion("El rinde bueno no puede ser menos que el normal.", "bueno")
    return r


def preparar(*, ciclo_id: UUID | None, malo, normal, bueno, precio, flete, cosecha, campo, alquiler=None,
             falta_gastar=None, gastos_a_mano=None) -> Datos:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md)."""
    if ciclo_id is None:
        raise ErrorValidacion("Falta la campaña.", "ciclo_id")
    r = validar_rindes(malo, normal, bueno)
    precio_t = _mas_que_cero(_a(numero(precio, "precio", "el precio de venta", maximo=IMPORTE_MAXIMO), 4), "precio",
                             "el precio de venta")
    flete_t = _importe_o_cero(flete, "flete", "el flete y comisión", "Si no pagás")
    a_mano = falta = None
    if _vacio(gastos_a_mano):
        falta = _importe_o_cero(falta_gastar, "falta_gastar", "lo que queda por gastar", "Si no queda nada")
    else:
        a_mano = _a(numero(gastos_a_mano, "gastos_a_mano", "el gasto por ha", cero=True, maximo=IMPORTE_MAXIMO), 4)
    cosecha_ha = _importe_o_cero(cosecha, "cosecha", "la cosecha", "Si no cuesta nada")
    if campo not in CAMPOS:
        raise ErrorValidacion("Elegí si el campo es propio o alquilado.", "campo")
    pago = None
    if campo != "propio":
        pago = _mas_que_cero(_a(numero(alquiler, "alquiler", "el alquiler"), 2), "alquiler", "el alquiler")
        if campo == "alquilado_pct" and pago > 100:
            raise ErrorValidacion("El alquiler no puede pasar del 100 %.", "alquiler")
        if pago > RINDE_MAXIMO:
            raise ErrorValidacion("El alquiler es demasiado grande.", "alquiler")
    return Datos(ciclo_id, r["malo"], r["normal"], r["bueno"], precio_t, flete_t, a_mano, falta, cosecha_ha, campo, pago)


def guardar(conn: psycopg.Connection, lote_id: UUID, d: Datos, hoy: date) -> None:
    """Guarda la estimación del lote y, si cambiaron, el precio y el flete del grano. Solo el dueño."""
    if not es_dueno(conn):
        raise SinPermiso("Solo el dueño puede guardar la calculadora.")
    ciclo = obtener_lote(conn, lote_id).ciclo
    if ciclo is None or ciclo.cultivo_id is None:
        raise ErrorValidacion(SIN_CULTIVO, codigo="sin_cultivo")
    if ciclo.id != d.ciclo_id:
        raise ErrorValidacion("El cultivo que estabas mirando ya no es el que tiene el lote. Volvé a entrar.",
                              "ciclo_id", codigo="otro_ciclo")
    gasto = gastos.gasto_ciclos(conn, [ciclo.id])[0]
    al_guardar = (gasto.total_ha_usd or 0) if d.gastos_a_mano_ha is None else None
    valores.cambiar_precio_grano(conn, ciclo.cultivo_id, gasto.campana_anio or gastos.campana_actual(hoy),
                                 d.precio_t, d.flete_t)
    fila = {"ciclo_id": ciclo.id, "rinde_malo": d.malo, "rinde_normal": d.normal, "rinde_bueno": d.bueno,
            "gastos_a_mano_usd_ha": d.gastos_a_mano_ha, "falta_gastar_usd_ha": d.falta_gastar_ha,
            "gastado_al_guardar_usd_ha": al_guardar, "cosecha_usd_ha": d.cosecha_ha, "campo": d.campo,
            "alquiler_kg_ha": d.alquiler if d.campo == "alquilado_kg" else None,
            "alquiler_pct": d.alquiler if d.campo == "alquilado_pct" else None}
    with errores_de_la_base():
        conn.execute(
            f"insert into proyeccion (establecimiento_id, {', '.join(fila)}) "
            f"values (app.establecimiento_id(), {', '.join(['%s'] * len(fila))}) "
            "on conflict (establecimiento_id, ciclo_id) do update set "
            + ", ".join(f"{c} = excluded.{c}" for c in fila if c != "ciclo_id"), tuple(fila.values()))


# Leer -----------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Guardada:
    malo: Decimal
    normal: Decimal
    bueno: Decimal
    gastos_a_mano_ha: Decimal | None
    falta_gastar_ha: Decimal | None
    gastado_al_guardar_ha: Decimal | None
    cosecha_ha: Decimal
    campo: str
    alquiler: Decimal | None


@dataclass(frozen=True)
class Escenario:
    nombre: str                                  # uno de RINDES
    rinde: Decimal
    por_ha: Decimal
    del_lote: Decimal


@dataclass(frozen=True)
class Resultado:
    escenarios: list[Escenario]                  # malo, normal y bueno
    para_no_perder: Decimal | None               # None: no hay rinde que alcance

    @property
    def normal(self) -> Escenario:
        return self.escenarios[1]


@dataclass(frozen=True)
class Calculadora:
    lote_id: UUID
    lote: str
    campo: str
    ciclo_id: UUID
    ciclo: str                                   # "Soja 2026/27"
    cultivo_id: UUID
    cultivo: str
    campana_anio: int
    ha: Decimal                                  # limpias del ciclo
    gastado_ha: Decimal                          # de las labores cargadas
    incompletas: int                             # labores con el costo incompleto: el gasto puede ser mayor
    precio_t: Decimal | None
    flete_t: Decimal | None
    guardada: Guardada | None
    cerrado: date | None = None                  # cuándo se cerró el ciclo; None si sigue en curso

    @property
    def cuenta(self) -> Cuenta | None:
        """None si todavía no se guardó nada."""
        g = self.guardada
        if g is None or self.precio_t is None or self.flete_t is None:
            return None
        gasto = g.gastos_a_mano_ha if g.gastos_a_mano_ha is not None else self.gastado_ha + g.falta_gastar_ha
        return Cuenta(self.precio_t, self.flete_t, gasto, g.cosecha_ha, g.campo, g.alquiler)

    @property
    def resultado(self) -> Resultado | None:
        cuenta, g = self.cuenta, self.guardada
        if cuenta is None:
            return None
        return Resultado([Escenario(n, r, cuenta.por_ha(r), cuenta.del_lote(r, self.ha))
                          for n, r in zip(RINDES, (g.malo, g.normal, g.bueno))], cuenta.para_no_perder())

    @property
    def cargado_despues(self) -> Decimal | None:
        """Lo que se cargó por ha desde que se guardó: puede estar contado también en lo que faltaba gastar."""
        g = self.guardada
        if g is None or not g.falta_gastar_ha:
            return None
        nuevo = self.gastado_ha - g.gastado_al_guardar_ha
        return nuevo if nuevo > 0 else None


@dataclass(frozen=True)
class Lista:
    lotes: list[Calculadora]                     # por grano, campo y lote
    sin_cultivo: list[Lote]
    cerrados: list[Calculadora]                  # las guardadas de ciclos ya cerrados, primero el último que se cerró


def _controlar(conn: psycopg.Connection) -> None:
    if not ve_todo(conn):
        raise SinPermiso(SIN_PERMISO)


def _armar(conn: psycopg.Connection, ciclos: list[UUID]) -> list[Calculadora]:
    """La calculadora de cada ciclo con cultivo, en el orden en que vienen."""
    guardadas = {f[0]: Guardada(*f[1:]) for f in conn.execute(
        "select ciclo_id, rinde_malo, rinde_normal, rinde_bueno, gastos_a_mano_usd_ha, falta_gastar_usd_ha, "
        "gastado_al_guardar_usd_ha, cosecha_usd_ha, campo, coalesce(alquiler_kg_ha, alquiler_pct) from proyeccion "
        "where establecimiento_id = app.establecimiento_id() and ciclo_id = any(%s)", (ciclos,)).fetchall()}
    precios = valores.precios_del_grano(conn)
    al_cierre = valores.precios_al_cierre(conn, ciclos)
    sin_precio = valores.PrecioGrano(None, None)
    return [Calculadora(g.lote_id, g.lote, g.campo, g.ciclo_id, g.ciclo, g.cultivo_id, g.cultivo, g.campana_anio, g.ha_limpias,
                        g.total_ha_usd or Decimal(0), g.incompletas, (p := al_cierre.get(g.ciclo_id, sin_precio) if g.fecha_cierre
                                                         else precios.get(g.cultivo_id, sin_precio)).precio_t,
                        p.flete_t, guardadas.get(g.ciclo_id), g.fecha_cierre) for g in gastos.gasto_ciclos(conn, ciclos)]


def calculadora(conn: psycopg.Connection, lote_id: UUID) -> Calculadora | None:
    """La del ciclo en curso. None si el lote todavía no tiene cultivo."""
    _controlar(conn)
    lote = obtener_lote(conn, lote_id)
    return _armar(conn, [lote.ciclo.id])[0] if lote.ciclo and lote.ciclo.cultivo_id else None


def calculadoras(conn: psycopg.Connection) -> Lista:
    """Las de todos los lotes que tienen cultivo, juntas por grano, los lotes que todavía no tienen y las
    cuentas guardadas de los ciclos ya cerrados."""
    _controlar(conn)
    lotes = [l for c in listar_campos(conn) for l in c.lotes]
    con = [l for l in lotes if l.ciclo and l.ciclo.cultivo_id]
    cerrados = [f[0] for f in conn.execute(
        """select c.id from proyeccion p join ciclo c on c.id = p.ciclo_id join lote l on l.id = c.lote_id
            where p.establecimiento_id = app.establecimiento_id() and c.estado = 'cerrado'
            order by c.fecha_cierre desc, l.nombre, c.id""").fetchall()]
    return Lista(sorted(_armar(conn, [l.ciclo.id for l in con]), key=lambda x: (x.cultivo, -x.campana_anio)),
                 [l for l in lotes if not (l.ciclo and l.ciclo.cultivo_id)], _armar(conn, cerrados))


# Con qué se paga una orden del plaguero -------------------------------------------------------------------------------

@dataclass(frozen=True)
class ParaPagar:
    costo_ha: Decimal | None                     # productos más el servicio; None si falta algún precio
    kg_ha: Decimal | None                        # los kilos por ha que la pagan
    grano: str
    falta: list[str]                             # "el precio de Glifosato"


def para_pagar(conn: psycopg.Connection, o: OrdenCargada, hoy: date) -> ParaPagar | None:
    """Cuántos kilos por ha hay que sacar para pagar la labor de esta orden, con los precios de hoy. None si no se puede
    decir: la persona no ve márgenes (RB-18), la orden ya se hizo o el lote no tiene cultivo."""
    if o.estado == "hecha" or not ve_todo(conn):
        return None
    c = calculadora(conn, o.lote_id)
    if c is None:
        return None
    precios = dict(conn.execute("select id, precio_promedio_usd from producto where id = any(%s)",
                                ([i.producto_id for i in o.insumos],)).fetchall())
    servicio = valores.valor_de_labor(conn, f"pulverizacion_{o.equipo}", hoy)
    falta = [f"el precio de {i.producto}" for i in o.insumos if precios.get(i.producto_id) is None]
    if servicio is None:
        falta.append(f"el valor de referencia del {o.equipo}")
    costo = None if falta else servicio + sum(i.dosis_ha * precios[i.producto_id] for i in o.insumos)
    if c.precio_t is None or c.flete_t is None:
        falta.append(f"el precio de venta de {c.cultivo.lower()}")
    pct = c.guardada.alquiler if c.guardada and c.guardada.campo == "alquilado_pct" else None
    kg = None if falta else kilos_para_pagar(costo, c.precio_t, c.flete_t, pct)
    return ParaPagar(costo and _a(costo, 2), kg, c.cultivo, falta)
