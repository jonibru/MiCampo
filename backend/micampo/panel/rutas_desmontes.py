"""Endpoints del desmonte (RF-02, RN-18; contrato: docs/api-panel.md). El costo va al establecimiento; el encargado
sin costos ve los desmontes sin importes (RB-18)."""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import desmontes as op
from micampo.operaciones.comun import sin_importes, ve_costos
from micampo.panel.datos import fecha as _fecha, fecha_requerida, numero_texto, objeto, referencia, uuid_de

DIAS_POR_DEFECTO = 365


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/desmontes")
    def listar(request: Request, desde: str | None = None, hasta: str | None = None, lote_id: str | None = None):
        with sesion(request) as (conn, _s):
            h = _fecha(hasta, "hasta") if hasta else hoy()
            d = _fecha(desde, "desde") if desde else max(h, date(1, 12, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            lote = referencia(lote_id, "lote_id", "El lote no existe.") if lote_id is not None else None
            lista = op.listar_desmontes(conn, d, h, lote)
            r = {"desde": d.isoformat(), "hasta": h.isoformat(),
                 "ha": str(sum((x.ha for x in lista), start=Decimal("0.00"))),
                 "costo_usd": str(sum((x.costo_usd for x in lista), start=Decimal("0.00"))),
                 "desmontes": [_desmonte(x) for x in lista]}
            return r if ve_costos(conn) else sin_importes(r)

    @rutas.post("/desmontes/revisar")
    async def revisar(request: Request):
        def operacion(conn, cuerpo):
            d = _datos(cuerpo, hoy())
            op.controlar_lote(conn, d)
            r = {"lote_id": str(d.lote_id), "fecha": d.fecha.isoformat(), "ha": str(d.ha),
                 "costo": {"importe": str(d.costo_ha if d.costo_ha is not None else d.costo_total),
                           "por": "ha" if d.costo_ha is not None else "total", "moneda": d.moneda}}
            return r if ve_costos(conn) else sin_importes(r)
        return await con_cuerpo(request, operacion)

    @rutas.post("/desmontes", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            r = _desmonte(op.obtener_desmonte(conn, op.cargar_desmonte(conn, _datos(cuerpo, hoy()))))
            return r if ve_costos(conn) else sin_importes(r)
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/desmontes/{desmonte_id}/anular", status_code=204)
    async def anular(request: Request, desmonte_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op.anular_desmonte(conn, uuid_de(desmonte_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _texto(valor) -> str | None:
    return None if valor is None else str(valor)


def _datos(cuerpo, hoy: date) -> op.DatosDesmonte:
    d = objeto(cuerpo)
    costo = d.get("costo")
    if costo is None:
        raise ErrorValidacion("Falta el costo.", "costo.importe")
    costo = objeto(costo)
    if costo.get("tipo_cambio") is not None:     # RN-16: va el actual (decisión del 4/12/2026)
        raise ErrorValidacion("El tipo de cambio no se carga: se usa el actual.", "costo.tipo_cambio")
    return op.preparar_desmonte(
        hoy=hoy, lote_id=referencia(d.get("lote_id"), "lote_id", "El lote no existe."), fecha=fecha_requerida(d),
        ha=numero_texto(d.get("ha"), "ha", "las ha"),
        importe=numero_texto(costo.get("importe"), "costo.importe", "el importe"), por=costo.get("por"),
        moneda=costo.get("moneda"))


def _desmonte(x: op.DesmonteCargado) -> dict:
    return {
        "id": str(x.id),
        "lote": {"id": str(x.lote_id), "nombre": x.lote_nombre, "campo": x.campo_nombre},
        "fecha": x.fecha.isoformat(),
        "ha": str(x.ha),
        "costo": {"importe": str(x.costo_ha if x.costo_ha is not None else x.importe_total),
                  "por": "ha" if x.costo_ha is not None else "total", "moneda": x.moneda,
                  "tipo_cambio": _texto(x.tipo_cambio)},
        "costo_usd": str(x.costo_usd),
        "origen": x.origen,
        "creado_por": {"id": str(x.creado_por), "nombre": x.creado_por_nombre},
        "creado_en": x.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": x.puede_anular,
    }
