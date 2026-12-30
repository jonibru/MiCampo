"""«¿Cuándo puedo fumigar Las 80?»: los tramos para pulverizar de las próximas 48 horas (RF-46, RB-17; pedidos
del 29 y 30/12/2026).

El modelo solo elige el lote o el campo. La ventana sale de operaciones/ventana.py, la misma cuenta que muestra la orden en
el panel. El pronóstico se pide antes, fuera de la transacción (worker.py): acá llega resuelto en `Clima`. La ven el dueño y
el encargado: no lleva importes (RB-18).
"""
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

import psycopg

from micampo.bot import consulta_lote
from micampo.operaciones.campos import Campo, listar_campos
from micampo.operaciones.ubicacion import Ubicacion
from micampo.operaciones.ventana import HORAS, INVERSION, INVERSION_DESDE, SIN_LLUVIA, DiaVentana, Tramo, alcance, calcular, rango
from micampo.pronostico import FUENTE, Pronostico, PronosticoNoDisponible, Tiempo

MAX_CAMPOS = 4
FALTA = "¿De qué lote? Preguntame de nuevo con el nombre del lote o del campo, por ejemplo «¿cuándo puedo fumigar Las 80?»."
SIN_UBICACION = ("Para decirte cuándo conviene pulverizar necesito saber dónde queda {campo}. El dueño puede mandarme la ubicación "
                 "de su zona por acá (el clip o el +, Ubicación) o cargarla en el panel, en Zonas de lluvia o en Campos y lotes.")
SIN_PRONOSTICO = "Ahora no puedo ver el pronóstico. Probá de nuevo en un rato."
INVERSION_BOT = "De noche o con poco sol puede haber inversión térmica: fijate que el aire se mueva antes de arrancar y mientras aplicás."
PIE = f"{FUENTE['nombre']} es un pronóstico general y puede fallar en tu campo."      # texto del dueño, 30/12/2026


@dataclass(frozen=True)
class Clima:
    """El pronóstico de cada ubicación (el que no está, no se pudo traer) y la hora de la pregunta."""
    ahora: datetime
    tiempos: dict[Ubicacion, Tiempo] = field(default_factory=dict)


def campos_de(conn: psycopg.Connection, eleccion: dict, falta: str = FALTA, pregunta: str = "¿cuándo puedo fumigar") -> tuple[str, list[Campo]] | str:
    """Cómo se nombra el lugar y sus campos, o el texto para responder si no se sabe cuál es."""
    lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), falta=falta,
                                         pregunta=pregunta, todo=True)
    if isinstance(lugar, str):
        return lugar
    ids = set(lugar.lote_ids)
    return lugar.en, [c for c in listar_campos(conn) if ids & {l.id for l in c.lotes}]


def ubicaciones(conn: psycopg.Connection, eleccion: dict) -> list[Ubicacion]:
    """Los puntos de los que hace falta el pronóstico."""
    r = campos_de(conn, eleccion)
    return [] if isinstance(r, str) else [u for c in r[1] if (u := c.ubicacion_efectiva) is not None][:MAX_CAMPOS]


def pedir(pronostico: Pronostico | None, puntos: Iterable[Ubicacion], ahora: datetime) -> Clima:
    tiempos = {}
    for u in dict.fromkeys(puntos):
        try:
            if pronostico is not None:
                tiempos[u] = pronostico.tiempo(u.latitud, u.longitud)
        except PronosticoNoDisponible:
            pass
    return Clima(ahora, tiempos)


def _sol(t: Tramo) -> str:
    """Qué parte del tramo es sin sol: hay productos que lo necesitan, y ahí puede haber inversión térmica."""
    if t.de_noche:
        return ", de noche o con poco sol"
    return f", con poco sol desde las {t.poco_sol_desde.hour} h" if t.poco_sol_desde else ""


def _avisos(tramos: list[Tramo]) -> list[str]:
    """Cada aviso una sola vez. El de la inversión térmica dice en qué tramos vale: los que quedaron marcados."""
    inversion = {INVERSION} | {INVERSION_DESDE.format(hora=t.poco_sol_desde.hour) for t in tramos if t.poco_sol_desde}
    return list(dict.fromkeys(INVERSION_BOT if a in inversion else a for t in tramos for a in t.avisos))


def renglones(temperatura: tuple[float, float] | None, viento: str | None, rafaga: float | None, delta: tuple[float, float] | None,
              humedad: tuple[float, float] | None, *, mostrar_faltantes: bool = False) -> list[str]:
    """Un renglón por dato, siempre en el mismo orden (pedido del 30/12/2026)."""
    def de(par: tuple[float, float] | None, unidad: str = "") -> str | None:
        return None if par is None else f"{'de ' if ' a ' in rango(par) else ''}{rango(par)}{unidad}"
    datos = (("Temperatura", de(temperatura, " °C")), ("Viento", viento), ("Ráfagas", None if rafaga is None else f"hasta {rafaga:.0f} km/h"),
             ("Delta T", de(delta)), ("Humedad", de(humedad, " %")))
    return [f"- {nombre}: {valor if valor is not None else 'sin datos'}"
            for nombre, valor in datos if valor is not None or mostrar_faltantes]


def _dias(dias: tuple[DiaVentana, ...], campo: str | None) -> list[str]:
    """Un párrafo por tramo, con un renglón por dato. Los avisos van una sola vez, al final. Cada tramo dice su día y, con varios
    campos, el suyo: la respuesta puede salir en más de un mensaje, y WhatsApp no asegura el orden."""
    partes = []
    for d in dias:
        dia = f"{campo}, {d.nombre}" if campo else d.nombre.capitalize()
        for t in d.tramos:
            viento = f"{'de ' if ' a ' in rango(t.viento) else ''}{rango(t.viento)} km/h"
            partes.append("\n".join([f"{dia}, {t.horario}{_sol(t)}{', con cuidado' if t.avisos else ''}:",
                                     *renglones(t.temperatura, viento, t.rafaga, t.delta_t, t.humedad)]))
        if d.motivo:
            partes.append(f"{dia}: de día no hay un buen momento, {d.motivo}.")
    if not any(d.tramos for d in dias):
        return partes or ["No encontré un buen momento."]
    avisos = _avisos([t for d in dias for t in d.tramos])
    sin_lluvia = f"{campo}: {SIN_LLUVIA[0].lower()}{SIN_LLUVIA[1:]}" if campo else SIN_LLUVIA
    return [*partes, "\n".join([sin_lluvia, *(f"- {a}" for a in avisos)])]


def responder(conn: psycopg.Connection, eleccion: dict, clima: Clima | None) -> tuple[str, dict]:
    detalle = {"consulta": "ventana"}
    r = campos_de(conn, eleccion)
    if isinstance(r, str):
        return r, {**detalle, "resultado": "sin_lugar"}
    donde, campos = r
    con = [(c, u) for c in campos if (u := c.ubicacion_efectiva) is not None]
    if not con:
        cual = campos[0].nombre if len(campos) == 1 else "cada campo"
        return SIN_UBICACION.format(campo=cual), {**detalle, "resultado": "sin_ubicacion"}
    if clima is None or not any(u in clima.tiempos for _, u in con[:MAX_CAMPOS]):
        return SIN_PRONOSTICO, {**detalle, "resultado": "sin_pronostico"}
    partes = ventanas(donde, campos, con, clima)
    return "\n\n".join([*partes, PIE]), {**detalle, "resultado": "lista", "campos": [str(c.id) for c, _ in con[:MAX_CAMPOS]]}


def ventanas(donde: str, campos: list[Campo], con: list[tuple[Campo, Ubicacion]], clima: Clima) -> list[str]:
    """Los párrafos con la ventana de cada campo. `con`: los que tienen ubicación, con su punto."""
    partes = []
    for c, u in con[:MAX_CAMPOS]:
        tiempo = clima.tiempos.get(u)
        partes.append(f"Para pulverizar en {donde if len(campos) == 1 else c.nombre} con mosquito, en las próximas {HORAS} horas:")
        if tiempo is None:
            partes[-1] += f"\n{SIN_PRONOSTICO}"
            continue
        partes += _dias(calcular(tiempo, clima.ahora), c.nombre if len(campos) > 1 else None)
        if hasta := alcance(tiempo, clima.ahora):
            partes[-1] += f"\n{hasta}"
    if faltan := [c.nombre for c in campos if c.ubicacion_efectiva is None]:
        partes.append(f"Sin ubicación cargada: {', '.join(faltan)}.")
    if len(con) > MAX_CAMPOS:
        partes.append(f"Tenés {len(con)} campos: para ver los demás, preguntame por cada uno.")
    return partes
