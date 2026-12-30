"""«¿Va a llover mañana?» y «quiero fumigar, ¿va a llover?»: el pronóstico de hoy y los dos días siguientes (RF-35, RF-46,
RB-17; pedido del 30/12/2026).

El modelo solo elige el lote o el campo, y si además habló de fumigar («pronostico_ventana»): ahí, después del pronóstico va la
ventana para pulverizar, la misma de consulta_ventana. No elige el día: van siempre los tres, con su fecha, y así no se puede
contestar por el día equivocado. Los números son los que muestra Lluvias en el panel. Lo ven el dueño y el encargado (RB-18).

Los campos cercanos comparten el pronóstico (micampo/pronostico.py redondea el punto): van juntos en un solo bloque.
"""
from datetime import date, timedelta
from decimal import Decimal

import psycopg

from micampo.bot import consulta_ventana
from micampo.bot.consulta_ventana import MAX_CAMPOS, PIE, SIN_PRONOSTICO, Clima
from micampo.fechas import NOMBRES_DIA, ZONA
from micampo.operaciones.campos import Campo
from micampo.operaciones.ubicacion import Ubicacion
from micampo.operaciones.ventana import LLUVIA_MM, LLUVIA_PROBABLE, delta_t_de
from micampo.pronostico import Dia, Momento, Tiempo

CONSULTAS = ("pronostico", "pronostico_ventana")
FALTA = "¿De qué lote? Preguntame de nuevo con el nombre del lote o del campo, por ejemplo «¿va a llover mañana en Las 80?»."
SIN_UBICACION = ("Para decirte el pronóstico necesito saber dónde queda {campo}. El dueño puede mandarme la ubicación "
                 "de su zona por acá (el clip o el +, Ubicación) o cargarla en el panel, en Zonas de lluvia o en Campos y lotes.")


def _campos(conn: psycopg.Connection, eleccion: dict) -> tuple[str, list[Campo]] | str:
    return consulta_ventana.campos_de(conn, eleccion, FALTA, "¿va a llover mañana en")


def _grupos(campos: list[Campo]) -> list[list[Campo]]:
    """Los campos con ubicación, juntos los que comparten el pronóstico."""
    grupos: dict[tuple[Decimal, Decimal], list[Campo]] = {}
    for c in campos:
        if u := c.ubicacion_efectiva:
            grupos.setdefault((round(u.latitud, 1), round(u.longitud, 1)), []).append(c)
    return list(grupos.values())


def ubicaciones(conn: psycopg.Connection, eleccion: dict) -> list[Ubicacion]:
    """Los puntos de los que hace falta el pronóstico."""
    r = _campos(conn, eleccion)
    if isinstance(r, str):
        return []
    puntos = [g[0].ubicacion_efectiva for g in _grupos(r[1])[:MAX_CAMPOS]]
    if eleccion["consulta"] == "pronostico_ventana":
        puntos += [u for c in r[1] if (u := c.ubicacion_efectiva)][:MAX_CAMPOS]
    return puntos


def _fecha(d: date) -> str:
    return f"{NOMBRES_DIA[d.weekday()]} {d.day}/{d.month}"


def _lluvia(d: Dia) -> str:
    if d.lluvia is None and d.prob_lluvia:
        return f"{d.prob_lluvia:.0f} % de probabilidad, sin dato de cuántos mm"
    if d.lluvia is None or d.prob_lluvia is None:
        return "sin datos"
    if d.lluvia < LLUVIA_MM and d.prob_lluvia < LLUVIA_PROBABLE:
        return f"no se espera lluvia ({d.prob_lluvia:.0f} % de probabilidad)"
    if d.lluvia < LLUVIA_MM:
        return f"puede llover muy poco, {d.prob_lluvia:.0f} % de probabilidad"
    mm = f"{d.lluvia:.1f}".removesuffix(".0").replace(".", ",")
    return f"{mm} mm, {d.prob_lluvia:.0f} % de probabilidad"


def _horas(tiempo: Tiempo, fecha: date) -> list[Momento]:
    """Las horas de ese día, si están todas: con algunas, la humedad y el Delta T serían de un pedazo del día. Cerca de Bolivia el
    pronóstico arranca a la 1 de acá: esa primera hora puede faltar."""
    horas = [m for m in tiempo.momentos if m.hora.astimezone(ZONA).date() == fecha]
    arranca_a_la_una = len(horas) == 23 and horas[0] == tiempo.momentos[0] and horas[0].hora.astimezone(ZONA).hour == 1
    return horas if len(horas) == 24 or arranca_a_la_una else []


def _dia(d: Dia, tiempo: Tiempo, hoy: date) -> str:
    """«Mañana, jueves 31/12:» y un renglón por dato. Con la fecha: el mensaje se puede leer otro día. Lo que no vino no se dice,
    nunca va como 0."""
    cuando = {0: "Hoy, ", 1: "Mañana, ", 2: "Pasado mañana, "}.get((d.fecha - hoy).days, "")
    horas = _horas(tiempo, d.fecha)
    humedades = [m.humedad for m in horas]
    menor, mayor, _ = delta_t_de(horas)
    datos = consulta_ventana.renglones(
        None if None in (d.temp_min, d.temp_max) else (d.temp_min, d.temp_max),
        None if d.viento_max is None else f"hasta {d.viento_max:.0f} km/h", d.rafaga_max,
        None if menor is None else (menor, mayor),
        None if not humedades or None in humedades else (min(humedades), max(humedades)))
    return "\n".join([f"{cuando}{_fecha(d.fecha)}:", f"- Lluvia: {_lluvia(d)}", *datos])


def _juntos(nombres: list[str]) -> str:
    return nombres[0] if len(nombres) == 1 else f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def responder(conn: psycopg.Connection, eleccion: dict, clima: Clima | None) -> tuple[str, dict]:
    detalle = {"consulta": eleccion["consulta"]}
    r = _campos(conn, eleccion)
    if isinstance(r, str):
        return r, {**detalle, "resultado": "sin_lugar"}
    donde, campos = r
    grupos = _grupos(campos)
    if not grupos:
        cual = campos[0].nombre if len(campos) == 1 else "cada campo"
        return SIN_UBICACION.format(campo=cual), {**detalle, "resultado": "sin_ubicacion"}
    hoy = clima.ahora.astimezone(ZONA).date() if clima else None
    partes, hasta = [], None
    for g in grupos[:MAX_CAMPOS]:
        tiempo: Tiempo | None = clima.tiempos.get(g[0].ubicacion_efectiva) if clima else None
        dias = [d for d in tiempo.dias if d.fecha >= hoy] if tiempo else []
        titulo = f"Pronóstico para {donde if len(campos) == 1 else _juntos([c.nombre for c in g])}:"
        partes += [titulo, *(_dia(d, tiempo, hoy) for d in dias)] if dias else [f"{titulo}\n{SIN_PRONOSTICO}"]
        hasta = max([d.fecha for d in dias] + ([hasta] if hasta else []), default=None)
    if hasta is None:
        return SIN_PRONOSTICO, {**detalle, "resultado": "sin_pronostico"}
    partes.append(f"Por ahora veo hasta el {_fecha(hasta)}.")
    con = [(c, u) for c in campos if (u := c.ubicacion_efectiva)]
    if eleccion["consulta"] == "pronostico_ventana":
        partes += [*consulta_ventana.ventanas(donde, campos, con, clima), PIE]
    else:
        if faltan := [c.nombre for c in campos if not c.ubicacion_efectiva]:
            partes.append(f"Sin ubicación cargada: {', '.join(faltan)}.")
        if len(grupos) > MAX_CAMPOS:
            partes.append("Hay más campos: para ver los demás, preguntame por cada uno.")
        partes.append(PIE)
    return "\n\n".join(partes), {**detalle, "resultado": "lista", "campos": [str(c.id) for g in grupos[:MAX_CAMPOS] for c in g]}
