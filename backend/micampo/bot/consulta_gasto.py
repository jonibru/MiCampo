"""Consulta de gasto del bot: «¿cuánto se va gastando en el lote 3?», «¿cuánto llevo gastado en la campaña de soja
26/27?», «¿cuánto se gastó en el lote 3 el año pasado?» (RB-17, RB-18, HU-07, HU-08; decisiones del 15/12/2026).

El modelo solo elige el lote o el campo, el cultivo y la campaña tal como se dijeron. Los números salen de
micampo.operaciones.gastos, la misma operación de GET /api/lotes/{id}/gasto y GET /api/campanas/gasto.

- En los audios se dice "la campaña", "el año" o el cultivo más que "el ciclo": "el año pasado" es la campaña
  anterior; "este año" o "esta campaña", la actual (año agrícola de mayo a abril, RF-39).
- Un lote sin campaña ni cultivo: el ciclo en curso o, si no tiene, el último cerrado. Un campo: cada lote.
- Sin lote: la campaña de un grano. "La campaña 26/27" sin grano pide el grano; no se suman granos distintos.
- Lote ambiguo, inexistente o sin nombrar: se ayuda a hacer la consulta completa (como en el historial).
- El desmonte es gasto del establecimiento (RN-18): se aclara aparte, no suma.
- Solo dueño o encargado con costos habilitados; si no, se responde que no tiene permiso (HU-08).
"""
from datetime import date
from decimal import Decimal

import psycopg

from micampo.bot import consulta_lote
from micampo.bot.cargas.comun import fmt_numero, fmt_plata
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.textos import normalizar
from micampo.operaciones import gastos as op
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_costos

CAMPANAS = ("actual", "anterior", "anio")
MAX_LINEAS = 10
MAX_RUBROS = 6
PREGUNTA = "¿cuánto se gastó en"

FALTA_LOTE_O_CAMPANA = ("¿De qué lote o campaña? Preguntame de nuevo con el lote o el cultivo, por ejemplo «¿cuánto "
                        "se gastó en el lote 3?» o «¿cuánto llevo gastado en la soja 2026/27?».")
NO_ENTENDI_CAMPANA = ("No entendí de qué campaña. Probá, por ejemplo: «¿cuánto llevo gastado en la soja 2026/27?» o "
                      "«¿cuánto se gastó en el lote 3 el año pasado?».")


def _usd(valor: Decimal) -> str:
    return fmt_plata(valor, "USD")


def _fecha(d: date) -> str:
    return f"{d.day}/{d.month}/{d.year}"


def _campana_nombre(anio: int) -> str:
    return f"{anio}/{(anio + 1) % 100:02d}"


def _anio(eleccion: dict, referencia: date) -> int | None | str:
    """El año en que empieza la campaña dicha, None si no se dijo, o "error" si no tiene sentido."""
    campana, anio = eleccion.get("campana"), eleccion.get("anio")
    actual = op.campana_actual(referencia)
    if campana == "actual":
        return actual
    if campana == "anterior":
        return actual - 1
    if campana == "anio":
        if isinstance(anio, int) and 0 <= anio < 100:           # «la 26/27»: el modelo a veces deja dos cifras
            anio += 2000
        if not isinstance(anio, int) or isinstance(anio, bool) or not 2000 <= anio <= actual:
            return "error"
        return anio
    return None


def _cultivo(conn: psycopg.Connection, dicho) -> tuple | str | None:
    """(id, nombre) del cultivo dicho; None si no se dijo; el texto para responder si no se conoce."""
    texto = " ".join(dicho.split()) if isinstance(dicho, str) and dicho.strip() else None
    if texto is None:
        return None
    todos = conn.execute("select id, nombre from cultivo order by nombre").fetchall()
    palabras = normalizar(texto).split()
    for cid, nombre in todos:
        if normalizar(nombre) in palabras or normalizar(nombre) == normalizar(texto):
            return cid, nombre
    nombres = [n for _i, n in todos]
    lista = ", ".join(nombres[:-1]) + f" y {nombres[-1]}" if len(nombres) > 1 else "".join(nombres)
    return f"No conozco el cultivo «{texto}». Los cultivos son {lista}."


def _estado(g: op.GastoCiclo) -> str:
    if g.estado == "cerrado":
        return f"cerrado el {_fecha(g.fecha_cierre)}"
    return "en curso" if g.estado == "abierto" else "en preparación"


def _ciclo(g: op.GastoCiclo) -> str:
    """«Soja 2026/27 (en curso)» o «ciclo en preparación»."""
    if g.estado == "en_preparacion" and g.cultivo is None:
        return "ciclo en preparación"
    return f"{g.ciclo} ({_estado(g)})"


def _por_ha(x) -> str:
    if x.total_ha_usd is None:
        return ""
    return f" ({_usd(x.total_ha_usd)}/ha en {fmt_numero(x.ha_limpias)} ha)"


def _composicion(x) -> str:
    """«Insumos US$ 800, servicios US$ 1.500 y embolsado US$ 150.»; solo lo que no es cero."""
    partes = [f"{n} {_usd(v)}" for n, v in (("insumos", x.insumos_usd), ("servicios", x.servicios_usd),
                                            ("embolsado", x.embolsado_usd)) if v]
    if not partes:
        return ""
    texto = ", ".join(partes[:-1]) + f" y {partes[-1]}" if len(partes) > 1 else partes[0]
    return texto[:1].upper() + texto[1:] + "."


def _ojo(incompletas: int) -> str:
    if not incompletas:
        return ""
    if incompletas == 1:
        return "Ojo: 1 labor tiene el costo incompleto; el total puede ser mayor."
    return f"Ojo: {incompletas} labores tienen el costo incompleto; el total puede ser mayor."


def _desmontes(g: op.GastoCiclo) -> str:
    if not g.desmontes:
        return ""
    if len(g.desmontes) == 1:
        d = g.desmontes[0]
        que = f"el desmonte de {fmt_numero(d.ha)} ha del {_fecha(d.fecha)}: {_usd(d.costo_usd)}"
    else:
        total = sum((d.costo_usd for d in g.desmontes), Decimal(0))
        ha = sum((d.ha for d in g.desmontes), Decimal(0))
        que = f"{len(g.desmontes)} desmontes, {fmt_numero(ha)} ha: {_usd(total)}"
    return f"Aparte, {que}, gasto del establecimiento (no suma al lote)."


def _rubro(r: op.RubroLabor) -> str:
    return f"- {r.nombre}: {_usd(r.total_usd)}" + (" (con el costo incompleto)" if r.incompletas and not r.total_usd
                                                     else "")


def _detalle_ciclo(g: op.GastoCiclo, donde: str) -> str:
    lineas = [f"Gasto en {donde}, {_ciclo(g)}: {_usd(g.total_usd)}{_por_ha(g)}."]
    lineas += [_rubro(r) for r in g.por_labor[:MAX_RUBROS]]
    if len(g.por_labor) > MAX_RUBROS:
        lineas.append(f"- Y {len(g.por_labor) - MAX_RUBROS} labores más en el panel.")
    lineas += [x for x in (_composicion(g), _ojo(g.incompletas), _desmontes(g)) if x]
    return "\n".join(lineas)


def _nombres_lotes(conn: psycopg.Connection) -> dict:
    """Como se nombra cada lote en las respuestas: con el campo solo si hace falta («Lote 3 (La Loma)»)."""
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    return {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}


def _filtro(anio: int | None, cultivo: tuple | None) -> str:
    if cultivo and anio is not None:
        return f" en {cultivo[1]} {_campana_nombre(anio)}"
    if anio is not None:
        return f" en la campaña {_campana_nombre(anio)}"
    return f" en {cultivo[1]}" if cultivo else ""


def _ejemplo_campana(cultivo: str, anio: int) -> str:
    articulo = "el" if normalizar(cultivo) in {"maiz", "trigo", "girasol", "sorgo", "algodon"} else "la"
    return f"«¿cuánto llevo gastado en {articulo} {cultivo.lower()} {_campana_nombre(anio)}?»"


def _lugar(conn, eleccion, anio, cultivo, detalle) -> tuple[str, dict]:
    lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"),
                                         falta=FALTA_LOTE_O_CAMPANA, pregunta=PREGUNTA)
    if isinstance(lugar, str):
        return lugar, {**detalle, "resultado": "sin_lugar"}
    detalle["lote_ids"] = [str(i) for i in lugar.lote_ids]
    cultivo_id = cultivo[0] if cultivo else None
    ciclos = [g for i in lugar.lote_ids for g in op.gasto_lote(conn, i, campana_anio=anio, cultivo_id=cultivo_id)]
    detalle["ciclos"] = [{"ciclo_id": str(g.ciclo_id), "total_usd": str(g.total_usd)} for g in ciclos]
    if not ciclos:
        return f"No hay gastos cargados en {lugar.en}{_filtro(anio, cultivo)}.", {**detalle, "resultado": "ninguno"}
    if len(ciclos) == 1:
        return _detalle_ciclo(ciclos[0], lugar.en), {**detalle, "resultado": "ciclo"}
    nombres = _nombres_lotes(conn)
    if lugar.es_campo:
        ciclos.sort(key=lambda g: normalizar(nombres.get(g.lote_id, g.lote)))
    lineas = [f"Gasto en {lugar.en}, {'por lote' if lugar.es_campo else 'por campaña'}:"]
    lineas += [f"- {nombres.get(g.lote_id, g.lote) + ', ' if lugar.es_campo else ''}{_ciclo(g)}: {_usd(g.total_usd)}"
               for g in ciclos[:MAX_LINEAS]]
    if len(ciclos) > MAX_LINEAS:
        lineas.append(f"Y {len(ciclos) - MAX_LINEAS} más en el panel.")
    campanas = {(g.cultivo_id, g.campana_anio) for g in ciclos}
    if len(campanas) == 1 and None not in next(iter(campanas)):
        total = sum((g.total_usd for g in ciclos), Decimal(0))
        lineas.append(f"Total: {_usd(total)}.")
    else:
        con_campana = next((g for g in ciclos if g.cultivo and g.campana_anio), None)
        ejemplo = (f", por ejemplo {_ejemplo_campana(con_campana.cultivo, con_campana.campana_anio)}"
                   if con_campana else "")
        lineas.append(f"No sumo cultivos distintos: para un total, preguntame por la campaña{ejemplo}.")
    ojo = _ojo(sum(g.incompletas for g in ciclos))
    return "\n".join(lineas + ([ojo] if ojo else [])), {**detalle, "resultado": "varios"}


def _campana(conn, anio: int, cultivo: tuple, detalle) -> tuple[str, dict]:
    c = op.gasto_campana(conn, cultivo[0], anio)
    detalle = {**detalle, "cultivo_id": str(cultivo[0]), "campana_anio": anio, "total_usd": str(c.total_usd)}
    if not c.ciclos:
        return f"No hay lotes con {c.nombre}.", {**detalle, "resultado": "ninguno"}
    nombres = _nombres_lotes(conn)
    n = "1 lote" if len(c.ciclos) == 1 else f"{len(c.ciclos)} lotes"
    lineas = [f"Gasto en la campaña {c.nombre}: {_usd(c.total_usd)}{_por_ha(c)}, en {n}."]
    lineas += [f"- {nombres.get(g.lote_id, g.lote)}: {_usd(g.total_usd)}" for g in c.ciclos[:MAX_LINEAS]]
    if len(c.ciclos) > MAX_LINEAS:
        lineas.append(f"- Y {len(c.ciclos) - MAX_LINEAS} lotes más en el panel.")
    if c.por_labor:
        rubros = ", ".join(f"{r.nombre} {_usd(r.total_usd)}" for r in c.por_labor[:MAX_RUBROS])
        lineas.append(f"Por labor: {rubros}" + (" y más" if len(c.por_labor) > MAX_RUBROS else "") + ".")
    lineas += [x for x in (_composicion(c), _ojo(c.incompletas)) if x]
    return "\n".join(lineas), {**detalle, "resultado": "campana"}


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date) -> tuple[str, dict]:
    detalle = {"consulta": "gasto", "lote": eleccion.get("lote"), "campo": eleccion.get("campo"),
               "cultivo": eleccion.get("cultivo"), "campana": eleccion.get("campana"), "anio": eleccion.get("anio")}
    if not ve_costos(conn):                                     # RB-18, HU-08
        return op.SIN_PERMISO, {**detalle, "resultado": "sin_permiso"}
    anio = _anio(eleccion, referencia)
    if anio == "error":
        return NO_ENTENDI_CAMPANA, {**detalle, "resultado": "sin_campana"}
    cultivo = _cultivo(conn, eleccion.get("cultivo"))
    if isinstance(cultivo, str):
        return cultivo, {**detalle, "resultado": "sin_cultivo"}
    if eleccion.get("lote") or eleccion.get("campo") or (anio is None and cultivo is None):
        return _lugar(conn, eleccion, anio, cultivo, detalle)
    if cultivo is None:                                         # «la campaña 26/27»: no se suman granos distintos
        granos = [n for _i, n in op.cultivos_de_la_campana(conn, anio)]
        if not granos:
            return f"No hay lotes sembrados en la campaña {_campana_nombre(anio)}.", {**detalle,
                                                                                    "resultado": "ninguno"}
        lista = ", ".join(granos[:-1]) + f" y {granos[-1]}" if len(granos) > 1 else granos[0]
        return (f"¿De qué cultivo? No sumo cultivos distintos. En la campaña {_campana_nombre(anio)} tenés {lista}: "
                f"preguntame de nuevo con el cultivo, por ejemplo {_ejemplo_campana(granos[0], anio)}.",
                {**detalle, "resultado": "sin_cultivo"})
    return _campana(conn, anio if anio is not None else op.campana_actual(referencia), cultivo, detalle)
