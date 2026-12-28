"""Consulta de rinde del bot: «¿cuánto rindió el lote 3?», «¿cuánto llevamos cosechado de girasol?» (RF-14, RB-17; pedido de
Maxi del 28/12/2026). Los kilos los ven el dueño y el encargado; no dice precios ni márgenes.

- Un lote: los kilos cosechados, el rinde y a dónde fue el grano.
- Un campo, un cultivo o ninguno: una línea por lote, con el último ciclo que se cosechó, y el total.
"""
from collections import defaultdict
from decimal import Decimal

import psycopg

from micampo.bot import consulta_lote
from micampo.bot.cargas.comun import fmt_numero
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.cargas.silobolsa import buscar_grano
from micampo.operaciones import granos as op
from micampo.operaciones.campos import listar_campos

FALTA_LOTE = "¿De qué lote? Preguntame de nuevo con el nombre, por ejemplo «¿cuánto rindió el lote 3?»."
MAX_LINEAS = 10


def toneladas(kg: Decimal) -> str:
    return f"{fmt_numero(kg / 1000, 3)} t"


def rinde(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    detalle = {"consulta": "rinde", **{k: eleccion.get(k) for k in ("lote", "campo", "cultivo")}}
    dicho = " ".join(eleccion["cultivo"].split()) if isinstance(eleccion.get("cultivo"), str) else ""
    grano = buscar_grano(conn, dicho) if dicho else None
    if dicho and grano is None:
        return f"No conozco el grano «{dicho}».", {**detalle, "resultado": "sin_grano"}
    lugar = None
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), falta=FALTA_LOTE,
                                             pregunta="¿cuánto rindió", todo=True)
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
        lugar = None if lugar.todo else lugar
    ciclos = op.ultimos_cosechados(conn, lugar.lote_ids if lugar else None, grano.id if grano else None)
    if not ciclos:
        que = f" de {grano.nombre.lower()}" if grano else ""
        return f"No hay ninguna cosecha{que} cargada{f' en {lugar.en}' if lugar else ''}.", {**detalle, "resultado": "ninguna"}
    if lugar and not lugar.es_campo:
        return _un_lote(conn, lugar, ciclos[0]), {**detalle, "resultado": "uno", "kg": str(ciclos[0].kg)}
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    nombres = {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}
    total = toneladas(sum((c.kg for c in ciclos), Decimal(0)))
    por_ciclo: dict[str, Decimal] = defaultdict(Decimal)
    for c in ciclos:
        por_ciclo[c.ciclo] += c.kg
    if len(por_ciclo) > 1:                       # no se suman granos ni campañas distintas
        total = ", ".join(f"{toneladas(kg)} de {ciclo[0].lower()}{ciclo[1:]}" for ciclo, kg in por_ciclo.items())
    lineas = [f"Cosechado{f' en {lugar.en}' if lugar else ''}: {total} en {len(ciclos)} lote{'s' if len(ciclos) > 1 else ''}:"]
    lineas += [f"- {nombres.get(c.lote_id, c.lote)}, {c.ciclo}: {toneladas(c.kg)}"
               + (f", {fmt_numero(c.rinde)} kg/ha" if c.rinde is not None else "") for c in ciclos[:MAX_LINEAS]]
    if len(ciclos) > MAX_LINEAS:
        lineas.append(f"Y {len(ciclos) - MAX_LINEAS} más en el panel.")
    return "\n".join(lineas), {**detalle, "resultado": "varios", "lotes": len(ciclos)}


def _un_lote(conn: psycopg.Connection, lugar: consulta_lote.Lugar, c: op.Cosechado) -> str:
    r = op.resultado_ciclo(conn, c.ciclo_id)
    por_ha = f", {fmt_numero(r.rinde)} kg/ha en {fmt_numero(r.ha)} ha" if r.rinde is not None else ""
    lineas = [f"Cosechado en {lugar.en}, {r.ciclo}: {toneladas(r.kg)}{por_ha}."]
    lineas += [f"- {que}: {toneladas(kg)}" for que, kg in (
        ("Guardado", r.guardado), ("Vendido", r.vendido), ("Alquiler", r.alquiler)) if kg]
    return "\n".join(lineas)


def en_acopios(conn: psycopg.Connection, cultivo_id=None) -> list[str]:
    """Lo que hay en los acopios y lo vendido sin precio, para sumar a la consulta de silobolsas."""
    g = op.listar_granos(conn, cultivo_id)
    por_acopio: dict[str, list[str]] = defaultdict(list)
    for a in g.acopios:
        if g.varias_campanas:
            por_acopio[a.acopio] += [f"{toneladas(c.kg)} de {op.nombre_del_grano(a.cultivo.lower(), c.anio)}" for c in a.campanas]
        else:
            por_acopio[a.acopio].append(f"{toneladas(a.kg)} de {a.cultivo.lower()}")
    lineas = ["En acopios:", *(f"- {acopio}: {', '.join(que)}" for acopio, que in por_acopio.items())] if por_acopio else []
    if g.sin_precio:
        n = len(g.sin_precio)
        lineas.append(f"Falta el precio de {n} venta{'s' if n > 1 else ''} ({toneladas(sum(s.kg for s in g.sin_precio))}).")
    return lineas
