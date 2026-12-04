"""Consultas del bot: un conjunto fijo, con datos calculados por el sistema (RB-17).

El modelo solo elige la consulta y sus parámetros (por ejemplo, "lluvia" y "este_mes"). El período se convierte en
fechas acá, con reglas fijas, y el número sale de la misma operación que usa el panel: el bot responde con los
mismos números que el panel (HU-07).

Permisos por rol (RB-18): las lluvias las ven el dueño y el encargado. Las consultas de costos, márgenes y ventas,
cuando se sumen, tienen que pasar por app.visibilidad antes de responder.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

import psycopg

from micampo.fechas import MESES
from micampo.operaciones.lluvias import resumen_lluvia

PERIODOS = ("hoy", "ayer", "esta_semana", "semana_pasada", "ultimos_dias", "este_mes", "mes_pasado", "mes",
            "este_anio", "anio")
CONSULTAS = ("lluvia", "no_disponible")
MAX_DIAS_DETALLE = 7

NO_DISPONIBLE = "Por ahora solo te puedo decir cuánto llovió. Lo demás fijate en el panel."
NO_ENTENDI_PERIODO = "No entendí de qué período. Probá, por ejemplo: «¿cuánto llovió este mes?»."


@dataclass(frozen=True)
class Periodo:
    desde: date
    hasta: date
    nombre: str      # cómo se dice en la respuesta: "este mes", "en octubre de 2026"


def _fmt(d: date) -> str:
    return f"{d.day}/{d.month}"


def _mes(anio: int, mes: int, referencia: date) -> tuple[date, date]:
    return date(anio, mes, 1), min(date(anio, mes, monthrange(anio, mes)[1]), referencia)


def resolver_periodo(eleccion: dict, referencia: date) -> Periodo | None:
    """Convierte el período elegido por el modelo en fechas. Nunca pasa de la referencia (el día del mensaje)."""
    p = eleccion.get("periodo")
    mes, anio, dias = eleccion.get("mes"), eleccion.get("anio"), eleccion.get("dias")
    if p == "hoy":
        return Periodo(referencia, referencia, "hoy")
    if p == "ayer":
        ayer = referencia - timedelta(days=1)
        return Periodo(ayer, ayer, "ayer")
    if p == "esta_semana":
        return Periodo(referencia - timedelta(days=referencia.weekday()), referencia, "esta semana")
    if p == "semana_pasada":
        lunes = referencia - timedelta(days=referencia.weekday() + 7)
        return Periodo(lunes, lunes + timedelta(days=6), "la semana pasada")
    if p == "ultimos_dias":
        if not isinstance(dias, int) or not 1 <= dias <= 366:
            return None
        return Periodo(referencia - timedelta(days=dias - 1), referencia, f"los últimos {dias} días")
    if p == "este_mes":
        return Periodo(*_mes(referencia.year, referencia.month, referencia), "este mes")
    if p == "mes_pasado":
        anio_, mes_ = (referencia.year, referencia.month - 1) if referencia.month > 1 else (referencia.year - 1, 12)
        return Periodo(*_mes(anio_, mes_, referencia), f"en {MESES[mes_ - 1]}")
    if p == "mes":
        if not isinstance(mes, int) or not 1 <= mes <= 12:
            return None
        if anio is None:   # sin año: el último que ya empezó
            anio = referencia.year if mes <= referencia.month else referencia.year - 1
        if not isinstance(anio, int) or date(anio, mes, 1) > referencia:
            return None
        return Periodo(*_mes(anio, mes, referencia), f"en {MESES[mes - 1]} de {anio}")
    if p == "este_anio":
        return Periodo(date(referencia.year, 1, 1), referencia, f"en lo que va de {referencia.year}")
    if p == "anio":
        if not isinstance(anio, int) or anio > referencia.year or anio < 2000:
            return None
        return Periodo(date(anio, 1, 1), min(date(anio, 12, 31), referencia), f"en {anio}")
    return None


def _mm(valor) -> str:
    return f"{valor:.1f}".removesuffix(".0").replace(".", ",")


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date) -> tuple[str, dict]:
    """Calcula y arma la respuesta. Devuelve el texto y el detalle para la traza del mensaje."""
    if eleccion.get("consulta") != "lluvia":
        return NO_DISPONIBLE, {"consulta": eleccion.get("consulta")}
    periodo = resolver_periodo(eleccion, referencia)
    if periodo is None:
        return NO_ENTENDI_PERIODO, {"consulta": "lluvia", "periodo": None}
    r = resumen_lluvia(conn, periodo.desde, periodo.hasta)
    rango = (f"del {_fmt(periodo.desde)} al {_fmt(periodo.hasta)}" if periodo.desde != periodo.hasta
             else f"el {_fmt(periodo.desde)}")
    detalle = {"consulta": "lluvia", "desde": periodo.desde.isoformat(), "hasta": periodo.hasta.isoformat(),
               "total_mm": str(r.total_mm), "dias": len(r.dias)}
    if not r.dias:
        return f"No hay lluvias cargadas {periodo.nombre} ({rango}).", detalle
    dias = "1 día" if len(r.dias) == 1 else f"{len(r.dias)} días"
    texto = f"{periodo.nombre[0].upper()}{periodo.nombre[1:]} ({rango}) llovieron {_mm(r.total_mm)} mm en {dias}"
    if 1 < len(r.dias) <= MAX_DIAS_DETALLE:
        texto += ": " + ", ".join(f"{_fmt(f)} {_mm(mm)} mm" for f, mm in r.dias)
    return texto + ".", detalle
