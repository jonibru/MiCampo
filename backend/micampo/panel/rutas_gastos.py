"""Gasto por lote, campaña, establecimiento y período para el panel (contrato: docs/api-panel.md; RN-10, RN-18, RF-39, RB-18, RNF-16).

Usa la misma operación que el bot (micampo.operaciones.gastos): los mismos números (HU-07). Sin costos habilitados
responde 403 (SinPermiso), con el mismo mensaje que el bot.
"""
from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Request

from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones import campos as op_campos
from micampo.operaciones import gastos as op
from micampo.panel.datos import fecha, iva_json, uuid_de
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


MAX_DIAS = 3 * 366          # un período del panel: hasta tres años


def _usd(x) -> str | None:
    return str(x) if x is not None else None


def _rubro(r: op.RubroLabor) -> dict:
    return {"tipo_labor": r.tipo_labor, "nombre": r.nombre, "labores": r.labores, "total_usd": str(r.total_usd),
            "total_ha_usd": _usd(r.total_ha_usd), "incompletas": r.incompletas}


def _pendiente(p: op.Pendiente) -> dict:
    return {"labor_id": str(p.labor_id), "fecha": p.fecha.isoformat(), "tipo_labor": p.tipo_labor,
            "lote": {"id": str(p.lote_id), "nombre": p.lote}, "falta": p.falta}


def _desmonte(d: op.DesmonteDelLote) -> dict:
    return {"id": str(d.id), "fecha": d.fecha.isoformat(), "ha": str(d.ha), "costo_usd": str(d.costo_usd)}


def _iva(x) -> dict:
    """El IVA de los insumos, aparte: no está sumado en ningún total. Sin la clave si no se muestra."""
    return {} if x.iva is None else {"iva": iva_json(x.iva)}


def _usos(x) -> dict:
    """Lo usado de silobolsas, repuestos y otros: gasto del establecimiento (RF-19)."""
    return {"usos_usd": str(x.usos_usd), "usos": x.usos, "usos_sin_precio": x.usos_sin_precio}


def _totales(x) -> dict:
    return {"servicios_usd": str(x.servicios_usd), "insumos_usd": str(x.insumos_usd),
            "embolsado_usd": str(x.embolsado_usd), "total_usd": str(x.total_usd),
            "total_ha_usd": _usd(x.total_ha_usd),
            "ha_limpias": str(x.ha_limpias), "labores": x.labores, "incompletas": x.incompletas,
            "por_labor": [_rubro(r) for r in x.por_labor], "pendientes": [_pendiente(p) for p in x.pendientes],
            **_iva(x)}


def _ciclo(c: op.GastoCiclo) -> dict:
    return {"id": str(c.ciclo_id), "nombre": c.ciclo, "estado": c.estado,
            "lote": {"id": str(c.lote_id), "nombre": c.lote, "campo": c.campo},
            "cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo} if c.cultivo_id else None,
            "campana": c.campana_anio, "fecha_inicio": c.fecha_inicio.isoformat(),
            "fecha_cierre": c.fecha_cierre.isoformat() if c.fecha_cierre else None, **_totales(c),
            "desmontes": [_desmonte(d) for d in c.desmontes]}


def _campana_dict(c: op.GastoCampana, con_ciclos: bool = True) -> dict:
    salida = {"cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo}, "campana": c.campana_anio,
              "nombre": c.nombre, **_totales(c)}
    return {**salida, "ciclos": [_ciclo(x) for x in c.ciclos]} if con_ciclos else salida


def instalar(rutas: APIRouter, sesion: Callable, hoy: Callable[[], date]) -> None:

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
            return _campana_dict(op.gasto_campana(conn, cultivo, anio))

    @rutas.get("/establecimiento/gasto")
    def gasto_establecimiento(request: Request, campana: str | None = None):
        """Todo el año agrícola: cada grano, los lotes en preparación, los desmontes y lo usado (RF-19); sin el gasoil."""
        with sesion(request) as (conn, _s):
            anio = _campana(campana) or op.campana_actual(hoy())
            e = op.gasto_establecimiento(conn, anio)
            return {"campana": e.campana_anio, "nombre": e.nombre, "desde": e.desde.isoformat(),
                    "hasta": e.hasta.isoformat(), "produccion_usd": str(e.produccion_usd),
                    "desmontes_usd": str(e.desmontes_usd),
                    "desmontes_ha": str(e.desmontes_ha), "total_usd": str(e.total_usd), "ha": str(e.ha),
                    "total_ha_usd": _usd(e.total_ha_usd), "incompletas": e.incompletas,
                    **_usos(e), "pendientes": [_pendiente(p) for p in e.pendientes],
                    "campanas": [_campana_dict(c, con_ciclos=False) for c in e.campanas],
                    "en_preparacion": [_ciclo(c) for c in e.en_preparacion], **_iva(e)}

    @rutas.get("/gasto")
    def gasto_periodo(request: Request, desde: str | None = None, hasta: str | None = None,
                      lote_id: str | None = None):
        """Lo gastado entre dos fechas, de un lote o de todo el establecimiento (pedido 15/12)."""
        with sesion(request) as (conn, _s):
            if not desde:
                raise ErrorValidacion("Falta la fecha desde.", "desde")
            d = fecha(desde, "desde")
            h = fecha(hasta, "hasta") if hasta else hoy()
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            if (h - d).days > MAX_DIAS:
                raise ErrorValidacion("El período puede ser de hasta tres años.", "desde")
            lote = None
            if lote_id:
                try:
                    lote = op_campos.obtener_lote(conn, uuid_de(lote_id))
                except NoExiste:
                    raise ErrorValidacion("Ese lote no existe.", "lote_id") from None
            g = op.gasto_periodo(conn, d, h, lote_ids=[lote.id] if lote else None)
            return {"desde": g.desde.isoformat(), "hasta": g.hasta.isoformat(),
                    "lote": {"id": str(lote.id), "nombre": lote.nombre, "campo": lote.campo} if lote else None,
                    "servicios_usd": str(g.servicios_usd), "insumos_usd": str(g.insumos_usd),
                    "embolsado_usd": str(g.embolsado_usd), "labores_usd": str(g.labores_usd),
                    "desmontes_usd": str(g.desmontes_usd), **_usos(g),
                    "total_usd": str(g.total_usd), "ha": str(g.ha), "total_ha_usd": _usd(g.total_ha_usd),
                    "labores": g.labores, "incompletas": g.incompletas,
                    "por_labor": [_rubro(r) for r in g.por_labor],
                    "pendientes": [_pendiente(p) for p in g.pendientes],
                    "desmontes": [_desmonte(x) for x in g.desmontes], **_iva(g)}
