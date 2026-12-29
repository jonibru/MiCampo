"""Compras de insumos: suman stock y fijan el precio de referencia (RF-04, RF-05, RN-01, RN-04, RN-16, RB-29).

Una compra tiene fecha, moneda (dólares o pesos) y uno o más productos con su cantidad y, si se dice, su precio por
unidad en la moneda de la compra. Precio de referencia (decisión del 13/12/2026, docs/decisiones-para-el-google-doc.md): con
precio, el de referencia pasa a ser ese; sin precio, la línea se valúa al de referencia, que no cambia. En pesos, la
base usa el tipo de cambio actual y guarda el original (RN-01, RN-16). El stock y el precio de referencia los calcula
la base (app.compra_item_antes_de_insertar, app.recalcular_precio_promedio).

Un producto del catálogo se agrega al establecimiento en la misma compra (RB-19); uno nuevo lo crea quien llama,
en la misma transacción, antes de cargar la compra (RB-28). Para corregir una compra se anula y se vuelve a cargar
(RN-09): anularla revierte el stock y el precio de referencia vuelve al anterior.

Los precios se guardan sin IVA (pedido del 26/12/2026). Si se dijeron con el IVA adentro (`con_iva`), se les saca al cargar y
el que se dijo queda al lado, en precio_con_iva (operaciones/iva.py).

Una factura en pesos que se carga en dólares guarda además su total en pesos y el cambio del papel (MontoOriginal; RN-01,
28/12/2026). Es un dato para mostrar: la compra es en dólares y no cambia ninguna cuenta.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero, numero_opcional
from micampo.operaciones.iva import ALICUOTA_SQL, Iva, iva_de_compra, muestra_iva, sin_iva
from micampo.operaciones.productos import agregar_desde_catalogo, avisos_precio

MONEDAS = ("USD", "ARS")
CANTIDAD_MAXIMA = Decimal("99999999999")     # numeric(14, 3)
PRECIO_MAXIMO = Decimal("999999999999")      # numeric(20, 8)
PASO_PRECIO = Decimal("0.00000001")          # 30,55 la tonelada son 0,03055 el kilo: con 4 decimales el total no da
MAX_ITEMS = 50


@dataclass(frozen=True)
class ItemCompra:
    producto_id: UUID | None         # uno de los dos: un producto del establecimiento
    catalogo_id: UUID | None         # o uno del catálogo, que se agrega al cargar (RB-19)
    cantidad: Decimal                # en la unidad del producto
    precio_unitario: Decimal | None  # por unidad, en la moneda de la compra; None si no se dijo (RN-04)


@dataclass(frozen=True)
class MontoOriginal:
    """RN-01: lo que decía en pesos una factura que se cargó en dólares."""
    monto_ars: Decimal               # el total del papel, con impuestos
    tipo_cambio: Decimal             # el que se usó para pasarla a dólares
    fuente: str = "factura"          # de dónde salió ese cambio


@dataclass(frozen=True)
class DatosCompra:
    fecha: date
    moneda: str
    proveedor: str | None
    items: tuple[ItemCompra, ...]
    con_iva: bool = False            # los precios dichos traen el IVA adentro
    comprobante: str | None = None   # «A 0003-00012345», si vino de una factura
    proveedor_cuit: str | None = None    # 11 dígitos
    original: MontoOriginal | None = None    # solo en dólares, si la factura estaba en pesos


def preparar_item(n: int, producto_id: UUID | None, catalogo_id: UUID | None, cantidad, precio_unitario=None
                  ) -> ItemCompra:
    campo = f"items.{n}"
    if (producto_id is None) == (catalogo_id is None):
        raise ErrorValidacion("Falta el producto.", f"{campo}.producto")
    c = numero(cantidad, f"{campo}.cantidad", "la cantidad", maximo=CANTIDAD_MAXIMA)
    c = c.quantize(Decimal("0.001"), ROUND_HALF_UP)
    if c <= 0:                                   # la base guarda 3 decimales
        raise ErrorValidacion("La cantidad tiene que ser más que cero.", f"{campo}.cantidad")
    p = numero_opcional(precio_unitario, f"{campo}.precio_unitario", "el precio", cero=True, maximo=PRECIO_MAXIMO)
    return ItemCompra(producto_id, catalogo_id, c, None if p is None else p.quantize(PASO_PRECIO, ROUND_HALF_UP))


def preparar_compra(*, hoy: date, fecha: date | None, moneda: str | None, items: list[ItemCompra],
                    proveedor: str | None = None, con_iva: bool | None = None, comprobante: str | None = None,
                    proveedor_cuit: str | None = None, original: MontoOriginal | None = None) -> DatosCompra:
    """Revisa la forma de los datos. Sin moneda, dólares (como la base)."""
    fecha_pasada(fecha, hoy, "de la compra")
    moneda = "USD" if moneda is None else moneda
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del precio.", "moneda")
    if not items:
        raise ErrorValidacion("Falta al menos un producto.", "items")
    if len(items) > MAX_ITEMS:
        raise ErrorValidacion(f"Una compra lleva hasta {MAX_ITEMS} productos.", "items")
    if con_iva is not None and not isinstance(con_iva, bool):
        raise ErrorValidacion("Decí si los precios son con IVA o sin IVA.", "precios_con_iva")
    return DatosCompra(fecha, moneda, texto_opcional(proveedor, "proveedor"), tuple(items), bool(con_iva),
                       comprobante, proveedor_cuit, original)


@dataclass(frozen=True)
class AvisoPrecio:
    """RB-29: un precio que se aleja más de 5 veces del promedio (o del catálogo). `texto` muestra la referencia:
    solo para quien ve costos (RB-18)."""
    producto: str
    texto: str


@dataclass(frozen=True)
class ItemCargado:
    producto_id: UUID
    producto: str                    # nombre visible
    unidad: str
    cantidad: Decimal
    precio_unitario: Decimal | None  # en la moneda de la compra, sin IVA
    precio_unitario_usd: Decimal | None
    stock: Decimal                   # el stock del producto después de la compra
    precio_promedio_usd: Decimal | None  # el precio de referencia después de la compra (decisión del 13/12/2026)
    precio_de_referencia: bool = False   # sin precio dicho: se valuó al de referencia
    precio_con_iva: Decimal | None = None    # el que se dijo, si traía el IVA adentro
    alicuota: Decimal | None = None          # la de su IVA, en %; None si no lleva
    modelo: str | None = None                    # repuestos: distingue dos con el mismo nombre
    rodado: str | None = None                    # cubiertas
    referencia_anterior_usd: Decimal | None = None   # solo al revisar: el de referencia antes de la compra


@dataclass(frozen=True)
class CompraCargada:
    id: UUID
    fecha: date
    moneda: str
    proveedor: str | None
    tipo_cambio: Decimal | None
    total_usd: Decimal
    monto_ars: Decimal | None
    items: tuple[ItemCargado, ...]
    origen: str
    creado_por: UUID
    creado_en: datetime
    creado_por_nombre: str | None = None
    puede_anular: bool = False       # el dueño anula todas; el encargado, solo las suyas (RN-09)
    iva: Iva | None = None           # None si no se muestra (apagado, o no ve costos)
    original: MontoOriginal | None = None    # si vino de una factura en pesos y se cargó en dólares


def cargar_compra(conn: psycopg.Connection, datos: DatosCompra) -> UUID:
    """Carga la compra. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    return _cargar(conn, datos, None)


def revisar_compra(conn: psycopg.Connection, datos: DatosCompra) -> tuple[CompraCargada, list[AvisoPrecio]]:
    """Lo que quedaría al cargar, sin cargar: se carga en un punto de guardado y se deshace. Devuelve la compra y
    los avisos de precio (RB-29), que no frenan la carga. Los errores de la base vuelven como ErrorValidacion."""
    resultado = []
    with conn.transaction() as punto:
        avisos: list[AvisoPrecio] = []
        anteriores: dict[UUID, Decimal | None] = {}
        compra = obtener_compra(conn, _cargar(conn, datos, avisos, anteriores))
        items = tuple(replace(i, referencia_anterior_usd=anteriores.get(i.producto_id)) for i in compra.items)
        resultado.append((replace(compra, items=items), avisos))
        raise psycopg.Rollback(punto)
    return resultado[0]


def _cargar(conn: psycopg.Connection, datos: DatosCompra, avisos: list[AvisoPrecio] | None,
            anteriores: dict | None = None) -> UUID:
    with errores_de_la_base(campo="moneda"):     # "todavía no hay tipo de cambio" o un número que desborda
        compra, tipo_cambio = conn.execute(
            "insert into compra (establecimiento_id, fecha, moneda, proveedor, comprobante, proveedor_cuit, "
            "monto_original_ars, tipo_cambio_original, tipo_cambio_original_fuente) "
            "values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s, %s) returning id, tipo_cambio",
            (datos.fecha, datos.moneda, datos.proveedor, datos.comprobante, datos.proveedor_cuit,
             *((o.monto_ars, o.tipo_cambio, o.fuente) if (o := datos.original) else (None,) * 3))).fetchone()
    for n, item in enumerate(datos.items):
        producto = item.producto_id or agregar_desde_catalogo(conn, item.catalogo_id)
        if anteriores is not None and producto not in anteriores:
            fila = conn.execute("select precio_promedio_usd from producto where id = %s and "
                                "establecimiento_id = app.establecimiento_id()", (producto,)).fetchone()
            if fila is None:                     # de otro establecimiento o inexistente: igual que al cargar
                raise NoExiste("El producto no existe.", f"items.{n}")
            anteriores[producto] = fila[0]
        precio, con_iva = item.precio_unitario, None
        if datos.con_iva and precio is not None:
            alicuota = _alicuota(conn, producto)
            if alicuota is not None:
                precio, con_iva = sin_iva(precio, alicuota), precio
        if avisos is not None and precio is not None:
            # RB-29, antes de cargar la línea: después el promedio ya incluye este precio.
            en_usd = precio / tipo_cambio if tipo_cambio else precio
            nombre = _nombre(conn, producto)
            avisos.extend(AvisoPrecio(nombre, f"{nombre}: {a}") for a in avisos_precio(conn, producto, en_usd))
        with errores_de_la_base(campo=f"items.{n}", no_existe="El producto no existe."):
            conn.execute(
                "insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario, "
                "precio_con_iva) values (app.establecimiento_id(), %s, %s, %s, %s, %s)",
                (compra, producto, item.cantidad, precio, con_iva))
    return compra


def _nombre(conn, producto: UUID) -> str:
    return conn.execute("select app.nombre_visible(nombre, concentracion_pct) from producto where id = %s",
                        (producto,)).fetchone()[0]


def _alicuota(conn, producto: UUID) -> Decimal | None:
    fila = conn.execute(f"select {ALICUOTA_SQL} from producto p where p.id = %s and "
                        "p.establecimiento_id = app.establecimiento_id()", (producto,)).fetchone()
    return fila[0] if fila else None             # el producto que no existe lo avisa el insert


def _precio(valor: Decimal | None) -> Decimal | None:
    """Con 4 decimales, como el resto de los precios; con los que guarda la base solo si los necesita."""
    corto = None if valor is None else valor.quantize(Decimal("0.0001"), ROUND_HALF_UP)
    return corto if corto == valor else valor


_CON_ANULADAS = """
    c.id, c.fecha, c.moneda, c.proveedor, c.tipo_cambio, c.total_usd, c.monto_ars, c.origen, c.creado_por,
    c.creado_en, case when c.origen = 'administrador' then 'Administrador' else u.nombre end,
    (app.es_dueno() or c.creado_por = app.usuario_id()),
    c.monto_original_ars, c.tipo_cambio_original, c.tipo_cambio_original_fuente
  from compra c left join usuario u on u.id = c.creado_por
  where c.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and c.anulada_en is null"


def _armar(conn: psycopg.Connection, filas) -> list[CompraCargada]:
    if not filas:
        return []
    items: dict[UUID, list[ItemCargado]] = {f[0]: [] for f in filas}
    for f in conn.execute(
            "select i.compra_id, i.producto_id, app.nombre_visible(p.nombre, p.concentracion_pct), p.unidad, "
            "       i.cantidad, i.precio_unitario, i.precio_unitario_usd, coalesce(s.stock, 0), p.precio_promedio_usd, "
            f"       i.precio_de_referencia, i.precio_con_iva, {ALICUOTA_SQL}, "
            "       case when p.categoria = 'repuesto' then p.modelo end, p.rodado "
            "from compra_item i join producto p on p.id = i.producto_id "
            "left join stock_producto s on s.producto_id = i.producto_id "
            # En el orden en que se cargaron (dentro de una transacción todas tienen la misma hora): el del movimiento.
            "join movimiento_stock m on m.compra_item_id = i.id "
            "where i.compra_id = any(%s) order by m.orden", (list(items),)).fetchall():
        i = ItemCargado(*f[1:])
        items[f[0]].append(replace(i, precio_unitario=_precio(i.precio_unitario),
                                   precio_unitario_usd=_precio(i.precio_unitario_usd),
                                   precio_con_iva=_precio(i.precio_con_iva)))
    con_iva = muestra_iva(conn)
    return [CompraCargada(*f[:7], tuple(items[f[0]]), *f[7:12], iva_de_compra(items[f[0]], f[4]) if con_iva else None,
                          None if f[12] is None else MontoOriginal(*f[12:]))
            for f in filas]


def listar_compras(conn: psycopg.Connection, desde: date, hasta: date) -> list[CompraCargada]:
    """Las compras vigentes entre dos fechas (inclusive), de la más nueva a la más vieja, con sus productos."""
    return _armar(conn, conn.execute(
        f"select {_COLUMNAS} and c.fecha between %s and %s order by c.fecha desc, c.creado_en desc",
        (desde, hasta)).fetchall())


def compras_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[CompraCargada]:
    """Las compras con esos ids, también las anuladas, sin un orden. Para el historial (operaciones/historial.py)."""
    return _armar(conn, conn.execute(f"select {_CON_ANULADAS} and c.id = any(%s)", (ids,)).fetchall())


def obtener_compra(conn: psycopg.Connection, compra_id: UUID) -> CompraCargada:
    filas = conn.execute(f"select {_COLUMNAS} and c.id = %s", (compra_id,)).fetchall()
    if not filas:
        raise NoExiste("La compra no existe o ya está anulada.")
    return _armar(conn, filas)[0]


def fecha_de_carga(conn: psycopg.Connection, comprobante: str | None, proveedor_cuit: str | None) -> datetime | None:
    """Cuándo se cargó una compra vigente con esa factura, o None. Hacen falta los dos datos: otro proveedor puede tener el
    mismo número."""
    if not comprobante or not proveedor_cuit:
        return None
    fila = conn.execute(
        "select creado_en from compra where establecimiento_id = app.establecimiento_id() and proveedor_cuit = %s "
        "and comprobante = %s and anulada_en is null order by creado_en limit 1", (proveedor_cuit, comprobante)).fetchone()
    return fila[0] if fila else None


def anular_compra(conn: psycopg.Connection, compra_id: UUID, motivo: str | None = None) -> None:
    """Anula una compra (RN-09): la base anula sus movimientos de stock y recalcula el promedio. El encargado, solo
    las suyas."""
    try:
        with errores_de_la_base():
            fila = conn.execute(
                "update compra set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
                "where id = %s and anulada_en is null returning id",
                (texto_opcional(motivo, "motivo"), compra_id)).fetchone()
    except SinPermiso as e:
        if "sus propias cargas" in str(e):
            raise SinPermiso("Solo podés anular las compras que cargaste vos.") from None
        raise
    if fila is None:
        raise NoExiste("La compra no existe o ya está anulada.")
