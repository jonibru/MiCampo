"""Ventas, alquiler pagado con grano, resumen de la cosecha y precio de referencia (pedido de Maxi del 29/12/2026; RB-17, RB-18).

- ventas: cuánto se vendió, a qué precio promedio, cuánta plata es y cada venta. El precio, la plata y el comprador, solo para
  quien ve todo; el encargado ve los kilos y se le dice que lo demás no.
- alquiler: cuántos kilos le tocan al dueño de cada campo alquilado, cuántos se le entregaron y cuántos faltan.
- resumen: por grano, lotes y ha cosechados y los que faltan, kilos, rinde, a dónde fue y cuánto deja.
- precio: el de referencia de cada grano y desde cuándo está. Lo carga el dueño: no es la pizarra.
"""
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from micampo.bot import consulta_lote
from micampo.bot.cargas.comun import fmt_numero, fmt_plata
from micampo.bot.cargas.silobolsa import buscar_grano
from micampo.bot.consulta_granos import toneladas
from micampo.bot.textos import normalizar
from micampo.operaciones import analisis
from micampo.operaciones import granos as op
from micampo.operaciones.comun import ve_todo
from micampo.operaciones.referencias import referencias

MAX_VENTAS = 8
SOLO_KILOS = "El precio y el comprador los ve el dueño. Pedile que te los habilite."
SIN_PERMISO = "No tenés permiso para ver los precios. Pedile al dueño que te los habilite."
CERO = Decimal(0)


def _fecha(d) -> str:
    return f"{d.day}/{d.month}"


def _usd(n: Decimal) -> str:
    return fmt_plata(n.quantize(Decimal(1), ROUND_HALF_UP), "USD")


def _grano(conn, eleccion: dict):
    """(grano o None, texto si no se conoce)."""
    dicho = " ".join(eleccion["cultivo"].split()) if isinstance(eleccion.get("cultivo"), str) else ""
    grano = buscar_grano(conn, dicho) if dicho else None
    return grano, f"No conozco el grano «{dicho}»." if dicho and grano is None else None


def ventas(conn: psycopg.Connection, eleccion: dict, periodo=None) -> tuple[str, dict]:
    detalle = {"consulta": "ventas", **{k: eleccion.get(k) for k in ("cultivo", "proveedor")}}
    grano, error = _grano(conn, eleccion)
    if error:
        return error, {**detalle, "resultado": "sin_grano"}
    todas = [m for m in op.listar_movimientos(conn, desde=periodo and periodo.desde, hasta=periodo and periodo.hasta)
             if m.vendido and (grano is None or m.cultivo == grano.nombre)]
    ve, comprador = ve_todo(conn), eleccion.get("proveedor")
    a_quien = ""
    if comprador:
        if not ve:
            return SOLO_KILOS, {**detalle, "resultado": "sin_permiso"}
        todas = [m for m in todas if normalizar(comprador) in normalizar(m.comprador or "")]
        a_quien = f" a {todas[0].comprador if todas else comprador}"
    cuando = f" {periodo.nombre}" if periodo else ""
    if not todas:
        return f"No hay ventas{f' de {grano.nombre.lower()}' if grano else ' de granos'}{a_quien} cargadas{cuando}.", {**detalle, "resultado": "ninguna"}
    por_grano: dict[str, list[op.MovimientoCargado]] = {}
    for m in todas:
        por_grano.setdefault(m.cultivo, []).append(m)
    lineas, entro = [], CERO
    for cultivo, suyas in por_grano.items():
        kg, con = sum((m.kg for m in suyas), CERO), [m for m in suyas if m.precio_t is not None]
        texto = f"Vendido de {cultivo.lower()}{a_quien}{cuando}: {toneladas(kg)}"
        if con:
            plata, kg_con = sum(m.kg * m.precio_t / 1000 for m in con), sum(m.kg for m in con)
            entro += plata
            texto += f", {_usd(plata)}"
            lineas.append(texto + ".")
            lineas.append(f"Precio promedio: {fmt_plata((plata / kg_con * 1000).quantize(Decimal('0.01'), ROUND_HALF_UP), 'USD')} la tonelada"
                          + (f", sobre {toneladas(kg_con)}" if kg_con != kg else ""))
        else:
            lineas.append(texto + ".")
    if len(por_grano) > 1 and entro:
        lineas.append(f"En total: {_usd(entro)}")
    lineas.append("Ventas:")
    for m in todas[:MAX_VENTAS]:
        de = m.lote or m.silobolsa or m.acopio
        lineas.append(f"- {_fecha(m.fecha)}: {toneladas(m.kg)}" + (f" de {m.cultivo.lower()}" if len(por_grano) > 1 else "")
                      + (f", de {de}" if de else "") + (f", a {m.comprador}" if m.comprador and not comprador else "")
                      + ("" if not ve else f", a {fmt_plata(m.precio_t, 'USD')}" if m.precio_t is not None else ", sin precio"))
    if len(todas) > MAX_VENTAS:
        lineas.append(f"Y {len(todas) - MAX_VENTAS} más en el panel.")
    if ve and (sin := [m for m in todas if m.precio_t is None]):
        n = len(sin)
        lineas.append(f"Ojo: falta el precio de {n} venta{'s' if n > 1 else ''} ({toneladas(sum(m.kg for m in sin))}); esa plata no está sumada.")
    elif ve:
        lineas.append("Es sin descontar flete ni comisión.")
    if not ve:
        lineas.append(SOLO_KILOS)
    return "\n".join(lineas), {**detalle, "resultado": "lista", "ventas": len(todas)}


def alquiler(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    detalle = {"consulta": "alquiler", **{k: eleccion.get(k) for k in ("lote", "campo")}}
    todos = analisis.alquileres_en_grano(conn)
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), todo=True,
                                             pregunta="¿cuánto alquiler falta entregar de")
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
        if not lugar.todo:
            campos = {f[0] for f in conn.execute("select campo_id from lote where id = any(%s)", (lugar.lote_ids,)).fetchall()}
            todos = [a for a in todos if a.campo_id in campos]
    ve = ve_todo(conn)
    if not todos:
        return ("No hay alquiler para entregar en grano" + (" ahí" if eleccion.get("lote") or eleccion.get("campo") else "")
                + ". Si es un campo alquilado, se carga en el panel: Más, «Cuentas de rendimiento»."), {**detalle, "resultado": "ninguno"}
    ultimo = max(a.anio for a in todos)
    lineas = []
    for a in [a for a in todos if a.anio == ultimo]:
        campo = a.campo if normalizar(a.campo).startswith("campo") else f"Campo {a.campo}"
        lineas.append(f"Alquiler de {campo}, {op.nombre_del_grano(a.cultivo, a.anio)}:")
        if a.corresponde is not None:
            como = (f"{fmt_numero(a.alquiler.alquiler)}% de lo cosechado" if a.alquiler.modo == "alquilado_pct"
                    else f"{fmt_numero(a.alquiler.alquiler)} kilos por ha")
            lineas.append(f"- Le toca: {toneladas(a.corresponde)} ({como})")
        lineas.append(f"- Entregado: {toneladas(a.entregado)}")
        if a.corresponde is not None:
            falta = a.corresponde - a.entregado
            lineas.append(f"- Falta: {toneladas(falta)}" if falta > 0 else
                          f"- Entregado de más: {toneladas(-falta)}" if falta < 0 else "- Está todo entregado")
    if any(a.corresponde for a in todos):
        lineas.append("Cuenta solo lo que se entregó en grano: si le pagaste en plata, eso no figura acá.")
    elif not ve:
        lineas.append("Cuánto le toca lo ve el dueño.")
    return "\n".join(lineas), {**detalle, "resultado": "lista"}


def resumen(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    detalle = {"consulta": "resumen", "cultivo": eleccion.get("cultivo")}
    grano, error = _grano(conn, eleccion)
    if error:
        return error, {**detalle, "resultado": "sin_grano"}
    ve = ve_todo(conn)
    granos = analisis.avance(conn, analisis.filas(conn, con_margen=ve), grano.id if grano else None)
    if not granos:
        return f"Todavía no hay ninguna cosecha{f' de {grano.nombre.lower()}' if grano else ''} cargada.", {**detalle, "resultado": "ninguna"}
    lineas = ["Resumen de la cosecha:"]
    for a in granos:
        filas, kg = a.cosechados, sum((f.kg for f in a.cosechados), CERO)
        lineas += ["", f"{a.ciclo}:",
                   f"- Cosechado: {toneladas(kg)} en {fmt_numero(a.ha_cosechadas)} de {fmt_numero(a.ha)} ha sembradas "
                   f"({len(filas)} de {a.lotes} lotes)",
                   f"- Rinde promedio: {fmt_numero(analisis.medir(filas, 'rinde'))} kg/ha"]
        if (humedad := analisis.medir(filas, "humedad")) is not None:
            lineas.append(f"- Humedad promedio: {fmt_numero(humedad, 1)}%")
        for que, campo in (("Vendido", "vendido"), ("Sin vender", "guardado"), ("Entregado por alquiler", "alquiler"), ("Consumo o pérdida", "ajustado")):
            if total := sum((getattr(f.resultado, campo) for f in filas), CERO):
                lineas.append(f"- {que}: {toneladas(total)}")
        if ve:
            con = [f for f in filas if f.queda is not None]
            if con:
                queda = analisis.medir(con, "margen")
                sin = f", sin contar {len(filas) - len(con)} con datos sin cargar" if len(con) < len(filas) else ""
                lineas.append(f"- {'Deja' if queda >= 0 else 'Se pierden'}: {_usd(abs(queda))} ({_usd(abs(analisis.medir(con, 'margen_ha')))} por ha){sin}")
        if a.faltan:
            nombres = ", ".join(f"{lote} de {campo}" for lote, campo, _ in a.faltan[:5]) + (f" y {len(a.faltan) - 5} más" if len(a.faltan) > 5 else "")
            lineas.append(f"- Sin cosecha cargada: {nombres} ({fmt_numero(sum(h for *_, h in a.faltan))} ha)")
    if any(not f.cerrado for a in granos for f in a.cosechados):
        lineas += ["", "Un lote cuenta entero aunque se haya cosechado una parte."]
    return "\n".join(lineas), {**detalle, "resultado": "resumen"}


def precio(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    detalle = {"consulta": "precio", "cultivo": eleccion.get("cultivo")}
    grano, error = _grano(conn, eleccion)
    if error:
        return error, {**detalle, "resultado": "sin_grano"}
    if not ve_todo(conn):
        return SIN_PERMISO, {**detalle, "resultado": "sin_permiso"}
    con = [r for r in referencias(conn) if r.precio_t is not None and (grano is None or r.cultivo_id == grano.id)]
    if not con:
        return (f"No hay un precio cargado{f' de {grano.nombre.lower()}' if grano else ''}. Se carga en el panel: Más, «Cuentas de rendimiento»."), {
            **detalle, "resultado": "ninguno"}
    lineas = ["Precio de referencia:"]
    lineas += [f"- {r.cultivo}: {fmt_plata(r.precio_t, 'USD')} la tonelada"
               + (f", cargado el {r.precio_desde.day}/{r.precio_desde.month}/{r.precio_desde.year}" if r.precio_desde else "") for r in con]
    lineas.append("Es el que está cargado en Mi Campo, no el de la pizarra de hoy.")
    return "\n".join(lineas), {**detalle, "resultado": "lista"}
