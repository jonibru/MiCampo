"""Uso de silobolsas, repuestos y otros por el bot (RF-19, RN-15, RN-32; RB-05, RB-07, RB-08, RB-25; pedido del dueño del
26/12/2026).

"Se usó 1 silobolsa", "cambié 2 filtros de aceite". Las reglas son las del panel (preparar_uso y cargar_uso); acá se
arma el borrador, se resuelve el producto contra lo que hay cargado y se pregunta lo que falta. Solo se elige solo lo
que es igual a lo dicho salvo mayúsculas, tildes o plural; si se parece, se pregunta. Nunca se crea un producto: lo que
no está en stock no se puede usar. Varios productos en un mensaje son una carga por producto y se confirman juntas. Si
el stock queda negativo se avisa antes del "Sí" (RN-32).

Datos del borrador (números como texto, ids como texto):
    {"fecha", "fecha_dicha",
     "items": [{"producto_dicho", "cantidad", "unidad": dicha ("l", "cc", "kg", "g", "t", "unidad", "m") | None,
                "producto_id", "nombre", "unidad_producto",
                "opciones": [{"producto_id", "nombre", "unidad", "aclaracion"}] | None, "no_esta": bool}]}
"""
import copy
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import a_decimal, a_texto, cantidad_con_unidad, elegido, elegido_por_nombre
from micampo.bot.textos import LA_CARGO, normalizar
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones.productos import (SE_SUMAN, buscar_productos, listar_productos, los_que_son,
                                           propios_parecidos, propios_que_son)
from micampo.operaciones.usos import NO_SE_USA_ASI, anular_uso, cargar_uso, cuanto, preparar_uso, revisar_uso

UNIDADES_DICHAS = ("l", "cc", "kg", "g", "t", "unidad", "m")
NINGUNO = "Ninguno de estos"
_ITEM = r"item\.(\d+)(?:\.(cantidad))?"
_A_BASE = {"cc": ("l", Decimal("0.001")), "g": ("kg", Decimal("0.001")), "t": ("kg", Decimal(1000))}
_CANTIDAD = "son|fue|fueron|eran|use|usamos|usaron|uso|cambie|cambiamos|de"
# «Una silobolsa», sin medida: si hay una sola clase cargada, es esa (la confirmación la muestra antes del «Sí»).
_UNA_SILOBOLSA = re.compile(r"(?:silo ?bolsas?|silo ?bags?|bolsas? (?:de )?silo)")
# «También un filtro»: es otro producto más, no una corrección del que está.
_SUMA = re.compile(r"\b(?:tambien|ademas|agrega\w*|suma\w*|falt\w*|y)\b")


def _item(e: dict) -> dict:
    return {"producto_dicho": " ".join((e.get("producto") or "").split()) or None, "cantidad": a_texto(e.get("cantidad")),
            "unidad": e.get("unidad") if e.get("unidad") in UNIDADES_DICHAS else None,
            "producto_id": None, "nombre": None, "unidad_producto": None, "opciones": None, "no_esta": False}


def _elegir(item: dict, opcion: dict) -> None:
    item.update(producto_id=opcion["producto_id"], nombre=opcion["nombre"], unidad_producto=opcion["unidad"],
                opciones=None, no_esta=False)


def _opciones(encontrados: list) -> list[dict]:
    return [{k: o.get(k) for k in ("producto_id", "nombre", "unidad", "aclaracion")}
            for o in prod_bot.como_opciones(encontrados)]


def _en_base(item: dict) -> tuple[Decimal | None, str | None]:
    """La cantidad y la unidad dichas, con cc, gramos y toneladas pasados a la unidad del producto."""
    n = a_decimal(item.get("cantidad"))
    unidad = item.get("unidad")
    if unidad in _A_BASE:
        unidad, factor = _A_BASE[unidad]
        n = None if n is None else (n * factor).normalize()
    return n, unidad


def _lo_mismo(dicho: str, item: dict) -> bool:
    d = normalizar(dicho)
    return any(d and t and (d in t or t in d)
               for t in (normalizar(item.get("nombre") or ""), normalizar(item.get("producto_dicho") or "")))


def _la_unica_silobolsa(conn, dicho: str) -> list:
    if not _UNA_SILOBOLSA.fullmatch(normalizar(dicho)):
        return []
    todas = [e for e in listar_productos(conn) if e[0].categoria == "silobolsa"]
    return [todas[0][0]] if len(todas) == 1 else []


class CargaUso:
    tipo = "uso"
    tabla = "movimiento_stock"
    nombre = "el uso"
    titulo = "uso"
    ejemplo_correccion = "«fueron 2» o «fue ayer»"
    campos_si_no = frozenset()

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        return {"fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
                "items": [_item(e) for e in extraido.get("items") or []]}

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n = copy.deepcopy(datos)
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            n.update(fecha_dicha=extraido["fecha_dicha"], fecha=fecha.isoformat() if fecha else None)
        for quitar in extraido.get("items_quitar") or []:
            n["items"] = [i for i in n["items"] if not _lo_mismo(quitar, i)]
        preguntado = re.fullmatch(_ITEM, campo or "")
        for e in extraido.get("items") or []:
            nuevo = _item(e)
            dicho = nuevo["producto_dicho"]
            k = next((k for k, i in enumerate(n["items"]) if dicho and _lo_mismo(dicho, i)), None)
            if k is None and preguntado and int(preguntado.group(1)) < len(n["items"]):
                k = int(preguntado.group(1))
            elif k is None and len(n["items"]) == 1 and not _SUMA.search(normalizar(texto)):
                k = 0                                   # «no, era la 9x60»
            if k is None:
                n["items"].append(nuevo)
                continue
            item = n["items"][k]
            if dicho and not (item.get("nombre") and normalizar(dicho) == normalizar(item["nombre"])) \
                    and normalizar(dicho) != normalizar(item.get("producto_dicho") or ""):
                item.update(producto_dicho=dicho, producto_id=None, nombre=None, unidad_producto=None, opciones=None,
                            no_esta=False)
            if nuevo["cantidad"] is not None:
                item.update(cantidad=nuevo["cantidad"], unidad=nuevo["unidad"])
        cambios = [] if n == datos else [{"campo": "uso", "antes": datos, "despues": n}]
        return n, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**datos, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        m = re.fullmatch(_ITEM, campo)
        if not m or int(m.group(1)) >= len(datos["items"]):
            return None
        n = copy.deepcopy(datos)
        item = n["items"][int(m.group(1))]
        if m.group(2) == "cantidad":
            dicha = cantidad_con_unidad(texto, _CANTIDAD, UNIDADES_DICHAS)
            if dicha is None:
                return None
            item.update(cantidad=a_texto(dicha[0]), unidad=dicha[1])       # otra unidad se vuelve a preguntar
            return n
        opciones = item.get("opciones") or []
        k = elegido(texto, len(opciones) + 1)
        if k is None and re.match(r"ningun[oa]?\b", normalizar(texto)):
            k = len(opciones)
        if k is None:
            k = elegido_por_nombre(texto, prod_bot.nombres_opciones(item))
        if k is None:
            return None
        if k == len(opciones):
            item.update(opciones=None, no_esta=True)
        else:
            _elegir(item, opciones[k])
        return n

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if not datos["items"]:
            return Revision(falta="items")
        for k, item in enumerate(datos["items"]):
            falta = self._resolver_producto(conn, k, item) or self._resolver_cantidad(k, item)
            if falta:
                return falta
        self._juntar(datos)
        avisos, detalle = [], []
        try:
            with conn.transaction(force_rollback=True):
                for item in datos["items"]:
                    uso = revisar_uso(conn, self._preparar(item, datos, hoy))
                    if uso.aviso:
                        avisos.append(uso.aviso)
                    else:
                        detalle.append(f"Quedan {cuanto(uso.stock, uso.unidad)} de {uso.producto}.")
        except (ErrorValidacion, NoExiste) as e:
            return Revision(falta="fecha" if e.campo == "fecha" else "bloqueo", error=str(e))
        return Revision(avisos=avisos, detalle=detalle)

    @staticmethod
    def _resolver_producto(conn, k: int, item: dict) -> Revision | None:
        if item.get("producto_id"):
            return None
        dicho = item.get("producto_dicho")
        if not dicho:
            return Revision(falta="items")
        if not item.get("no_esta"):
            if item.get("opciones"):
                return Revision(falta=f"item.{k}")
            iguales = propios_que_son(conn, dicho) or _la_unica_silobolsa(conn, dicho)
            if len(iguales) == 1:
                _elegir(item, _opciones(iguales)[0])
                return None
            posibles = iguales or propios_parecidos(conn, dicho)
            if posibles:
                item["opciones"] = _opciones(posibles)
                return Revision(falta=f"item.{k}")
        # Lo que no está no se crea: no se puede usar lo que no se compró.
        otros = [e for e in buscar_productos(conn, dicho, para="compra")
                 if e.producto_id and e.categoria not in SE_SUMAN]
        if otros and los_que_son(conn, dicho, [(True, [otros[0].nombre], None, None)]):
            return Revision(falta="bloqueo", error=NO_SE_USA_ASI)
        return Revision(falta="bloqueo",
                        error=f"No tenés «{dicho}» entre las silobolsas, repuestos y otros. Si lo compraste, cargá "
                              "primero la compra.")

    @staticmethod
    def _resolver_cantidad(k: int, item: dict) -> Revision | None:
        n, unidad = _en_base(item)
        if unidad is not None and unidad != item["unidad_producto"]:
            item.update(cantidad=None, unidad=None)
            return Revision(falta=f"item.{k}.cantidad",
                            error=f"{item['nombre']} se cuenta en {prod_bot.EN_UNIDAD[item['unidad_producto']]}.")
        if n is None:
            return Revision(falta=f"item.{k}.cantidad")
        if n <= 0:
            item.update(cantidad=None)
            return Revision(falta=f"item.{k}.cantidad", error="La cantidad tiene que ser más que cero.")
        return None

    @staticmethod
    def _juntar(datos: dict) -> None:
        """El mismo producto dicho dos veces en un mensaje es un solo uso, así el aviso de stock cuenta todo."""
        juntos: dict[str, dict] = {}
        for item in datos["items"]:
            antes = juntos.get(item["producto_id"])
            if antes is None:
                juntos[item["producto_id"]] = item
            else:
                antes.update(cantidad=a_texto(_en_base(antes)[0] + _en_base(item)[0]), unidad=None)
        datos["items"] = list(juntos.values())

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta or ""
        m = re.fullmatch(_ITEM, falta)
        if falta == "fecha":
            texto = "¿Qué día se usó? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "items":
            texto = "¿Qué se usó y cuánto? Por ejemplo: «se usó 1 silobolsa»."
        elif m and m.group(2):
            item = datos["items"][int(m.group(1))]
            unidad = item["unidad_producto"]
            texto = f"¿{'Cuántas' if unidad == 'unidad' else 'Cuántos'} {prod_bot.EN_UNIDAD[unidad]} de " \
                    f"{item['nombre']} se usaron?"
        elif m:
            item = datos["items"][int(m.group(1))]
            lineas = prod_bot.nombres_opciones(item) + [NINGUNO]
            texto = f"«{item['producto_dicho']}»: ¿cuál se usó?\n" + "\n".join(
                f"{k}. {o}" for k, o in enumerate(lineas, 1))
        else:
            texto = "Corregí el dato o cancelá la carga."
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"Uso: {self.resumen(datos)}."] + nota_fecha(datos) + revision.detalle + revision.avisos
        return "\n".join(lineas + [LA_CARGO])

    def resumen(self, datos: dict) -> str:
        partes = []
        for item in datos["items"]:
            n, _ = _en_base(item)
            nombre = item.get("nombre") or item.get("producto_dicho")
            unidad = item.get("unidad_producto")
            partes.append(f"{cuanto(n, unidad) if n is not None and unidad else '?'} de {nombre}")
        que = ", ".join(partes[:-1]) + f" y {partes[-1]}" if len(partes) > 1 else (partes[0] if partes else "?")
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{que} el {fecha}"

    def separar(self, datos: dict) -> list[dict] | None:
        """Una carga por producto: cada uso se deshace por separado."""
        if len(datos["items"]) < 2:
            return None
        return [{**datos, "items": [item]} for item in datos["items"]]

    # Guardar -----------------------------------------------------------------------------------------------------

    @staticmethod
    def _preparar(item: dict, datos: dict, hoy: date):
        return preparar_uso(hoy=hoy, fecha=date.fromisoformat(datos["fecha"]), producto_id=UUID(item["producto_id"]),
                            cantidad=a_texto(_en_base(item)[0]))

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        [item] = datos["items"]
        return cargar_uso(conn, self._preparar(item, datos, hoy))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        anular_uso(conn, registro_id, motivo)
