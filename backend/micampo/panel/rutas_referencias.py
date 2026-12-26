"""Endpoints de las referencias por cultivo y del alquiler de cada campo (contrato: docs/api-panel.md; RF-47, RN-29).
Los ve quien ve todo y los cambia solo el dueño (RB-18): lo controla la operación."""
from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Request

from micampo.operaciones import referencias as op
from micampo.operaciones.gastos import campana_actual
from micampo.panel.datos import numero_json, numero_texto, objeto, referencia, uuid_de

_NUMEROS = {"malo": "el rinde malo", "normal": "el rinde normal", "bueno": "el rinde bueno", "cosecha": "la cosecha",
            "precio": "el precio de venta", "flete": "el flete y comisión",
            "gasto_total": "el gasto total"}


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/referencias")
    def listar(request: Request):
        with sesion(request) as (conn, _s):
            return _referencias(conn)

    @rutas.put("/referencias/{cultivo_id}")
    async def guardar(request: Request, cultivo_id: str):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            op.guardar_referencia(conn, uuid_de(cultivo_id), hoy=hoy(),
                                  **{k: numero_texto(d.get(k), k, nombre) for k, nombre in _NUMEROS.items()})
            return _referencias(conn)
        return await con_cuerpo(request, operacion)

    @rutas.get("/alquileres")
    def alquileres(request: Request):
        with sesion(request) as (conn, _s):
            return _alquileres(conn, hoy())

    @rutas.put("/campos/{campo_id}/alquiler")
    async def guardar_alquiler(request: Request, campo_id: str):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            op.guardar_alquiler(conn, uuid_de(campo_id), campana_anio=d.get("campana"), modo=d.get("modo"),
                                alquiler=numero_texto(d.get("alquiler"), "alquiler", "el alquiler"),
                                cultivo_id=referencia(d.get("cultivo_id"), "cultivo_id", "Ese cultivo no existe."))
            return _alquileres(conn, hoy())
        return await con_cuerpo(request, operacion)


def _referencias(conn) -> dict:
    return {"cultivos": [{
        "cultivo": {"id": str(r.cultivo_id), "nombre": r.cultivo}, "malo": numero_json(r.malo), "normal": numero_json(r.normal),
        "bueno": numero_json(r.bueno), "cosecha": numero_json(r.cosecha_ha),
        "precio": numero_json(r.precio_t), "precio_desde": r.precio_desde and r.precio_desde.isoformat(),
        "flete": numero_json(r.flete_t), "gasto_total": numero_json(r.gasto_total_ha),
        "vigente_desde": r.vigente_desde and r.vigente_desde.isoformat()} for r in op.referencias(conn)]}


def _alquileres(conn, hoy: date) -> dict:
    return {"campana": campana_actual(hoy), "alquileres": [{
        "campo_id": str(a.campo_id), "campana": a.campana_anio, "modo": a.modo, "alquiler": numero_json(a.alquiler),
        "cultivo": a.cultivo and {"id": str(a.cultivo_id), "nombre": a.cultivo}} for a in op.alquileres(conn)]}
