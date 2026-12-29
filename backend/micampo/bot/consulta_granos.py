"""Consulta de rinde del bot: «¿cuánto rindió el lote 3?», «¿cuánto llevamos cosechado de girasol?» (RF-14, RB-17; pedido de
Maxi del 28/12/2026). Los kilos los ven el dueño y el encargado; no dice precios ni márgenes.

- Un lote: los kilos cosechados, el rinde, la humedad, a dónde fue cada carga y qué está vendido, guardado o entregado (pedido de
  Maxi del 29/12/2026). El precio y el comprador, solo para quien ve todo (RB-18).
- Un campo, un cultivo o ninguno: una línea por lote, con el último ciclo que se cosechó, y el total.
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from micampo.bot import consulta_lote
from micampo.bot.cargas.comun import fmt_numero, fmt_plata
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.cargas.silobolsa import buscar_grano
from micampo.bot.textos import normalizar
from micampo.operaciones import granos as op
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_todo
from micampo.operaciones.silobolsas import con_rotulo
from micampo.operaciones.valores import precios_del_grano

FALTA_LOTE = "¿De qué lote? Preguntame de nuevo con el nombre, por ejemplo «¿cuánto rindió el lote 3?»."
MAX_LINEAS = 10
MAX_CARGAS = 8


def toneladas(kg: Decimal) -> str:
    return f"{fmt_numero(kg / 1000, 3)} t"


def por_ha(kg_ha: Decimal, unidad: str | None = None) -> str:
    """En quintales solo si se pidió así."""
    return f"{fmt_numero(kg_ha / 100, 1)} quintales por ha" if unidad == "qq" else f"{fmt_numero(kg_ha)} kg/ha"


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
        return _un_lote(conn, lugar, ciclos[0], eleccion.get("rinde_unidad")), {**detalle, "resultado": "uno", "kg": str(ciclos[0].kg)}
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
               + (f", {por_ha(c.rinde, eleccion.get('rinde_unidad'))}" if c.rinde is not None else "") for c in ciclos[:MAX_LINEAS]]
    if len(ciclos) > MAX_LINEAS:
        lineas.append(f"Y {len(ciclos) - MAX_LINEAS} más en el panel.")
    return "\n".join(lineas), {**detalle, "resultado": "varios", "lotes": len(ciclos)}


def _fecha(d) -> str:
    return f"{d.day}/{d.month}"


def _a_donde(m: op.MovimientoCargado) -> str:
    """«60 t a la Silobolsa Casa-01, humedad 12%»."""
    if m.vendido:
        a = f"vendidas{f' a {m.comprador}' if m.comprador else ''}"
        a += f", a {fmt_plata(m.precio_t, 'USD')} la tonelada" if m.precio_t is not None else ""
    else:
        a = f"a la {con_rotulo(m.silobolsa)}" if m.silobolsa else f"a {m.acopio}" if m.acopio else "sin decir a dónde"
    camiones = f", {m.camiones} camion{'es' if m.camiones > 1 else ''}" if m.camiones else ""
    return f"- {_fecha(m.fecha)}: {toneladas(m.kg)} {a}{camiones}" + (
        f", humedad {fmt_numero(m.humedad_pct, 1)}%" if m.humedad_pct is not None else "")


def _un_lote(conn: psycopg.Connection, lugar: consulta_lote.Lugar, c: op.Cosechado, unidad: str | None = None) -> str:
    r = op.resultado_ciclo(conn, c.ciclo_id, con_margen=False)
    rindio = f", {por_ha(r.rinde, unidad)} en {fmt_numero(r.ha)} ha" if r.rinde is not None else ""
    lineas = [f"Cosechado en {lugar.en}, {r.ciclo}: {toneladas(r.kg)}{rindio}."]
    cargas = op.cosechas_del_ciclo(conn, c.ciclo_id)
    con = [m for m in cargas if m.humedad_pct is not None]
    if len(con) > 1:
        media = sum(m.kg * m.humedad_pct for m in con) / sum(m.kg for m in con)
        lineas.append(f"Humedad promedio: {fmt_numero(media, 1)}%")
    if cargas:
        lineas += ["A dónde fue:", *map(_a_donde, cargas[:MAX_CARGAS])]
        if len(cargas) > MAX_CARGAS:
            lineas.append(f"Y {len(cargas) - MAX_CARGAS} cargas más en el panel.")
    ahora = [(que, kg, extra) for que, kg, extra in (
        ("Vendido", r.vendido, f" ({toneladas(r.vendido_sin_precio)} sin precio)" if r.vendido_sin_precio else ""),
        ("Sin vender", r.guardado, ""), ("Alquiler", r.alquiler, ""), ("Consumo o pérdida", r.ajustado, "")) if kg]
    if ahora:
        lineas += ["Cómo está hoy:", *(f"- {que}: {toneladas(kg)}{extra}" for que, kg, extra in ahora)]
    return "\n".join(lineas)


def acopio_nombrado(conn: psycopg.Connection, dicho) -> str | None:
    """El acopio que se nombró, tenga grano o no: «la Unión Agrícola»."""
    buscado = normalizar(dicho) if isinstance(dicho, str) else ""
    nombres = [a.nombre for a in op.listar_acopios(conn)]
    iguales = [n for n in nombres if normalizar(n) == buscado] or [
        n for n in nombres if buscado and (normalizar(n) in buscado or buscado in normalizar(n))]
    return iguales[0] if len(iguales) == 1 else None


def lo_del_acopio(conn: psycopg.Connection, acopio: str, cultivo_id=None) -> str:
    """Lo que hay en un acopio y de qué lotes es."""
    suyos = [a for a in op.listar_granos(conn, cultivo_id).acopios if a.acopio == acopio]
    if not suyos:
        return f"En {acopio} no hay {'nada anotado de ese grano' if cultivo_id else 'grano anotado'}."
    return f"En {acopio} hay {' y '.join(f'{toneladas(a.kg)} de {a.cultivo.lower()}' for a in suyos)} sin vender."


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


DONDE_PRECIO = "Se carga en el panel: Más, «Cuentas de rendimiento»."


def cuanto_vale(conn: psycopg.Connection, lo_guardado: list, precio: Decimal | None = None) -> list[str]:
    """Cuánta plata es `lo_guardado` (los totales, una silobolsa o lo de un acopio): al precio dicho o, si no, al de referencia de
    cada grano. Solo para quien ve todo."""
    totales = [t for t in lo_guardado if t.kg > 0]
    if not totales or not ve_todo(conn):
        return []
    precios = precios_del_grano(conn)
    por_grano: dict[str, list] = {}
    for t in totales:
        suma = por_grano.setdefault(t.cultivo, [Decimal(0), precio if precio is not None else precios[t.cultivo_id].precio_t])
        suma[0] += t.kg
    if all(precio_t is None for _, precio_t in por_grano.values()):
        return [f"Para saber cuánta plata es, falta el precio de referencia de {' y '.join(g.lower() for g in por_grano)}. {DONDE_PRECIO}"]
    lineas = ["Cuánto vale lo guardado:"]
    for grano, (kg, precio_t) in por_grano.items():
        lineas.append(f"- {grano}: {toneladas(kg)} a {fmt_plata(precio_t, 'USD')} son {_plata(kg * precio_t / 1000)}" if precio_t is not None
                      else f"- {grano}: {toneladas(kg)}, falta el precio de referencia")
    con = [kg * precio_t / 1000 for kg, precio_t in por_grano.values() if precio_t is not None]
    if len(con) > 1:
        lineas.append(f"- En total: {_plata(sum(con))}")
    lineas.append("Es sin descontar flete ni comisión" + ("." if precio is not None else ", al precio de referencia."))
    return lineas


def _plata(n: Decimal) -> str:
    return fmt_plata(n.quantize(Decimal(1), ROUND_HALF_UP), "USD")
