"""Formato de WhatsApp para las respuestas del bot (pedidos del 15/12 y 21/12/2026): negritas y unos pocos emojis
para que se lean más fácil.

Se aplica en el canal de WhatsApp, al mandar: el bot arma siempre el texto liso (es el que queda en evento_bot y el
que miran los tests), y acá se le agrega el formato con reglas fijas. Cada carga o consulta lleva uno al
principio (✅ en lo que se cargó, o el del tema), ⚠️ en el primer «Ojo:» y como mucho dos más, que marcan dónde mirar:
🗓️ el período de una consulta, 💰 la plata, 🚜 el detalle por labor, 🧪 los insumos y 👉 lo que hay que contestar o dónde seguir.

La consulta de gasto tiene su esquema (pedidos del 26/12/2026): el lugar, la campaña, el total y su costo por ha, y
los insumos y servicios, cada dato en su renglón y las partes separadas con «---». En negrita solo el lote o el campo,
el total, su costo por ha y lo que separa servicios de insumos (además del «Ojo:», como en todo el bot).

También separa con un renglón en blanco las partes del mensaje (pedido del 20/12/2026): el título, las listas, los
avisos y la pregunta. Varias cargas juntas ya vienen separadas entre sí, y cada una va compacta.
"""
import re

# Rótulos al principio de un renglón que van en negrita.
_GASOIL = ("Gasoil", "Compra de gasoil", "Gasoil que trajeron", "Gasoil comprado y traído")
_IVA = ("IVA", "+IVA 21%", "+IVA 10,5%", "Costo total con IVA")
_GRANO = ("Envío", "Venta", "Alquiler", "Salida sin venta", "Silobolsa vacía")
_ROTULOS = ("Labor", "Lluvia", "Compra", "Uso", "Cosecha", *_GRANO, *_GASOIL, "Desmonte", "Ciclo", "Costo", *_IVA, "Servicio contratado", "Temporales",
            "Qué se hizo", "Notas", "Variedad", "Humedad", "Grano del lote", "Precio", "Precio anotado", "Proveedor", "Total de la factura", "Total", "Por labor, por ha", "Por labor",
            "Por ha", "Servicios", "Insumos", "Embolsado", "Por lote", "Por cultivo", "Ingreso", "Costos", "Con otro rinde", "A dónde fue", "Cómo está hoy", "Ventas", "Precio promedio", "Humedad promedio", "Promedio de todos",
            "En total", "Cuánto vale lo guardado", "Es de")
# La silobolsa va con su nombre: «Silobolsa 3: 120 t de girasol…».
_ROTULO = re.compile(r"^(" + "|".join(re.escape(r) for r in _ROTULOS) + r"|Silobolsa(?: [^:\n(]{1,70})?):(?=\s|$)")

# El emoji de una carga, por el rótulo con que empieza la confirmación.
_CARGAS = {"Labor": "🚜", "Lluvia": "🌧️", "Compra": "🛒", **dict.fromkeys(_GASOIL, "⛽"), "Desmonte": "🌳", "Silobolsa": "🌾", "Uso": "🧰",
           "Cosecha": "🌾", "Envío": "🚛", "Venta": "💵", "Alquiler": "🌾", "Salida sin venta": "🌾", "Silobolsa vacía": "🌾"}

# El de lo que habla de un solo grano: la cosecha, el rinde y el margen (la soja salía con el girasol; Maxi, 28/12/2026).
_GRANOS = {"girasol": "🌻", "soja": "🫘", "maíz": "🌽", "trigo": "🌾", "sorgo": "🌾", "cebada": "🌾", "algodón": "🌾"}
_NOMBRA_GRANO = re.compile(r"\b(" + "|".join(_GRANOS) + r")\b", re.IGNORECASE)

# El de una labor, según cuál es (en este orden); las demás, el tractor.
_LABORES = (("siembra", "🌱"), ("pulverización", "💦"), ("fertilización", "🌿"))
_HECHO = re.compile(r"^Listo, (?:cargué|corregí|anulé) (?:la|el) (labor|lluvia|compra|gasoil|cosecha|envío|venta|silobolsa|uso)\b")

# Los emojis de más, por renglón: los rótulos de plata y los del detalle por labor.
MAX_EXTRAS = 2
_PLATA = ("Costo", "Precio", "Precio anotado", "Total de la factura", "Total")
_POR_LABOR = ("Por labor", "Por labor, por ha", "Servicios")
# Del desglose del gasto y del margen: cada una pegada a su lista.
_PARTES = ("Servicios:", "Insumos:", "Embolsado:", "Por lote:", "Por cultivo:", "Ingreso:", "Costos:", "Con otro rinde:", "A dónde fue:", "Cómo está hoy:", "Ventas:", "Cuánto vale lo guardado:", "Es de:")
# En una comparación con varios granos, el nombre de cada uno: «Girasol 2026/27:».
_UN_GRANO = re.compile(r"^((?:" + "|".join(_GRANOS) + r")(?: \d{4}/\d\d)?):$", re.IGNORECASE)
_MAS = re.compile(r"^(?:- )?Y \d+ .*más")
_PERIODO = re.compile(r"\((?=(?:del|el) \d)")

# El emoji de una consulta, por una palabra de su primer renglón (en este orden).
_TEMAS = (("pronóstico para", "🌦️"), ("te deja us$", "💰"), ("perdés us$", "💰"), ("cuánto deja", "💰"), ("margen", "💰"), ("costo por", "💰"), ("vendido de", "💵"),
          ("precio de referencia", "💵"), ("resumen", "📋"), ("alquiler de", "🌾"), ("humedad", "🌾"), ("kilos", "🌾"), ("grano ", "🌾"), ("compras de ", "🛒"), ("compras a ", "🛒"), ("compras en ", "🛒"), ("gasto", "💰"), ("llov", "🌧️"), ("lluvia", "🌧️"), ("gasoil", "⛽"), ("stock", "📦"),
          ("repuesto", "📦"), ("productos", "📦"), ("cargó", "👤"), ("rinde", "🌾"), ("cosechado", "🌾"), ("silobolsa", "🌾"), ("guardad", "🌾"), ("cargas", "👤"), ("lotes", "📋"),
          ("para pulverizar", "💦"), ("en el ", "📋"), ("en la ", "📋"), ("últimas", "📋"))

_DEL_GRANO = ("te deja us$", "perdés us$", "cuánto deja", "margen", "rinde", "cosechado", "vendido", "humedad", "kilos", "alquiler de")

_EMOJIS = ("✅", "⚠️", *_CARGAS.values(), *(e for _, e in _TEMAS), *(e for _, e in _LABORES), *_GRANOS.values(), "👉")
_SALUDO = re.compile(r"^Hola [^\n]{1,60} 👋\n\n")      # el primer mensaje del día (textos.saludar)
_HASTA_DOS_PUNTOS = re.compile(r"^(.+?):(?=\s|$)")


def _carga(rotulo: str) -> str:
    """El rótulo sin el nombre de la bolsa: «Silobolsa 3» es una silobolsa."""
    return "Silobolsa" if rotulo.startswith("Silobolsa ") and rotulo not in _CARGAS else rotulo


def _de_la_carga(rotulo: str, linea: str) -> str | None:
    """El emoji de una carga; en una labor, el de su tipo («Labor: Siembra de Soja en…»), sin mirar el nombre del lote."""
    if rotulo != "Labor":
        return (_del_grano(linea) if rotulo == "Cosecha" else None) or _CARGAS.get(_carga(rotulo))
    que = linea.split(":", 1)[-1].split(" en ")[0].lower()
    return next((e for palabra, e in _LABORES if palabra in que), _CARGAS["Labor"])


def _del_grano(linea: str) -> str | None:
    """El emoji del grano, si la línea nombra uno solo."""
    granos = {g.lower() for g in _NOMBRA_GRANO.findall(linea)}
    return _GRANOS[granos.pop()] if len(granos) == 1 else None


def _tema(primero: str) -> str | None:
    if primero.startswith(("No ", "¿", "Listo")):
        return None                              # respuestas negativas y preguntas, sin emoji de tema
    rotulo = _ROTULO.match(primero)
    if rotulo:
        return _de_la_carga(rotulo.group(1), primero)
    bajo = primero.lower()
    if any(palabra in bajo for palabra in _DEL_GRANO) and (grano := _del_grano(primero)):
        return grano
    return next((e for palabra, e in _TEMAS if palabra in bajo),
                "📋" if primero.startswith("En ") and primero.endswith(":") else None)     # «En Lote 5 este mes (…):»


# La consulta de gasto. El lugar termina en la coma, en los dos puntos o donde empieza el período.
_GASTO = ("Gasto en ", "Gasto del establecimiento")
_MES = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
_LUGAR = re.compile(r"^(Gastos en (?:el (?=Lote|lote))?)(?!la campaña )(?!\D+ \d{4}/\d\d contra )(.+?)"
                    r"(?=, |:| (?:hoy|ayer|esta semana|la semana pasada|este mes|los últimos \d+ días) \(|"
                    rf" en (?:(?:{_MES})\b|\d{{4}}\b|lo que va ))")
_IMPORTE = r"US\$ -?\d+(?:\.\d{3})*(?:,\d+)?"
_TOTAL = re.compile(rf"^Total: (?P<total>{_IMPORTE})(?: \((?P<ha>{_IMPORTE}/ha)(?P<sobre> en [^)]+)?\))?\.?$")
_PARTE = re.compile(rf"^(?:Servicios|Insumos|Embolsado): {_IMPORTE}")
_COMPOSICION = re.compile(rf"^(?:Insumos|Servicios|Embolsado) {_IMPORTE}.*$")
_UNA_PARTE = re.compile(rf"(insumos|servicios|embolsado) ({_IMPORTE})", re.IGNORECASE)
_SEPARADOR = "---"
_ENCABEZADO = re.compile(rf"^(?P<que>.+?): (?P<total>{_IMPORTE})"
                         rf"(?: \((?P<ha>{_IMPORTE}/ha)(?P<sobre> en [^)]+)?\))?(?:, en (?P<lotes>\d+ lotes?))?\.?$")
_CAMPANA = re.compile(r"^(?P<lugar>.+), (?P<campana>[^,]*(?:\d{4}/\d\d|ciclo en preparación).*)$")
_FECHAS = re.compile(rf"^(?P<lugar>Gastos .+?) (?P<cuando>(?:hoy|ayer|esta semana|la semana pasada|este mes|"
                     rf"los últimos \d+ días|en (?:{_MES})\b|en \d{{4}}\b|en lo que va|en la campaña (?=\d)).*)$")
_CON_CAMPO = re.compile(r"^(Gastos en (?:el )?)([^()]+?) \(([^()]+)\)$")


def _lugar(texto: str) -> str:
    """«Gastos en el *Lote 1*, campo *La Loma*»."""
    if m := _CON_CAMPO.match(texto):
        campo = f"*{m[3]}*" if m[3].lower().startswith("campo ") else f"campo *{m[3]}*"
        return f"{m[1]}*{m[2]}*, {campo}"
    return _LUGAR.sub(r"\1*\2*", texto + ":", count=1)[:-1]


def _importes(total: str, ha: str | None, sobre: str | None) -> list[str]:
    return [f"*{total}*", *([f"*{ha}*{sobre or ''}"] if ha else [])]


def _encabezado(linea: str) -> str:
    """El primer renglón del gasto, en partes: lugar, campaña o período, y los importes."""
    linea = "Gastos " + linea.removeprefix("Gasto ")
    m = _ENCABEZADO.match(linea)
    if not m:                                    # «…, por lote:» o una comparación: el título queda en un renglón
        return _LUGAR.sub(r"\1*\2*", linea, count=1)
    que, debajo = m["que"], []
    if c := _CAMPANA.match(que):
        que, debajo = c["lugar"], [c["campana"]]
    if f := _FECHAS.match(que):
        cuando = f["cuando"].removeprefix("en la ").removeprefix("en ")
        que, debajo = f["lugar"], [cuando[:1].upper() + cuando[1:], *debajo]
    if m["lotes"]:
        debajo.append(m["lotes"])
    return "\n".join([_lugar(que), *debajo, _SEPARADOR, *_importes(m["total"], m["ha"], m["sobre"]), _SEPARADOR])


def _negritas_gasto(linea: str) -> str:
    """Un renglón de abajo del gasto. En las listas y en «Por lote:» no hay negritas."""
    if m := _TOTAL.match(linea):
        total, *por_ha = _importes(m["total"], m["ha"], m["sobre"])
        return "\n".join([_SEPARADOR, f"Total: {total}", *por_ha, _SEPARADOR])
    if _COMPOSICION.match(linea):
        return "\n".join(f"*{n.capitalize()}: {v}*" for n, v in _UNA_PARTE.findall(linea))
    return _PARTE.sub(r"*\g<0>*", linea)


_NUMERADO = re.compile(r"^(\d{1,2})\. ")
_PREGUNTA = re.compile(r"^(¿[^?]*\?)")


_POR_DATO = ("Pronóstico para", "Para pulverizar en")       # títulos con un renglón por dato debajo (30/12/2026)
_BLOQUES = ("Labor:", "Lluvia:")
_ITEM = re.compile(r"^(?:- |\d{1,2}\. )")


def _va_separada(antes: str, linea: str, *, segunda: bool, ultima: bool) -> bool:
    """Si entre dos renglones seguidos va uno en blanco."""
    if not antes or not linea or (_TOTAL.match(antes) and _COMPOSICION.match(linea)):
        return False
    if linea.startswith(_PARTES):
        return True
    if antes.startswith(_PARTES) and _ITEM.match(linea):
        return False
    rotulo = _ROTULO.match(antes)
    return (bool(_ITEM.match(antes)) != bool(_ITEM.match(linea))                        # antes y después de una lista
            or (segunda and (antes.startswith("✏️") or bool(rotulo and _carga(rotulo.group(1)) in _CARGAS)))      # el título
            or (rotulo is not None and not _ROTULO.match(linea))                        # del ciclo y el costo a los avisos
            or (linea.startswith("Ojo:") and not antes.startswith("Ojo:"))
            or linea.startswith("Aparte, IVA")                                          # no está sumado en lo de arriba
            or linea.startswith("Notas:")                                               # van aparte, al final
            or (ultima and linea.startswith("¿")))                                      # la pregunta del final


def _por_parrafos(texto: str) -> str:
    """Varias cargas juntas (17/12/2026): cada párrafo «1. Lluvia: …» lleva su número en negrita y el formato de su
    carga; el título y la pregunta del final, en negrita."""
    parrafos = texto.split("\n\n")
    for i, p in enumerate(parrafos):
        numero = _NUMERADO.match(p)
        if numero:
            parrafos[i] = f"*{numero.group(1)}.* " + _formatear(p[numero.end():], separar=False)
        elif i and p.startswith(_BLOQUES):       # una labor en varios lotes o una lluvia en varios puntos: su propia lista
            parrafos[i] = _formatear(p, separar=False)
        elif p.startswith("¿"):          # la pregunta y las respuestas posibles, en negrita
            parrafos[i] = re.sub(r"(?<= )(Sí|Cancelar)(?= )", r"*\1*", _PREGUNTA.sub(r"👉 *\1*", p, count=1))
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
    if any(_NUMERADO.match(p) or (i and p.startswith(_BLOQUES)) for i, p in enumerate(texto.split("\n\n"))) \
            and "\n\n" in texto:
        return _por_parrafos(texto)
    lineas = texto.split("\n")
    primero = lineas[0]
    cortes = [separar and i > 0 and _va_separada(lineas[i - 1], linea, segunda=i == 1, ultima=i == len(lineas) - 1)
              for i, linea in enumerate(lineas)]
    if primero.startswith(_POR_DATO):            # cada día o tramo, en negrita y pegado a sus datos
        titulos = {i for i, linea in enumerate(lineas) if i and linea.endswith(":")}
        cortes = [corte and i - 1 not in titulos for i, corte in enumerate(cortes)]
        lineas = [f"*{linea}*" if i in titulos else linea for i, linea in enumerate(lineas)]
    emoji = "✅" if primero.startswith("Listo") else _tema(primero)
    ojo = False
    pregunta = len(lineas) > 1 and lineas[-1].startswith("¿")       # la del final de una confirmación
    consulta = emoji not in (None, "✅") and not _ROTULO.match(primero)
    extras = MAX_EXTRAS - pregunta                                  # la pregunta tiene su lugar reservado
    usados = {emoji}

    def extra(e: str) -> str:
        nonlocal extras
        if not emoji and not pregunta or e in usados or extras < 1:
            return ""
        usados.add(e)
        extras -= 1
        return f"{e} "

    gasto = primero.startswith(_GASTO)
    if consulta and _PERIODO.search(primero):
        lineas[0] = _PERIODO.sub(lambda m: extra("🗓️") + "(", primero, count=1)
    for i, linea in enumerate(lineas):
        if linea.startswith("Ojo:"):
            lineas[i] = ("*Ojo:*" if ojo else "⚠️ *Ojo:*") + linea[len("Ojo:"):]
            ojo = True
        elif rotulo := _ROTULO.match(linea):
            marca = "" if i == 0 else extra("💰") if rotulo.group(1) in _PLATA else \
                extra("🚜") if rotulo.group(1) in _POR_LABOR else extra("🧪") if rotulo.group(1) == "Insumos" else ""
            lineas[i] = marca + (_negritas_gasto(linea) if gasto and i else _ROTULO.sub(r"*\1:*", linea, count=1))
        elif i and _UN_GRANO.match(linea):
            lineas[i] = f"*{linea}*"
        elif i and _MAS.match(linea):
            lineas[i] = extra("👉") + linea
        elif pregunta and i == len(lineas) - 1:
            lineas[i] = f"👉 *{linea}*"
        elif gasto and i:
            lineas[i] = _negritas_gasto(linea)
    if gasto:
        lineas[0] = _encabezado(lineas[0])
        if len(lineas) == 1:                     # sin nada abajo, no hay qué separar
            lineas[0] = lineas[0].removesuffix("\n" + _SEPARADOR)
    elif consulta and not primero.startswith("Ojo:"):
        lineas[0] = _HASTA_DOS_PUNTOS.sub(r"*\1:*", lineas[0], count=1)    # el título de una consulta
    if emoji:
        lineas[0] = f"{emoji} {lineas[0]}"
    if hecho := _HECHO.match(primero):           # «✅ Listo, cargué la lluvia: 20 mm… 🌧️»
        lineas[0] += f" {_de_la_carga(hecho.group(1).capitalize(), primero)}"
    return "\n".join(("\n" if corte else "") + linea for corte, linea in zip(cortes, lineas, strict=True))
