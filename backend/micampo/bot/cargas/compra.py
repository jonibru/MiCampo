"""Compras de insumos por el bot (RF-03 a RF-07, RN-01, RN-04, RN-16; RB-07, RB-08, RB-18, RB-19, RB-26, RB-28,
RB-29; HU-13).

"Compré 200 litros de glifosato a 4,5 dólares el litro." Las reglas son las del panel (preparar_compra,
revisar_compra y cargar_compra); acá se arma el borrador, se resuelven los productos por nombre y se pregunta lo que
falta. El precio es opcional (RN-04): no se pregunta. Va por unidad o total, en dólares salvo que se digan pesos; en
pesos la base usa el tipo de cambio actual (RN-16).

Los productos se resuelven como en la labor (micampo/bot/cargas/productos.py): del establecimiento, del catálogo
(se agrega al cargar, RB-19) o nuevos, creados en la misma transacción (RB-28, HU-13). Un producto nuevo se crea
sin precio; si la compra trae precio, su promedio pasa a ser ese (RN-04). Una semilla nueva necesita su cultivo
(se deduce de lo dicho o se pregunta) y toma el peso por bolsa típico del cultivo en el catálogo.

Se compra también lo que no va en una labor (pedido del 26/12/2026): silobolsas, repuestos y otros, que pueden ir por
unidad. Un repuesto nuevo necesita además su modelo y, si es una cubierta, el rodado (RF-19); el tipo sale del nombre.

Antes del Sí la compra se carga en un punto de guardado y se deshace: así se ven los errores de la base y los avisos
de precio (RB-29). Al encargado sin costos se le repite lo que dijo (cantidades y el precio dicho), nunca lo
calculado (RB-18; decisión del 6/12/2026): el aviso de precio raro le llega sin la referencia.

IVA (pedido del 26/12/2026): si el establecimiento lo tiene prendido, los precios van sin IVA salvo que se diga «con IVA», y
la confirmación lo suma una sola vez, al final. Si está apagado no se nombra y el precio se toma como se dijo.

Una compra también puede venir de la foto o el PDF de una factura (28/12/2026, ver factura.py): el borrador es el mismo, con
"factura" además. La confirmación dice qué factura es, lo que no cierra y si ya estaba cargada.

Datos del borrador (números como texto, ids como texto):
    {"fecha", "fecha_dicha", "moneda": "USD" | "ARS" | None, "proveedor", "iva": "incluido" | "aparte" | None,
     "factura": {"comprobante", "cuit", "total", "moneda", "avisos"}, solo si vino de una; con
                "tipo_cambio" y "total_en_dolares" si estaba en pesos y se paga en dólares (si se carga en dólares, la
                compra guarda el total en pesos y ese cambio, RN-01),
     "items": [{"producto_dicho", "cantidad", "unidad": dicha ("l", "cc", "kg", "g", "t", "bolsa", "unidad", "m") | None,
                "precio", "precio_por": "unidad" | "total" | None,
                "precio_unidad": la del precio, que puede ser otra («5000 kilos a 30 la tonelada»), "otra" si no se sabe
                pasar o None si no se dijo,
                "precio_original": {"importe", "moneda"} del papel o de lo dicho, si se pasó a otra moneda: "precio" se
                recalcula siempre desde ahí, para no perder centavos al ir y volver; None si no,
                "categoria", "cultivo_dicho", "kg_por_bolsa",
                "pedir_en_pesos": true si hay que preguntar el precio en pesos (ver _sin_su_cambio),
                "cantidad_dudosa": true si se corrigió sin decir la unidad («eran 6», después de 5 toneladas),
                + lo que agrega la resolución del producto (ver productos.py)}]}
"""
import copy
import re
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas import concentraciones
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import (a_texto, cantidad_con_unidad, del_borrador, elegido, en_moneda, fmt_numero,
                                      fmt_plata, iva_dicho, lineas_iva, lo_que_distingue)
from micampo.bot.cargas.variedades import unir_partidas
from micampo.bot.textos import LA_CARGO, duda, normalizar
from micampo.fechas import fecha_local, formatear_fecha, nota_fecha, resolver_fecha
from micampo.lector.controles import con_guiones
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import compras as op
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.iva import iva_prendido
from micampo.operaciones.productos import (SE_SUMAN, crear_producto, los_mismos, nombre_si_ya_estaba,
                                           obtener_producto)
from micampo.operaciones.valores import listar_cultivos

UNIDADES_DICHAS = ("l", "cc", "kg", "g", "t", "bolsa", "unidad", "m")
# Nadie dice un precio por cc o por gramo sin aclararlo: «500 gramos a 20» es una duda.
_SIN_PRECIO_PROPIO = ("cc", "g")
_CAMPO = r"item\.(\d+)(?:\.(categoria|unidad|cantidad|cultivo|parecido|modelo|rodado))?"
# «silobolsas», «bolsas silo»: lo que empieza así es una silobolsa aunque el modelo no lo diga.
_SILOBOLSA = re.compile(r"(silo ?bolsas?|silo ?bags?|bolsas? (de )?silo)\b")
_TIPO_REPUESTO = (("filtro", r"filtros?"), ("correa", r"correas?"), ("cubierta", r"cubiertas?|neumaticos?|gomas?"))
# Lo que se dice antes del modelo («es para el John Deere»): no es parte del modelo.
_ANTES_DEL_MODELO = re.compile(r"^\s*(?:(?:el\s+)?modelo\s+(?:es\s+)?|(?:es|son)\s+)?(?:(?:para|de|del)\s+)?"
                               r"(?:(?:el|la|los|las|un|una)\s+)?", re.IGNORECASE)
MAX_PALABRAS_MODELO = 8
SIN_EL_CAMBIO = ("Me falta el cambio de la factura y no la puedo cargar en dólares ni tomar un precio en dólares. Cancelá esta y "
                 "mandámela de nuevo, o decime «en pesos».")
_CONVERSION = {"cc": ("l", Decimal("0.001")), "g": ("kg", Decimal("0.001")), "t": ("kg", Decimal("1000"))}
_CANTIDAD = "son|fueron|eran|compre|compramos|de"
_CAMPO_DEL_ERROR = re.compile(r"items\.(\d+)\.(cantidad|precio_unitario|producto)")
_EN = {"l": "litros", "kg": "kilos", "bolsa": "bolsas", "unidad": "unidades", "m": "metros"}
_POR = {**prod_bot.POR, "cc": "cc", "g": "gramo", "t": "tonelada"}
_POR_UNIDAD = {"l": "el litro", "kg": "el kilo", "bolsa": "la bolsa", "unidad": "la unidad", "m": "el metro",
               "cc": "el cc", "g": "el gramo", "t": "la tonelada"}


def _moneda(valor) -> str | None:
    return valor if valor in ("ARS", "USD") else None


def _unidades_dichas(e: dict, con_precio: bool) -> tuple[str | None, str | None]:
    """La unidad de la cantidad y la del precio, cada una la suya: «5000 kilos a 30 la tonelada». El precio sin unidad
    («200 litros a 4,5») va por la de la cantidad. La cantidad sin unidad toma la del precio («200 a 5 el litro»), salvo
    que haya que convertirla: «5 a 30 la tonelada» pueden ser kilos o toneladas y se pregunta."""
    unidad = e.get("unidad") if e.get("unidad") in UNIDADES_DICHAS else None
    por = e.get("precio_por")
    if not con_precio or por == "total":
        return unidad, None
    if por not in (*UNIDADES_DICHAS, "otra") or por == "unidad":
        return unidad, None if unidad in _SIN_PRECIO_PROPIO else unidad
    if unidad is None and por != "otra" and (por not in _CONVERSION or e.get("cantidad") is None):
        unidad = por
    return unidad, por


def _item(e: dict) -> dict:
    precio = a_texto(e.get("precio"))
    unidad, precio_unidad = _unidades_dichas(e, precio is not None)
    categoria = e.get("categoria") if e.get("categoria") in prod_bot.CATEGORIAS_COMPRA else None
    if categoria in (None, "otro") and _SILOBOLSA.match(normalizar(e.get("producto") or "")):
        categoria = "silobolsa"
    return {"producto_dicho": e.get("producto"), "principio_activo": e.get("principio_activo"),
            "de_factura": bool(e.get("de_factura")), "en_compra": True, "cantidad": a_texto(e.get("cantidad")),
            "unidad": unidad, "precio": precio,
            "precio_por": None if precio is None else "total" if e.get("precio_por") == "total" else "unidad",
            "precio_unidad": precio_unidad, "precio_original": e.get("precio_original"),
            "categoria": categoria,
            "cultivo_dicho": e.get("cultivo"), "kg_por_bolsa": a_texto(e.get("kg_por_bolsa")),
            "producto_id": None, "catalogo_id": None, "nombre": None, "unidad_producto": None, "cultivo_id": None,
            "precio_usd": None, "opciones": None, "ofrecer_nuevo": False, "nuevo": None}


def _mismo(item: dict, dicho: str) -> bool:
    d = normalizar(dicho)
    return bool(d) and (d == normalizar(item.get("producto_dicho") or "")
                        or normalizar(item.get("nombre") or "").startswith(d))


def _unidad(item: dict) -> str | None:
    """La unidad en que se cuenta el producto (la del producto, o la del nuevo)."""
    return item.get("unidad_producto") or (item.get("nuevo") or {}).get("unidad")


def _en_base(item: dict) -> tuple[Decimal | None, str | None, Decimal]:
    """La cantidad dicha en litros o kilos (800 cc son 0,8 l; 2 t son 2000 kg), la unidad y el factor. Las bolsas van
    enteras, para arriba (decisión del 17/12/2026): 10,5 bolsas se confirman y se guardan como 11, y un precio dicho
    en total se reparte entre las 11, así el total no cambia."""
    cantidad = del_borrador(item.get("cantidad"))
    if cantidad is not None and _unidad(item) == "bolsa":
        cantidad = cantidad.to_integral_value(ROUND_CEILING)
    unidad = item.get("unidad")
    categoria = item.get("categoria_producto") or (item.get("nuevo") or {}).get("categoria")
    if unidad == "bolsa" and categoria == "silobolsa":          # «10 bolsas silo» son 10 unidades
        unidad = "unidad"
    if unidad in _CONVERSION:
        unidad, factor = _CONVERSION[unidad]
        return (None if cantidad is None else cantidad * factor), unidad, factor
    return cantidad, unidad, Decimal(1)


def _precio_unitario(item: dict) -> Decimal | None:
    """El precio por unidad del producto, en la moneda de la compra: el dicho por unidad, o el total dividido."""
    precio = del_borrador(item.get("precio"))
    if precio is None:
        return None
    if item.get("precio_por") == "total":
        cantidad, _, _ = _en_base(item)
        return (precio / cantidad).quantize(op.PASO_PRECIO, ROUND_HALF_UP) if cantidad else None
    _, factor = _CONVERSION.get(_unidad_del_precio(item), (None, Decimal(1)))
    return precio / factor                       # el precio por cc es mil veces el del litro


def _unidad_del_precio(item: dict) -> str | None:
    """La unidad en que se dijo el precio, aunque la cantidad se haya dicho en otra: «30 la tonelada», «5000 kilos». Un
    borrador de antes de este dato no la tiene: es la de la cantidad."""
    return item["precio_unidad"] if "precio_unidad" in item else item.get("unidad")


def _cantidad_dudosa(item: dict) -> bool:
    """«5 de urea a 30 la tonelada», o «eran 6» después de 5 toneladas: no se sabe si son kilos o toneladas."""
    if item.get("cantidad_dudosa"):
        return True
    en_base = _CONVERSION.get(_unidad_del_precio(item), (None,))[0]
    return (item.get("precio") is not None and item.get("precio_por") != "total" and item.get("cantidad") is not None
            and item.get("unidad") is None and en_base is not None and en_base == _unidad(item))


def _precio_en_otra_unidad(item: dict) -> str | None:
    """El error si el precio se dijo por algo que no se puede pasar a la unidad del producto («2 el kilo» de un alambre en
    metros), o si no se sabe por qué unidad es («a 30» y después «5 toneladas»). «Cada uno» vale para cualquiera."""
    if item.get("precio") is None or item.get("precio_por") == "total":
        return None
    dicha, suya = _unidad_del_precio(item), _unidad(item)
    nombre = item.get("nombre") or (item.get("nuevo") or {}).get("nombre")
    if dicha == "otra" or (dicha is None and item.get("unidad") in _CONVERSION):
        return f"No me quedó claro por qué unidad es el precio de {nombre}. Decime el precio por {_POR[suya]}."
    en_base = _CONVERSION.get(dicha, (dicha,))[0]
    if en_base in (None, "unidad", suya) or (en_base == "bolsa" and suya == "unidad"):     # la bolsa de una silobolsa
        return None
    return (f"El precio de {nombre} lo dijiste por {_POR[dicha]} y se cuenta en {_EN[suya]}. "
            f"Decime el precio por {_POR[suya]}.")


def _nuevo(item: dict) -> dict:
    """RB-28: el producto nuevo con lo que se deduce de lo dicho; lo que falte se pregunta."""
    categoria = item.get("categoria")
    return {"nombre": prod_bot.nombre_nuevo(item), "categoria": categoria, "en_compra": True,
            "unidad": prod_bot.unidad_nuevo(categoria, prod_bot.unidad_dicha(item)), "tipo_repuesto": None, "modelo": None,
            "rodado": None,
            "kg_por_bolsa": item.get("kg_por_bolsa"), "cultivo_id": None, "cultivo_nombre": None,
            "kg_tipico": False}


def _cultivo_dicho(dicho: str, cultivos: list):
    """El cultivo de la lista que se nombró, también «de cebada» o «es semilla de maíz». None si no es ninguno."""
    clave = lo_que_distingue(dicho) - {"semilla", "semillas", "cultivo", "son"}
    return next((c for c in cultivos if lo_que_distingue(c.nombre) == clave), None)


def _linea_factura(datos: dict) -> str:
    """Qué factura es y su total, para compararla con el papel."""
    factura = datos["factura"]
    linea = f"Factura {factura.get('comprobante') or 'sin número legible'}"
    if factura.get("cuit"):
        linea += f", CUIT {con_guiones(factura['cuit'])}"
    if factura.get("total") is not None:
        linea += f". Total del papel, con impuestos: {fmt_plata(factura['total'], factura.get('moneda') or 'ARS')}"
    if factura.get("tipo_cambio") and datos.get("moneda") == "USD":
        linea += (f". Se paga en dólares: la cargo en dólares al cambio de la factura, {fmt_plata(factura['tipo_cambio'], 'ARS')} "
                  f"({fmt_plata(factura['total_en_dolares'], 'USD')} con impuestos)")
    return linea + "."


def _sin_su_cambio(datos: dict) -> bool:
    """La factura de un borrador (o de una compra ya cargada) que la primera versión, del 28/12/2026, pasó a pesos: se le borró el
    cambio del papel y quedó el total en dólares. No se puede pasar nada de una moneda a la otra. Una factura que nunca trajo un
    cambio que cierre no tiene ninguno de los dos."""
    factura = datos.get("factura") or {}
    return factura.get("total_en_dolares") is not None and not factura.get("tipo_cambio")


def _rechaza_dolares(datos: dict) -> bool:
    """En dólares, esa factura tendría los pesos como si fueran dólares: no se carga, ni se toma el precio que se diga."""
    return datos.get("moneda") == "USD" and _sin_su_cambio(datos)


def _cambiar_moneda(datos: dict, moneda: str) -> None:
    """«Cargala en pesos», «mejor en dólares». En una factura en pesos que se paga en dólares los importes también se pasan, con
    el cambio del papel y siempre desde el original de cada uno: ir y volver da lo mismo. En las demás cargas no hay nada que
    pasar: es la moneda de los precios dichos."""
    antes, datos["moneda"] = datos.get("moneda"), moneda
    if antes == moneda:
        return
    cambio = del_borrador((datos.get("factura") or {}).get("tipo_cambio"))
    if not cambio and not _sin_su_cambio(datos):
        return
    for item in datos["items"]:
        if item.get("precio") is None:
            continue
        original = item.get("precio_original")
        if not cambio and original is None and moneda == "ARS":
            # Lo dejó en dólares la primera versión: pueden ser dólares, o los pesos sin pasar. No se adivina.
            item.update(precio=None, precio_por=None, precio_unidad=None, pedir_en_pesos=True)
            continue
        original = item["precio_original"] = original or {"importe": item["precio"], "moneda": antes}
        if original["moneda"] == moneda:
            item["precio"] = original["importe"]
        elif cambio:
            paso = Decimal("0.01") if item["precio_por"] == "total" else op.PASO_PRECIO
            item["precio"] = a_texto(en_moneda(del_borrador(original["importe"]), moneda, cambio, paso).normalize())


def _original(datos: dict) -> op.MontoOriginal | None:
    """RN-01: el total en pesos y el cambio de una factura que se carga en dólares. Son los del papel: no cambian si se corrige
    un producto. En pesos no van: ahí el original es la compra."""
    factura = datos.get("factura") or {}
    if datos.get("moneda") != "USD" or not factura.get("tipo_cambio"):
        return None
    return op.MontoOriginal(del_borrador(factura["total"]), del_borrador(factura["tipo_cambio"]))


def _como_queda(nuevo: dict) -> str:
    """Cómo se va a guardar un producto nuevo, para la confirmación."""
    categoria = nuevo["categoria"]
    if categoria == "semilla":
        return (f"semilla de {nuevo['cultivo_nombre']}, en bolsas de {fmt_numero(nuevo['kg_por_bolsa'])} kg"
                f"{' (el peso típico)' if nuevo.get('kg_tipico') else ''}")
    if categoria == "repuesto":
        tipo = "" if nuevo["tipo_repuesto"] == "otro" else f" ({nuevo['tipo_repuesto']})"
        rodado = f", rodado {nuevo['rodado']}" if nuevo["tipo_repuesto"] == "cubierta" else ""
        return f"repuesto{tipo}, modelo {nuevo['modelo']}{rodado}, por unidad"
    if categoria == "silobolsa":
        return "silobolsa, por unidad"
    como = "por unidad" if nuevo["unidad"] == "unidad" else f"en {_EN[nuevo['unidad']]}"
    return f"{categoria}, {como}"


class Compra:
    tipo = "compra"
    tabla = "compra"
    nombre = "la compra"
    titulo = "compra"
    ejemplo_correccion = "«eran 300 litros», «a 5 dólares el litro» o «fue ayer»"
    campos_si_no = frozenset()

    # Borrador ----------------------------------------------------------------------------------------------------

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        return {"fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
                "moneda": _moneda(extraido.get("moneda")), "proveedor": extraido.get("proveedor"),
                "iva": iva_dicho(extraido.get("iva")),
                "items": [_item(e) for e in extraido.get("items") or [] if e.get("producto")]}

    def de_productos(self, productos: list[dict], referencia: date) -> dict:
        """El borrador con esos productos ({"id", "nombre", "unidad"}) ya puestos; falta cuánto (aviso de compra, D6)."""
        datos = self.desde_extraccion({"items": [{"producto": p["nombre"]} for p in productos]}, referencia)
        for item, p in zip(datos["items"], productos, strict=True):
            prod_bot.elegir_producto(item, {"producto_id": p["id"], "catalogo_id": None, "nombre": p["nombre"],
                                            "unidad": p["unidad"], "cultivo_id": None})
        return datos

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n = copy.deepcopy(datos)
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            n["fecha_dicha"], n["fecha"] = extraido["fecha_dicha"], fecha.isoformat() if fecha else None
        if _moneda(extraido.get("moneda")):
            _cambiar_moneda(n, extraido["moneda"])
        if extraido.get("proveedor"):
            n["proveedor"] = extraido["proveedor"]
        if iva_dicho(extraido.get("iva")):
            n["iva"] = extraido["iva"]
        quitados = []
        for dicho in extraido.get("items_quitar") or []:
            quitados += [i for i in n["items"] if _mismo(i, dicho)]
            n["items"] = [i for i in n["items"] if not _mismo(i, dicho)]
        for e in extraido.get("items") or []:
            if not e.get("producto"):
                continue
            rechazado = e.get("precio") is not None and _rechaza_dolares(n)
            if rechazado:                               # ni el precio ni su unidad: después no puede pasar por pesos
                e = {k: v for k, v in e.items() if k not in ("precio", "precio_por")}
            nuevo = _item(e)
            prod_bot.heredar_rechazado(nuevo, quitados, (("cantidad", "unidad"),
                                                         ("precio", "precio_por", "precio_unidad", "precio_original"),
                                                         ("categoria",)))
            actual = next((i for i in n["items"] if _mismo(i, e["producto"])), None) \
                or prod_bot.elegir_entre_opciones(n["items"], e["producto"]) \
                or prod_bot.cambiar_concentracion(n["items"], e["producto"], texto)
            if rechazado and (actual or nuevo).get("precio") is None:
                (actual or nuevo)["pedir_en_pesos"] = True
            if actual is None:
                n["items"].append(nuevo)
                continue
            if nuevo["cantidad"] is not None:
                # Contestó cuánto: sin unidad, es en la que se le preguntó. Si no se le preguntó y venía en otra que la del
                # producto («eran 6», después de 5 toneladas), se pregunta.
                preguntada = _unidad(actual) if (campo or "").endswith(".cantidad") else None
                venia_en_otra = actual.pop("cantidad_dudosa", False) or actual["unidad"] in _CONVERSION
                if nuevo["unidad"] is None and preguntada is None and venia_en_otra:
                    actual["cantidad_dudosa"] = True
                actual["cantidad"], actual["unidad"] = nuevo["cantidad"], nuevo["unidad"] or preguntada
            elif nuevo["unidad"] is not None and (nuevo["precio"] is None or actual["cantidad"] is None):
                actual["unidad"] = nuevo["unidad"]      # con un precio, la unidad es del precio: «a 30 la tonelada»
            if nuevo["precio"] is not None:
                # Un precio solo («a 35») va por la unidad de antes, o por la que se le pidió si esa no servía. El primero
                # va por la de la cantidad, salvo que sean gramos o cc: ahí se pregunta.
                antes = _unidad(actual) if campo == "bloqueo" and _precio_en_otra_unidad(actual) \
                    else _unidad_del_precio(actual)
                de_la_cantidad = None if actual["unidad"] in _SIN_PRECIO_PROPIO else actual["unidad"]
                nuevo["precio_unidad"] = nuevo["precio_unidad"] or antes or de_la_cantidad
                actual.update({c: nuevo[c] for c in ("precio", "precio_por", "precio_unidad", "precio_original")})
                actual.pop("pedir_en_pesos", None)
            for clave in ("categoria", "kg_por_bolsa", "cultivo_dicho"):       # del producto nuevo (RB-28)
                if nuevo[clave] is not None:
                    actual[clave] = nuevo[clave]
                    if actual.get("nuevo"):
                        if clave == "cultivo_dicho":
                            actual["nuevo"].update(cultivo_id=None, cultivo_nombre=None)
                        else:
                            actual["nuevo"][clave] = nuevo[clave]
                        if clave == "categoria":
                            actual["nuevo"]["unidad"] = prod_bot.unidad_nuevo(
                                nuevo[clave], prod_bot.unidad_dicha(actual))
        claves = ("fecha", "moneda", "proveedor", "iva", "items")
        cambios = [{"campo": c, "antes": datos.get(c), "despues": n.get(c)} for c in claves if n.get(c) != datos.get(c)]
        return n, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        n = copy.deepcopy(datos)
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**n, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        m = re.fullmatch(_CAMPO, campo)
        if not m:
            return None
        item, que = n["items"][int(m.group(1))], m.group(2)
        if que == "cantidad":
            dicha = cantidad_con_unidad(texto, _CANTIDAD, UNIDADES_DICHAS)
            if dicha is None:
                return None
            item.setdefault("precio_unidad", item.get("unidad"))           # la del precio no cambia
            # Sin unidad, es en la que se le preguntó; otra que no va se vuelve a preguntar.
            item["cantidad"], item["unidad"] = a_texto(dicha[0]), dicha[1] or _unidad(item)
            item.pop("cantidad_dudosa", None)
            return n
        if que in ("modelo", "rodado"):
            dicho = (_ANTES_DEL_MODELO.sub("", texto) if que == "modelo" else texto).strip(" .,;:!¡¿?«»\"")
            if not dicho or len(dicho.split()) > MAX_PALABRAS_MODELO:
                return None
            item["nuevo"][que] = dicho
            return n
        if que == "cultivo":
            cultivos = item["nuevo"].get("cultivos") or []            # la lista que se le mostró
            k = elegido(texto, len(cultivos))
            if k is None and (len(texto.split()) > 3 or duda(texto)):     # «creo que cebada»: lo lee el modelo
                return None
            item["cultivo_dicho"] = texto.strip() if k is None else cultivos[k]
            item["nuevo"].update(cultivo_id=None, cultivo_nombre=None)
            return n
        varios = concentraciones.juntos(n["items"], int(m.group(1))) if que is None else {}
        if varios:
            return n if concentraciones.responder(n["items"], varios, texto) else None
        return n if prod_bot.responder(item, que, texto, _nuevo) else None

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if not datos["items"]:
            return Revision(falta="items")
        unir_partidas(conn, datos["items"])                    # «60 y 62» es la 60i62, como en una siembra
        revision = self._resolver_items(conn, datos)
        if revision is not None:
            return revision
        try:
            resultado = []
            with conn.transaction() as punto:      # se prueba y se deshace: los productos nuevos y la compra
                resultado.append(op.revisar_compra(conn, self._preparar(conn, datos, hoy)))
                raise psycopg.Rollback(punto)
        except ErrorValidacion as e:
            return self._revision_del_error(e)
        compra, avisos = resultado[0]
        factura = datos.get("factura") or {}
        de_la_factura = list(factura.get("avisos") or [])
        if (factura.get("comprobante") or "").startswith("C ") and compra.iva is not None and compra.iva.lineas:
            de_la_factura.append("Es una factura C, que no lleva IVA: el que sumo arriba es una estimación y no está en el papel.")
        cargada = op.fecha_de_carga(conn, factura.get("comprobante"), factura.get("cuit"))
        if cargada is not None:
            de_la_factura.append(f"Ojo: esta factura ya está cargada, desde el {formatear_fecha(fecha_local(cargada))}.")
        costos = ve_costos(conn)
        # Si en el mismo mensaje se arma una bolsa, su uso va al precio posterior a esta compra.
        for item, cargado in zip(datos["items"], compra.items, strict=True):
            if (item.get("categoria_producto") or (item.get("nuevo") or {}).get("categoria")) == "silobolsa":
                item["precio_vacia_usd"] = a_texto(cargado.precio_promedio_usd) if costos else None
        return Revision(avisos=de_la_factura +
                        [a.texto if costos else f"Ojo: el precio de {a.producto} se aleja mucho de lo habitual."
                         for a in avisos],
                        detalle=self._detalle(compra, datos, costos))

    def _resolver_items(self, conn, datos: dict) -> Revision | None:
        for n, item in enumerate(datos["items"]):
            if prod_bot.resolver(conn, item, _nuevo):            # RB-19, RB-26, RB-28
                concentraciones.buscar_los_que_siguen(conn, datos["items"], n, _nuevo)
                return Revision(falta=prod_bot.campo_eleccion(f"item.{n}", item))
            nuevo = item.get("nuevo")
            if nuevo is not None:
                revision = self._completar_nuevo(conn, n, item, nuevo)
                if revision is not None:
                    return revision
                if self._es_mas_de_uno(conn, item, nuevo):
                    return Revision(falta=f"item.{n}")
            cantidad, unidad, _ = _en_base(item)
            nombre = item.get("nombre") or (nuevo or {}).get("nombre")
            if cantidad is None:
                return Revision(falta=f"item.{n}.cantidad")
            if unidad is not None and unidad != _unidad(item):
                # Dijo litros de algo que va en kilos, o kilos de semilla que va en bolsas: se pregunta en la suya.
                return Revision(falta=f"item.{n}.cantidad",
                                error=f"{nombre} se cuenta en {_EN[_unidad(item)]}.")
            if _cantidad_dudosa(item):
                return Revision(falta=f"item.{n}.cantidad", error="No me quedó claro en qué unidad es la cantidad.")
            error = _precio_en_otra_unidad(item)
            if error:
                return Revision(falta="bloqueo", error=error)
        return None

    @staticmethod
    def _es_mas_de_uno(conn, item: dict, nuevo: dict) -> bool:
        """Si lo que se iba a crear ya está y puede ser más de uno de los propios: se pregunta a cuál se suma."""
        if nuevo["categoria"] not in SE_SUMAN:
            return False
        iguales = [i for i, _, unidad in los_mismos(conn, nuevo["categoria"], nuevo["nombre"], nuevo.get("modelo"),
                                                    nuevo.get("rodado")) if unidad == nuevo["unidad"]]
        if len(iguales) < 2:
            return False
        item.update(nuevo=None, ofrecer_nuevo=False,
                    opciones=prod_bot.como_opciones([obtener_producto(conn, i) for i in iguales]))
        return True

    @staticmethod
    def _completar_nuevo(conn, n: int, item: dict, nuevo: dict) -> Revision | None:
        """Categoría, unidad y, en semillas, cultivo y kg por bolsa (el típico del cultivo, sin preguntarlo)."""
        if nuevo.get("categoria") is None:
            return Revision(falta=f"item.{n}.categoria")
        if nuevo.get("unidad") is None:
            return Revision(falta=f"item.{n}.unidad")
        if nuevo["categoria"] == "repuesto":
            dicho = normalizar(nuevo["nombre"])
            nuevo["tipo_repuesto"] = next(
                (t for t, patron in _TIPO_REPUESTO if re.search(rf"\b(?:{patron})\b", dicho)), "otro")
            if not nuevo.get("modelo"):
                return Revision(falta=f"item.{n}.modelo")
            if nuevo["tipo_repuesto"] == "cubierta" and not nuevo.get("rodado"):
                return Revision(falta=f"item.{n}.rodado")
        if nuevo["categoria"] != "semilla":
            return None
        if nuevo.get("cultivo_id") is None:
            cultivos = listar_cultivos(conn)
            dicho = item.get("cultivo_dicho")
            cultivo = _cultivo_dicho(dicho, cultivos) if dicho else None
            if cultivo is None:
                nuevo["cultivos"] = [c.nombre for c in cultivos]              # van numerados en la pregunta
                error = f"No conozco el cultivo «{dicho}»." if dicho else None
                return Revision(falta=f"item.{n}.cultivo", error=error)
            nuevo.update(cultivo_id=str(cultivo.id), cultivo_nombre=cultivo.nombre)
        if nuevo.get("kg_por_bolsa") is None:
            fila = conn.execute(
                "select kg_por_bolsa from catalogo_producto where activo and categoria = 'semilla' "
                "and cultivo_id = %s and kg_por_bolsa is not null "
                "group by kg_por_bolsa order by count(*) desc, kg_por_bolsa limit 1",
                (nuevo["cultivo_id"],)).fetchone()
            if fila is None:
                return Revision(falta="bloqueo", error=f"El catálogo no tiene el peso típico de la bolsa de "
                                                       f"{nuevo['cultivo_nombre']}.")
            nuevo["kg_por_bolsa"], nuevo["kg_tipico"] = format(fila[0], "f"), True
        return None

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        if falta == "fecha":
            texto = "¿Qué día fue la compra? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "items":
            texto = "¿Qué compraste y cuánto? Por ejemplo: «200 litros de glifosato»."
        elif falta == "bloqueo":
            texto = "Corregí el dato o cancelá la carga."
        else:
            m = re.fullmatch(_CAMPO, falta or "")
            item = datos["items"][int(m.group(1))] if m else {}
            que = m.group(2) if m else None
            nombre = item.get("nombre") or (item.get("nuevo") or {}).get("nombre") or item.get("producto_dicho")
            if que == "cantidad":
                unidad = _unidad(item)
                texto = f"¿Cuánto {nombre} compraste?" + (
                    f" Decime la cantidad en {_EN[unidad]}." if unidad else "")
            elif que == "cultivo":
                texto = f"¿De qué cultivo es la semilla {nombre}?" + "".join(
                    f"\n{k}. {c}" for k, c in enumerate(item["nuevo"].get("cultivos") or [], 1))
            elif que == "modelo":
                texto = f"¿De qué modelo o para qué máquina es «{nombre}»? Por ejemplo: «John Deere 5075»."
            elif que == "rodado":
                texto = f"¿Qué rodado es «{nombre}»? Por ejemplo: «18.4-34»."
            elif m and que is None and (varios := concentraciones.juntos(datos["items"], int(m.group(1)))):
                texto = concentraciones.pregunta(varios)
            else:
                texto = prod_bot.pregunta(item, que)
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"Compra: {self.resumen(datos)}."] + nota_fecha(datos) + revision.detalle + revision.avisos
        return "\n".join(lineas + [LA_CARGO])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        """Todo en la transacción del Sí: los productos nuevos (RB-28) y la compra."""
        return op.cargar_compra(conn, self._preparar(conn, datos, hoy))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_compra(conn, registro_id, motivo)

    @staticmethod
    def silobolsas(datos: dict) -> list[dict]:
        """Las silobolsas vacías que se compran: armar una en el mismo mensaje descuenta de estas (28/12/2026)."""
        vacias = []
        for item in datos["items"]:
            nuevo = item.get("nuevo") or {}
            nombre = nuevo.get("existe") or item.get("nombre") or nuevo.get("nombre")
            cantidad, _, _ = _en_base(item)
            if (item.get("categoria_producto") or nuevo.get("categoria")) == "silobolsa" and nombre and cantidad:
                vacias.append({"producto_id": item.get("producto_id"), "nombre": nombre, "cantidad": a_texto(cantidad),
                               "precio_usd": item.get("precio_vacia_usd")})
        return vacias

    def resumen(self, datos: dict) -> str:
        partes = []
        for item in datos["items"]:
            nuevo = item.get("nuevo") or {}
            nombre = item.get("nombre") or nuevo.get("existe") or nuevo.get("nombre") or item.get("producto_dicho")
            cantidad, unidad, _ = _en_base(item)
            unidad = unidad or _unidad(item)
            como = "unidad" if unidad == "unidad" and cantidad == 1 else prod_bot.UNIDAD_TEXTO.get(unidad, unidad or '')
            cuanto = f"{fmt_numero(cantidad)} {como}".strip() if cantidad is not None else "?"
            partes.append(f"{cuanto} de {prod_bot.con_equivalencia(item, nombre)}")
        que = ", ".join(partes[:-1]) + f" y {partes[-1]}" if len(partes) > 1 else (partes[0] if partes else "?")
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{que} el {fecha}"

    # Preparar ----------------------------------------------------------------------------------------------------

    @staticmethod
    def _preparar(conn, datos: dict, hoy: date) -> op.DatosCompra:
        """Crea los productos nuevos (sin precio, RB-28) en la transacción en curso y arma la compra."""
        if _rechaza_dolares(datos):
            raise ErrorValidacion(SIN_EL_CAMBIO, "bloqueo")
        for item in datos["items"]:
            if item.get("pedir_en_pesos"):
                nombre = item.get("nombre") or (item.get("nuevo") or {}).get("nombre")
                raise ErrorValidacion(f"Decime en pesos el precio de {nombre}, o cancelá esta y mandame la factura de nuevo.",
                                      "bloqueo")
        items = []
        for n, item in enumerate(datos["items"]):
            producto = UUID(item["producto_id"]) if item.get("producto_id") else None
            nuevo = item.get("nuevo")
            if nuevo is not None:
                try:
                    producto = crear_producto(conn, nombre=nuevo["nombre"], categoria=nuevo["categoria"],
                                              unidad=nuevo["unidad"],
                                              cultivo_id=UUID(nuevo["cultivo_id"]) if nuevo.get("cultivo_id") else None,
                                              kg_por_bolsa=nuevo.get("kg_por_bolsa"),
                                              tipo_repuesto=nuevo.get("tipo_repuesto"), modelo=nuevo.get("modelo"),
                                              rodado=nuevo.get("rodado"), sumar_si_existe=True)
                except ErrorValidacion as e:
                    raise ErrorValidacion(f"{nuevo['nombre']}: {e}", "bloqueo") from None
                nuevo["existe"] = nombre_si_ya_estaba(conn, producto)
            catalogo = None if producto else UUID(item["catalogo_id"])
            cantidad, _, _ = _en_base(item)
            items.append(op.preparar_item(n, producto, catalogo, cantidad, _precio_unitario(item)))
        factura = datos.get("factura") or {}
        return op.preparar_compra(hoy=hoy, fecha=date.fromisoformat(datos["fecha"]), moneda=datos.get("moneda"),
                                  proveedor=datos.get("proveedor"), items=items,
                                  con_iva=datos.get("iva") == "incluido" and iva_prendido(conn),
                                  comprobante=factura.get("comprobante"), proveedor_cuit=factura.get("cuit"),
                                  original=_original(datos))

    @staticmethod
    def _revision_del_error(e: ErrorValidacion) -> Revision:
        campo = e.campo or ""
        if campo == "fecha":
            return Revision(falta="fecha", error=str(e))
        m = _CAMPO_DEL_ERROR.fullmatch(campo)
        if m and m.group(2) == "cantidad":
            return Revision(falta=f"item.{m.group(1)}.cantidad", error=str(e))
        return Revision(falta="bloqueo", error=str(e))

    # Confirmación ------------------------------------------------------------------------------------------------

    @staticmethod
    def _detalle(compra: op.CompraCargada, datos: dict, costos: bool) -> list[str]:
        """Por producto: el precio dicho (también al encargado sin costos: es su dato) y cómo queda guardado un
        producto que se agrega (RB-19, RB-28). Para quien ve costos, el total en US$."""
        moneda = datos.get("moneda") or "USD"
        lineas = []
        for item, cargado in zip(datos["items"], compra.items, strict=True):
            partes = []
            por = _POR_UNIDAD.get(cargado.unidad, "por unidad")
            if item.get("precio") is not None:
                partes.append(f"{fmt_plata(item['precio'], moneda)} en total" if item["precio_por"] == "total"
                              else f"a {fmt_plata(_precio_unitario(item), moneda)} {por}")
                if item["precio_por"] != "total" and _unidad_del_precio(item) in _CONVERSION:    # como lo dijo
                    partes[-1] += f" ({fmt_plata(item['precio'], moneda)} {_POR_UNIDAD[_unidad_del_precio(item)]})"
                if compra.iva is not None and cargado.precio_con_iva is not None:
                    partes[-1] += f" con IVA ({fmt_plata(cargado.precio_unitario, moneda)} {por} sin IVA)"
                antes, despues = cargado.referencia_anterior_usd, cargado.precio_promedio_usd
                # Si redondeado se ve igual (3,71 contra 3,71006667), no hay nada que avisar.
                if costos and antes is not None and despues is not None and fmt_numero(antes) != fmt_numero(despues):
                    # Decisión del 13/12/2026: la compra con precio fija el de referencia; se avisa antes del Sí.
                    partes.append(f"el precio de referencia pasa de US$ {fmt_numero(antes)} a "
                                  f"US$ {fmt_numero(despues)}")
            elif costos and cargado.precio_de_referencia and cargado.precio_unitario_usd is not None \
                    and not (item.get("catalogo_id") and not item.get("producto_id")):
                # Sin precio: se valúa al de referencia y se dice cuál, para corregirlo antes del Sí si no es.
                partes.append(f"a US$ {fmt_numero(cargado.precio_unitario_usd)} {por} (precio de referencia)")
            nuevo = item.get("nuevo")
            if nuevo and nuevo.get("existe"):
                partes.append("ya lo tenías: se suma a ese")
            elif nuevo:
                como = _como_queda(nuevo)
                precio = "su precio es el de esta compra" if item.get("precio") is not None \
                    else "sin precio (queda pendiente para el dueño)"
                partes.append(f"producto nuevo: {como}, {precio}")
            elif item.get("catalogo_id") and not item.get("producto_id"):
                referencia = (f" a US$ {fmt_numero(item['precio_usd'])} por {prod_bot.POR.get(cargado.unidad)}"
                              + (" (precio de referencia)" if item.get("precio") is None else "")
                              if costos and item.get("precio_usd") is not None else "")
                partes.append(f"lo agrego del catálogo{referencia}")
            if partes:
                lineas.append(f"- {cargado.producto}: " + "; ".join(partes) + ".")
        if datos.get("proveedor"):
            lineas.append(f"Proveedor: {datos['proveedor'].rstrip('.')}.")
        if datos.get("factura"):
            lineas.append(_linea_factura(datos))
        if compra.iva is not None and compra.iva.lineas:
            lineas += lineas_iva(compra.iva, compra.total_usd, compra.monto_ars)
        elif costos and compra.total_usd:                         # RB-18: lo calculado, solo para quien ve costos
            if compra.moneda == "ARS":
                lineas.append(f"Total: {fmt_plata(compra.monto_ars, 'ARS')} (US$ {fmt_numero(compra.total_usd)}).")
            else:
                lineas.append(f"Total: US$ {fmt_numero(compra.total_usd)}.")
        return lineas
