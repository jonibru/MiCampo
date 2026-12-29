"""Piezas comunes de los tipos de carga del bot: números como se escriben acá, Sí/No y elegir de una lista.

Todo con reglas fijas: lo que la persona contesta a una pregunta puntual (un número, "sí", "2") se toma sin pasar por
el modelo, así la misma respuesta da siempre el mismo dato.
"""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from micampo.bot.textos import interpretar_respuesta, normalizar
from micampo.operaciones.comun import numero_legible as fmt_numero
from micampo.operaciones.iva import Iva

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


def del_borrador(valor) -> Decimal | None:
    """Un número que ya está en el borrador (a_texto): el punto es siempre decimal, «5.125» no son cinco mil."""
    return None if valor is None else Decimal(valor)


def en_moneda(importe: Decimal, moneda: str, cambio: Decimal, paso: Decimal = Decimal("0.01")) -> Decimal:
    """Un importe pasado a esa moneda (desde la otra) con ese tipo de cambio."""
    return (importe / cambio if moneda == "USD" else importe * cambio).quantize(paso, ROUND_HALF_UP)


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


_UNIDADES = (("cc", r"cc|centimetros? cubicos?"), ("kg", r"kgs?|kilos?|kilogramos?"), ("g", r"g|grs?|gramos?"),
             ("t", r"t|tn|toneladas?"), ("l", r"l|lts?|litros?"), ("bolsa", r"bolsas?"),
             ("unidad", r"unidad(?:es)?"), ("m", r"m|mts?|metros?"))


def cantidad_con_unidad(texto: str, relleno: str, unidades: tuple[str, ...]) -> tuple[Decimal, str | None] | None:
    """El número de una respuesta corta y la unidad que se dijo con él, o None si no se dijo: «5 kilos» no son 5 metros.
    `relleno`: las otras palabras que se aceptan. None si hay algo más, o más de una unidad: lo lee el modelo."""
    admitidas = [(u, patron) for u, patron in _UNIDADES if u in unidades]
    cantidad = numero_suelto(texto, rf"\b(?:{'|'.join([p for _, p in admitidas] + [relleno])})\b")
    if cantidad is None:
        return None
    sin_numero = normalizar(_NUMERO.sub(" ", texto))
    dichas = [u for u, patron in admitidas if re.search(rf"\b(?:{patron})\b", sin_numero)]
    return (cantidad, dichas[0] if dichas else None) if len(dichas) <= 1 else None


def si_o_no(texto: str) -> bool | None:
    """La respuesta a una pregunta de sí o no ("¿fue contratada?")."""
    accion = interpretar_respuesta(texto)
    return {"si": True, "no": False}.get(accion)


_NUMEROS = {palabra: n for n, palabras in enumerate((
    "uno una primero primera", "dos segundo segunda", "tres tercero tercera", "cuatro cuarto cuarta",
    "cinco quinto quinta", "seis sexto sexta", "siete septimo septima", "ocho octavo octava",
    "nueve noveno novena", "diez decimo decima"), 1) for palabra in palabras.split()}
_ANTES_DEL_NUMERO = {"el", "la", "opcion", "numero", "nro", "n"}
# Palabras que no distinguen una opción de otra ("el de 66", "glifosato 66 por ciento").
_RELLENO = {"el", "la", "los", "las", "lo", "de", "del", "un", "una", "ese", "esa", "este", "esta", "que", "por",
            "ciento", "con", "y", "a", "al", "en", "eh", "es", "era", "fue", "opcion", "numero"}


def elegido(texto: str, cantidad: int) -> int | None:
    """La opción elegida de una lista numerada (1 a `cantidad`), si la respuesta es solo el número, en cifras o en
    palabras ("2", "dos", "la segunda": desde un audio llega como «Dos.»). Base 0."""
    palabras = normalizar(texto).split()
    while len(palabras) > 1 and palabras[0] in _ANTES_DEL_NUMERO:
        palabras = palabras[1:]
    if len(palabras) != 1:
        return None
    p = palabras[0]
    n = int(p) if p.isdigit() and len(p) <= 2 else _NUMEROS.get(p)
    return n - 1 if n is not None and 1 <= n <= cantidad else None


def _palabras(texto: str) -> set[str]:
    return set(normalizar(texto).split())


def lo_que_distingue(texto: str) -> set[str]:
    """Las palabras dichas, sin las que no distinguen una opción de otra."""
    return _palabras(texto) - _RELLENO


def tiene_todo(clave: set[str], textos: list[str]) -> bool:
    """Si esas palabras están todas, enteras, entre los textos de una opción (su nombre, sus alias)."""
    return bool(clave) and clave <= {p for t in textos for p in _palabras(t)}


def elegido_por_nombre(texto: str, nombres: list[str]) -> int | None:
    """La opción que la persona nombra en vez de decir el número ("Glifosato 66%", "el 66"). Solo si es una sola:
    primero la opción cuyo nombre entero está en lo dicho; si no, la única que contiene todo lo que distingue lo
    dicho. Base 0."""
    dichas = _palabras(texto)
    if not dichas:
        return None
    enteras = [k for k, n in enumerate(nombres) if _palabras(n) and _palabras(n) <= dichas]
    if enteras:
        return enteras[0] if len(enteras) == 1 else None
    contienen = candidatos_por_nombre(texto, nombres)
    return contienen[0] if len(contienen) == 1 else None


def candidatos_por_nombre(texto: str, nombres: list[str]) -> list[int]:
    """Las opciones que siguen en juego con lo dicho: las que contienen todo lo que distingue la respuesta
    («Glifosato» deja los tres glifosatos y saca el glufosinato). Vacía si lo dicho no distingue nada. Base 0."""
    clave = lo_que_distingue(texto)
    return [k for k, n in enumerate(nombres) if tiene_todo(clave, [n])]


_PARTIDA = re.compile(r"\b(\d\d)\s*(?:[yei/.,-]|\s)\s*(\d\d)\b", re.IGNORECASE)


def variedad_unida(texto: str) -> str:
    """El texto con «60 y 62» como «60i62»: el transcriptor parte el nombre de la variedad."""
    return _PARTIDA.sub(r"\1i\2", texto)


def fmt_plata(importe, moneda: str) -> str:
    """"$ 2.050" en pesos, "US$ 6,25" en dólares."""
    return f"{'US$' if moneda == 'USD' else '$'} {fmt_numero(importe)}"


def lineas_iva(iva: Iva, costo_usd: Decimal, costo_ars: Decimal | None = None) -> list[str]:
    """El costo sin IVA, una línea por alícuota y el total, una sola vez al final (pedido del 26/12/2026). En pesos, si la
    carga es en pesos, con los totales también en dólares."""
    moneda = "USD" if costo_ars is None else "ARS"
    def total(usd: Decimal, ars: Decimal | None) -> str:
        return fmt_plata(usd, "USD") if ars is None else f"{fmt_plata(ars, 'ARS')} ({fmt_plata(usd, 'USD')})"
    return [f"Costo: {total(costo_usd, costo_ars)}",
            *(f"+IVA {fmt_numero(x.alicuota)}%: {fmt_plata(x.iva_usd if costo_ars is None else x.iva_ars, moneda)}"
              for x in iva.lineas),
            "Costo total con IVA: " + total(costo_usd + iva.sumar("iva_usd"),
                                            None if costo_ars is None else costo_ars + iva.sumar("iva_ars"))]


def iva_dicho(valor) -> str | None:
    """Lo que dijo del precio: "incluido" (con IVA), "aparte" (más IVA) o None si no nombró el IVA."""
    return valor if valor in ("incluido", "aparte") else None
