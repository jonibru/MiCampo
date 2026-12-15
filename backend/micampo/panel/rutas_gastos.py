"""Gasto por lote y por campaña para el panel (contrato: docs/api-panel.md; RN-10, RN-18, RF-39, RB-18, RNF-16).

Usa la misma operación que el bot (micampo.operaciones.gastos): los mismos números (HU-07). Sin costos habilitados
responde 403 (SinPermiso), con el mismo mensaje que el bot.
"""
from collections.abc import Callable

from fastapi import APIRouter, Request

from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones import campos as op_campos
from micampo.operaciones import gastos as op
from micampo.panel.datos import uuid_de
from micampo.panel.rutas_labores import _lote


def _campana(valor: str | None) -> int | None:
    if valor is None or valor == "":
        return None
    if not valor.isdigit() or not 2000 <= int(valor) <= 2100:
        raise ErrorValidacion("La campaña es el año en que empieza, por ejemplo 2026 para la 2026/27.", "campana")
    return int(valor)


def _cultivo(valor: str | None, obligatorio: bool):
    if valor is None or valor == "":
        if obligatorio:
            raise ErrorValidacion("Falta el cultivo.", "cultivo_id")
        return None
    try:
        return uuid_de(valor)
    except NoExiste:
        raise ErrorValidacion("Ese cultivo no existe.", "cultivo_id") from None


def _rubro(r: op.RubroLabor) -> dict:
    return {"tipo_labor": r.tipo_labor, "nombre": r.nombre, "labores": r.labores, "total_usd": str(r.total_usd),
            "incompletas": r.incompletas}


def _totales(x) -> dict:
    return {"servicios_usd": str(x.servicios_usd), "insumos_usd": str(x.insumos_usd),
            "embolsado_usd": str(x.embolsado_usd), "total_usd": str(x.total_usd),
            "total_ha_usd": str(x.total_ha_usd) if x.total_ha_usd is not None else None,
            "ha_limpias": str(x.ha_limpias), "labores": x.labores, "incompletas": x.incompletas,
            "por_labor": [_rubro(r) for r in x.por_labor]}


def _ciclo(c: op.GastoCiclo) -> dict:
    return {"id": str(c.ciclo_id), "nombre": c.ciclo, "estado": c.estado,
            "lote": {"id": str(c.lote_id), "nombre": c.lote, "campo": c.campo},
            "cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo} if c.cultivo_id else None,
            "campana": c.campana_anio, "fecha_inicio": c.fecha_inicio.isoformat(),
            "fecha_cierre": c.fecha_cierre.isoformat() if c.fecha_cierre else None, **_totales(c),
            "desmontes": [{"id": str(d.id), "fecha": d.fecha.isoformat(), "ha": str(d.ha),
                           "costo_usd": str(d.costo_usd)} for d in c.desmontes]}


def instalar(rutas: APIRouter, sesion: Callable) -> None:

    @rutas.get("/lotes/{lote_id}/gasto")
    def gasto_lote(request: Request, lote_id: str, campana: str | None = None, cultivo_id: str | None = None):
        with sesion(request) as (conn, _s):
            lote = op_campos.obtener_lote(conn, uuid_de(lote_id))
            anio, cultivo = _campana(campana), _cultivo(cultivo_id, obligatorio=False)
            ciclos = op.gasto_lote(conn, lote.id, campana_anio=anio, cultivo_id=cultivo)
            return {"lote": {**_lote(lote), "campo": lote.campo}, "ciclos": [_ciclo(c) for c in ciclos]}

    @rutas.get("/campanas/gasto")
    def gasto_campana(request: Request, cultivo_id: str | None = None, campana: str | None = None):
        with sesion(request) as (conn, _s):
            cultivo = _cultivo(cultivo_id, obligatorio=True)
            anio = _campana(campana)
            if anio is None:
                raise ErrorValidacion("Falta la campaña.", "campana")
            c = op.gasto_campana(conn, cultivo, anio)
            return {"cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo}, "campana": c.campana_anio,
                    "nombre": c.nombre, **_totales(c), "ciclos": [_ciclo(x) for x in c.ciclos]}
