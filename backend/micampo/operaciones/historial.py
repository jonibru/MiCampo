"""Historial de lotes: las cargas de uno o varios lotes (labores, desmontes, silobolsas y cosechas) y las lluvias del
establecimiento, sin anuladas, de la más nueva a la más vieja por la fecha de la carga (RB-25). La usan el bot y el panel
(GET /api/lotes/{id}/historial).

Decisión del 15/12/2026: el historial del bot son las cargas de un lote o de un período; el "quién cargó qué"
(RF-38) queda en el panel, solo para el dueño. En el historial de un lote entran las lluvias de sus zonas y la general
(RF-35, pedido del 29/12/2026); si no tiene zona, todas. Con un tipo de labor, ninguna.

Se arma con las mismas operaciones que listan cada carga en el panel (listar_labores, listar_desmontes,
listar_lluvias): los mismos datos y los mismos permisos (sin costos para quien no los ve, RB-18).

`buscar_cargas` es el historial del panel (RF-38, HU-19): todas las cargas del establecimiento, de a páginas, con
filtros. Quién cargó qué (el filtro por persona) y las anuladas son solo del dueño.
"""
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.combustible import CombustibleCargado, combustible_por_id
from micampo.operaciones.compras import CompraCargada, compras_por_id
from micampo.operaciones.comun import es_dueno, ve_costos
from micampo.operaciones.desmontes import DesmonteCargado, desmontes_por_id, listar_desmontes
from micampo.operaciones.granos import MovimientoCargado, listar_movimientos, movimientos_por_id
from micampo.operaciones.labores import Labor, labores_por_id, listar_labores
from micampo.operaciones.lluvias import LluviaCargada, listar_lluvias, lluvias_por_id, lluvias_que_cuentan
from micampo.operaciones.silobolsas import SilobolsaCargada, silobolsas_armadas, silobolsas_por_id
from micampo.operaciones.usos import TIPOS_MOVIMIENTO, UsoCargado, usos_por_id

TIPOS = ("labor", "lluvia", "compra", "gasoil", "desmonte", "silobolsa", "uso", "grano")
ADMINISTRADOR = "administrador"                  # el filtro por persona, para lo que cargó el administrador (RF-42)
SOLO_DUENO = "Quién cargó cada cosa lo ve solo el dueño."

_ORDEN_TIPO = {"lluvia": 0, "labor": 1, "desmonte": 2, "silobolsa": 3, "grano": 4}      # el orden de las de un mismo día


@dataclass(frozen=True)
class Entrada:
    tipo: str                                    # 'labor', 'desmonte', 'lluvia', 'silobolsa' o 'grano'
    id: UUID
    fecha: date
    labor: Labor | None = None
    desmonte: DesmonteCargado | None = None
    lluvia: LluviaCargada | None = None
    silobolsa: SilobolsaCargada | None = None    # las que están en el lote, no las que salieron de él
    grano: MovimientoCargado | None = None       # las cosechas del lote


def tipos_de_labor(conn: psycopg.Connection, tipo_labor: str) -> set[str]:
    """Los códigos que abarca un tipo: el código exacto o la familia ('pulverizacion' = mosquito, dron y avión)."""
    codigos = {f[0] for f in conn.execute("select codigo from tipo_labor").fetchall()}
    elegidos = {c for c in codigos if c == tipo_labor or c.startswith(tipo_labor + "_")}
    if not isinstance(tipo_labor, str) or not tipo_labor or not elegidos:
        raise ErrorValidacion("Ese tipo de labor no existe.", "tipo_labor")
    return elegidos


def zonas_de_lotes(conn: psycopg.Connection, lote_ids: Collection[UUID]) -> dict[UUID, frozenset[UUID]]:
    """Las zonas de lluvia que valen para cada lote: las propias o las de su campo."""
    return {l.id: frozenset(z.id for z in l.zonas) for c in listar_campos(conn, archivados=True) for l in c.lotes
            if l.id in lote_ids}


def historial(conn: psycopg.Connection, lote_ids: list[UUID], desde: date, hasta: date, *,
              tipo_labor: str | None = None, ciclo_abierto: bool = False, todas_las_lluvias: bool = False) -> list[Entrada]:
    """Las cargas de los lotes entre dos fechas (inclusive). Con tipo_labor, solo esas labores; con ciclo_abierto,
    solo las labores del ciclo que no está cerrado. `todas_las_lluvias`: también las de zonas que ningún lote usa (el
    historial de todo el establecimiento). Si ningún lote es del establecimiento, no devuelve nada."""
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
        cuentan = None if todas_las_lluvias else lluvias_que_cuentan(conn, desde, hasta, zonas_de_lotes(conn, visibles).values())
        entradas += [Entrada("lluvia", x.id, x.fecha, lluvia=x) for x in listar_lluvias(conn, desde, hasta)
                     if cuentan is None or x.id in cuentan]
        entradas += [Entrada("silobolsa", s.id, s.fecha, silobolsa=s) for s in silobolsas_armadas(conn)
                     if s.lote_id in visibles and desde <= s.fecha <= hasta]
        entradas += [Entrada("grano", m.id, m.fecha, grano=m) for lote in visibles
                     for m in listar_movimientos(conn, lote_id=lote, desde=desde, hasta=hasta)]
    # Estable: dentro de cada tipo queda el orden de su listado (la carga más nueva primero).
    return sorted(entradas, key=lambda e: (-e.fecha.toordinal(), _ORDEN_TIPO[e.tipo]))


# Historial del panel, con filtros (RF-38, HU-19) ----------------------------------------------------------------

_TABLA = {"labor": "labor", "lluvia": "lluvia", "compra": "compra", "gasoil": "combustible", "desmonte": "desmonte",
          "silobolsa": "silobolsa", "uso": "movimiento_stock", "grano": "movimiento_grano"}
# En movimiento_stock están también lo que entró por compras y salió en labores: del historial son solo los usos.
# Los kilos de una silobolsa armada son de la silobolsa, y las que se armaron con una cosecha se ven en la cosecha.
_SOLO = {"uso": [f"x.tipo in {TIPOS_MOVIMIENTO}"], "grano": ["x.tipo <> 'silobolsa'"],
         "silobolsa": ["exists (select 1 from movimiento_grano m where m.silobolsa_id = x.id and m.tipo = 'silobolsa' "
                       "and (m.anulada_en is null or x.anulada_en is not null))"]}
_DE_ESE_LOTE = {"grano": "exists (select 1 from cosecha co join ciclo c on c.id = co.ciclo_id "
                         "where co.id = x.cosecha_id and c.lote_id = %(lote)s)"}
_POR_ID = {"labor": labores_por_id, "lluvia": lluvias_por_id, "compra": compras_por_id,
           "gasoil": combustible_por_id, "desmonte": desmontes_por_id, "silobolsa": silobolsas_por_id,
           "uso": usos_por_id, "grano": movimientos_por_id}
_DEL_LOTE = ("labor", "desmonte", "silobolsa", "grano")
_ANULADAS = {"sin": "x.anulada_en is null", "con": "true", "solo": "x.anulada_en is not null"}


@dataclass(frozen=True)
class Anulacion:
    """Quién anuló la carga, cuándo, desde dónde y por qué (RF-38, RN-09)."""
    anulada_en: datetime
    anulada_por: UUID
    anulada_por_nombre: str | None               # None si esa persona ya no es visible (RLS)
    origen: str | None                           # bot, panel o administrador; None si no quedó en la auditoría
    motivo: str | None


@dataclass(frozen=True)
class Posicion:
    """Dónde quedó una página: la última carga vista. La siguiente sigue desde ahí, así una carga o una anulación
    hecha en el medio no repite ni saltea ninguna."""
    fecha: date
    creado_en: datetime
    id: UUID


@dataclass(frozen=True)
class CargaHistorial:
    tipo: str                                    # uno de TIPOS
    posicion: Posicion
    carga: (Labor | LluviaCargada | CompraCargada | CombustibleCargado | DesmonteCargado | SilobolsaCargada
            | UsoCargado | MovimientoCargado)
    anulacion: Anulacion | None                  # None si está vigente


@dataclass(frozen=True)
class Pagina:
    cargas: list[CargaHistorial]
    total: int                                   # todas las que cumplen los filtros, no solo las de la página
    siguiente: Posicion | None                   # None en la última página


def buscar_cargas(conn: psycopg.Connection, desde: date, hasta: date, *, tipo: str | None = None,
                  lote_id: UUID | None = None, persona: UUID | str | None = None, anuladas: str = "sin",
                  costo_incompleto: bool = False, limite: int = 30, despues_de: Posicion | None = None) -> Pagina:
    """Las cargas del establecimiento entre dos fechas (inclusive) que cumplen todos los filtros, de la más nueva a
    la más vieja: por la fecha de la carga (RB-25) y, el mismo día, por cuándo se cargó.

    - `persona`: quien la cargó, o ADMINISTRADOR. Solo el dueño (RF-38).
    - `lote_id`: sus labores y desmontes, las silobolsas que están ahí, y las lluvias de sus zonas y la general
      (RF-35, pedido del 29/12/2026); el gasoil y las compras no entran (decisión del 18/12/2026).
    - `anuladas`: 'sin', 'con' o 'solo'. Solo el dueño las ve.
    - `costo_incompleto`: solo las labores a las que les falta algún costo. Solo quien ve costos (RB-18).

    Un lote o una persona de otro establecimiento, o que no existe, no devuelve nada (RNF-16).
    """
    if tipo is not None and tipo not in TIPOS:
        raise ErrorValidacion("Ese tipo de carga no existe.", "tipo")
    if anuladas not in _ANULADAS:
        raise ErrorValidacion("Las anuladas van sin, con o solo.", "anuladas")
    if (persona is not None or anuladas != "sin") and not es_dueno(conn):
        raise SinPermiso(SOLO_DUENO if persona is not None else "Las cargas anuladas las ve solo el dueño.")
    if costo_incompleto and not ve_costos(conn):
        raise SinPermiso("No tenés permiso para ver costos.")
    tipos = [t for t in TIPOS if tipo in (None, t)]
    if lote_id is not None:
        if conn.execute("select 1 from lote where establecimiento_id = app.establecimiento_id() and id = %s",
                        (lote_id,)).fetchone() is None:
            return Pagina([], 0, None)
        tipos = [t for t in tipos if t in (*_DEL_LOTE, "lluvia")]
    if costo_incompleto:
        tipos = [t for t in tipos if t == "labor"]
    if not tipos:
        return Pagina([], 0, None)

    lluvias = (lluvias_que_cuentan(conn, desde, hasta, zonas_de_lotes(conn, [lote_id]).values())
               if lote_id is not None and "lluvia" in tipos else None)
    datos = {"desde": desde, "hasta": hasta, "lote": lote_id, "persona": persona, "lluvias": list(lluvias or ())}
    comunes = ["x.establecimiento_id = app.establecimiento_id()", "x.fecha between %(desde)s and %(hasta)s",
               _ANULADAS[anuladas]]
    if persona == ADMINISTRADOR:
        comunes.append("x.origen = 'administrador'")
    elif persona is not None:                    # lo que cargó como administrador va aparte, no a su nombre
        comunes.append("x.creado_por = %(persona)s and x.origen <> 'administrador'")

    def consulta(t: str) -> str:
        propias = ([_DE_ESE_LOTE.get(t, "x.lote_id = %(lote)s")] if lote_id is not None and t in _DEL_LOTE else []) + (
            ["x.costo_incompleto"] if costo_incompleto else []) + (
            ["x.id = any(%(lluvias)s)"] if t == "lluvia" and lluvias is not None else []) + _SOLO.get(t, [])
        return (f"select '{t}' as tipo, x.id, x.fecha, x.creado_en, x.anulada_en, x.anulada_por, x.motivo_anulacion "
                f"from {_TABLA[t]} x where {' and '.join(comunes + propias)}")

    todas = " union all ".join(consulta(t) for t in tipos)
    total = conn.execute(f"select count(*) from ({todas}) t", datos).fetchone()[0]
    desde_ahi = ""
    if despues_de is not None:
        desde_ahi = "where (t.fecha, t.creado_en, t.id) < (%(p_fecha)s, %(p_creado)s, %(p_id)s)"
        datos |= {"p_fecha": despues_de.fecha, "p_creado": despues_de.creado_en, "p_id": despues_de.id}
    filas = conn.execute(f"select * from ({todas}) t {desde_ahi} "
                         "order by t.fecha desc, t.creado_en desc, t.id desc limit %(limite)s",
                         {**datos, "limite": limite + 1}).fetchall()
    hay_mas, filas = len(filas) > limite, filas[:limite]
    cuerpos = {(t, c.id): c for t in tipos if (ids := [f[1] for f in filas if f[0] == t])
               for c in _POR_ID[t](conn, ids)}
    anulaciones = _anulaciones(conn, [(f[0], f[1], *f[4:]) for f in filas if f[4] is not None])
    cargas = []
    for t, id_, fecha, creado_en, *_resto in filas:
        anulacion = anulaciones.get((t, id_))
        carga = cuerpos[(t, id_)]
        if anulacion:
            carga = replace(carga, puede_anular=False)
        cargas.append(CargaHistorial(t, Posicion(fecha, creado_en, id_), carga, anulacion))
    return Pagina(cargas, total, cargas[-1].posicion if hay_mas else None)


def _anulaciones(conn: psycopg.Connection, filas: list[tuple]) -> dict[tuple[str, UUID], Anulacion]:
    """Los datos de cada anulación. Desde dónde se anuló (bot, panel o administrador) sale de la auditoría, que solo
    lee el dueño; lo del administrador va a nombre de "Administrador" (decisión del 3/12/2026)."""
    if not filas:
        return {}
    origenes = {(t, i): o for t, i, o in conn.execute(
        "select a.tabla, a.registro_id, a.origen from auditoria a "
        "where a.establecimiento_id = app.establecimiento_id() and a.tabla = any(%s) and a.registro_id = any(%s) "
        "and a.accion = 'update' and a.antes ->> 'anulada_en' is null and a.despues ->> 'anulada_en' is not null",
        (list({_TABLA[f[0]] for f in filas}), [f[1] for f in filas])).fetchall()}
    nombres = dict(conn.execute("select id, nombre from usuario where id = any(%s)",
                                (list({f[3] for f in filas}),)).fetchall())
    salida = {}
    for t, id_, cuando, por, motivo in filas:
        origen = origenes.get((_TABLA[t], id_))
        nombre = "Administrador" if origen == ADMINISTRADOR else nombres.get(por)
        salida[(t, id_)] = Anulacion(cuando, por, nombre, origen, motivo)
    return salida


def labor_del_historial(conn: psycopg.Connection, labor_id: UUID) -> tuple[Labor, Anulacion | None]:
    """Una labor por su id, de cualquier fecha. Anulada, solo para el dueño (RF-38); para los demás no existe."""
    fila = conn.execute(
        "select anulada_en, anulada_por, motivo_anulacion from labor "
        "where establecimiento_id = app.establecimiento_id() and id = %s", (labor_id,)).fetchone()
    if fila is None or fila[0] is not None and not es_dueno(conn):
        raise NoExiste("La labor no existe o ya está anulada.")
    [labor] = labores_por_id(conn, [labor_id])
    if fila[0] is None:
        return labor, None
    return replace(labor, puede_anular=False), _anulaciones(conn, [("labor", labor_id, *fila)])[("labor", labor_id)]


@dataclass(frozen=True)
class PersonaHistorial:
    id: UUID | str                               # o ADMINISTRADOR
    nombre: str | None
    activa: bool                                 # False si ya no tiene acceso: lo que cargó sigue en el historial


def personas_del_historial(conn: psycopg.Connection) -> list[PersonaHistorial]:
    """Por quién se puede filtrar: los miembros del establecimiento, también los dados de baja, y el administrador si
    cargó algo. Solo el dueño (RF-38)."""
    if not es_dueno(conn):
        raise SinPermiso(SOLO_DUENO)
    personas = [PersonaHistorial(*f) for f in conn.execute(
        "select m.usuario_id, u.nombre, m.activa and u.activo from membresia m "
        "left join usuario u on u.id = m.usuario_id where m.establecimiento_id = app.establecimiento_id() "
        "order by 3 desc, lower(u.nombre), m.usuario_id").fetchall()]
    hay = " or ".join(f"exists (select 1 from {t} where establecimiento_id = app.establecimiento_id() "
                      "and origen = 'administrador')" for t in _TABLA.values())
    if conn.execute(f"select {hay}").fetchone()[0]:
        personas.append(PersonaHistorial(ADMINISTRADOR, "Administrador", True))
    return personas
