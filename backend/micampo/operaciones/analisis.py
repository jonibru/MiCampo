"""Comparar lo que dio la cosecha (pedido de Maxi del 29/12/2026): por lote, campo, grano, variedad de semilla, con y sin un
insumo, y propio contra alquilado.

Una fila por ciclo cosechado, con los números de siempre: los kilos y el rinde de granos.py, el margen de resultado_ciclo y el
gasto de gastos.py. Acá solo se juntan.

- El rinde de un grupo son todos los kilos sobre todas las hectáreas, no el promedio de los rindes. La humedad pesa por kilos y
  toma solo lo que la tiene cargada.
- Sin campaña dicha, cada grano va con la última que tiene algo cosechado.
- La variedad es la de la semilla de las siembras del ciclo. Con más de una, el lote va aparte como mezcla: no se sabe cuánto
  rindió cada una.
- Permisos (RB-18): kilos, rinde y humedad los ven todos; el gasto, quien ve costos; el margen y si el campo es propio, quien
  ve todo. Lo que no se puede ver viene en None.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from uuid import UUID

import psycopg

from micampo.operaciones.comun import ve_costos, ve_todo
from micampo.operaciones.gastos import campana_actual, gasto_ciclos
from micampo.operaciones.granos import ResultadoLote, _kg, existencias, resultado_ciclo
from micampo.operaciones.referencias import Alquiler, alquileres

MEDIDAS = ("rinde", "kilos", "humedad", "guardado", "vendido", "margen", "margen_ha", "margen_pct", "gasto", "gasto_ha",
           "costo_tonelada")
DE_MARGEN = ("margen", "margen_ha", "margen_pct", "costo_tonelada")
DE_GASTO = ("gasto", "gasto_ha")
CERO = Decimal(0)


@dataclass(frozen=True)
class Fila:
    lote_id: UUID
    lote: str
    campo_id: UUID
    campo: str
    ciclo_id: UUID
    ciclo: str                                   # "Girasol 2026/27"
    cultivo_id: UUID
    cultivo: str
    anio: int
    ha: Decimal
    cerrado: bool
    resultado: ResultadoLote | None              # None: todavía no se cosechó nada
    humedad: Decimal | None                      # la promedio, por kilos
    kg_con_humedad: Decimal
    variedades: tuple[str, ...]                  # de las semillas de sus siembras, en orden alfabético
    productos: frozenset[UUID]                   # lo que se aplicó o sembró
    gasto_usd: Decimal | None                    # labores, insumos y embolsado cargados
    insumos_usd: Decimal | None                  # de ese gasto, los productos
    incompletas: int                             # cargas a las que les falta el costo
    propio: bool | None                          # None: sin definir o no se puede ver

    @property
    def kg(self) -> Decimal:
        return self.resultado.kg if self.resultado else CERO

    @property
    def queda(self) -> Decimal | None:
        m = self.resultado and self.resultado.margen
        return m and m.queda

    @property
    def cuesta(self) -> Decimal | None:
        """Todo lo que se descuenta de lo que entra: gastos, cosecha, flete y alquiler."""
        m = self.resultado and self.resultado.margen
        return m and m.entra - m.queda


def ultimas(filas: list[Fila]) -> list[Fila]:
    """De cada grano, solo las de la última campaña cosechada."""
    ultima: dict[UUID, int] = {}
    for f in filas:
        ultima[f.cultivo_id] = max(f.anio, ultima.get(f.cultivo_id, f.anio))
    return [f for f in filas if f.anio == ultima[f.cultivo_id]]


def filas(conn: psycopg.Connection, *, con_margen: bool = False, sembrados: bool = False) -> list[Fila]:
    """Todos los ciclos con algo cosechado, por campo y lote. Con `sembrados`, también los que todavía no. El margen se calcula solo
    si se pide: es lo que más tarda."""
    e = existencias(conn)
    cosechados = [i for i, c in e.ciclos.items() if i and c.cosechado]
    if sembrados:
        cosechados += [f[0] for f in conn.execute(
            "select id from ciclo where establecimiento_id = app.establecimiento_id() and cultivo_id is not null "
            "and estado <> 'en_preparacion' and not id = any(%s)", (cosechados,)).fetchall()]
    if not cosechados:
        return []
    humedad = {f[0]: f[1:] for f in conn.execute(
        "select ciclo_id, round(sum(kg * humedad_pct) / sum(kg), 1), sum(kg) from cosecha where ciclo_id = any(%s) "
        "and establecimiento_id = app.establecimiento_id() and anulada_en is null and humedad_pct is not null group by ciclo_id",
        (cosechados,)).fetchall()}
    variedades, productos = defaultdict(set), defaultdict(set)
    for ciclo, producto, variedad in conn.execute(
            "select l.ciclo_id, p.id, case when p.categoria = 'semilla' and t.codigo = 'siembra' then coalesce(p.variedad, p.nombre) end "
            "from labor l join tipo_labor t on t.id = l.tipo_labor_id join labor_insumo i on i.labor_id = l.id "
            "join producto p on p.id = i.producto_id "
            "where l.establecimiento_id = app.establecimiento_id() and l.anulada_en is null and l.ciclo_id = any(%s)",
            (cosechados,)).fetchall():
        productos[ciclo].add(producto)
        if variedad:
            variedades[ciclo].add(variedad)
    gastos = {g.ciclo_id: g for g in gasto_ciclos(conn, cosechados)} if ve_costos(conn) else {}
    modos = {(a.campo_id, a.campana_anio): a.modo for a in alquileres(conn)} if ve_todo(conn) else {}
    salida = []
    for lote_id, lote, campo_id, campo, ciclo_id, ciclo, cultivo_id, cultivo, anio, ha, cerrado in conn.execute(
            "select l.id, l.nombre, ca.id, ca.nombre, c.id, app.nombre_ciclo(c.id), k.id, k.nombre, c.campana_anio, c.ha_limpias, "
            "c.estado = 'cerrado' from ciclo c join lote l on l.id = c.lote_id join campo ca on ca.id = l.campo_id "
            "join cultivo k on k.id = c.cultivo_id where c.establecimiento_id = app.establecimiento_id() and c.id = any(%s) "
            "order by lower(ca.nombre), lower(l.nombre), c.fecha_inicio desc", (cosechados,)).fetchall():
        g, modo = gastos.get(ciclo_id), modos.get((campo_id, anio))
        salida.append(Fila(
            lote_id, lote, campo_id, campo, ciclo_id, ciclo, cultivo_id, cultivo, anio, ha, cerrado,
            resultado_ciclo(conn, ciclo_id, e, con_margen=con_margen), *humedad.get(ciclo_id, (None, CERO)),
            tuple(sorted(variedades[ciclo_id])), frozenset(productos[ciclo_id]), g and g.total_usd, g and g.insumos_usd, g.incompletas if g else 0,
            None if modo is None else modo == "propio"))
    return salida


def medir(filas: list[Fila], medida: str) -> Decimal | None:
    """El valor de un grupo de lotes. None si a ninguno se le puede calcular."""
    r = [f.resultado for f in filas if f.resultado]
    ha, kg = sum((f.ha for f in filas), CERO), sum((f.kg for f in filas), CERO)
    if medida == "kilos":
        return kg
    if medida == "rinde":
        return (kg / ha).quantize(Decimal(1), ROUND_HALF_UP) if ha else None
    if medida == "humedad":
        con = [f for f in filas if f.humedad is not None]
        pesan = sum((f.kg_con_humedad for f in con), CERO)
        return (sum(f.humedad * f.kg_con_humedad for f in con) / pesan).quantize(Decimal("0.1"), ROUND_HALF_UP) if pesan else None
    if medida in ("guardado", "vendido"):
        return sum((getattr(x, medida) for x in r), CERO)
    if medida in DE_GASTO:
        if any(f.gasto_usd is None for f in filas):
            return None
        total = sum((f.gasto_usd for f in filas), CERO)
        return total if medida == "gasto" else total / ha if ha else None
    if any(f.queda is None for f in filas):     # tampoco si falta cosechar
        return None
    queda, cuesta = sum((f.queda for f in filas), CERO), sum((f.cuesta for f in filas), CERO)
    if medida == "margen":
        return queda
    if medida == "margen_ha":
        return queda / ha if ha else None
    if medida == "margen_pct":
        return queda / cuesta * 100 if cuesta else None
    return cuesta / kg * 1000 if kg else None    # costo_tonelada


# El alquiler que se paga con grano ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class AlquilerDelCampo:
    campo_id: UUID
    campo: str
    anio: int
    alquiler: Alquiler | None                    # None: sin definir, o no se puede ver
    cultivo: str                                 # el grano con que se paga
    corresponde: Decimal | None                  # kilos, de lo cosechado hasta ahora; None si no se puede calcular
    entregado: Decimal


def alquileres_en_grano(conn: psycopg.Connection) -> list[AlquilerDelCampo]:
    """De cada campo alquilado, cuántos kilos le tocan al dueño y cuántos ya se le entregaron. En %, sobre lo cosechado; en kilos
    fijos, sobre todas las hectáreas sembradas, una sola vez por lote y campaña aunque haya tenido dos cultivos (decisión del
    dueño del 29/12/2026). Cada entrega va a la última campaña de ese campo que ya estaba sembrada."""
    corresponde: dict[tuple, tuple[Alquiler, Decimal]] = {}
    sembrado: dict[tuple, date] = {}
    pagan: dict[tuple, Decimal] = defaultdict(Decimal)       # en kilos fijos: las ha de cada lote que ya se contaron
    if ve_todo(conn):
        e = existencias(conn)
        vigentes = {(a.campo_id, a.campana_anio): a for a in alquileres(conn) if a.modo != "propio"}
        for ciclo, lote, campo, cultivo, anio, ha, desde in conn.execute(
                "select c.id, l.id, l.campo_id, k.nombre, c.campana_anio, c.ha_limpias, c.fecha_inicio from ciclo c "
                "join lote l on l.id = c.lote_id join cultivo k on k.id = c.cultivo_id "
                "where c.establecimiento_id = app.establecimiento_id() and c.estado <> 'en_preparacion'").fetchall():
            a = vigentes.get((campo, anio))
            if a is None:
                continue
            if a.modo == "alquilado_pct":
                clave = campo, anio, cultivo
                kg = _kg(e.ciclos[ciclo].cosechado * Fraction(a.alquiler) / 100) if ciclo in e.ciclos else CERO
            else:
                clave, contadas = (campo, anio, a.cultivo), pagan[lote, anio]
                pagan[lote, anio] = max(ha, contadas)
                kg = a.alquiler * (pagan[lote, anio] - contadas)
            corresponde[clave] = a, corresponde.get(clave, (a, CERO))[1] + kg
            sembrado[clave] = min(desde, sembrado.get(clave, desde))
    entregado: dict[tuple, Decimal] = defaultdict(Decimal)
    for campo, cultivo, fecha, kg in conn.execute(
            "select m.campo_id, k.nombre, m.fecha, m.kg from movimiento_grano m join cultivo k on k.id = m.cultivo_id "
            "where m.establecimiento_id = app.establecimiento_id() and m.anulada_en is null and m.tipo = 'alquiler' "
            "and m.campo_id is not null").fetchall():
        anios = [c[1] for c, desde in sembrado.items() if (c[0], c[2]) == (campo, cultivo) and desde <= fecha]
        entregado[campo, max(anios, default=campana_actual(fecha)), cultivo] += kg
    nombres = dict(conn.execute("select id, nombre from campo where establecimiento_id = app.establecimiento_id()").fetchall())
    salida = []
    for clave in sorted({*entregado, *corresponde}, key=lambda c: (-c[1], nombres[c[0]].lower(), c[2])):
        a, kg = corresponde.get(clave, (None, None))
        salida.append(AlquilerDelCampo(clave[0], nombres[clave[0]], clave[1], a, clave[2], kg, entregado.get(clave, CERO)))
    return salida


# Cuánto falta cosechar ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Avance:
    ciclo: str
    cultivo_id: UUID
    lotes: int                                   # sembrados
    ha: Decimal
    cosechados: list[Fila]
    faltan: list[tuple[str, str, Decimal]]       # lote, campo y ha de los que no tienen nada cosechado

    @property
    def ha_cosechadas(self) -> Decimal:
        return sum((f.ha for f in self.cosechados), CERO)


def avance(conn: psycopg.Connection, filas: list[Fila], cultivo_id: UUID | None = None) -> list[Avance]:
    """Lo sembrado y lo cosechado de cada grano, en la campaña más nueva que tiene algo cosechado."""
    grupos: dict[tuple, list[Fila]] = defaultdict(list)
    for f in ultimas(filas):
        if cultivo_id in (None, f.cultivo_id):
            grupos[f.cultivo_id, f.anio].append(f)
    salida = []
    for (cultivo, anio), suyas in grupos.items():
        con = {f.ciclo_id for f in suyas}
        todos = conn.execute(
            "select c.id, l.nombre, ca.nombre, c.ha_limpias from ciclo c join lote l on l.id = c.lote_id join campo ca on ca.id = l.campo_id "
            "where c.establecimiento_id = app.establecimiento_id() and c.cultivo_id = %s and c.campana_anio = %s "
            "and c.estado <> 'en_preparacion' order by lower(ca.nombre), lower(l.nombre)", (cultivo, anio)).fetchall()
        salida.append(Avance(suyas[0].ciclo, cultivo, len(todos), sum((t[3] for t in todos), CERO), suyas,
                             [tuple(t[1:]) for t in todos if t[0] not in con]))
    return sorted(salida, key=lambda a: -sum(f.kg for f in a.cosechados))
