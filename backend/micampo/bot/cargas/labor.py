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
                  "nuevo": {"nombre", "categoria", "unidad", "cultivo_id", "kg_por_bolsa", "kg_tipico"} | None}],
     "cantidad_suelta": {"dosis_ha", "cantidad", "unidad"} | None (dicha en una corrección sin decir de qué producto, con
     varios insumos: se pregunta de cuál es),
     "cerrar_lote": bool | None}
"""
import copy
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import (a_decimal, a_texto, elegido, elegido_por_nombre, fmt_numero, fmt_plata,
                                    numero_suelto, si_o_no)
from micampo.bot.textos import COSTO_SIN_CONTRATAR, LA_CARGO, normalizar
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import labores as op
from micampo.operaciones.campos import listar_campos, obtener_lote
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.productos import crear_producto
from micampo.operaciones.valores import listar_cultivos

TIPOS = ("siembra", "pulverizacion", "fertilizacion", "carpidor", "disco", "rastra_cadena", "rolo_picador",
         "rolo_desterronador", "carpida", "otra")
EQUIPOS = ("mosquito", "dron", "avion", "selectiva")   # selectiva: con mosquito, con su propio precio
RESIEMBRA = "resiembra"
UNIDADES_DICHAS = ("l", "cc", "kg", "g", "bolsa", "semilla")
_CONVERSION = {"cc": ("l", Decimal("0.001")), "g": ("kg", Decimal("0.001"))}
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
_HA = r"\b(?:ha|has|hectareas?|hectarea|son|fueron|de|en)\b"


def _moneda(valor) -> str | None:
    return valor if valor in ("ARS", "USD") else None


def _bool(valor) -> bool | None:
    return valor if isinstance(valor, bool) else None


def _uuid(valor) -> UUID | None:
    return UUID(valor) if valor else None


def _norm_lote(texto: str) -> str:
    t = normalizar(texto)
    t = re.sub(r"^(?:el |la )?(?:lote|lt|potrero)\b\s*(?:n|nro|numero|no)?\s*", "", t)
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


def _insumo(e: dict) -> dict:
    return {"producto_dicho": e.get("producto"), "dosis_ha": a_texto(e.get("dosis_ha")),
            "cantidad": a_texto(e.get("cantidad")),
            "unidad": e.get("unidad") if e.get("unidad") in UNIDADES_DICHAS else None,
            "categoria": e.get("categoria") if e.get("categoria") in CATEGORIAS_NUEVO else None,
            "kg_por_bolsa": a_texto(e.get("kg_por_bolsa")),
            "producto_id": None, "catalogo_id": None, "nombre": None, "unidad_producto": None, "cultivo_id": None,
            "precio_usd": None, "opciones": None, "ofrecer_nuevo": False, "nuevo": None}


_unidad_nuevo = prod_bot.unidad_nuevo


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


_ALREDEDOR = "de|son|fueron|eran|era|es|se|usaron|uso|unos?|unas?|eh|y|no|perdon"


def _cantidad_dicha(texto: str) -> dict | None:
    """Un texto que es solo una cantidad: «2,5 kilos por ha» es la dosis; «25 kilos en total», la cantidad. Sin «por ha»
    ni «total» no se adivina (pasa al modelo)."""
    t = normalizar(texto)
    por_ha, total = re.search(_POR_HA, t), re.search(_EN_TOTAL, t)
    if bool(por_ha) == bool(total):
        return None
    unidad = next((u for u, patron in _UNIDADES_DOSIS if re.search(rf"\b(?:{patron})\b", t)), None)
    palabras = rf"{_POR_HA}|{_EN_TOTAL}|\b(?:{'|'.join(p for _, p in _UNIDADES_DOSIS)}|{_ALREDEDOR})\b"
    cantidad = numero_suelto(texto, palabras)
    if cantidad is None or cantidad <= 0:
        return None
    return {"dosis_ha": a_texto(cantidad) if por_ha else None, "cantidad": None if por_ha else a_texto(cantidad),
            "unidad": unidad}


def _poner_cantidad(insumo: dict, dicha: dict) -> None:
    """La dosis o el total dichos reemplazan a lo que había: van uno u otro (RN-13)."""
    if dicha["dosis_ha"] is not None or dicha["cantidad"] is not None:
        insumo["dosis_ha"], insumo["cantidad"] = dicha["dosis_ha"], dicha["cantidad"]
    if dicha["unidad"] is not None:
        insumo["unidad"] = dicha["unidad"]


def _con_cantidad(e: dict) -> bool:
    return e.get("dosis_ha") is not None or e.get("cantidad") is not None


def _nombre_insumo(insumo: dict) -> str:
    return insumo.get("nombre") or (insumo.get("nuevo") or {}).get("nombre") or insumo.get("producto_dicho")


def _mismo_insumo(insumo: dict, dicho: str) -> bool:
    d = normalizar(dicho)
    return bool(d) and (d == normalizar(insumo.get("producto_dicho") or "")
                        or normalizar(insumo.get("nombre") or "").startswith(d))


class Labor:
    tipo = "labor"
    tabla = "labor"
    nombre = "la labor"
    titulo = "labor"
    ejemplo_correccion = "«fueron 40 ha», «era el lote 5», «2 litros de glifosato» o «fue ayer»"
    campos_si_no = frozenset({"contratado", "cerrar_lote"})

    # Borrador ----------------------------------------------------------------------------------------------------

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        tipo, resiembra = _tipo_dicho(extraido)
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
            "insumos": [_insumo(e) for e in extraido.get("insumos") or [] if e.get("producto")],
            "cerrar_lote": None,
        }

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n = copy.deepcopy(datos)
        if extraido.get("lote") or extraido.get("campo"):
            n["lote_dicho"] = extraido.get("lote") or n.get("lote_dicho")
            n["campo_dicho"] = extraido.get("campo")
            n.update(lote_id=None, lote_nombre=None, lote_ha=None, opciones_lote=None, cerrar_lote=None)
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
        if a_texto(extraido.get("ha")) is not None:
            n["ha"], n["todo_el_lote"] = a_texto(extraido["ha"]), False
        elif extraido.get("todo_el_lote") is True:
            n["ha"], n["todo_el_lote"] = None, True
        if extraido.get("cultivo"):
            n.update(cultivo_dicho=extraido["cultivo"], cultivo_id=None, cultivo_nombre=None)
        distancia = a_decimal(extraido.get("distancia_surcos_cm"))
        if distancia is not None:
            n["distancia_surcos_cm"] = a_texto(distancia) if distancia else None      # 0: pidió sacarla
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
        m = re.fullmatch(r"insumo\.(\d+)\.dosis", campo or "")
        preguntado = n["insumos"][int(m.group(1))] if m else None       # se le preguntó cuánto se usó de este
        quitados = []
        for dicho in extraido.get("insumos_quitar") or []:
            quitados += [i for i in n["insumos"] if _mismo_insumo(i, dicho)]
            n["insumos"] = [i for i in n["insumos"] if not _mismo_insumo(i, dicho)]
        # Una cantidad sin producto corrige un insumo que ya está; nunca agrega uno. Si el mensaje es solo eso («150
        # litros en total»), no se usa el producto que haya puesto el modelo: la persona no nombró ninguno.
        dicha = _cantidad_dicha(texto)
        suelta = dicha if dicha and dicha["unidad"] else None
        for e in [] if suelta else extraido.get("insumos") or []:
            nuevo = _insumo(e)
            if not e.get("producto"):
                if _con_cantidad(nuevo):
                    suelta = {k: nuevo[k] for k in ("dosis_ha", "cantidad", "unidad")}
                continue
            if n.get("cantidad_suelta"):                # ahora dijo de qué producto era, o dio las cantidades de nuevo
                if not _con_cantidad(nuevo):
                    nuevo.update(n["cantidad_suelta"])
                n["cantidad_suelta"] = None
            prod_bot.heredar_rechazado(nuevo, quitados, (("dosis_ha", "cantidad"), ("unidad",), ("categoria",)))
            actual = next((i for i in n["insumos"] if _mismo_insumo(i, e["producto"])), None) \
                or prod_bot.elegir_entre_opciones(n["insumos"], e["producto"])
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
        elif suelta:
            # La comparación es por identidad: dos insumos pueden tener los mismos datos.
            destino = next((i for i in n["insumos"] if i is preguntado), None) \
                or (n["insumos"][0] if len(n["insumos"]) == 1 else None)
            if destino is not None:
                _poner_cantidad(destino, suelta)
            n["cantidad_suelta"] = None if destino is not None else suelta
        claves = ("lote_dicho", "campo_dicho", "tipo", "resiembra", "equipo", "fecha", "ha", "cultivo_dicho", "distancia_surcos_cm",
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
        if campo in ("contratado", "cerrar_lote"):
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
        m = re.fullmatch(r"insumo\.(\d+)\.dosis", campo)
        if m:
            dicha = _cantidad_dicha(texto)
            if dicha is None:
                return None
            _poner_cantidad(n["insumos"][int(m.group(1))], dicha)
            return n
        m = re.fullmatch(r"insumo\.(\d+)(?:\.(categoria|unidad|parecido))?", campo)
        if not m:
            return None
        insumo = n["insumos"][int(m.group(1))]
        return n if prod_bot.responder(insumo, m.group(2), texto, self._nuevo) else None

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        revision = (self._resolver_lote(conn, datos) or self._resolver_tipo(conn, datos)
                    or self._faltantes(datos) or self._costo_sin_contratar(datos)
                    or self._costo_de_temporales(conn, datos)
                    or (Revision(falta="cantidad_suelta") if datos.get("cantidad_suelta") else None)
                    or self._resolver_insumos(conn, datos)
                    or self._resolver_cultivo(conn, datos) or self._resolver_nuevos(conn, datos))
        if revision is not None:
            return revision
        try:
            resultado = []
            # Se prueba y se deshace: los productos nuevos, el cierre del lote y la labor.
            with conn.transaction() as punto:
                preparado = self._preparar(datos, hoy, self._crear_nuevos(conn, datos))
                cerrado = self._cerrar_si_hace_falta(conn, datos, hoy)
                resultado.append((op.revisar_labor(conn, preparado), cerrado))
                raise psycopg.Rollback(punto)
        except ErrorValidacion as e:
            return self._revision_del_error(datos, e)
        r, cerrado = resultado[0]
        # El stock negativo se avisa solo en el panel (pedido del 20/12/2026; RN-32).
        avisos = [a for a in r.avisos if a not in op.avisos_stock(r.labor)]
        return Revision(avisos=avisos, detalle=self._detalle(r.labor, cerrado, datos, ve_costos(conn)))

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        if falta == "lote":
            if datos.get("opciones_lote"):
                texto = "¿En qué lote?\n" + "\n".join(f"{k}. {o['nombre']}"
                                                     for k, o in enumerate(datos["opciones_lote"], 1))
            else:
                texto = "¿En qué lote fue? Decime el lote y, si hace falta, el campo."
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
            unidad = _UNIDAD.get(suelta["unidad"], suelta["unidad"] or "")
            cuanto = f"{fmt_numero(suelta['dosis_ha'] or suelta['cantidad'], 4)} {unidad}".strip() + (
                "/ha" if suelta["dosis_ha"] is not None else " en total")
            texto = f"{cuanto}: ¿de qué producto?\n" + "\n".join(
                f"{k}. {_nombre_insumo(i)}" for k, i in enumerate(datos["insumos"], 1))
        elif falta == "bloqueo":
            texto = "Corregí el dato o cancelá la carga."
        else:
            m = re.fullmatch(r"insumo\.(\d+)(?:\.(dosis|categoria|unidad|parecido))?", falta or "")
            insumo = datos["insumos"][int(m.group(1))] if m else {}
            que = m.group(2) if m else None
            nombre = _nombre_insumo(insumo)
            if que == "dosis":
                propia = insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
                en = f", en {prod_bot.EN_UNIDAD[propia]}" if propia in prod_bot.EN_UNIDAD else ""
                texto = f"¿Cuánto {nombre} se usó? Decime la dosis por ha o el total{en}."
            else:
                texto = prod_bot.pregunta(insumo, que)
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"Labor: {self.resumen(datos)}."] + nota_fecha(datos) + self._dicho(datos) + revision.detalle + revision.avisos
        return "\n".join(lineas + [LA_CARGO])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        """Todo en la transacción del Sí: los productos nuevos (RB-28), el cierre del lote (RN-02) y la labor."""
        preparado = self._preparar(datos, hoy, self._crear_nuevos(conn, datos))
        self._cerrar_si_hace_falta(conn, datos, hoy)
        return op.guardar_labor(conn, preparado).labor.id

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_labor(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        que = datos.get("tipo_nombre") or datos.get("tipo") or "labor sin definir"
        if datos.get("tipo") == "siembra" and datos.get("cultivo_nombre"):
            que += f" de {datos['cultivo_nombre']}"
        donde = datos.get("lote_nombre") or datos.get("lote_dicho") or "lote sin definir"
        ha = f"{fmt_numero(datos['ha'])} ha" if datos.get("ha") else "? ha"
        if datos.get("tipo") == "siembra" and datos.get("distancia_surcos_cm"):
            ha += f", a {fmt_numero(datos['distancia_surcos_cm'], 1)} cm entre surcos"
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{que} en {donde}, {ha}, el {fecha}"

    # Resolver nombres contra la base ------------------------------------------------------------------------------

    def _resolver_lote(self, conn, datos: dict) -> Revision | None:
        campos = listar_campos(conn)                                            # sin campos archivados (RF-01)
        lotes = [(l, c.nombre) for c in campos for l in c.lotes]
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
        if not datos.get("lote_dicho"):
            encontrados = self._lote_dicho_como_campo(lotes, [c.nombre for c in campos], datos.get("campo_dicho"))
        if not datos.get("lote_dicho") and not encontrados:
            datos["opciones_lote"] = todos if 1 < len(todos) <= MAX_LOTES_EN_LISTA else None
            if len(todos) == 1:                  # un solo lote en el establecimiento: no hay nada que preguntar
                datos["lote_id"] = todos[0]["id"]
                return self._resolver_lote(conn, datos)
            return Revision(falta="lote")
        encontrados = encontrados or self._buscar_lote(lotes, datos["lote_dicho"], datos.get("campo_dicho"))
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
            lotes = [(l, campo) for l, campo in lotes if c and (_norm_campo(campo) == c or c in _norm_campo(campo))]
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
        una_parte = datos.get("resiembra") and not datos.get("todo_el_lote")       # suele ser de una parte: se pregunta
        if datos.get("ha") is None and datos.get("lote_ha") and not una_parte:
            # Sin ha dichas se asume todo el lote (las ha limpias de su ciclo): casi siempre es así. Si fue una parte,
            # se corrige ("fueron 30 ha"); la confirmación muestra las ha. Solo se pregunta si el lote no tiene ha.
            datos["ha"], datos["todo_el_lote"] = datos["lote_ha"], True
        if datos.get("ha") is None:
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
        if datos.get("contratado") is None:
            return Revision(falta="contratado", error=COSTO_SIN_CONTRATAR)
        datos["costo_no_usado"], datos["costo"] = datos["costo"], None
        return None

    def _costo_de_temporales(self, conn, datos: dict) -> Revision | None:
        """Decisión del 17/12/2026: con temporales no se calcula nada. Sin costo dicho, la carpida va con el precio por
        ha de referencia vigente a su fecha (RN-29); si no hay (o es "otra", que no tiene), se pregunta el costo."""
        datos["temporales_por_referencia"] = False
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

    def _resolver_insumos(self, conn, datos: dict) -> Revision | None:
        for n, insumo in enumerate(datos["insumos"]):
            if prod_bot.resolver(conn, insumo, self._nuevo):     # RB-19, RB-26, RB-28
                return Revision(falta=prod_bot.campo_eleccion(f"insumo.{n}", insumo))
            propia = insumo.get("unidad_producto")
            if propia and not prod_bot.unidad_compatible(insumo.get("unidad"), propia):
                # «2,5 litros de Roundup» y el Roundup va en kilos: se pregunta en su unidad, sin bloquear la carga.
                insumo.update(dosis_ha=None, cantidad=None, unidad=None)
                return Revision(falta=f"insumo.{n}.dosis",
                                error=f"{insumo['nombre']} se carga en {prod_bot.EN_UNIDAD.get(propia, propia)}.")
            if insumo.get("dosis_ha") is None and insumo.get("cantidad") is None:
                return Revision(falta=f"insumo.{n}.dosis")
        return None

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
            cultivo = next((c for c in cultivos if str(c.id) == de_semillas.pop()), None)
            if cultivo is None:
                return Revision(falta="cultivo")
        datos["cultivo_id"], datos["cultivo_nombre"] = str(cultivo.id), cultivo.nombre
        return None

    @staticmethod
    def _nuevo(insumo: dict) -> dict:
        """RB-28: el producto nuevo con lo que se deduce de lo dicho; lo que falte se pregunta."""
        dicho = " ".join(insumo["producto_dicho"].split())
        categoria = insumo.get("categoria")
        return {"nombre": dicho[:1].upper() + dicho[1:], "categoria": categoria,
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
    def _crear_nuevos(conn, datos: dict) -> dict[int, UUID]:
        """Crea los productos nuevos, sin precio: quedan pendientes para el dueño (RN-30, RB-19). Devuelve sus ids
        por número de insumo. Va en la misma transacción que la labor (RB-28)."""
        ids = {}
        for n, insumo in enumerate(datos["insumos"]):
            nuevo = insumo.get("nuevo")
            if nuevo is None:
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
            if unidad in _CONVERSION:            # 800 cc son 0,8 l; 500 g son 0,5 kg
                unidad, factor = _CONVERSION[unidad]
                dosis = None if dosis is None else format(Decimal(dosis) * factor, "f")
                cantidad = None if cantidad is None else format(Decimal(cantidad) * factor, "f")
            producto = nuevos.get(n) or _uuid(i.get("producto_id"))
            insumos.append(op.preparar_insumo(n, producto, None if producto else _uuid(i.get("catalogo_id")), unidad,
                                              dosis, cantidad))
        costo = datos.get("costo") or {}
        return op.preparar_labor(
            hoy=hoy, lote_id=_uuid(datos.get("lote_id")), tipo_labor=self._codigo(datos),
            fecha=date.fromisoformat(datos["fecha"]), ha=datos.get("ha"),
            contratado=bool(datos.get("contratado")),
            cultivo_id=_uuid(datos.get("cultivo_id")) if datos["tipo"] == "siembra" else None,
            descripcion=datos.get("descripcion"), moneda=costo.get("moneda") or "USD",
            precio_ha_declarado=costo.get("importe") if costo.get("por") == "ha" else None,
            costo_declarado=costo.get("importe") if costo.get("por") == "total" else None,
            insumos=insumos,
            distancia_surcos_cm=datos.get("distancia_surcos_cm") if datos["tipo"] == "siembra" else None,
            resiembra=bool(datos.get("resiembra")) and datos["tipo"] == "siembra")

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
        if datos.get("contratado"):
            lineas.append(f"Contratada{dicho}.")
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
        if datos.get("tipo") != "siembra" and datos.get("distancia_surcos_cm"):
            lineas.append("La distancia entre surcos va solo en la siembra: no la anoto.")
        if datos.get("tipo") == "otra" and datos.get("descripcion"):
            lineas.append(f"Qué se hizo: {datos['descripcion']}.")
        return lineas

    @staticmethod
    def _detalle(labor: op.Labor, cerrado: str | None, datos: dict, costos: bool) -> list[str]:
        """Cómo queda, según la base: insumos con dosis y total (RN-13) y cómo queda guardado un producto que se
        agrega (RB-19, RB-28), ciclo y, para quien ve costos, el costo."""
        lineas = []
        for i, dicho in zip(labor.insumos, datos["insumos"], strict=True):   # en el mismo orden en que se cargan
            total = f"{fmt_numero(i.cantidad_producto)} {_UNIDAD.get(i.unidad_producto, i.unidad_producto)}"
            linea = (f"- {prod_bot.con_equivalencia(dicho, i.producto)}: {fmt_numero(i.dosis_ha, 4)} {_UNIDAD.get(i.unidad, i.unidad)}/ha "
                     f"({total} en total).")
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
            lineas.append(linea)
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
            fuente = "lo que dijiste" if datos.get("costo") else "valor de referencia"
            partes.append(f"servicio US$ {fmt_numero(c.costo_servicio_usd)} ({fuente})")
        if c.costo_insumos_usd:
            partes.append(f"insumos US$ {fmt_numero(c.costo_insumos_usd)}")
        return ": " + " + ".join(partes) if partes else ""
