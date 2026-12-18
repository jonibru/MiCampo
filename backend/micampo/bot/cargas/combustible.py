"""Compras de gasoil por el bot (RF-45, RN-15, RN-01, RN-16; RB-07, RB-08, RB-18, RB-25).

"Hoy trajeron 5000 litros de gasoil a 2050 pesos el litro." Las reglas son las del panel (preparar_combustible y
cargar_combustible); acá se arma el borrador y se pregunta lo que falta.

Datos del borrador: {"fecha", "fecha_dicha", "litros", "precio_litro", "total", "moneda"}; importes como texto y
moneda "ARS", "USD" o None (pesos, como en el panel). Va el precio por litro o el total, uno de los dos.

Sin precio, se valúa al precio de referencia del gasoil, el último por litro cargado (decisión del 13/12/2026): la
revisión lo completa en el borrador con "precio_referencia" (la fecha de la carga de donde sale), así queda fijo
hasta el Sí. Solo si no hay ninguna carga anterior se pregunta el precio. Quien ve costos ve ese precio para
corregirlo; al encargado sin costos no se le muestra el número, porque no lo dijo él (RB-18).

Antes del Sí la carga se hace de verdad en un punto de guardado y se deshace, como la revisión de la labor: así un
error de la base (todavía no hay tipo de cambio) aparece antes de confirmar, y quien ve costos ve el total en US$.
Al encargado sin costos se le repite solo lo que dijo, nunca lo calculado (RB-18; decisión del 6/12/2026).
"""
import re
from datetime import date
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas.comun import a_decimal, a_texto, fmt_numero, fmt_plata, numero_suelto
from micampo.bot.textos import LA_CARGO, normalizar
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.combustible import (anular_combustible, cargar_combustible, obtener_combustible,
                                             precio_referencia_gasoil, preparar_combustible)
from micampo.operaciones.comun import ve_costos

_LITROS = r"\b(?:son|fueron|trajeron|cargaron|litros?|lts?|l|de|gasoil|gasoleo)\b"
_PRECIO = r"\b(?:a|el|la|por|litro|lt|l|pesos|peso|dolares|dolar|usd|us|son|fueron|total|de|en)\b"
_CAMPO_DEL_ERROR = {"litros": "litros", "precio_litro": "precio", "importe_total": "precio", "fecha": "fecha"}


def _moneda(valor) -> str | None:
    return valor if valor in ("ARS", "USD") else None


def _fecha(datos: dict) -> date | None:
    return date.fromisoformat(datos["fecha"]) if datos.get("fecha") else None


class Combustible:
    tipo = "combustible"
    tabla = "combustible"
    nombre = "el gasoil"
    titulo = "gasoil"
    ejemplo_correccion = "«fueron 4000 litros», «a 2100 el litro» o «fue ayer»"
    campos_si_no = frozenset()

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        return {"fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
                "litros": a_texto(extraido.get("litros")), "precio_litro": a_texto(extraido.get("precio_litro")),
                "total": a_texto(extraido.get("total")), "moneda": _moneda(extraido.get("moneda"))}

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        nuevos = dict(datos)
        if extraido.get("litros") is not None:
            nuevos["litros"] = a_texto(extraido["litros"])
        # Un precio nuevo reemplaza al anterior, sea por litro o total. El mismo precio que ya estaba (el modelo
        # puede repetir el del borrador) no cuenta como dicho: el de referencia sigue siéndolo.
        precio, total = a_texto(extraido.get("precio_litro")), a_texto(extraido.get("total"))
        if precio is not None and a_decimal(precio) != a_decimal(datos.get("precio_litro")):
            nuevos["precio_litro"], nuevos["total"] = precio, None
        elif precio is None and total is not None and a_decimal(total) != a_decimal(datos.get("total")):
            nuevos["precio_litro"], nuevos["total"] = None, total
        if (nuevos.get("precio_litro"), nuevos.get("total")) != (datos.get("precio_litro"), datos.get("total")) \
                and nuevos.pop("precio_referencia", None):
            # La moneda era la del precio de referencia: el precio dicho va en la que diga, o en pesos.
            nuevos["moneda"] = _moneda(extraido.get("moneda"))
        elif _moneda(extraido.get("moneda")) and not nuevos.get("precio_referencia"):
            nuevos["moneda"] = extraido["moneda"]
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            nuevos["fecha_dicha"] = extraido["fecha_dicha"]
            nuevos["fecha"] = fecha.isoformat() if fecha else None
        cambios = [{"campo": c, "antes": datos.get(c), "despues": nuevos.get(c)}
                   for c in ("fecha", "litros", "precio_litro", "total", "moneda") if nuevos.get(c) != datos.get(c)]
        return nuevos, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**datos, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        if campo == "litros":
            n = numero_suelto(texto, _LITROS)
            return {**datos, "litros": a_texto(n)} if n is not None else None
        if campo == "precio":
            # "2050" o "a 2050 el litro" es por litro; "total 10.250.000" es el total. "dólares" o "US$", en dólares.
            n = numero_suelto(texto.replace("US$", " usd ").replace("u$s", " usd ").replace("$", " "), _PRECIO)
            if n is None:
                return None
            t = normalizar(texto)
            moneda = "USD" if re.search(r"\b(dolares|dolar|usd|us|u s)\b", t) or "US$" in texto else (
                "ARS" if re.search(r"\bpesos?\b", t) else None if datos.get("precio_referencia") else datos.get("moneda"))
            total = re.search(r"\b(total|en total)\b", t) is not None
            nuevos = {**datos, "precio_litro": None if total else a_texto(n), "total": a_texto(n) if total else None,
                      "moneda": moneda}
            nuevos.pop("precio_referencia", None)
            return nuevos
        return None

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if datos.get("litros") is None:
            return Revision(falta="litros")
        if datos.get("precio_litro") is None and datos.get("total") is None:
            referencia = precio_referencia_gasoil(conn)
            if referencia is None:
                return Revision(falta="precio")
            # Queda en el borrador: lo que se confirma es lo que se carga, aunque después entre otra compra.
            datos.update(precio_litro=a_texto(referencia.precio_litro), total=None, moneda=referencia.moneda,
                         precio_referencia=referencia.fecha.isoformat())
        try:
            preparado = self._preparar(datos, hoy)
            # Lo que pasaría al guardar, sin guardar: se carga en un punto de guardado y se deshace.
            resultado = []
            with conn.transaction() as punto:
                cargado = obtener_combustible(conn, cargar_combustible(conn, preparado))
                resultado.append(cargado)
                raise psycopg.Rollback(punto)
        except ErrorValidacion as e:
            return Revision(falta=_CAMPO_DEL_ERROR.get(e.campo, "precio"), error=str(e))
        cargado = resultado[0]
        detalle = []
        costos = ve_costos(conn)
        if datos.get("precio_referencia"):
            fecha = formatear_fecha(date.fromisoformat(datos["precio_referencia"]))
            # RB-18: el número no lo dijo el encargado; solo quien ve costos lo ve, para corregirlo.
            detalle.append(f"Precio: {fmt_plata(datos['precio_litro'], datos['moneda'])} el litro, el último "
                           f"cargado (del {fecha})." if costos else "Precio: el último que se cargó.")
        if costos:                                # RB-18: lo calculado, solo para quien ve costos
            en_usd = f"US$ {fmt_numero(cargado.total_usd)}"
            if datos.get("precio_litro") is not None:
                total = fmt_plata(cargado.importe_total, cargado.moneda)
                detalle.append(f"Total: {total}" + (f" ({en_usd})." if cargado.moneda == "ARS" else "."))
            elif cargado.moneda == "ARS":
                detalle.append(f"En dólares: {en_usd}.")
        return Revision(detalle=detalle)

    def pregunta(self, datos: dict, revision: Revision) -> str:
        if revision.falta == "fecha":
            texto = "¿Qué día fue la carga de gasoil? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif revision.falta == "litros":
            texto = "¿Cuántos litros de gasoil?"
        else:
            texto = ("¿A cuánto el litro? Si tenés el total de la factura, decime «total» y el importe. "
                     "Va en pesos, salvo que digas dólares.")
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        precio = [] if datos.get("precio_referencia") else [self._precio(datos) + "."]   # ya va en el detalle
        lineas = [f"Gasoil: {self.resumen(datos)}."] + nota_fecha(datos) + precio + revision.detalle + revision.avisos
        return "\n".join(lineas + [LA_CARGO])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        return cargar_combustible(conn, self._preparar(datos, hoy))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        anular_combustible(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        litros = f"{fmt_numero(datos['litros'])} litros" if datos.get("litros") else "? litros"
        fecha = formatear_fecha(_fecha(datos)) if datos.get("fecha") else "fecha sin definir"
        return f"{litros} el {fecha}"

    # ----------------------------------------------------------------------------------------------------------

    def _preparar(self, datos: dict, hoy: date):
        return preparar_combustible(hoy=hoy, fecha=_fecha(datos), litros=datos.get("litros"),
                                    precio_litro=datos.get("precio_litro"), total=datos.get("total"),
                                    moneda=datos.get("moneda"))

    def _precio(self, datos: dict) -> str:
        """Lo que dijo la persona, en su moneda (también al encargado sin costos: es su dato)."""
        moneda = datos.get("moneda") or "ARS"
        if datos.get("precio_litro") is not None:
            return f"Precio: {fmt_plata(datos['precio_litro'], moneda)} el litro"
        return f"Total de la factura: {fmt_plata(datos['total'], moneda)}"
