"""Endpoints del combustible (contrato: docs/api-panel.md). Cargas de gasoil como nota informativa,
ni costo ni stock, con el precio opcional (decisión del 21/12/2026; RF-45). El encargado sin costos ve las cargas sin importes (RB-18)."""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import combustible as op
from micampo.operaciones.comun import sin_importes, ve_costos
from micampo.panel.datos import fecha as _fecha, fecha_requerida, numero_texto, objeto, uuid_de

DIAS_POR_DEFECTO = 30


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/combustible")
    def listar(request: Request, desde: str | None = None, hasta: str | None = None):
        with sesion(request) as (conn, _s):
            h = _fecha(hasta, "hasta") if hasta else hoy()
            d = _fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            lista = op.listar_combustible(conn, d, h)
            r = {"desde": d.isoformat(), "hasta": h.isoformat(),
                 "litros": str(sum((c.litros for c in lista), start=Decimal("0.00"))),
                 "total_usd": str(sum((c.total_usd for c in lista if c.total_usd is not None), start=Decimal("0.00"))),
                 "cargas": [_carga(c) for c in lista]}
            return r if ve_costos(conn) else sin_importes(r)

    @rutas.post("/combustible/revisar")
    async def revisar(request: Request):
        def operacion(conn, cuerpo):
            d = _datos(cuerpo, hoy())
            r = {"fecha": d.fecha.isoformat(), "litros": str(d.litros), "moneda": d.moneda,
                 "precio_litro": _texto(d.precio_litro), "importe_total": _texto(d.total)}
            return r if ve_costos(conn) else sin_importes(r)
        return await con_cuerpo(request, operacion)

    @rutas.post("/combustible", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            r = _carga(op.obtener_combustible(conn, op.cargar_combustible(conn, _datos(cuerpo, hoy()))))
            return r if ve_costos(conn) else sin_importes(r)
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/combustible/{combustible_id}/anular", status_code=204)
    async def anular(request: Request, combustible_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op.anular_combustible(conn, uuid_de(combustible_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _texto(valor) -> str | None:
    return None if valor is None else str(valor)


def _datos(cuerpo, hoy: date) -> op.DatosCombustible:
    d = objeto(cuerpo)
    if d.get("tipo_cambio") is not None:         # RN-16: va el actual (decisión del 4/12/2026)
        raise ErrorValidacion("El tipo de cambio no se carga: se usa el actual.", "tipo_cambio")
    return op.preparar_combustible(
        hoy=hoy, fecha=fecha_requerida(d), litros=numero_texto(d.get("litros"), "litros", "los litros"),
        precio_litro=numero_texto(d.get("precio_litro"), "precio_litro", "el precio por litro"),
        total=numero_texto(d.get("importe_total"), "importe_total", "el total"), moneda=d.get("moneda"))


def _carga(c: op.CombustibleCargado) -> dict:
    return {
        "id": str(c.id),
        "fecha": c.fecha.isoformat(),
        "litros": str(c.litros),
        "moneda": c.moneda,
        "precio_litro": _texto(c.precio_litro),
        "importe_total": _texto(c.importe_total),
        "tipo_cambio": _texto(c.tipo_cambio),
        "total_usd": _texto(c.total_usd),
        "precio_litro_usd": _texto(c.precio_litro_usd),
        "origen": c.origen,
        "creado_por": {"id": str(c.creado_por), "nombre": c.creado_por_nombre},
        "creado_en": c.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": c.puede_anular,
    }
