"""Endpoints de la calculadora de margen, «¿Cuánto me deja?» (contrato: docs/api-panel.md; mejoras de diciembre, punto 2).
La ve quien ve todo y la guarda solo el dueño (RB-18): lo controla la operación."""
from collections.abc import Callable

from fastapi import APIRouter, Request

from micampo.operaciones import proyecciones as op
from micampo.panel.datos import numero_json, numero_texto, objeto, referencia, uuid_de

# Los números del pedido, con el nombre que lleva cada uno en los mensajes.
_NUMEROS = {"malo": "el rinde malo", "normal": "el rinde normal", "bueno": "el rinde bueno", "precio": "el precio de venta",
            "flete": "el flete y comisión", "falta_gastar": "lo que queda por gastar", "gastos_a_mano": "el gasto por ha",
            "cosecha": "la cosecha", "alquiler": "el alquiler"}


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable) -> None:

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
            op.guardar(conn, lote, _datos(objeto(cuerpo)))
            return _calculadora(op.calculadora(conn, lote))
        return await con_cuerpo(request, operacion)


def _datos(d: dict) -> op.Datos:
    return op.preparar(ciclo_id=referencia(d.get("ciclo_id"), "ciclo_id", "Esa campaña no existe."), campo=d.get("campo"),
                       **{k: numero_texto(d.get(k), k, nombre) for k, nombre in _NUMEROS.items()})


def _calculadora(c: op.Calculadora | None) -> dict | None:
    if c is None:
        return None
    d, g = c.datos, c.guardada
    return {
        "lote": {"id": str(c.lote_id), "nombre": c.lote, "campo": c.campo, "campo_id": str(d.campo_id)},
        "ciclo": {"id": str(c.ciclo_id), "nombre": c.ciclo, "campana": c.campana_anio},
        "cerrado": c.cerrado and c.cerrado.isoformat(),
        "cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo},
        "ha": numero_json(c.ha),
        "gastado_ha": numero_json(c.gastado_ha),
        "incompletas": c.incompletas,
        "precio": numero_json(d.precio_t),
        "flete": numero_json(d.flete_t),
        "datos": {
            "faltan": c.faltan, "precio_desde": d.precio_desde and d.precio_desde.isoformat(),
            "malo": numero_json(d.malo), "normal": numero_json(d.normal), "bueno": numero_json(d.bueno),
            "gasto_total": numero_json(d.gasto_total_ha), "falta_gastar": numero_json(c.falta_gastar_ha),
            "cosecha": numero_json(d.cosecha_ha),
            "alquiler": d.modo and {
                "modo": d.modo, "alquiler": numero_json(d.alquiler),
                "cultivo": d.alquiler_cultivo and {"id": str(d.alquiler_cultivo_id), "nombre": d.alquiler_cultivo},
                "usd_ha": numero_json(c.alquiler_usd_ha and round(c.alquiler_usd_ha, 2))},
            "resultado": _resultado(c.con_datos)},
        "guardada": g and {
            "malo": numero_json(g.malo), "normal": numero_json(g.normal), "bueno": numero_json(g.bueno),
            "precio": numero_json(d.precio_t if g.precio_t is None else g.precio_t),
            "flete": numero_json(d.flete_t if g.flete_t is None else g.flete_t),
            "falta_gastar": numero_json(g.falta_gastar_ha), "gastos_a_mano": numero_json(g.gastos_a_mano_ha),
            "cosecha": numero_json(g.cosecha_ha), "campo": g.campo, "alquiler": numero_json(g.alquiler)},
        "cargado_despues": numero_json(c.cargado_despues),
        "resultado": _resultado(c.a_mano),
    }


def _resultado(e: op.Estimacion | None) -> dict | None:
    r = e and e.resultado
    return r and {
        "escenarios": [{"nombre": x.nombre, "rinde": numero_json(x.rinde), "por_ha": numero_json(x.por_ha),
                        "lote": numero_json(x.del_lote)} for x in r.escenarios],
        "para_no_perder": numero_json(r.para_no_perder)}


def para_pagar_json(p: op.ParaPagar | None) -> dict | None:
    return p and {"costo_ha": numero_json(p.costo_ha), "kg_ha": numero_json(p.kg_ha), "grano": p.grano, "falta": p.falta}
