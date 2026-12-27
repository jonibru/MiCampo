"""Gasto por lote, ciclo y campaña: cuánto se lleva gastado en producción (RN-10, RN-15, RN-18, RN-20, RF-39, RB-18).
La usan el bot ("¿cuánto se va gastando en el lote 3?") y el panel (GET /api/lotes/{id}/gasto y
GET /api/campanas/gasto), con los mismos números.

Decisiones del 15/12/2026, contrastadas con el diseño:
- El gasto de un ciclo son sus costos de producción: el servicio y los insumos de cada labor vigente, con el costo
  guardado al cargarla (RN-10), y el embolsado de sus cosechas (RN-20). Las anuladas no cuentan.
- Una labor con costo incompleto suma lo que tiene; se cuenta aparte para avisar que el total puede ser mayor.
- Las compras van al stock y cuentan cuando el producto se aplica.
- El gasoil no suma en ningún lado (decisión del 21/12/2026): el precio de cada labor ya lo incluye (RN-11).
- Las silobolsas, los repuestos y los otros que se usan son gasto del establecimiento (RN-15, RF-19; dueño, 27/12/2026):
  suman en el del año y en el de un período sin lote, con el costo del momento (RN-10), y nunca en un lote ni en un grano.
- El desmonte es gasto del establecimiento (RN-18, RF-02): no suma. Se informa junto al ciclo para el que se hizo
  (los del lote desde el cierre del ciclo anterior hasta el cierre de este), porque es plata que se puso en el lote.
- Sin filtro, el gasto de un lote es el de su ciclo abierto o en preparación; si no tiene, el del último cerrado.
- La campaña es grano + año agrícola (RF-39): no se suman granos distintos.
- Solo el dueño o el encargado con costos habilitados (app.visibilidad); si no, SinPermiso.

Pedido del 15/12/2026 (mejoras sugeridas después de B3, aprobadas):
- Cada tipo de labor lleva también su costo por ha (sobre las mismas ha que el total).
- Cada labor con costo incompleto dice qué le falta: el precio de un producto, el valor de referencia de la labor o
  el costo del servicio ("otra"), para completarlo. Desde el 17/12/2026 no hay temporales: una labor vieja con
  temporales sin pago ya no se completa sola (el pago por día de referencia no se carga más); hay que anularla y
  cargarla de nuevo.
- El gasto del establecimiento en una campaña (año agrícola, del 1/5 al 30/4): cada grano por separado, los lotes
  en preparación (barbechos que todavía no tienen cultivo) y los desmontes de esas fechas (RN-15, RN-18). El total
  los junta; por ha, sobre las ha de los ciclos con cultivo.
- El gasto de un período, por fecha de cada carga: de uno o varios lotes (labores; los desmontes se informan aparte)
  o de todo el establecimiento (labores, embolsado, desmontes y lo usado de silobolsas, repuestos y otros).

IVA (pedido del 26/12/2026): los totales van sin IVA, como siempre. Si el establecimiento lo tiene prendido, cada gasto trae
además el IVA de los insumos aplicados (`iva`), para mostrarlo aparte: nunca está sumado (operaciones/iva.py).

Las sumas se hacen en la base, en NUMERIC; acá solo se suman Decimal (nunca float).
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.iva import ALICUOTA_SQL, Iva, iva_de_bases, muestra_iva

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
    total_ha_usd: Decimal | None = None          # sobre las ha del ciclo, la campaña o el período


@dataclass(frozen=True)
class Pendiente:
    """Una labor con costo incompleto y lo que le falta para completarlo."""
    labor_id: UUID
    fecha: date
    tipo_labor: str                              # el nombre: "Disco", "Pulverización con mosquito"
    lote_id: UUID
    lote: str
    falta: list[str]                             # "el precio de Randap", "el valor de referencia de Disco"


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
    pendientes: list[Pendiente]                  # qué le falta a cada labor con costo incompleto
    iva: Iva | None = None                       # el de los insumos, no sumado; None si no se muestra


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
    pendientes: list[Pendiente]
    iva: Iva | None = None


@dataclass(frozen=True)
class GastoEstablecimiento:
    campana_anio: int
    nombre: str                                  # "2026/27"
    desde: date                                  # 1/5 del año de la campaña
    hasta: date                                  # 30/4 del año siguiente
    campanas: list[GastoCampana]                 # cada grano, de mayor a menor gasto
    en_preparacion: list[GastoCiclo]             # sin cultivo todavía, empezados en esas fechas
    produccion_usd: Decimal                      # granos + lotes en preparación
    desmontes_usd: Decimal
    desmontes_ha: Decimal
    total_usd: Decimal
    ha: Decimal                                  # ha limpias de los ciclos con cultivo
    total_ha_usd: Decimal | None                 # solo lo de los cultivos sobre esas ha
    incompletas: int
    pendientes: list[Pendiente]
    iva: Iva | None = None
    usos_usd: Decimal = CERO                     # silobolsas, repuestos y otros usados
    usos: int = 0
    usos_sin_precio: int = 0                     # de esos, los que no tenían precio al usarse: el total puede ser mayor


@dataclass(frozen=True)
class GastoPeriodo:
    desde: date
    hasta: date
    lote_ids: list[UUID] | None                  # None: todo el establecimiento
    servicios_usd: Decimal
    insumos_usd: Decimal
    embolsado_usd: Decimal
    labores_usd: Decimal                         # servicios + insumos + embolsado
    desmontes_usd: Decimal                       # solo en todo el establecimiento (de un lote, va aparte)
    total_usd: Decimal
    ha: Decimal                                  # ha limpias actuales de los lotes
    total_ha_usd: Decimal | None
    labores: int
    incompletas: int
    por_labor: list[RubroLabor]
    pendientes: list[Pendiente]
    desmontes: list[DesmonteDelLote]             # de los lotes pedidos (no suman a un lote)
    iva: Iva | None = None
    usos_usd: Decimal = CERO                     # silobolsas, repuestos y otros usados; 0 si se pidió un lote
    usos: int = 0
    usos_sin_precio: int = 0                     # de esos, los que no tenían precio al usarse: el total puede ser mayor


@dataclass(frozen=True)
class ServicioLabor:
    """Lo que costó el servicio de un tipo de labor, sin sus insumos. La resiembra va aparte de la siembra."""
    nombre: str
    total_usd: Decimal
    sin_costo: int                               # labores sin el costo del servicio: el total puede ser mayor
    por_lote: list[int]                          # cuántas veces se hizo en cada lote donde se hizo


@dataclass(frozen=True)
class InsumoUsado:
    """Un producto usado en las labores: cuánto, en su unidad, y lo que costó."""
    producto_id: UUID
    nombre: str
    unidad: str
    cantidad: Decimal | None
    total_usd: Decimal
    sin_precio: int                              # veces que se usó sin precio: el total puede ser mayor


@dataclass(frozen=True)
class DetalleGasto:
    """De qué se compone el gasto: el servicio de cada labor y cada insumo, de mayor a menor."""
    servicios: list[ServicioLabor]
    insumos: list[InsumoUsado]


def _controlar(conn: psycopg.Connection) -> None:
    if not ve_costos(conn):
        raise SinPermiso(SIN_PERMISO)


def _por_ha(total: Decimal, ha: Decimal) -> Decimal | None:
    return (total / ha).quantize(Decimal("0.01"), ROUND_HALF_UP) if ha > 0 else None


def nombre_campana(cultivo: str, anio: int) -> str:
    """Como app.nombre_ciclo: «Soja 2026/27»."""
    return f"{cultivo} {anio}/{(anio + 1) % 100:02d}"


def _ordenar(rubros: list[RubroLabor], ha: Decimal | None = None) -> list[RubroLabor]:
    """De mayor a menor gasto; con `ha`, cada uno con su costo por ha."""
    if ha is not None:
        rubros = [RubroLabor(r.tipo_labor, r.nombre, r.labores, r.total_usd, r.incompletas,
                             _por_ha(r.total_usd, ha)) for r in rubros]
    return sorted(rubros, key=lambda r: (-r.total_usd, r.nombre))


def _juntar(rubros: list[RubroLabor]) -> list[RubroLabor]:
    """Los mismos tipos de labor de varios ciclos, sumados."""
    juntos: dict[str, RubroLabor] = {}
    for r in rubros:
        a = juntos.get(r.tipo_labor)
        juntos[r.tipo_labor] = r if a is None else RubroLabor(r.tipo_labor, r.nombre, a.labores + r.labores,
                                                              a.total_usd + r.total_usd, a.incompletas + r.incompletas)
    return list(juntos.values())


_PENDIENTES = """
    select l.id, l.fecha, case when l.resiembra then 'Resiembra' else t.nombre end, l.lote_id,
           lo.nombre, t.costeo, l.costo_servicio_usd is null,
           exists (select 1 from carpida ca where ca.labor_id = l.id),
           coalesce((select array_agg(app.nombre_visible(p.nombre, p.concentracion_pct) order by m.orden)
                       from labor_insumo i join producto p on p.id = i.producto_id
                       join movimiento_stock m on m.labor_insumo_id = i.id
                      where i.labor_id = l.id and i.precio_unitario_usd is null), '{}')
      from labor l join tipo_labor t on t.id = l.tipo_labor_id join lote lo on lo.id = l.lote_id
     where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null and l.costo_incompleto"""


def _pendiente(fila) -> Pendiente:
    labor_id, fecha, tipo, lote_id, lote, costeo, sin_servicio, temporales, productos = fila
    falta = [f"el precio de {nombre}" for nombre in productos]
    if sin_servicio:
        if temporales:                           # anterior al 17/12/2026
            falta.append("el costo del servicio (tiene temporales sin pago: anulala y cargala de nuevo)")
        elif costeo == "por_ha":
            falta.append(f"el valor de referencia de {'Siembra' if tipo == 'Resiembra' else tipo}")
        else:
            falta.append("el costo del servicio")
    return Pendiente(labor_id, fecha, tipo, lote_id, lote, falta)


def _pendientes(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> dict[UUID, list[Pendiente]]:
    """Por ciclo, sus labores con costo incompleto, de la más vieja a la más nueva."""
    salida: dict[UUID, list[Pendiente]] = {}
    for fila in conn.execute(
            _PENDIENTES.replace("select l.id,", "select l.ciclo_id, l.id,") + " and l.ciclo_id = any(%s) "
            "order by l.fecha, l.creado_en", (list(ciclo_ids),)).fetchall():
        salida.setdefault(fila[0], []).append(_pendiente(fila[1:]))
    return salida


_BASES_IVA = f"""select {ALICUOTA_SQL}, sum(i.costo_usd)
      from labor_insumo i join labor l on l.id = i.labor_id join producto p on p.id = i.producto_id
     where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null and i.costo_usd is not null"""


def iva_ciclos(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> Iva | None:
    """El IVA de los insumos aplicados en esos ciclos, todos juntos."""
    if not muestra_iva(conn):
        return None
    return iva_de_bases(conn.execute(f"{_BASES_IVA} and l.ciclo_id = any(%s) group by 1", (ciclo_ids,)).fetchall())


def _iva_por_ciclo(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> dict[UUID, Iva | None]:
    if not muestra_iva(conn):
        return dict.fromkeys(ciclo_ids)
    bases: dict[UUID, list] = {i: [] for i in ciclo_ids}
    for ciclo_id, *base in conn.execute(_BASES_IVA.replace("select ", "select l.ciclo_id, ", 1)
                                        + " and l.ciclo_id = any(%s) group by 1, 2", (ciclo_ids,)).fetchall():
        bases[ciclo_id].append(base)
    return {i: iva_de_bases(b) for i, b in bases.items()}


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
    pendientes = _pendientes(conn, ids)
    desmontes: dict[UUID, list[DesmonteDelLote]] = {i: [] for i in ids}
    for f in ciclos:
        filas = conn.execute(
            """select id, fecha, ha, costo_usd from desmonte
                where establecimiento_id = app.establecimiento_id() and anulada_en is null and lote_id = %s
                  and (%s::date is null or fecha >= %s::date) and (%s::date is null or fecha < %s::date)
                order by fecha, creado_en""", (f[3], f[12], f[12], f[11], f[11])).fetchall()
        desmontes[f[0]] = [DesmonteDelLote(*d) for d in filas]
    ivas = _iva_por_ciclo(conn, ids)
    gastos = {}
    for (cid, nombre, estado, lote_id, lote, campo, cultivo_id, cultivo, anio, ha, inicio, cierre, _prev) in ciclos:
        servicios, insumos, n, incompletas = sumas[cid]
        emb, emb_incompletas = embolsado.get(cid, (CERO, 0))
        total = servicios + insumos + emb
        gastos[cid] = GastoCiclo(cid, nombre, estado, lote_id, lote, campo, cultivo_id, cultivo, anio, ha, inicio,
                                 cierre, servicios, insumos, emb, total, _por_ha(total, ha), n,
                                 incompletas + emb_incompletas, _ordenar(rubros[cid], ha), desmontes[cid],
                                 pendientes.get(cid, []), ivas[cid])
    return [gastos[i] for i in ciclo_ids if i in gastos]


def gasto_ciclos(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> list[GastoCiclo]:
    """El gasto de cada ciclo pedido, en ese orden."""
    _controlar(conn)
    return _gasto_ciclos(conn, ciclo_ids)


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
    return _campana(conn, cultivo_id, nombre_cultivo, campana_anio, _gasto_ciclos(conn, ids))


def _campana(conn, cultivo_id: UUID, nombre_cultivo: str, campana_anio: int, ciclos: list[GastoCiclo]) -> GastoCampana:
    total = sum((x.total_usd for x in ciclos), CERO)
    ha = sum((x.ha_limpias for x in ciclos), CERO)
    return GastoCampana(cultivo_id, nombre_cultivo, campana_anio, nombre_campana(nombre_cultivo, campana_anio),
                        ciclos, sum((x.servicios_usd for x in ciclos), CERO),
                        sum((x.insumos_usd for x in ciclos), CERO), sum((x.embolsado_usd for x in ciclos), CERO),
                        total, ha, _por_ha(total, ha), sum(x.labores for x in ciclos),
                        sum(x.incompletas for x in ciclos),
                        _ordenar(_juntar([r for x in ciclos for r in x.por_labor]), ha),
                        sorted((p for x in ciclos for p in x.pendientes), key=lambda p: p.fecha),
                        iva_ciclos(conn, [x.ciclo_id for x in ciclos]))


def fechas_campana(campana_anio: int) -> tuple[date, date]:
    """El año agrícola (RF-39): del 1/5 al 30/4 del año siguiente."""
    return date(campana_anio, 5, 1), date(campana_anio + 1, 4, 30)


def _desmontes(conn, desde: date, hasta: date) -> tuple[Decimal, Decimal]:
    return conn.execute(
        """select coalesce(sum(costo_usd), 0), coalesce(sum(ha), 0) from desmonte
            where establecimiento_id = app.establecimiento_id() and anulada_en is null
              and fecha between %s and %s""", (desde, hasta)).fetchone()


_USOS = """from movimiento_stock m join producto p on p.id = m.producto_id
    where m.establecimiento_id = app.establecimiento_id() and m.tipo in ('uso_repuesto', 'uso') and m.anulada_en is null
      and m.fecha between %s and %s"""
_COSTO_USO = "round(-m.cantidad * m.precio_unitario_usd, 2)"     # la cantidad de una salida es negativa


def _usos(conn, desde: date, hasta: date) -> tuple[Decimal, int, int]:
    """Lo usado de silobolsas, repuestos y otros: cuánto costó, cuántos usos y cuántos sin precio."""
    return conn.execute(f"select coalesce(sum({_COSTO_USO}), 0), count(*), "
                        f"count(*) filter (where m.precio_unitario_usd is null) {_USOS}", (desde, hasta)).fetchone()


def _bases_iva_usos(conn, desde: date, hasta: date) -> list[tuple]:
    return conn.execute(f"select {ALICUOTA_SQL}, sum({_COSTO_USO}) {_USOS} group by 1", (desde, hasta)).fetchall()


def gasto_establecimiento(conn: psycopg.Connection, campana_anio: int) -> GastoEstablecimiento:
    """Lo gastado en el establecimiento en un año agrícola: cada grano, los lotes en preparación, los
    desmontes y lo usado de silobolsas, repuestos y otros en esas fechas. El costo por ha es solo de los cultivos: lo
    demás no tiene sus ha en la cuenta, así que tampoco suma ahí (pedido del 24/12/2026)."""
    _controlar(conn)
    desde, hasta = fechas_campana(campana_anio)
    filas = conn.execute(
        """select c.id, c.cultivo_id, cu.nombre from ciclo c
             join lote lo on lo.id = c.lote_id join campo ca on ca.id = lo.campo_id
             left join cultivo cu on cu.id = c.cultivo_id
            where c.establecimiento_id = app.establecimiento_id()
              and (c.campana_anio = %s
                   or c.campana_anio is null and c.estado = 'en_preparacion' and c.fecha_inicio between %s and %s)
            order by ca.nombre, lo.nombre, c.fecha_inicio""", (campana_anio, desde, hasta)).fetchall()
    gastos = {g.ciclo_id: g for g in _gasto_ciclos(conn, [f[0] for f in filas])}
    granos: dict[UUID, tuple[str, list[GastoCiclo]]] = {}
    preparacion = []
    for ciclo_id, cultivo_id, cultivo in filas:
        g = gastos.get(ciclo_id)
        if g is None:
            continue
        if cultivo_id is not None and g.campana_anio == campana_anio:
            granos.setdefault(cultivo_id, (cultivo, []))[1].append(g)
        else:
            preparacion.append(g)
    campanas = sorted((_campana(conn, cid, nombre, campana_anio, ciclos) for cid, (nombre, ciclos) in granos.items()),
                      key=lambda x: (-x.total_usd, x.cultivo))
    cultivos = sum((x.total_usd for x in campanas), CERO)
    produccion = cultivos + sum((x.total_usd for x in preparacion), CERO)
    des_usd, des_ha = _desmontes(conn, desde, hasta)
    usos_usd, usos, sin_precio = _usos(conn, desde, hasta)
    total = produccion + des_usd + usos_usd
    ha = sum((x.ha_limpias for x in campanas), CERO)
    pendientes = sorted([p for x in campanas for p in x.pendientes] + [p for x in preparacion for p in x.pendientes],
                        key=lambda p: p.fecha)
    iva = iva_de_bases(conn.execute(f"{_BASES_IVA} and l.ciclo_id = any(%s) group by 1", (list(gastos),)).fetchall()
                       + _bases_iva_usos(conn, desde, hasta)) if muestra_iva(conn) else None
    return GastoEstablecimiento(campana_anio, f"{campana_anio}/{(campana_anio + 1) % 100:02d}", desde, hasta,
                                campanas, preparacion, produccion, des_usd, des_ha,
                                total, ha, _por_ha(cultivos, ha),
                                sum(x.incompletas for x in campanas) + sum(x.incompletas for x in preparacion),
                                pendientes, iva, usos_usd, usos, sin_precio)


def gasto_periodo(conn: psycopg.Connection, desde: date, hasta: date, *,
                  lote_ids: list[UUID] | None = None) -> GastoPeriodo:
    """Lo gastado entre dos fechas (inclusive), por la fecha de cada carga. De los lotes pedidos, sus labores y el
    embolsado de sus cosechas (los desmontes se informan aparte); sin lotes, todo el establecimiento, con los
    desmontes y lo usado de silobolsas, repuestos y otros."""
    _controlar(conn)
    lotes = list(lote_ids) if lote_ids is not None else None
    rubros, servicios, insumos, n, incompletas = [], CERO, CERO, 0, 0
    for codigo, nombre, cant, serv, ins, total, inc in conn.execute(
            """select t.codigo, t.nombre, count(*), coalesce(sum(l.costo_servicio_usd), 0), sum(l.costo_insumos_usd),
                      sum(coalesce(l.costo_servicio_usd, 0) + l.costo_insumos_usd),
                      count(*) filter (where l.costo_incompleto)
                 from labor l join tipo_labor t on t.id = l.tipo_labor_id
                where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null
                  and l.fecha between %s and %s and (%s::uuid[] is null or l.lote_id = any(%s::uuid[]))
                group by t.codigo, t.nombre""", (desde, hasta, lotes, lotes)).fetchall():
        rubros.append(RubroLabor(codigo, nombre, cant, total, inc))
        servicios, insumos, n, incompletas = servicios + serv, insumos + ins, n + cant, incompletas + inc
    embolsado = conn.execute(
        """select coalesce(sum(co.costo_embolsado_usd), 0) from cosecha co join ciclo c on c.id = co.ciclo_id
            where co.establecimiento_id = app.establecimiento_id() and co.anulada_en is null
              and co.fecha between %s and %s and (%s::uuid[] is null or c.lote_id = any(%s::uuid[]))""",
        (desde, hasta, lotes, lotes)).fetchone()[0]
    pendientes = [_pendiente(f) for f in conn.execute(
        _PENDIENTES + " and l.fecha between %s and %s and (%s::uuid[] is null or l.lote_id = any(%s::uuid[])) "
        "order by l.fecha, l.creado_en", (desde, hasta, lotes, lotes)).fetchall()]
    ha = conn.execute(
        """select coalesce(sum(coalesce(c.ha_limpias, l.ha_limpias)), 0) from lote l
             join campo ca on ca.id = l.campo_id
             left join ciclo c on c.lote_id = l.id and c.estado <> 'cerrado'
            where l.establecimiento_id = app.establecimiento_id()
              and (%s::uuid[] is null and not ca.archivado or l.id = any(%s::uuid[]))""", (lotes, lotes)).fetchone()[0]
    labores_usd = servicios + insumos + embolsado
    if lotes is None:
        des_usd, _h = _desmontes(conn, desde, hasta)
        usos_usd, usos, sin_precio = _usos(conn, desde, hasta)
        desmontes = []
    else:
        des_usd, usos_usd, usos, sin_precio = CERO, CERO, 0, 0
        desmontes = [DesmonteDelLote(*f) for f in conn.execute(
            """select id, fecha, ha, costo_usd from desmonte
                where establecimiento_id = app.establecimiento_id() and anulada_en is null
                  and fecha between %s and %s and lote_id = any(%s::uuid[]) order by fecha, creado_en""",
            (desde, hasta, lotes)).fetchall()]
    total = labores_usd + des_usd + usos_usd
    iva = iva_de_bases(conn.execute(
        f"{_BASES_IVA} and l.fecha between %s and %s and (%s::uuid[] is null or l.lote_id = any(%s::uuid[])) group by 1",
        (desde, hasta, lotes, lotes)).fetchall() + (_bases_iva_usos(conn, desde, hasta) if lotes is None else [])
    ) if muestra_iva(conn) else None
    return GastoPeriodo(desde, hasta, lotes, servicios, insumos, embolsado, labores_usd, des_usd, total,
                        ha, _por_ha(total, ha), n, incompletas, _ordenar(rubros, ha), pendientes, desmontes, iva,
                        usos_usd, usos, sin_precio)


_DEL_DETALLE = """l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null
    and (%(ciclos)s::uuid[] is null or l.ciclo_id = any(%(ciclos)s::uuid[]))
    and (%(lotes)s::uuid[] is null or l.lote_id = any(%(lotes)s::uuid[]))
    and (%(desde)s::date is null or l.fecha between %(desde)s and %(hasta)s)"""


def _detalle(conn: psycopg.Connection, **filtros) -> DetalleGasto:
    _controlar(conn)
    servicios = conn.execute(
        f"""select x.nombre, sum(x.usd) total, sum(x.sin_costo)::int, array_agg(x.n order by x.n desc)
              from (select case when l.resiembra then 'Resiembra' else t.nombre end nombre, l.lote_id, count(*)::int n,
                           coalesce(sum(l.costo_servicio_usd), 0) usd,
                           count(*) filter (where l.costo_servicio_usd is null) sin_costo
                      from labor l join tipo_labor t on t.id = l.tipo_labor_id
                     where {_DEL_DETALLE} group by 1, l.lote_id) x
             group by x.nombre order by total desc, x.nombre""", filtros).fetchall()
    insumos = conn.execute(
        f"""select p.id, app.nombre_visible(p.nombre, p.concentracion_pct) nombre, p.unidad, sum(i.cantidad_producto),
                   coalesce(sum(i.costo_usd), 0) total, count(*) filter (where i.costo_usd is null)
              from labor_insumo i join labor l on l.id = i.labor_id join producto p on p.id = i.producto_id
             where {_DEL_DETALLE} group by p.id, p.nombre, p.concentracion_pct, p.unidad
             order by total desc, nombre""", filtros).fetchall()
    return DetalleGasto([ServicioLabor(*f) for f in servicios], [InsumoUsado(*f) for f in insumos])


def detalle_ciclos(conn: psycopg.Connection, ciclo_ids: list[UUID]) -> DetalleGasto:
    """El servicio de cada labor y los insumos de esos ciclos: suman lo mismo que servicios_usd e insumos_usd."""
    return _detalle(conn, ciclos=list(ciclo_ids), lotes=None, desde=None, hasta=None)


def detalle_periodo(conn: psycopg.Connection, desde: date, hasta: date, lote_ids: list[UUID] | None) -> DetalleGasto:
    """Como detalle_ciclos, por la fecha de cada labor (lo mismo que suma gasto_periodo)."""
    return _detalle(conn, ciclos=None, lotes=None if lote_ids is None else list(lote_ids), desde=desde, hasta=hasta)


def cultivos_de_la_campana(conn: psycopg.Connection, campana_anio: int) -> list[tuple[UUID, str]]:
    """Los granos que tienen ciclos en ese año agrícola (para pedir de cuál, sin sumarlos)."""
    return [(f[0], f[1]) for f in conn.execute(
        """select distinct cu.id, cu.nombre from ciclo c join cultivo cu on cu.id = c.cultivo_id
            where c.establecimiento_id = app.establecimiento_id() and c.campana_anio = %s
            order by cu.nombre""", (campana_anio,)).fetchall()]


def campana_actual(hoy: date) -> int:
    """El año agrícola va de mayo a abril (RF-39): en diciembre de 2026 es la 2026/27; en marzo de 2027, también."""
    return hoy.year if hoy.month >= 5 else hoy.year - 1
