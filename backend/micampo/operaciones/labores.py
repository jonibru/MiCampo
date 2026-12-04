"""Labores (RF-08 a RF-10, RF-13, RF-27, RF-34; RN-02, RN-10, RN-11, RN-17, RN-32, RN-34 a RN-36).

La base hace casi todo al insertar: elige o crea el ciclo según la fecha, controla las ha limpias, el equipo propio,
la siembra y las semillas, calcula y fija los costos (servicio, insumos, temporales), descuenta el stock y, al anular,
lo devuelve. Acá se revisa la forma de los datos, se inserta todo en la misma transacción (RNF-01) y se arman los
avisos que no frenan la carga: stock negativo (RN-32), dosis rara (RB-29) y costo incompleto (RN-10, RN-17).

Para revisar antes de guardar, la carga se hace de verdad dentro de un punto de guardado y se deshace: así lo que
se muestra (ciclo, costos, avisos) sale de las mismas reglas que lo que después se guarda.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero, numero_opcional, ve_costos
from micampo.operaciones.productos import FACTOR_RARO, agregar_desde_catalogo

UNIDADES_INSUMO = ("l", "kg", "bolsa", "unidad", "semilla")
MONEDAS = ("USD", "ARS")
NUMERO_MAXIMO = Decimal("9999999999")
# Dato del formulario que corresponde a cada regla de la base con marca fija.
_CAMPO_DEL_CODIGO = {"ha_de_mas": "ha", "equipo_no_propio": "contratado", "ciclo_cerrado": "fecha",
                     "otro_ciclo_abierto": "cultivo_id"}


# Lo que dice quien carga ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Insumo:
    producto_id: UUID | None                     # uno de los dos: un producto propio o uno del catálogo,
    catalogo_id: UUID | None                     # que se copia al establecimiento al cargar (RN-30)
    unidad: str
    dosis_ha: Decimal | None = None              # una de las dos: dosis por ha o cantidad total (RN-13)
    cantidad: Decimal | None = None


@dataclass(frozen=True)
class Temporales:
    """Carpida manual u "otra" con temporales (RN-17, RF-27). Horas por día y pago por hora, si no se dicen, salen
    de los valores de referencia; el pago, en la moneda de la labor."""
    personas: int
    dias: Decimal
    horas_dia: Decimal | None = None
    pago_hora: Decimal | None = None


@dataclass(frozen=True)
class DatosLabor:
    lote_id: UUID
    tipo_labor: str                              # código: 'siembra', 'pulverizacion_mosquito', 'carpida', ...
    fecha: date
    ha: Decimal
    contratado: bool = False
    personal_propio: bool = False
    cultivo_id: UUID | None = None               # solo en la siembra
    descripcion: str | None = None               # obligatoria en "otra"
    moneda: str = "USD"
    tipo_cambio: Decimal | None = None           # solo en pesos; si falta, el vigente a la fecha
    precio_ha_declarado: Decimal | None = None   # costo real (o dicho), por ha o total (no los dos)
    costo_declarado: Decimal | None = None
    insumos: list[Insumo] = field(default_factory=list)
    temporales: Temporales | None = None


def preparar_insumo(n: int, producto_id: UUID | None, catalogo_id: UUID | None, unidad: str | None, dosis_ha=None,
                    cantidad=None) -> Insumo:
    """El insumo n de la lista (para marcar el dato que falla: insumos.<n>.campo)."""
    c = f"insumos.{n}"
    if (producto_id is None) == (catalogo_id is None):
        raise ErrorValidacion("Falta el producto.", f"{c}.producto_id")
    if unidad not in UNIDADES_INSUMO:
        raise ErrorValidacion("La unidad del insumo no es válida.", f"{c}.unidad")
    dosis = numero_opcional(dosis_ha, f"{c}.dosis_ha", "la dosis por ha", maximo=NUMERO_MAXIMO)
    total = numero_opcional(cantidad, f"{c}.cantidad", "la cantidad", maximo=NUMERO_MAXIMO)
    if dosis is not None and total is not None:
        raise ErrorValidacion("Se carga la dosis por ha o la cantidad total, no las dos.", f"{c}.dosis_ha")
    if dosis is None and total is None:
        raise ErrorValidacion("Falta la dosis o la cantidad.", f"{c}.dosis_ha")
    return Insumo(producto_id, catalogo_id, unidad, dosis, total)


def _numero_con_mensaje(valor, campo: str, mensaje: str, obligatorio: bool = True, **kw) -> Decimal | None:
    """Un número cuyo único error posible es `mensaje` (los textos que usa el panel, docs/api-panel.md)."""
    if not obligatorio and (valor is None or (isinstance(valor, str) and not valor.strip())):
        return None
    try:
        return numero(valor, campo, "x", **kw)
    except ErrorValidacion:
        raise ErrorValidacion(mensaje, campo) from None


def preparar_temporales(personas, dias, horas_dia=None, pago_hora=None) -> Temporales:
    """El pago por hora, si se dice, va siempre en pesos: la base lo pasa a US$ con el tipo de cambio de la labor
    (RN-01; decisión del 4/12/2026). Si no se dice, sale del valor de referencia, que está en US$."""
    if isinstance(personas, bool) or not isinstance(personas, int) or not 0 < personas <= 100000:
        raise ErrorValidacion("Las personas tienen que ser un número entero más que cero.", "temporales.personas")
    d = _numero_con_mensaje(dias, "temporales.dias", "Los días tienen que ser un número más que cero.",
                            maximo=Decimal(9999)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if d <= 0:                                   # la base guarda los días con 2 decimales
        raise ErrorValidacion("Los días tienen que ser un número más que cero.", "temporales.dias")
    return Temporales(
        personas, d,
        _numero_con_mensaje(horas_dia, "temporales.horas_dia", "Las horas por día tienen que ser más de 0 y hasta 24.",
                            obligatorio=False, maximo=Decimal(24)),
        _numero_con_mensaje(pago_hora, "temporales.pago_hora", "El pago por hora tiene que ser un número, de 0 en "
                            "adelante.", obligatorio=False, cero=True, maximo=NUMERO_MAXIMO))


def preparar_labor(*, hoy: date, lote_id: UUID | None, tipo_labor: str | None, fecha: date | None, ha,
                   contratado: bool = False, personal_propio: bool = False, cultivo_id: UUID | None = None,
                   descripcion: str | None = None, moneda: str = "USD", tipo_cambio=None, precio_ha_declarado=None,
                   costo_declarado=None, insumos: list[Insumo] | None = None,
                   temporales: Temporales | None = None) -> DatosLabor:
    """Revisa la forma de los datos. Las reglas de negocio (ciclo, ha limpias, equipo, semillas, costeo) las aplica
    la base al cargar; acá solo se adelantan las que dependen nada más que del pedido, con un mensaje claro."""
    if lote_id is None:
        raise ErrorValidacion("Falta el lote.", "lote_id")
    fecha_pasada(fecha, hoy, "de la labor")
    if not isinstance(tipo_labor, str) or not tipo_labor:
        raise ErrorValidacion("Falta el tipo de labor.", "tipo")
    ha = numero(ha, "ha", "las ha", maximo=NUMERO_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if ha <= 0:
        raise ErrorValidacion("Las ha tienen que ser más que cero.", "ha")
    if tipo_labor == "siembra" and cultivo_id is None:
        raise ErrorValidacion("Falta el cultivo de la siembra.", "cultivo_id")
    if tipo_labor != "siembra" and cultivo_id is not None:
        raise ErrorValidacion("El cultivo se indica solo en la siembra.", "cultivo_id")
    if temporales is not None and temporales.pago_hora is not None:
        moneda = "ARS"                           # el pago por hora de los temporales va siempre en pesos
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del importe.", "costo_real.moneda")
    tc = numero_opcional(tipo_cambio, "costo_real.tipo_cambio", "el tipo de cambio", positivo=False,
                         maximo=NUMERO_MAXIMO)
    if tc is not None:                           # la base lo guarda con 4 decimales
        tc = tc.quantize(Decimal("0.0001"), ROUND_HALF_UP)
        if tc <= 0:
            raise ErrorValidacion("El tipo de cambio tiene que ser mayor que cero.", "costo_real.tipo_cambio")
    if tc is not None and moneda != "ARS":
        raise ErrorValidacion("El tipo de cambio va solo con importes en pesos.", "costo_real.tipo_cambio")
    precio = numero_opcional(precio_ha_declarado, "costo_real.importe", "el importe", cero=True, maximo=NUMERO_MAXIMO)
    costo = numero_opcional(costo_declarado, "costo_real.importe", "el importe", cero=True, maximo=NUMERO_MAXIMO)
    if precio is not None and costo is not None:
        raise ErrorValidacion("El costo va por ha o total, no los dos.", "costo_real.por")
    if temporales is not None and (precio is not None or costo is not None):
        raise ErrorValidacion("Va el costo o los temporales, no los dos.", "temporales")
    if personal_propio and (temporales is not None or precio is not None or costo is not None):
        raise ErrorValidacion("Con personal propio no van costo ni temporales.", "personal_propio")
    return DatosLabor(lote_id, tipo_labor, fecha, ha, bool(contratado), bool(personal_propio), cultivo_id,
                      texto_opcional(descripcion, "descripcion"), moneda, tc, precio, costo, list(insumos or []),
                      temporales)


# Cargar --------------------------------------------------------------------------------------------------------

def cargar_labor(conn: psycopg.Connection, datos: DatosLabor) -> UUID:
    """Carga la labor con sus insumos y temporales. Todo o nada (RNF-01): si una regla de la base la rechaza, la
    transacción queda abortada y quien llama la descarta."""
    tipo = conn.execute("select id, costeo from tipo_labor where codigo = %s", (datos.tipo_labor,)).fetchone()
    if tipo is None:
        raise ErrorValidacion("Ese tipo de labor no existe.", "tipo")
    if datos.personal_propio and tipo[1] != "temporales" or datos.temporales is not None and tipo[1] != "temporales":
        raise ErrorValidacion('Solo una carpida o una labor "otra" se hace con personal propio o temporales.',
                              "personal_propio" if datos.personal_propio else "temporales")
    try:
        with errores_de_la_base(no_existe="El cultivo no existe."):
            labor_id = conn.execute(
                "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, contratado, personal_propio, "
                "cultivo_id, descripcion, moneda, tipo_cambio, precio_ha_declarado, costo_declarado) values "
                "(app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id",
                (datos.lote_id, tipo[0], datos.fecha, datos.ha, datos.contratado, datos.personal_propio,
                 datos.cultivo_id, datos.descripcion, datos.moneda, datos.tipo_cambio, datos.precio_ha_declarado,
                 datos.costo_declarado)).fetchone()[0]
    except ErrorValidacion as e:
        if str(e).startswith("No hay tipo de cambio cargado"):
            raise ErrorValidacion(str(e).rstrip(".") + ": cargalo en la labor.", "costo_real.tipo_cambio") from None
        if e.campo is None and e.codigo in _CAMPO_DEL_CODIGO:
            e.campo = _CAMPO_DEL_CODIGO[e.codigo]
        elif e.campo is None and isinstance(e, NoExiste):
            e.campo = "lote_id" if "lote" in str(e) else "cultivo_id"
        raise
    for n, i in enumerate(datos.insumos):
        try:
            producto_id = i.producto_id or agregar_desde_catalogo(conn, i.catalogo_id)
        except ErrorValidacion as e:             # no está en el catálogo
            e.campo = e.campo or f"insumos.{n}.catalogo_id"
            raise
        with errores_de_la_base(no_existe="El producto no existe.", campo=f"insumos.{n}.producto_id"):
            conn.execute(
                "insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, cantidad, unidad) "
                "values (app.establecimiento_id(), %s, %s, %s, %s, %s)",
                (labor_id, producto_id, i.dosis_ha, i.cantidad, i.unidad))
    if datos.temporales is not None:
        t = datos.temporales
        with errores_de_la_base(campo="temporales"):
            conn.execute(
                "insert into carpida (establecimiento_id, labor_id, personas, dias, horas_dia, pago_hora) "
                "values (app.establecimiento_id(), %s, %s, %s, %s, %s)",
                (labor_id, t.personas, t.dias, t.horas_dia, t.pago_hora))
    return labor_id


# Leer ----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class InsumoCargado:
    producto_id: UUID
    catalogo_id: UUID | None
    producto: str
    unidad_producto: str
    dosis_ha: Decimal                            # en la unidad en que se cargó
    unidad: str
    cantidad_producto: Decimal                   # lo que salió del stock, en la unidad del producto
    stock_despues: Decimal                       # el stock que quedó después de esta carga
    precio_pendiente: bool
    precio_unitario_usd: Decimal | None          # None si el rol no ve costos
    costo_usd: Decimal | None


@dataclass(frozen=True)
class TemporalesCargados:
    personas: int
    dias: Decimal
    horas_dia: Decimal | None
    pago_hora: Decimal | None                    # lo dicho, en `moneda`; None si salió de la referencia o si el
    costo_usd: Decimal | None                    # rol no ve costos
    moneda: str = "USD"
    tipo_cambio: Decimal | None = None


@dataclass(frozen=True)
class CostoReal:
    """Lo que se dijo al cargar, con el original en pesos (RN-01)."""
    importe: Decimal
    por: str                                     # 'ha' o 'total'
    moneda: str
    tipo_cambio: Decimal | None


@dataclass(frozen=True)
class Costos:
    precio_servicio_ha_usd: Decimal | None
    costo_servicio_usd: Decimal | None
    costo_insumos_usd: Decimal
    costo_total_usd: Decimal
    costo_total_ha_usd: Decimal
    costo_incompleto: bool


@dataclass(frozen=True)
class Labor:
    id: UUID
    fecha: date
    lote_id: UUID
    lote: str
    campo: str
    ciclo_id: UUID
    ciclo: str
    ciclo_estado: str
    ciclo_ha_limpias: Decimal
    ciclo_nuevo: bool                            # la labor abrió un ciclo nuevo (en esta transacción)
    tipo_labor: str
    tipo_labor_nombre: str
    equipo: str | None
    costeo: str
    ha: Decimal
    contratado: bool
    personal_propio: bool
    cultivo_id: UUID | None
    cultivo: str | None
    descripcion: str | None
    costo_incompleto: bool
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool
    insumos: list[InsumoCargado]
    temporales: TemporalesCargados | None
    costos: Costos | None                        # None si el rol no ve costos (RB-18)
    costo_real: CostoReal | None                 # None si no se dijo o si el rol no ve costos


_COLUMNAS = """
    l.id, l.fecha, l.lote_id, lo.nombre, ca.nombre, l.ciclo_id, app.nombre_ciclo(l.ciclo_id), ci.estado,
    ci.ha_limpias, ci.creado_en = now(), t.codigo, t.nombre, t.equipo, t.costeo, l.ha, l.contratado,
    l.personal_propio, l.cultivo_id, cu.nombre, l.descripcion, l.costo_incompleto, l.origen, l.creado_por,
    case when l.origen = 'administrador' then 'Administrador' else u.nombre end, l.creado_en,
    (app.es_dueno() or l.creado_por = app.usuario_id()) and ci.estado <> 'cerrado',
    l.precio_servicio_ha_usd, l.costo_servicio_usd, l.costo_insumos_usd, l.costo_total_usd, l.costo_total_ha_usd,
    l.precio_ha_declarado, l.costo_declarado, l.moneda, l.tipo_cambio
  from labor l
  join tipo_labor t on t.id = l.tipo_labor_id
  join lote lo on lo.id = l.lote_id
  join campo ca on ca.id = lo.campo_id
  join ciclo ci on ci.id = l.ciclo_id
  left join cultivo cu on cu.id = l.cultivo_id
  left join usuario u on u.id = l.creado_por
  where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null"""


def _armar(conn: psycopg.Connection, filas) -> list[Labor]:
    if not filas:
        return []
    costos = ve_costos(conn)
    ids = [f[0] for f in filas]
    insumos: dict[UUID, list[InsumoCargado]] = {i: [] for i in ids}
    for f in conn.execute(
            """select i.labor_id, i.producto_id, p.catalogo_id, app.nombre_visible(p.nombre, p.concentracion_pct),
                      p.unidad, i.dosis_ha, i.unidad, i.cantidad_producto, m.stock_resultante,
                      i.precio_unitario_usd is null, i.precio_unitario_usd, i.costo_usd
               from labor_insumo i join producto p on p.id = i.producto_id
               join movimiento_stock m on m.labor_insumo_id = i.id
               where i.labor_id = any(%s) order by m.orden""", (ids,)).fetchall():
        insumos[f[0]].append(InsumoCargado(*f[1:10], *(f[10:12] if costos else (None, None))))
    temporales = {f[0]: TemporalesCargados(f[1], f[2], f[3], *(f[4:6] if costos else (None, None)), f[6], f[7])
                  for f in conn.execute(
                      "select c.labor_id, c.personas, c.dias, c.horas_dia, c.pago_hora, c.costo_usd, l.moneda, "
                      "l.tipo_cambio from carpida c join labor l on l.id = c.labor_id where c.labor_id = any(%s)",
                      (ids,)).fetchall()}
    labores = []
    for f in filas:
        precio_ha, costo_dicho, moneda, tc = f[31:35]
        real = None
        if costos and (precio_ha is not None or costo_dicho is not None):
            real = CostoReal(precio_ha if precio_ha is not None else costo_dicho,
                             "ha" if precio_ha is not None else "total", moneda, tc)
        c = Costos(*f[26:31], f[20]) if costos else None
        labores.append(Labor(*f[:26], insumos[f[0]], temporales.get(f[0]), c, real))
    return labores


def obtener_labor(conn: psycopg.Connection, labor_id: UUID) -> Labor:
    filas = conn.execute(f"select {_COLUMNAS} and l.id = %s", (labor_id,)).fetchall()
    if not filas:
        raise NoExiste("La labor no existe o ya está anulada.")
    return _armar(conn, filas)[0]


def listar_labores(conn: psycopg.Connection, desde: date, hasta: date, lote_id: UUID | None = None) -> list[Labor]:
    """Labores vigentes entre dos fechas (inclusive), de la más nueva a la más vieja; si se pide, de un lote."""
    filas = conn.execute(
        f"select {_COLUMNAS} and l.fecha between %s and %s and (%s::uuid is null or l.lote_id = %s) "
        "order by l.fecha desc, l.creado_en desc, l.id", (desde, hasta, lote_id, lote_id)).fetchall()
    return _armar(conn, filas)


# Avisos que no frenan la carga ---------------------------------------------------------------------------------

def avisos_labor(conn: psycopg.Connection, labor: Labor) -> list[str]:
    """Avisos de una labor ya cargada (en la transacción). Sin importes: los ve también quien no ve costos.

    - Stock que queda negativo (RN-32).
    - Dosis por ha a más de 5 veces del promedio de lo usado antes con ese producto (RB-29; decisión del 4/12/2026).
    - Costo incompleto (RN-10, RN-17): insumo sin precio, sin valor de referencia o sin forma de costear.
    """
    avisos = []
    for i in labor.insumos:
        if i.stock_despues < 0:
            avisos.append(f"Ojo: el stock de {i.producto} queda en {_numero(i.stock_despues)} "
                          f"{_unidad(i.unidad_producto)}.")
    for nombre, unidad, dosis, promedio in conn.execute(
            """select app.nombre_visible(p.nombre, p.concentracion_pct), p.unidad,
                      i.cantidad_producto / l.ha,
                      (select avg(i2.cantidad_producto / l2.ha) from labor_insumo i2
                       join labor l2 on l2.id = i2.labor_id
                       where i2.producto_id = i.producto_id and l2.anulada_en is null and l2.id <> l.id)
               from labor_insumo i join labor l on l.id = i.labor_id join producto p on p.id = i.producto_id
               join movimiento_stock m on m.labor_insumo_id = i.id
               where i.labor_id = %s order by m.orden""", (labor.id,)).fetchall():
        if promedio and (dosis > promedio * FACTOR_RARO or dosis * FACTOR_RARO < promedio):
            avisos.append(f"¿{_numero(dosis)} {_unidad(unidad)}/ha de {nombre}? Lo usado hasta ahora es "
                          f"{_numero(promedio)} {_unidad(unidad)}/ha en promedio.")
    for i in labor.insumos:
        if i.precio_pendiente:
            avisos.append(f"{i.producto} no tiene precio: la labor queda con costo incompleto hasta que el dueño "
                          "lo cargue.")
    servicio_vacio = conn.execute("select costo_servicio_usd is null from labor where id = %s",
                                  (labor.id,)).fetchone()[0]
    if servicio_vacio:
        if labor.costeo == "por_ha":
            avisos.append(f"No hay precio de referencia para {labor.tipo_labor_nombre}: la labor queda con costo "
                          "incompleto hasta que se cargue.")
        elif labor.temporales is not None:
            avisos.append("No hay pago por hora u horas por día de referencia para los temporales: la labor queda "
                          "con costo incompleto hasta que se carguen.")
        else:
            avisos.append("La labor queda con costo incompleto: no tiene temporales, costo ni personal propio.")
    return avisos


@dataclass(frozen=True)
class Revision:
    labor: Labor                                 # como quedaría (su id no sirve: no se guardó)
    avisos: list[str]


def revisar_labor(conn: psycopg.Connection, datos: DatosLabor) -> Revision:
    """Lo que pasaría al guardar, sin guardar nada: la carga se hace en un punto de guardado y se deshace."""
    resultado: list[Revision] = []
    with conn.transaction() as punto:
        labor = obtener_labor(conn, cargar_labor(conn, datos))
        resultado.append(Revision(labor, avisos_labor(conn, labor)))
        raise psycopg.Rollback(punto)
    return resultado[0]


def guardar_labor(conn: psycopg.Connection, datos: DatosLabor) -> Revision:
    """Carga la labor y devuelve cómo quedó, con los mismos avisos que la revisión."""
    labor = obtener_labor(conn, cargar_labor(conn, datos))
    return Revision(labor, avisos_labor(conn, labor))


# Anular, cerrar lote, reabrir ----------------------------------------------------------------------------------

def anular_labor(conn: psycopg.Connection, labor_id: UUID, motivo: str | None = None) -> None:
    """Anula una labor (RN-09, RN-35): la base devuelve los insumos al stock y, si era la única siembra, vuelve el
    ciclo a preparación. No se anula una labor de un ciclo cerrado; el encargado, solo las suyas."""
    try:
        with errores_de_la_base():
            fila = conn.execute(
                "update labor set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
                "where id = %s and anulada_en is null returning id",
                (texto_opcional(motivo, "motivo"), labor_id)).fetchone()
    except SinPermiso as e:
        if "sus propias cargas" in str(e):
            raise SinPermiso("Solo podés anular las labores que cargaste vos.") from None
        raise
    if fila is None:
        raise NoExiste("La labor no existe o ya está anulada.")


def cerrar_lote(conn: psycopg.Connection, lote_id: UUID, fecha: date | None, hoy: date) -> UUID:
    """Cierra el ciclo abierto o en preparación del lote (RF-34, RN-02): "terminé de cosechar". Dueño o encargado.
    Devuelve el ciclo cerrado."""
    fecha_pasada(fecha, hoy, "de cierre")
    with errores_de_la_base(campo="fecha", no_existe="El lote no existe."):
        return conn.execute("select app.cerrar_lote(%s, %s)", (lote_id, fecha)).fetchone()[0]


def _numero(valor: Decimal) -> str:
    texto = f"{Decimal(valor).quantize(Decimal('0.01'), ROUND_HALF_UP):f}".replace(".", ",")
    return texto.rstrip("0").rstrip(",") if "," in texto else texto


def _unidad(unidad: str) -> str:
    return {"l": "l", "kg": "kg", "bolsa": "bolsas", "unidad": "unidades"}[unidad]
