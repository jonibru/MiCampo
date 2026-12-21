"""Formato de WhatsApp para las respuestas del bot (pedido del 15/12/2026): negritas y un par de emojis para que se
lean más fácil.

Se aplica en el canal de WhatsApp, al mandar: el bot arma siempre el texto liso (es el que queda en evento_bot y el
que miran los tests), y acá se le agrega el formato con reglas fijas. Como mucho dos emojis por mensaje: uno al
principio (✅ en lo que se cargó, o el del tema) y ⚠️ en el primer «Ojo:».

También separa con un renglón en blanco las partes del mensaje (pedido del 20/12/2026): el título, las listas, los
avisos y la pregunta. Varias cargas juntas ya vienen separadas entre sí, y cada una va compacta.
"""
import re

# Rótulos al principio de un renglón que van en negrita.
_ROTULOS = ("Labor", "Lluvia", "Compra", "Gasoil", "Desmonte", "Ciclo", "Costo", "Contratada", "Temporales",
            "Qué se hizo", "Notas", "Precio", "Proveedor", "Total de la factura", "Total", "Por labor, por ha", "Por labor",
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


_NUMERADO = re.compile(r"^(\d{1,2})\. ")
_PREGUNTA = re.compile(r"^(¿[^?]*\?)")


_ITEM = re.compile(r"^(?:- |\d{1,2}\. )")


def _va_separada(antes: str, linea: str, *, segunda: bool, ultima: bool) -> bool:
    """Si entre dos renglones seguidos va uno en blanco."""
    if not antes or not linea:
        return False
    rotulo = _ROTULO.match(antes)
    return (bool(_ITEM.match(antes)) != bool(_ITEM.match(linea))                        # antes y después de una lista
            or (segunda and (antes.startswith("✏️") or bool(rotulo and rotulo.group(1) in _CARGAS)))      # el título
            or (rotulo is not None and not _ROTULO.match(linea))                        # del ciclo y el costo a los avisos
            or (linea.startswith("Ojo:") and not antes.startswith("Ojo:"))
            or (ultima and linea.startswith("¿")))                                      # la pregunta del final


def _por_parrafos(texto: str) -> str:
    """Varias cargas juntas (17/12/2026): cada párrafo «1. Lluvia: …» lleva su número en negrita y el formato de su
    carga; el título y la pregunta del final, en negrita."""
    parrafos = texto.split("\n\n")
    for i, p in enumerate(parrafos):
        numero = _NUMERADO.match(p)
        if numero:
            parrafos[i] = f"*{numero.group(1)}.* " + _formatear(p[numero.end():], separar=False)
        elif i and p.startswith("Labor:"):       # una labor en varios lotes: un bloque con su propia lista
            parrafos[i] = _formatear(p, separar=False)
        elif p.startswith("¿"):          # la pregunta y las respuestas posibles, en negrita
            parrafos[i] = re.sub(r"(?<= )(Sí|Cancelar)(?= )", r"*\1*", _PREGUNTA.sub(r"*\1*", p, count=1))
        elif p.endswith(":") and "\n" not in p:
            parrafos[i] = f"*{p}*"
    return "\n\n".join(parrafos)


def formatear(texto: str) -> str:
    """El texto con formato de WhatsApp. Lo que ya tiene formato (negritas o un emoji nuestro) va como está."""
    return _formatear(texto, separar=True)


def _formatear(texto: str, *, separar: bool) -> str:
    saludo = _SALUDO.match(texto or "")
    if saludo:                                   # "Hola María 👋" va como está; el resto se formatea solo
        return saludo.group(0) + _formatear(texto[saludo.end():], separar=separar)
    if not texto or "*" in texto or texto.startswith(_EMOJIS):
        return texto
    if any(_NUMERADO.match(p) or (i and p.startswith("Labor:")) for i, p in enumerate(texto.split("\n\n"))) \
            and "\n\n" in texto:
        return _por_parrafos(texto)
    lineas = texto.split("\n")
    primero = lineas[0]
    cortes = [separar and i > 0 and _va_separada(lineas[i - 1], linea, segunda=i == 1, ultima=i == len(lineas) - 1)
              for i, linea in enumerate(lineas)]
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
    return "\n".join(("\n" if corte else "") + linea for corte, linea in zip(cortes, lineas, strict=True))
