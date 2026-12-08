"""Clave contra duplicados de las cargas del panel (encabezado Idempotency-Key; decisión del equipo, 3/12/2026).

Si llega una clave que ya se usó en las últimas 72 horas para el mismo pedido, se devuelve la respuesta guardada y
no se vuelve a cargar. La misma clave con otro pedido u otros datos es un error del panel (409). La clave se anota
en la misma transacción que la carga (tabla clave_idempotencia).
"""
import hashlib
import json
import re
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from micampo.operaciones import ErrorValidacion
from micampo.panel.sesion import ErrorApi

ENCABEZADO = "idempotency-key"
_CLAVE = re.compile(r"^[!-~]{1,200}$")
VIGENCIA = "72 hours"


class ClaveEnCurso(Exception):
    """Otro pedido con la misma clave se guardó mientras corría este: hay que leer su respuesta."""


def validar_clave(clave: str | None) -> str | None:
    if clave is None:
        return None
    if not _CLAVE.match(clave):
        raise ErrorValidacion("La clave contra duplicados (Idempotency-Key) no es válida.")
    return clave


def huella(cuerpo: Any) -> str:
    """Los mismos datos dan la misma huella, sin importar el orden de los campos ni los espacios."""
    texto = json.dumps(cuerpo, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def buscar(conn: psycopg.Connection, clave: str, operacion: str, huella_: str) -> tuple[int, Any] | None:
    """La respuesta guardada de esa clave, si está vigente. Error si la clave se usó para otra cosa."""
    fila = conn.execute(
        "select operacion, huella, estado_http, respuesta from clave_idempotencia "
        "where establecimiento_id = app.establecimiento_id() and usuario_id = app.usuario_id() and clave = %s "
        f"and creado_en >= now() - interval '{VIGENCIA}'",
        (clave,),
    ).fetchone()
    if fila is None:
        return None
    if (fila[0], fila[1]) != (operacion, huella_):
        raise ErrorApi(409, "clave_repetida",
                       "Esa clave contra duplicados ya se usó para otra carga. Volvé a cargar desde el principio.")
    return fila[2], fila[3]


def anotar(conn: psycopg.Connection, clave: str, operacion: str, huella_: str, estado: int, respuesta: Any) -> None:
    """Anota la clave con la respuesta. Una clave vencida se vuelve a usar; una vigente que apareció mientras tanto
    (otro pedido igual, en paralelo) da ClaveEnCurso y esta transacción se descarta entera."""
    fila = conn.execute(
        "insert into clave_idempotencia (establecimiento_id, clave, operacion, huella, estado_http, respuesta) "
        "values (app.establecimiento_id(), %s, %s, %s, %s, %s) "
        "on conflict (establecimiento_id, usuario_id, clave) do update set operacion = excluded.operacion, "
        "huella = excluded.huella, estado_http = excluded.estado_http, respuesta = excluded.respuesta, "
        f"creado_en = now() where clave_idempotencia.creado_en < now() - interval '{VIGENCIA}' returning id",
        (clave, operacion, huella_, estado, Jsonb(respuesta) if respuesta is not None else None),
    ).fetchone()
    if fila is None:
        raise ClaveEnCurso()
