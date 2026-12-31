"""Órdenes de trabajo para el plaguero (mejoras de diciembre, punto B; decisiones D1 y D6 del 23/12/2026).

"Armame la orden para Las 80 con el mosquito: glifosato 2,5, sulfentrazone 1 y aceite 1." La orden dice qué va en cada
tachada (tachadas.py), se manda por WhatsApp o en PDF (orden_pdf.py) y queda pendiente. No mueve stock ni costos. Cuando
el plaguero termina se marca como hecha: eso carga la labor por la operación de siempre, en la misma transacción. El
estado sale de la labor, así que anularla devuelve la orden a pendiente.

Las arman, las ven y las marcan el dueño y el encargado: no tienen importes (RB-18). No se editan: se anulan y se hace
otra (RN-09).
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import cached_property
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones import labores as op_labores
from micampo.operaciones.campos import obtener_campo, obtener_lote
from micampo.operaciones.comun import errores_de_la_base, es_dueno, numero, numero_legible
from micampo.operaciones.productos import agregar_desde_catalogo
from micampo.operaciones.tachadas import Pedida, Tachadas, calcular, partes, repartir, resumen
from micampo.operaciones.ubicacion import Ubicacion

EQUIPOS = ("mosquito", "dron")
NOMBRE_EQUIPO = {"mosquito": "Mosquito", "dron": "Dron contratado"}
MAX_PRODUCTOS = 12                               # la orden tiene que entrar en una hoja
_MAXIMO = Decimal("99999999")
_NO_EXISTE = "La orden no existe o ya está anulada."


# Tanque y caldo de cada equipo --------------------------------------------------------------------------------------

@dataclass(frozen=True)
class TanqueCaldo:
    tanque_l: Decimal
    caldo_l_ha: Decimal


def _litros(valor, campo: str, nombre: str) -> Decimal:
    n = numero(valor, campo, nombre, maximo=_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if n <= 0:                                   # la base los guarda con 2 decimales
        raise ErrorValidacion(f"{nombre[:1].upper()}{nombre[1:]} tiene que ser más que cero.", campo)
    return n


def equipos(conn: psycopg.Connection) -> dict[str, TanqueCaldo]:
    """El tanque y el caldo que cargó el dueño para cada equipo. El que no está, todavía no se cargó."""
    return {f[0]: TanqueCaldo(*f[1:]) for f in conn.execute(
        "select distinct on (equipo) equipo, tanque_l, caldo_l_ha from equipo_pulverizador "
        "where establecimiento_id = app.establecimiento_id() order by equipo, orden desc").fetchall()}


def guardar_equipo(conn: psycopg.Connection, equipo: str, tanque, caldo, prefijo: str = "") -> None:
    """Cambia el tanque y el caldo que se proponen en las órdenes nuevas. Solo el dueño; no cambia las ya hechas.
    prefijo: dónde viene en el pedido, para marcar el dato que falla ("equipos.0.")."""
    if equipo not in EQUIPOS:
        raise ErrorValidacion("Ese equipo no existe.", f"{prefijo}equipo")
    datos = _litros(tanque, f"{prefijo}tanque", "el tanque"), _litros(caldo, f"{prefijo}caldo", "el caldo")
    try:
        with errores_de_la_base():
            conn.execute("insert into equipo_pulverizador (establecimiento_id, equipo, tanque_l, caldo_l_ha) "
                         "values (app.establecimiento_id(), %s, %s, %s)", (equipo, *datos))
    except SinPermiso:
        raise SinPermiso("Solo el dueño puede cambiar el tanque y el caldo.") from None


# Armar ----------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class InsumoOrden:
    producto_id: UUID | None                     # uno de los dos: propio, o del catálogo (se copia al guardar, RN-30)
    catalogo_id: UUID | None
    dosis_ha: Decimal | None                     # en la unidad del producto: litros o kilos
    por_tachada: Decimal | None = None           # en vez de la dosis: cuánto va en cada una
    envase: str | None = None                    # si se dijo en bolsas o bidones, y cuánto trae cada uno
    envase_trae: Decimal | None = None


ENVASES = {"bolsa": ("bolsa", "bolsas", "media bolsa"), "bidon": ("bidón", "bidones", "medio bidón")}


@dataclass(frozen=True)
class DatosOrden:
    fecha: date
    lote_id: UUID
    ha: Decimal | None                           # None: las limpias del lote
    equipo: str
    tanque_l: Decimal | None                     # con las tachadas dichas, los dos pueden faltar
    caldo_l_ha: Decimal | None
    insumos: list[InsumoOrden]
    tachadas: list[Pedida] | None = None         # «2 de 55»; None: las que salen del tanque y el caldo


def preparar_insumo(n: int, producto_id: UUID | None, catalogo_id: UUID | None, dosis_ha=None, *, por_tachada=None,
                    envase: str | None = None, envase_trae=None) -> InsumoOrden:
    """La dosis por ha o, en su lugar, cuánto va en cada tachada: con envase, cuántas bolsas o bidones y cuánto trae cada uno."""
    c = f"insumos.{n}"
    if (producto_id is None) == (catalogo_id is None):
        raise ErrorValidacion("Falta el producto.", f"{c}.producto_id")
    if por_tachada is not None:
        if dosis_ha is not None:
            raise ErrorValidacion("Va la dosis por ha o lo que lleva cada tachada, no las dos.", f"{c}.dosis_ha")
        cuanto = numero(por_tachada, f"{c}.por_tachada", "lo que va en cada tachada", maximo=_MAXIMO)
        if envase is not None:
            if envase not in ENVASES:
                raise ErrorValidacion("Ese envase no existe.", f"{c}.envase")
            envase_trae = numero(envase_trae, f"{c}.envase_trae", "lo que trae el envase", maximo=_MAXIMO).quantize(Decimal("0.001"), ROUND_HALF_UP)
            if envase_trae <= 0:
                raise ErrorValidacion("Lo que trae el envase tiene que ser más que cero.", f"{c}.envase_trae")
            cuanto *= envase_trae
        cuanto = cuanto.quantize(Decimal("0.0001"), ROUND_HALF_UP)
        if not 0 < cuanto <= _MAXIMO:
            raise ErrorValidacion("Lo que va en cada tachada tiene que ser más que cero." if cuanto <= 0 else "Algún número es demasiado grande.",
                                  f"{c}.por_tachada")
        return InsumoOrden(producto_id, catalogo_id, None, cuanto, envase, envase_trae if envase else None)
    dosis = numero(dosis_ha, f"{c}.dosis_ha", "la dosis por ha", maximo=_MAXIMO)
    dosis = dosis.quantize(Decimal("0.0001"), ROUND_HALF_UP)
    if dosis <= 0:
        raise ErrorValidacion("La dosis por ha tiene que ser más que cero.", f"{c}.dosis_ha")
    return InsumoOrden(producto_id, catalogo_id, dosis)


def preparar_orden(*, hoy: date, lote_id: UUID | None, ha, equipo: str | None, tanque, caldo,
                   insumos: list[InsumoOrden], tachadas: list[tuple] | None = None) -> DatosOrden:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md). La orden lleva la fecha de hoy.
    tachadas: (cuántas, de cuántas ha), con None en lo que no se dijo."""
    if lote_id is None:
        raise ErrorValidacion("Falta el lote.", "lote_id")
    if ha is not None:
        ha = numero(ha, "ha", "las ha", maximo=_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
        if ha <= 0:
            raise ErrorValidacion("Las ha tienen que ser más que cero.", "ha")
    if equipo not in EQUIPOS:
        raise ErrorValidacion("Elegí con qué se aplica.", "equipo")
    if tachadas:
        tachadas = [_pedida(n, *t) for n, t in enumerate(tachadas)]
    tanque = None if tachadas and tanque is None else _litros(tanque, "tanque", "el tanque")
    caldo = None if tachadas and caldo is None else _litros(caldo, "caldo", "el caldo")
    if not insumos:
        raise ErrorValidacion("Agregá al menos un producto.", "insumos")
    if len(insumos) > MAX_PRODUCTOS:
        raise ErrorValidacion(f"Una orden lleva hasta {MAX_PRODUCTOS} productos.", "insumos")
    return DatosOrden(hoy, lote_id, ha, equipo, tanque, caldo, list(insumos), tachadas or None)


def _pedida(n: int, cuantas, cada) -> Pedida:
    if cuantas is not None:
        cuantas = numero(cuantas, f"tachadas.{n}.cantidad", "la cantidad de tachadas", maximo=_MAXIMO)
        if cuantas != int(cuantas):
            raise ErrorValidacion("La cantidad de tachadas tiene que ser un número entero.", f"tachadas.{n}.cantidad")
        cuantas = int(cuantas)
    if cada is not None:
        cada = numero(cada, f"tachadas.{n}.ha", "las ha de la tachada", maximo=_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return cuantas, cada


def _litros_con_tachadas(conn: psycopg.Connection, datos: DatosOrden, mayor: Decimal) -> tuple[Decimal | None, Decimal | None]:
    """El tanque y el caldo cuando se dijeron las tachadas. El caldo dicho tiene que entrar en el tanque. Si no se dijo, va el
    de siempre de ese equipo si entra; si no entra, queda sin poner y es el tanque lleno en la tachada más grande."""
    propio = equipos(conn).get(datos.equipo)
    tanque, caldo = datos.tanque_l or (propio and propio.tanque_l), datos.caldo_l_ha
    if caldo and tanque and caldo * mayor > tanque * Decimal("1.01"):     # «54,55 l/ha» para llenar 3.000 en 55 ha vale
        raise ErrorValidacion(f"En una tachada de {numero_legible(mayor)} ha van {numero_legible(caldo * mayor)} litros de caldo "
                              f"y el tanque es de {numero_legible(tanque)}.", "tachadas", codigo="tanque_chico")
    if not caldo and propio and (not tanque or propio.caldo_l_ha * mayor <= tanque):
        caldo = propio.caldo_l_ha
    return tanque, caldo


def ha_limpias(conn: psycopg.Connection, lote_id: UUID) -> Decimal:
    """Las del ciclo en curso o, si el lote no tiene ninguno, las del lote."""
    try:
        lote = obtener_lote(conn, lote_id)
    except NoExiste:
        raise NoExiste("El lote no existe.", "lote_id") from None
    return lote.ciclo.ha_limpias if lote.ciclo else lote.ha_limpias


def cargar_orden(conn: psycopg.Connection, datos: DatosOrden) -> UUID:
    """Guarda la orden con sus productos. Si es del dueño y ese equipo todavía no tiene tanque y caldo, quedan los de
    esta orden para las próximas."""
    limpias = ha_limpias(conn, datos.lote_id)
    ha = datos.ha if datos.ha is not None else limpias
    if ha > limpias:
        raise ErrorValidacion(f"El lote tiene {numero_legible(limpias)} ha limpias.", "ha", codigo="ha_de_mas")
    tachadas, tanque, caldo = None, datos.tanque_l, datos.caldo_l_ha
    if datos.tachadas:
        tachadas = repartir(ha, datos.tachadas)
        tanque, caldo = _litros_con_tachadas(conn, datos, max(tachadas))
    cuantas = calcular(ha, tanque, caldo, [], tachadas).cantidad
    with errores_de_la_base():
        orden_id = conn.execute(
            "insert into orden_trabajo (establecimiento_id, lote_id, fecha, ha, equipo, tanque_l, caldo_l_ha) "
            "values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s) returning id",
            (datos.lote_id, datos.fecha, ha, datos.equipo, tanque, caldo)).fetchone()[0]
        for n, cada in enumerate(dict.fromkeys(tachadas or []), 1):
            conn.execute("insert into orden_tachada (establecimiento_id, orden_id, posicion, cantidad, ha) "
                         "values (app.establecimiento_id(), %s, %s, %s, %s)", (orden_id, n, tachadas.count(cada), cada))
    for n, i in enumerate(datos.insumos):
        try:
            producto_id = i.producto_id or agregar_desde_catalogo(conn, i.catalogo_id)
        except ErrorValidacion as e:             # no está en el catálogo
            e.campo = e.campo or f"insumos.{n}.catalogo_id"
            raise
        campo = f"insumos.{n}.producto_id"
        with errores_de_la_base(no_existe="El producto no existe.", campo=campo, campo_duplicado=campo,
                                duplicado="Ese producto ya está en la orden."):
            dosis = i.dosis_ha if i.por_tachada is None else max(
                (i.por_tachada * cuantas / ha).quantize(Decimal("0.0001"), ROUND_HALF_UP), Decimal("0.0001"))
            conn.execute("insert into orden_insumo (establecimiento_id, orden_id, producto_id, dosis_ha, posicion, por_tachada, envase, "
                         "envase_trae) values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s)",
                         (orden_id, producto_id, dosis, n + 1, i.por_tachada, i.envase, i.envase_trae))
    _ = obtener_orden(conn, orden_id).tachadas   # rechaza los productos que no entran en el caldo
    if datos.tanque_l and datos.caldo_l_ha and es_dueno(conn) and datos.equipo not in equipos(conn):
        guardar_equipo(conn, datos.equipo, datos.tanque_l, datos.caldo_l_ha)
    return orden_id


def lo_que_trae(conn: psycopg.Connection, producto_id: UUID, envase: str) -> Decimal | None:
    """Los kilos o litros de la bolsa o el bidón de ese producto, según la última orden que lo dijo."""
    fila = conn.execute(
        "select i.envase_trae from orden_insumo i join orden_trabajo o on o.id = i.orden_id "
        "where o.establecimiento_id = app.establecimiento_id() and o.anulada_en is null and i.producto_id = %s and i.envase = %s "
        "order by o.numero desc limit 1", (producto_id, envase)).fetchone()
    return fila[0] if fila else None


# Leer -----------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class InsumoDeOrden:
    producto_id: UUID
    producto: str
    unidad: str                                  # 'l' o 'kg'
    dosis_ha: Decimal                            # si se dijo por tachada, la que resulta
    por_tachada: Decimal | None = None
    envase: str | None = None
    envase_trae: Decimal | None = None

    @property
    def envases(self) -> str | None:
        """Cuántos van en cada tachada: «1 bolsa», «2 bidones»."""
        if self.envase is None:
            return None
        uno, varios, medio = ENVASES[self.envase]
        n = (self.por_tachada / self.envase_trae).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return medio if n == Decimal("0.5") else f"{numero_legible(n)} {uno if n == 1 else varios}"


@dataclass(frozen=True)
class OrdenCargada:
    id: UUID
    numero: int
    fecha: date
    establecimiento: str
    lote_id: UUID
    lote: str
    campo: str
    ha: Decimal
    equipo: str
    tanque_l: Decimal | None
    caldo_l_ha: Decimal | None
    labor_id: UUID | None                        # la labor vigente con la que se hizo
    labor_fecha: date | None
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool
    tachadas_ha: list[Decimal] | None            # None: salen del tanque y el caldo
    insumos: list[InsumoDeOrden]

    @property
    def nombre(self) -> str:
        return f"Orden {self.numero:03d}"

    @property
    def estado(self) -> str:
        return "hecha" if self.labor_id else "pendiente"

    @cached_property
    def tachadas(self) -> Tachadas:
        return calcular(self.ha, self.tanque_l, self.caldo_l_ha, [(i.unidad, i.dosis_ha, i.por_tachada) for i in self.insumos],
                        self.tachadas_ha)


_COLUMNAS = """
    o.id, o.numero, o.fecha, e.nombre, o.lote_id, l.nombre, ca.nombre, o.ha, o.equipo, o.tanque_l, o.caldo_l_ha,
    la.id, la.fecha, o.origen, o.creado_por,
    case when o.origen = 'administrador' then 'Administrador' else u.nombre end, o.creado_en,
    la.id is null and (app.es_dueno() or o.creado_por = app.usuario_id())
  from orden_trabajo o
  join establecimiento e on e.id = o.establecimiento_id
  join lote l on l.id = o.lote_id
  join campo ca on ca.id = l.campo_id
  left join labor la on la.orden_id = o.id and la.anulada_en is null
  left join usuario u on u.id = o.creado_por
  where o.establecimiento_id = app.establecimiento_id() and o.anulada_en is null"""


def _armar(conn: psycopg.Connection, filas) -> list[OrdenCargada]:
    insumos: dict[UUID, list[InsumoDeOrden]] = {f[0]: [] for f in filas}
    for f in conn.execute(
            "select i.orden_id, i.producto_id, app.nombre_visible(p.nombre, p.concentracion_pct), p.unidad, i.dosis_ha, "
            "i.por_tachada, i.envase, i.envase_trae "
            "from orden_insumo i join producto p on p.id = i.producto_id where i.orden_id = any(%s) "
            "order by i.orden_id, i.posicion", (list(insumos),)).fetchall():
        insumos[f[0]].append(InsumoDeOrden(*f[1:]))
    tachadas: dict[UUID, list[Decimal]] = {}
    for orden_id, cantidad, ha in conn.execute(
            "select orden_id, cantidad, ha from orden_tachada where orden_id = any(%s) order by orden_id, posicion",
            (list(insumos),)).fetchall():
        tachadas.setdefault(orden_id, []).extend([ha] * cantidad)
    return [OrdenCargada(*f, tachadas.get(f[0]), insumos[f[0]]) for f in filas]


def obtener_orden(conn: psycopg.Connection, orden_id: UUID) -> OrdenCargada:
    filas = conn.execute(f"select {_COLUMNAS} and o.id = %s", (orden_id,)).fetchall()
    if not filas:
        raise NoExiste(_NO_EXISTE)
    return _armar(conn, filas)[0]


def ubicacion_de(conn: psycopg.Connection, o: OrdenCargada) -> Ubicacion | None:
    """Dónde queda el campo de la orden, para pedir el pronóstico."""
    return obtener_campo(conn, obtener_lote(conn, o.lote_id).campo_id).ubicacion_efectiva


def listar_ordenes(conn: psycopg.Connection, solo_pendientes: bool = False) -> list[OrdenCargada]:
    """Las vigentes: primero las pendientes y después las hechas, de la más nueva a la más vieja."""
    return _armar(conn, conn.execute(f"select {_COLUMNAS} and (la.id is null or not %s) "
                                     "order by la.id is not null, o.numero desc", (solo_pendientes,)).fetchall())


# El texto para reenviar -------------------------------------------------------------------------------------------------

def texto_whatsapp(o: OrdenCargada) -> str:
    """La orden lista para reenviarle al plaguero: sin emojis ni preguntas. Los asteriscos son la negrita de WhatsApp."""
    t = o.tachadas
    renglones = [(i.producto, i.unidad + (f" ({i.envases})" if i.envase else ""), f) for i, f in zip(o.insumos, t.productos)]
    if t.agua:
        renglones.append(("Agua", "l", t.agua))
    lineas = ["*Orden de pulverización*", f"{o.campo}, {o.lote}: {numero_legible(o.ha)} ha",
              resumen(t) + (f". Caldo: {numero_legible(t.caldo_ha)} l/ha" if t.agua else "")]
    for n, titulo in enumerate(partes(t)):
        lineas += ["", f"*{titulo}*"]
        lineas += [f"{nombre}: {numero_legible(f.partes[n], 3)} {unidad}" for nombre, unidad, f in renglones]
        if not t.agua:
            lineas.append("Agua: hasta completar")
    return "\n".join(lineas)


# Hecha y anulada ----------------------------------------------------------------------------------------------------------

def datos_de_labor(o: OrdenCargada, hoy: date, *, fecha: date | None = None, ha=None, dosis: dict[UUID, object] | None = None,
                   moneda: str = "USD", precio_ha=None, costo=None) -> op_labores.DatosLabor:
    """La labor que hace esta orden. La fecha (hoy, si no se dice), las ha y las dosis pueden ser otras: lo que pasó de
    verdad. El dron es contratado, y ahí se puede decir cuánto costó; si no, va el precio de referencia (RN-11)."""
    if o.estado == "hecha":
        raise ErrorValidacion(op_labores.ORDEN_HECHA, codigo="orden_hecha")
    dosis = dosis or {}
    if not dosis.keys() <= {i.producto_id for i in o.insumos}:
        raise ErrorValidacion("Ese producto no está en la orden.", "insumos")
    mismas_ha = ha is None or Decimal(str(ha)) == o.ha
    insumos = [op_labores.preparar_insumo(n, i.producto_id, None, i.unidad, cantidad=f.total)     # sin el redondeo de la dosis
               if i.por_tachada is not None and mismas_ha and i.producto_id not in dosis
               else op_labores.preparar_insumo(n, i.producto_id, None, i.unidad, dosis.get(i.producto_id, i.dosis_ha))
               for n, (i, f) in enumerate(zip(o.insumos, o.tachadas.productos))]
    return op_labores.preparar_labor(
        hoy=hoy, lote_id=o.lote_id, tipo_labor=f"pulverizacion_{o.equipo}", fecha=fecha or hoy, ha=o.ha if ha is None else ha,
        contratado=o.equipo == "dron", moneda=moneda, precio_ha_declarado=precio_ha, costo_declarado=costo,
        insumos=insumos, orden_id=o.id)


def revisar_hecha(conn: psycopg.Connection, orden_id: UUID, hoy: date, **cambios) -> op_labores.Revision:
    """Cómo quedaría la labor, sin guardar nada."""
    return op_labores.revisar_labor(conn, datos_de_labor(obtener_orden(conn, orden_id), hoy, **cambios))


def hacer_orden(conn: psycopg.Connection, orden_id: UUID, hoy: date, **cambios) -> op_labores.Revision:
    """Marca la orden como hecha: carga su labor, que descuenta el stock y toma los costos (RNF-01)."""
    return op_labores.guardar_labor(conn, datos_de_labor(obtener_orden(conn, orden_id), hoy, **cambios))


def poner_a_labor(conn: psycopg.Connection, orden_id: UUID, labor_id: UUID) -> None:
    """La orden de una labor que ya estaba cargada (26/12/2026): queda hecha con esa labor. No cambia stock ni costos."""
    with errores_de_la_base(duplicado=op_labores.ORDEN_HECHA):
        fila = conn.execute("update labor set orden_id = %s where id = %s and anulada_en is null returning id",
                            (orden_id, labor_id)).fetchone()
    if fila is None:
        raise NoExiste("La labor no existe o ya está anulada.")


def anular_orden(conn: psycopg.Connection, orden_id: UUID, motivo: str | None = None) -> None:
    """Anula una orden pendiente (RN-09); el número no se vuelve a usar. El encargado, solo las suyas. Una hecha no:
    primero se anula su labor."""
    try:
        with errores_de_la_base():
            fila = conn.execute(
                "update orden_trabajo set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
                "where id = %s and anulada_en is null returning id",
                (texto_opcional(motivo, "motivo"), orden_id)).fetchone()
    except SinPermiso as e:
        if "sus propias cargas" in str(e):
            raise SinPermiso("Solo podés anular las órdenes que cargaste vos.") from None
        raise
    if fila is None:
        raise NoExiste(_NO_EXISTE)
