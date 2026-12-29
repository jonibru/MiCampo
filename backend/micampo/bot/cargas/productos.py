"""Productos nombrados en una carga del bot (labores y compras): buscarlos, elegir de una lista y crear uno nuevo.

RB-19: si no está en el establecimiento, se busca en el catálogo y se agrega al cargar. RB-26: si coincide con varios,
va la lista numerada con el nombre visible y el precio (sin precio para quien no ve costos, RB-18), y se responde
con el número; en una labor o una orden, si solo cambian en la concentración y uno solo tiene stock, va ese sin preguntar
(decisión del 29/12/2026). RB-28: si no está en ningún lado, se crea en la misma carga; si hay parecidos pero ninguno exacto,
la lista suma "Ninguno, crearlo nuevo". Si la búsqueda no encuentra nada pero hay uno con las mismas consonantes
(«randap», Roundup), se pregunta si es ese antes de crear uno nuevo; nunca se elige solo. La categoría y la unidad
del nuevo salen de lo dicho o se preguntan.

Cada producto del borrador es un dict con "producto_dicho" y, una vez resuelto, "producto_id" o "catalogo_id" (con
"nombre", "unidad_producto", "cultivo_id", "precio_usd") o "nuevo" ({"nombre", "categoria", "unidad", ...}).
Mientras se elige: "opciones" y "ofrecer_nuevo" (y "por_consonantes", si salieron de esa comparación: cada opción
trae la "marca" que coincidió).

En una compra ("en_compra" en el ítem y en "nuevo") se busca entre todo lo que se compra y hay más categorías:
silobolsas, repuestos y otros, que pueden ir por unidad o metro (pedido del 26/12/2026). En una labor o una orden, no
(RN-36). En esas tres el nombre lo pone la persona: solo se elige solo lo que es igual salvo mayúsculas, tildes o plural;
si se parece y puede ser otra cosa (otra medida, otro modelo, otro vehículo, otra categoría), se pregunta.
"""
import re
from decimal import Decimal

from micampo.bot.cargas.comun import (a_texto, elegido, elegido_por_nombre, fmt_numero, lo_que_distingue, si_o_no,
                                      tiene_todo, variedad_unida)
from micampo.bot.textos import normalizar
from micampo.operaciones.productos import (RESULTADOS, SE_SUMAN, buscar_por_consonantes, buscar_productos,
                                           los_que_son, propios_que_son)

# Las de una labor o una orden: ni silobolsas ni repuestos, que no son insumos (RN-36).
CATEGORIAS_NUEVO = ("herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "semilla", "otro")
CATEGORIAS_COMPRA = (*CATEGORIAS_NUEVO[:-1], "silobolsa", "repuesto", "otro")
# Cómo se muestran en la lista de una compra, y cómo se las puede contestar además del número.
_ETIQUETAS = {"silobolsa": "Silobolsas", "repuesto": "Repuestos", "otro": "Otros"}
_DICHAS = {"silobolsa": ("silobolsas", "silo bolsa", "silo bolsas"), "repuesto": ("repuestos",), "otro": ("otros",)}
UNIDADES_NUEVO = (("l", "Litros"), ("kg", "Kilos"))
_UNIDADES_OTRO = (*UNIDADES_NUEVO, ("unidad", "Unidades"), ("m", "Metros"))   # «otro» en una compra: arena, caño
NINGUNO = "Ninguno, crearlo nuevo"
ES_ESE = "Sí, es ese"
UNIDAD_TEXTO = {"l": "l", "kg": "kg", "bolsa": "bolsas", "unidad": "unidades", "m": "m", "semilla": "semillas"}
POR = {"l": "litro", "kg": "kilo", "bolsa": "bolsa", "unidad": "unidad", "m": "metro"}
_UNIDAD_DICHA = {"l": "l", "cc": "l", "kg": "kg", "g": "kg", "t": "kg"}
CONVERSION = {"cc": ("l", Decimal("0.001")), "g": ("kg", Decimal("0.001"))}


def nombre_de(item: dict) -> str:
    """El nombre visible del producto; si es nuevo, el que va a tener; si todavía no se sabe cuál es, lo que se dijo."""
    return item.get("nombre") or (item.get("nuevo") or {}).get("nombre") or item.get("producto_dicho")


def fmt_cantidad(cuanto, unidad: str | None, *, por_ha: bool) -> str:
    """«2 l/ha», «100 l en total»."""
    return f"{fmt_numero(cuanto, 4)} {UNIDAD_TEXTO.get(unidad, unidad or '')}".strip() + ("/ha" if por_ha else " en total")


def unidad_dicha(item: dict) -> str | None:
    """La unidad dicha con la cantidad o, si no, con el precio («200 a 5 el litro»)."""
    return item.get("unidad") or item.get("precio_unidad")


def unidad_nuevo(categoria: str | None, unidad_dicha: str | None) -> str | None:
    """RB-28: la unidad del producto nuevo sale de lo dicho (litros o cc, kilos, gramos o toneladas); la semilla,
    en bolsas; las silobolsas y los repuestos, por unidad. «Otro» también admite unidades y metros."""
    if categoria == "semilla":
        return "bolsa"
    if categoria in ("silobolsa", "repuesto"):
        return "unidad"
    if unidad_dicha in ("unidad", "m"):
        return unidad_dicha if categoria in (None, "otro") else None
    return _UNIDAD_DICHA.get(unidad_dicha)


def como_opcion(e) -> dict:
    """Un resultado de buscar_productos, para guardarlo en el borrador. Un repuesto va con su modelo (y rodado): puede
    haber dos «Filtro de aceite» de máquinas distintas."""
    nombre = f"{e.nombre} ({e.modelo}{', ' + e.rodado if e.rodado else ''})" if e.modelo else e.nombre
    return {"producto_id": str(e.producto_id) if e.producto_id else None,
            "catalogo_id": str(e.catalogo_id) if e.catalogo_id else None, "nombre": nombre,
            "unidad": e.unidad, "cultivo_id": str(e.cultivo_id) if e.cultivo_id else None,
            "precio_usd": a_texto(e.precio_usd) if e.precio_usd is not None else None, "categoria": e.categoria}


def como_opciones(encontrados: list) -> list[dict]:
    """Los encontrados como opciones de una lista. Los que se llaman igual llevan lo que los distingue: «Urea, fertilizante
    en kilos» y «Urea, otro en kilos»; «Kit (Hilux), filtro» y «Kit (Hilux), correa»."""
    opciones = [como_opcion(e) for e in encontrados]
    nombres = [normalizar(o["nombre"]) for o in opciones]
    for e, o, nombre in zip(encontrados, opciones, nombres, strict=True):
        if nombres.count(nombre) > 1 and e.categoria == "repuesto":
            o["aclaracion"] = "otro tipo" if e.tipo_repuesto == "otro" else e.tipo_repuesto
        elif nombres.count(nombre) > 1:
            o["aclaracion"] = _que_es(e)
    return opciones


def _que_es(e) -> str:
    return f"{e.categoria} {'por unidad' if e.unidad == 'unidad' else 'en ' + EN_UNIDAD[e.unidad]}"


def elegir_producto(item: dict, opcion: dict) -> None:
    item.update(producto_id=opcion["producto_id"], catalogo_id=opcion["catalogo_id"], nombre=opcion["nombre"],
                unidad_producto=opcion["unidad"], cultivo_id=opcion["cultivo_id"],
                precio_usd=opcion.get("precio_usd"), categoria_producto=opcion.get("categoria"), opciones=None,
                ofrecer_nuevo=False, por_consonantes=False, es_el_mismo=False, por_stock=False)


def nombre_opcion(o: dict) -> str:
    """El nombre visible; si salió por la marca que coincidió, con ella: «Roundup (Glifosato 79%)». Con la aclaración, si
    hay otro que se llama igual."""
    marca = o.get("marca")
    nombre = f"{marca} ({o['nombre']})" if marca and normalizar(marca) not in normalizar(o["nombre"]) else o["nombre"]
    return f"{nombre}, {o['aclaracion']}" if o.get("aclaracion") else nombre


def nombres_opciones(item: dict) -> list[str]:
    return [nombre_opcion(o) for o in item.get("opciones") or []]


def campo_eleccion(campo: str, item: dict) -> str:
    """El dato que se pregunta para elegir el producto. Con uno solo que suena igual, la pregunta es de sí o no."""
    return f"{campo}.parecido" if item.get("por_consonantes") and len(item["opciones"]) == 1 else campo


def texto_opcion(o: dict) -> str:
    """Nombre visible y precio (sin precio para quien no ve costos: ya viene sin él, RB-18)."""
    precio = f" (US$ {fmt_numero(o['precio_usd'])} por {POR.get(o['unidad'], o['unidad'])})" \
        if o.get("precio_usd") is not None else ""
    return nombre_opcion(o) + precio


_LIQUIDOS, _SOLIDOS = {"l", "cc"}, {"kg", "g", "t"}


def unidad_compatible(dicha: str | None, del_producto: str) -> bool:
    """Si la unidad dicha puede ser la del producto: «2,5 litros» no es un producto en kilos. Una semilla en bolsas
    se acepta en kilos (RN-13)."""
    if dicha in _LIQUIDOS:
        return del_producto == "l"
    if dicha in _SOLIDOS:
        return del_producto in ("kg", "bolsa")
    if dicha == "m":
        return del_producto == "m"
    return True


# Lo que se dice alrededor de la variedad («la semilla de soja variedad 60i62»): no distingue una semilla de otra.
_DE_SEMILLA = {"semilla", "semillas", "variedad", "variedades"}


def con_sus_alias(conn, encontrados: list) -> list[tuple]:
    """Cada producto encontrado con todos sus nombres: el visible y los alias."""
    propios = [e.producto_id for e in encontrados if e.producto_id]
    catalogo = [e.catalogo_id for e in encontrados if e.catalogo_id and not e.producto_id]
    alias = {i: a or [] for i, a in conn.execute(
        "select id, alias from producto where id = any(%s) union all "
        "select id, alias from catalogo_producto where id = any(%s)", (propios, catalogo)).fetchall()}
    return [(e, [e.nombre, *alias.get(e.producto_id or e.catalogo_id, []), *filter(None, (e.modelo, e.rodado))])
            for e in encontrados]


def lo_nombra(dicho: str, textos: list[str], cultivo: str | None = None) -> bool:
    """Si entre los nombres de un producto está todo lo dicho: «soja 60i62» y Soja DM 60i62. No cuentan «semilla»,
    «variedad» ni el cultivo de ese producto: «maíz 67i70» no es una soja."""
    return tiene_todo(lo_que_distingue(dicho) - _DE_SEMILLA - lo_que_distingue(cultivo or ""), textos)


def los_que_coinciden(conn, dicho: str, encontrados: list) -> list:
    """De los parecidos que encontró la búsqueda, los que la persona puede haber querido decir (RB-26):

    - Si lo dicho es el comienzo de una palabra del nombre o de un alias de algunos ("glifo" de "Glifosato 66%" o de
      "glifo 69"), solo esos: los otros se parecen por las letras pero son otra cosa ("glufo", Glufosinato; logs del
      15/12/2026).
    - Si no, los que tienen todo lo dicho: «soja 60i62» es Soja DM 60i62 y no Soja DM 67i70 (audios del 21/12/2026).
    - Si no es ninguna de las dos (un nombre mal dicho), van todos."""
    buscado = normalizar(dicho or "")
    if not buscado or len(encontrados) < 2:
        return encontrados
    todos = con_sus_alias(conn, encontrados)
    return ([e for e, textos in todos if any(f" {buscado}" in f" {normalizar(t)}" for t in textos)]
            or [e for e, textos in todos if lo_nombra(dicho, textos, e.cultivo)]
            or encontrados)


def _los_mismos(conn, dicho: str, encontrados: list) -> list:
    """Las silobolsas, repuestos y otros que son lo dicho: los propios y, del catálogo, los que trajo la búsqueda."""
    del_catalogo = [e for e in encontrados if e.catalogo_id and not e.producto_id and e.categoria in SE_SUMAN]
    candidatos = [(e, [t for t in textos if t not in (e.modelo, e.rodado)], e.modelo, e.rodado)
                  for e, textos in con_sus_alias(conn, del_catalogo)]
    return [*propios_que_son(conn, dicho), *(los_que_son(conn, dicho, candidatos) if candidatos else [])]


def _va_con(item: dict, e) -> bool:
    """Si ese producto es de la categoría y la unidad dichas. Lo que no se dijo no descarta nada."""
    dicha, unidad = item.get("categoria"), item.get("unidad")
    if dicha and dicha != e.categoria:
        return False
    if unidad == "unidad":
        return e.unidad == "unidad"
    if unidad == "bolsa":
        return e.unidad == "bolsa" or e.categoria == "silobolsa"
    return unidad_compatible(unidad, e.unidad)


def _resolver_por_nombre(conn, item: dict, encontrados: list, descartados: set) -> bool | None:
    """Lo que en una compra puede ser una silobolsa, un repuesto u otro. Devuelve lo mismo que resolver, o None si
    esto no le toca (un agroquímico, o nada parecido)."""
    mismos = [e for e in _los_mismos(conn, item["producto_dicho"], encontrados)
              if not {str(e.producto_id), str(e.catalogo_id)} & descartados]
    parecidos = [e for e in encontrados if e.categoria in SE_SUMAN]
    exactos_de_otra = [e for e in encontrados if e.categoria not in SE_SUMAN and e.similitud >= 1]
    if not mismos and (exactos_de_otra or not parecidos):
        return None
    candidatos = [*mismos, *exactos_de_otra]
    if mismos and len(candidatos) > 1:                       # «Urea» propia en otros y la urea fertilizante del catálogo
        van = [e for e in candidatos if _va_con(item, e)]
        candidatos = van if len(van) == 1 else candidatos
    if mismos and len(candidatos) == 1:
        uno = candidatos[0]
        if item.get("categoria") and item["categoria"] != uno.categoria:
            # Se llama igual pero es de otra categoría (y puede llevar otro IVA): se pregunta.
            item["opciones"] = [{**como_opcion(uno), "aclaracion": _que_es(uno)}]
            item["ofrecer_nuevo"] = True
            return True
        elegir_producto(item, como_opcion(uno))
        # Si es el nombre (y no una marca o un alias), no hace falta decir a qué equivale.
        item["es_el_mismo"] = bool(los_que_son(conn, item["producto_dicho"], [(True, [uno.nombre], uno.modelo,
                                                                               uno.rodado)]))
        return False
    item["opciones"] = como_opciones((candidatos if mismos else encontrados)[:RESULTADOS])
    item["ofrecer_nuevo"] = True
    return True


def _el_que_tiene_stock(conn, item: dict, encontrados: list):
    """El único con stock entre varios que solo cambian en la concentración («glifosato» y hay 66%, 69% y 79%), o None si hay
    que preguntar. En una compra no: se compra también lo que no hay. Tampoco si se dijo una concentración, si la persona
    ya dijo que no era uno de ellos o si el que tiene stock no va en la unidad dicha."""
    if item.get("en_compra") or item.get("descartados") or concentracion_dicha(item["producto_dicho"]):
        return None
    if len({_sin_concentracion(e.nombre) for e in encontrados}) > 1:
        return None
    con_stock = {f[0] for f in conn.execute("select producto_id from stock_producto where producto_id = any(%s) and stock > 0",
                                            ([e.producto_id for e in encontrados if e.producto_id],)).fetchall()}
    hay = [e for e in encontrados if e.producto_id in con_stock]
    return hay[0] if len(hay) == 1 and unidad_compatible(unidad_dicha(item), hay[0].unidad) else None


def resolver(conn, item: dict, nuevo) -> bool:
    """Busca el producto dicho. Devuelve True si hay que preguntar cuál es (lista numerada). `nuevo(item)` arma el
    producto nuevo cuando no está en ningún lado."""
    if item.get("producto_id") or item.get("catalogo_id") or item.get("nuevo"):
        return False
    if item.get("opciones"):
        return True
    descartados = set(item.get("descartados") or [])        # los que la persona ya dijo que no eran
    para = "compra" if item.get("en_compra") else "labor"
    encontrados = [e for e in buscar_productos(conn, item["producto_dicho"], para=para)
                   if not {str(e.producto_id), str(e.catalogo_id)} & descartados]
    encontrados = los_que_coinciden(conn, item["producto_dicho"], encontrados)
    if item.get("en_compra"):
        preguntar = _resolver_por_nombre(conn, item, encontrados, descartados)
        if preguntar is not None:
            return preguntar
    exactos = [e for e in encontrados if e.similitud >= 1]
    if len(exactos) > 1 and len({normalizar(e.nombre) for e in exactos}) == 1:
        # Se llaman igual y son de otra categoría o unidad. En una labor, antes el propio que uno del catálogo.
        van = [e for e in exactos if _va_con(item, e) and (item.get("en_compra") or e.producto_id)]
        exactos = van if len(van) == 1 else exactos
    unico = exactos if len(exactos) == 1 else encontrados
    if item.get("en_compra") and item.get("categoria") in SE_SUMAN and len(unico) == 1 \
            and unico[0].categoria != item["categoria"]:
        # «Aceite de motor» dicho como otro no es Aceite metilado: aunque sea el único parecido, se pregunta.
        item["opciones"] = [{**o, "aclaracion": _que_es(e)}
                            for e, o in zip(encontrados, como_opciones(encontrados))][:RESULTADOS]
        item["ofrecer_nuevo"] = True
        return True
    if len(unico) == 1 and any(otra_concentracion(item["producto_dicho"], e.nombre, textos)
                               for e, textos in con_sus_alias(conn, unico)):
        exactos = []                                          # dijo 80% y hay 20%: se pregunta, nunca se elige solo
    elif len(unico) == 1 and item.get("de_factura") and item.get("categoria") == "semilla" and not any(
            lo_nombra(item["producto_dicho"], textos, e.cultivo) for e, textos in con_sus_alias(conn, unico)):
        exactos = []                                          # la variedad está escrita en el papel: si es otra, se pregunta
    elif len(encontrados) == 1 or len(exactos) == 1:            # RB-26: una sola coincidencia, directo
        elegir_producto(item, como_opcion(unico[0]))
        return False
    if encontrados:
        con_stock = _el_que_tiene_stock(conn, item, encontrados)
        if con_stock:
            elegir_producto(item, como_opcion(con_stock))
            item["por_stock"] = True                          # la confirmación lo dice
            return False
        # RB-26: varios con ese nombre. RB-28: si ninguno es exacto, también "Ninguno, crearlo nuevo".
        item["opciones"] = como_opciones(encontrados[:RESULTADOS])
        item["ofrecer_nuevo"] = not exactos
        return True
    suenan = [(e, marca) for e, marca in buscar_por_consonantes(conn, item["producto_dicho"], para)
              if not {str(e.producto_id), str(e.catalogo_id)} & descartados]
    if suenan:                                                # «randap»: se pregunta, nunca se elige solo
        item["opciones"] = [{**como_opcion(e), "marca": marca} for e, marca in suenan]
        item.update(ofrecer_nuevo=True, por_consonantes=True)
        return True
    activo = item.get("principio_activo")                    # el que aclara una factura al lado de la marca
    if activo:
        del_activo = [e for e in los_que_coinciden(conn, activo, buscar_productos(conn, activo, para=para))
                      if not {str(e.producto_id), str(e.catalogo_id)} & descartados]
        if del_activo:
            item["opciones"], item["ofrecer_nuevo"] = como_opciones(del_activo[:RESULTADOS]), True
            return True
    item["nuevo"] = nuevo(item)                               # RB-28: no está en ningún lado, se crea
    return False


EN_UNIDAD = {"l": "litros", "kg": "kilos", "bolsa": "bolsas", "unidad": "unidades", "m": "metros"}


def con_equivalencia(item: dict, nombre: str) -> str:
    """El producto como lo dijo la persona cuando se llama distinto (una marca o un alias): «Roundup (equivale a
    Glifosato 79%)». Así se ve qué se tomó por qué."""
    dicho = _con_porcentaje(item.get("producto_dicho") or "")           # «glufosinato al 20 por ciento» es el 20%
    if not nombre or not normalizar(dicho) or item.get("es_el_mismo") or normalizar(dicho) in normalizar(nombre):
        return nombre
    return f"{dicho[:1].upper() + dicho[1:]} (equivale a {nombre})"


def heredar_rechazado(nuevo: dict, quitados: list[dict], pares: tuple[tuple[str, ...], ...]) -> None:
    """«No te dije glifosato, te dije Roundup»: el ítem que vuelve con el mismo nombre dicho no repite el producto
    rechazado, y conserva lo que ya se había dicho (`pares`: grupos de claves que van juntas, como dosis y total)."""
    d = normalizar(nuevo.get("producto_dicho") or "")
    for q in quitados:
        if d and (normalizar(q.get("producto_dicho") or "") == d or _es_el_mismo_al(q, nuevo["producto_dicho"])):
            nuevo["descartados"] = _descartar(q)
            recuperar_dicho(q)
            q["categoria"] = q.get("categoria") or q.get("categoria_producto")
            for claves in pares:
                if all(nuevo.get(k) is None for k in claves):
                    nuevo.update({k: q.get(k) for k in claves})
            return


def _nombrada(item: dict, texto: str) -> int | None:
    """La opción de la lista que la persona nombra; también «la 60 y 62», que es la 60i62."""
    nombres = nombres_opciones(item)
    k = elegido_por_nombre(texto, nombres)
    return elegido_por_nombre(variedad_unida(texto), nombres) if k is None else k


def _insiste(item: dict, texto: str) -> bool:
    """«Es glufosinato al 80%» cuando la lista solo tiene la del 20%: es la que dijo, hay que crearla."""
    dicha = concentracion_dicha(texto)
    return (dicha is not None and dicha == concentracion_dicha(item["producto_dicho"])
            and lo_que_distingue(texto) <= lo_que_distingue(item["producto_dicho"]))


def elegir_entre_opciones(items: list[dict], dicho: str) -> dict | None:
    """Un producto que el modelo entendió en la respuesta a «¿cuál?» es la elección de esa lista, no otro producto
    más. Devuelve el ítem elegido, si lo hay."""
    for item in items:
        k = _nombrada(item, dicho)
        if k is not None:
            elegir_producto(item, item["opciones"][k])
            return item
    return None


# La concentración dicha (logs del 24/12/2026: «Glufosinato 80%» quedaba en Glufosinato 20%). Sin «%» ni «por ciento»,
# solo el número que cierra el nombre («glifosato al 66»).
_CONCENTRACION = re.compile(r"(?:\bal\s+)?\b(\d{1,3}(?:[.,]\d+)?)\s*(?:%|por\s*ciento\b)", re.IGNORECASE)
_NUMERO_FINAL = re.compile(r"(?<=[^\W\d_]{4})\s+(?:al\s+)?(\d{1,2}(?:[.,]\d+)?)[\s.]*$", re.IGNORECASE)


def concentracion_dicha(texto: str | None) -> str | None:
    """«80» en «Es el Glufosinato al 80%.», «10,6» en «imazetapir 10.6». None si no se dijo."""
    m = _CONCENTRACION.search(texto or "") or _NUMERO_FINAL.search(texto or "")
    return m.group(1).replace(".", ",") if m else None


def _sin_concentracion(nombre: str) -> str:
    """«Glifosato 79% sólido» es «glifosato»."""
    return re.sub(r" (?:liquido|solido)$", "", normalizar(_CONCENTRACION.sub(" ", nombre)))


def _con_porcentaje(dicho: str) -> str:
    """El nombre como se guarda: «Glufosinato al 80 por ciento» es «Glufosinato 80%»."""
    return " ".join(_CONCENTRACION.sub(r" \1% ", dicho).split())


def nombre_nuevo(item: dict) -> str:
    """RB-28: el nombre del producto que se crea, el que dijo la persona."""
    dicho = _con_porcentaje(item["producto_dicho"])
    return dicho[:1].upper() + dicho[1:]


def otra_concentracion(dicho: str, nombre: str, alias: list[str] = ()) -> bool:
    """Si se dijo una concentración y ese producto tiene otra. «66» es también la 66,2."""
    dicha, propia = concentracion_dicha(dicho), _CONCENTRACION.search(nombre or "")
    if dicha is None or propia is None:
        return False
    suya = propia.group(1).replace(".", ",")
    if dicha == suya or dicha == suya.split(",")[0]:
        return False
    return not any(dicha in re.findall(r"\d+(?:[.,]\d+)?", a) for a in alias)


# «También le puse glifosato 66%»: es otro producto más, no una corrección del que está.
_SUMA = re.compile(r"\b(?:tambien|ademas|agrega\w*|suma\w*|falt\w*|mas)\b")


def _es_el_mismo_al(item: dict, dicho: str) -> bool:
    """Si lo dicho es ese producto con otra concentración: «el Glufosinato al 80%» y el ítem Glufosinato 20%."""
    dicha = concentracion_dicha(dicho)
    if dicha is None:
        return False
    nombre = nombre_de(item) or ""
    sin_numero = lo_que_distingue(dicho) - set(normalizar(dicha).split())
    return concentracion_dicha(nombre) != dicha and tiene_todo(sin_numero, [nombre, item.get("producto_dicho") or ""])


def _descartar(item: dict) -> list[str]:
    return list(item.get("descartados") or []) + [x for x in (item.get("producto_id"), item.get("catalogo_id")) if x]


def cambiar_concentracion(items: list[dict], dicho: str, texto: str) -> dict | None:
    """«Es el Glufosinato al 80%»: el ítem pasa a ser ese, sin perder la dosis dicha ni la categoría, y no se le vuelve a
    proponer el otro (RB-08). Devuelve el ítem, o None si no corrige ninguno (o si puede ser más de uno)."""
    mismos = [i for i in items if _es_el_mismo_al(i, dicho)]
    if len(mismos) != 1 or _SUMA.search(normalizar(texto)):
        return None
    item = mismos[0]
    item.update(descartados=_descartar(item), producto_dicho=_con_porcentaje(dicho), producto_id=None, catalogo_id=None,
                categoria=item.get("categoria") or item.get("categoria_producto"), nombre=None, unidad_producto=None,
                cultivo_id=None, precio_usd=None, opciones=None, ofrecer_nuevo=False, por_consonantes=False, nuevo=None, por_stock=False)
    recuperar_dicho(item)
    return item


def recuperar_dicho(item: dict) -> None:
    """La cantidad que se había sacado porque no iba con la unidad del producto anterior."""
    antes = item.pop("dicho_antes", None)
    if antes and item.get("dosis_ha") is None and item.get("cantidad") is None:
        item.update(antes)


def responder(item: dict, que: str | None, texto: str, nuevo) -> bool:
    """La respuesta a la pregunta por un producto: el número de la lista (que=None), la categoría o la unidad del
    producto nuevo. "parecido" es la de sí o no («¿Es Roundup?»). Devuelve True si la tomó."""
    if que in (None, "parecido"):
        opciones = item.get("opciones") or []
        si_no = si_o_no(texto) if que == "parecido" else None
        if si_no is not None:
            k = 0 if si_no else len(opciones)
        else:
            k = elegido(texto, len(opciones) + (1 if item.get("ofrecer_nuevo") else 0))
        if k is None and item.get("ofrecer_nuevo") and re.match(r"ningun[oa]?\b", normalizar(texto)):
            k = len(opciones)
        if k is None:
            k = _nombrada(item, texto)
        if k is None and item.get("ofrecer_nuevo") and _insiste(item, texto):
            k = len(opciones)
        if k is None:
            return False
        if k == len(opciones):                                # "Ninguno, crearlo nuevo" (RB-28)
            item.update(opciones=None, ofrecer_nuevo=False, por_consonantes=False, nuevo=nuevo(item))
        else:
            elegir_producto(item, opciones[k])
        return True
    n = item.get("nuevo")
    if n is None:
        return False
    if que == "categoria":
        categorias = _categorias(n)
        k = elegido(texto, len(categorias))
        categoria = categorias[k] if k is not None else next(
            (c for c in categorias if normalizar(texto) in (c, *_DICHAS.get(c, ()))), None)
        if categoria is None:
            return False
        n.update(categoria=categoria, unidad=unidad_nuevo(categoria, unidad_dicha(item)))
        return True
    unidades = _unidades(n)
    k = elegido(texto, len(unidades))
    t = normalizar(texto)
    unidad = unidades[k][0] if k is not None else next(
        (u for u, _ in unidades if re.fullmatch(rf"(en |por )?(?:{_DICHA_UNIDAD[u]})", t)), None)
    if unidad is None:
        return False
    n["unidad"] = unidad
    return True


_DICHA_UNIDAD = {"l": "litros?|l", "kg": "kilos?|kg|kilogramos?", "unidad": "unidad(?:es)?", "m": "metros?|m"}


def _categorias(nuevo: dict) -> tuple[str, ...]:
    return CATEGORIAS_COMPRA if nuevo.get("en_compra") else CATEGORIAS_NUEVO


def _unidades(nuevo: dict) -> tuple[tuple[str, str], ...]:
    return _UNIDADES_OTRO if nuevo.get("en_compra") and nuevo.get("categoria") == "otro" else UNIDADES_NUEVO


def pregunta(item: dict, que: str | None) -> str:
    """La pregunta por un producto: cuál de la lista, o la categoría o la unidad del nuevo."""
    nombre = nombre_de(item)
    if que == "categoria":
        nuevo = item.get("nuevo") or {}
        etiquetas = _ETIQUETAS if nuevo.get("en_compra") else {}
        return (f"«{nombre}» no está entre tus productos ni en el catálogo: lo agrego como nuevo. ¿Qué es?\n"
                + "\n".join(f"{k}. {etiquetas.get(c, c.capitalize())}" for k, c in enumerate(_categorias(nuevo), 1)))
    if que == "unidad":
        unidades = _unidades(item.get("nuevo") or {})
        como = "en litros, en kilos, por unidad o en metros" if len(unidades) > 2 else "en litros o en kilos"
        return f"¿«{nombre}» se mide {como}?\n" + "\n".join(f"{k}. {t}" for k, (_, t) in enumerate(unidades, 1))
    if item.get("opciones") and item.get("por_consonantes"):
        intro = f"«{item['producto_dicho']}» no está entre tus productos ni en el catálogo."
        if len(item["opciones"]) == 1:
            return f"{intro} ¿Es {nombre_opcion(item['opciones'][0])}?\n1. {ES_ESE}\n2. {NINGUNO}"
        return f"{intro} ¿Es alguno de estos?\n" + "\n".join(
            f"{k}. {o}" for k, o in enumerate([*map(texto_opcion, item["opciones"]), NINGUNO], 1))
    if item.get("opciones"):
        lineas = [texto_opcion(o) for o in item["opciones"]] + ([NINGUNO] if item.get("ofrecer_nuevo") else [])
        return f"«{item['producto_dicho']}»: ¿cuál?\n" + "\n".join(f"{k}. {o}" for k, o in enumerate(lineas, 1))
    return "Decime el nombre del producto como figura en el envase, o cancelá la carga."
