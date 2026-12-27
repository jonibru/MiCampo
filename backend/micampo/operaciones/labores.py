"""Labores (RF-08 a RF-10, RF-13, RF-27, RF-34; RN-02, RN-10, RN-11, RN-17, RN-32, RN-34 a RN-36).

La base hace casi todo al insertar: elige o crea el ciclo según la fecha, controla las ha limpias,
la siembra y las semillas, calcula y fija los costos (servicio e insumos), descuenta el stock y, al anular, lo
devuelve.

Costeo (decisión del 17/12/2026): las labores por ha, carpida manual incluida, usan el valor de referencia vigente a su
fecha o el costo dicho; "otra", solo el costo dicho. Ya no se cargan temporales ni personal propio: las labores viejas
que los tienen los muestran, solo para leer, con el costo que quedó guardado (RN-10). Acá se revisa la forma de los datos, se inserta todo en la misma transacción (RNF-01) y se arman los
avisos que no frenan la carga: stock negativo (RN-32), dosis rara (RB-29) y costo incompleto (RN-10, RN-17).

Para revisar antes de guardar, la carga se hace de verdad dentro de un punto de guardado y se deshace: así lo que
se muestra (ciclo, costos, avisos) sale de las mismas reglas que lo que después se guarda.
"""
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero, numero_legible, numero_opcional, ve_costos
from micampo.operaciones.iva import ALICUOTA_SQL, Iva, iva_de_bases, muestra_iva
from micampo.operaciones.productos import FACTOR_RARO, agregar_desde_catalogo

UNIDADES_INSUMO = ("l", "kg", "bolsa", "unidad", "semilla")
MONEDAS = ("USD", "ARS")
NUMERO_MAXIMO = Decimal("9999999999")
NOTAS_MAXIMO = 500                                  # el mismo que exige la base
DISTANCIA_SURCOS_CM = (Decimal(15), Decimal(100))   # las mismas que exige la base
ORDEN_HECHA = "La orden ya está hecha."
# Dato del formulario que corresponde a cada regla de la base con marca fija.
_CAMPO_DEL_CODIGO = {"ha_de_mas": "ha", "ciclo_cerrado": "fecha", "otro_ciclo_abierto": "cultivo_id"}


# Lo que dice quien carga ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Insumo:
    producto_id: UUID | None                     # uno de los dos: un producto propio o uno del catálogo,
    catalogo_id: UUID | None                     # que se copia al establecimiento al cargar (RN-30)
    unidad: str
    dosis_ha: Decimal | None = None              # una de las dos: dosis por ha o cantidad total (RN-13)
    cantidad: Decimal | None = None


@dataclass(frozen=True)
class DatosLabor:
    lote_id: UUID
    tipo_labor: str                              # código: 'siembra', 'pulverizacion_mosquito', 'carpida', ...
    fecha: date
    ha: Decimal
    contratado: bool = False
    cultivo_id: UUID | None = None               # solo en la siembra
    descripcion: str | None = None               # obligatoria en "otra"
    moneda: str = "USD"                          # en pesos, la base usa el tipo de cambio actual (RN-16)
    precio_ha_declarado: Decimal | None = None   # costo real (o dicho), por ha o total (no los dos)
    costo_declarado: Decimal | None = None
    insumos: list[Insumo] = field(default_factory=list)
    distancia_surcos_cm: Decimal | None = None   # opcional, solo en la siembra; no cambia costos ni stock
    resiembra: bool = False                      # una siembra que se nombra "Resiembra" (21/12/2026)
    notas: str | None = None                     # opcional, solo en la siembra; no cambia costos ni stock (21/12/2026)
    orden_id: UUID | None = None                 # la orden del plaguero que se hizo con esta labor (operaciones/ordenes.py)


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


def preparar_labor(*, hoy: date, lote_id: UUID | None, tipo_labor: str | None, fecha: date | None, ha,
                   contratado: bool = False, cultivo_id: UUID | None = None, descripcion: str | None = None,
                   moneda: str = "USD", precio_ha_declarado=None, costo_declarado=None,
                   insumos: list[Insumo] | None = None, distancia_surcos_cm=None,
                   resiembra: bool = False, notas: str | None = None, orden_id: UUID | None = None) -> DatosLabor:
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
    distancia = _distancia_surcos(distancia_surcos_cm, tipo_labor)
    if resiembra and tipo_labor != "siembra":
        raise ErrorValidacion("La resiembra se indica solo en la siembra.", "resiembra")
    notas = texto_opcional(notas, "notas")
    if notas and tipo_labor != "siembra":
        raise ErrorValidacion("Las notas se indican solo en la siembra.", "notas")
    if notas and len(notas) > NOTAS_MAXIMO:
        raise ErrorValidacion(f"Las notas pueden tener hasta {NOTAS_MAXIMO} caracteres.", "notas")
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del importe.", "costo_real.moneda")
    precio = numero_opcional(precio_ha_declarado, "costo_real.importe", "el importe", cero=True, maximo=NUMERO_MAXIMO)
    costo = numero_opcional(costo_declarado, "costo_real.importe", "el importe", cero=True, maximo=NUMERO_MAXIMO)
    if precio is not None and costo is not None:
        raise ErrorValidacion("El costo va por ha o total, no los dos.", "costo_real.por")
    return DatosLabor(lote_id, tipo_labor, fecha, ha, bool(contratado), cultivo_id,
                      texto_opcional(descripcion, "descripcion"), moneda, precio, costo, list(insumos or []),
                      distancia, bool(resiembra), notas, orden_id)


def _distancia_surcos(valor, tipo_labor: str) -> Decimal | None:
    """En cm, con un decimal (17,5). Fuera del rango es un error de carga: metros por cm (0,52) o un cero de más."""
    distancia = numero_opcional(valor, "distancia_surcos_cm", "la distancia entre surcos", positivo=False)
    if distancia is None:
        return None
    if tipo_labor != "siembra":
        raise ErrorValidacion("La distancia entre surcos se indica solo en la siembra.", "distancia_surcos_cm")
    minimo, maximo = DISTANCIA_SURCOS_CM
    if not minimo <= distancia <= maximo:
        raise ErrorValidacion(f"La distancia entre surcos va de {minimo} a {maximo} cm.", "distancia_surcos_cm")
    return distancia.quantize(Decimal("0.1"), ROUND_HALF_UP)


# Cargar --------------------------------------------------------------------------------------------------------

def cargar_labor(conn: psycopg.Connection, datos: DatosLabor) -> UUID:
    """Carga la labor con sus insumos. Todo o nada (RNF-01): si una regla de la base la rechaza, la transacción
    queda abortada y quien llama la descarta."""
    tipo = conn.execute("select id from tipo_labor where codigo = %s", (datos.tipo_labor,)).fetchone()
    if tipo is None:
        raise ErrorValidacion("Ese tipo de labor no existe.", "tipo")
    try:
        with errores_de_la_base(no_existe="El cultivo no existe.", campo_duplicado=None,
                                duplicado=ORDEN_HECHA if datos.orden_id else None):
            labor_id = conn.execute(
                "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, contratado, cultivo_id, "
                "descripcion, moneda, precio_ha_declarado, costo_declarado, distancia_surcos_cm, resiembra, notas, orden_id) "
                "values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id",
                (datos.lote_id, tipo[0], datos.fecha, datos.ha, datos.contratado, datos.cultivo_id,
                 datos.descripcion, datos.moneda, datos.precio_ha_declarado, datos.costo_declarado,
                 datos.distancia_surcos_cm, datos.resiembra, datos.notas, datos.orden_id)).fetchone()[0]
    except ErrorValidacion as e:
        if str(e).startswith("No hay tipo de cambio cargado"):  # solo antes de la primera descarga
            raise ErrorValidacion("Todavía no hay tipo de cambio cargado.", "costo_real.moneda") from None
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
    """Temporales de una labor de antes del 17/12/2026, solo para leer (RN-10)."""
    personas: int
    dias: Decimal
    pago_dia: Decimal | None                     # lo dicho, en `moneda`; None si salió de la referencia o si el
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
    iva: Iva | None = None                       # el de los insumos, aparte del total; None si no se muestra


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
    tipo_labor_nombre: str                       # "Resiembra" en una siembra marcada así
    equipo: str | None
    costeo: str                                  # 'por_ha' o 'costo_dicho'
    ha: Decimal
    contratado: bool
    personal_propio: bool                        # solo en labores de antes del 17/12/2026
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
    temporales: TemporalesCargados | None        # solo en labores de antes del 17/12/2026
    costos: Costos | None                        # None si el rol no ve costos (RB-18)
    costo_real: CostoReal | None                 # None si no se dijo o si el rol no ve costos
    distancia_surcos_cm: Decimal | None          # solo en la siembra, si se dijo
    resiembra: bool
    notas: str | None                            # solo en la siembra, si hay


_CON_ANULADAS = """
    l.id, l.fecha, l.lote_id, lo.nombre, ca.nombre, l.ciclo_id, app.nombre_ciclo(l.ciclo_id), ci.estado,
    ci.ha_limpias, ci.creado_en = now(), t.codigo,
    case when l.resiembra then 'Resiembra' else t.nombre end, t.equipo, t.costeo, l.ha, l.contratado,
    l.personal_propio, l.cultivo_id, cu.nombre, l.descripcion, l.costo_incompleto, l.origen, l.creado_por,
    case when l.origen = 'administrador' then 'Administrador' else u.nombre end, l.creado_en,
    (app.es_dueno() or l.creado_por = app.usuario_id()) and ci.estado <> 'cerrado',
    l.precio_servicio_ha_usd, l.costo_servicio_usd, l.costo_insumos_usd, l.costo_total_usd, l.costo_total_ha_usd,
    l.precio_ha_declarado, l.costo_declarado, l.moneda, l.tipo_cambio, l.distancia_surcos_cm,
    l.resiembra, l.notas
  from labor l
  join tipo_labor t on t.id = l.tipo_labor_id
  join lote lo on lo.id = l.lote_id
  join campo ca on ca.id = lo.campo_id
  join ciclo ci on ci.id = l.ciclo_id
  left join cultivo cu on cu.id = l.cultivo_id
  left join usuario u on u.id = l.creado_por
  where l.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and l.anulada_en is null"


def _armar(conn: psycopg.Connection, filas) -> list[Labor]:
    if not filas:
        return []
    costos = ve_costos(conn)
    con_iva = costos and muestra_iva(conn)
    ids = [f[0] for f in filas]
    bases: dict[UUID, list] = {i: [] for i in ids}
    insumos: dict[UUID, list[InsumoCargado]] = {i: [] for i in ids}
    for f in conn.execute(
            f"""select i.labor_id, i.producto_id, p.catalogo_id, app.nombre_visible(p.nombre, p.concentracion_pct),
                      p.unidad, i.dosis_ha, i.unidad, i.cantidad_producto, m.stock_resultante,
                      i.precio_unitario_usd is null, i.precio_unitario_usd, i.costo_usd,
                      {ALICUOTA_SQL}
               from labor_insumo i join producto p on p.id = i.producto_id
               join movimiento_stock m on m.labor_insumo_id = i.id
               where i.labor_id = any(%s) order by m.orden""", (ids,)).fetchall():
        insumos[f[0]].append(InsumoCargado(*f[1:10], *(f[10:12] if costos else (None, None))))
        bases[f[0]].append((f[12], f[11]))
    temporales = {f[0]: TemporalesCargados(f[1], f[2], *(f[3:5] if costos else (None, None)), f[5], f[6])
                  for f in conn.execute(
                      "select c.labor_id, c.personas, c.dias, c.pago_dia, c.costo_usd, l.moneda, "
                      "l.tipo_cambio from carpida c join labor l on l.id = c.labor_id where c.labor_id = any(%s)",
                      (ids,)).fetchall()}
    labores = []
    for f in filas:
        precio_ha, costo_dicho, moneda, tc = f[31:35]
        real = None
        if costos and (precio_ha is not None or costo_dicho is not None):
            real = CostoReal(precio_ha if precio_ha is not None else costo_dicho,
                             "ha" if precio_ha is not None else "total", moneda, tc)
        c = Costos(*f[26:31], f[20], iva_de_bases(bases[f[0]]) if con_iva else None) if costos else None
        labores.append(Labor(*f[:26], insumos[f[0]], temporales.get(f[0]), c, real, f[35], f[36], f[37]))
    return labores


def labores_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[Labor]:
    """Las labores con esos ids, también las anuladas, sin un orden. Para el historial (operaciones/historial.py)."""
    return _armar(conn, conn.execute(f"select {_CON_ANULADAS} and l.id = any(%s)", (ids,)).fetchall())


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

def avisos_stock(labor: Labor) -> list[str]:
    """El stock que queda negativo (RN-32). Aparte: el panel los muestra y el bot no (pedido del 20/12/2026)."""
    return [_aviso_stock(i) for i in labor.insumos if i.stock_despues < 0]


def _aviso_stock(i: InsumoCargado) -> str:
    return f"Ojo: el stock de {i.producto} queda en {_numero(i.stock_despues)} {_unidad(i.unidad_producto)}."


# RB-29 sin usos anteriores con qué comparar: lo que ningún producto lleva por ha, en l o kg (25/12/2026). Las semillas van
# en bolsas y no entran.
DOSIS_MINIMA = Decimal("0.005")
DOSIS_MAXIMA = {"herbicida": Decimal(20), "insecticida": Decimal(20), "fungicida": Decimal(20), "coadyuvante": Decimal(20),
                "fertilizante": Decimal(600)}


def avisos_labor(conn: psycopg.Connection, labor: Labor) -> list[str]:
    """Avisos de una labor ya cargada (en la transacción). Sin importes: los ve también quien no ve costos.

    - Stock que queda negativo (RN-32).
    - Dosis por ha a más de 5 veces del promedio de lo usado antes con ese producto (RB-29; decisión del 4/12/2026).
      Si nunca se usó, una que no puede ser (DOSIS_MINIMA, DOSIS_MAXIMA).
    - Costo incompleto (RN-10, RN-17): insumo sin precio, sin valor de referencia o sin costo dicho.
    """
    return avisos_stock(labor) + _avisos_sin_stock(conn, labor, [labor.id])


def _avisos_sin_stock(conn: psycopg.Connection, labor: Labor, del_bloque: list[UUID]) -> list[str]:
    """Los de dosis y costo. La dosis se compara con lo usado antes, sin las cargas que se hacen junto con esta."""
    avisos = []
    for nombre, unidad, categoria, dosis, promedio in conn.execute(
            """select app.nombre_visible(p.nombre, p.concentracion_pct), p.unidad, p.categoria,
                      i.cantidad_producto / l.ha,
                      (select avg(i2.cantidad_producto / l2.ha) from labor_insumo i2
                       join labor l2 on l2.id = i2.labor_id
                       where i2.producto_id = i.producto_id and l2.anulada_en is null and not (l2.id = any(%s)))
               from labor_insumo i join labor l on l.id = i.labor_id join producto p on p.id = i.producto_id
               join movimiento_stock m on m.labor_insumo_id = i.id
               where i.labor_id = %s order by m.orden""", (del_bloque, labor.id)).fetchall():
        if promedio and (dosis > promedio * FACTOR_RARO or dosis * FACTOR_RARO < promedio):
            avisos.append(f"¿{numero_legible(dosis, 4)} {_unidad(unidad)}/ha de {nombre}? Lo usado hasta ahora es "
                          f"{numero_legible(promedio, 4)} {_unidad(unidad)}/ha en promedio.")
        elif promedio is None and unidad in ("l", "kg") and categoria in DOSIS_MAXIMA and (
                dosis < DOSIS_MINIMA or dosis > DOSIS_MAXIMA[categoria]):
            avisos.append(f"¿{numero_legible(dosis, 4)} {_unidad(unidad)}/ha de {nombre}? Es "
                          f"{'muy poco' if dosis < DOSIS_MINIMA else 'muchísimo'}: fijate si era por ha o en total.")
    for i in labor.insumos:
        if i.precio_pendiente:
            avisos.append(f"{i.producto} no tiene precio: la labor queda con costo incompleto hasta que el dueño "
                          "lo cargue.")
    servicio_vacio = conn.execute("select costo_servicio_usd is null from labor where id = %s",
                                  (labor.id,)).fetchone()[0]
    if servicio_vacio:
        if labor.costeo == "por_ha":
            nombre = "Siembra" if labor.resiembra else labor.tipo_labor_nombre      # lleva el precio de la siembra
            avisos.append(f"No hay precio de referencia para {nombre}: la labor queda con costo "
                          "incompleto hasta que se cargue.")
        else:
            avisos.append("La labor queda con costo incompleto: falta el costo de lo que se hizo.")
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


# La misma labor en varios lotes (RF-08) ------------------------------------------------------------------------
#
# Queda una carga por lote (decisión del 21/12/2026), cada una con su ciclo, su stock y su costo. La dosis y el precio
# por ha van iguales en todos. Un total (cantidad de un insumo o costo) se reparte según las ha de cada lote y las
# partes suman exactamente lo dicho; el reparto se muestra antes de guardar (RB-05).

MAXIMO_LOTES = 100
_PASO_CANTIDAD = Decimal("0.001")                # los decimales de una cantidad y de un importe en la base
_PASO_IMPORTE = Decimal("0.01")
# Errores que son de un lote en particular: se dice cuál.
_DATO_DEL_LOTE = {"ha_de_mas": "ha", "otro_ciclo_abierto": "lote_id", "ciclo_cerrado": None}


@dataclass(frozen=True)
class Varias:
    labores: list[Labor]                         # en el orden en que se pidieron los lotes
    avisos: list[str]


def repartir(total: Decimal, pesos: list[Decimal], paso: Decimal) -> list[Decimal]:
    """`total` (múltiplo de `paso`) en partes proporcionales a `pesos`, en múltiplos de `paso`, que suman exactamente
    el total: lo que sobra de redondear para abajo va a las partes que más perdieron."""
    unidades = int(total / paso)
    enteros = [int(p * 100) for p in pesos]      # las ha tienen dos decimales
    suma = sum(enteros)
    partes = [unidades * p // suma for p in enteros]
    restos = sorted(range(len(partes)), key=lambda n: (-(unidades * enteros[n] % suma), n))
    for n in restos[:unidades - sum(partes)]:
        partes[n] += 1
    return [parte * paso for parte in partes]


def preparar_varias(datos: list[DatosLabor]) -> list[DatosLabor]:
    """Una DatosLabor por lote, iguales salvo el lote y las ha; las cantidades y el costo totales, enteros en todas."""
    if not datos:
        raise ErrorValidacion("Elegí al menos un lote.", "lotes")
    if len(datos) > MAXIMO_LOTES:
        raise ErrorValidacion(f"Se pueden cargar hasta {MAXIMO_LOTES} lotes a la vez.", "lotes")
    vistos = set()
    for n, d in enumerate(datos):
        if d.lote_id in vistos:
            raise ErrorValidacion("Hay un lote repetido.", f"lotes.{n}.lote_id")
        vistos.add(d.lote_id)
    return datos


def _repartir_cantidad(conn: psycopg.Connection, n: int, insumo: Insumo, ha: list[Decimal]) -> list[Decimal]:
    """La cantidad total de un insumo, por lote. Lo que se cuenta en bolsas se reparte en bolsas enteras: redondear
    para arriba lote por lote descontaría de más (decisión del 17/12/2026)."""
    total = insumo.cantidad.quantize(_PASO_CANTIDAD, ROUND_HALF_UP)
    fila = conn.execute("select unidad, kg_por_bolsa, semillas_por_bolsa from producto where id = %s",
                        (insumo.producto_id,)).fetchone()
    por_bolsa = None                             # cuánto de lo dicho entra en una bolsa
    if fila and fila[0] == "bolsa":
        por_bolsa = {"bolsa": 1, "kg": fila[1], "semilla": fila[2]}.get(insumo.unidad)
    if por_bolsa is None:                        # lo demás, o una unidad que la base va a rechazar
        partes = repartir(total, ha, _PASO_CANTIDAD)
    else:
        bolsas = (total / por_bolsa).quantize(_PASO_CANTIDAD, ROUND_HALF_UP).to_integral_value(ROUND_CEILING)
        enteras = repartir(bolsas, ha, Decimal(1))
        partes = [b * por_bolsa for b in enteras]
        if min(partes) > 0:                      # lo que falta para llegar a las bolsas enteras sale de la parte mayor
            partes[enteras.index(max(enteras))] += total - bolsas * por_bolsa
    if min(partes) <= 0:
        motivo = "las bolsas van enteras" if por_bolsa is not None else "la cantidad es muy chica"
        raise ErrorValidacion(f"No alcanza para los {len(ha)} lotes: {motivo}. Cargá la dosis por ha o cada lote por "
                              "separado.", f"insumos.{n}.cantidad")
    return partes


def _nombres_de_lotes(conn: psycopg.Connection, ids: list[UUID]) -> dict[UUID, str]:
    return {f[0]: f"{f[1]} ({f[2]})" for f in conn.execute(
        "select l.id, l.nombre, c.nombre from lote l join campo c on c.id = l.campo_id "
        "where l.establecimiento_id = app.establecimiento_id() and l.id = any(%s)", (ids,)).fetchall()}


def cargar_varias(conn: psycopg.Connection, datos: list[DatosLabor]) -> list[UUID]:
    """Carga una labor por lote, todo o nada (RNF-01): todo va en la transacción de quien llama."""
    preparar_varias(datos)
    # El mismo turno que los "Sí" del bot: dos cargas de varios lotes a la vez se esperan en vez de trabarse.
    conn.execute("select pg_advisory_xact_lock(hashtextextended('cargas:' || app.establecimiento_id()::text, 0))")
    nombres = _nombres_de_lotes(conn, [d.lote_id for d in datos])   # antes de cargar: un error aborta la transacción
    for n, d in enumerate(datos):
        if d.lote_id not in nombres:
            raise NoExiste("El lote no existe.", f"lotes.{n}.lote_id")
    ha = [d.ha for d in datos]
    insumos = []                                 # con el producto ya copiado del catálogo, una sola vez
    for n, i in enumerate(datos[0].insumos):
        try:
            producto_id = i.producto_id or agregar_desde_catalogo(conn, i.catalogo_id)
        except ErrorValidacion as e:
            e.campo = e.campo or f"insumos.{n}.catalogo_id"
            raise
        insumos.append(replace(i, producto_id=producto_id, catalogo_id=None))
    cantidades = [None if i.cantidad is None else _repartir_cantidad(conn, n, i, ha) for n, i in enumerate(insumos)]
    total = datos[0].costo_declarado
    costos = None if total is None else repartir(total.quantize(_PASO_IMPORTE, ROUND_HALF_UP), ha, _PASO_IMPORTE)

    ids = []
    for n, d in enumerate(datos):
        del_lote = [i if partes is None else replace(i, cantidad=partes[n]) for i, partes in zip(insumos, cantidades)]
        try:
            ids.append(cargar_labor(conn, replace(d, insumos=del_lote,
                                                  costo_declarado=None if costos is None else costos[n])))
        except ErrorValidacion as e:
            if e.codigo not in _DATO_DEL_LOTE and e.campo not in ("lote_id", "ha"):
                raise
            dato = _DATO_DEL_LOTE.get(e.codigo, e.campo)
            raise type(e)(f"{nombres[d.lote_id]}: {e}", f"lotes.{n}.{dato}" if dato else e.campo, e.codigo) from None
    return ids


def guardar_varias(conn: psycopg.Connection, datos: list[DatosLabor]) -> Varias:
    """Carga las labores y devuelve cómo quedaron, con los avisos de todas juntos."""
    ids = cargar_varias(conn, datos)
    labores = [obtener_labor(conn, i) for i in ids]
    lotes_de: dict[str, list[str]] = {}          # aviso de dosis o costo -> en qué lotes
    for labor in labores:
        for aviso in _avisos_sin_stock(conn, labor, ids):
            lotes_de.setdefault(aviso, []).append(f"{labor.lote} ({labor.campo})")
    avisos = [a if len(en) == len(labores) else f"{', '.join(en)}: {a}" for a, en in lotes_de.items()]
    # El stock, una vez por producto y con lo que queda después de todos los lotes.
    ultimos = {i.producto_id: i for labor in labores for i in labor.insumos}
    return Varias(labores, [_aviso_stock(i) for i in ultimos.values() if i.stock_despues < 0] + avisos)


def revisar_varias(conn: psycopg.Connection, datos: list[DatosLabor]) -> Varias:
    """Como revisar_labor: la carga se hace en un punto de guardado y se deshace."""
    resultado: list[Varias] = []
    with conn.transaction() as punto:
        resultado.append(guardar_varias(conn, datos))
        raise psycopg.Rollback(punto)
    return resultado[0]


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
