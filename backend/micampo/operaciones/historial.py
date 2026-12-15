"""Historial de lotes: las cargas de uno o varios lotes (labores y desmontes) y las lluvias del establecimiento, sin
anuladas, de la más nueva a la más vieja por la fecha de la carga (RB-25). La usan el bot y el panel
(GET /api/lotes/{id}/historial).

Decisión del 15/12/2026: el historial del bot son las cargas de un lote o de un período; el "quién cargó qué"
(RF-38) queda en el panel, solo para el dueño. Las lluvias se registran por establecimiento (RF-35): entran en el
historial de cualquier lote ("cuánto llovió en el campo"), salvo que se pida un tipo de labor.

Se arma con las mismas operaciones que listan cada carga en el panel (listar_labores, listar_desmontes,
listar_lluvias): los mismos datos y los mismos permisos (sin costos para quien no los ve, RB-18).
"""
from dataclasses import dataclass
from datetime import date
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion
from micampo.operaciones.desmontes import DesmonteCargado, listar_desmontes
from micampo.operaciones.labores import Labor, listar_labores
from micampo.operaciones.lluvias import LluviaCargada, listar_lluvias

_ORDEN_TIPO = {"lluvia": 0, "labor": 1, "desmonte": 2}     # el mismo día: la lluvia, la labor, el desmonte


@dataclass(frozen=True)
class Entrada:
    tipo: str                                    # 'labor', 'desmonte' o 'lluvia'
    id: UUID
    fecha: date
    labor: Labor | None = None
    desmonte: DesmonteCargado | None = None
    lluvia: LluviaCargada | None = None


def tipos_de_labor(conn: psycopg.Connection, tipo_labor: str) -> set[str]:
    """Los códigos que abarca un tipo: el código exacto o la familia ('pulverizacion' = mosquito, dron y avión)."""
    codigos = {f[0] for f in conn.execute("select codigo from tipo_labor").fetchall()}
    elegidos = {c for c in codigos if c == tipo_labor or c.startswith(tipo_labor + "_")}
    if not isinstance(tipo_labor, str) or not tipo_labor or not elegidos:
        raise ErrorValidacion("Ese tipo de labor no existe.", "tipo_labor")
    return elegidos


def historial(conn: psycopg.Connection, lote_ids: list[UUID], desde: date, hasta: date, *,
              tipo_labor: str | None = None, ciclo_abierto: bool = False) -> list[Entrada]:
    """Las cargas de los lotes entre dos fechas (inclusive). Con tipo_labor, solo esas labores; con ciclo_abierto,
    solo las labores del ciclo que no está cerrado. Si ningún lote es del establecimiento, no devuelve nada."""
    codigos = tipos_de_labor(conn, tipo_labor) if tipo_labor is not None else None
    visibles = {f[0] for f in conn.execute(
        "select id from lote where establecimiento_id = app.establecimiento_id() and id = any(%s)",
        (list(lote_ids),)).fetchall()}
    if not visibles:
        return []
    entradas = [Entrada("labor", l.id, l.fecha, labor=l) for l in listar_labores(conn, desde, hasta)
                if l.lote_id in visibles and (codigos is None or l.tipo_labor in codigos)
                and not (ciclo_abierto and l.ciclo_estado == "cerrado")]
    if codigos is None and not ciclo_abierto:
        entradas += [Entrada("desmonte", d.id, d.fecha, desmonte=d) for d in listar_desmontes(conn, desde, hasta)
                     if d.lote_id in visibles]
        entradas += [Entrada("lluvia", x.id, x.fecha, lluvia=x) for x in listar_lluvias(conn, desde, hasta)]
    # Estable: dentro de cada tipo queda el orden de su listado (la carga más nueva primero).
    return sorted(entradas, key=lambda e: (-e.fecha.toordinal(), _ORDEN_TIPO[e.tipo]))
