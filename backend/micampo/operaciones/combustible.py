"""Combustible: gasoil comprado y gasoil traído, y cuánto queda a favor (RF-45; decisión del 23/12/2026).

"Compré 5000 litros de gasoil" y "trajeron 5000 litros" son dos cosas: se compra una cantidad y la van trayendo de a
poco. Cada carga es de un tipo (TIPOS): una compra suma a favor, una entrega (lo trajeron, llegó o se retiró) resta, y lo
que se compró y trajeron en el momento no mueve el saldo. El saldo a favor es la suma de las cargas vigentes, no una
columna: lo que falta que traigan, no lo que hay en el tanque. Puede quedar negativo si falta cargar una compra: se
permite y se avisa (RN-32).

No es un costo: el precio de referencia de cada labor ya incluye el combustible (RN-11) y sumar además la compra lo
contaría dos veces, así que no entra en ningún gasto (operaciones/gastos.py). El precio va solo en la compra y es
opcional, por litro o total, en pesos por defecto o en US$; en pesos, la base usa el tipo de cambio actual (RN-01,
RN-16). Se guarda como se dijo, con la marca de si trae el IVA adentro, que es lo habitual (operaciones/iva.py).
"""
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero_opcional, numero
from micampo.operaciones.iva import Iva, iva_de_gasoil, muestra_iva

TIPOS = ("compra", "entrega", "compra_entregada")
MONEDAS = ("ARS", "USD")
LITROS_MAXIMO = Decimal("9999999999")       # numeric(12, 2)
IMPORTE_MAXIMO = Decimal("999999999999")    # entra en numeric(16, 4) y numeric(18, 2)


@dataclass(frozen=True)
class DatosCombustible:
    tipo: str                       # uno de TIPOS
    fecha: date
    litros: Decimal
    moneda: str
    precio_litro: Decimal | None    # uno de los dos, o ninguno
    total: Decimal | None
    proveedor: str | None = None    # a quién se compró o quién lo trajo; el saldo es uno solo
    con_iva: bool = True            # si el precio dicho trae el IVA adentro

    def importe(self) -> Decimal | None:
        """El total en la moneda de la carga, dicho o calculado; None sin precio."""
        if self.precio_litro is None:
            return self.total
        return (self.litros * self.precio_litro).quantize(Decimal("0.01"), ROUND_HALF_UP)


def preparar_combustible(*, hoy: date, tipo: str | None, fecha: date | None, litros, precio_litro=None, total=None,
                         moneda: str | None = None, proveedor: str | None = None,
                         con_iva: bool | None = None) -> DatosCombustible:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md)."""
    if tipo not in TIPOS:
        raise ErrorValidacion("Decí si compraste el gasoil o si te lo trajeron.", "tipo")
    fecha_pasada(fecha, hoy, "de la carga")
    l = numero(litros, "litros", "los litros", maximo=LITROS_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if l <= 0:                                   # la base guarda los litros con 2 decimales
        raise ErrorValidacion("Los litros tienen que ser más que cero.", "litros")
    moneda = "ARS" if moneda is None else moneda
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del precio.", "moneda")
    precio = numero_opcional(precio_litro, "precio_litro", "el precio por litro", maximo=IMPORTE_MAXIMO)
    tot = numero_opcional(total, "importe_total", "el total", maximo=IMPORTE_MAXIMO)
    if precio is not None and tot is not None:
        raise ErrorValidacion("Va el precio por litro o el total, no los dos.", "precio_litro")
    if precio is not None:
        corto = precio.quantize(Decimal("0.0001"), ROUND_HALF_UP)
        if corto <= 0:
            raise ErrorValidacion("El precio por litro tiene que ser más que cero.", "precio_litro")
        if corto == precio:
            precio = corto
        else:                                    # 1200,55 los mil litros: por litro no entra en la base, el total sí
            precio, tot = None, l * precio
    if tot is not None:
        tot = tot.quantize(Decimal("0.01"), ROUND_HALF_UP)
        if tot <= 0:
            raise ErrorValidacion("El total tiene que ser más que cero.", "importe_total")
    if tipo == "entrega" and (precio is not None or tot is not None):
        raise ErrorValidacion("El precio va en la compra, no en lo que trajeron.", "precio_litro")
    if con_iva is not None and not isinstance(con_iva, bool):
        raise ErrorValidacion("Decí si el precio es con IVA o sin IVA.", "precio_con_iva")
    return DatosCombustible(tipo, fecha, l, moneda, precio, tot, texto_opcional(proveedor, "proveedor"),
                            con_iva is not False)


def cargar_combustible(conn: psycopg.Connection, datos: DatosCombustible) -> UUID:
    """Carga el gasoil comprado o traído. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    with errores_de_la_base(campo="moneda"):  # solo "todavía no hay tipo de cambio" o un número que desborda
        return conn.execute(
            "insert into combustible (establecimiento_id, tipo, fecha, litros, moneda, precio_litro, total, proveedor, "
            "precio_con_iva) values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s, %s) returning id",
            (datos.tipo, datos.fecha, datos.litros, datos.moneda, datos.precio_litro, datos.total,
             datos.proveedor, datos.con_iva)).fetchone()[0]


# Lo que cada carga suma al saldo a favor y lo que quedaba después de ella, por la fecha de la carga y, el mismo día, por
# cuándo se cargó. Cuenta todas las vigentes, así el saldo de una fila no depende de qué período se mire.
_SALDOS = """
    select id, tipo, fecha, creado_en, litros,
           sum(case tipo when 'compra' then litros when 'entrega' then -litros else 0.00 end)
             over (order by fecha, creado_en, id) as saldo
      from combustible
     where establecimiento_id = app.establecimiento_id() and anulada_en is null"""


@dataclass(frozen=True)
class SaldoCombustible:
    a_favor: Decimal          # comprado - traido; negativo si trajeron más de lo que figura comprado
    comprado: Decimal         # todo lo comprado, también lo que trajeron en el momento
    traido: Decimal
    tope: Decimal             # lo que había a favor después de la última compra: el camión lleno del panel
    nivel: int                # cuánto queda de ese tope, de 0 a 100 (0 solo si no queda nada)


def saldo_combustible(conn: psycopg.Connection) -> SaldoCombustible:
    """Cuánto gasoil comprado falta que traigan. La misma cuenta para el bot y el panel. Después de la última compra solo
    hay entregas, así que el saldo nunca pasa del tope."""
    a_favor, comprado, traido, tope = conn.execute(
        f"""with saldos as ({_SALDOS})
            select coalesce(sum(litros) filter (where tipo = 'compra'), 0.00)
                     - coalesce(sum(litros) filter (where tipo = 'entrega'), 0.00),
                   coalesce(sum(litros) filter (where tipo <> 'entrega'), 0.00),
                   coalesce(sum(litros) filter (where tipo <> 'compra'), 0.00),
                   coalesce((array_agg(saldo order by fecha desc, creado_en desc, id desc)
                               filter (where tipo = 'compra'))[1], 0.00)
              from saldos""").fetchone()
    nivel = 0 if a_favor <= 0 else max(1, int((100 * a_favor / tope).quantize(Decimal(1), ROUND_HALF_UP)))
    return SaldoCombustible(a_favor, comprado, traido, tope, nivel)


@dataclass(frozen=True)
class CombustibleCargado:
    id: UUID
    tipo: str                        # uno de TIPOS
    fecha: date
    litros: Decimal
    moneda: str
    precio_litro: Decimal | None     # lo dicho o calculado (total / litros), en la moneda de la carga; None sin precio
    importe_total: Decimal | None    # en la moneda de la carga
    tipo_cambio: Decimal | None
    total_usd: Decimal | None        # informativo: no suma a ningún costo
    precio_litro_usd: Decimal | None
    proveedor: str | None
    saldo: Decimal | None            # lo que quedaba a favor después de esta carga; None si está anulada
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool
    precio_con_iva: bool             # si lo dicho trae el IVA adentro
    iva: Iva | None = None           # None si no se muestra o no hay precio de una compra


# Con las anuladas: cada consulta pide solo las vigentes si hace falta.
_SELECT = f"""with saldos as ({_SALDOS})
  select c.id, c.tipo, c.fecha, c.litros, c.moneda,
    coalesce(c.precio_litro, round(c.total / c.litros, 4)), coalesce(c.total, round(c.litros * c.precio_litro, 2)),
    c.tipo_cambio, c.total_usd, c.precio_litro_usd, c.proveedor, s.saldo, c.origen, c.creado_por,
    case when c.origen = 'administrador' then 'Administrador' else u.nombre end, c.creado_en,
    (app.es_dueno() or c.creado_por = app.usuario_id()), c.precio_con_iva
  from combustible c left join usuario u on u.id = c.creado_por left join saldos s on s.id = c.id
  where c.establecimiento_id = app.establecimiento_id()"""


def _armar(conn: psycopg.Connection, filas) -> list[CombustibleCargado]:
    cargas = [CombustibleCargado(*f) for f in filas]
    if not cargas or not muestra_iva(conn):
        return cargas
    # Una entrega vieja puede tener precio: el IVA va solo en lo que se compró, para no contarlo dos veces.
    return [c if c.importe_total is None or c.tipo == "entrega" else
            replace(c, iva=iva_de_gasoil(c.importe_total, c.total_usd, c.precio_con_iva, c.moneda == "ARS"))
            for c in cargas]


def listar_combustible(conn: psycopg.Connection, desde: date, hasta: date) -> list[CombustibleCargado]:
    """Las cargas vigentes entre dos fechas (inclusive), de la más nueva a la más vieja."""
    filas = conn.execute(
        f"{_SELECT} and c.anulada_en is null and c.fecha between %s and %s "
        "order by c.fecha desc, c.creado_en desc, c.id desc", (desde, hasta)).fetchall()
    return _armar(conn, filas)


def combustible_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[CombustibleCargado]:
    """Las cargas con esos ids, también las anuladas, sin un orden. Para el historial (operaciones/historial.py)."""
    return _armar(conn, conn.execute(f"{_SELECT} and c.id = any(%s)", (ids,)).fetchall())


def obtener_combustible(conn: psycopg.Connection, combustible_id: UUID) -> CombustibleCargado:
    fila = conn.execute(f"{_SELECT} and c.anulada_en is null and c.id = %s", (combustible_id,)).fetchone()
    if fila is None:
        raise NoExiste("La carga de combustible no existe o ya está anulada.")
    return _armar(conn, [fila])[0]


def anular_combustible(conn: psycopg.Connection, combustible_id: UUID, motivo: str | None = None) -> None:
    """Anula una carga (RN-09): no se borra, queda marcada con quién, cuándo y por qué. El encargado, solo las suyas."""
    try:
        fila = conn.execute(
            "update combustible set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
            "where id = %s and anulada_en is null returning id",
            (texto_opcional(motivo, "motivo"), combustible_id),
        ).fetchone()
    except psycopg.errors.InsufficientPrivilege as e:
        if "sus propias cargas" not in (e.diag.message_primary or ""):
            raise
        raise SinPermiso("Solo podés anular las cargas de combustible que hiciste vos.") from None
    if fila is None:
        raise NoExiste("La carga de combustible no existe o ya está anulada.")
