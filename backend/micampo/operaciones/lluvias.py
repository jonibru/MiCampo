"""Lluvias por establecimiento: fecha y mm, solo como registro (RF-35)."""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion

MM_MAXIMO = Decimal("1000")


def normalizar_mm(valor) -> Decimal:
    """Los mm se guardan con un decimal; se redondea acá para mostrar en la confirmación lo mismo que se guarda."""
    try:
        mm = Decimal(str(valor).replace(",", ".")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ErrorValidacion("Los mm tienen que ser un número.") from None
    if not mm.is_finite():
        raise ErrorValidacion("Los mm tienen que ser un número.")
    return mm


def validar_lluvia(fecha: date, mm, hoy: date) -> Decimal:
    """Reglas fijas de una lluvia. Devuelve los mm normalizados."""
    mm = normalizar_mm(mm)
    if mm < 0:
        raise ErrorValidacion("Los mm no pueden ser negativos.")
    if mm > MM_MAXIMO:
        raise ErrorValidacion(f"No puede haber más de {MM_MAXIMO:.0f} mm en una lluvia.")
    if fecha > hoy:
        raise ErrorValidacion("La fecha de la lluvia no puede ser futura.")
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


def anular_lluvia(conn: psycopg.Connection, lluvia_id: UUID, motivo: str | None = None) -> None:
    """Anula una lluvia (RN-09): no se borra, queda marcada con quién, cuándo y por qué."""
    fila = conn.execute(
        "update lluvia set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
        "where id = %s and anulada_en is null returning id",
        (motivo, lluvia_id),
    ).fetchone()
    if fila is None:
        raise ErrorValidacion("La lluvia no existe o ya está anulada.")
