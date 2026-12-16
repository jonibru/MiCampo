"""Formato de WhatsApp para las respuestas del bot (pedido del 15/12/2026): negritas y un par de emojis para que se
lean más fácil.

Se aplica en el canal de WhatsApp, al mandar: el bot arma siempre el texto liso (es el que queda en evento_bot y el
que miran los tests), y acá se le agrega el formato con reglas fijas. Como mucho dos emojis por mensaje: uno al
principio (✅ en lo que se cargó, o el del tema) y ⚠️ en el primer «Ojo:».
"""
import re

# Rótulos al principio de un renglón que van en negrita.
_ROTULOS = ("Labor", "Lluvia", "Compra", "Gasoil", "Desmonte", "Ciclo", "Costo", "Contratada", "Temporales",
            "Qué se hizo", "Precio", "Proveedor", "Total de la factura", "Total", "Por labor, por ha", "Por labor",
            "Por ha")
_ROTULO = re.compile(r"^(" + "|".join(re.escape(r) for r in _ROTULOS) + r"):(?=\s|$)")

# El emoji de una carga, por el rótulo con que empieza la confirmación.
_CARGAS = {"Labor": "🚜", "Lluvia": "🌧️", "Compra": "🛒", "Gasoil": "⛽", "Desmonte": "🌳"}

# El emoji de una consulta, por una palabra de su primer renglón (en este orden).
_TEMAS = (("gasto", "💰"), ("llov", "🌧️"), ("lluvia", "🌧️"), ("gasoil", "⛽"), ("stock", "📦"),
          ("repuesto", "📦"), ("productos", "📦"), ("cargó", "👤"), ("cargas", "👤"), ("lotes", "📋"),
          ("en el ", "📋"), ("en la ", "📋"), ("últimas", "📋"))

_EMOJIS = ("✅", "⚠️", *_CARGAS.values(), *(e for _, e in _TEMAS))
_SALUDO = re.compile(r"^Hola [^\n]{1,60} 👋\n\n")      # el primer mensaje del día (textos.saludar)
_HASTA_DOS_PUNTOS = re.compile(r"^(.+?):(?=\s|$)")


def _tema(primero: str) -> str | None:
    if primero.startswith(("No ", "¿", "Listo")):
        return None                              # respuestas negativas y preguntas, sin emoji de tema
    rotulo = _ROTULO.match(primero)
    if rotulo:
        return _CARGAS.get(rotulo.group(1))
    bajo = primero.lower()
    return next((e for palabra, e in _TEMAS if palabra in bajo), None)


def formatear(texto: str) -> str:
    """El texto con formato de WhatsApp. Lo que ya tiene formato (negritas o un emoji nuestro) va como está."""
    saludo = _SALUDO.match(texto or "")
    if saludo:                                   # "Hola María 👋" va como está; el resto se formatea solo
        return saludo.group(0) + formatear(texto[saludo.end():])
    if not texto or "*" in texto or texto.startswith(_EMOJIS):
        return texto
    lineas = texto.split("\n")
    primero = lineas[0]
    emoji = "✅" if primero.startswith("Listo") else _tema(primero)
    ojo = False
    for i, linea in enumerate(lineas):
        if linea.startswith("Ojo:"):
            lineas[i] = ("*Ojo:*" if ojo else "⚠️ *Ojo:*") + linea[len("Ojo:"):]
            ojo = True
        elif _ROTULO.match(linea):
            lineas[i] = _ROTULO.sub(r"*\1:*", linea, count=1)
        elif linea.startswith("¿") and i == len(lineas) - 1 and i > 0:
            lineas[i] = f"*{linea}*"             # la pregunta del final de una confirmación
    if emoji and emoji not in ("✅",) and not _ROTULO.match(primero) and not primero.startswith("Ojo:"):
        lineas[0] = _HASTA_DOS_PUNTOS.sub(r"*\1:*", lineas[0], count=1)    # el título de una consulta
    if emoji:
        lineas[0] = f"{emoji} {lineas[0]}"
    return "\n".join(lineas)
