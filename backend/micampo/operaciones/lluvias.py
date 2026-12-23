"""Lluvias por establecimiento: fecha, mm y, si se dice, el punto donde se midió; solo como registro (RF-35).

Los mm de un día son el promedio de los puntos medidos ese día (pedido del 22/12/2026): primero se suma lo de cada
punto, porque puede haber dos chaparrones, y después se promedia. Un punto sin dato ese día no cuenta como cero; si no
llovió ahí, se carga un 0. La lluvia sin punto («General») es un punto más. El total de un período es la suma de los
promedios de cada día, redondeados a un decimal, así coincide con el calendario.
"""
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.puntos_lluvia import GENERAL, Punto, obtener_punto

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


def _punto_en_uso(conn: psycopg.Connection, punto_id: UUID) -> Punto:
    try:
        punto = obtener_punto(conn, punto_id)
    except NoExiste as e:
        raise ErrorValidacion(str(e), "punto_id") from None
    if punto.archivado:
        raise ErrorValidacion(f"El punto {punto.nombre} está archivado.", "punto_id")
    return punto


def cargar_lluvia(conn: psycopg.Connection, fecha: date, mm, hoy: date, punto_id: UUID | None = None) -> UUID:
    """Carga una lluvia. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    mm = validar_lluvia(fecha, mm, hoy)
    if punto_id is not None:
        _punto_en_uso(conn, punto_id)
    return conn.execute(
        "insert into lluvia (establecimiento_id, fecha, mm, punto_id) "
        "values (app.establecimiento_id(), %s, %s, %s) returning id",
        (fecha, mm, punto_id),
    ).fetchone()[0]


def validar_mediciones(conn: psycopg.Connection, fecha: date, mediciones: list[tuple[UUID | None, object]],
                       hoy: date) -> list[tuple[Punto | None, Decimal]]:
    """Las mediciones de un día en varios puntos (el formulario del panel). Cada error dice de cuál es."""
    if not mediciones:
        raise ErrorValidacion("Escribí los mm de al menos un punto.", "mediciones")
    if len({p for p, _ in mediciones}) < len(mediciones):
        raise ErrorValidacion("Hay un punto repetido.", "mediciones")
    revisadas = []
    for n, (punto_id, mm) in enumerate(mediciones):
        try:
            revisadas.append((_punto_en_uso(conn, punto_id) if punto_id else None, validar_lluvia(fecha, mm, hoy)))
        except ErrorValidacion as e:
            raise ErrorValidacion(str(e), e.campo if e.campo == "fecha" else f"mediciones.{n}.{e.campo}") from None
    return revisadas


def cargar_mediciones(conn: psycopg.Connection, fecha: date, mediciones: list[tuple[UUID | None, object]],
                      hoy: date) -> list[UUID]:
    """Una lluvia por punto, todas en la misma transacción (RNF-01)."""
    return [cargar_lluvia(conn, fecha, mm, hoy, punto.id if punto else None)
            for punto, mm in validar_mediciones(conn, fecha, mediciones, hoy)]


def promedio(mediciones: Iterable[tuple[Hashable, Decimal]]) -> Decimal:
    """El promedio de un día: suma lo de cada punto y promedia los puntos (la misma cuenta que _DIAS)."""
    por_punto: dict[Hashable, Decimal] = {}
    for punto, mm in mediciones:
        por_punto[punto] = por_punto.get(punto, Decimal("0")) + Decimal(mm)
    return (sum(por_punto.values()) / len(por_punto)).quantize(Decimal("0.1"), ROUND_HALF_UP)


def por_punto(conn: psycopg.Connection, desde: date, hasta: date) -> list[tuple[UUID | None, str, Decimal]]:
    """(id del punto, nombre, mm sumados) de cada punto con mediciones en el período; «General», al final."""
    return conn.execute(
        "select l.punto_id, coalesce(p.nombre, %s), sum(l.mm) from lluvia l left join punto_lluvia p on p.id = l.punto_id "
        "where l.establecimiento_id = app.establecimiento_id() and l.fecha between %s and %s and l.anulada_en is null "
        "group by l.punto_id, p.nombre order by l.punto_id is null, lower(p.nombre)", (GENERAL, desde, hasta)).fetchall()


def mm_cargados_el(conn: psycopg.Connection, fecha: date) -> Decimal | None:
    """Los mm de ese día (sin anuladas), con el promedio de los puntos. None si no hay nada."""
    dias = resumen_lluvia(conn, fecha, fecha).dias
    return dias[0][1] if dias else None


def formatear_mm(valor) -> str:
    """Para mostrar: 20 → "20", 12.5 → "12,5"."""
    return f"{Decimal(valor):.1f}".removesuffix(".0").replace(".", ",")


def avisos_lluvia(conn: psycopg.Connection, fecha: date, punto_id: UUID | None = None, *,
                  en_punto: bool = False) -> list[str]:
    """Avisos que no frenan la carga, los mismos en el bot y en el panel: ese día ya hay lluvia cargada. En un punto
    se mira ese punto y la general, que se promedia con él. `en_punto` sin id: un punto que todavía no se creó."""
    cargados = por_punto(conn, fecha, fecha)
    if punto_id is None and not en_punto:
        if not cargados:
            return []
        como = " (promedio de los puntos)" if any(p for p, _, _ in cargados) else ""
        return [f"Ojo: ese día ya hay {formatear_mm(mm_cargados_el(conn, fecha))} mm cargados{como}."]
    avisos = [f"Ojo: ese día ya hay {formatear_mm(mm)} mm cargados en {nombre}."
              for p, nombre, mm in cargados if p is not None and p == punto_id]
    return avisos + [f"Ojo: ese día ya hay {formatear_mm(mm)} mm cargados sin punto, que entran en el promedio."
                     for p, _, mm in cargados if p is None]


def avisos_mediciones(conn: psycopg.Connection, fecha: date, puntos: list[UUID | None]) -> list[str]:
    """Los avisos de varias mediciones del mismo día, sin repetir."""
    return list(dict.fromkeys(a for p in puntos for a in avisos_lluvia(conn, fecha, p)))


@dataclass(frozen=True)
class ResumenLluvia:
    desde: date
    hasta: date
    total_mm: Decimal
    dias: list[tuple[date, Decimal]]


def resumen_lluvia(conn: psycopg.Connection, desde: date, hasta: date, punto_id: UUID | None = None) -> ResumenLluvia:
    """Total y detalle por día entre dos fechas (inclusive), sin anuladas: el promedio de los puntos o, con
    `punto_id`, solo lo de ese punto."""
    dias = conn.execute(
        "select fecha, round(avg(mm), 1) from ("
        "  select fecha, punto_id, sum(mm) as mm from lluvia where establecimiento_id = app.establecimiento_id() "
        "  and fecha between %s and %s and anulada_en is null and (%s::uuid is null or punto_id = %s) "
        "  group by fecha, punto_id) p group by fecha order by fecha",
        (desde, hasta, punto_id, punto_id),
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
    punto_id: UUID | None = None
    punto: str | None = None                     # None: general


_CON_ANULADAS = """
    l.id, l.fecha, l.mm, l.origen, l.creado_por,
    case when l.origen = 'administrador' then 'Administrador' else u.nombre end, l.creado_en,
    (app.es_dueno() or l.creado_por = app.usuario_id()), l.punto_id, p.nombre
  from lluvia l left join usuario u on u.id = l.creado_por left join punto_lluvia p on p.id = l.punto_id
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
