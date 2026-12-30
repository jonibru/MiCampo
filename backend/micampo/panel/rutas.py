"""Endpoints del panel (contrato: docs/api-panel.md). Usan las mismas operaciones y validaciones que el bot.

Cada pedido: token de Supabase → usuario → establecimiento de su membresía → una transacción con origen "panel"
→ la operación. Los números NUMERIC viajan como texto; las fechas, como AAAA-MM-DD en hora de Argentina.
"""
import json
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

from micampo.cuentas_auth import Cuentas
from micampo.fechas import ZONA, fecha_local
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import lo_que_ve
from micampo.operaciones.lluvias import (LluviaCargada, anular_lluvia, avisos_lluvia, avisos_mediciones,
                                         cargar_lluvia, cargar_mediciones, comparar_zonas, dia_de_lluvia, listar_lluvias, lluvia_de_zonas, obtener_lluvia,
                                         resumen_lluvia, validar_lluvia, validar_mediciones)
from micampo.operaciones.puntos_lluvia import listar_puntos
from micampo.panel import idempotencia
from micampo.panel import (rutas_combustible, rutas_compras, rutas_cuenta, rutas_desmontes, rutas_gastos, rutas_granos,
                           rutas_historial, rutas_labores, rutas_ordenes, rutas_pronostico, rutas_proyecciones,
                           rutas_puntos_lluvia, rutas_referencias, rutas_silobolsas, rutas_usos)
from micampo.panel.auth import AuthNoDisponible, VerificadorTokens
from micampo.panel.datos import fecha as _fecha, objeto as _objeto, referencia as _referencia, uuid_de as _uuid
from micampo.panel.limites import MAXIMO_PRONOSTICO, VENTANA_PRONOSTICO, LimitePedidos
from micampo.panel.sesion import ErrorApi, abrir_sesion, elegir_establecimiento, sin_sesion
from micampo.pronostico import Pronostico, PronosticoNoDisponible, Tiempo

DIAS_POR_DEFECTO = 30


def _error(estado: int, error: str, mensaje: str, campo: str | None = None, codigo: str | None = None,
           cabeceras: dict[str, str] | None = None) -> JSONResponse:
    """Siempre el mismo cuerpo; `codigo` solo cuando hay una marca fija de la regla (docs/api-panel.md)."""
    cuerpo = {"error": error, "mensaje": mensaje, "campo": campo}
    if codigo:
        cuerpo["codigo"] = codigo
    return JSONResponse(cuerpo, status_code=estado, headers=cabeceras)


def instalar(app: FastAPI, pool: ConnectionPool, verificador: VerificadorTokens, reloj: Callable[[], datetime],
             limite: LimitePedidos, cuentas: Cuentas | None, limite_altas: LimitePedidos,
             bot_telefono: str | None, pronostico: Pronostico | None = None) -> None:
    rutas = APIRouter(prefix="/api")
    limite_pronostico = LimitePedidos(MAXIMO_PRONOSTICO, VENTANA_PRONOSTICO)

    def cuenta(request: Request) -> UUID:
        """El token primero: sin sesión válida no se mira nada más del pedido. Después, el límite de pedidos de
        esa cuenta: el que se pasa no llega a la base."""
        encabezado = request.headers.get("authorization", "")
        token = encabezado[7:].strip() if encabezado[:7].lower() == "bearer " else None
        auth_id = verificador.auth_user_id(token)
        if auth_id is None:
            raise sin_sesion()
        controlar(limite, auth_id)
        return auth_id

    def controlar(cual: LimitePedidos, clave: UUID) -> None:
        if not cual.permitir(clave):
            raise ErrorApi(429, "demasiados_pedidos", "Demasiados pedidos. Esperá un momento.",
                           cabeceras={"Retry-After": str(cual.espera(clave))})

    def pedir_tiempo(usuario: UUID, ubicacion, viejo: bool = False) -> Tiempo:
        """El pronóstico de un punto. Siempre fuera de la transacción."""
        if pronostico is None:
            raise PronosticoNoDisponible()
        controlar(limite_pronostico, usuario)
        return pronostico.tiempo(ubicacion.latitud, ubicacion.longitud, viejo=viejo)

    def sesion(request: Request):
        return abrir_sesion(pool, cuenta(request))

    async def leer_json(request: Request) -> Any:
        crudo = await request.body()
        try:
            return json.loads(crudo) if crudo.strip() else None
        except (ValueError, RecursionError):     # RecursionError: un JSON anidado de más
            raise ErrorValidacion("El pedido no es válido.") from None

    async def con_cuerpo(request: Request, operacion: Callable[[Any, Any], Any], estado: int = 200,
                         es_carga: bool = False) -> Response:
        """Para los POST: token, después el cuerpo (JSON leído a mano, para que un cuerpo roto sin sesión dé 401 y
        no 422), y la operación en un hilo, porque la base es sincrónica. operacion(conn, cuerpo) corre en la
        transacción de la sesión y devuelve el cuerpo de la respuesta (None = sin cuerpo).

        En las cargas (es_carga) se respeta la clave contra duplicados: si ya se usó, se devuelve la misma
        respuesta sin volver a cargar."""
        auth_id = await run_in_threadpool(cuenta, request)
        clave = idempotencia.validar_clave(request.headers.get(idempotencia.ENCABEZADO)) if es_carga else None
        cuerpo = await leer_json(request)
        pedido = f"{request.method} {request.url.path}"

        def correr() -> tuple[int, Any]:
            for intento in (1, 2):
                try:
                    with abrir_sesion(pool, auth_id) as (conn, _s):
                        if clave is None:
                            return estado, operacion(conn, cuerpo)
                        h = idempotencia.huella(cuerpo)
                        previa = idempotencia.buscar(conn, clave, pedido, h)
                        if previa is not None:   # RB-18: lo que ve hoy quien reintenta, no lo que veía al guardar
                            codigo_previo, cuerpo_previo = previa
                            return codigo_previo, lo_que_ve(conn, cuerpo_previo)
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

    def _yo(s) -> dict:
        return {
            "usuario": {"id": str(s.usuario), "nombre": s.nombre},
            "establecimiento": {"id": str(s.establecimiento), "nombre": s.establecimiento_nombre},
            "rol": s.rol,
            "visibilidad": s.visibilidad,
            "es_administrador": s.es_administrador,
            "muestra_iva": s.muestra_iva,
            "telefono_por_verificar": s.telefono_por_verificar,
            "establecimientos": [{"id": str(i), "nombre": n, "rol": r} for i, n, r in s.establecimientos],
        }

    @rutas.get("/yo")
    def yo(request: Request):
        with sesion(request) as (_conn, s):
            return _yo(s)

    @rutas.post("/yo/establecimiento")
    async def cambiar_establecimiento(request: Request):
        """RF-28: el usuario con varios establecimientos pasa a otro suyo. Devuelve la sesión nueva, como /yo."""
        auth_id = await run_in_threadpool(cuenta, request)
        cuerpo = _objeto(await leer_json(request))
        elegido = _referencia(cuerpo.get("establecimiento_id"), "establecimiento_id", "Ese establecimiento no existe.")
        if elegido is None:
            raise ErrorValidacion("Falta el establecimiento.", "establecimiento_id")

        def correr():
            with abrir_sesion(pool, auth_id) as (conn, s):
                elegir_establecimiento(conn, s, elegido)
            with abrir_sesion(pool, auth_id) as (_conn, s):
                return _yo(s)

        return await run_in_threadpool(correr)

    # Lluvias (RF-35) ------------------------------------------------------------------------------------------------

    @rutas.get("/lluvias")
    def lluvias(request: Request, desde: str | None = None, hasta: str | None = None):
        with sesion(request) as (conn, _s):
            h = _fecha(hasta, "hasta") if hasta else hoy()
            d = _fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            lista = listar_lluvias(conn, d, h)
            resumen = resumen_lluvia(conn, d, h, incluir_zonas=True)
            return {
                "desde": d.isoformat(),
                "hasta": h.isoformat(),
                "total_mm": str(resumen.total_mm + Decimal("0.0")),
                "dias": [{"fecha": f.isoformat(), "mm": str(mm), "puntos": resumen.puntos[f]} for f, mm in resumen.dias],
                "zonas_por_dia": {f.isoformat(): zonas for f, zonas in resumen.zonas_por_dia.items()},
                "por_zonas": _por_zonas(conn, d, h),
                "comparacion_zonas": _comparacion_zonas(conn, lista, max(h, date(1, 1, 30)) - timedelta(days=29)),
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

    @rutas.post("/lluvias/mediciones/revisar")
    async def revisar_mediciones(request: Request):
        def operacion(conn, cuerpo):
            fecha, mediciones = _datos_mediciones(cuerpo)
            revisadas = validar_mediciones(conn, fecha, mediciones, hoy())
            dia = dia_de_lluvia(conn, fecha).con((str(p.id) if p else None, p and p.nombre, mm) for p, mm in revisadas)
            return {"fecha": fecha.isoformat(),
                    "mediciones": [{"punto_id": str(p.id) if p else None, "mm": str(mm)} for p, mm in revisadas],
                    "promedio_mm": str(dia.mm), "puntos": len(dia.contados),
                    "avisos": avisos_mediciones(conn, fecha, [p.id if p else None for p, _ in revisadas])}
        return await con_cuerpo(request, operacion)

    @rutas.post("/lluvias/mediciones", status_code=201)
    async def guardar_mediciones(request: Request):
        def operacion(conn, cuerpo):
            fecha, mediciones = _datos_mediciones(cuerpo)
            lluvias = [obtener_lluvia(conn, i) for i in cargar_mediciones(conn, fecha, mediciones, hoy())]
            dia = dia_de_lluvia(conn, fecha)
            return {"fecha": fecha.isoformat(), "promedio_mm": str(dia.mm), "puntos": len(dia.contados),
                    "lluvias": [_lluvia(l) for l in lluvias]}
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/lluvias/{lluvia_id}/anular", status_code=204)
    async def anular(request: Request, lluvia_id: str):
        def operacion(conn, cuerpo):
            motivo = _objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            anular_lluvia(conn, _uuid(lluvia_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)

    rutas_cuenta.instalar(rutas, pool, leer_json, con_cuerpo, cuentas, limite_altas, bot_telefono)
    rutas_labores.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_puntos_lluvia.instalar(rutas, sesion, con_cuerpo)
    rutas_combustible.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_silobolsas.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_granos.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_ordenes.instalar(rutas, sesion, con_cuerpo, hoy, pedir_tiempo, reloj)
    rutas_pronostico.instalar(rutas, sesion, reloj, pedir_tiempo)
    rutas_proyecciones.instalar(rutas, sesion, con_cuerpo)
    rutas_referencias.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_compras.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_desmontes.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_usos.instalar(rutas, sesion, con_cuerpo, hoy)
    rutas_historial.instalar(rutas, sesion, hoy, _lluvia)
    rutas_gastos.instalar(rutas, sesion, hoy)
    app.include_router(rutas)

    # Errores, siempre con el mismo cuerpo -----------------------------------------------------------------------

    @app.exception_handler(ErrorApi)
    def _error_api(_r, e: ErrorApi):
        return _error(e.estado, e.error, e.mensaje, e.campo, cabeceras=e.cabeceras)

    @app.exception_handler(NoExiste)
    def _no_existe(_r, e: NoExiste):
        return _error(404, "no_existe", str(e))

    @app.exception_handler(ErrorValidacion)
    def _validacion(_r, e: ErrorValidacion):
        return _error(422, "validacion", str(e), e.campo, e.codigo)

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

def _comparacion_zonas(conn, lluvias: list[LluviaCargada], desde: date) -> dict:
    zonas, general = comparar_zonas((l for l in lluvias if l.fecha >= desde), listar_puntos(conn))
    return {"general_mm": str(general) if general is not None else None,
            "zonas": [{"id": str(z.punto.id), "mm": str(z.mm) if z.mm is not None else None,
                       "total_mm": str(z.total_mm) if z.total_mm is not None else None,
                       "sin_medir": [f.isoformat() for f in z.sin_medir]} for z in zonas]}


def _por_zonas(conn, desde: date, hasta: date) -> list[dict]:
    """Los mm de cada día para cada grupo de zonas que usa algún lote."""
    grupos = {frozenset(z.id for z in l.zonas) for c in listar_campos(conn, archivados=True) for l in c.lotes if l.zonas}
    return [{"zonas": sorted(map(str, zonas)),
             "dias": [{"fecha": x.fecha.isoformat(), "mm": str(x.mm), "sin_medir": list(x.sin_medir)} for x in dias]}
            for zonas, dias in sorted(lluvia_de_zonas(conn, desde, hasta, grupos).items(), key=lambda g: sorted(map(str, g[0])))]


def _lluvia(l: LluviaCargada) -> dict:
    return {
        "id": str(l.id),
        "fecha": l.fecha.isoformat(),
        "mm": str(l.mm),
        "punto": {"id": str(l.punto_id), "nombre": l.punto} if l.punto_id else None,
        "origen": l.origen,
        "creado_por": {"id": str(l.creado_por), "nombre": l.creado_por_nombre},
        "creado_en": l.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": l.puede_anular,
    }


def _datos_lluvia(cuerpo) -> tuple[date, str]:
    datos = _objeto(cuerpo)
    if datos.get("fecha") is None:
        raise ErrorValidacion("Falta la fecha.", "fecha")
    return _fecha(datos["fecha"], "fecha"), _mm(datos.get("mm"), "mm")


def _mm(mm, campo: str) -> str:
    if mm is None or (isinstance(mm, str) and not mm.strip()):
        raise ErrorValidacion("Faltan los mm.", campo)
    if not isinstance(mm, str):                 # NUMERIC viaja como texto, nunca como número de JSON
        raise ErrorValidacion("Los mm tienen que ir como texto, por ejemplo \"12.5\".", campo)
    return mm


def _datos_mediciones(cuerpo) -> tuple[date, list[tuple[UUID | None, str]]]:
    datos = _objeto(cuerpo)
    if datos.get("fecha") is None:
        raise ErrorValidacion("Falta la fecha.", "fecha")
    fecha = _fecha(datos["fecha"], "fecha")
    lista = datos.get("mediciones")
    if not isinstance(lista, list) or not all(isinstance(m, dict) for m in lista):
        raise ErrorValidacion("El pedido no es válido.", "mediciones")
    return fecha, [(_referencia(m.get("punto_id"), f"mediciones.{n}.punto_id", "El punto de lluvia no existe."),
                    _mm(m.get("mm"), f"mediciones.{n}.mm")) for n, m in enumerate(lista)]


