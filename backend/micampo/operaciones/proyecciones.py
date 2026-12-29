"""Calculadora de margen, «¿Cuánto me deja?» (mejoras de diciembre, punto 2; decisiones D3, D8, del 24 y del 26/12/2026; RF-47).

Por lote y campaña hay dos cuentas; cultivo, campaña y ha salen del ciclo:

  * Con los datos del lote: nadie escribe nada. El precio, el flete, los rindes, la cosecha y el gasto total por ha son los de
    referencia del cultivo (referencias.py), y el alquiler, el del campo en esa campaña. Lo que falta gastar es el gasto total
    menos lo ya gastado, y baja solo con cada labor. Si falta algún dato no se da un margen: se dice qué falta.
  * Hecha a mano: lo que puso el dueño, con su propio precio y flete. Vale solo para esa cuenta.

La que se muestra primero es la de los datos del lote; si no está completa, la hecha a mano. Al cerrar el lote quedan para
mirarlas, con los valores que regían el día del cierre. Se guarda lo que se puso, no el resultado, que se calcula cada vez
(margen.py). Es una estimación: no cambia costos ni stock. La guarda solo el dueño; la ve quien ve todo, porque es un margen
(RB-18).
"""
from dataclasses import dataclass, field, replace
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
NOMBRE_RINDE = {"malo": "bajo", "normal": "normal", "bueno": "bueno"}          # cómo se le dice a la persona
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
    r = {k: _a(numero(v, k, f"el rinde {NOMBRE_RINDE[k]}", cero=True, maximo=RINDE_MAXIMO), 2)
         for k, v in zip(RINDES, (malo, normal, bueno))}
    if r["malo"] > r["normal"]:
        raise ErrorValidacion("El rinde bajo no puede ser más que el normal.", "malo")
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


def guardar(conn: psycopg.Connection, lote_id: UUID, d: Datos) -> None:
    """Guarda la cuenta hecha a mano del lote. No cambia los valores de referencia. Solo el dueño."""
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
    fila = {"ciclo_id": ciclo.id, "rinde_malo": d.malo, "rinde_normal": d.normal, "rinde_bueno": d.bueno,
            "precio_usd_t": d.precio_t, "flete_comision_usd_t": d.flete_t,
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
    precio_t: Decimal | None                     # None en las de antes del 26/12/2026: vale el del grano
    flete_t: Decimal | None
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
class Estimacion:
    cuenta: Cuenta
    rindes: tuple[Decimal, Decimal, Decimal]     # malo, normal y bueno
    ha: Decimal
    a_mano: bool

    @property
    def normal(self) -> Decimal:
        return self.rindes[1]

    @property
    def resultado(self) -> Resultado:
        return Resultado([Escenario(n, r, self.cuenta.por_ha(r), self.cuenta.del_lote(r, self.ha))
                          for n, r in zip(RINDES, self.rindes)], self.cuenta.para_no_perder())


@dataclass(frozen=True)
class DatosDelLote:
    """Lo que se sabe sin escribir nada. None: sin cargar."""
    campo_id: UUID
    malo: Decimal | None
    normal: Decimal | None
    bueno: Decimal | None
    cosecha_ha: Decimal | None
    gasto_total_ha: Decimal | None               # sin la cosecha ni el alquiler
    precio_t: Decimal | None
    precio_desde: date | None
    flete_t: Decimal | None
    modo: str | None                             # uno de margen.CAMPOS; None: sin definir
    alquiler: Decimal | None                     # kg por ha (la parte de este cultivo) o %, según el modo
    alquiler_cultivo_id: UUID | None             # el grano en que se pagan los kilos
    alquiler_cultivo: str | None
    alquiler_precio_t: Decimal | None            # el precio de ese grano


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
    datos: DatosDelLote
    guardada: Guardada | None                    # la hecha a mano
    cerrado: date | None = None                  # cuándo se cerró el ciclo; None si sigue en curso
    pendientes: list[gastos.Pendiente] = field(default_factory=list)          # qué le falta a cada una; el embolsado no está
    embolsado_usd: Decimal = Decimal(0)          # de todo el lote; ya está sumado en lo gastado

    def con_precio(self, precio_t: Decimal) -> "Calculadora":
        """La misma cuenta con otro precio de venta, para probar: no guarda nada."""
        return replace(self, datos=replace(self.datos, precio_t=precio_t),
                       guardada=self.guardada and replace(self.guardada, precio_t=precio_t,
                                                          flete_t=self.datos.flete_t if self.guardada.precio_t is None else self.guardada.flete_t))

    @property
    def en_otro_grano(self) -> bool:
        return self.datos.modo == "alquilado_kg" and self.datos.alquiler_cultivo_id != self.cultivo_id

    @property
    def alquiler_usd_ha(self) -> Decimal | None:
        """Lo que valen los kilos del alquiler cuando se paga en otro grano: a su último precio, sin descontar flete. En el
        mismo grano no se pasan a dólares: se restan del rinde."""
        d = self.datos
        return d.alquiler * d.alquiler_precio_t / 1000 if self.en_otro_grano and d.alquiler_precio_t is not None else None

    @property
    def falta_gastar_ha(self) -> Decimal | None:
        """Lo que queda hasta el gasto total de referencia. En un lote cerrado ya no se gasta más."""
        if self.cerrado:
            return Decimal(0)
        total = self.datos.gasto_total_ha
        return None if total is None else max(total - self.gastado_ha, Decimal(0))

    @property
    def faltan(self) -> list[str]:
        """Los datos sin los que no se puede dar un margen, con las claves de FALTA."""
        d = self.datos
        return [clave for clave, esta in (
            ("precio", d.precio_t is not None), ("flete", d.flete_t is not None), ("rindes", d.normal is not None),
            ("gasto_total", self.falta_gastar_ha is not None), ("cosecha", d.cosecha_ha is not None),
            ("alquiler", d.modo is not None),
            ("precio_alquiler", not self.en_otro_grano or self.alquiler_usd_ha is not None)) if not esta]

    @property
    def con_datos(self) -> Estimacion | None:
        if self.faltan:
            return None
        d, otro = self.datos, self.alquiler_usd_ha
        gastos_ha = self.gastado_ha + self.falta_gastar_ha + (otro or 0)
        cuenta = (Cuenta(d.precio_t, d.flete_t, gastos_ha, d.cosecha_ha, "propio") if self.en_otro_grano else
                  Cuenta(d.precio_t, d.flete_t, gastos_ha, d.cosecha_ha, d.modo, d.alquiler))
        return Estimacion(cuenta, (d.malo, d.normal, d.bueno), self.ha, a_mano=False)

    @property
    def a_mano(self) -> Estimacion | None:
        """None si no se guardó ninguna."""
        g = self.guardada
        if g is None:
            return None
        precio_t, flete_t = (g.precio_t, g.flete_t) if g.precio_t is not None else (self.datos.precio_t, self.datos.flete_t)
        if precio_t is None or flete_t is None:
            return None
        gasto = g.gastos_a_mano_ha if g.gastos_a_mano_ha is not None else self.gastado_ha + g.falta_gastar_ha
        return Estimacion(Cuenta(precio_t, flete_t, gasto, g.cosecha_ha, g.campo, g.alquiler), (g.malo, g.normal, g.bueno),
                          self.ha, a_mano=True)

    @property
    def estimacion(self) -> Estimacion | None:
        """La que se muestra: con los datos del lote o, si les falta algo, la hecha a mano."""
        return self.con_datos or self.a_mano

    @property
    def alquiler_pct(self) -> Decimal | None:
        """La parte de lo cosechado que se lleva el dueño del campo: la del campo o, sin definir, la de la cuenta a mano."""
        d, g = self.datos, self.guardada
        if d.modo is not None:
            return d.alquiler if d.modo == "alquilado_pct" else None
        return g.alquiler if g and g.campo == "alquilado_pct" else None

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
    cerrados: list[Calculadora]                  # las de ciclos ya cerrados que tienen cuenta, primero el último


def _controlar(conn: psycopg.Connection) -> None:
    if not ve_todo(conn):
        raise SinPermiso(SIN_PERMISO)


# La fila que rige; en un ciclo cerrado, la que regía ese día. Si la primera se cargó después (un cierre con fecha anterior), esa.
_LA_QUE_RIGE = ("order by x.vigente_desde > h.hasta, case when x.vigente_desde <= h.hasta then x.orden end desc, x.orden "
                "limit 1")


def _valor(concepto: str, cultivo: str) -> str:
    return (f"(select x.valor, x.vigente_desde from valor_referencia x where x.establecimiento_id = c.establecimiento_id "
            f"and x.concepto = '{concepto}' and x.cultivo_id = {cultivo} and x.archivado_en is null {_LA_QUE_RIGE})")


def _datos_de_los_lotes(conn: psycopg.Connection, ciclos: list[UUID]) -> dict[UUID, DatosDelLote]:
    """El alquiler es de la campaña, así que rige siempre el último que se cargó. En kilos se paga una sola vez: si el lote tuvo más
    de un cultivo en esa campaña, a cada uno le toca una parte igual (decisión del dueño del 29/12/2026). Va por ha del ciclo, para
    que entre todos sumen el del lote aunque cambien las ha."""
    return {f[0]: DatosDelLote(*f[1:]) for f in conn.execute(
        f"""select c.id, l.campo_id, coalesce(r.rinde_malo, k.rinde_malo), coalesce(r.rinde_normal, k.rinde_normal),
                   coalesce(r.rinde_bueno, k.rinde_bueno), coalesce(r.cosecha_usd_ha, k.cosecha_usd_ha),
                   r.gasto_total_usd_ha, p.valor, p.vigente_desde, coalesce(f.valor, k.flete_comision_usd_t),
                   a.modo, coalesce(round(a.kg_ha * s.ha / nullif(s.cultivos * c.ha_limpias, 0), 2), a.kg_ha, a.pct), a.cultivo_id, ka.nombre, pa.valor
              from ciclo c join lote l on l.id = c.lote_id join cultivo k on k.id = c.cultivo_id
              cross join lateral (select coalesce(c.fecha_cierre, 'infinity') hasta) h
              left join lateral (select * from referencia_cultivo x where x.establecimiento_id = c.establecimiento_id
                                    and x.cultivo_id = c.cultivo_id {_LA_QUE_RIGE}) r on true
              left join lateral {_valor("precio_grano", "c.cultivo_id")} p on true
              left join lateral {_valor("flete_comision", "c.cultivo_id")} f on true
              left join lateral (select * from alquiler_campo x where x.establecimiento_id = c.establecimiento_id
                                    and x.campo_id = l.campo_id and x.campana_anio = c.campana_anio
                                  order by x.orden desc limit 1) a on true
              cross join lateral (select count(*) cultivos, max(x.ha_limpias) ha from ciclo x
                                   where x.establecimiento_id = c.establecimiento_id and x.lote_id = c.lote_id
                                     and x.campana_anio = c.campana_anio) s
              left join cultivo ka on ka.id = a.cultivo_id
              left join lateral {_valor("precio_grano", "a.cultivo_id")} pa on true
             where c.establecimiento_id = app.establecimiento_id() and c.id = any(%s)""", (ciclos,)).fetchall()}


def _armar(conn: psycopg.Connection, ciclos: list[UUID]) -> list[Calculadora]:
    """La calculadora de cada ciclo con cultivo, en el orden en que vienen."""
    guardadas = {f[0]: Guardada(*f[1:]) for f in conn.execute(
        "select ciclo_id, rinde_malo, rinde_normal, rinde_bueno, precio_usd_t, flete_comision_usd_t, gastos_a_mano_usd_ha, "
        "falta_gastar_usd_ha, gastado_al_guardar_usd_ha, cosecha_usd_ha, campo, coalesce(alquiler_kg_ha, alquiler_pct) "
        "from proyeccion where establecimiento_id = app.establecimiento_id() and ciclo_id = any(%s)", (ciclos,)).fetchall()}
    datos = _datos_de_los_lotes(conn, ciclos)
    return [Calculadora(g.lote_id, g.lote, g.campo, g.ciclo_id, g.ciclo, g.cultivo_id, g.cultivo, g.campana_anio, g.ha_limpias,
                        g.total_ha_usd or Decimal(0), g.incompletas, datos[g.ciclo_id], guardadas.get(g.ciclo_id),
                        g.fecha_cierre, g.pendientes, g.embolsado_usd) for g in gastos.gasto_ciclos(conn, ciclos)]


def calculadora(conn: psycopg.Connection, lote_id: UUID) -> Calculadora | None:
    """La del ciclo en curso. None si el lote todavía no tiene cultivo."""
    _controlar(conn)
    lote = obtener_lote(conn, lote_id)
    return _armar(conn, [lote.ciclo.id])[0] if lote.ciclo and lote.ciclo.cultivo_id else None


def calculadora_del_ciclo(conn: psycopg.Connection, ciclo_id: UUID) -> Calculadora:
    """La de un ciclo sembrado, también si ya se cerró."""
    _controlar(conn)
    return _armar(conn, [ciclo_id])[0]


def calculadoras_de_ciclos(conn: psycopg.Connection, ciclos: list[UUID]) -> list[Calculadora]:
    """Las de esos ciclos sembrados, abiertos o cerrados, tengan o no todos los datos para la cuenta."""
    _controlar(conn)
    return _armar(conn, ciclos)


def calculadoras(conn: psycopg.Connection) -> Lista:
    """Las de todos los lotes que tienen cultivo, juntas por grano, los lotes que todavía no tienen y las de los
    ciclos ya cerrados que tienen cuenta."""
    _controlar(conn)
    lotes = [l for c in listar_campos(conn) for l in c.lotes]
    con = [l for l in lotes if l.ciclo and l.ciclo.cultivo_id]
    cerrados = [f[0] for f in conn.execute(
        """select c.id from ciclo c join lote l on l.id = c.lote_id
            where c.establecimiento_id = app.establecimiento_id() and c.estado = 'cerrado' and c.cultivo_id is not null
            order by c.fecha_cierre desc, l.nombre, c.id""").fetchall()]
    return Lista(sorted(_armar(conn, [l.ciclo.id for l in con]), key=lambda x: (x.cultivo, -x.campana_anio)),
                 [l for l in lotes if not (l.ciclo and l.ciclo.cultivo_id)],
                 [c for c in _armar(conn, cerrados) if c.estimacion])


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
    d = c.datos
    if d.precio_t is None or d.flete_t is None:
        falta.append(f"el precio de venta de {c.cultivo.lower()}")
    kg = None if falta else kilos_para_pagar(costo, d.precio_t, d.flete_t, c.alquiler_pct)
    return ParaPagar(costo and _a(costo, 2), kg, c.cultivo, falta)
