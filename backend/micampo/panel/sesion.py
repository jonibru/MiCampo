"""Sesión del panel: de la cuenta de Supabase Auth al usuario, su establecimiento y su rol (RNF-16).

El panel nunca elige el establecimiento: para un usuario común sale de su membresía activa (en el piloto, una; si
tuviera varias, el último que usó). Todo pasa en una sola transacción, la misma en la que corre la operación, para
que una baja de membresía no deje una ventana entre "puede entrar" y "hace la carga".
"""
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from psycopg_pool import ConnectionPool

from micampo.db import transaccion


class ErrorApi(Exception):
    def __init__(self, estado: int, error: str, mensaje: str, campo: str | None = None,
                 cabeceras: dict[str, str] | None = None):
        super().__init__(mensaje)
        self.estado, self.error, self.mensaje, self.campo = estado, error, mensaje, campo
        self.cabeceras = cabeceras


def sin_sesion() -> ErrorApi:
    return ErrorApi(401, "sin_sesion", "Tu sesión venció. Volvé a entrar.")


def sin_acceso() -> ErrorApi:
    return ErrorApi(403, "sin_acceso", "Tu usuario no tiene acceso a ningún establecimiento.")


@dataclass(frozen=True)
class Sesion:
    usuario: UUID
    nombre: str
    establecimiento: UUID
    establecimiento_nombre: str
    rol: str
    visibilidad: str
    es_administrador: bool


@contextmanager
def abrir_sesion(pool: ConnectionPool, auth_user_id: UUID | None):
    """Abre la transacción del pedido con el contexto del usuario. Devuelve (conexión, sesión)."""
    if auth_user_id is None:
        raise sin_sesion()
    with transaccion(pool) as conn:
        usuario = conn.execute("select app.usuario_por_auth(%s)", (auth_user_id,)).fetchone()[0]
        if usuario is None:                       # cuenta sin usuario de Mi Campo, o dado de baja
            raise sin_acceso()
        conn.execute("select app.fijar_contexto(%s, null, 'panel')", (usuario,))
        nombre, ultimo = conn.execute(
            "select nombre, ultimo_establecimiento_id from usuario where id = %s", (usuario,)).fetchone()
        membresias = conn.execute(
            "select establecimiento_id, nombre, rol from app.membresias_de(%s) order by nombre, establecimiento_id",
            (usuario,)).fetchall()
        if not membresias:
            raise sin_acceso()
        est, est_nombre, rol = next((m for m in membresias if m[0] == ultimo), membresias[0])
        conn.execute("select app.fijar_contexto(%s, %s, 'panel')", (usuario, est))
        visibilidad, admin = conn.execute("select app.visibilidad(), app.soy_administrador()").fetchone()
        yield conn, Sesion(usuario, nombre, est, est_nombre, rol, visibilidad, admin)

