"""«¿Cuánto llovió en La Loma?», «¿cuánto llovió en el lote 3 este mes?»: la lluvia de las zonas de ese campo o lote
(RB-17, RF-35; pedido del 29/12/2026).

El lugar se busca primero como zona (consultas.py) y, si no hay una con ese nombre, acá, como lote o campo, con las
mismas reglas que las demás consultas. Si los lotes de un campo tienen zonas distintas, va un renglón por zona: no se
mezclan. Los mm salen de lluvia_de_zonas, los mismos que muestra el panel.
"""
from datetime import date, timedelta
from decimal import Decimal

import psycopg

from micampo.bot import consulta_lote
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.labores import listar_labores
from micampo.operaciones.lluvias import DiaDeZonas, comparar_zonas, formatear_mm, listar_lluvias, lluvia_de_zonas, resumen_lluvia
from micampo.operaciones.puntos_lluvia import listar_puntos

MAX_DIAS_DETALLE = 7
MAX_SIN_MEDIR = 3
LARGO_MENSAJE_ZONAS = 3500  # margen para el formato que añade WhatsApp antes de su límite de 4096
FALTA = "¿De qué lote? Preguntame de nuevo con el nombre del lote o del campo, por ejemplo «¿cuánto llovió en el lote 3 este mes?»."
FALTA_SIEMBRA = "¿De qué lote? Decime, por ejemplo, «¿cuánto llovió por zona desde la siembra del lote 3?»."


def primera_siembra(conn: psycopg.Connection, lugar: consulta_lote.Lugar, referencia: date) -> date | None:
    """Como en el panel: primera siembra vigente del ciclo en curso, entre las labores del último año."""
    labores = listar_labores(conn, referencia - timedelta(days=364), referencia, lugar.lote_ids[0])
    return min((l.fecha for l in labores if l.tipo_labor == "siembra" and l.ciclo_estado == "abierto"), default=None)


def responder_por_zona(conn: psycopg.Connection, periodo, rango: str, orden: str | None) -> tuple[str, dict]:
    puntos = listar_puntos(conn)
    detalle = {"consulta": "lluvia_por_zona", "desde": periodo.desde.isoformat(), "hasta": periodo.hasta.isoformat()}
    lineas = [f"Lluvia por zona {periodo.nombre} ({rango})."]
    if not puntos:
        lineas.append("No hay zonas de lluvia en uso.")
        resumen = resumen_lluvia(conn, periodo.desde, periodo.hasta)
        if resumen.dias:
            lineas.append(f"Lluvia del establecimiento: {formatear_mm(resumen.total_mm)} mm.")
        return "\n".join(lineas), detalle

    zonas, _ = comparar_zonas(listar_lluvias(conn, periodo.desde, periodo.hasta), puntos)
    registradas = sorted((z for z in zonas if z.total_mm is not None), key=lambda z: z.total_mm, reverse=orden != "menor")
    if not registradas:
        lineas.append("No hay registros de lluvia en ese período.")
    if registradas and orden in ("mayor", "menor"):
        extremo = registradas[0].total_mm
        primeras = [z.punto.nombre for z in registradas if z.total_mm == extremo]
        nombres = _y(primeras) if len(primeras) <= 3 else f"{len(primeras)} zonas empatadas"
        lineas.append(f"{'Más' if orden == 'mayor' else 'Menos'} lluvia medida: {nombres} ({formatear_mm(extremo)} mm).")
    for z in [*registradas, *(z for z in zonas if z.total_mm is None)]:
        dato = "sin registros" if z.total_mm is None else f"{formatear_mm(z.total_mm)} mm"
        if z.total_mm is not None and z.sin_medir:
            n = len(z.sin_medir)
            dato += f" (sin medición propia en {n} {'día' if n == 1 else 'días'} en que midieron en otra zona)"
        lineas.append(f"- {z.punto.nombre}: {dato}")
    return "\n".join(lineas), detalle


def mensajes_por_zona(texto: str) -> list[str]:
    """Mantiene juntas las líneas de cada zona cuando el resumen necesita varios mensajes."""
    mensajes = []
    parte = ""
    for linea in texto.splitlines():
        if len(parte) + 1 + len(linea) > LARGO_MENSAJE_ZONAS:
            mensajes.append(parte)
            parte = ""
        parte = f"{parte}\n{linea}" if parte else linea
    return [*mensajes, parte]


def lugar_dicho(conn: psycopg.Connection, eleccion: dict, dicho: str | None):
    """El Lugar, un texto para responder (hay varios con ese nombre) o None si no es un lote ni un campo."""
    lote, campo = eleccion.get("lote"), eleccion.get("campo")
    if dicho and not lote and not campo:
        lote = dicho
    lugar = consulta_lote.resolver_lugar(conn, lote, campo, falta=FALTA, pregunta="¿cuánto llovió en", todo=True)
    if isinstance(lugar, str) and lugar.startswith("No encontré"):
        return None                              # quien llama responde también con las zonas que hay
    return lugar


def _y(nombres) -> str:
    nombres = list(nombres)
    return " y ".join([", ".join(nombres[:-1]), nombres[-1]]) if len(nombres) > 1 else "".join(nombres)


def _sin_medir(dias: list[DiaDeZonas]) -> str:
    """Un cero que nadie midió no es lo mismo que un día sin lluvia: se avisa."""
    faltan: dict[str, list[date]] = {}
    for d in dias:
        for zona in d.sin_medir:
            faltan.setdefault(zona, []).append(d.fecha)
    return "".join(
        f"\nOjo: en {zona} no hay medición "
        + (f"del {_y(f'{f.day}/{f.month}' for f in fechas)}" if len(fechas) <= MAX_SIN_MEDIR else f"de {len(fechas)} días")
        + ", y cuenta como 0." for zona, fechas in faltan.items())


def _total(dias: list[DiaDeZonas]) -> Decimal:
    return sum((d.mm for d in dias), Decimal("0"))


def _cuantos(dias: list[DiaDeZonas]) -> str:
    n = sum(d.mm > 0 for d in dias)
    return "1 día" if n == 1 else f"{n} días"


def responder(conn: psycopg.Connection, lugar: consulta_lote.Lugar, periodo, rango: str) -> tuple[str, dict]:
    lotes = {l.id: l for c in listar_campos(conn) for l in c.lotes if l.id in lugar.lote_ids}
    grupos: dict[frozenset, list] = {}
    for i in lugar.lote_ids:
        grupos.setdefault(frozenset(z.id for z in lotes[i].zonas), []).append(lotes[i])
    por_grupo = lluvia_de_zonas(conn, periodo.desde, periodo.hasta, grupos)
    detalle = {"consulta": "lluvia", "desde": periodo.desde.isoformat(), "hasta": periodo.hasta.isoformat(),
               "lote_ids": [str(i) for i in lugar.lote_ids]}
    if not any(por_grupo.values()):
        return f"No hay lluvias cargadas {periodo.nombre} ({rango}).", detalle
    cuando = f"{periodo.nombre[0].upper()}{periodo.nombre[1:]} ({rango})"
    hay_zonas = len(listar_puntos(conn)) > 1

    def de_donde(suyos: list) -> str:
        zonas = suyos[0].zonas
        if not zonas:
            return "promedio de todas las zonas"
        return f"zona {zonas[0].nombre}" if len(zonas) == 1 else f"promedio de {_y(z.nombre for z in zonas)}"
    if len(grupos) == 1:
        [(clave, suyos)] = grupos.items()
        dias = por_grupo[clave]
        detalle["total_mm"] = str(_total(dias))
        con_lluvia = [d for d in dias if d.mm > 0]
        texto = f"{cuando} llovieron {formatear_mm(_total(dias))} mm en {lugar.en}"
        if con_lluvia:
            texto += f", en {_cuantos(dias)}"
        if clave or hay_zonas:
            texto += f" ({de_donde(suyos)})"
        texto += ":" + "".join(f"\n- {d.fecha.day}/{d.fecha.month}: {formatear_mm(d.mm)} mm" for d in con_lluvia) \
            if 1 < len(con_lluvia) <= MAX_DIAS_DETALLE else "."
        return texto + _sin_medir(dias), detalle
    detalle["por_zona"] = {_y(z.nombre for z in s[0].zonas): str(_total(por_grupo[g])) for g, s in grupos.items()}
    lineas = [f"\n- {_y(l.nombre for l in suyos)} ({de_donde(suyos)}): {formatear_mm(_total(por_grupo[g]))} mm"
              for g, suyos in grupos.items()]
    # Los avisos, una vez por zona aunque la usen varios grupos.
    avisos = dict.fromkeys(a for g in grupos for a in _sin_medir(por_grupo[g]).splitlines() if a)
    return f"{cuando}, en {lugar.en} depende del lote:" + "".join(lineas) + "".join(f"\n{a}" for a in avisos), detalle
