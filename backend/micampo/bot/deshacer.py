"""Deshacer la última carga por el bot (RB-10, HU-03, RF-13).

"Deshacer" (y variantes) se reconoce con reglas fijas, sin el modelo. La carga que se deshace es la última que esa
persona confirmó por el bot en el establecimiento: sale de la línea de tiempo (evento_bot 'ejecutado' con el id del
registro), así se le muestra el mismo resumen que vio al cargarla. Se anula con la operación del panel (anular_*),
que revierte stock y costos y deja registro; nunca se borra nada.

Borrador del mensaje "deshacer" (mensaje_bot.borrador):
    {"deshacer": {"tipo": "lluvia", "registro_id": "...", "mensaje_id": "...", "datos": {...}},
     "espera": "confirmacion", "preguntado_en": "...", "preguntado_en_base": "..."}
"""
import re
from dataclasses import dataclass
from uuid import UUID

import psycopg

from micampo.bot.textos import normalizar

_DESHACER = re.compile(r"^(?:(?:che|no|uy|me equivoque|perdon)\s+)*desha[cs]\w*(?:\s+(?:la|lo|esa|eso|ultim[oa]|"
                       r"carga|por favor|porfa|ultima carga))*$")
_ANULAR_ULTIMA = re.compile(r"^(?:borra|borrar|borrala|anula|anular|anulala|elimina|eliminar)\s+(?:la|lo|mi)\s+"
                            r"ultim[oa](?:\s+carga)?$")


def es_deshacer(texto: str | None) -> bool:
    if not texto:
        return False
    t = normalizar(texto)
    return bool(_DESHACER.match(t) or _ANULAR_ULTIMA.match(t))


@dataclass
class UltimaCarga:
    tipo: str
    registro_id: UUID
    mensaje_id: UUID
    datos: dict
    anulada: bool


def ultima_carga(conn: psycopg.Connection, usuario: UUID, tablas: dict[str, str]) -> UltimaCarga | None:
    """La última carga que la persona confirmó por el bot en el establecimiento del contexto (RLS)."""
    fila = conn.execute(
        "select e.detalle ->> 'tipo', (e.detalle ->> 'registro_id')::uuid, m.id, "
        "       m.borrador -> 'cargas' -> ((e.detalle ->> 'carga')::integer) -> 'datos' "
        "from evento_bot e join mensaje_bot m on m.id = e.mensaje_id "
        "where m.usuario_id = %s and e.paso = 'ejecutado' and e.detalle ? 'registro_id' "
        "order by e.creado_en desc limit 1", (usuario,)).fetchone()
    if fila is None or fila[0] not in tablas:
        return None
    if fila[0] == "orden":                       # la de una labor ya cargada: primero se deshace la labor (26/12/2026)
        fila = conn.execute(
            "select e.detalle ->> 'tipo', (e.detalle ->> 'registro_id')::uuid, m.id, "
            "       m.borrador -> 'cargas' -> ((e.detalle ->> 'carga')::integer) -> 'datos' "
            "from labor l join evento_bot e on e.paso = 'ejecutado' and e.detalle ->> 'registro_id' = l.id::text "
            "join mensaje_bot m on m.id = e.mensaje_id "
            "where l.orden_id = %s and l.anulada_en is null and m.usuario_id = %s "
            "order by e.creado_en desc limit 1", (fila[1], usuario)).fetchone() or fila
    tipo, registro, mensaje, datos = fila
    anulada = conn.execute(f"select anulada_en is not null from {tablas[tipo]} where id = %s",  # noqa: S608
                           (registro,)).fetchone()
    if anulada is None:
        return None
    return UltimaCarga(tipo, registro, mensaje, datos or {}, anulada[0])


def recientes(conn: psycopg.Connection, usuario: UUID, tablas: dict[str, str], dias: int = 7,
              limite: int = 8) -> list[UltimaCarga]:
    """Las últimas cargas sin anular que la persona confirmó por el bot en los últimos `dias` días, de la más nueva a la
    más vieja (decisión del 17/12/2026: corregir o anular por el bot una carga reciente, no solo la última)."""
    filas = conn.execute(
        "select e.detalle ->> 'tipo', (e.detalle ->> 'registro_id')::uuid, m.id, "
        "       m.borrador -> 'cargas' -> ((e.detalle ->> 'carga')::integer) -> 'datos' "
        "from evento_bot e join mensaje_bot m on m.id = e.mensaje_id "
        "where m.usuario_id = %s and e.paso = 'ejecutado' and e.detalle ? 'registro_id' "
        "  and e.creado_en > now() - make_interval(days => %s) "
        "order by e.creado_en desc limit %s", (usuario, dias, limite * 3)).fetchall()
    cargas = []
    for tipo, registro, mensaje, datos in filas:
        if tipo not in tablas or any(c.registro_id == registro for c in cargas):
            continue
        anulada = conn.execute(f"select anulada_en is not null from {tablas[tipo]} where id = %s",  # noqa: S608
                               (registro,)).fetchone()
        if anulada is None or anulada[0]:
            continue
        cargas.append(UltimaCarga(tipo, registro, mensaje, datos or {}, False))
        if len(cargas) == limite:
            break
    return cargas
