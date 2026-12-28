"""Historial para el panel: el de un lote y el de todo el establecimiento, con filtros (contrato: docs/api-panel.md;
RF-38, HU-19, RB-18, RB-25, RNF-16).

Usa las mismas operaciones que el bot (micampo.operaciones.historial). Cada carga lleva el mismo cuerpo que su listado
(GET /api/labores, /api/desmontes, /api/lluvias, /api/combustible, /api/compras y /api/silobolsas), con los mismos
permisos.
"""
import base64
from collections.abc import Callable
from datetime import date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import campos as op_campos
from micampo.operaciones import historial as op
from micampo.operaciones.comun import sin_importes, ve_costos
from micampo.operaciones.labores import historia_de
from micampo.panel.datos import fecha, referencia, uuid_de
from micampo.panel.rutas_combustible import _carga as _gasoil
from micampo.panel.rutas_compras import _compra
from micampo.panel.rutas_desmontes import _desmonte
from micampo.panel.rutas_granos import grano
from micampo.panel.rutas_labores import _labor, _lote, cambios_json
from micampo.panel.rutas_silobolsas import _silobolsa
from micampo.panel.rutas_usos import cuerpo_de_uso

DIAS_POR_DEFECTO = 365                           # el historial de un lote
DIAS_HISTORIAL = 30                              # el del establecimiento, como los listados
LIMITE, LIMITE_MAXIMO = 30, 100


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
                elif e.tipo == "silobolsa":
                    cuerpo = _silobolsa(e.silobolsa)
                elif e.tipo == "grano":
                    cuerpo = grano(e.grano)
                else:
                    cuerpo = lluvia(e.lluvia)
                cargas.append({"tipo": e.tipo, "fecha": e.fecha.isoformat(), e.tipo: cuerpo})
            return {"lote": {**_lote(lote), "campo": lote.campo}, "desde": d.isoformat(), "hasta": h.isoformat(),
                    "cargas": cargas}

    @rutas.get("/historial")
    def historial_con_filtros(request: Request, desde: str | None = None, hasta: str | None = None,
                              tipo: str | None = None, lote: str | None = None, persona: str | None = None,
                              anuladas: str | None = None, ver: str | None = None, limite: str | None = None,
                              cursor: str | None = None):
        with sesion(request) as (conn, _s):
            h = fecha(hasta, "hasta") if hasta else hoy()
            d = fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_HISTORIAL)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            if ver and ver != "costo-incompleto":
                raise ErrorValidacion("Ese filtro no existe.", "ver")
            quien = persona if persona == op.ADMINISTRADOR else referencia(
                persona or None, "persona", "Esa persona no existe.")
            pagina = op.buscar_cargas(
                conn, d, h, tipo=tipo or None, lote_id=referencia(lote or None, "lote", "El lote no existe."),
                persona=quien, anuladas=anuladas or "sin", costo_incompleto=bool(ver), limite=_limite(limite),
                despues_de=_leer_cursor(cursor) if cursor else None)
            costos = ve_costos(conn)
            cargas = []
            for c in pagina.cargas:
                cuerpo = cuerpos[c.tipo](c.carga)
                if not costos:
                    cuerpo = sin_importes(cuerpo)
                carga = {"tipo": c.tipo, "fecha": c.posicion.fecha.isoformat(), c.tipo: cuerpo}
                if c.anulacion:
                    carga["anulacion"] = _anulacion(c.anulacion)
                cargas.append(carga)
            return {"desde": d.isoformat(), "hasta": h.isoformat(), "total": pagina.total, "cargas": cargas,
                    "siguiente": _cursor(pagina.siguiente) if pagina.siguiente else None}

    cuerpos = {"labor": _labor, "lluvia": lluvia, "gasoil": _gasoil, "desmonte": _desmonte, "compra": _compra,
               "silobolsa": _silobolsa, "uso": cuerpo_de_uso, "grano": grano}

    @rutas.get("/historial/personas")
    def personas(request: Request):
        with sesion(request) as (conn, _s):
            return {"personas": [{"id": str(x.id), "nombre": x.nombre, "activa": x.activa}
                                 for x in op.personas_del_historial(conn)]}

    @rutas.get("/labores/{labor_id}")
    def una_labor(request: Request, labor_id: str):
        with sesion(request) as (conn, _s):
            labor, anulacion = op.labor_del_historial(conn, uuid_de(labor_id))
            h = historia_de(conn, labor)
            return {"labor": _labor(labor), "anulacion": _anulacion(anulacion) if anulacion else None,
                    "edicion": {"cargada_por": {"id": str(h.creado_por), "nombre": h.creado_por_nombre},
                                "cargada_en": h.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
                                "cargada_desde": h.origen, "cambios": cambios_json(h.cambios)} if h else None}


def _anulacion(a: op.Anulacion) -> dict:
    return {"anulada_en": a.anulada_en.astimezone(ZONA).isoformat(timespec="seconds"),
            "anulada_por": {"id": str(a.anulada_por), "nombre": a.anulada_por_nombre},
            "origen": a.origen, "motivo": a.motivo}


def _limite(valor: str | None) -> int:
    if not valor:
        return LIMITE
    if not (valor.isascii() and valor.isdigit() and len(valor) <= 3 and 1 <= int(valor) <= LIMITE_MAXIMO):
        raise ErrorValidacion(f"El límite tiene que ser un número entre 1 y {LIMITE_MAXIMO}.", "limite")
    return int(valor)


def _cursor(p: op.Posicion) -> str:
    """Opaco para el panel: lo devuelve tal cual para pedir la página siguiente."""
    crudo = f"{p.fecha.isoformat()}|{p.creado_en.isoformat()}|{p.id}"
    return base64.urlsafe_b64encode(crudo.encode()).decode().rstrip("=")


def _leer_cursor(valor: str) -> op.Posicion:
    try:
        dia, creado, id_ = base64.urlsafe_b64decode(valor.encode("ascii") + b"=" * (-len(valor) % 4)).decode().split("|")
        creado_en = datetime.fromisoformat(creado)
        if creado_en.tzinfo is None:
            raise ValueError("sin huso")
        return op.Posicion(date.fromisoformat(dia), creado_en, UUID(id_))
    except ValueError:                           # incluye base64, UTF-8 y ASCII inválidos
        raise ErrorValidacion("Esa página no existe.", "cursor") from None
