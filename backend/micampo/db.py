"""Conexión a la base y transacciones con contexto (RNF-16, RNF-01).

El backend se conecta con el rol micampo_app, que no saltea RLS. Cada operación abre una transacción y fija el
contexto (usuario, establecimiento, origen, mensaje); las políticas de la base comparan contra ese contexto y al
terminar la transacción desaparece solo. Una operación es una sola transacción: completa o nada.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg_pool import ConnectionPool


def crear_pool(url: str, minimo: int = 1, maximo: int = 8) -> ConnectionPool:
    """El máximo alcanza para los hilos del worker (micampo.bot.worker.HILOS) y otro tanto para el panel y el webhook."""
    return ConnectionPool(url, min_size=minimo, max_size=maximo, open=True, kwargs={"autocommit": False})


@contextmanager
def transaccion(pool: ConnectionPool, usuario: UUID | None = None, establecimiento: UUID | None = None,
                origen: str = "sistema", mensaje: UUID | None = None) -> Iterator[psycopg.Connection]:
    """Abre una transacción con el contexto fijado. Si algo falla adentro, no queda nada escrito."""
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute("select app.fijar_contexto(%s::uuid, %s::uuid, %s, %s::uuid)",
                         (usuario, establecimiento, origen, mensaje))
            yield conn
