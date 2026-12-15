"""Historial de un lote para el panel (contrato: docs/api-panel.md; RB-18, RB-25, RNF-16).

Usa la misma operación que el bot (micampo.operaciones.historial). Cada carga lleva el mismo cuerpo que su listado
(GET /api/labores, /api/desmontes y /api/lluvias), con los mismos permisos.
"""
from collections.abc import Callable
from datetime import date, timedelta

from fastapi import APIRouter, Request

from micampo.operaciones import ErrorValidacion
from micampo.operaciones import campos as op_campos
from micampo.operaciones import historial as op
from micampo.operaciones.comun import sin_importes, ve_costos
from micampo.panel.datos import fecha, uuid_de
from micampo.panel.rutas_desmontes import _desmonte
from micampo.panel.rutas_labores import _labor, _lote

DIAS_POR_DEFECTO = 365


def instalar(rutas: APIRouter, sesion: Callable, hoy: Callable[[], date], lluvia: Callable) -> None:
    """`lluvia` arma el cuerpo de una lluvia como GET /api/lluvias (vive en micampo.panel.rutas)."""

    @rutas.get("/lotes/{lote_id}/historial")
    def historial(request: Request, lote_id: str, desde: str | None = None, hasta: str | None = None,
                  tipo_labor: str | None = None):
        with sesion(request) as (conn, _s):
            lote = op_campos.obtener_lote(conn, uuid_de(lote_id))
            h = fecha(hasta, "hasta") if hasta else hoy()
            d = fecha(desde, "desde") if desde else max(h, date(2, 1, 1)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            costos = ve_costos(conn)
            cargas = []
            for e in op.historial(conn, [lote.id], d, h, tipo_labor=tipo_labor):
                if e.tipo == "labor":
                    cuerpo = _labor(e.labor)
                elif e.tipo == "desmonte":
                    cuerpo = _desmonte(e.desmonte) if costos else sin_importes(_desmonte(e.desmonte))
                else:
                    cuerpo = lluvia(e.lluvia)
                cargas.append({"tipo": e.tipo, "fecha": e.fecha.isoformat(), e.tipo: cuerpo})
            return {"lote": {**_lote(lote), "campo": lote.campo}, "desde": d.isoformat(), "hasta": h.isoformat(),
                    "cargas": cargas}
