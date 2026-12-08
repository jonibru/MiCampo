"""Piezas comunes de los tipos de carga del bot: números como se escriben acá, Sí/No y elegir de una lista.

Todo con reglas fijas: lo que la persona contesta a una pregunta puntual (un número, "sí", "2") se toma sin pasar por
el modelo, así la misma respuesta da siempre el mismo dato.
"""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from micampo.bot.textos import interpretar_respuesta, normalizar

_NUMERO = re.compile(r"\d[\d.,]*")
_MILES = re.compile(r"\d{1,3}(?:\.\d{3})+")


def a_decimal(valor) -> Decimal | None:
    """Un número que devolvió el modelo (número de JSON o texto) o que escribió la persona: "5.000" son cinco mil,
    "12,5" y "12.5" son doce y medio, "2.050,50" son dos mil cincuenta con cincuenta. None si no es un número."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, Decimal)):
        return Decimal(valor)
    if isinstance(valor, float):
        return Decimal(str(valor))
    t = str(valor).strip()
    if "," in t and "." in t:                     # 2.050,50
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:                                # 12,5
        t = t.replace(",", ".")
    elif _MILES.fullmatch(t):                     # 5.000
        t = t.replace(".", "")
    try:
        n = Decimal(t)
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() else None


def a_texto(valor) -> str | None:
    """Un número para guardar en el borrador (JSON): como texto, sin pasar por coma flotante."""
    n = a_decimal(valor)
    return None if n is None else format(n, "f")


def numero_suelto(texto: str, palabras: str = "") -> Decimal | None:
    """El número de una respuesta corta ("50", "son 50 ha", "5.000 litros"). None si hay más de un número o si
    queda texto que no está en `palabras` (una expresión regular con lo que se acepta alrededor)."""
    numeros = _NUMERO.findall(texto)
    if len(numeros) != 1:
        return None
    resto = normalizar(texto.replace(numeros[0], " "))
    if palabras:
        resto = re.sub(palabras, " ", resto)
    if resto.strip():
        return None
    return a_decimal(numeros[0].rstrip(".,"))


def si_o_no(texto: str) -> bool | None:
    """La respuesta a una pregunta de sí o no ("¿fue contratada?")."""
    accion = interpretar_respuesta(texto)
    return {"si": True, "no": False}.get(accion)


def elegido(texto: str, cantidad: int) -> int | None:
    """La opción elegida de una lista numerada (1 a `cantidad`), si la respuesta es solo el número. Base 0."""
    m = re.fullmatch(r"(?:el|la|opcion|numero|n)?\s*(\d{1,2})", normalizar(texto))
    if not m:
        return None
    n = int(m.group(1))
    return n - 1 if 1 <= n <= cantidad else None


def fmt_numero(valor, decimales: int = 2) -> str:
    """Como se lee acá: punto de miles y coma decimal, sin ceros de más (5.000 · 12,5 · 0,75)."""
    n = Decimal(valor).quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP)
    entero, _, dec = f"{n:f}".partition(".")
    signo, entero = ("-", entero[1:]) if entero.startswith("-") else ("", entero)
    entero = f"{int(entero):,}".replace(",", ".")
    dec = dec.rstrip("0")
    return signo + entero + ("," + dec if dec else "")


def fmt_plata(importe, moneda: str) -> str:
    """"$ 2.050" en pesos, "US$ 6,25" en dólares."""
    return f"{'US$' if moneda == 'USD' else '$'} {fmt_numero(importe)}"
