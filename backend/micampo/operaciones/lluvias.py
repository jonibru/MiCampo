"""Lluvias por establecimiento: fecha y mm, solo como registro (RF-35)."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional

MM_MAXIMO = Decimal("1000")


def normalizar_mm(valor) -> Decimal:
    """Los mm se guardan con un decimal; se redondea acá para mostrar en la confirmación lo mismo que se guarda."""
    try:
        crudo = Decimal(str(valor).replace(",", "."))
        if not crudo.is_finite():
            raise ErrorValidacion("Los mm tienen que ser un número.", "mm")
        if crudo < 0:                           # antes de redondear: -0,04 es negativo, no 0
            raise ErrorValidacion("Los mm no pueden ser negativos.", "mm")
        mm = crudo.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ErrorValidacion("Los mm tienen que ser un número.", "mm") from None
    return mm.copy_abs()                        # "-0" se muestra y se guarda como 0.0


def validar_lluvia(fecha: date, mm, hoy: date) -> Decimal:
    """Reglas fijas de una lluvia. Devuelve los mm normalizados."""
    mm = normalizar_mm(mm)
    if mm < 0:
        raise ErrorValidacion("Los mm no pueden ser negativos.", "mm")
    if mm > MM_MAXIMO:
        raise ErrorValidacion(f"No puede haber más de {MM_MAXIMO:.0f} mm en una lluvia.", "mm")
    if fecha > hoy:
        raise ErrorValidacion("La fecha de la lluvia no puede ser futura.", "fecha")
    return mm


def cargar_lluvia(conn: psycopg.Connection, fecha: date, mm, hoy: date) -> UUID:
    """Carga una lluvia. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    mm = validar_lluvia(fecha, mm, hoy)
    return conn.execute(
        "insert into lluvia (establecimiento_id, fecha, mm) values (app.establecimiento_id(), %s, %s) returning id",
        (fecha, mm),
    ).fetchone()[0]


def mm_cargados_el(conn: psycopg.Connection, fecha: date) -> Decimal | None:
    """Lo que ya hay cargado ese día (sin anuladas). None si no hay nada."""
    return conn.execute(
        "select sum(mm) from lluvia where establecimiento_id = app.establecimiento_id() "
        "and fecha = %s and anulada_en is null",
        (fecha,),
    ).fetchone()[0]


def formatear_mm(valor) -> str:
    """Para mostrar: 20 → "20", 12.5 → "12,5"."""
    return f"{Decimal(valor):.1f}".removesuffix(".0").replace(".", ",")


def avisos_lluvia(conn: psycopg.Connection, fecha: date) -> list[str]:
    """Avisos que no frenan la carga, los mismos en el bot y en el panel: ese día ya hay lluvia cargada."""
    ya = mm_cargados_el(conn, fecha)
    return [] if ya is None else [f"Ojo: ese día ya hay {formatear_mm(ya)} mm cargados."]


@dataclass(frozen=True)
class ResumenLluvia:
    desde: date
    hasta: date
    total_mm: Decimal
    dias: list[tuple[date, Decimal]]


def resumen_lluvia(conn: psycopg.Connection, desde: date, hasta: date) -> ResumenLluvia:
    """Total y detalle por día entre dos fechas (inclusive), sin anuladas."""
    dias = conn.execute(
        "select fecha, sum(mm) from lluvia where establecimiento_id = app.establecimiento_id() "
        "and fecha between %s and %s and anulada_en is null group by fecha order by fecha",
        (desde, hasta),
    ).fetchall()
    return ResumenLluvia(desde, hasta, sum((mm for _, mm in dias), Decimal("0")), [(f, mm) for f, mm in dias])


@dataclass(frozen=True)
class LluviaCargada:
    id: UUID
    fecha: date
    mm: Decimal
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool


_CON_ANULADAS = """
    l.id, l.fecha, l.mm, l.origen, l.creado_por,
    case when l.origen = 'administrador' then 'Administrador' else u.nombre end, l.creado_en,
    (app.es_dueno() or l.creado_por = app.usuario_id())
  from lluvia l left join usuario u on u.id = l.creado_por
  where l.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and l.anulada_en is null"


def listar_lluvias(conn: psycopg.Connection, desde: date, hasta: date) -> list[LluviaCargada]:
    """Cada lluvia vigente entre dos fechas (inclusive), de la más nueva a la más vieja, con su id para anularla.

    puede_anular sigue la misma regla que app.reglas_carga: el dueño, cualquiera; el encargado, solo las suyas.
    Lo que cargó el administrador figura a nombre de "Administrador" (decisión del 3/12/2026). Otro nombre puede
    faltar si esa persona no es visible para el usuario (RLS).
    """
    filas = conn.execute(
        f"select {_COLUMNAS} and l.fecha between %s and %s order by l.fecha desc, l.creado_en desc", (desde, hasta)
    ).fetchall()
    return [LluviaCargada(*f) for f in filas]


def lluvias_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[LluviaCargada]:
    """Las lluvias con esos ids, también las anuladas, sin un orden. Para el historial (operaciones/historial.py)."""
    return [LluviaCargada(*f) for f in conn.execute(f"select {_CON_ANULADAS} and l.id = any(%s)", (ids,)).fetchall()]


def obtener_lluvia(conn: psycopg.Connection, lluvia_id: UUID) -> LluviaCargada:
    fila = conn.execute(f"select {_COLUMNAS} and l.id = %s", (lluvia_id,)).fetchone()
    if fila is None:
        raise NoExiste("La lluvia no existe o ya está anulada.")
    return LluviaCargada(*fila)


def anular_lluvia(conn: psycopg.Connection, lluvia_id: UUID, motivo: str | None = None) -> None:
    """Anula una lluvia (RN-09): no se borra, queda marcada con quién, cuándo y por qué.

    Un motivo en blanco va nulo, nunca vacío. Si el encargado intenta anular una carga ajena, la base lo frena
    (app.reglas_carga) y acá se avisa con SinPermiso; la transacción queda abortada y quien llama la descarta.
    """
    try:
        fila = conn.execute(
            "update lluvia set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
            "where id = %s and anulada_en is null returning id",
            (texto_opcional(motivo, "motivo"), lluvia_id),
        ).fetchone()
    except psycopg.errors.InsufficientPrivilege as e:
        if "sus propias cargas" not in (e.diag.message_primary or ""):
            raise
        raise SinPermiso("Solo podés anular las lluvias que cargaste vos.") from None
    if fila is None:
        raise NoExiste("La lluvia no existe o ya está anulada.")
