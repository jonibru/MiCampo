"""Cargas de gasoil por el bot (RF-45, RN-01, RN-16; RB-07, RB-08, RB-18, RB-25).

"Hoy trajeron 5000 litros de gasoil." Las reglas son las del panel (preparar_combustible y cargar_combustible); acá
se arma el borrador y se pregunta lo que falta.

Datos del borrador: {"fecha", "fecha_dicha", "litros", "precio_litro", "total", "moneda"}; importes como texto y
moneda "ARS", "USD" o None (pesos, como en el panel).

El precio es opcional (decisión del 21/12/2026): por litro o el total, uno de los dos. Si no se dice, no se pregunta
ni se completa con el de otra carga. Es una nota: no suma a ningún costo, porque el precio de cada labor ya incluye
el gasoil (RN-11), y la confirmación lo aclara.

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
                                             preparar_combustible)
from micampo.operaciones.comun import ve_costos

_LITROS = r"\b(?:son|fueron|trajeron|cargaron|litros?|lts?|l|de|gasoil|gasoleo)\b"
_PRECIO = r"\b(?:a|el|la|por|litro|lt|l|pesos|peso|dolares|dolar|usd|us|son|fueron|total|de|en)\b"
_SIN_PRECIO = re.compile(r"\b(sin (el )?precio|(sac\w*|borr\w*|quit\w*) el precio)\b")
NOTA_PRECIO = "El precio queda como nota: no suma a los costos."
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
        # Un precio nuevo reemplaza al anterior, sea por litro o total. El modelo puede repetir el del borrador.
        precio, total = a_texto(extraido.get("precio_litro")), a_texto(extraido.get("total"))
        if precio is not None and a_decimal(precio) != a_decimal(datos.get("precio_litro")):
            nuevos["precio_litro"], nuevos["total"] = precio, None
        elif precio is None and total is not None and a_decimal(total) != a_decimal(datos.get("total")):
            nuevos["precio_litro"], nuevos["total"] = None, total
        if _moneda(extraido.get("moneda")):
            nuevos["moneda"] = extraido["moneda"]
        if _SIN_PRECIO.search(normalizar(texto)):
            nuevos["precio_litro"], nuevos["total"], nuevos["moneda"] = None, None, None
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
        if campo == "precio" and _SIN_PRECIO.search(normalizar(texto)):
            return {**datos, "precio_litro": None, "total": None, "moneda": None}
        if campo == "precio":
            # "2050" o "a 2050 el litro" es por litro; "total 10.250.000" es el total. "dólares" o "US$", en dólares.
            n = numero_suelto(texto.replace("US$", " usd ").replace("u$s", " usd ").replace("$", " "), _PRECIO)
            if n is None:
                return None
            t = normalizar(texto)
            moneda = "USD" if re.search(r"\b(dolares|dolar|usd|us|u s)\b", t) or "US$" in texto else (
                "ARS" if re.search(r"\bpesos?\b", t) else datos.get("moneda"))
            total = re.search(r"\b(total|en total)\b", t) is not None
            return {**datos, "precio_litro": None if total else a_texto(n), "total": a_texto(n) if total else None,
                    "moneda": moneda}
        return None

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if datos.get("litros") is None:
            return Revision(falta="litros")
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
        if cargado.total_usd is not None and ve_costos(conn):     # RB-18: lo calculado, solo para quien ve costos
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
                     "Va en pesos, salvo que digas dólares. Si no lo sabés, decime «sin precio».")
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        precio = self._precio(datos)
        lineas = [f"Gasoil: {self.resumen(datos)}."] + nota_fecha(datos)
        lineas += [f"{precio}.", *revision.detalle, NOTA_PRECIO] if precio else []
        lineas += revision.avisos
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

    def _precio(self, datos: dict) -> str | None:
        """Lo que dijo la persona, en su moneda (también al encargado sin costos: es su dato)."""
        moneda = datos.get("moneda") or "ARS"
        if datos.get("precio_litro") is not None:
            return f"Precio: {fmt_plata(datos['precio_litro'], moneda)} el litro"
        if datos.get("total") is not None:
            return f"Total de la factura: {fmt_plata(datos['total'], moneda)}"
        return None
