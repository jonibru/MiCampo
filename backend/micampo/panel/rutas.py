"""Endpoints del panel (contrato: docs/api-panel.md). Usan las mismas operaciones y validaciones que el bot.

Cada pedido: token de Supabase → usuario → establecimiento de su membresía → una transacción con origen "panel"
→ la operación. Los números NUMERIC viajan como texto; las fechas, como AAAA-MM-DD en hora de Argentina.
"""
import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool

from micampo.fechas import ZONA, fecha_local
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.lluvias import (LluviaCargada, anular_lluvia, avisos_lluvia, cargar_lluvia, listar_lluvias,
                                         obtener_lluvia, validar_lluvia)
from micampo.panel import idempotencia
from micampo.panel.auth import AuthNoDisponible, VerificadorTokens
from micampo.panel.sesion import ErrorApi, abrir_sesion, sin_sesion

DIAS_POR_DEFECTO = 30
_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _error(estado: int, error: str, mensaje: str, campo: str | None = None) -> JSONResponse:
    return JSONResponse({"error": error, "mensaje": mensaje, "campo": campo}, status_code=estado)


def instalar(app: FastAPI, pool: ConnectionPool, verificador: VerificadorTokens, reloj: Callable[[], datetime]) -> None:
    rutas = APIRouter(prefix="/api")

    def cuenta(request: Request) -> UUID:
        """El token primero: sin sesión válida no se mira nada más del pedido."""
        encabezado = request.headers.get("authorization", "")
        token = encabezado[7:].strip() if encabezado[:7].lower() == "bearer " else None
        auth_id = verificador.auth_user_id(token)
        if auth_id is None:
            raise sin_sesion()
        return auth_id

    def sesion(request: Request):
        return abrir_sesion(pool, cuenta(request))

    async def con_cuerpo(request: Request, operacion: Callable[[Any, Any], Any], estado: int = 200,
                         es_carga: bool = False) -> Response:
        """Para los POST: token, después el cuerpo (JSON leído a mano, para que un cuerpo roto sin sesión dé 401 y
        no 422), y la operación en un hilo, porque la base es sincrónica. operacion(conn, cuerpo) corre en la
        transacción de la sesión y devuelve el cuerpo de la respuesta (None = sin cuerpo).

        En las cargas (es_carga) se respeta la clave contra duplicados: si ya se usó, se devuelve la misma
        respuesta sin volver a cargar."""
        auth_id = await run_in_threadpool(cuenta, request)
        clave = idempotencia.validar_clave(request.headers.get(idempotencia.ENCABEZADO)) if es_carga else None
        crudo = await request.body()
        try:
            cuerpo = json.loads(crudo) if crudo.strip() else None
        except ValueError:
            raise ErrorValidacion("El pedido no es válido.") from None
        pedido = f"{request.method} {request.url.path}"

        def correr() -> tuple[int, Any]:
            for intento in (1, 2):
                try:
                    with abrir_sesion(pool, auth_id) as (conn, _s):
                        if clave is None:
                            return estado, operacion(conn, cuerpo)
                        h = idempotencia.huella(cuerpo)
                        previa = idempotencia.buscar(conn, clave, pedido, h)
                        if previa is not None:
                            return previa
                        resultado = operacion(conn, cuerpo)
                        idempotencia.anotar(conn, clave, pedido, h, estado, resultado)
                        return estado, resultado
                except idempotencia.ClaveEnCurso:
                    if intento == 2:
                        raise ErrorApi(409, "clave_en_curso",
                                       "Esa carga se está guardando. Probá de nuevo en un momento.") from None
            raise AssertionError("no se llega")

        codigo, resultado = await run_in_threadpool(correr)
        return Response(status_code=codigo) if resultado is None else JSONResponse(resultado, status_code=codigo)

    def hoy() -> date:
        return fecha_local(reloj())

    # Sesión ---------------------------------------------------------------------------------------------------------

    @rutas.get("/yo")
    def yo(request: Request):
        with sesion(request) as (_conn, s):
            return {
                "usuario": {"id": str(s.usuario), "nombre": s.nombre},
                "establecimiento": {"id": str(s.establecimiento), "nombre": s.establecimiento_nombre},
                "rol": s.rol,
                "visibilidad": s.visibilidad,
                "es_administrador": s.es_administrador,
            }

    # Lluvias (RF-35) ------------------------------------------------------------------------------------------------

    @rutas.get("/lluvias")
    def lluvias(request: Request, desde: str | None = None, hasta: str | None = None):
        with sesion(request) as (conn, _s):
            h = _fecha(hasta, "hasta") if hasta else hoy()
            d = _fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            lista = listar_lluvias(conn, d, h)
            return {
                "desde": d.isoformat(),
                "hasta": h.isoformat(),
                "total_mm": str(sum((l.mm for l in lista), Decimal("0.0"))),
                "lluvias": [_lluvia(l) for l in lista],
            }

    @rutas.post("/lluvias/revisar")
    async def revisar_lluvia(request: Request):
        def operacion(conn, cuerpo):
            fecha, mm = _datos_lluvia(cuerpo)
            mm = validar_lluvia(fecha, mm, hoy())
            return {"fecha": fecha.isoformat(), "mm": str(mm), "avisos": avisos_lluvia(conn, fecha)}
        return await con_cuerpo(request, operacion)

    @rutas.post("/lluvias", status_code=201)
    async def guardar_lluvia(request: Request):
        def operacion(conn, cuerpo):
            fecha, mm = _datos_lluvia(cuerpo)
            return _lluvia(obtener_lluvia(conn, cargar_lluvia(conn, fecha, mm, hoy())))
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/lluvias/{lluvia_id}/anular", status_code=204)
    async def anular(request: Request, lluvia_id: str):
        def operacion(conn, cuerpo):
            motivo = _objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            anular_lluvia(conn, _uuid(lluvia_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)

    app.include_router(rutas)

    # Errores, siempre con el mismo cuerpo -----------------------------------------------------------------------

    @app.exception_handler(ErrorApi)
    def _error_api(_r, e: ErrorApi):
        return _error(e.estado, e.error, e.mensaje, e.campo)

    @app.exception_handler(NoExiste)
    def _no_existe(_r, e: NoExiste):
        return _error(404, "no_existe", str(e))

    @app.exception_handler(ErrorValidacion)
    def _validacion(_r, e: ErrorValidacion):
        return _error(422, "validacion", str(e), e.campo)

    @app.exception_handler(SinPermiso)
    def _sin_permiso(_r, e: SinPermiso):
        return _error(403, "sin_permiso", str(e))

    @app.exception_handler(AuthNoDisponible)
    def _auth_no_disponible(_r, _e):
        return _error(503, "no_disponible", "No se pudo verificar la sesión. Probá de nuevo en un rato.")

    @app.exception_handler(RequestValidationError)
    def _pedido_invalido(_r, _e):
        return _error(422, "validacion", "El pedido no es válido.")


# Conversión de datos ----------------------------------------------------------------------------------------------

def _lluvia(l: LluviaCargada) -> dict:
    return {
        "id": str(l.id),
        "fecha": l.fecha.isoformat(),
        "mm": str(l.mm),
        "origen": l.origen,
        "creado_por": {"id": str(l.creado_por), "nombre": l.creado_por_nombre},
        "creado_en": l.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": l.puede_anular,
    }


def _objeto(cuerpo, opcional: bool = False) -> dict:
    if cuerpo is None and opcional:
        return {}
    if not isinstance(cuerpo, dict):
        raise ErrorValidacion("El pedido no es válido.")
    return cuerpo


def _fecha(valor, campo: str) -> date:
    if not isinstance(valor, str) or not _FECHA.match(valor):
        raise ErrorValidacion("La fecha tiene que ser AAAA-MM-DD.", campo)
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise ErrorValidacion("Esa fecha no existe.", campo) from None


def _datos_lluvia(cuerpo) -> tuple[date, str]:
    datos = _objeto(cuerpo)
    if datos.get("fecha") is None:
        raise ErrorValidacion("Falta la fecha.", "fecha")
    fecha = _fecha(datos["fecha"], "fecha")
    mm = datos.get("mm")
    if mm is None or (isinstance(mm, str) and not mm.strip()):
        raise ErrorValidacion("Faltan los mm.", "mm")
    if not isinstance(mm, str):                 # NUMERIC viaja como texto, nunca como número de JSON
        raise ErrorValidacion("Los mm tienen que ir como texto, por ejemplo \"12.5\".", "mm")
    return fecha, mm


def _uuid(valor: str) -> UUID:
    try:
        return UUID(valor)
    except ValueError:
        raise NoExiste("No existe.") from None
