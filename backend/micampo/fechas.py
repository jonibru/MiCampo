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
    t = re.sub(r"\s+", " ", re.sub(r"[,;]", " ", sin_acentos)).strip(" .,;:!?¿¡")
    return re.sub(r"\b([a-z]+)(?: \1\b)+", r"\1", t)             # «ayer, ayer»: repetido al hablar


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


_NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
            "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
            "veinte": 20, "treinta": 30, "un par de": 2}
# «más o menos», «como», «unos»: la fecha se calcula igual y la confirmación dice de dónde salió.
_APROXIMADO = re.compile(r"\b(?:mas o menos|aproximadamente|aprox|por ahi|alrededor de|casi|como|unos|unas)\b")
_HACE = re.compile(
    r"(?:hace\s+)?(?P<n>\d{1,3}|" + "|".join(sorted(_NUMEROS, key=len, reverse=True)) + r")\s+"
    r"(?P<unidad>dias?|semanas?|mes|meses)(?P<medio>\s+y\s+medi[oa])?(?:\s+atras)?")


def _restar_meses(fecha: date, meses: int) -> date:
    """El mismo día, `meses` antes; si ese mes es más corto, su último día (31/3 menos un mes es 28 o 29/2)."""
    total = fecha.year * 12 + fecha.month - 1 - meses
    anio, mes = divmod(total, 12)
    for dia in range(fecha.day, 27, -1):
        try:
            return date(anio, mes + 1, dia)
        except ValueError:
            continue
    return date(anio, mes + 1, min(fecha.day, 28))


def _relativa(t: str, referencia: date) -> date | None:
    """«hace 4 días», «hace un mes y medio», «2 semanas atrás», «hace más o menos 15 días» (pedido del 17/12/2026).
    Medio mes son 15 días; media semana, 3."""
    t = re.sub(r"\s+", " ", _APROXIMADO.sub(" ", t)).strip()
    m = _HACE.fullmatch(t)
    if not m or not (t.startswith("hace") or t.endswith("atras")):
        return None
    n = int(m.group("n")) if m.group("n").isdigit() else _NUMEROS[m.group("n")]
    unidad, medio = m.group("unidad"), bool(m.group("medio"))
    if unidad.startswith("dia"):
        return None if medio else referencia - timedelta(days=n)
    if unidad.startswith("semana"):
        return referencia - timedelta(days=7 * n + (3 if medio else 0))
    return _restar_meses(referencia, n) - timedelta(days=15 if medio else 0)


def es_relativa(dicho: str | None) -> bool:
    """Si la fecha se calculó de algo relativo o aproximado («hace 4 días», «más o menos el 15»): la confirmación lo
    dice, así la persona ve qué día quedó y lo corrige si no es."""
    if not dicho:
        return False
    t = _normalizar(dicho)
    return bool(re.search(r"\bhace\b|\batras\b", t) or _APROXIMADO.search(t))


def resolver_fecha(dicho: str | None, referencia: date) -> date | None:
    """Convierte lo que dijo la persona en una fecha. Devuelve None si no se entiende (el bot pregunta, RB-08).

    `referencia` es el día en que se mandó el mensaje. Sin nada dicho, vale ese día.
    """
    if dicho is None or not dicho.strip():
        return referencia
    t = _normalizar(dicho)
    relativa = _relativa(t, referencia)
    if relativa is not None:
        return relativa
    t = re.sub(r"\s+", " ", _APROXIMADO.sub(" ", t)).strip()      # «más o menos el 15 de septiembre»
    t = re.sub(r"^(en el|fue el|el|la|este|esta|del|de|fue)\s+", "", t)
    t = re.sub(r"\s+(pasado|pasada|que paso)$", "", t)
    t = re.sub(r"^dia\s+(?:de\s+)?(?=[a-z\d])", "", t)             # «el día de ayer», «el día 19 de noviembre»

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
    m = re.fullmatch(r"(?:(?:" + "|".join(DIAS_SEMANA) + r")\s+)?(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2}|\d{4}))?", t)
    if m:
        return _dia_y_mes(int(m.group(1)), int(m.group(2)), m.group(3), referencia)

    # 3 de diciembre, 3 de diciembre de 2026, martes 3 de diciembre
    m = re.fullmatch(r"(?:(?:" + "|".join(DIAS_SEMANA) + r")\s+)?(\d{1,2})\s+de\s+(" + "|".join(MESES)
                     + r")(?:\s+(?:de|del)\s+(\d{4}))?", t)
    if m:
        return _dia_y_mes(int(m.group(1)), MESES.index(m.group(2)) + 1, m.group(3), referencia)

    # 20 del 12, 20 del 12 del 2026 (como se dicta en un audio)
    m = re.fullmatch(r"(?:(?:" + "|".join(DIAS_SEMANA) + r")\s+)?(\d{1,2})\s+del?\s+(?:mes\s+)?(\d{1,2})"
                     r"(?:\s+(?:del?\s+)?(?:ano\s+)?(\d{2}|\d{4}))?", t)
    if m:
        return _dia_y_mes(int(m.group(1)), int(m.group(2)), m.group(3), referencia)

    # el 3, martes 3, el dia 3
    m = re.fullmatch(r"(?:dia\s+|(?:" + "|".join(DIAS_SEMANA) + r")\s+)?(\d{1,2})", t)
    if m:
        return _dia_del_mes(int(m.group(1)), referencia)

    return None


def formatear_fecha(fecha: date) -> str:
    """Como se muestra en las confirmaciones: "jueves 3/12/2026"."""
    return f"{NOMBRES_DIA[fecha.weekday()]} {fecha.day}/{fecha.month}/{fecha.year}"


def nota_fecha(datos: dict) -> list[str]:
    """La línea que aclara una fecha calculada de algo relativo o aproximado, para la confirmación (o ninguna)."""
    dicho = datos.get("fecha_dicha")
    if not datos.get("fecha") or not es_relativa(dicho):
        return []
    return [f"La fecha la calculé de «{' '.join(dicho.split())}»: si no es esa, decime qué día fue."]
