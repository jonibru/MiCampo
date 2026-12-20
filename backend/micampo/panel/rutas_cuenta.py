"""Crear la cuenta con un código de invitación y activar el WhatsApp (RF-23; docs/api-panel.md, "Cuenta").

`POST /api/cuenta` es el único pedido de /api sin sesión: lo protegen el código de invitación y un límite propio de
intentos, que se cuenta antes de mirar la base.
"""
from collections.abc import Callable

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool

from micampo.cuentas_auth import Cuentas, ErrorCuentas
from micampo.fechas import ZONA
from micampo.operaciones.cuenta import crear_cuenta, nuevo_codigo_telefono, validar_alta
from micampo.panel.datos import objeto
from micampo.panel.limites import LimitePedidos
from micampo.panel.sesion import ErrorApi


def instalar(rutas: APIRouter, pool: ConnectionPool, leer_json: Callable, con_cuerpo: Callable,
             cuentas: Cuentas | None, limite: LimitePedidos, bot_telefono: str | None) -> None:

    @rutas.post("/cuenta", status_code=201)
    async def crear(request: Request):
        if cuentas is None:
            raise ErrorApi(503, "no_disponible", "Por ahora no se pueden crear cuentas. Escribinos.")
        # Uno solo para todos: sin sesión no hay cuenta, y la IP llega por un encabezado que se puede inventar.
        if not limite.permitir("alta"):
            raise ErrorApi(429, "demasiados_pedidos", "Hubo demasiados intentos. Esperá unos minutos y probá de nuevo.",
                           cabeceras={"Retry-After": str(int(limite.ventana))})
        datos = validar_alta(objeto(await leer_json(request)))
        try:
            await run_in_threadpool(crear_cuenta, pool, cuentas, datos)
        except ErrorCuentas:
            raise ErrorApi(503, "no_disponible", "No pudimos crear la cuenta. Tu código sigue sirviendo: probá de "
                                                 "nuevo en un rato.") from None
        return JSONResponse({"telefono": datos.telefono}, status_code=201)

    @rutas.post("/cuenta/codigo-telefono")
    async def codigo_telefono(request: Request):
        def operacion(conn, _cuerpo):
            codigo, vence = nuevo_codigo_telefono(conn)
            return {"codigo": codigo, "vence_en": vence.astimezone(ZONA).isoformat(timespec="seconds"),
                    "bot_telefono": bot_telefono}
        return await con_cuerpo(request, operacion)
