"""Endpoints de la calculadora de margen, «¿Cuánto me deja?» (contrato: docs/api-panel.md; mejoras de diciembre, punto 2).
La ve quien ve todo y la guarda solo el dueño (RB-18): lo controla la operación."""
from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Request

from micampo.operaciones import proyecciones as op
from micampo.panel.datos import numero_json, numero_texto, objeto, referencia, uuid_de

# Los números del pedido, con el nombre que lleva cada uno en los mensajes.
_NUMEROS = {"malo": "el rinde malo", "normal": "el rinde normal", "bueno": "el rinde bueno", "precio": "el precio de venta",
            "flete": "el flete y comisión", "falta_gastar": "lo que queda por gastar", "gastos_a_mano": "el gasto por ha",
            "cosecha": "la cosecha", "alquiler": "el alquiler"}


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/proyecciones")
    def listar(request: Request):
        with sesion(request) as (conn, _s):
            lista = op.calculadoras(conn)
            return {"lotes": [_calculadora(c) for c in lista.lotes],
                    "sin_cultivo": [{"id": str(l.id), "nombre": l.nombre, "campo": l.campo} for l in lista.sin_cultivo],
                    "cerrados": [_calculadora(c) for c in lista.cerrados]}

    @rutas.get("/lotes/{lote_id}/proyeccion")
    def una(request: Request, lote_id: str):
        with sesion(request) as (conn, _s):
            return _calculadora(op.calculadora(conn, uuid_de(lote_id)))

    @rutas.put("/lotes/{lote_id}/proyeccion")
    async def guardar(request: Request, lote_id: str):
        def operacion(conn, cuerpo):
            lote = uuid_de(lote_id)
            op.guardar(conn, lote, _datos(objeto(cuerpo)), hoy())
            return _calculadora(op.calculadora(conn, lote))
        return await con_cuerpo(request, operacion)


def _datos(d: dict) -> op.Datos:
    return op.preparar(ciclo_id=referencia(d.get("ciclo_id"), "ciclo_id", "Esa campaña no existe."), campo=d.get("campo"),
                       **{k: numero_texto(d.get(k), k, nombre) for k, nombre in _NUMEROS.items()})


def _calculadora(c: op.Calculadora | None) -> dict | None:
    if c is None:
        return None
    g, r = c.guardada, c.resultado
    return {
        "lote": {"id": str(c.lote_id), "nombre": c.lote, "campo": c.campo},
        "ciclo": {"id": str(c.ciclo_id), "nombre": c.ciclo},
        "cerrado": c.cerrado and c.cerrado.isoformat(),
        "cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo},
        "ha": numero_json(c.ha),
        "gastado_ha": numero_json(c.gastado_ha),
        "incompletas": c.incompletas,
        "precio": numero_json(c.precio_t),
        "flete": numero_json(c.flete_t),
        "guardada": g and {
            "malo": numero_json(g.malo), "normal": numero_json(g.normal), "bueno": numero_json(g.bueno),
            "falta_gastar": numero_json(g.falta_gastar_ha), "gastos_a_mano": numero_json(g.gastos_a_mano_ha),
            "cosecha": numero_json(g.cosecha_ha), "campo": g.campo, "alquiler": numero_json(g.alquiler)},
        "cargado_despues": numero_json(c.cargado_despues),
        "resultado": r and {
            "escenarios": [{"nombre": e.nombre, "rinde": numero_json(e.rinde), "por_ha": numero_json(e.por_ha),
                            "lote": numero_json(e.del_lote)} for e in r.escenarios],
            "para_no_perder": numero_json(r.para_no_perder)},
    }


def para_pagar_json(p: op.ParaPagar | None) -> dict | None:
    return p and {"costo_ha": numero_json(p.costo_ha), "kg_ha": numero_json(p.kg_ha), "grano": p.grano, "falta": p.falta}
