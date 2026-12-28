"""Uso de silobolsas, repuestos y otros (RF-19, RN-15, RN-32; pedido del dueño del 26/12/2026).

"Se usó 1 silobolsa", "cambié 2 filtros". Lo usado sale del stock con un movimiento "uso_repuesto" (repuestos) o "uso"
(silobolsas y otros), que guarda su costo del momento (RN-10). No es un insumo de labor (RN-36). Armar una silobolsa de
grano carga sola el uso de la vacía (28/12/2026, operaciones/silobolsas.py), que se anula con ella. El stock puede quedar negativo: se avisa y queda marcado (RN-32). Para corregir un uso se
anula, que devuelve el stock (RN-09), y se vuelve a cargar. La usan el panel y el bot.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero, numero_legible
from micampo.operaciones.productos import SE_SUMAN

TIPOS_MOVIMIENTO = ("uso_repuesto", "uso")
CANTIDAD_MAXIMA = Decimal("99999999999")     # numeric(14, 3)
_UNIDAD = {"l": ("litro", "litros"), "kg": ("kilo", "kilos"), "unidad": ("unidad", "unidades"),
           "m": ("metro", "metros"), "bolsa": ("bolsa", "bolsas")}
DE_UNA_ARMADA = "Ese uso es de una silobolsa armada: para anularlo, anulá la silobolsa."
NO_SE_USA_ASI = "Ese producto se usa en una labor: acá van las silobolsas, los repuestos y los otros."


@dataclass(frozen=True)
class DatosUso:
    fecha: date
    producto_id: UUID
    cantidad: Decimal                # en la unidad del producto


@dataclass(frozen=True)
class UsoCargado:
    id: UUID
    fecha: date
    producto_id: UUID
    producto: str                    # nombre visible
    categoria: str
    unidad: str
    modelo: str | None               # repuestos
    rodado: str | None               # cubiertas
    cantidad: Decimal                # lo que se usó, en positivo
    stock: Decimal                   # el stock del producto hoy, ya descontado
    origen: str
    creado_por: UUID
    creado_en: datetime
    creado_por_nombre: str | None
    puede_anular: bool               # el dueño anula todos; el encargado, solo los suyos (RN-09); no el de una armada
    silobolsa_id: UUID | None        # la silobolsa de grano que se armó con esta vacía
    silobolsa: str | None

    @property
    def aviso(self) -> str | None:
        """RN-32: se permite que quede en negativo, pero se dice."""
        if self.stock >= 0:
            return None
        return f"Ojo: el stock de {self.producto} queda en {cuanto(self.stock, self.unidad)}. Revisalo."


def cuanto(cantidad: Decimal, unidad: str) -> str:
    """«1 unidad», «2,5 kilos», «-1 unidades»."""
    una, varias = _UNIDAD.get(unidad, (unidad, unidad))
    return f"{numero_legible(cantidad, 3)} {una if cantidad == 1 else varias}"


def preparar_uso(*, hoy: date, fecha: date | None, producto_id: UUID | None, cantidad) -> DatosUso:
    fecha_pasada(fecha, hoy, "del uso")
    if producto_id is None:
        raise ErrorValidacion("Falta el producto.", "producto_id")
    c = numero(cantidad, "cantidad", "la cantidad", maximo=CANTIDAD_MAXIMA).quantize(Decimal("0.001"), ROUND_HALF_UP)
    if c <= 0:                                   # la base guarda 3 decimales
        raise ErrorValidacion("La cantidad tiene que ser más que cero.", "cantidad")
    return DatosUso(fecha, producto_id, c)


def cargar_uso(conn: psycopg.Connection, datos: DatosUso) -> UUID:
    """Carga el uso. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    fila = conn.execute(
        "select categoria from producto where id = %s and establecimiento_id = app.establecimiento_id()",
        (datos.producto_id,)).fetchone()
    if fila is None:
        raise NoExiste("El producto no existe.", "producto_id")
    if fila[0] not in SE_SUMAN:
        raise ErrorValidacion(NO_SE_USA_ASI, "producto_id")
    with errores_de_la_base(campo="cantidad"):
        return conn.execute(
            "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo) "
            "values (app.establecimiento_id(), %s, %s, %s, %s) returning id",
            (datos.producto_id, datos.fecha, -datos.cantidad, "uso_repuesto" if fila[0] == "repuesto" else "uso")).fetchone()[0]


def revisar_uso(conn: psycopg.Connection, datos: DatosUso) -> UsoCargado:
    """Lo que quedaría al cargar, sin cargar: se carga en un punto de guardado y se deshace."""
    resultado = []
    with conn.transaction() as punto:
        resultado.append(obtener_uso(conn, cargar_uso(conn, datos)))
        raise psycopg.Rollback(punto)
    return resultado[0]


_CON_ANULADOS = """
    m.id, m.fecha, m.producto_id, app.nombre_visible(p.nombre, p.concentracion_pct), p.categoria, p.unidad,
    case when p.categoria = 'repuesto' then p.modelo end, p.rodado, -m.cantidad, coalesce(s.stock, 0),
    m.origen, m.creado_por, m.creado_en, case when m.origen = 'administrador' then 'Administrador' else u.nombre end,
    (m.silobolsa_id is null and (app.es_dueno() or m.creado_por = app.usuario_id())), m.silobolsa_id, sb.nombre
  from movimiento_stock m
  join producto p on p.id = m.producto_id
  left join stock_producto s on s.producto_id = m.producto_id
  left join usuario u on u.id = m.creado_por
  left join silobolsa sb on sb.id = m.silobolsa_id
  where m.establecimiento_id = app.establecimiento_id() and m.tipo in ('uso_repuesto', 'uso')"""

_VIGENTES = f"{_CON_ANULADOS} and m.anulada_en is null"


def listar_usos(conn: psycopg.Connection, desde: date, hasta: date) -> list[UsoCargado]:
    """Los usos vigentes entre dos fechas (inclusive), del más nuevo al más viejo."""
    return [UsoCargado(*f) for f in conn.execute(
        f"select {_VIGENTES} and m.fecha between %s and %s order by m.fecha desc, m.orden desc",
        (desde, hasta)).fetchall()]


def usos_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[UsoCargado]:
    """Los usos con esos ids, también los anulados, sin un orden. Para el historial (operaciones/historial.py)."""
    return [UsoCargado(*f) for f in conn.execute(f"select {_CON_ANULADOS} and m.id = any(%s)", (ids,)).fetchall()]


def obtener_uso(conn: psycopg.Connection, uso_id: UUID) -> UsoCargado:
    fila = conn.execute(f"select {_VIGENTES} and m.id = %s", (uso_id,)).fetchone()
    if fila is None:
        raise NoExiste("El uso no existe o ya está anulado.")
    return UsoCargado(*fila)


def anular_uso(conn: psycopg.Connection, uso_id: UUID, motivo: str | None = None) -> None:
    """Anula un uso (RN-09): el stock vuelve. El encargado, solo los suyos."""
    try:
        with errores_de_la_base():
            fila = conn.execute(
                "update movimiento_stock set anulada_en = now(), anulada_por = app.usuario_id(), "
                "motivo_anulacion = %s where id = %s and establecimiento_id = app.establecimiento_id() "
                "and tipo in ('uso_repuesto', 'uso') and anulada_en is null returning id",
                (texto_opcional(motivo, "motivo"), uso_id)).fetchone()
    except SinPermiso as e:
        if "sus propias cargas" in str(e):
            raise SinPermiso("Solo podés anular los usos que cargaste vos.") from None
        if "anulando la silobolsa" in str(e):
            raise SinPermiso(DE_UNA_ARMADA) from None
        raise
    if fila is None:
        raise NoExiste("El uso no existe o ya está anulado.")
