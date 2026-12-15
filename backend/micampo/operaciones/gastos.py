"""Gasto por lote, ciclo y campaña: cuánto se lleva gastado en producción (RN-10, RN-15, RN-18, RN-20, RF-39, RB-18).
La usan el bot ("¿cuánto se va gastando en el lote 3?") y el panel (GET /api/lotes/{id}/gasto y
GET /api/campanas/gasto), con los mismos números.

Decisiones del 15/12/2026, contrastadas con el diseño:
- El gasto de un ciclo son sus costos de producción: el servicio y los insumos de cada labor vigente, con el costo
  guardado al cargarla (RN-10), y el embolsado de sus cosechas (RN-20). Las anuladas no cuentan.
- Una labor con costo incompleto suma lo que tiene; se cuenta aparte para avisar que el total puede ser mayor.
- El gasoil y las compras son del establecimiento: las compras van al stock y cuentan cuando el producto se aplica.
- El desmonte es gasto del establecimiento (RN-18, RF-02): no suma. Se informa junto al ciclo para el que se hizo
  (los del lote desde el cierre del ciclo anterior hasta el cierre de este), porque es plata que se puso en el lote.
- Sin filtro, el gasto de un lote es el de su ciclo abierto o en preparación; si no tiene, el del último cerrado.
- La campaña es grano + año agrícola (RF-39): no se suman granos distintos.
- Solo el dueño o el encargado con costos habilitados (app.visibilidad); si no, SinPermiso.

Las sumas se hacen en la base, en NUMERIC; acá solo se suman Decimal (nunca float).
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones.comun import ve_costos

CERO = Decimal("0")
SIN_PERMISO = "No tenés permiso para ver costos. Pedile al dueño que te los habilite."


@dataclass(frozen=True)
class RubroLabor:
    """El gasto de un tipo de labor en el ciclo o la campaña."""
    tipo_labor: str
    nombre: str
    labores: int
    total_usd: Decimal
    incompletas: int = 0                         # de esas labores, cuántas tienen el costo incompleto


@dataclass(frozen=True)
class DesmonteDelLote:
    id: UUID
    fecha: date
    ha: Decimal
    costo_usd: Decimal


@dataclass(frozen=True)
class GastoCiclo:
    ciclo_id: UUID
    ciclo: str                                   # "Soja 2026/27" o "en preparación"
    estado: str                                  # en_preparacion, abierto o cerrado
    lote_id: UUID
    lote: str
    campo: str
    cultivo_id: UUID | None
    cultivo: str | None
    campana_anio: int | None
    ha_limpias: Decimal
    fecha_inicio: date
    fecha_cierre: date | None
    servicios_usd: Decimal
    insumos_usd: Decimal
    embolsado_usd: Decimal
    total_usd: Decimal
    total_ha_usd: Decimal | None                 # sobre las ha limpias del ciclo (RN-12); None con 0 ha
    labores: int
    incompletas: int                             # cargas con costo incompleto: el total puede ser mayor
    por_labor: list[RubroLabor]
    desmontes: list[DesmonteDelLote]             # gasto del establecimiento: no suma (RN-18)


@dataclass(frozen=True)
class GastoCampana:
    cultivo_id: UUID
    cultivo: str
    campana_anio: int
    nombre: str                                  # "Soja 2026/27"
    ciclos: list[GastoCiclo]
    servicios_usd: Decimal
    insumos_usd: Decimal
    embolsado_usd: Decimal
    total_usd: Decimal
    ha_limpias: Decimal
    total_ha_usd: Decimal | None
    labores: int
    incompletas: int
    por_labor: list[RubroLabor]


def _controlar(conn: psycopg.Connection) -> None:
    if not ve_costos(conn):
        raise SinPermiso(SIN_PERMISO)


def _por_ha(total: Decimal, ha: Decimal) -> Decimal | None:
    return (total / ha).quantize(Decimal("0.01"), ROUND_HALF_UP) if ha > 0 else None


def nombre_campana(cultivo: str, anio: int) -> str:
    """Como app.nombre_ciclo: «Soja 2026/27»."""
    return f"{cultivo} {anio}/{(anio + 1) % 100:02d}"


def _ordenar(rubros: list[RubroLabor]) -> list[RubroLabor]:
    return sorted(rubros, key=lambda r: (-r.total_usd, r.nombre))


def _gasto_ciclos(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> list[GastoCiclo]:
    """El gasto de cada ciclo visible, en el orden de `ciclo_ids`."""
    if not ciclo_ids:
        return []
    ciclos = conn.execute(
        """select c.id, app.nombre_ciclo(c.id), c.estado, c.lote_id, lo.nombre, ca.nombre, c.cultivo_id, cu.nombre,
                  c.campana_anio, c.ha_limpias, c.fecha_inicio, c.fecha_cierre,
                  (select max(a.fecha_cierre) from ciclo a
                    where a.lote_id = c.lote_id and a.estado = 'cerrado' and a.fecha_cierre <= c.fecha_inicio
                      and a.id <> c.id)
             from ciclo c
             join lote lo on lo.id = c.lote_id
             join campo ca on ca.id = lo.campo_id
             left join cultivo cu on cu.id = c.cultivo_id
            where c.establecimiento_id = app.establecimiento_id() and c.id = any(%s)""",
        (list(ciclo_ids),)).fetchall()
    if not ciclos:
        return []
    ids = [f[0] for f in ciclos]
    rubros: dict[UUID, list[RubroLabor]] = {i: [] for i in ids}
    sumas: dict[UUID, list] = {i: [CERO, CERO, 0, 0] for i in ids}     # servicios, insumos, labores, incompletas
    for ciclo_id, codigo, nombre, n, servicios, insumos, total, incompletas in conn.execute(
            """select l.ciclo_id, t.codigo, t.nombre, count(*), coalesce(sum(l.costo_servicio_usd), 0),
                      sum(l.costo_insumos_usd), sum(coalesce(l.costo_servicio_usd, 0) + l.costo_insumos_usd),
                      count(*) filter (where l.costo_incompleto)
                 from labor l join tipo_labor t on t.id = l.tipo_labor_id
                where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null
                  and l.ciclo_id = any(%s)
                group by l.ciclo_id, t.codigo, t.nombre""", (ids,)).fetchall():
        rubros[ciclo_id].append(RubroLabor(codigo, nombre, n, total, incompletas))
        s = sumas[ciclo_id]
        s[0] += servicios
        s[1] += insumos
        s[2] += n
        s[3] += incompletas
    embolsado: dict[UUID, tuple[Decimal, int]] = {
        f[0]: (f[1], f[2]) for f in conn.execute(
            """select ciclo_id, coalesce(sum(costo_embolsado_usd), 0),
                      count(*) filter (where destino = 'bolson' and costo_embolsado_usd is null)
                 from cosecha
                where establecimiento_id = app.establecimiento_id() and anulada_en is null and ciclo_id = any(%s)
                group by ciclo_id""", (ids,)).fetchall()}
    desmontes: dict[UUID, list[DesmonteDelLote]] = {i: [] for i in ids}
    for f in ciclos:
        filas = conn.execute(
            """select id, fecha, ha, costo_usd from desmonte
                where establecimiento_id = app.establecimiento_id() and anulada_en is null and lote_id = %s
                  and (%s::date is null or fecha >= %s::date) and (%s::date is null or fecha < %s::date)
                order by fecha, creado_en""", (f[3], f[12], f[12], f[11], f[11])).fetchall()
        desmontes[f[0]] = [DesmonteDelLote(*d) for d in filas]
    gastos = {}
    for (cid, nombre, estado, lote_id, lote, campo, cultivo_id, cultivo, anio, ha, inicio, cierre, _prev) in ciclos:
        servicios, insumos, n, incompletas = sumas[cid]
        emb, emb_incompletas = embolsado.get(cid, (CERO, 0))
        total = servicios + insumos + emb
        gastos[cid] = GastoCiclo(cid, nombre, estado, lote_id, lote, campo, cultivo_id, cultivo, anio, ha, inicio,
                                 cierre, servicios, insumos, emb, total, _por_ha(total, ha), n,
                                 incompletas + emb_incompletas, _ordenar(rubros[cid]), desmontes[cid])
    return [gastos[i] for i in ciclo_ids if i in gastos]


def gasto_lote(conn: psycopg.Connection, lote_id: UUID, *, campana_anio: int | None = None,
               cultivo_id: UUID | None = None) -> list[GastoCiclo]:
    """El gasto del lote. Sin filtros, el del ciclo en curso o, si no hay, el del último cerrado (una sola entrada).
    Con campaña o cultivo, el de cada ciclo que coincide, del más nuevo al más viejo. Vacío si el lote no tiene
    ciclos o no es del establecimiento."""
    _controlar(conn)
    filtro = campana_anio is not None or cultivo_id is not None
    filas = conn.execute(
        """select id from ciclo
            where establecimiento_id = app.establecimiento_id() and lote_id = %s
              and (%s::smallint is null or campana_anio = %s::smallint)
              and (%s::uuid is null or cultivo_id = %s::uuid)
            order by estado = 'cerrado', fecha_inicio desc, creado_en desc""",
        (lote_id, campana_anio, campana_anio, cultivo_id, cultivo_id)).fetchall()
    ids = [f[0] for f in filas]
    return _gasto_ciclos(conn, ids if filtro else ids[:1])


def gasto_campana(conn: psycopg.Connection, cultivo_id: UUID, campana_anio: int) -> GastoCampana:
    """El gasto de todos los ciclos de un grano en un año agrícola (RF-39), por lote y en total."""
    _controlar(conn)
    cultivo = conn.execute("select nombre from cultivo where id = %s", (cultivo_id,)).fetchone()
    if cultivo is None:
        raise ErrorValidacion("Ese cultivo no existe.", "cultivo_id")
    nombre_cultivo = cultivo[0]
    ids = [f[0] for f in conn.execute(
        """select c.id from ciclo c join lote lo on lo.id = c.lote_id join campo ca on ca.id = lo.campo_id
            where c.establecimiento_id = app.establecimiento_id() and c.cultivo_id = %s and c.campana_anio = %s
            order by ca.nombre, lo.nombre, c.fecha_inicio""", (cultivo_id, campana_anio)).fetchall()]
    ciclos = _gasto_ciclos(conn, ids)
    rubros: dict[str, RubroLabor] = {}
    for x in ciclos:
        for r in x.por_labor:
            a = rubros.get(r.tipo_labor)
            rubros[r.tipo_labor] = r if a is None else RubroLabor(r.tipo_labor, r.nombre, a.labores + r.labores,
                                                                   a.total_usd + r.total_usd,
                                                                   a.incompletas + r.incompletas)
    total = sum((x.total_usd for x in ciclos), CERO)
    ha = sum((x.ha_limpias for x in ciclos), CERO)
    return GastoCampana(cultivo_id, nombre_cultivo, campana_anio, nombre_campana(nombre_cultivo, campana_anio),
                        ciclos, sum((x.servicios_usd for x in ciclos), CERO),
                        sum((x.insumos_usd for x in ciclos), CERO), sum((x.embolsado_usd for x in ciclos), CERO),
                        total, ha, _por_ha(total, ha), sum(x.labores for x in ciclos),
                        sum(x.incompletas for x in ciclos), _ordenar(list(rubros.values())))


def cultivos_de_la_campana(conn: psycopg.Connection, campana_anio: int) -> list[tuple[UUID, str]]:
    """Los granos que tienen ciclos en ese año agrícola (para pedir de cuál, sin sumarlos)."""
    return [(f[0], f[1]) for f in conn.execute(
        """select distinct cu.id, cu.nombre from ciclo c join cultivo cu on cu.id = c.cultivo_id
            where c.establecimiento_id = app.establecimiento_id() and c.campana_anio = %s
            order by cu.nombre""", (campana_anio,)).fetchall()]


def campana_actual(hoy: date) -> int:
    """El año agrícola va de mayo a abril (RF-39): en diciembre de 2026 es la 2026/27; en marzo de 2027, también."""
    return hoy.year if hoy.month >= 5 else hoy.year - 1
