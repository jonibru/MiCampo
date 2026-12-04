"""Fechas en la hora de Argentina (RB-25).

La fecha de una carga sale de lo que dice la persona ("hoy", "ayer", "el martes", "el 3/12"), no de cuándo llega
el mensaje. Las palabras se resuelven acá, con reglas fijas, contra el día en que se mandó el mensaje (la hora que
pone WhatsApp). El modelo de lenguaje solo copia lo que dijo la persona: así la misma frase da siempre la misma
fecha. Si la persona no dice ningún día, vale el día del mensaje (decisión del equipo, 3/12/2026).
"""
import re
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("America/Argentina/Buenos_Aires")

DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
NOMBRES_DIA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def ahora() -> datetime:
    return datetime.now(ZONA)


def fecha_local(momento: datetime) -> date:
    """El día en Argentina de un momento con zona horaria."""
    if momento.tzinfo is None:
        raise ValueError("el momento tiene que tener zona horaria")
    return momento.astimezone(ZONA).date()


def _normalizar(texto: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_acentos).strip(" .,;:!?¿¡")


def _dia_del_mes(dia: int, referencia: date) -> date | None:
    """El día N más reciente que no sea posterior a la referencia (este mes o el anterior)."""
    anio, mes = referencia.year, referencia.month
    for _ in range(2):
        try:
            candidata = date(anio, mes, dia)
        except ValueError:
            candidata = None
        if candidata is not None and candidata <= referencia:
            return candidata
        anio, mes = (anio, mes - 1) if mes > 1 else (anio - 1, 12)
    return None


def _anio(texto: str | None, referencia: date) -> int:
    if texto is None:
        return referencia.year
    valor = int(texto)
    return valor + 2000 if valor < 100 else valor


def _dia_y_mes(dia: int, mes: int, anio_dicho: str | None, referencia: date) -> date | None:
    """Un día y mes sin año es el más reciente que no sea posterior a la referencia."""
    try:
        if anio_dicho is not None:
            return date(_anio(anio_dicho, referencia), mes, dia)
        candidata = date(referencia.year, mes, dia)
        return candidata if candidata <= referencia else date(referencia.year - 1, mes, dia)
    except ValueError:
        return None


def resolver_fecha(dicho: str | None, referencia: date) -> date | None:
    """Convierte lo que dijo la persona en una fecha. Devuelve None si no se entiende (el bot pregunta, RB-08).

    `referencia` es el día en que se mandó el mensaje. Sin nada dicho, vale ese día.
    """
    if dicho is None or not dicho.strip():
        return referencia
    t = _normalizar(dicho)
    t = re.sub(r"^(el|la|este|esta|del|de|en el|fue el|fue)\s+", "", t)
    t = re.sub(r"\s+(pasado|pasada|que paso)$", "", t)

    if t in ("hoy", "esta manana", "esta tarde", "esta noche", "recien", "ahora", "ahora mismo", "hoy a la manana",
             "hoy a la tarde", "hoy a la noche", "hoy temprano"):
        return referencia
    if t in ("ayer", "anoche", "ayer a la noche", "ayer a la tarde", "ayer a la manana", "ayer temprano"):
        return referencia - timedelta(days=1)
    if t in ("anteayer", "antes de ayer", "antier", "antes de anoche", "anteanoche"):
        return referencia - timedelta(days=2)

    # Un día de la semana es el último que pasó, sin contar hoy (para hoy se dice "hoy").
    if t in DIAS_SEMANA:
        atras = (referencia.weekday() - DIAS_SEMANA.index(t)) % 7 or 7
        return referencia - timedelta(days=atras)

    # 3/12, 3-12, 3/12/26, 3/12/2026
    m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2}|\d{4}))?", t)
    if m:
        return _dia_y_mes(int(m.group(1)), int(m.group(2)), m.group(3), referencia)

    # 3 de diciembre, 3 de diciembre de 2026, martes 3 de diciembre
    m = re.fullmatch(r"(?:(?:" + "|".join(DIAS_SEMANA) + r")\s+)?(\d{1,2})\s+de\s+(" + "|".join(MESES)
                     + r")(?:\s+(?:de|del)\s+(\d{4}))?", t)
    if m:
        return _dia_y_mes(int(m.group(1)), MESES.index(m.group(2)) + 1, m.group(3), referencia)

    # el 3, martes 3, el dia 3
    m = re.fullmatch(r"(?:dia\s+|(?:" + "|".join(DIAS_SEMANA) + r")\s+)?(\d{1,2})", t)
    if m:
        return _dia_del_mes(int(m.group(1)), referencia)

    return None


def formatear_fecha(fecha: date) -> str:
    """Como se muestra en las confirmaciones: "jueves 3/12/2026"."""
    return f"{NOMBRES_DIA[fecha.weekday()]} {fecha.day}/{fecha.month}/{fecha.year}"
