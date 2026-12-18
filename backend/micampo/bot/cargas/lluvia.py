"""Lluvia por el bot (RF-35, RB-07, RB-08, RB-25).

Datos del borrador: {"mm": "20.0" | None, "fecha": "2026-12-03" | None, "fecha_dicha": "ayer" | None}.
Una fecha dicha que no se entiende deja "fecha" en None y se pregunta. Sin fecha dicha vale el día del mensaje
(decisión del equipo, 3/12/2026). Si ese día ya hay lluvia cargada, se avisa sin frenar (decisión del 3/12/2026).
"""
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.textos import LA_CARGO
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.lluvias import anular_lluvia, avisos_lluvia, cargar_lluvia, normalizar_mm, validar_lluvia

_NUMERO = re.compile(r"^\s*(?:fueron|son|cayeron|llovieron|llovio)?\s*(\d+(?:[.,]\d+)?)\s*(?:mm|milimetros?|milímetros?)?\s*$",
                     re.IGNORECASE)


def _mm_texto(valor) -> str | None:
    if valor is None:
        return None
    try:
        return str(normalizar_mm(valor))
    except ErrorValidacion:
        return str(valor)


def _fmt_mm(mm: str) -> str:
    return mm.removesuffix(".0").replace(".", ",")


class Lluvia:
    tipo = "lluvia"
    tabla = "lluvia"
    nombre = "la lluvia"
    titulo = "lluvia"
    ejemplo_correccion = "«fueron 25 mm» o «fue ayer»"
    campos_si_no = frozenset()

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        return {"mm": _mm_texto(extraido.get("mm")), "fecha": fecha.isoformat() if fecha else None,
                "fecha_dicha": fecha_dicha}

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        nuevos = dict(datos)
        if extraido.get("mm") is not None:
            nuevos["mm"] = _mm_texto(extraido["mm"])
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            nuevos["fecha_dicha"] = extraido["fecha_dicha"]
            nuevos["fecha"] = fecha.isoformat() if fecha else None
        cambios = [{"campo": c, "antes": datos.get(c), "despues": nuevos.get(c)}
                   for c in ("mm", "fecha") if nuevos.get(c) != datos.get(c)]
        return nuevos, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        if campo == "mm":
            m = _NUMERO.match(texto)
            return {**datos, "mm": _mm_texto(m.group(1))} if m else None
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**datos, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        return None

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if datos.get("mm") is None:
            return Revision(falta="mm")
        fecha = date.fromisoformat(datos["fecha"])
        try:
            validar_lluvia(fecha, datos["mm"], hoy)
        except ErrorValidacion as e:
            return Revision(falta=e.campo or "mm", error=str(e))
        return Revision(avisos=avisos_lluvia(conn, fecha))

    def pregunta(self, datos: dict, revision: Revision) -> str:
        if revision.falta == "fecha":
            texto = "¿Qué día fue la lluvia? (por ejemplo: hoy, ayer, el martes o 2/12)"
        else:
            cuando = f" el {formatear_fecha(date.fromisoformat(datos['fecha']))}" if datos.get("fecha") else ""
            texto = f"¿Cuántos mm llovieron{cuando}?"
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"Lluvia: {self.resumen(datos)}."] + nota_fecha(datos) + revision.avisos + [LA_CARGO]
        return "\n".join(lineas)

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        return cargar_lluvia(conn, date.fromisoformat(datos["fecha"]), Decimal(datos["mm"]), hoy)

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        anular_lluvia(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        mm = f"{_fmt_mm(datos['mm'])} mm" if datos.get("mm") else "? mm"
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{mm} el {fecha}"
