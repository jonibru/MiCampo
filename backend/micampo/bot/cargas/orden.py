"""La orden de trabajo para el plaguero, por WhatsApp (23/12/2026; mejoras de diciembre, punto B; RB-07, RB-08, RB-18, RB-26,
RB-28).

"Armame la orden para Las 80 con el mosquito: glifosato 2,5, sulfentrazone 1 y aceite 1." El lote, las ha y los productos se
resuelven con las reglas de la labor; lo propio de la orden es el equipo (mosquito o dron) y las tachadas, que se dicen por
sus ha («2 de 55», pedido del 31/12/2026). Si no se dicen, salen del tanque y el caldo que cargó el dueño, o de los dichos
para esa orden; si no hay, se pregunta de cuántas ha son. De litros no se pregunta: rara vez se habla de eso.

De un producto se dice la dosis por ha o cuánto va en cada tachada («30 kilos por tachada», «2 bidones por tanque»), que va igual
en todas. Lo que trae la bolsa o el bidón se pregunta una vez: después sale de la última orden con ese producto. Un número que
no puede ser por ha («30 kilos de sulfato») se pregunta. Sin decir con qué, es el mosquito.

No mueve stock ni costos, así que no pide el Sí (diseño, punto B): cuando no le falta nada, el worker la guarda y manda su
texto. Lo único que se confirma es un producto que no está en ningún lado: sin esa pregunta, un nombre mal escuchado
quedaría creado. Para cambiar una orden ya hecha se anula y se hace otra (RN-09).

"Hecho" no es de acá: carga una labor (ver Labor.de_una_orden).

Datos del borrador: los de la labor (labor.py) y además
    {"tanque", "caldo" (litros dichos para esta orden; None: los del equipo),
     "tachadas": [{"cantidad", "ha"}] | None (las dichas; lo que no se dijo de cada una, en None: ver tachadas.repartir),
     "orden": "Orden 001", "numero", "reemplaza_a": "Orden 001" | None, "tanque_guardado": bool,
     "tachadas_solas": bool (salieron de lo que cargó el dueño, sin decir nada)   (al guardarla)}
Cada insumo puede llevar "por_tachada" (en vez de "dosis_ha"), "envase" ("bolsa" | "bidon") con "envase_trae", "otro_nombre": true (no era nuevo: falta que diga cómo se llama), y uno nuevo, "confirmado".
"""
import copy
import re
import unicodedata
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import a_texto, elegido, fmt_numero, numero_suelto, si_o_no
from micampo.bot.cargas.labor import (_CONVERSION, _DIJO_POR_HA, _DIJO_TOTAL, _ES_POR_HA, _ES_TOTAL, _POR_HA, _UNIDADES_DOSIS, Labor, _con_cantidad,
                                      _insumo, _insumo_cargado, _los_dichos, _nombre_insumo, _poner_cantidad, _uuid,
                                      numeros_de_orden)
from micampo.bot.textos import ORDEN_CANCELADA, normalizar
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import labores as op_labores
from micampo.operaciones import ordenes as op

# Lo que puede acompañar al número de cada dato. Lo que es del otro («60 por ha» cuando se preguntó el tanque) no está:
# eso lo lee el modelo. El nombre del equipo se acepta solo si es el de la orden.
_LITROS = {"tanque": "del?|es|son|eran?|unos?|el|un|l|lts?|litros?|tanque",
           "caldo": "del?|es|son|eran?|unos?|el|un|l|lts?|litros?|caldo|por|x|cada|ha|has|hectareas?"}
_DOSIS = rf"{_POR_HA}|\b(?:{'|'.join(p for _, p in _UNIDADES_DOSIS)}|de|es|son|van|a)\b"
_INSUMO = re.compile(r"insumo\.(\d+)(?:\.(dosis|forma|envase|categoria|unidad|parecido|nuevo))?")

# «Hecho»: solo estas palabras, con al menos una de las primeras.
_HECHO = {"hecho", "hecha", "hechos", "hechas", "termino", "terminado", "terminada", "terminaron"}
_SOLO_HECHO = _HECHO | {"eh", "bueno", "che", "ya", "listo", "ok", "dale", "si", "esta", "estan", "quedo", "todo", "con", "el",
                        "plaguero", "la", "las", "orden", "ordenes", "numero"}
# «Mandamela en PDF», «pasame el pdf de la orden 3»: lo que quede después de sacar esto tiene que ser el lote.
_PEDIDO_PDF = set("""pdf che dale si bueno me podes mandar mandame mandamela mandamelas mandamelo pasar pasame pasamela
                     pasamelas pasamelo enviar enviame enviamela enviamelas quiero necesito un una el la los las lo en de del para
                     por favor porfa orden ordenes numero esa ese ultima ahora tambien y""".split())


# «Haceme la orden de trabajo», «armame la orden de esa aplicación»: lo que quede después de sacar esto tiene que ser el lote.
_PEDIDO_ORDEN = set("""orden ordenes trabajo haceme hace hacer hacela haces hagas hagamos armame arma armar armala armes armemos
                       quiero queria necesito generame genera generar creame crea crear dame pasame pasa pasar mandame manda preparame
                       prepara preparar podes puedes poder me te le un una el la los las lo de del en para por favor porfa y e con
                       eso esa ese esas esos esta este esto aplicacion aplicaciones fumigacion pulverizacion plaguero aplicador
                       mismos mismo misma datos ahora che dale si bueno ok ya ahi directamente directo tambien ademas que recien
                       ultima anterior cargue cargamos cargaste dije cargala cargalo cargalas no solo mejor sola ah eh bien lote campo""".split())
_ES_SI_Y_ORDEN = re.compile(r"^(?:si|dale|ok)(?: si)* y\b|\bcargal[ao]s?\b")
_NUEVA = re.compile(r"\b(?:orden|ordenes) nuevas?\b|\b(?:otra|nueva) orden\b")
_MEZCLA = re.compile(r"\btanques?\b|\bcaldo\b|\bagua\b|\btachadas?\b|\btancadas?\b")

# «2 de 55», «2 tachadas de 50 ha y una de 10», «de 55», «50, 50 y 10», «en 2 iguales», «2 de 50 y el resto».
_CUANTAS = {n: i for i, n in enumerate("un dos tres cuatro cinco seis siete ocho nueve diez".split(), 1)} | {"una": 1}
_N = rf"(\d{{1,3}}|{'|'.join(_CUANTAS)})"
_T, _H = r"(?:tachadas?|tancadas?|tanques?)", r"(\d{1,4}(?:[.,]\d{1,2})?)(?: ?(?:has?|hectareas?))?(?: cada una| c/u)?"
_DE_HA = re.compile(rf"{_N} (?:{_T} )?de {_H}")
_SOLO_HA = re.compile(rf"(?:{_T} )?(?:de )?{_H}")
_IGUALES = re.compile(rf"{_N} (?:{_T}(?: iguales)?|iguales)")
_RESTO = re.compile(rf"(?:una? (?:{_T} )?(?:con |de )?)?(?:el resto|lo que (?:queda|sobra|falta))")


# «30 kilos por tachada», «una bolsa de 25 kilos por tanque», «2 bidones por tachada».
_UNIDAD = "|".join(rf"(?P<{u}>{p})" for u, p in (*(x for x in _UNIDADES_DOSIS if x[0] != "bolsa"), ("bolsa", "bolsas?"), ("bidon", "bidon(?:es)?")))
_EN_CADA = r"(?:por|x|/|en|para) ?(?:cada |la |el )?(?:tachadas?|tancadas?|tanques?)"
_POR_TACHADA = re.compile(rf"(?P<n>\d+(?:[.,]\d+)?|medi[ao]|{'|'.join(_CUANTAS)}) ?(?:{_UNIDAD})?"
                          rf"(?: de (?P<trae>\d+(?:[.,]\d+)?) ?(?:l|lts?|litros?|kgs?|kilos?))? {_EN_CADA}")
_SOLO_POR_TACHADA = re.compile(rf"(?:(?:es|son|va|van) )?{_EN_CADA}")
# «por tachada», «cada tanque», «al tanque», en cualquier parte de un mensaje. «En 2 tachadas» y «tanque de 3000» no lo dicen.
_DIJO_POR_TACHADA = re.compile(r"(?:\b(?:por|x|en|para|al?|cada|la|el)|/) ?(?:cada |la |el |las |los )*(?:tachada|tancada|tanqueada|tanque)s?\b"
                               r"(?! (?:es |son )?(?:de )?\d)")
_TRAE = r"\b(?:del?|es|son|trae|traen|cada|una?|el|la|l|lts?|litros?|kgs?|kilos?|bolsas?|bidon(?:es)?)\b"
# Más que esto por ha, en litros o kilos, casi nunca entra en el tanque: seguro era por tachada o el total.
MAXIMA_POR_HA = Decimal(20)


def _limpio(texto: str) -> str:
    """En minúsculas y sin acentos, con los números como se escribieron."""
    t = unicodedata.normalize("NFD", texto.lower())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).strip(" .!").split())


def por_tachada_dicha(texto: str) -> dict | None:
    """Una respuesta que es solo cuánto va en cada tachada, o None."""
    m = _POR_TACHADA.fullmatch(_limpio(texto))
    if m is None:
        return None
    n = Decimal("0.5") if m["n"].startswith("medi") else Decimal(_CUANTAS.get(m["n"]) or m["n"].replace(",", "."))
    envase = next((e for e in op.ENVASES if m[e]), None)
    if n <= 0 or (m["trae"] and not envase):
        return None
    return {"dosis_ha": None, "cantidad": None, "por_tachada": a_texto(n), "envase": envase,
            "envase_trae": m["trae"] and a_texto(Decimal(m["trae"].replace(",", "."))),
            "unidad": next((u for u in ("cc", "g", "l", "kg") if m[u]), None)}


def poner_por_tachada(insumos: list[dict], extraido: dict, texto: str) -> None:
    """Lo que la orden leyó por tachada, en los productos de una aplicación que todavía no se sabe si se hizo. Solo si se dijo."""
    if not _DIJO_POR_TACHADA.search(_limpio(texto)):
        return
    for e in extraido.get("insumos") or []:
        if e.get("producto") and e.get("por_tachada") and (suyo := next(iter(_los_dichos(insumos, e["producto"])), None)):
            _poner_cantidad(suyo, _insumo(e))


def leer_tachadas(texto: str) -> list[dict] | None:
    """Las tachadas de una respuesta corta, o None si dice algo más: eso lo lee el modelo."""
    t = _limpio(texto)
    t = re.sub(r"^(?:en|son|serian|van|hacelas|que sean) ", "", t)
    salen, trozos = [], re.split(r"(?:, | y | mas | ?\+ ?)", t)
    for trozo in trozos:
        if m := _DE_HA.fullmatch(trozo):
            salen.append((_CUANTAS.get(m[1]) or int(m[1]), m[2]))
        elif m := _SOLO_HA.fullmatch(trozo):
            salen.append((None if len(trozos) == 1 else 1, m[1]))
        elif m := _IGUALES.fullmatch(trozo):
            salen.append((_CUANTAS.get(m[1]) or int(m[1]), None))
        elif _RESTO.fullmatch(trozo) and len(trozos) > 1:
            salen.append((1, None))
        else:
            return None
    return [{"cantidad": n, "ha": ha and a_texto(Decimal(ha.replace(",", ".")))} for n, ha in salen]


def tachadas_dichas(extraido: dict) -> list[dict] | None:
    """Las que leyó el modelo, como van en el borrador."""
    return [{"cantidad": int(t["cantidad"]) if t.get("cantidad") else None, "ha": a_texto(t.get("ha"))}
            for t in extraido.get("tachadas") or [] if t.get("cantidad") or t.get("ha")] or None


def mezcla_dicha(extraido: dict) -> dict:
    """Lo propio de la orden: las tachadas, el tanque y el caldo."""
    return {"tachadas": tachadas_dichas(extraido), "tanque": a_texto(extraido.get("tanque")), "caldo": a_texto(extraido.get("caldo"))}


def pide_orden(texto: str | None) -> set[str] | None:
    """Lo que dice de más (el lote) un pedido de la orden de algo ya dicho, o None si no es eso: con productos, dosis o
    «otra orden» lo lee el modelo."""
    t = normalizar(texto or "")
    if not {"orden", "ordenes"} & set(t.split()) or _NUEVA.search(t) or len(t.split()) > 20:
        return None
    return {p for p in t.split() if p not in _PEDIDO_ORDEN}


def confirma_y_pide(texto: str) -> bool:
    """«Sí, y haceme la orden», «cargala y armá la orden»: el Sí va en el mismo mensaje (RB-07)."""
    t = normalizar(texto)
    return bool(_ES_SI_Y_ORDEN.search(t)) and "no" not in t.split()


def solo_la_orden(texto: str) -> bool:
    """«Solo la orden», «no, haceme la orden»: la aplicación no se carga."""
    return bool({"no", "solo", "mejor"} & set(normalizar(texto).split()))


def habla_de_la_mezcla(texto: str) -> bool:
    return bool(_MEZCLA.search(normalizar(texto)))


def es_del_lugar(dicho: set[str], lote: str | None, campo: str | None) -> bool:
    if dicho <= set(normalizar(f"{lote or ''} {campo or ''}").split()):
        return True
    propio = set(normalizar(lote or "").split()) - {"lote"}
    return "y" in dicho and bool(propio) and propio <= dicho        # «4 y 5»: es uno de esos


def _mismo_producto(a: dict, b: dict) -> bool:
    dicho = normalizar(a.get("nombre") or a.get("producto_dicho") or "")
    otros = [normalizar(n) for n in (b.get("nombre"), b.get("producto_dicho")) if n]
    if dicho in otros:
        return True
    suyas, palabras = dicho.split(), {p for n in otros for p in n.split()}
    return ({p for p in suyas if p.isdigit()} <= palabras
            and bool({p[:4] for p in suyas if len(p) > 3} & {p[:4] for p in palabras if len(p) > 3}))


def _por_ha(insumo: dict, ha: str | None) -> Decimal | None:
    _, factor = _CONVERSION.get(insumo.get("unidad"), (None, Decimal(1)))
    if insumo.get("dosis_ha"):
        return Decimal(insumo["dosis_ha"]) * factor
    return Decimal(insumo["cantidad"]) * factor / Decimal(ha) if insumo.get("cantidad") and ha and Decimal(ha) else None


def es_la_misma(orden: dict, aplicacion: dict) -> bool:
    """Si la orden pedida puede ser la de esa aplicación: sin productos, o con los mismos y las mismas dosis. Cuando se pide
    «la orden de eso», el modelo a veces los copia de la charla: no por eso es otra (se cargaría dos veces)."""
    ha = aplicacion.get("ha")
    if orden.get("ha") and ha and Decimal(orden["ha"]) != Decimal(ha):
        return False
    if not orden.get("insumos"):
        return not orden.get("ha") or bool(ha)
    quedan = list(aplicacion["insumos"])
    for i in orden["insumos"]:
        dosis = _por_ha(i, orden.get("ha") or ha)
        igual = next((q for q in quedan if _mismo_producto(i, q) and (dosis is None or (
            suya := _por_ha(q, ha)) is not None and abs(suya - dosis) <= suya / 100)), None)
        if igual is None:
            return False
        quedan.remove(igual)
    return not quedan


def es_hecho(texto: str | None) -> bool:
    """«Hecho», «ya terminó el plaguero», «hecha la orden 3». Con otro dato («hecho, fueron 75 ha») lo lee el modelo."""
    palabras = set(normalizar(texto or "").split())
    if "orden" in palabras:
        palabras = {p for p in palabras if not p.isdigit()}
    return bool(palabras & _HECHO) and palabras <= _SOLO_HECHO


def pide_pdf(texto: str | None) -> set[str] | None:
    """Lo que dice de más un pedido de PDF (el lote), o None si no es un pedido de PDF."""
    t = normalizar(texto or "")
    if "pdf" not in t.split():
        return None
    numeros = {str(n) for n in numeros_de_orden(texto)}
    return {p for p in t.split() if p not in _PEDIDO_PDF and p.lstrip("0") not in numeros}


class Orden(Labor):
    tipo = "orden"
    tabla = "orden_trabajo"
    nombre = "la orden"
    titulo = "orden"
    ejemplo_correccion = "«el glifosato era 3» o «es con el dron»"
    campos_si_no = frozenset()
    cancelada = ORDEN_CANCELADA

    # Borrador ----------------------------------------------------------------------------------------------------

    aclara_dosis = False

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        datos = super().desde_extraccion({**extraido, "tipo": "pulverizacion"}, referencia)
        return {**datos, **mezcla_dicha(extraido), "equipo": datos["equipo"] or "mosquito"}

    def marcar_sin_aclarar(self, insumos: list[dict], texto: str) -> None:
        """Marca las cantidades que se dijeron sin «por ha» ni «en total». Vale lo dicho al lado de cada una: en «2 litros por ha
        de glifosato y 30 kilos de sulfato», el sulfato no dice. Si el modelo la dio como total sin que se haya dicho, pasa a ser
        una dosis sin aclarar: la regla de siempre decide si se pregunta (RB-26). Lo mismo si la dio por tachada y en el mensaje
        no se dijo de ninguno; si se dijo de alguno, vale lo que leyó el modelo («por tachada, 2 de aceite y 30 de sulfato»)."""
        t = _limpio(texto)
        for i in insumos:
            if i.get("por_tachada") is not None:
                if not _DIJO_POR_TACHADA.search(t):
                    i.update(dosis_ha=i["por_tachada"], cantidad=None, por_tachada=None, sin_aclarar=True)
                continue
            que = "dosis_ha" if i.get("dosis_ha") is not None else "cantidad"
            if i.get(que) is None:
                continue
            dijo = _DIJO_POR_HA if que == "dosis_ha" else _DIJO_TOTAL
            n = re.escape(fmt_numero(i[que], 4)).replace(",", "[.,]")
            if i.get("envase"):                  # «una bolsa»: puede no tener número, y el «1 litro» de al lado es de otro producto
                suyo = re.search(r"\b(?:bolsas?|bidon(?:es)?)\b(.*?)(?=,| y |$)", t)
            else:
                suyo = re.search(rf"(?<![\d.,]){n}(?![\d]|[.,]\d)(.*?)(?=\d|,| y |$)", t)
            dicho = normalizar(suyo[0] if suyo else t)
            if que == "cantidad" and suyo and re.search(r"\btotal(?: de)? *$", normalizar(t[:suyo.start()])):
                continue                         # «en total 160 litros de glifosato»
            if not dijo.search(dicho):
                i.update(dosis_ha=i[que], cantidad=None, sin_aclarar=True)

    @staticmethod
    def _tiene_cantidad(insumo: dict) -> bool:
        return _con_cantidad(insumo)

    @staticmethod
    def _hay_que_aclarar(insumo: dict) -> bool:
        """Una dosis que no puede ser por ha, o bolsas y bidones sin decir de qué son."""
        if not insumo.get("sin_aclarar") or insumo.get("dosis_ha") is None:
            return False
        _, factor = _CONVERSION.get(insumo.get("unidad"), (None, Decimal(1)))
        return bool(insumo.get("envase")) or Decimal(insumo["dosis_ha"]) * factor > MAXIMA_POR_HA

    @staticmethod
    def _nuevo(insumo: dict) -> dict:
        return Labor._nuevo({**insumo, "unidad": insumo.get("unidad") or {"bolsa": "kg", "bidon": "l"}.get(insumo.get("envase"))})

    @staticmethod
    def sirve(datos: dict) -> bool:
        """Si de esa aplicación se puede armar una orden. Sin equipo dicho, la labor va con mosquito (RN-11)."""
        return datos.get("tipo") == "pulverizacion" and (datos.get("equipo") or "mosquito") in op.EQUIPOS

    @staticmethod
    def de_lo_dicho(datos: dict, referencia: date) -> dict:
        """La orden de una aplicación que no se cargó, con lo que se dijo. El número sin «por ha» ni «total» es la dosis: en
        una orden se habla así («glifosato 2,5»). La orden lleva la fecha de hoy: «mañana» no se pregunta."""
        n = copy.deepcopy(datos)
        for clave in ("momento", "costo"):
            n.pop(clave, None)
        n.update(fecha=referencia.isoformat(), fecha_dicha=None, tanque=n.get("tanque"), caldo=n.get("caldo"),
                 tachadas=n.get("tachadas"))
        for i in n["insumos"]:
            _, factor = _CONVERSION.get(i.get("unidad"), (None, Decimal(1)))
            if i.get("sin_aclarar") and i.get("cantidad"):      # si es mucho por ha queda sin aclarar, y se pregunta
                i.update(dosis_ha=i["cantidad"], cantidad=None)
                if Decimal(i["dosis_ha"]) * factor <= MAXIMA_POR_HA:
                    i.pop("sin_aclarar")
        if n.get("equipo") not in op.EQUIPOS:
            n["equipo"] = "mosquito"
        return n

    def de_una_labor(self, conn: psycopg.Connection, labor_id: UUID, datos: dict, referencia: date) -> dict:
        """La orden de una aplicación ya cargada: los productos, las dosis y las ha que quedaron en la base."""
        labor = op_labores.obtener_labor(conn, labor_id)
        return {**self.desde_extraccion({}, referencia), "lote_dicho": datos.get("lote_dicho"),
                "lote_id": str(labor.lote_id), "ha": format(labor.ha, "f"), "equipo": datos.get("equipo") or "mosquito",
                "insumos": [_insumo_cargado(i.producto_id, i.producto, i.dosis_ha, i.unidad, i.unidad_producto)
                            for i in labor.insumos],
                "tanque": datos.get("tanque"), "caldo": datos.get("caldo"), "tachadas": datos.get("tachadas")}

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        sin_nombre = next((i for i in datos["insumos"] if i.get("otro_nombre")), None)
        dicho = next((e["producto"] for e in extraido.get("insumos") or [] if e.get("producto")), None)
        if sin_nombre and dicho:                 # dijo cómo se llama el que no era nuevo
            datos = copy.deepcopy(datos)
            self._renombrar(next(i for i in datos["insumos"] if i.get("otro_nombre")), dicho)
        n, cambios = super().corregir(datos, extraido, referencia, texto=texto, campo=campo)
        if sin_nombre and dicho:
            cambios.append({"campo": "producto", "antes": sin_nombre["producto_dicho"], "despues": dicho})
        for e in extraido.get("insumos") or []:              # «la bolsa es de 50 kilos»
            de_estos = _los_dichos(n["insumos"], e["producto"]) if e.get("producto") else n["insumos"]
            en_envase = [i for i in de_estos if i.get("envase")]
            if e.get("envase_trae") and len(en_envase) == 1 and en_envase[0].get("envase_trae") != a_texto(e["envase_trae"]):
                cambios.append({"campo": "envase_trae", "antes": en_envase[0].get("envase_trae"), "despues": a_texto(e["envase_trae"])})
                en_envase[0]["envase_trae"] = a_texto(e["envase_trae"])
        dichos = mezcla_dicha(extraido)
        for clave, dicho in dichos.items():
            if dicho is not None and dicho != datos.get(clave):
                n[clave] = dicho
                cambios.append({"campo": clave, "antes": datos.get(clave), "despues": dicho})
        if dichos["tanque"] and dichos["caldo"] and not dichos["tachadas"]:
            n["tachadas"] = None                 # con los dos se calculan: las de antes ya no valen
        return n, cambios

    @staticmethod
    def _renombrar(insumo: dict, dicho: str) -> None:
        insumo.update(producto_dicho=dicho, otro_nombre=False)

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        n = copy.deepcopy(datos)
        if campo in _LITROS:
            litros = numero_suelto(texto, rf"\b(?:{_LITROS[campo]}|{datos['equipo']})\b")
            return {**n, campo: a_texto(litros)} if litros is not None else None
        if campo == "tachadas":
            dichas = leer_tachadas(texto)
            return {**n, "tachadas": dichas} if dichas else None
        m = _INSUMO.fullmatch(campo)
        insumo, que = (n["insumos"][int(m.group(1))], m.group(2)) if m else (None, None)
        if que == "nuevo":
            es_nuevo = si_o_no(texto)
            if es_nuevo is None:
                return None
            if es_nuevo:
                insumo["nuevo"]["confirmado"] = True
            else:
                insumo.update(nuevo=None, otro_nombre=True)
            return n
        if que in ("dosis", "forma") and (dicha := por_tachada_dicha(texto)):
            _poner_cantidad(insumo, dicha)
            return n
        if que == "forma":
            t, k = normalizar(texto), elegido(texto, 3)
            if k is None:
                k = 0 if _ES_POR_HA.fullmatch(t) else 1 if _SOLO_POR_TACHADA.fullmatch(t) else 2 if _ES_TOTAL.fullmatch(t) else None
            if k is None:
                return super().respuesta_directa(datos, campo, texto, referencia)
            cuanto = insumo["dosis_ha"]
            insumo.pop("sin_aclarar", None)
            insumo.update({"dosis_ha": None, ("dosis_ha", "por_tachada", "cantidad")[k]: cuanto})
            return n
        if que == "envase":
            trae = numero_suelto(texto, _TRAE)
            return None if trae is None or trae <= 0 else insumo.update(envase_trae=a_texto(trae)) or n
        if insumo and que is None and insumo.get("otro_nombre"):
            if len(texto.split()) > 5:
                return None
            self._renombrar(insumo, texto.strip(" ."))
            return n
        directa = super().respuesta_directa(datos, campo, texto, referencia)
        if directa is None and que == "dosis":   # se preguntó por ha: «2,5» alcanza
            dosis = numero_suelto(texto, _DOSIS)
            if dosis is None:
                return None
            unidad = next((u for u, patron in _UNIDADES_DOSIS if re.search(rf"\b(?:{patron})\b", normalizar(texto))), None)
            insumo.update(dosis_ha=a_texto(dosis), cantidad=None, unidad=unidad or insumo.get("unidad"))
            return n
        if directa is not None and insumo and que != "dosis":
            nuevo = directa["insumos"][int(m.group(1))].get("nuevo")
            if nuevo:                            # eligió «crearlo nuevo», o dijo qué es
                nuevo["confirmado"] = True
        return directa

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("equipo") not in op.EQUIPOS:
            datos["equipo"] = "mosquito"
        revision = (self._resolver_lote(conn, datos) or self._copiar_de_otra(conn, datos) or self._faltantes(datos)
                    or (Revision(falta="insumos") if not datos["insumos"] else None)
                    or (Revision(falta="cantidad_suelta") if datos.get("cantidad_suelta") else None)
                    or self._sin_nombre(datos)
                    or self._con_opciones(self._resolver_insumos(conn, datos)) or self._resolver_nuevos(conn, datos)
                    or self._confirmar_nuevos(datos) or self._envases(conn, datos)
                    or (Revision(falta="tachadas") if not datos.get("tachadas") and None in self._litros(conn, datos).values()
                        else None))
        if revision is not None:
            return revision
        if datos.get("lotes"):                   # lo que falta es de cada lote: se mira al separarlos
            return Revision()
        try:
            with conn.transaction(force_rollback=True):
                op.cargar_orden(conn, self._orden(conn, datos, hoy))
        except ErrorValidacion as e:
            return self._revision_del_error(datos, e)
        return Revision()

    @staticmethod
    def _con_opciones(revision: Revision | None) -> Revision | None:
        if revision and (revision.falta or "").endswith(".forma"):
            return Revision(falta=revision.falta, opciones=[("ha", "Por ha"), ("tachada", "Por tachada"), ("total", "En total")])
        return revision

    @staticmethod
    def _envases(conn, datos: dict) -> Revision | None:
        """Cuánto trae cada bolsa o bidón: lo dicho o lo de la última orden con ese producto."""
        for n, i in enumerate(datos["insumos"]):
            if i.get("envase") and not i.get("envase_trae"):
                trae = op.lo_que_trae(conn, UUID(i["producto_id"]), i["envase"]) if i.get("producto_id") else None
                if trae is None:
                    return Revision(falta=f"insumo.{n}.envase")
                i["envase_trae"] = a_texto(trae)
        return None

    @staticmethod
    def _sin_nombre(datos: dict) -> Revision | None:
        return next((Revision(falta=f"insumo.{n}") for n, i in enumerate(datos["insumos"]) if i.get("otro_nombre")), None)

    @staticmethod
    def _confirmar_nuevos(datos: dict) -> Revision | None:
        return next((Revision(falta=f"insumo.{n}.nuevo", opciones=[("si", "Sí"), ("no", "No")])
                     for n, i in enumerate(datos["insumos"]) if i.get("nuevo") and not i["nuevo"].get("confirmado")), None)

    @staticmethod
    def _litros(conn, datos: dict) -> dict[str, object]:
        """El tanque y el caldo de esta orden: los que se dijeron o, si no, los que cargó el dueño para ese equipo. Con las
        tachadas dichas van solo los dichos: lo demás lo pone la operación, y pueden faltar."""
        propio = None if datos.get("tachadas") else op.equipos(conn).get(datos["equipo"])
        return {"tanque": datos.get("tanque") or (propio and propio.tanque_l),
                "caldo": datos.get("caldo") or (propio and propio.caldo_l_ha)}

    def _orden(self, conn, datos: dict, hoy: date) -> op.DatosOrden:
        nuevos = self._crear_nuevos(conn, datos)
        ha, insumos = Decimal(datos["ha"]), []
        for n, i in enumerate(datos["insumos"]):
            _, factor = _CONVERSION.get(i.get("unidad"), (None, Decimal(1)))
            producto = nuevos.get(n) or _uuid(i.get("producto_id"))
            if i.get("por_tachada"):
                insumos.append(op.preparar_insumo(
                    n, producto, None if producto else _uuid(i.get("catalogo_id")), por_tachada=Decimal(i["por_tachada"]) * factor,
                    envase=i.get("envase"), envase_trae=i.get("envase_trae") if i.get("envase") else None))
                continue
            dosis = Decimal(i["dosis_ha"] or i["cantidad"]) * (Decimal(i["envase_trae"]) if i.get("envase") else 1)
            if i["dosis_ha"] is None and ha > 0:                      # dijo el total
                dosis /= ha
            insumos.append(op.preparar_insumo(n, producto, None if producto else _uuid(i.get("catalogo_id")), dosis * factor))
        return op.preparar_orden(hoy=hoy, lote_id=UUID(datos["lote_id"]), ha=ha, equipo=datos["equipo"],
                                 **self._litros(conn, datos), insumos=insumos,
                                 tachadas=[(t["cantidad"], t["ha"]) for t in datos.get("tachadas") or []])

    def _revision_del_error(self, datos: dict, e: ErrorValidacion) -> Revision:
        dosis = re.fullmatch(r"insumos\.(\d+)\.(?:dosis_ha|por_tachada)", e.campo or "")
        return Revision(falta=f"insumo.{dosis.group(1)}.dosis" if dosis else e.campo if e.campo in ("ha", "tanque", "caldo", "tachadas")
                        else "bloqueo", error=str(e))

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        m = _INSUMO.fullmatch(falta or "")
        insumo = datos["insumos"][int(m.group(1))] if m else {}
        if falta == "lote":
            texto = "¿Para qué lote es?" + "".join(f"\n{k}. {o['nombre']}" for k, o in enumerate(datos.get("opciones_lote") or [], 1))
        elif falta == "ha":
            texto = "¿Cuántas ha son?"
        elif falta == "insumos":
            texto = "¿Qué productos lleva y con qué dosis por ha?"
        elif falta == "tachadas":
            texto = "¿De cuántas ha es cada tachada? Por ejemplo: «2 de 55» o «2 de 50 y una de 10»."
        elif falta == "tanque":
            texto = f"¿De cuántos litros es el tanque del {datos['equipo']}?"
        elif falta == "caldo":
            texto = "¿Cuántos litros de caldo por ha?"
        elif m and m.group(2) == "dosis":
            unidad = insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
            texto = f"¿Qué dosis de {_nombre_insumo(insumo)} por ha?" + (
                f" Decímela en {prod_bot.EN_UNIDAD[unidad]}." if unidad in prod_bot.EN_UNIDAD else "")
        elif m and m.group(2) == "forma":
            unidad = insumo.get("unidad") or insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
            cuanto = Decimal(insumo["dosis_ha"])
            if insumo.get("envase"):
                unidad = op.ENVASES[insumo["envase"]][0 if cuanto == 1 else 1]
            texto = f"{fmt_numero(cuanto, 4)} {unidad} de {_nombre_insumo(insumo)}: ¿por ha, por tachada o en total?"
        elif m and m.group(2) == "envase":
            unidad = insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
            el = {"bolsa": "la bolsa", "bidon": "el bidón"}[insumo["envase"]]
            texto = f"¿De cuántos {prod_bot.EN_UNIDAD.get(unidad, 'kilos')} es {el} de {_nombre_insumo(insumo)}?"
        elif m and m.group(2) == "nuevo":
            nuevo = insumo["nuevo"]
            como = nuevo["categoria"] if nuevo["categoria"] != "otro" else "producto"
            texto = (f"«{nuevo['nombre']}» no está entre tus productos ni en el catálogo. ¿Lo agrego como {como}, en "
                     f"{prod_bot.EN_UNIDAD[nuevo['unidad']]}?")
        else:
            return super().pregunta(datos, revision)
        return f"{revision.error} {texto}" if revision.error else texto

    # Guardarla ---------------------------------------------------------------------------------------------------

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        sin_tanque = datos["equipo"] not in op.equipos(conn)
        orden_id = op.cargar_orden(conn, self._orden(conn, datos, hoy))
        o = op.obtener_orden(conn, orden_id)
        datos.update(tachadas_solas=not o.tachadas_ha and not datos.get("tanque") and not datos.get("caldo"), reemplaza_a=datos.get("orden"), orden=o.nombre, numero=o.numero,
                     tanque_guardado=sin_tanque and o.equipo in op.equipos(conn))
        return orden_id

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_orden(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        lotes = datos.get("lotes")
        partes = [f"{len(lotes)} lotes ({', '.join(o['nombre'] for o in lotes)})" if lotes
                  else datos.get("lote_nombre") or datos.get("lote_dicho") or "lote sin definir"]
        if datos.get("ha"):
            partes.append(f"{fmt_numero(datos['ha'])} ha")
        if datos.get("equipo"):
            partes.append(f"con {datos['equipo']}")
        return ", ".join(partes) + (f" ({datos['orden']})" if datos.get("orden") else "")
