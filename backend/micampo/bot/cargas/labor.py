"""Labores por el bot (HU-01, HU-02, HU-20; RF-08 a RF-10, RF-27; RN-02, RN-11, RN-13, RN-17, RN-34;
RB-06 a RB-09, RB-18, RB-23, RB-25, RB-26, RB-29).

Las reglas son las del panel: el borrador se pasa a `preparar_labor` y se prueba con `revisar_labor`, que carga la
labor en un punto de guardado y la deshace. Lo que la base rechaza vuelve con su mensaje y su marca fija, y se
convierte en la pregunta que corresponde:

- ha de más (RN-34): se preguntan las ha.
- ciclo cerrado (RB-23, HU-20): se avisa que solo el dueño lo reabre y se pregunta la fecha.
- siembra con otro cultivo abierto en el lote (RN-02): "¿terminaste de cosechar?". Con el sí, se cierra el lote en
  la fecha de la siembra y se carga la siembra, en la misma transacción.

Carpida manual y "otra" (decisión del 17/12/2026): el bot no calcula con temporales. Si la persona habla de temporales
("3 temporales 2 días") sin decir el costo, en la carpida va el precio por ha de referencia, y la confirmación lo
aclara; si no hay referencia (o es "otra"), se pregunta el costo. Con «no sé», queda con costo incompleto.

El lote, el cultivo y los productos se dicen por nombre y se buscan con reglas fijas, solo en el establecimiento (y
en el catálogo, los productos). Si hay varios posibles, se manda la lista numerada y se responde con el número
(RB-26); la elección queda en el borrador y se ve en la confirmación. Un producto del catálogo se agrega al
establecimiento al cargar (RB-19). Uno que no está en ningún lado se crea en la misma carga (RB-28, HU-13): la
categoría y la unidad salen de lo dicho (si no, se preguntan con una lista), la semilla toma el cultivo de la siembra y
el peso por bolsa más común de ese cultivo en el catálogo (sin preguntarlo), y queda sin precio, pendiente para
el dueño (RN-30). Si hay parecidos pero ninguno exacto, la lista suma "Ninguno, crearlo nuevo".

La distancia entre surcos (pedido del 17/12/2026) es opcional y solo de la siembra: si se dice, se anota y se ve en la
confirmación; si no se dice, no se pregunta. Solo se vuelve a preguntar si lo dicho está fuera de rango.

La resiembra (pedido del 20/12/2026) es una siembra con una marca: mismas reglas, y se nombra "Resiembra". Como suele
ser de una parte del lote, si no se dicen las ha se preguntan, en vez de asumir todo el lote.

Pedidos del 21/12/2026:

- Varios lotes en un mensaje («sembré el lote 4 y 5 de Sánchez», «todo el campo de Kusmac»): el modelo copia los lotes
  como los dijo la persona y las reglas los separan. Lo que falte se pregunta una sola vez, para todos; cuando está
  completa, `separar` arma una carga por lote y se confirman juntas. Un total dicho para todos («270 bolsas entre los
  dos») no se reparte sin preguntar (`reparto`). Lo que va en bolsas se reparte en bolsas enteras, como en el panel, y cada
  carga guarda su cantidad: con la dosis, la base redondearía para arriba lote por lote y descontaría de más.
- «Misma dosis que el lote 5»: el modelo solo dice de qué lote; el sistema copia los productos y las dosis de la última
  labor de ese tipo en ese lote, y la confirmación dice de dónde salieron. Si no la encuentra, pregunta.
- Notas de la siembra: la distancia entre surcos y las semillas por metro, si se dicen.
- «Hecho» (23/12/2026; mejoras de diciembre, punto B): la labor sale de una orden para el plaguero. Se toman su lote, sus ha,
  sus productos y sus dosis, con la fecha de hoy; lo que la persona diga distinto va encima. Si hay varias pendientes y no
  se sabe cuál, se pregunta con la lista.
- Un campo con un solo lote alcanza para saber el lote («el lote Bambi»: el único del campo Bambi).

Datos del borrador (números como texto, ids como texto):
    {"lote_dicho", "campo_dicho", "lote_id", "lote_nombre", "lote_ha", "opciones_lote": [{"id", "nombre"}] | None,
     "tipo": "siembra" | "pulverizacion" | ..., "equipo": uno de EQUIPOS | None, "tipo_nombre",
     "resiembra": bool (solo con tipo "siembra"),
     "fecha", "fecha_dicha", "ha", "todo_el_lote": bool, "cultivo_dicho", "cultivo_id", "cultivo_nombre",
     "distancia_surcos_cm" (None: no se dijo), "contratado": bool | None (None: no se dijo), "descripcion",
     "costo": {"importe", "por": "ha" | "total", "moneda"} | None,
     "temporales": bool | None (habló de temporales; no se calcula nada con eso), "sin_costo": bool (dijo que no
     sabe el costo), "temporales_por_referencia": bool (lo pone la revisión: va el precio por ha de referencia),
     "insumos": [{"producto_dicho", "dosis_ha", "cantidad", "unidad", "producto_id", "catalogo_id", "nombre",
                  "unidad_producto", "cultivo_id", "precio_usd", "categoria", "kg_por_bolsa",
                  "opciones": [...] | None, "ofrecer_nuevo": bool,
                  "partes": [str] (el total en bolsas repartido, uno por lote, hasta que se separan), "repartido": bool (su
                  "cantidad" es la parte de un total: si cambian las ha se reparte de nuevo), "no_alcanza": str (por qué se
                  pregunta cuánto fue en ese lote, si con las ha nuevas no hay una bolsa para cada uno),
                  "nuevo": {"nombre", "categoria", "unidad", "cultivo_id", "kg_por_bolsa", "kg_tipico"} | None}],
     "cantidad_suelta": {"dosis_ha", "cantidad", "unidad"} | None (dicha en una corrección sin decir de qué producto, con
     varios insumos: se pregunta de cuál es),
     "cerrar_lote": bool | None, "semillas_metro",
     "todo_el_campo": bool, "lotes": [{"id", "nombre", "ha"}] | None (varios lotes, hasta que se separan; mientras tanto
     se revisa con el primero), "varios": str (la misma marca en las cargas que salieron de una sola),
     "reparto": bool | None (si se reparten parejo los totales dichos para varios lotes), "reparto_entero": bool (los
     totales se reparten en bolsas enteras; los borradores de antes del 26/12/2026 no lo tienen), "ha_dichas": str | None (las
     dichas para varios lotes, si no son la suma de todos: se preguntan por lote),
     "de_orden": str (lo que dijo al avisar que una orden está hecha), "opciones_orden": [{"id", "nombre"}] | None,
     "orden_elegida": id | None, "orden_id", "orden": "Orden 001" (cuando ya se sabe cuál),
     "momento": "preguntar" | "hecha" | "orden" | "las_dos" (no se sabe si ya se aplicó: se pregunta antes que nada),
     "tachadas", "tanque", "caldo": lo dicho para la orden, si la quiere,
     "igual_que": str | None (de dónde copiar los productos), "copiado_de": str | None (de dónde se copiaron),
     Al corregir una ya cargada, "costo" es solo el que se dice ahora: el que tenía lo conserva la operación.
     "notas_guardadas": str | None (las de una siembra ya cargada, para no perderlas al corregirla),
     "corrige_id", "corrige_campana", "corrige_lote": la labor ya cargada que corrige, la campaña de su ciclo y su lote
     (`al_corregir`); "a_otros_lotes": True si pasó a varios lotes y ninguno es el suyo, "precio_de": la labor de la que
     toma el precio dicho otra de esos lotes}
"""
import copy
import re
from dataclasses import replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid4

import psycopg

from micampo.bot.cargas import Revision, concentraciones, repetidos
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import (a_decimal, a_texto, elegido, elegido_por_nombre, fmt_numero, fmt_plata,
                                    numero_suelto, si_o_no)
from micampo.bot.cargas.variedades import unir_partidas
from micampo.bot.textos import COSTO_SIN_CONTRATAR, LA_CARGO, ORDEN_O_HECHA, SIN_ORDENES, normalizar, sin_acentos
from micampo.fechas import MESES, formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import labores as op
from micampo.operaciones import ordenes as op_ordenes
from micampo.operaciones.campos import listar_campos, obtener_lote
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.productos import crear_producto
from micampo.operaciones.reparto import cuanto_por_bolsa, repartir_bolsas
from micampo.operaciones.valores import listar_cultivos

TIPOS = ("siembra", "pulverizacion", "fertilizacion", "carpidor", "disco", "rastra_cadena", "rolo_picador",
         "rolo_desterronador", "carpida", "otra")
EQUIPOS = ("mosquito", "dron", "avion", "selectiva")   # selectiva: con mosquito, con su propio precio
RESIEMBRA = "resiembra"
UNIDADES_DICHAS = ("l", "cc", "kg", "g", "bolsa", "semilla")
_CONVERSION = prod_bot.CONVERSION
MAX_LOTES_EN_LISTA = 10
# RB-28: categorías de un producto nuevo en una labor (los repuestos no son insumos, RN-36).
CATEGORIAS_NUEVO = prod_bot.CATEGORIAS_NUEVO
_UNIDAD = prod_bot.UNIDAD_TEXTO
_POR = prod_bot.POR
# "todo", "todo el lote", "el lote entero" como respuesta a las ha: las ha limpias del lote.
_TODO_EL_LOTE = re.compile(
    r"(?:(?:fue|fueron|se hizo|se hicieron|en)\s+)?(?:todo|toda|todas|todos|completo|entero)"
    r"(?:\s+(?:el|la)\s+(?:lote|potrero))?(?:\s+(?:entero|completo))?"
    r"|(?:el\s+)?(?:lote|potrero)\s+(?:entero|completo)")
SEMILLAS_METRO_MAXIMO = 200          # más que eso es otra cosa mal entendida (kilos, semillas por ha)
SEMILLA = "semilla"                   # la que se dijo sin variedad, hasta saber el cultivo
DIAS_CORREGIR = 366                   # hasta cuándo se busca una labor ya cargada para corregirla
MAX_NOMBRADAS = 12                    # las que se le muestran al modelo (o a la persona, si no se sabe cuál)
# Cómo se nombra cada labor al hablar de una ya cargada.
_NOMBRA_TIPO = {tipo: re.compile(regla) for tipo, regla in {
    "siembra": r"\b(?:re)?s[ie]+mbr", "pulverizacion": r"\b(?:pulveri|fumig|aplicacion|aplica(?:mos|ron|do)\b)",
    "fertilizacion": r"\bfertili", "carpidor": r"\bcarpidor", "carpida": r"\bcarpi(?:da|mos|eron)\b", "disco": r"\bdiscos?\b|\bdisque",
    "rastra_cadena": r"\brastra", "rolo_picador": r"\brolo(?! desterr)", "rolo_desterronador": r"\brolo(?! picad)|\bdesterron",
}.items()}
# Lo que nombra una carga que no es una labor: la lluvia del lote 1, la compra de glifosato.
_NOMBRA_OTRA = re.compile(r"\b(?:lluvi|llov|mm\b|milimetro|compr|factura|gasoil|combustible|silobols|embols|desmont|repuesto|"
                          r"orden\b|ordenes\b)|\d\s*mm\b")
# Un día con su mes («del 1 de noviembre», «del 5/11», «la del 20 del 12»). Después de «fue el» o «no el» es el dato que
# se corrige, no con qué se nombra la labor.
_DIA_DICHO = re.compile(r"(?<![\d/.,])(\d{1,2})(?:/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])|\s+de\s+(" + "|".join(MESES)
                        + r")\b(?:\s+del?\s+(\d{4}))?)|\bdel (\d{1,2}) del (\d{1,2})\b")
_DIA_NUEVO = re.compile(r"\b(?:fue|era|es|sino|no|fecha|al|para)\s+(?:(?:el|la|del|de|dia|es)\s+)*$")
# «Kusmac, 31 ha, Cloris viejo y 38 ha»: hay lotes que se llaman por sus hectáreas («Las 31»).
_HA_DICHAS = re.compile(r"(?<![\d.,])(\d+)\s*(?:ha|has|hs|hect[aá]reas?)\b", re.IGNORECASE)
# «…, 31 ha, Lote 1 y 38 ha»: el «Lote 1» de una enumeración. No «misma dosis que el lote 1».
_LOTE_ENUMERADO = re.compile(r"(?:^|[,;]|\by)\s*(?:(?:en )?el )?lote (\d+)\b(?!\s*(?:ha|has|hs|hect\w*)\b)", re.IGNORECASE)
_HA = r"\b(?:ha|has|hectareas?|hectarea|son|fueron|de|en)\b"


def _moneda(valor) -> str | None:
    return valor if valor in ("ARS", "USD") else None


def _bool(valor) -> bool | None:
    return valor if isinstance(valor, bool) else None


def _uuid(valor) -> UUID | None:
    return UUID(valor) if valor else None


def _norm_lote(texto: str) -> str:
    t = normalizar(texto)
    t = re.sub(r"^(?:el |la |los )?(?:lotes?|lt|potreros?)\b\s*(?:(?:n|nro|numero|no)(?=[\s\d]|$))?\s*", "", t)          # «lote norte» no es «lote n° orte»
    t = re.sub(r"^(?:(?:de|del|el|la|los|las)\s+)+", "", t)          # «el lote del molino»
    return t.strip()


def _norm_campo(texto: str) -> str:
    """«el campo de la Casa», «la casa», «Campo Casa» y «Casa» son lo mismo."""
    t = normalizar(texto)
    t = re.sub(r"^(?:(?:el|la|los|las|de|del)\s+)*(?:(?:campo|estancia)\b\s*)?(?:(?:de|del|el|la|los|las)\s+)*", "", t)
    return t.strip()


def _singular(texto: str) -> str:
    """«montes» y «monte» son el mismo lote: el transcriptor agrega o saca la «s» (log del 18/12/2026)."""
    return " ".join(p[:-1] if len(p) > 3 and p.endswith("s") else p for p in texto.split())


# «cosecha de girasol», «la cosechamos», «se trilló»: no es una labor, tiene su propia carga (RB-24). Solo si empieza
# así: «arreglo de la cosechadora» o «limpieza después de la cosecha» sí son labores.
_COSECHA = re.compile(r"(?:(?:la|una|se|lo|fue|es|era|hicimos|hizo|hicieron)\s+)*"
                      r"(?:cosech(?:a|as|ar|o|e|amos|aron|ado|ando)|trill(?:a|as|ar|o|e|amos|aron|ado|ando))\b")


def es_cosecha(datos: dict) -> bool:
    """Una labor «otra» que en realidad es una cosecha. Sirve para lo extraído y para los datos del borrador."""
    return datos.get("tipo") == "otra" and bool(_COSECHA.match(normalizar(datos.get("descripcion") or "")))


# Lo que queda colgando al separar el campo del lote: «molino de la» de «molino de la casa».
_COLA = re.compile(r"(?:\s+(?:de|del|el|la|los|las|en|campo|estancia))+$")


def _tipo_dicho(extraido: dict) -> tuple[str | None, bool]:
    """El tipo de labor y si es una resiembra: el modelo la devuelve como un tipo más, pero es una siembra."""
    if extraido.get("tipo") == RESIEMBRA:
        return "siembra", True
    return (extraido.get("tipo") if extraido.get("tipo") in TIPOS else None), False


# Lo que se dice solo en una orden: «30 kilos por tachada», «una bolsa de 25 kilos por tanque».
_DE_LA_TACHADA = ("por_tachada", "envase", "envase_trae")


def _insumo(e: dict) -> dict:
    de_la_tachada = {"por_tachada": a_texto(e.get("por_tachada")), "envase": e.get("envase"), "envase_trae": a_texto(e.get("envase_trae"))}
    return {**(de_la_tachada if any(de_la_tachada.values()) else {}), "producto_dicho": e.get("producto"), "dosis_ha": a_texto(e.get("dosis_ha")),
            "cantidad": a_texto(e.get("cantidad")),
            "unidad": e.get("unidad") if e.get("unidad") in UNIDADES_DICHAS else None,
            "categoria": e.get("categoria") if e.get("categoria") in CATEGORIAS_NUEVO else None,
            "kg_por_bolsa": a_texto(e.get("kg_por_bolsa")),
            "producto_id": None, "catalogo_id": None, "nombre": None, "unidad_producto": None, "cultivo_id": None,
            "precio_usd": None, "opciones": None, "ofrecer_nuevo": False, "nuevo": None}


def _insumo_cargado(producto_id: UUID, nombre: str, dosis_ha: Decimal, unidad: str, unidad_producto: str) -> dict:
    """Un producto que ya está en otra labor o en una orden, con su dosis."""
    return {**_insumo({"producto": nombre, "dosis_ha": dosis_ha, "unidad": unidad}), "producto_id": str(producto_id),
            "nombre": nombre, "unidad_producto": unidad_producto}


def nombre_de_orden(o: op_ordenes.OrdenCargada) -> str:
    """«Las 80, 80 ha, con mosquito (Orden 001)»."""
    return f"{o.lote}, {fmt_numero(o.ha)} ha, con {o.equipo} ({o.nombre})"


_ORDENES_DICHAS = re.compile(r"\bordene?s? (?:numero |nro )?((?:\d{1,6}(?: y)?(?: |$))+)")


def numeros_de_orden(texto: str | None) -> list[int]:
    """Los números de «la orden 3» o «las órdenes 1, 2 y 3». «La orden de Las 80» no dice ninguno."""
    m = _ORDENES_DICHAS.search(normalizar(texto or ""))
    return [int(n) for n in re.findall(r"\d+", m.group(1))] if m else []


_unidad_nuevo = prod_bot.unidad_nuevo

# Una aplicación que no se sabe si ya se hizo (26/12/2026) ------------------------------------------------------------
MOMENTOS = [("orden", "Orden de trabajo"), ("hecha", "Ya se aplicó"), ("las_dos", "Las dos cosas")]
_LAS_DOS = re.compile(r"\b(?:las|los) dos\b|\bambas?\b|\bambos\b")
_FALTA_HACER = re.compile(r"\b(?:todavia|aun) no\b|\bno (?:se )?(?:hizo|aplico|aplicamos|fumigo|fumigamos|esta)\b|\bno todavia\b"
                          r"|\bfalta\b|\b(?:vamos|van|voy) a (?:hacer|aplicar|fumigar|pulverizar)|\bpara (?:hacer|aplicar|fumigar|manana)\b")
_PIDE_ORDEN = re.compile(r"\bordene?s?\b|\bplaguero\b")
_YA_HECHA = re.compile(r"\bhech[ao]\b|\baplicad[ao]\b|\b(?:se )?(?:hizo|aplico|aplicamos|fumigo|fumigamos|fumigaron|aplicaron)\b"
                       r"|\bhistorial\b")
_PASADO = re.compile(r"\bayer\b|\banoche\b|\banteayer\b|\bhace\b|\bpasad[ao]\b")
_FUTURO = re.compile(r"(?<!la )(?<!esta )(?<!de )\bmanana\b|\bque viene\b|\bproxim[ao]\b")


def momento_dicho(texto: str) -> str | None:
    """La respuesta a «¿Armo la orden de trabajo o ya se aplicó?». None si no es clara, o si trae otro dato."""
    t = normalizar(texto)
    if len(t.split()) > 12 or re.search(r"\d", t):
        return None
    if _LAS_DOS.search(t):
        return "las_dos"
    if _FALTA_HACER.search(t):
        return "orden"
    orden, hecha = bool(_PIDE_ORDEN.search(t)), bool(_YA_HECHA.search(t))
    return "las_dos" if orden and hecha else "orden" if orden else "hecha" if hecha or "ya" in t.split() else None


def _costo(e) -> dict | None:
    if not isinstance(e, dict) or a_texto(e.get("importe")) is None:
        return None
    return {"importe": a_texto(e["importe"]), "por": e.get("por") if e.get("por") in ("ha", "total") else "total",
            "moneda": _moneda(e.get("moneda"))}


def _temporales(e) -> bool | None:
    """Si se habló de temporales. Un borrador de antes del 17/12/2026 traía sus números: cuentan solo como mención."""
    return True if e is True or (isinstance(e, dict) and any(v is not None for v in e.values())) else None


# «No sé» como respuesta al costo: la labor queda con costo incompleto.
_NO_SE = re.compile(r"no|no se|no lo se|no sabemos|no se cuanto(?: costo| salio| fue)?|ni idea|no tengo idea"
                    r"|despues te digo|despues lo cargo")


# Lo que acompaña al número al contestar la distancia entre surcos («a 52 cm», «son 17,5 centímetros»).
_CM = r"\b(?:a|de|es|era|son|eran|fue|fueron|cm|cms|centimetros?|entre|surcos?)\b"


_UNIDADES_DOSIS = (("cc", r"cc|centimetros? cubicos?"), ("g", r"g|gr|gramos?"), ("l", r"l|lts?|litros?"),
                   ("kg", r"kg|kgs|kilos?|kilogramos?"), ("bolsa", r"bolsas?"))
_POR_HA = r"(?:por|x|/|cada)\s*(?:ha|has|hectareas?)"
_EN_TOTAL = r"(?:en\s+)?total|en\s+todo|en\s+todo\s+el\s+lote"


_ALREDEDOR = "de|son|fueron|eran|era|es|se|usaron|uso|unos?|unas?|eh|y|no|perdon|nomas|nada mas"


def _cantidad_dicha(texto: str, forma: str | None = None) -> dict | None:
    """Un texto que es solo una cantidad: «2,5 kilos por ha» es la dosis («en total por ha», también); «25 kilos en
    total», la cantidad. Sin «por ha» ni «total» no se adivina (pasa al modelo), salvo que ya se haya preguntado por una
    de las dos (`forma`)."""
    t = normalizar(texto)
    por_ha = bool(re.search(_POR_HA, t))
    if not por_ha and not re.search(_EN_TOTAL, t):
        if forma is None:
            return None
        por_ha = forma == "dosis_ha"
    unidad = next((u for u, patron in _UNIDADES_DOSIS if re.search(rf"\b(?:{patron})\b", t)), None)
    palabras = rf"{_POR_HA}|{_EN_TOTAL}|\b(?:{'|'.join(p for _, p in _UNIDADES_DOSIS)}|{_ALREDEDOR})\b"
    cantidad = numero_suelto(texto, palabras)
    if cantidad is None or cantidad <= 0:
        return None
    return {"dosis_ha": a_texto(cantidad) if por_ha else None, "cantidad": None if por_ha else a_texto(cantidad),
            "unidad": unidad}


# ¿Por ha o en total? (25/12/2026) En un mensaje largo, si alguna vez lo dijo; en la respuesta a la pregunta, cuál es.
_DIJO_POR_HA = re.compile(r"\b(?:por|x|cada|la|l|lts?|litros?|kgs?|kilos?|cc|g|gr|gramos?)\s+(?:ha|has|hectareas?)\b")
_DIJO_TOTAL = re.compile(r"\btotal(?:es)?\b|\bentre (?:todos?|todas?|los|las)\b")
_ES_POR_HA = re.compile(rf"(?:(?:{_ALREDEDOR}|la|dosis|eso) )*(?:{_POR_HA})")
_ES_TOTAL = re.compile(rf"(?:(?:{_ALREDEDOR}|el|eso) )*(?:{_EN_TOTAL})")
# Lo más que puede ser una dosis por ha, en l o kg, según qué es. Más que eso, un número suelto es el total.
_MAXIMA_POR_HA = {**op.DOSIS_MAXIMA, "semilla": Decimal(200)}


def _hay_que_aclarar(insumo: dict) -> bool:
    """Un número que se dijo sin «por ha» ni «total», y no se sabe cuál es (RB-08): un total que también podría ser la dosis
    («100 cc de Curanto»), o una dosis que no puede ser («200 litros de glifosato»). «2 litros de glifosato» es por ha,
    como se habla, y no se pregunta."""
    nuevo = insumo.get("nuevo") or {}
    unidad = insumo.get("unidad") or insumo.get("unidad_producto") or nuevo.get("unidad")
    unidad, factor = _CONVERSION.get(unidad, (unidad, Decimal(1)))
    if not insumo.get("sin_aclarar") or unidad not in ("l", "kg"):
        return False
    categoria = insumo.get("categoria_producto") or insumo.get("categoria") or nuevo.get("categoria")
    maxima = _MAXIMA_POR_HA.get(categoria, op.DOSIS_MAXIMA["herbicida"])
    if insumo.get("cantidad") is not None:
        return Decimal(insumo["cantidad"]) * factor <= maxima
    return Decimal(insumo["dosis_ha"]) * factor > maxima


def _aclarar(insumo: dict, texto: str) -> bool:
    """La respuesta a «¿por ha o en total?»: el número de la lista, las palabras o la cantidad entera («200 cc por ha»)."""
    t, k = normalizar(texto), elegido(texto, 2)
    if k is None:
        k = 0 if _ES_POR_HA.fullmatch(t) else 1 if _ES_TOTAL.fullmatch(t) else None
    if k is not None:
        cuanto = insumo["cantidad"] if insumo.get("cantidad") is not None else insumo["dosis_ha"]
        dicha = {"dosis_ha": None if k else cuanto, "cantidad": cuanto if k else None, "unidad": None}
    else:
        dicha = _cantidad_dicha(texto)
    if dicha is None:
        return False
    _poner_cantidad(insumo, dicha)
    return True


def _semilla_sin_nombre(e: dict, cultivo: str | None) -> dict:
    """«25 kilos de semilla por ha»: sin variedad, es la semilla de ese cultivo."""
    return {**e, "producto": f"semilla de {cultivo.lower()}" if cultivo else SEMILLA, "categoria": "semilla"}


def _es_semilla(insumo: dict) -> bool:
    return "semilla" in (insumo.get("categoria_producto"), insumo.get("categoria"),
                         (insumo.get("nuevo") or {}).get("categoria")) or bool(insumo.get("cultivo_id"))


def _poner_cantidad(insumo: dict, dicha: dict) -> None:
    """La dosis o el total dichos reemplazan a lo que había: van uno u otro (RN-13)."""
    if insumo.get("por_tachada") and dicha.get("sin_aclarar") and dicha["dosis_ha"] is not None:
        dicha = {**dicha, "dosis_ha": None, "por_tachada": dicha["dosis_ha"], "sin_aclarar": False}     # «el sulfato era 25»: sigue por tachada
    if _con_cantidad(dicha):
        insumo["dosis_ha"], insumo["cantidad"] = dicha["dosis_ha"], dicha["cantidad"]
        if dicha.get("por_tachada") or insumo.get("por_tachada"):
            insumo["por_tachada"] = dicha.get("por_tachada")
        if dicha.get("envase") or dicha["unidad"]:       # «30 kilos», que antes eran bolsas; un número solo sigue en bolsas
            for clave in ("envase", "envase_trae"):
                if dicha.get(clave) or insumo.get(clave):
                    insumo[clave] = dicha.get(clave)
            if dicha.get("envase"):
                insumo["unidad"] = None
        insumo.pop("sin_aclarar", None)
        insumo.pop("repartido", None)            # ya no es la parte de un total
        insumo.pop("no_alcanza", None)
        if dicha.get("sin_aclarar"):
            insumo["sin_aclarar"] = True
    if dicha["unidad"] is not None:
        insumo["unidad"] = dicha["unidad"]


def _dias_dichos(texto: str) -> list[tuple[int, int, int | None]]:
    """Los días (día, mes, año si se dijo) con los que se nombra una labor ya cargada."""
    t = re.sub(r"\b(?:primero|1ro|1[°º])(?=\s+de\b)", "1", sin_acentos(texto))
    dias = []
    for m in _DIA_DICHO.finditer(t):
        dia, mes, anio, nombre, anio_dicho, dia_2, mes_2 = m.groups()
        if not _DIA_NUEVO.search(t[:m.start()]):
            anio = anio or anio_dicho
            dias.append((int(dia or dia_2), MESES.index(nombre) + 1 if nombre else int(mes or mes_2),
                         int(anio) % 100 if anio else None))
    return dias


def _nombra_lote(nombre: str, texto: str) -> bool:
    """Si el texto (normalizado) nombra ese lote. Uno que es un número va con la palabra «lote»: un «3» suelto es otra cosa."""
    n = _norm_lote(nombre)
    if not n:
        return False
    antes = r"\b(?:lotes?|lt|potreros?) (?:n |nro |numero )?" if n.isdigit() else r"\b"
    return re.search(antes + re.escape(n) + r"\b", texto) is not None


def _con_cantidad(e: dict) -> bool:
    return any(e.get(k) is not None for k in ("dosis_ha", "cantidad", "por_tachada"))


_nombre_insumo = prod_bot.nombre_de


def _los_dichos(insumos: list[dict], dicho: str) -> list[dict]:
    """Los insumos que la persona nombra: por lo que dijo antes o por el comienzo del nombre; si no, los que tienen todo lo
    dicho («la 60i62», «el 48»)."""
    d = normalizar(dicho)
    if not d:
        return []
    return [i for i in insumos if d == normalizar(i.get("producto_dicho") or "")
            or normalizar(i.get("nombre") or "").startswith(d)] \
        or [i for i in insumos if prod_bot.lo_nombra(dicho, [i.get("nombre") or ""])]


def _notas(datos: dict) -> str | None:
    """Lo que se guarda en las notas de la siembra. La distancia entre surcos tiene su propia columna."""
    if datos.get("tipo") != "siembra":
        return None
    if not datos.get("semillas_metro"):
        return datos.get("notas_guardadas")
    return f"{fmt_numero(datos['semillas_metro'], 1)} semillas por metro"


def _semillas_metro(valor) -> str | None:
    n = a_decimal(valor)
    return a_texto(n) if n is not None and 0 < n <= SEMILLAS_METRO_MAXIMO else None


_SEPARADORES = re.compile(r"\s*(?:[,;/+]|\b[ye]\b)\s*")
_MENOS = re.compile(r"\b(?:menos|salvo|excepto)\b")
_RANGO = re.compile(r"(?:(?:los )?lotes? )?(?:del|desde el|de) (?:lote )?(\d{1,3}) (?:al|hasta el|a) (?:lote )?"
                    r"(\d{1,3})\b(.*)")
_ANTERIOR = re.compile(r"\b(?:anterior|ultim[ao]|recien|antes|vez pasada)\b")
_SIN_PRODUCTOS = re.compile(r"no|nada|ninguno|ninguna|ningun producto|sin productos?|no llevo(?: nada| productos?)?")


def _sonido(texto: str) -> str:
    """Cómo suena un nombre: «Kuzmac» y «Kusmac» son el mismo campo (los audios se transcriben de oído)."""
    t = texto
    for de, a in (("ce", "se"), ("ci", "si"), ("ch", "#"), ("qu", "k"), ("h", ""), ("z", "s"), ("c", "k"), ("v", "b"),
                  ("ll", "y")):
        t = t.replace(de, a)
    return re.sub(r"(.)\1+", r"\1", _singular(t))


def _campos_llamados(campos: list[str], dicho: str | None) -> list[str]:
    """Los campos con ese nombre: el exacto si está; si no, los que lo contienen o suenan igual."""
    d = _norm_campo(dicho or "")
    if not d:
        return []
    return [n for n in campos if _norm_campo(n) == d] or [n for n in campos if f" {d} " in f" {_norm_campo(n)} "] \
        or [n for n in campos if _sonido(_norm_campo(n)) == _sonido(d)]


def _encima(insumos: list[dict], propios: list[dict]) -> None:
    """Lo que la persona dijo distinto, sobre los productos copiados de otra labor."""
    for propio in propios:
        actual = next(iter(_los_dichos(insumos, propio["producto_dicho"])), None)
        if actual is None:
            insumos.append(propio)
        else:
            _poner_cantidad(actual, propio)


def relacionar(labores: list[dict]) -> None:
    """Las labores de un mismo mensaje. «En el lote 152 se sembró soja y se echó Cletodim» son dos, y la segunda es en el
    lote y el día de la primera, si no dice otros. «…y el lote 5 con lo mismo» lleva los productos de la primera."""
    for n, datos in enumerate(labores[1:], 1):
        previa = labores[n - 1]
        if not datos["lote_dicho"] and not datos["campo_dicho"] and not datos["todo_el_campo"]:
            for clave in ("lote_dicho", "campo_dicho", "todo_el_campo"):
                datos[clave] = previa[clave]
        if not datos["fecha_dicha"] and previa["fecha_dicha"]:
            datos["fecha_dicha"], datos["fecha"] = previa["fecha_dicha"], previa["fecha"]
        if not datos["igual_que"]:
            continue
        otro = _norm_lote(datos["igual_que"])
        origen = next((p for p in reversed(labores[:n]) if p["insumos"] and p["tipo"] in (datos["tipo"] or p["tipo"],)
                       and (_ANTERIOR.search(otro) or otro == _norm_lote(p["lote_dicho"] or ""))), None)
        if origen is not None:
            propios, datos["insumos"] = datos["insumos"], copy.deepcopy(origen["insumos"])
            _encima(datos["insumos"], propios)
            datos.update(tipo=origen["tipo"], igual_que=None)


class Labor:
    tipo = "labor"
    tabla = "labor"
    nombre = "la labor"
    titulo = "labor"
    ejemplo_correccion = "«fueron 40 ha», «era el lote 5», «2 litros de glifosato» o «fue ayer»"
    campos_si_no = frozenset({"contratado", "cerrar_lote", "reparto"})
    aclara_dosis = True                          # pregunta «¿por ha o en total?»; la orden va siempre por ha

    # Borrador ----------------------------------------------------------------------------------------------------

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        tipo, resiembra = _tipo_dicho(extraido)
        insumos = [_insumo(e) for e in extraido.get("insumos") or [] if e.get("producto")]
        if tipo == "siembra" and not any(i["categoria"] == "semilla" for i in insumos):
            insumos += [_insumo(_semilla_sin_nombre(e, extraido.get("cultivo"))) for e in extraido.get("insumos") or []
                        if not e.get("producto") and e.get("categoria") == "semilla" and _con_cantidad(e)][:1]
        return {
            "lote_dicho": extraido.get("lote"), "campo_dicho": extraido.get("campo"), "lote_id": None,
            "lote_nombre": None, "lote_ha": None, "opciones_lote": None,
            "tipo": tipo, "resiembra": resiembra, "equipo": extraido.get("equipo") if extraido.get("equipo") in EQUIPOS else None,
            "tipo_nombre": None,
            "fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
            "ha": a_texto(extraido.get("ha")),
            "todo_el_lote": extraido.get("todo_el_lote") is True and a_texto(extraido.get("ha")) is None,
            "cultivo_dicho": extraido.get("cultivo"), "cultivo_id": None, "cultivo_nombre": None,
            "distancia_surcos_cm": a_texto(extraido.get("distancia_surcos_cm")),
            "contratado": _bool(extraido.get("contratado")),
            "descripcion": extraido.get("descripcion"),
            "costo": _costo(extraido.get("costo")), "temporales": _temporales(extraido.get("temporales")),
            "insumos": insumos,
            "cerrar_lote": None, "semillas_metro": _semillas_metro(extraido.get("semillas_metro")),
            "todo_el_campo": extraido.get("todo_el_campo") is True,
            "igual_que": (extraido.get("igual_que") or "").strip() or None,
            "reparto_entero": True,
        }

    # Una labor ya cargada (28/12/2026): se corrige cualquiera que la persona pueda anular en el panel, no solo las suyas
    # de los últimos días ----------------------------------------------------------------------------------------------

    @staticmethod
    def al_corregir(conn: psycopg.Connection, registro_id: UUID, datos: dict) -> None:
        """Anota lo que hace falta de la anterior para que la corregida conserve lo que no se tocó. Se lee antes de anularla."""
        datos.update(corrige_id=str(registro_id), corrige_campana=op.campana_del_ciclo(conn, registro_id),
                     corrige_lote=str(op.obtener_labor(conn, registro_id).lote_id))

    @staticmethod
    def para_corregir(datos: dict) -> dict:
        """El borrador de una ya cargada, sin nada de su costo: vale el guardado, que lo conserva la operación. Así no se
        le muestra a quien no lo ve (RB-18) ni vuelve uno que se había descartado."""
        de_costo = ("costo", "costo_no_usado", "temporales", "temporales_por_referencia", "sin_costo", "a_otros_lotes", "precio_de")
        return {**{k: v for k, v in datos.items() if k not in de_costo}, "costo": None, "temporales": None}

    def de_una_cargada(self, l: op.Labor) -> dict:
        """El borrador de una labor ya cargada, como si se acabara de decir. Sin el costo (`para_corregir`)."""
        pulverizacion = l.tipo_labor.startswith("pulverizacion_")
        return {**self.desde_extraccion({}, l.fecha),
                "lote_id": str(l.lote_id), "lote_dicho": l.lote, "campo_dicho": l.campo, "lote_nombre": f"{l.lote} ({l.campo})",
                "lote_ha": format(l.ciclo_ha_limpias, "f"),
                "tipo": "pulverizacion" if pulverizacion else l.tipo_labor, "resiembra": l.resiembra,
                "equipo": l.tipo_labor.removeprefix("pulverizacion_") if pulverizacion else None,
                "tipo_nombre": l.tipo_labor_nombre, "fecha": l.fecha.isoformat(), "ha": a_texto(l.ha), "todo_el_lote": False,
                "cultivo_dicho": l.cultivo, "cultivo_id": str(l.cultivo_id) if l.cultivo_id else None, "cultivo_nombre": l.cultivo,
                "distancia_surcos_cm": a_texto(l.distancia_surcos_cm), "notas_guardadas": l.notas,
                "contratado": l.contratado, "descripcion": l.descripcion,
                "insumos": [_insumo_cargado(i.producto_id, i.producto, i.dosis_ha, i.unidad, i.unidad_producto) for i in l.insumos]}

    def nombradas(self, conn: psycopg.Connection, texto: str, hoy: date) -> list[op.Labor]:
        """Las labores ya cargadas de las que puede estar hablando el mensaje, por el lote (o el campo) y la labor que nombra,
        de la más nueva a la más vieja; si dice el día, las de ese día. Reglas fijas: el modelo después elige entre estas. Sin
        lote ni labor, o si nombra otra cosa («la lluvia del lote 1»), ninguna."""
        t = normalizar(texto)
        lotes = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
        campos = {c for _, c in lotes if _norm_campo(c) and re.search(rf"\b{re.escape(_norm_campo(c))}\b", t)}
        dichos = {l.id: c for l, c in lotes if _nombra_lote(l.nombre, t)}
        if campos & set(dichos.values()):            # «el lote 1 de Sánchez»: los otros lotes 1, no
            dichos = {i: c for i, c in dichos.items() if c in campos}
        elif campos and not dichos:
            dichos = {l.id: c for l, c in lotes if c in campos}
        tipos = {tipo for tipo, regla in _NOMBRA_TIPO.items() if regla.search(t)}
        if not tipos and (not dichos or _NOMBRA_OTRA.search(t)):
            return []
        halladas = [l for l in op.listar_labores(conn, hoy - timedelta(days=DIAS_CORREGIR), hoy)
                if l.puede_anular and (not dichos or l.lote_id in dichos)
                and (not tipos or ("pulverizacion" if l.equipo else l.tipo_labor) in tipos)]
        dias = _dias_dichos(texto)
        de_esos_dias = [l for l in halladas if any(
            (l.fecha.day, l.fecha.month) == (dia, mes) and anio in (None, l.fecha.year % 100) for dia, mes, anio in dias)]
        return (de_esos_dias or halladas)[:MAX_NOMBRADAS]

    @staticmethod
    def solo_labores(texto: str) -> bool:
        """Si nombra una labor y nada que pueda ser otra carga."""
        t = normalizar(texto)
        return any(regla.search(t) for regla in _NOMBRA_TIPO.values()) and not _NOMBRA_OTRA.search(t)

    def marcar_sin_aclarar(self, insumos: list[dict], texto: str) -> None:
        """Marca las cantidades que el modelo dio como total o por ha sin que la persona lo haya dicho."""
        t = normalizar(texto)
        for i in insumos if self.aclara_dosis else []:
            dijo = _DIJO_TOTAL if i["cantidad"] is not None else _DIJO_POR_HA
            if _con_cantidad(i) and not dijo.search(t):
                i["sin_aclarar"] = True

    @staticmethod
    def marcar_sueltos(datos: dict, texto: str) -> None:
        """Lo que la persona nombró y el modelo puede haber dejado afuera: las «31 ha» que no puso como hectáreas (hay
        lotes que se llaman así) y cada «Lote 1» de una enumeración."""
        if _MENOS.search(normalizar(texto)):
            return
        if datos.get("ha") is None and (dichas := list(dict.fromkeys(_HA_DICHAS.findall(texto)))):
            datos["ha_sueltas"] = dichas
        if numerados := list(dict.fromkeys(_LOTE_ENUMERADO.findall(texto))):
            datos["lotes_sueltos"] = numerados

    @staticmethod
    def _con_los_salteados(lotes, elegidos: list, sueltas: list[str], numerados: list[str]) -> list:
        """Los lotes elegidos más los del mismo campo que se llaman por las hectáreas que se dijeron y quedaron afuera
        (logs del 28/12/2026: faltó «Las 31»). Se ven en la confirmación. Un número que son las ha de un lote elegido, o de
        todos juntos, no es otro lote. También los «Lote 1» de una enumeración."""
        limpias = [l.ciclo.ha_limpias if l.ciclo else l.ha_limpias for l in elegidos]
        campos = {c for l, c in lotes if l in elegidos}
        for n in [*(n for n in sueltas if Decimal(n) not in (*limpias, sum(limpias))), *numerados]:
            hallados = [l for l, c in lotes if c in campos and _norm_lote(l.nombre) == n]
            if len(hallados) == 1 and hallados[0] not in elegidos:
                elegidos = [*elegidos, hallados[0]]
        return elegidos

    def de_una_orden(self, texto: str, extraido: dict, referencia: date) -> dict:
        """«Hecho»: la labor de una orden pendiente, con lo que se haya dicho distinto. Sin fecha dicha, la de hoy (D1)."""
        datos = self.desde_extraccion(extraido, referencia)
        self.marcar_sin_aclarar(datos["insumos"], texto)
        return {**datos, "de_orden": texto,
                "opciones_orden": None, "orden_elegida": None, "orden_id": None, "orden": None}

    @staticmethod
    def marcar_momento(datos: dict, sin_aclarar: bool) -> None:
        """Si hay que preguntar si la aplicación ya se hizo. `sin_aclarar`: lo que entendió el modelo. El día dicho manda:
        «la aplicación de ayer» ya se hizo; «mañana fumigamos», no."""
        dia = normalizar(datos.get("fecha_dicha") or "")
        if datos.get("tipo") == "pulverizacion" and not _PASADO.search(dia) and (sin_aclarar or _FUTURO.search(dia)):
            datos["momento"] = "preguntar"

    @staticmethod
    def de_un_lote(extraido: dict) -> bool:
        """Si una corrección es propia de un lote (sus ha, un total): en una labor de varios no vale para todos."""
        return bool(extraido.get("lote") or extraido.get("campo") or extraido.get("ha") is not None
                    or (extraido.get("costo") or {}).get("por") == "total"
                    or any(e.get("cantidad") is not None for e in extraido.get("insumos") or []))

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n = copy.deepcopy(datos)
        todo_el_campo = extraido.get("todo_el_campo") is True
        if extraido.get("lote") or extraido.get("campo") or todo_el_campo:
            n["lote_dicho"] = extraido.get("lote") or (None if todo_el_campo else n.get("lote_dicho"))
            n["campo_dicho"] = extraido.get("campo") or (n.get("campo_dicho") if todo_el_campo else None)
            n.update(todo_el_campo=todo_el_campo, lotes=None, reparto=None, ha_dichas=None, lote_id=None, lote_nombre=None, lote_ha=None, opciones_lote=None, cerrar_lote=None)
            if n.get("todo_el_lote"):
                n["ha"] = None                  # eran las ha del otro lote: se toman las del nuevo
        tipo, resiembra = _tipo_dicho(extraido)
        if tipo:
            n["tipo"], n["resiembra"] = tipo, resiembra
        if extraido.get("equipo") in EQUIPOS:
            n["equipo"] = extraido["equipo"]
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            n["fecha_dicha"], n["fecha"] = extraido["fecha_dicha"], fecha.isoformat() if fecha else None
            if n.get("momento") == "preguntar" and _PASADO.search(normalizar(extraido["fecha_dicha"])):
                n["momento"] = "hecha"           # «fue ayer»
        if a_texto(extraido.get("ha")) is not None:
            n["ha"], n["todo_el_lote"] = a_texto(extraido["ha"]), False
        elif extraido.get("todo_el_lote") is True:
            n["ha"], n["todo_el_lote"] = None, True
        if extraido.get("cultivo"):
            n.update(cultivo_dicho=extraido["cultivo"], cultivo_id=None, cultivo_nombre=None)
        distancia = a_decimal(extraido.get("distancia_surcos_cm"))
        if distancia is not None:
            n["distancia_surcos_cm"] = a_texto(distancia) if distancia else None      # 0: pidió sacarla
        if a_decimal(extraido.get("semillas_metro")) is not None:
            n["semillas_metro"] = _semillas_metro(extraido["semillas_metro"])             # 0: pidió sacarlas
        if _bool(extraido.get("contratado")) is not None:
            n["contratado"] = extraido["contratado"]
            if n["contratado"] and not n.get("costo") and n.get("costo_no_usado"):   # era contratada, al final
                n["costo"] = n.pop("costo_no_usado")
        if extraido.get("descripcion"):
            n["descripcion"] = extraido["descripcion"]
        if _costo(extraido.get("costo")):
            n["costo"], n["costo_no_usado"] = _costo(extraido["costo"]), None
        if _temporales(extraido.get("temporales")):
            n["temporales"] = True
        if (extraido.get("igual_que") or "").strip():       # los productos pasan a ser los de la otra labor
            n.update(igual_que=extraido["igual_que"].strip(), copiado_de=None, insumos=[])
        elif extraido.get("insumos") or extraido.get("insumos_quitar"):
            n.update(igual_que=None, copiado_de=None)       # dijo cuáles: ya no son los de la otra
        if campo == "repetido":
            extraido = self._contesta_repetido(n, extraido, texto)
        m = re.fullmatch(r"insumo\.(\d+)\.(?:dosis|forma)", campo or "")
        preguntado = n["insumos"][int(m.group(1))] if m else None       # se le preguntó cuánto se usó de este
        quitados = []
        for dicho in extraido.get("insumos_quitar") or []:
            fuera = _los_dichos(n["insumos"], dicho)
            quitados += fuera
            n["insumos"] = [i for i in n["insumos"] if not any(i is f for f in fuera)]
        # Una cantidad sin producto corrige un insumo que ya está; nunca agrega uno. Si el mensaje es solo eso («150
        # litros en total»), no se usa el producto que haya puesto el modelo: la persona no nombró ninguno.
        dicha = _cantidad_dicha(texto)
        suelta = dicha if dicha and dicha["unidad"] else None
        for e in [] if suelta else extraido.get("insumos") or []:
            nuevo = _insumo(e)
            if not (campo or "").endswith(".forma"):    # ya se le preguntó: lo que entendió el modelo vale
                self.marcar_sin_aclarar([nuevo], texto)
            if not e.get("producto"):
                if _con_cantidad(nuevo):
                    suelta = {k: nuevo.get(k) for k in ("dosis_ha", "cantidad", "unidad", "sin_aclarar", *(k for k in _DE_LA_TACHADA if k in nuevo))}
                semillas = [i for i in n["insumos"] if (i.get("nuevo") or {}).get("categoria") == "semilla"]
                if nuevo["kg_por_bolsa"] and len(semillas) == 1:         # «la bolsa trae 20 kilos»
                    semillas[0]["kg_por_bolsa"] = semillas[0]["nuevo"]["kg_por_bolsa"] = nuevo["kg_por_bolsa"]
                continue
            if n.get("cantidad_suelta"):                # ahora dijo de qué producto era, o dio las cantidades de nuevo
                if not _con_cantidad(nuevo):
                    nuevo.update(n["cantidad_suelta"])
                n["cantidad_suelta"] = None
            prod_bot.heredar_rechazado(nuevo, quitados, (("dosis_ha", "cantidad", *(k for k in _DE_LA_TACHADA if any(q.get(k) for q in quitados))), ("unidad",), ("categoria",)))
            actual = next(iter(_los_dichos(n["insumos"], e["producto"])), None) \
                or prod_bot.elegir_entre_opciones(n["insumos"], e["producto"]) \
                or prod_bot.cambiar_concentracion(n["insumos"], e["producto"], texto)
            if actual is None:
                n["insumos"].append(nuevo)
                continue
            _poner_cantidad(actual, nuevo)
            for clave in ("categoria", "kg_por_bolsa"):                     # del producto nuevo (RB-28)
                if nuevo[clave] is not None:
                    actual[clave] = nuevo[clave]
                    if actual.get("nuevo"):
                        actual["nuevo"][clave] = nuevo[clave]
                        if clave == "categoria":
                            actual["nuevo"]["unidad"] = _unidad_nuevo(nuevo[clave], actual.get("unidad"))
        suelta = suelta or n.get("cantidad_suelta")
        if not n["insumos"]:
            n["cantidad_suelta"] = None                     # no hay a cuál ponérsela
            if suelta and n["tipo"] == "siembra" and not quitados:      # salvo en una siembra: es la semilla
                semilla = _insumo(_semilla_sin_nombre(suelta, n.get("cultivo_nombre") or n.get("cultivo_dicho")))
                n["insumos"] = [{**semilla, "sin_aclarar": True} if suelta.get("sin_aclarar") else semilla]
        elif suelta:
            # La comparación es por identidad: dos insumos pueden tener los mismos datos.
            destino = next((i for i in n["insumos"] if i is preguntado), None) \
                or (n["insumos"][0] if len(n["insumos"]) == 1 else None)
            if destino is not None:
                _poner_cantidad(destino, suelta)
            n["cantidad_suelta"] = None if destino is not None else suelta
        claves = ("lote_dicho", "campo_dicho", "todo_el_campo", "semillas_metro", "igual_que", "tipo", "resiembra", "equipo", "fecha", "ha", "cultivo_dicho", "distancia_surcos_cm",
                  "contratado", "descripcion", "costo", "temporales", "insumos", "cantidad_suelta")
        cambios = [{"campo": c, "antes": datos.get(c), "despues": n.get(c)} for c in claves if n.get(c) != datos.get(c)]
        return n, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        n = copy.deepcopy(datos)
        if campo == "lote" and datos.get("opciones_lote"):
            k = elegido(texto, len(datos["opciones_lote"]))
            if k is None:
                k = elegido_por_nombre(texto, [o["nombre"] for o in datos["opciones_lote"]])
            if k is None:
                return None
            n.update(lote_id=datos["opciones_lote"][k]["id"], opciones_lote=None, cerrar_lote=None)
            return n
        if campo == "momento":
            momento = momento_dicho(texto)
            return {**n, "momento": momento} if momento else None
        if campo == "orden":
            if numeros_de_orden(texto):
                return {**n, "de_orden": texto, "lote_dicho": None, "campo_dicho": None}
            k = elegido(texto, len(datos["opciones_orden"]))
            if k is None:
                k = elegido_por_nombre(texto, [o["nombre"] for o in datos["opciones_orden"]])
            return {**n, "orden_elegida": datos["opciones_orden"][k]["id"]} if k is not None else None
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**n, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        if campo == "ha":
            if _TODO_EL_LOTE.fullmatch(normalizar(texto)) and datos.get("lote_ha"):
                return {**n, "ha": datos["lote_ha"], "todo_el_lote": True}
            ha = numero_suelto(texto, _HA)
            return {**n, "ha": a_texto(ha)} if ha is not None else None
        if campo == "cultivo" and len(texto.split()) <= 3:
            return {**n, "cultivo_dicho": texto.strip(), "cultivo_id": None, "cultivo_nombre": None}
        if campo == "campo" and len(texto.split()) <= 5:
            return {**n, "campo_dicho": texto.strip()}
        if campo == "igual_que" and _SIN_PRODUCTOS.fullmatch(normalizar(texto).strip(" .!")):
            return {**n, "igual_que": None}
        if campo in self.campos_si_no:
            respuesta = si_o_no(texto)
            return {**n, campo: respuesta} if respuesta is not None else None
        if campo == "descripcion" and texto.strip():
            return {**n, "descripcion": texto.strip()}
        if campo == "distancia_surcos":
            if _NO_SE.fullmatch(normalizar(texto).strip(" .!")):
                return {**n, "distancia_surcos_cm": None}
            distancia = numero_suelto(texto, _CM)
            return {**n, "distancia_surcos_cm": a_texto(distancia)} if distancia is not None else None
        if campo == "costo" and _NO_SE.fullmatch(normalizar(texto).strip(" .!")):
            return {**n, "sin_costo": True}
        if campo == "cantidad_suelta":
            k = elegido(texto, len(n["insumos"]))
            for nombres in ([_nombre_insumo(i) for i in n["insumos"]], [i["producto_dicho"] for i in n["insumos"]]):
                k = elegido_por_nombre(texto, nombres) if k is None else k
            if k is None:
                return None
            _poner_cantidad(n["insumos"][k], n["cantidad_suelta"])
            return {**n, "cantidad_suelta": None}
        if campo == "repetido":
            quedan = repetidos.responder(n["insumos"], texto, _cantidad_dicha(texto, repetidos.forma(n["insumos"])))
            return {**n, "insumos": quedan} if quedan is not None else None
        m = re.fullmatch(r"insumo\.(\d+)\.dosis", campo)
        if m:
            insumo, dicha = n["insumos"][int(m.group(1))], _cantidad_dicha(texto)
            if dicha is None and self.aclara_dosis and insumo.get("unidad_producto") in ("l", "kg"):
                dicha = _cantidad_dicha(texto, "cantidad")          # «1,4 kg»: después se pregunta si es por ha
                if dicha is not None and dicha["unidad"] != "bolsa":
                    dicha["sin_aclarar"] = True
                else:
                    dicha = None
            if dicha is None:
                return None
            _poner_cantidad(insumo, dicha)
            return n
        m = re.fullmatch(r"insumo\.(\d+)\.forma", campo)
        if m:
            return n if _aclarar(n["insumos"][int(m.group(1))], texto) else None
        m = re.fullmatch(r"insumo\.(\d+)(?:\.(categoria|unidad|parecido))?", campo)
        if not m:
            return None
        k = int(m.group(1))
        varios = concentraciones.juntos(n["insumos"], k) if m.group(2) is None else {}
        if varios:
            return n if concentraciones.responder(n["insumos"], varios, texto) else None
        return n if prod_bot.responder(n["insumos"][k], m.group(2), texto, self._nuevo) else None

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        revision = ((Revision(falta="momento", opciones=MOMENTOS) if datos.get("momento") == "preguntar" else None)
                    or self._resolver_orden(conn, datos)
                    or self._resolver_lote(conn, datos) or self._copiar_de_otra(conn, datos)
                    or self._resolver_tipo(conn, datos) or self._unir_variedades(conn, datos)
                    or self._faltantes(datos) or self._costo_sin_contratar(datos)
                    or self._costo_de_temporales(conn, datos)
                    or (Revision(falta="cantidad_suelta") if datos.get("cantidad_suelta") else None)
                    or self._resolver_insumos(conn, datos) or self._repetidos(datos)
                    or self._resolver_cultivo(conn, datos) or self._resolver_nuevos(conn, datos)
                    or self._repartir(conn, datos))
        if revision is not None:
            return revision
        try:
            resultado = []
            # Se prueba y se deshace: los productos nuevos, el cierre del lote y la labor.
            with conn.transaction() as punto:
                preparado = self._preparar(datos, hoy, self._crear_nuevos(conn, datos))
                cerrado = self._cerrar_si_hace_falta(conn, datos, hoy)
                resultado.append((self._cargar(conn, preparado, datos), cerrado))
                raise psycopg.Rollback(punto)
        except ErrorValidacion as e:
            rechazo = self._revision_del_error(datos, e)
            if datos.get("lotes") and (rechazo.falta in ("cerrar_lote", "ha") or e.codigo == "ciclo_cerrado"):
                return Revision()                # es de ese lote, no de todos: se pregunta al separarlos
            return rechazo
        (r, cambios), cerrado = resultado[0]
        # El stock negativo se avisa solo en el panel (pedido del 20/12/2026; RN-32).
        avisos = [a for a in r.avisos if a not in op.avisos_stock(r.labor)]
        if datos["tipo"] in ("pulverizacion", "fertilizacion") and not datos["insumos"]:
            avisos.insert(0, "Ojo: va sin productos. Si se usó alguno, decime cuál y la dosis.")
        if datos["tipo"] == "siembra" and not any(map(_es_semilla, datos["insumos"])):
            avisos.insert(0, "Ojo: va sin semilla. Decime cuál y cuántos kilos o bolsas por ha.")
        return Revision(avisos=avisos, detalle=self._detalle(r.labor, cerrado, datos, ve_costos(conn)), hecho=r.labor,
                        cambios=cambios, aclarar_servicio=ve_costos(conn) and self._con_maquina_propia(datos))

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        if falta == "lote":
            if datos.get("opciones_lote"):
                texto = "¿En qué lote?\n" + "\n".join(f"{k}. {o['nombre']}"
                                                     for k, o in enumerate(datos["opciones_lote"], 1))
            else:
                texto = "¿En qué lote fue? Decime el lote y, si hace falta, el campo."
        elif falta == "momento":
            texto = ORDEN_O_HECHA
        elif falta == "orden":
            texto = "¿Cuál se hizo?\n" + "\n".join(f"{k}. {o['nombre']}" for k, o in enumerate(datos["opciones_orden"], 1))
        elif falta == "campo":
            texto = "¿En todo qué campo fue? " + ", ".join(datos["opciones_campo"]) + "."
        elif falta == "igual_que":
            texto = "¿Qué productos se usaron y con qué dosis? Si no llevó ninguno, decime «ninguno»."
        elif falta == "reparto":
            texto = self._pregunta_reparto(datos)
        elif falta == "tipo":
            texto = ("¿Qué labor fue? (siembra, resiembra, pulverización, fertilización, carpidor, disco, rastra cadena, "
                     "rolo picador, rolo desterronador, carpida manual u otra)")
        elif falta == "fecha":
            texto = "¿Qué día fue la labor? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "ha":
            texto = f"¿Cuántas ha se {'resembraron' if datos.get('resiembra') else 'trabajaron'}?" + (
                f" {datos['lote_nombre']} tiene {fmt_numero(datos['lote_ha'])} ha limpias: si fue todo, decime «todo»."
                if datos.get("lote_ha") else "")
        elif falta == "cultivo":
            texto = "¿Qué cultivo sembraste?"
        elif falta == "distancia_surcos":
            texto = "¿A cuántos cm entre surcos? Si no sabés, decime «no sé» y va sin ese dato."
        elif falta == "descripcion":
            texto = "¿Qué se hizo? Contámelo en pocas palabras."
        elif falta == "costo":
            texto = "¿Cuánto costó? Decime el importe, si es por ha o total, y si es en pesos o dólares."
            if datos.get("temporales"):
                texto += " Si no sabés, decime «no sé» y queda con costo incompleto."
        elif falta in self.campos_si_no:
            texto = ("¿Terminaste de cosechar? Si me decís que sí, cierro el lote el "
                     f"{formatear_fecha(date.fromisoformat(datos['fecha']))} y cargo la siembra."
                     if falta == "cerrar_lote" else "Respondé Sí o No.")
        elif falta == "cantidad_suelta":
            suelta = datos["cantidad_suelta"]
            cuanto = prod_bot.fmt_cantidad(suelta["dosis_ha"] or suelta["cantidad"], suelta["unidad"],
                                           por_ha=suelta["dosis_ha"] is not None)
            texto = f"{cuanto}: ¿de qué producto?\n" + "\n".join(
                f"{k}. {_nombre_insumo(i)}" for k, i in enumerate(datos["insumos"], 1))
        elif falta == "repetido":
            texto = repetidos.pregunta(datos["insumos"])
        elif falta == "bloqueo":
            texto = "Corregí el dato o cancelá la carga."
        else:
            m = re.fullmatch(r"insumo\.(\d+)(?:\.(dosis|forma|categoria|unidad|parecido))?", falta or "")
            insumo = datos["insumos"][int(m.group(1))] if m else {}
            que = m.group(2) if m else None
            nombre = _nombre_insumo(insumo)
            if que == "dosis":
                propia = insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
                en = f", en {prod_bot.EN_UNIDAD[propia]}" if propia in prod_bot.EN_UNIDAD else ""
                texto = f"¿Cuánto {nombre} se usó? Decime la dosis por ha o el total{en}."
            elif que == "forma":
                cuanto = insumo["cantidad"] if insumo.get("cantidad") is not None else insumo["dosis_ha"]
                unidad = insumo.get("unidad") or insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
                texto = f"{fmt_numero(cuanto, 4)} {_UNIDAD.get(unidad, unidad)} de {nombre}: ¿por ha o en total?\n1. Por ha\n2. En total"
            elif m and que is None and (varios := concentraciones.juntos(datos["insumos"], int(m.group(1)))):
                texto = concentraciones.pregunta(varios)
            else:
                texto = prod_bot.pregunta(insumo, que)
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        orden = [f"Con esto queda hecha la {datos['orden']}."] if datos.get("orden") else []
        lineas = ([f"Labor: {self.resumen(datos)}."] + orden + nota_fecha(datos) + self._dicho(datos) + revision.detalle
                  + revision.avisos)
        return "\n".join(lineas + self._renglon_notas(datos) + [LA_CARGO])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        """Todo en la transacción del Sí: los productos nuevos (RB-28), el cierre del lote (RN-02) y la labor."""
        preparado = self._preparar(datos, hoy, self._crear_nuevos(conn, datos))
        self._cerrar_si_hace_falta(conn, datos, hoy)
        return self._cargar(conn, preparado, datos)[0].labor.id

    @staticmethod
    def _cargar(conn: psycopg.Connection, preparado: op.DatosLabor, datos: dict) -> tuple[op.Revision, list[op.Cambio]]:
        """La labor cargada y, si corrige otra, lo que cambió."""
        if not datos.get("corrige_id"):
            if datos.get("precio_de") and not datos.get("costo") and (datos.get("contratado") or datos["tipo"] in ("carpida", "otra")):
                precio = op.precio_dicho_por_ha(conn, UUID(datos["precio_de"]), preparado.tipo_labor)
                preparado = replace(preparado, precio_ha_declarado=precio)
            return op.guardar_labor(conn, preparado), []
        anterior, mantener = UUID(datos["corrige_id"]), not datos.get("costo")
        labor = op.obtener_labor(conn, op.cargar_correccion(conn, anterior, datos.get("corrige_campana"), preparado, mantener,
                                                            por_ha=bool(datos.get("a_otros_lotes"))))
        [antes] = op.labores_por_id(conn, [anterior])
        cambios = op.cambios_de_correccion(conn, antes, labor, mantener)
        return op.Revision(labor, op.avisos_correccion(conn, antes, labor)), cambios

    @staticmethod
    def confirmacion_cambios(datos: dict, revision: Revision) -> str | None:
        """Al corregir una ya cargada: solo lo que cambia. None si no cambia nada (no se entendió qué corregir)."""
        por_stock = {i["nombre"] for i in datos["insumos"] if i.get("por_stock")}     # RB-26: el que se agrega sin preguntar cuál
        cambios = [f"- {c.dato}: {c.antes or 'nada'} → {c.despues or 'nada'}"
                   + (". Es el que tiene stock." if not c.antes and c.dato in por_stock else "") for c in revision.cambios]
        if not cambios:
            return None
        # Lo que además hace la carga y no es un cambio de la labor: crear o agregar un producto, cerrar el ciclo.
        aparte = [x for x in revision.detalle if x.startswith("Antes cierro") or "Producto nuevo" in x or "Lo agrego" in x]
        return "\n".join(cambios + ["Lo demás queda igual."] + aparte + revision.avisos)

    @staticmethod
    def _con_maquina_propia(datos: dict) -> bool:
        """Si se carga con el valor de referencia, como servicio propio."""
        return (not datos.get("contratado") and not datos.get("costo") and not datos.get("corrige_id")
                and datos.get("tipo") not in ("carpida", "otra") and datos.get("equipo") not in ("dron", "avion"))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_labor(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        que = datos.get("tipo_nombre") or datos.get("tipo") or "labor sin definir"
        if datos.get("tipo") == "siembra" and datos.get("cultivo_nombre"):
            que += f" de {datos['cultivo_nombre']}"
        donde = datos.get("lote_nombre") or datos.get("lote_dicho") or "lote sin definir"
        cuantas = datos.get("ha")
        if datos.get("lotes"):
            donde = f"{len(datos['lotes'])} lotes ({', '.join(o['nombre'] for o in datos['lotes'])})"
            cuantas = cuantas or self._ha_de(datos["lotes"])
        ha = f"{fmt_numero(cuantas)} ha" if cuantas else "? ha"
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{que} en {donde}, {ha}, el {fecha}"

    # La orden que se hizo (23/12/2026) --------------------------------------------------------------------------------

    def _resolver_orden(self, conn, datos: dict) -> Revision | None:
        if not datos.get("de_orden") or datos.get("orden_id"):
            return None
        pendientes = op_ordenes.listar_ordenes(conn, solo_pendientes=True)
        if not pendientes:                       # la marcaron o la anularon en el panel mientras tanto
            return Revision(falta="bloqueo", error=SIN_ORDENES)
        elegidas = [o for o in pendientes if str(o.id) == datos.get("orden_elegida")] or self._ordenes_dichas(conn, datos, pendientes)
        if len(elegidas) == 1:
            self._tomar_orden(datos, elegidas[0])
            return None
        datos["opciones_orden"] = [{"id": str(o.id), "nombre": nombre_de_orden(o)}
                                   for o in (elegidas or pendientes)[:MAX_LOTES_EN_LISTA]]
        dicho = " de ".join(x for x in (datos.get("lote_dicho"), datos.get("campo_dicho")) if x) or datos["de_orden"]
        return Revision(falta="orden", error=None if elegidas else f"No encontré una orden pendiente para «{dicho}».")

    def _ordenes_dichas(self, conn, datos: dict, pendientes: list) -> list:
        """Las pendientes que pueden ser: por el número, por el lote o el campo, o todas si no dijo cuál."""
        numeros = numeros_de_orden(datos["de_orden"])
        if numeros:
            return [o for o in pendientes if o.numero in numeros]
        dicho, campo = datos.get("lote_dicho"), datos.get("campo_dicho")
        if not dicho and not campo:
            return pendientes
        con_orden = {o.lote_id for o in pendientes}
        lotes = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes if l.id in con_orden]
        hallados = (self._buscar_lote(lotes, dicho, campo) if dicho else []) or self._lotes_del_campo(lotes, dicho or campo, campo)
        return [o for o in pendientes if o.lote_id in {l.id for l in hallados}]

    @staticmethod
    def _tomar_orden(datos: dict, o: op_ordenes.OrdenCargada) -> None:
        propios = datos["insumos"]
        insumos = [_insumo_cargado(i.producto_id, i.producto, i.dosis_ha, i.unidad, i.unidad) for i in o.insumos]
        _encima(insumos, propios)
        datos.update(orden_id=str(o.id), orden=o.nombre, opciones_orden=None, insumos=insumos, igual_que=None,
                     lote_id=str(o.lote_id), lote_nombre=None, lote_ha=None, lote_dicho=o.lote, campo_dicho=o.campo,
                     lotes=None, todo_el_campo=False, todo_el_lote=False, ha=datos.get("ha") or format(o.ha, "f"),
                     # Si dijo otro equipo queda el suyo: la labor no pasa y se le avisa, en vez de cargar el de la orden.
                     tipo="pulverizacion", resiembra=False, equipo=datos.get("equipo") or o.equipo,
                     contratado=o.equipo == "dron" if datos.get("contratado") is None else datos["contratado"])

    # Resolver nombres contra la base ------------------------------------------------------------------------------

    def _resolver_lote(self, conn, datos: dict) -> Revision | None:
        sueltos = [datos.pop(k, None) or [] for k in ("ha_sueltas", "lotes_sueltos")]     # solo para lo que se dijo primero
        campos = listar_campos(conn)                                            # sin campos archivados (RF-01)
        lotes = [(l, c.nombre) for c in campos for l in c.lotes]
        if datos.get("lotes"):
            vigentes = {str(l.id) for l, _ in lotes}
            if all(o["id"] in vigentes for o in datos["lotes"]):
                return None
            datos["lotes"] = None                # se archivó o borró alguno mientras tanto: se buscan de nuevo
        if datos.get("lote_id"):
            lote = next((l for l, _ in lotes if str(l.id) == datos["lote_id"]), None)
            if lote is None:                     # se archivó o borró mientras tanto
                datos.update(lote_id=None, lote_nombre=None, lote_ha=None)
                return Revision(falta="lote", error="Ese lote ya no está disponible.")
            if not datos.get("lote_nombre"):
                campo = next(c for l, c in lotes if l.id == lote.id)
                datos["lote_nombre"] = self._nombre_lote(lote.nombre, campo, lotes)
                datos["lote_ha"] = format(lote.ciclo.ha_limpias if lote.ciclo else lote.ha_limpias, "f")
            return None
        if datos.get("opciones_lote"):
            return Revision(falta="lote")
        todos = [{"id": str(l.id), "nombre": self._nombre_lote(l.nombre, c, lotes)} for l, c in lotes]
        encontrados = []
        if datos.get("todo_el_campo"):
            nombres = [c.nombre for c in campos if c.lotes]
            dicho = datos.get("campo_dicho") or datos.get("lote_dicho")
            llamados = _campos_llamados(nombres, dicho) if dicho else nombres
            if len(llamados) == 1:
                return self._tomar_varios(conn, datos, [l for l, c in lotes if c == llamados[0]], lotes)
            unico = self._buscar_lote(lotes, dicho, None) if dicho and not llamados else []
            if len(unico) == 1:                  # «todo el campo del Monte», y Monte es un lote
                return self._tomar_varios(conn, datos, unico, lotes)
            if nombres:                          # no se sabe cuál: se pregunta, no se carga en todos
                datos.update(opciones_campo=llamados or nombres, campo_dicho=None, lote_dicho=None)
                return Revision(falta="campo", error=f"No encontré el campo «{dicho}»." if dicho and not llamados
                                else None)
        if not datos.get("lote_dicho"):
            encontrados = self._lote_dicho_como_campo(lotes, [c.nombre for c in campos], datos.get("campo_dicho")) \
                or self._lotes_del_campo(lotes, datos.get("campo_dicho"), None)
        if not datos.get("lote_dicho") and not encontrados:
            datos["opciones_lote"] = todos if 1 < len(todos) <= MAX_LOTES_EN_LISTA else None
            if len(todos) == 1:                  # un solo lote en el establecimiento: no hay nada que preguntar
                datos["lote_id"] = todos[0]["id"]
                return self._resolver_lote(conn, datos)
            return Revision(falta="lote")
        if not encontrados:
            encontrados = self._buscar_lote(lotes, datos["lote_dicho"], datos.get("campo_dicho"))
        if not encontrados:
            varios, sin_lote = self._varios_lotes(lotes, datos["lote_dicho"], datos.get("campo_dicho"))
            if sin_lote:
                return Revision(falta="lote", error=f"De los lotes que dijiste, no sé cuál es «{sin_lote}». Decime todos "
                                                    "de nuevo, por favor.")
            if varios:
                return self._tomar_varios(conn, datos, self._con_los_salteados(lotes, varios, *sueltos), lotes)
            encontrados = self._lotes_del_campo(lotes, datos["lote_dicho"], datos.get("campo_dicho"))
        if len(encontrados) == 1:
            datos["lote_id"] = str(encontrados[0].id)
            return self._resolver_lote(conn, datos)
        if encontrados:
            ids = {str(l.id) for l in encontrados}
            datos["opciones_lote"] = [o for o in todos if o["id"] in ids][:MAX_LOTES_EN_LISTA]
            return Revision(falta="lote")
        datos["opciones_lote"] = todos if len(todos) <= MAX_LOTES_EN_LISTA else None
        dicho = datos["lote_dicho"] + (f" de {datos['campo_dicho']}" if datos.get("campo_dicho") else "")
        return Revision(falta="lote", error=f"No encontré el lote «{dicho}».")

    # Varios lotes y «lo mismo que en otro» (21/12/2026) -------------------------------------------------------------

    def _tomar_varios(self, conn, datos: dict, elegidos: list, lotes) -> Revision | None:
        """Los lotes que se dijeron. Uno solo es una labor común; varios se revisan con el primero y después se separan
        en una carga por lote."""
        if len(elegidos) == 1:
            datos.update(lote_id=str(elegidos[0].id), todo_el_campo=False)
            return self._resolver_lote(conn, datos)
        ids = {l.id for l in elegidos}
        datos["lotes"] = [{"id": str(l.id), "nombre": self._nombre_lote(l.nombre, c, lotes),
                           "ha": format(l.ciclo.ha_limpias if l.ciclo else l.ha_limpias, "f")}
                          for l, c in lotes if l.id in ids]
        return None

    @staticmethod
    def _lotes_del_campo(lotes, dicho: str | None, campo_dicho: str | None) -> list:
        """«El lote Bambi» cuando Bambi es un campo: sus lotes. Si tiene uno solo, es ese; si no, se pregunta cuál."""
        llamados = _campos_llamados(list(dict.fromkeys(c for _, c in lotes)), _norm_lote(dicho or ""))
        if campo_dicho:
            llamados = _campos_llamados(llamados, campo_dicho)
        return [l for l, c in lotes if c in llamados]

    @staticmethod
    def _varios_lotes(lotes, dicho: str, campo_dicho: str | None) -> tuple[list, str | None]:
        """Los lotes de «4 y 5», «2, 3 y 6», «del 2 al 5», «4 de Sánchez y 2 de Aranda» o «todos menos el 3», con reglas
        fijas. Devuelve (los lotes, None), ([], el que no se encontró) o ([], None) si no es una lista de lotes."""
        nombres = list(dict.fromkeys(c for _, c in lotes))
        menos = _MENOS.split(normalizar(dicho), maxsplit=1)
        if len(menos) == 2:
            delante = re.sub(r"\b(?:tod[oa]s?|los|lotes?|el|campo|de|del)\b", " ", menos[0]).strip()
            llamados = _campos_llamados(nombres, campo_dicho or delante) or (nombres if len(nombres) == 1 else [])
            if len(llamados) != 1:
                return [], dicho
            sacados = Labor._buscar_lote(lotes, menos[1], llamados[0])
            sin_lote = None
            if not sacados:
                sacados, sin_lote = Labor._varios_lotes(lotes, menos[1], llamados[0])
            elif len(sacados) > 1:
                sacados = []
            if not sacados:
                return [], sin_lote or menos[1].strip()
            return [l for l, c in lotes if c == llamados[0] and l not in sacados], None
        rango = _RANGO.fullmatch(normalizar(dicho))
        if rango and int(rango.group(1)) < int(rango.group(2)):
            partes = [f"{n}{rango.group(3)}" for n in range(int(rango.group(1)), int(rango.group(2)) + 1)]
        else:
            partes = [p.strip() for p in _SEPARADORES.split(dicho.strip(" .")) if p.strip()]
        if len(partes) < 2:
            return [], None
        # El campo de cada parte: «4 y 5 de Sánchez» son los dos de Sánchez; «4 de Sánchez y 2 de Aranda», cada uno.
        leidas = []
        for parte in partes:
            p, propio = _norm_lote(parte), None
            for nombre in sorted(nombres, key=len, reverse=True):
                c = _norm_campo(nombre)
                if c and f" {c} " in f" {p} ":
                    propio, p = nombre, _COLA.sub("", f" {p} ".replace(f" {c} ", " ").rstrip()).strip()
                    break
            if propio and not p and leidas and leidas[-1]["campo"] is None:      # «4 y 5, Sánchez»
                leidas[-1]["campo"] = propio
            else:
                leidas.append({"lote": p, "campo": propio, "dicho": parte})
        for a, b in zip(reversed(leidas[:-1]), reversed(leidas[1:]), strict=True):    # el de la derecha
            a["campo"] = a["campo"] or b["campo"]
        for a, b in zip(leidas[:-1], leidas[1:], strict=True):                        # si no hay, el de la izquierda
            b["campo"] = b["campo"] or (None if campo_dicho else a["campo"])
        elegidos, sin_lote = [], None
        for leida in leidas:
            campo = leida["campo"] or campo_dicho
            hallados = Labor._buscar_lote(lotes, leida["lote"], campo) if leida["lote"] \
                else [l for l, c in lotes if c == campo]
            if len(hallados) == 1:
                elegidos += [l for l in hallados if l not in elegidos]
            else:
                sin_lote = sin_lote or leida["dicho"]
        if not elegidos:                         # ninguna parte es un lote: era un solo nombre, con «y» o una coma
            return [], None
        return ([], sin_lote) if sin_lote else (elegidos, None)

    @staticmethod
    def _ha_de(lotes: list[dict]) -> Decimal:
        return sum((Decimal(o["ha"]) for o in lotes), Decimal(0))

    def _ha_a_repartir(self, datos: dict) -> Decimal:
        """Las ha de todos los lotes juntos. 0 si no se saben: una resiembra suele ser de una parte de cada uno."""
        if datos.get("ha"):
            return Decimal(datos["ha"])
        return Decimal(0) if datos.get("resiembra") and not self._enteros(datos) else self._ha_de(datos["lotes"])

    @staticmethod
    def _enteros(datos: dict) -> bool:
        return bool(datos.get("todo_el_lote") or datos.get("todo_el_campo"))

    @staticmethod
    def _por_ha(total: str, ha: Decimal) -> Decimal:
        return (Decimal(total) / ha).quantize(Decimal("0.0001"), ROUND_HALF_UP)

    @staticmethod
    def _por_bolsa(conn, insumo: dict) -> Decimal | None:
        """Cuánto de lo dicho entra en una bolsa. None si el producto no va en bolsas o le falta ese dato."""
        nuevo = insumo.get("nuevo")
        if nuevo:
            kg = nuevo.get("kg_por_bolsa")
            fila = (nuevo["unidad"], Decimal(kg) if kg else None, None)
        else:
            tabla = "producto" if insumo.get("producto_id") else "catalogo_producto"
            fila = conn.execute(f"select unidad, kg_por_bolsa, semillas_por_bolsa from {tabla} where id = %s",
                                (_uuid(insumo.get("producto_id") or insumo.get("catalogo_id")),)).fetchone()
        if fila is None or fila[0] != "bolsa":
            return None
        unidad, factor = _CONVERSION.get(insumo.get("unidad"), (insumo.get("unidad") or "bolsa", Decimal(1)))
        cuanto = cuanto_por_bolsa(unidad, *fila[1:])
        return cuanto / factor if cuanto else None

    def _repartir(self, conn, datos: dict) -> Revision | None:
        """Un total dicho para varios lotes («270 bolsas entre los dos») se reparte parejo por ha solo con el sí."""
        nombres = [_nombre_insumo(i) for i in datos["insumos"]]
        repetido = next((n for n in nombres if nombres.count(n) > 1), None)
        if datos.get("lotes") and repetido:      # «2 litros en el 1 y 3 en el 2»: no va todo en los dos
            return Revision(falta="bloqueo", error=f"Nombraste {repetido} más de una vez y son {len(datos['lotes'])} lotes: "
                                                   "no sé cuánto va en cada uno. Cargá cada lote por separado.")
        costo = datos.get("costo") or {}
        totales = [i for i in datos["insumos"] if i.get("cantidad") is not None]
        if not datos.get("lotes") or not (totales or costo.get("por") == "total"):
            return None
        ha = self._ha_a_repartir(datos)
        if not datos.get("reparto") or ha <= 0:
            return Revision(falta="reparto")
        datos["reparto_entero"] = True
        for i in totales:
            por_bolsa = self._por_bolsa(conn, i)
            if por_bolsa is not None:            # bolsas enteras: `separar` le da a cada lote las suyas
                partes = repartir_bolsas(Decimal(i["cantidad"]), por_bolsa, [Decimal(o["ha"]) for o in datos["lotes"]])
                if partes is None:
                    return Revision(falta=f"insumo.{datos['insumos'].index(i)}.dosis",
                                    error=f"No alcanza para los {len(datos['lotes'])} lotes: las bolsas van enteras.")
                i["partes"] = [format(p, "f") for p in partes]
                continue
            i.update(dosis_ha=format(self._por_ha(i["cantidad"], ha), "f"), cantidad=None)
        if costo.get("por") == "total":
            datos["costo"] = {**costo, "por": "ha", "importe": format(self._por_ha(costo["importe"], ha), "f")}
        return None

    def _pregunta_reparto(self, datos: dict) -> str:
        n, ha, costo = len(datos["lotes"]), self._ha_a_repartir(datos), datos.get("costo") or {}
        if datos.get("reparto") is False or ha <= 0:
            return (f"Son {n} lotes: decime cuánto fue por ha, si fue igual en todos. Si no, respondé Cancelar y cargá cada "
                    "lote por separado.")
        partes = []
        for i in datos["insumos"]:
            if i.get("cantidad") is not None:
                unidad = i.get("unidad") or i.get("unidad_producto") or (i.get("nuevo") or {}).get("unidad")
                partes.append(f"{fmt_numero(i['cantidad'])} {_UNIDAD.get(unidad, unidad or '')} de {_nombre_insumo(i)} "
                              f"({fmt_numero(self._por_ha(i['cantidad'], ha), 4)} por ha)")
        if costo.get("por") == "total":
            moneda = costo.get("moneda") or "USD"
            partes.append(f"{fmt_plata(costo['importe'], moneda)} de costo "
                          f"({fmt_plata(self._por_ha(costo['importe'], ha), moneda)} por ha)")
        return f"Son {n} lotes, {fmt_numero(ha)} ha en total. ¿Reparto parejo {' y '.join(partes)}? Respondé Sí o No."

    @staticmethod
    def la_corregida(separadas: list[dict], registro_id: str) -> int:
        """Cuál de las cargas por lote corrige a la ya cargada: la de su lote, si sigue; las otras son nuevas, con el valor
        actual. Si pasó a otros lotes, la primera, y todas llevan el precio por ha que se había dicho."""
        k = next((n for n, d in enumerate(separadas) if d["lote_id"] == d.get("corrige_lote")), None)
        for n, d in enumerate(separadas):
            if k is None:
                d.update({"a_otros_lotes": True} if n == 0 else {"precio_de": registro_id})
            if n != (k or 0):
                d.update(orden_id=None, orden=None, de_orden=None)       # la orden es de una sola
        return k or 0

    def separar(self, datos: dict) -> list[dict] | None:
        """Una carga por lote, cuando la labor es de varios y no le falta nada en común. None si es de uno solo."""
        lotes = datos.get("lotes")
        if not lotes:
            return None
        varios, dichas = uuid4().hex[:8], datos.get("ha")
        if dichas and Decimal(dichas) == self._ha_de(lotes):       # «lote 4 y 5, 223 ha»: enteros
            dichas, enteros = None, True
        else:
            enteros = not dichas and (not datos.get("resiembra") or self._enteros(datos))
        return [{**copy.deepcopy(datos), "insumos": [self._parte(i, n) for i in datos["insumos"]], "lote_id": o["id"], "lote_nombre": o["nombre"], "lote_ha": o["ha"], "lotes": None,
                 "opciones_lote": None, "todo_el_campo": False, "ha": None, "ha_dichas": dichas, "todo_el_lote": enteros,
                 "varios": varios} for n, o in enumerate(lotes)]

    @staticmethod
    def _parte(insumo: dict, n: int) -> dict:
        """El insumo como va en el lote n: con su parte, si se repartió un total en bolsas."""
        suyo = copy.deepcopy(insumo)
        partes = suyo.pop("partes", None)
        if partes and suyo.get("cantidad") is not None:
            suyo.update(cantidad=partes[n], repartido=True)
            suyo.pop("sin_aclarar", None)
        return suyo

    @staticmethod
    def con_reparto_viejo(datos: dict, preguntas: list[str]) -> bool:
        """Un borrador de antes del 26/12/2026 con un total en bolsas ya pasado a dosis redondeada: descontaría de más, y
        el total que se dijo no está. `preguntas`: las de reparto que se hicieron en ese mensaje. Hacen falta porque corregir
        nombrando el lote borraba `reparto` y dejaba la dosis."""
        if datos.get("reparto_entero") or datos.get("reparto") is False:
            return False
        en_bolsas = [i for i in datos["insumos"] if i.get("dosis_ha") is not None
                     and "bolsa" in (i.get("unidad_producto"), (i.get("nuevo") or {}).get("unidad"))]
        if datos.get("reparto") or datos.get("varios") or datos.get("lotes"):
            return bool(en_bolsas and (datos.get("reparto") or preguntas))
        # Quedó en un solo lote: solo si se preguntó por ese producto (puede ser otra labor del mismo mensaje).
        return any(f" de {_nombre_insumo(i)} (" in p for i in en_bolsas for p in preguntas)

    def repartir_de_nuevo(self, conn, cargas: list[dict]) -> bool:
        """Los datos de las cargas de una misma labor en varios lotes, ya completas. Si las ha no son las del reparto (se
        contestaron o se corrigieron después), reparte otra vez lo que suman sus partes. Si ya no hay una bolsa para cada
        lote, se pregunta cuánto fue en cada uno. Devuelve si cambió algo."""
        grupos: dict[tuple, list[tuple[dict, dict]]] = {}
        for datos in cargas:
            for i in datos["insumos"]:
                if i.get("repartido"):
                    cual = i.get("producto_id") or i.get("catalogo_id") or _nombre_insumo(i)
                    grupos.setdefault((cual, i.get("unidad")), []).append((i, datos))
        cambio = False
        for grupo in grupos.values():
            por_bolsa = self._por_bolsa(conn, grupo[0][0])
            total = sum(Decimal(i["cantidad"]) for i, _ in grupo)
            if por_bolsa is None:                # no debería pasar: la base dice qué falta
                continue
            partes = repartir_bolsas(total, por_bolsa, [Decimal(datos["ha"]) for _, datos in grupo])
            if partes is None:
                for i, datos in grupo:
                    i.update(cantidad=None, no_alcanza=f"No alcanza para los {len(grupo)} lotes con esas ha: las bolsas van "
                                                       f"enteras. En {datos['lote_nombre']}:")
                    i.pop("repartido")
                cambio = True
                continue
            for (i, _), parte in zip(grupo, partes, strict=True):
                if Decimal(i["cantidad"]) != parte:
                    i["cantidad"], cambio = format(parte, "f"), True
        return cambio

    def _copiar_de_otra(self, conn, datos: dict) -> Revision | None:
        """«Misma dosis que el lote 5», «la misma carga que la anterior»: los productos y las dosis de la última labor de
        ese tipo en ese lote (o la última que cargó la persona), copiados por el sistema."""
        dicho = datos.get("igual_que")
        if not dicho:
            return None
        lote_id = None
        if not _ANTERIOR.search(normalizar(dicho)):
            lotes = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
            aca = datos.get("lote_id") or datos["lotes"][0]["id"]
            hallados = self._buscar_lote(lotes, dicho, None)
            if len(hallados) > 1:                # «el lote 5» en dos campos: el del campo donde se trabajó
                hallados = self._buscar_lote(lotes, dicho, next(c for l, c in lotes if str(l.id) == aca))
            hallados = hallados or self._lotes_del_campo(lotes, dicho, None)
            if len(hallados) != 1:
                return Revision(falta="igual_que", error=f"No sé cuál es «{dicho}» para copiar lo que se usó.")
            lote_id = hallados[0].id
        tipo = datos.get("tipo")
        filtro, orden = ("l.lote_id = %(lote)s", "l.fecha desc, l.creado_en desc") if lote_id \
            else ("l.creado_por = app.usuario_id()", "l.creado_en desc")
        fila = conn.execute(
            "select l.id from labor l join tipo_labor t on t.id = l.tipo_labor_id "
            f"where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null and {filtro} "
            "and (%(tipo)s::text is null or t.codigo = %(tipo)s "
            "or (%(tipo)s = 'pulverizacion' and t.codigo like 'pulverizacion%%')) "
            f"order by {orden}, l.id limit 1", {"lote": lote_id, "tipo": tipo}).fetchone()
        otra = op.obtener_labor(conn, fila[0]) if fila else None
        if otra is None or not otra.insumos:
            return Revision(falta="igual_que", error="No encontré una labor así con productos para copiar.")
        copiados = [_insumo_cargado(i.producto_id, i.producto, i.dosis_ha, i.unidad, i.unidad_producto)
                    for i in otra.insumos]
        _encima(copiados, datos["insumos"])
        datos["insumos"] = copiados
        if tipo is None:
            pulverizacion = otra.tipo_labor.startswith("pulverizacion_")
            datos.update(tipo="pulverizacion" if pulverizacion else otra.tipo_labor, resiembra=otra.resiembra,
                         descripcion=datos.get("descripcion") or otra.descripcion)
            if pulverizacion:
                datos["equipo"] = datos.get("equipo") or otra.tipo_labor.removeprefix("pulverizacion_")
        if datos["tipo"] == "siembra" and not datos.get("cultivo_dicho") and otra.cultivo_id:
            datos.update(cultivo_dicho=otra.cultivo, cultivo_id=str(otra.cultivo_id), cultivo_nombre=otra.cultivo)
        datos["igual_que"] = None
        datos["copiado_de"] = f"{otra.tipo_labor_nombre} en {otra.lote} ({otra.campo}), del {formatear_fecha(otra.fecha)}"
        return None

    @staticmethod
    def _lote_dicho_como_campo(lotes, campos: list[str], campo_dicho: str | None) -> list:
        """«El campo de Montes» cuando no hay ningún campo así pero sí un lote Monte: en el campo se dice de las dos
        formas. Si hay un campo con ese nombre, manda el campo y se pregunta el lote."""
        c = _norm_campo(campo_dicho or "")
        if not c or any(_singular(c) in _singular(_norm_campo(campo)) for campo in campos):
            return []
        return Labor._buscar_lote(lotes, c, None)

    @staticmethod
    def _buscar_lote(lotes, dicho: str, campo_dicho: str | None) -> list:
        d = _norm_lote(dicho)
        if not d:
            return []
        if campo_dicho:
            c = _norm_campo(campo_dicho)
            llamados = _campos_llamados(list(dict.fromkeys(campo for _, campo in lotes)), campo_dicho)
            lotes = [(l, campo) for l, campo in lotes if c and (c in _norm_campo(campo) or campo in llamados)]
        exactos = [l for l, _ in lotes if _norm_lote(l.nombre) == d]
        if exactos:
            return exactos
        parecidos = [l for l, _ in lotes if f" {d} " in f" {_norm_lote(l.nombre)} "] \
            or [l for l, _ in lotes if f" {_singular(d)} " in f" {_singular(_norm_lote(l.nombre))} "]
        if parecidos or campo_dicho:
            return parecidos
        # «El lote de Sánchez 1»: el campo dicho junto con el lote.
        for c in {_norm_campo(campo) for _, campo in lotes}:
            if c and f" {c} " in f" {d} ":
                resto = _COLA.sub("", f" {d} ".replace(f" {c} ", " ").rstrip()).strip()
                if resto:
                    return Labor._buscar_lote(lotes, resto, c)
        return []

    @staticmethod
    def _nombre_lote(lote: str, campo: str, lotes) -> str:
        """Con el campo solo si hay más de un campo con lotes."""
        return f"{lote} ({campo})" if len({c for _, c in lotes}) > 1 else lote

    def _resolver_tipo(self, conn, datos: dict) -> Revision | None:
        if datos.get("tipo") is None:
            return Revision(falta="tipo")
        fila = conn.execute("select nombre from tipo_labor where codigo = %s", (self._codigo(datos),)).fetchone()
        datos["tipo_nombre"] = "Resiembra" if datos.get("resiembra") else fila[0] if fila else None
        return None

    @staticmethod
    def _faltantes(datos: dict) -> Revision | None:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if datos.get("ha") is None and datos.get("ha_dichas"):
            return Revision(falta="ha", error=f"Dijiste {fmt_numero(datos['ha_dichas'])} ha y son varios lotes. En "
                                              f"{datos['lote_nombre']}:")
        una_parte = datos.get("resiembra") and not datos.get("todo_el_lote")       # suele ser de una parte: se pregunta
        if datos.get("ha") is None and datos.get("lote_ha") and not una_parte:
            # Sin ha dichas se asume todo el lote (las ha limpias de su ciclo): casi siempre es así. Si fue una parte,
            # se corrige ("fueron 30 ha"); la confirmación muestra las ha. Solo se pregunta si el lote no tiene ha.
            datos["ha"], datos["todo_el_lote"] = datos["lote_ha"], True
        if datos.get("ha") is None and not datos.get("lotes"):       # las de varios lotes van al separarlos
            return Revision(falta="ha")
        if datos["tipo"] == "otra" and not (datos.get("descripcion") or "").strip():
            return Revision(falta="descripcion")
        return None

    @staticmethod
    def _costo_sin_contratar(datos: dict) -> Revision | None:
        """RF-10: en las labores con precio por ha, el costo dicho del servicio vale solo si fue contratada (la carpida
        manual y "otra" lo aceptan siempre). Si no se dijo si fue contratada, se pregunta en vez de frenar la carga; si
        se dijo que no (equipo propio), el costo dicho no se usa: va el valor de referencia, y la confirmación lo dice
        (logs del 17/12/2026: «fue con dron, 10 dólares la ha» quedaba trabado en "Corregí el dato o cancelá")."""
        if not datos.get("costo") or datos["tipo"] in ("carpida", "otra") or datos.get("contratado"):
            return None
        if datos.get("corrige_id") and datos.get("contratado") is False:      # corrige el costo de una con máquina propia
            return None
        if datos.get("contratado") is None:
            return Revision(falta="contratado", error=COSTO_SIN_CONTRATAR)
        datos["costo_no_usado"], datos["costo"] = datos["costo"], None
        return None

    def _costo_de_temporales(self, conn, datos: dict) -> Revision | None:
        """Decisión del 17/12/2026: con temporales no se calcula nada. Sin costo dicho, la carpida va con el precio por
        ha de referencia (RN-29); si no hay (o es "otra", que no tiene), se pregunta el costo."""
        datos["temporales_por_referencia"] = False
        if datos.get("corrige_id"):              # conserva el costo que tenía
            return None
        if (not datos.get("temporales") or datos.get("costo") or datos.get("sin_costo")
                or datos["tipo"] not in ("carpida", "otra")):
            return None
        hay = datos["tipo"] == "carpida" and conn.execute(
            "select exists (select 1 from app.valor_referencia_vigente('servicio_labor', %s, "
            "(select id from tipo_labor where codigo = 'carpida')))", (date.fromisoformat(datos["fecha"]),)
        ).fetchone()[0]
        if hay:
            datos["temporales_por_referencia"] = True
            return None
        return Revision(falta="costo", error="No calculo el costo con los temporales.")

    @staticmethod
    def _unir_variedades(conn, datos: dict) -> None:
        """«Sembré 60 y 62» es una sola semilla, la 60i62 (audios del 21/12/2026)."""
        if datos["tipo"] == "siembra":
            unir_partidas(conn, datos["insumos"])

    def _resolver_insumos(self, conn, datos: dict) -> Revision | None:
        for n, insumo in enumerate(datos["insumos"]):
            if insumo["producto_dicho"] == SEMILLA and not insumo.get("nombre"):
                if not datos.get("cultivo_dicho"):
                    return Revision(falta="cultivo")
                insumo["producto_dicho"] = f"semilla de {datos['cultivo_dicho'].lower()}"
            if prod_bot.resolver(conn, insumo, self._nuevo):     # RB-19, RB-26, RB-28
                concentraciones.buscar_los_que_siguen(conn, datos["insumos"], n, self._nuevo)
                return Revision(falta=prod_bot.campo_eleccion(f"insumo.{n}", insumo))
            propia = insumo.get("unidad_producto")
            if propia and not prod_bot.unidad_compatible(insumo.get("unidad"), propia):
                # «2,5 litros de Roundup» y el Roundup va en kilos: se pregunta en su unidad, sin bloquear la carga.
                insumo["dicho_antes"] = {k: insumo.get(k) for k in ("dosis_ha", "cantidad", "unidad")}
                insumo.update(dosis_ha=None, cantidad=None, unidad=None, **({"por_tachada": None} if insumo.get("por_tachada") else {}))
                # Con otra concentración puede ir en otra unidad (el Glufosinato 80%, en kilos).
                otro = (" Si es otro, decime la concentración."
                        if prod_bot.concentracion_dicha(insumo["nombre"]) and self.aclara_dosis
                        and not prod_bot.concentracion_dicha(insumo["producto_dicho"]) else "")
                return Revision(falta=f"insumo.{n}.dosis",
                                error=f"{insumo['nombre']} se carga en {prod_bot.EN_UNIDAD.get(propia, propia)}.{otro}")
            if not self._tiene_cantidad(insumo):
                return Revision(falta=f"insumo.{n}.dosis", error=insumo.get("no_alcanza"))
            if self._hay_que_aclarar(insumo):
                return Revision(falta=f"insumo.{n}.forma")
        return None

    @staticmethod
    def _tiene_cantidad(insumo: dict) -> bool:
        """En una labor, lo dicho por tachada no alcanza: no se sabe cuántas fueron."""
        return insumo.get("dosis_ha") is not None or insumo.get("cantidad") is not None

    @staticmethod
    def _hay_que_aclarar(insumo: dict) -> bool:
        return _hay_que_aclarar(insumo)

    @staticmethod
    def _repetidos(datos: dict) -> Revision | None:
        """El mismo producto dos veces: se pregunta. Con varios lotes puede ser uno para cada uno: lo frena `_repartir`."""
        return Revision(falta="repetido") if not datos.get("lotes") and repetidos.par(datos["insumos"]) else None

    @staticmethod
    def _contesta_repetido(n: dict, extraido: dict, texto: str) -> dict:
        """La respuesta sobre un producto repetido, con lo que leyó el modelo. Devuelve lo extraído sin lo de ese producto,
        que ya está resuelto: si pide sacar uno, no se van los dos."""
        insumos, quitar = extraido.get("insumos") or [], extraido.get("insumos_quitar") or []
        repetido = [n["insumos"][k] for k in repetidos.par(n["insumos"])]
        suyos = [e for e in insumos if not e.get("producto") or _los_dichos(repetido, e["producto"])]
        sacar = [d for d in quitar if _los_dichos(repetido, d)]
        n["insumos"] = repetidos.con_lo_leido(
            n["insumos"], texto, [i for i in map(_insumo, suyos) if _con_cantidad(i)], sacar) or n["insumos"]
        return {**extraido, "insumos": [e for e in insumos if e not in suyos],
                "insumos_quitar": [d for d in quitar if d not in sacar]}

    def _resolver_cultivo(self, conn, datos: dict) -> Revision | None:
        if datos["tipo"] != "siembra" or datos.get("cultivo_id"):
            return None
        cultivos = listar_cultivos(conn)
        if datos.get("cultivo_dicho"):
            d = normalizar(datos["cultivo_dicho"])
            cultivo = next((c for c in cultivos if normalizar(c.nombre) == d), None)
            if cultivo is None:
                return Revision(falta="cultivo", error=f"No conozco el cultivo «{datos['cultivo_dicho']}».")
        else:
            # Si no se dijo, sale de la semilla, si hay una sola (RB-08: no se pregunta lo que ya se sabe).
            de_semillas = {i["cultivo_id"] for i in datos["insumos"] if i.get("cultivo_id")}
            if len(de_semillas) != 1:
                return Revision(falta="cultivo")
            unico = de_semillas.pop()
            cultivo = next((c for c in cultivos if str(c.id) == unico), None)
            if cultivo is None:
                return Revision(falta="cultivo")
        datos["cultivo_id"], datos["cultivo_nombre"] = str(cultivo.id), cultivo.nombre
        return None

    @staticmethod
    def _nuevo(insumo: dict) -> dict:
        """RB-28: el producto nuevo con lo que se deduce de lo dicho; lo que falte se pregunta."""
        categoria = insumo.get("categoria")
        return {"nombre": prod_bot.nombre_nuevo(insumo), "categoria": categoria,
                "unidad": _unidad_nuevo(categoria, insumo.get("unidad")), "kg_por_bolsa": insumo.get("kg_por_bolsa"),
                "kg_tipico": False}

    def _resolver_nuevos(self, conn, datos: dict) -> Revision | None:
        """Lo que hace falta para crear cada producto nuevo: categoría, unidad y, en semillas, cultivo y kg por bolsa.
        Las semillas van en una siembra de su cultivo (RN-36): toman el de la siembra. El kg por bolsa, si no se
        dice, es el peso típico del cultivo en el catálogo, sin preguntar (decisión del 6/12/2026)."""
        for n, insumo in enumerate(datos["insumos"]):
            nuevo = insumo.get("nuevo")
            if nuevo is None:
                continue
            if nuevo.get("categoria") is None:
                return Revision(falta=f"insumo.{n}.categoria")
            if nuevo.get("unidad") is None:
                return Revision(falta=f"insumo.{n}.unidad")
            if nuevo["categoria"] != "semilla":
                continue
            if datos["tipo"] != "siembra":
                return Revision(falta="bloqueo", error=f"La semilla {nuevo['nombre']} solo se usa en una siembra.")
            nuevo["cultivo_id"] = datos["cultivo_id"]
            if nuevo.get("kg_por_bolsa") is None:
                # El peso más común entre las semillas de ese cultivo en el catálogo.
                fila = conn.execute(
                    "select kg_por_bolsa from catalogo_producto where activo and categoria = 'semilla' "
                    "and cultivo_id = %s and kg_por_bolsa is not null "
                    "group by kg_por_bolsa order by count(*) desc, kg_por_bolsa limit 1",
                    (datos["cultivo_id"],)).fetchone()
                if fila is None:             # falta el dato en el catálogo (lo carga el administrador)
                    return Revision(falta="bloqueo", error=f"El catálogo no tiene el peso típico de la bolsa de "
                                                           f"{datos['cultivo_nombre']}.")
                nuevo["kg_por_bolsa"], nuevo["kg_tipico"] = format(fila[0], "f"), True
        return None

    @staticmethod
    def _recien_creado(conn, nuevo: dict) -> UUID | None:
        """El mismo producto nuevo en otra carga que se confirmó junto con esta (varios lotes): se crea una sola vez.
        now() es la hora de la transacción: solo encuentra lo creado en esta."""
        fila = conn.execute(
            "select id from producto where establecimiento_id = app.establecimiento_id() "
            "and app.normalizar(nombre) = app.normalizar(%s) and categoria = %s and unidad = %s "
            "and cultivo_id is not distinct from %s and creado_en = now()",
            (nuevo["nombre"], nuevo["categoria"], nuevo["unidad"], _uuid(nuevo.get("cultivo_id")))).fetchone()
        return fila[0] if fila else None

    @staticmethod
    def _crear_nuevos(conn, datos: dict) -> dict[int, UUID]:
        """Crea los productos nuevos, sin precio: quedan pendientes para el dueño (RN-30, RB-19). Devuelve sus ids
        por número de insumo. Va en la misma transacción que la labor (RB-28)."""
        ids = {}
        for n, insumo in enumerate(datos["insumos"]):
            nuevo = insumo.get("nuevo")
            if nuevo is None:
                continue
            ids[n] = Labor._recien_creado(conn, nuevo)
            if ids[n]:
                continue
            try:
                ids[n] = crear_producto(conn, nombre=nuevo["nombre"], categoria=nuevo["categoria"],
                                        unidad=nuevo["unidad"], cultivo_id=_uuid(nuevo.get("cultivo_id")),
                                        kg_por_bolsa=nuevo.get("kg_por_bolsa"))
            except ErrorValidacion as e:
                raise ErrorValidacion(f"{nuevo['nombre']}: {e}", "bloqueo") from None
        return ids

    # Preparar y ejecutar -----------------------------------------------------------------------------------------

    @staticmethod
    def _codigo(datos: dict) -> str:
        """RN-11: toda pulverización tiene equipo; mosquito, salvo que se diga dron o avión."""
        return f"pulverizacion_{datos.get('equipo') or 'mosquito'}" if datos["tipo"] == "pulverizacion" \
            else datos["tipo"]

    def _preparar(self, datos: dict, hoy: date, nuevos: dict[int, UUID]) -> op.DatosLabor:
        """`nuevos`: los ids de los productos recién creados, por número de insumo."""
        insumos = []
        for n, i in enumerate(datos["insumos"]):
            unidad = i.get("unidad") or i.get("unidad_producto") or (i.get("nuevo") or {}).get("unidad")
            dosis, cantidad = i.get("dosis_ha"), i.get("cantidad")
            if datos.get("lotes") and i.get("partes"):       # se prueba con el primero: con lo suyo
                cantidad = i["partes"][0]
            if unidad in _CONVERSION:            # 800 cc son 0,8 l; 500 g son 0,5 kg
                unidad, factor = _CONVERSION[unidad]
                dosis = None if dosis is None else format(Decimal(dosis) * factor, "f")
                cantidad = None if cantidad is None else format(Decimal(cantidad) * factor, "f")
            producto = nuevos.get(n) or _uuid(i.get("producto_id"))
            insumos.append(op.preparar_insumo(n, producto, None if producto else _uuid(i.get("catalogo_id")), unidad,
                                              dosis, cantidad))
        costo = datos.get("costo") or {}
        primero = (datos.get("lotes") or [None])[0]          # de varios lotes, se prueba con el primero
        return op.preparar_labor(
            hoy=hoy, lote_id=_uuid(primero["id"] if primero else datos.get("lote_id")), tipo_labor=self._codigo(datos),
            fecha=date.fromisoformat(datos["fecha"]), ha=primero["ha"] if primero else datos.get("ha"),
            contratado=bool(datos.get("contratado")),
            cultivo_id=_uuid(datos.get("cultivo_id")) if datos["tipo"] == "siembra" else None,
            descripcion=datos.get("descripcion"), moneda=costo.get("moneda") or "USD",
            precio_ha_declarado=costo.get("importe") if costo.get("por") == "ha" else None,
            costo_declarado=costo.get("importe") if costo.get("por") == "total" else None,
            insumos=insumos,
            distancia_surcos_cm=datos.get("distancia_surcos_cm") if datos["tipo"] == "siembra" else None,
            resiembra=bool(datos.get("resiembra")) and datos["tipo"] == "siembra", notas=_notas(datos),
            orden_id=_uuid(datos.get("orden_id")))

    @staticmethod
    def _cerrar_si_hace_falta(conn, datos: dict, hoy: date) -> str | None:
        """RN-02: la siembra con otro cultivo abierto, después del "terminé de cosechar": se cierra el lote en la
        fecha de la siembra. Devuelve el nombre del ciclo cerrado, o None si no hubo que cerrar."""
        if datos["tipo"] != "siembra" or not datos.get("cerrar_lote"):
            return None
        lote = obtener_lote(conn, UUID(datos["lote_id"]))
        ciclo = lote.ciclo
        if ciclo is None or ciclo.estado != "abierto" or str(ciclo.cultivo_id) == datos.get("cultivo_id"):
            return None
        op.cerrar_lote(conn, lote.id, date.fromisoformat(datos["fecha"]), hoy)
        return ciclo.nombre

    def _revision_del_error(self, datos: dict, e: ErrorValidacion) -> Revision:
        """La regla que rechazó la carga, como pregunta (RB-08)."""
        error = str(e)
        if e.codigo == "otro_ciclo_abierto" and datos["tipo"] == "siembra":
            if datos.get("cerrar_lote") is None:
                return Revision(falta="cerrar_lote", error=error)
            return Revision(falta="bloqueo", error=error)
        if e.codigo == "ciclo_cerrado":
            return Revision(falta="fecha", error=error)                 # RB-23, HU-20
        campo = e.campo or ""
        if campo in ("fecha", "ha", "descripcion"):
            return Revision(falta=campo, error=error)
        if campo == "distancia_surcos_cm":
            return Revision(falta="distancia_surcos", error=error)
        if campo == "cultivo_id":
            datos.update(cultivo_id=None, cultivo_nombre=None)
            return Revision(falta="cultivo", error=error)
        m = re.fullmatch(r"insumos\.(\d+)\.(dosis_ha|cantidad|unidad)", campo)
        if m:
            return Revision(falta=f"insumo.{m.group(1)}.dosis", error=error)
        if campo.startswith("costo_real"):
            return Revision(falta="costo", error=error)
        return Revision(falta="bloqueo", error=error)

    # Confirmación ------------------------------------------------------------------------------------------------

    @staticmethod
    def _dicho(datos: dict) -> list[str]:
        """Lo que dijo la persona sobre cómo se hizo. Los importes dichos se repiten también al encargado sin
        costos: son su dato y así puede corregir uno mal entendido (decisión del 6/12/2026)."""
        lineas = []
        costo = datos.get("costo")
        dicho = (f": {fmt_plata(costo['importe'], costo.get('moneda') or 'USD')}"
                 f"{' por ha' if costo['por'] == 'ha' else ' en total'}") if costo else ""
        servicio = op.servicio(datos.get("tipo"), bool(datos.get("contratado")))
        if servicio:
            lineas.append(f"{servicio}{dicho}.")
        elif costo:
            lineas.append(f"Costo{dicho}.")
        no_usado = datos.get("costo_no_usado")
        if no_usado and not costo:
            lineas.append(f"Con equipo propio no uso el costo que dijiste "
                          f"({fmt_plata(no_usado['importe'], no_usado.get('moneda') or 'USD')}"
                          f"{' por ha' if no_usado['por'] == 'ha' else ' en total'}): va el valor de referencia.")
        if datos.get("temporales_por_referencia") and not costo:
            lineas.append("Temporales: no calculo con eso; va el precio por ha de referencia de la carpida. Si sabés "
                          "cuánto costó, decímelo.")
        if datos.get("copiado_de") and datos["insumos"]:
            lineas.append(f"Copié los productos y las dosis de: {datos['copiado_de']}.")
        if datos.get("tipo") != "siembra" and datos.get("distancia_surcos_cm"):
            lineas.append("La distancia entre surcos va solo en la siembra: no la anoto.")
        if datos.get("tipo") == "otra" and datos.get("descripcion"):
            lineas.append(f"Qué se hizo: {datos['descripcion']}.")
        return lineas

    @staticmethod
    def _renglon_notas(datos: dict) -> list[str]:
        """Las notas de la siembra, al final, justo antes de la pregunta: importan menos que los productos (21/12/2026)."""
        if datos.get("tipo") != "siembra":
            return []
        surcos = datos.get("distancia_surcos_cm")
        notas = [f"a {fmt_numero(surcos, 1)} cm entre surcos"] if surcos else []
        notas += [_notas(datos)] if _notas(datos) else []
        return [f"Notas: {', '.join(notas)}."] if notas else []

    def confirmacion_varios(self, cargas: list[tuple[int, dict, Revision]]) -> str | None:
        """La misma labor en varios lotes, en un solo bloque: lo común una vez y un renglón por lote, con el número de la
        carga. None si alguna ya no es igual a las otras (se corrigió): entonces va cada una completa."""
        def comun(d: dict, r: Revision) -> tuple:
            return (d["tipo_nombre"], d.get("cultivo_nombre"), d["fecha"], self._dicho(d) + self._renglon_notas(d), r.avisos,
                    r.hecho.ciclo, r.hecho.ciclo_estado, [x for x in r.detalle if x.startswith("Antes cierro")],
                    [(i.producto, None if dicho.get("repartido") else i.dosis_ha, i.unidad)
                     for i, dicho in zip(r.hecho.insumos, d["insumos"], strict=True)])
        _, datos, revision = cargas[0]
        if any(comun(d, r) != comun(datos, revision) for _, d, r in cargas):
            return None
        labores = [r.hecho for _, _, r in cargas]
        ha = sum(l.ha for l in labores)
        que = datos["tipo_nombre"] + (f" de {datos['cultivo_nombre']}" if datos["tipo"] == "siembra" else "")
        lineas = [f"Labor: {que} en {len(cargas)} lotes, {fmt_numero(ha)} ha en total, el "
                  f"{formatear_fecha(date.fromisoformat(datos['fecha']))}."]
        con_costo = all(l.costos is not None and not l.costos.costo_incompleto for l in labores)
        for (k, d, _), l in zip(cargas, labores, strict=True):
            costo = f", US$ {fmt_numero(l.costos.costo_total_usd)}" if con_costo else ""
            lineas.append(f"{k}. {d['lote_nombre']}: {fmt_numero(l.ha)} ha{costo}.")
        lineas += nota_fecha(datos) + self._dicho(datos)
        # Los productos, por ha: valen para todos los lotes. De un total repartido, la dosis de todos juntos.
        for n, (i, dicho) in enumerate(zip(revision.hecho.insumos, datos["insumos"], strict=True)):
            if dicho.get("repartido"):
                juntas = sum(self._cantidad_dicha(d["insumos"][n]) for _, d, _ in cargas) / ha
                lineas.append(self._renglon_insumo(i, dicho, datos, revision.hecho.costos is not None, juntas))
            else:
                lineas.append(revision.detalle[n])
        lineas += [x for x in revision.detalle if x.startswith(("Antes cierro", "Ciclo:"))]
        if con_costo:
            total = sum(l.costos.costo_total_usd for l in labores)
            lineas.append(f"Costo: US$ {fmt_numero(total)} en total (US$ {fmt_numero(total / ha)} por ha).")
        return "\n".join(lineas + revision.avisos + self._renglon_notas(datos))

    @staticmethod
    def _cantidad_dicha(insumo: dict) -> Decimal:
        """El total de un insumo en la unidad en que se carga (los gramos, en kilos)."""
        return Decimal(insumo["cantidad"]) * _CONVERSION.get(insumo.get("unidad"), (None, Decimal(1)))[1]

    @staticmethod
    def _renglon_insumo(i: op.InsumoCargado, dicho: dict, datos: dict, costos: bool, dosis_ha: Decimal) -> str:
        linea = (f"- {prod_bot.con_equivalencia(dicho, i.producto)}: {fmt_numero(dosis_ha, 4)} "
                 f"{_UNIDAD.get(i.unidad, i.unidad)}/ha.")
        nuevo = dicho.get("nuevo")
        if nuevo:
            tipico = f", el peso típico de {datos['cultivo_nombre']}" if nuevo.get("kg_tipico") else ""
            como = (f"semilla de {datos['cultivo_nombre']}, en bolsas de {fmt_numero(nuevo['kg_por_bolsa'])} "
                    f"kg{tipico}" if nuevo["categoria"] == "semilla"
                    else f"{nuevo['categoria']}, en {'litros' if nuevo['unidad'] == 'l' else 'kilos'}")
            linea += f" Producto nuevo: {como}, sin precio (queda pendiente para el dueño)."
        elif dicho.get("catalogo_id") and not dicho.get("producto_id"):
            precio = (f" a US$ {fmt_numero(dicho['precio_usd'])} por {_POR.get(i.unidad_producto)}"
                      if costos and dicho.get("precio_usd") is not None else "")
            linea += f" Lo agrego del catálogo{precio}."
        elif dicho.get("por_stock"):                 # RB-26: había varios y se eligió sin preguntar
            linea += " Es el que tiene stock."
        return linea

    @staticmethod
    def _detalle(labor: op.Labor, cerrado: str | None, datos: dict, costos: bool) -> list[str]:
        """Cómo queda, según la base: insumos con su dosis por ha (el total se guarda, pero no se
        muestra: pedido del 21/12/2026) y cómo queda guardado un producto que se
        agrega (RB-19, RB-28), ciclo y, para quien ve costos, el costo."""
        # En el mismo orden en que se cargan.
        lineas = [Labor._renglon_insumo(i, dicho, datos, costos, i.dosis_ha)
                  for i, dicho in zip(labor.insumos, datos["insumos"], strict=True)]
        if cerrado:
            lineas.append(f"Antes cierro el ciclo de {cerrado}, el "
                          f"{formatear_fecha(date.fromisoformat(datos['fecha']))}.")
        if labor.ciclo_estado != "en_preparacion":
            lineas.append(f"Ciclo: {labor.ciclo}.")
        elif labor.ciclo in ("en preparación", "sin cultivo"):
            lineas.append("Ciclo: en preparación, sin cultivo.")
        else:
            lineas.append(f"Ciclo: {labor.ciclo}, en preparación.")
        if labor.costos is not None and not labor.costos.costo_incompleto:     # RB-18, HU-01, HU-08
            lineas.append(f"Costo: US$ {fmt_numero(labor.costos.costo_total_usd)} "
                          f"(US$ {fmt_numero(labor.costos.costo_total_ha_usd)} por ha){Labor._origen(labor, datos)}.")
        return lineas

    @staticmethod
    def _origen(labor: op.Labor, datos: dict) -> str:
        """De dónde sale el costo (logs del 15/12: "¿de dónde sacás ese costo?"): el servicio, de lo que dijo la
        persona o del valor de referencia; los insumos, del precio de cada producto."""
        c = labor.costos
        partes = []
        if c.costo_servicio_usd:
            fuente = "lo que dijiste" if labor.costo_real else "valor de referencia"
            partes.append(f"servicio US$ {fmt_numero(c.costo_servicio_usd)} ({fuente})")
        if c.costo_insumos_usd:
            partes.append(f"insumos US$ {fmt_numero(c.costo_insumos_usd)}")
        return ": " + " + ".join(partes) if partes else ""
