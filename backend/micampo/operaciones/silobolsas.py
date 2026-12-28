"""Silobolsas: cada una por separado, con dónde está, qué grano tiene y cuánto (RN-33, RF-43; decisiones D2 y D9 del
23/12/2026).

"Armamos una silobolsa en el lote 5, 120 toneladas de girasol." Los kilos no van en la bolsa: son un movimiento de
granos que entra al bolsón. La base crea las dos cosas juntas (app.cargar_silobolsa) y, al anular la bolsa, anula
también sus kilos (RN-09). La cantidad se dice en toneladas y se guarda en kilos. Las cargan y las ven el dueño y el
encargado: no tienen importes (RB-18).

Armarla descuenta del stock la silobolsa vacía que se usó, si se dice cuál (dueño, 28/12/2026; RF-19): es un uso de una
unidad, con su costo del momento (RN-10), que suma en el gasto del establecimiento y se anula con la silobolsa.
"""
import re
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero, numero_opcional, texto

NOMBRE_MAXIMO = 60
VARIEDAD_MAXIMA = 120
# Una silobolsa lleva unas 200 o 300 t: con más de 500, lo más probable es que hayan dicho kilos.
TONELADAS_MAXIMO = Decimal(500)
PARECEN_KILOS = "parecen_kilos"
_NO_EXISTE = "La silobolsa no existe o ya está anulada."
_REPETIDA = "Ya hay una silobolsa con ese nombre."


@dataclass(frozen=True)
class DatosSilobolsa:
    fecha: date
    nombre: str
    lote_id: UUID | None             # None: en la casa
    cultivo_id: UUID
    kg: Decimal
    variedad: str | None
    humedad_pct: Decimal | None
    lote_origen_id: UUID | None      # D9: de qué lote salió, si se sabe y es uno solo
    vacia_id: UUID | None = None     # el producto que se descuenta del stock; None: no se descuenta nada


def preparar_silobolsa(*, hoy: date, fecha: date | None, nombre: str | None, cultivo_id: UUID | None, toneladas,
                       lote_id: UUID | None = None, variedad: str | None = None, humedad=None,
                       lote_origen_id: UUID | None = None, vacia_id: UUID | None = None) -> DatosSilobolsa:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md)."""
    fecha_pasada(fecha, hoy, "de la silobolsa")
    nombre = texto(nombre, "nombre", "el nombre")
    if len(nombre) > NOMBRE_MAXIMO:
        raise ErrorValidacion(f"El nombre no puede tener más de {NOMBRE_MAXIMO} letras.", "nombre")
    if cultivo_id is None:
        raise ErrorValidacion("Elegí el grano.", "cultivo_id")
    variedad = texto_opcional(variedad, "variedad")
    if variedad is not None and len(variedad) > VARIEDAD_MAXIMA:
        raise ErrorValidacion(f"La variedad no puede tener más de {VARIEDAD_MAXIMA} letras.", "variedad")
    t = numero(toneladas, "toneladas", "la cantidad")
    if t > TONELADAS_MAXIMO:
        raise ErrorValidacion("Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?", "toneladas",
                              codigo=PARECEN_KILOS)
    kg = (t * 1000).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if kg <= 0:                                  # la base guarda los kilos con 2 decimales
        raise ErrorValidacion("La cantidad tiene que ser más que cero.", "toneladas")
    return DatosSilobolsa(fecha, nombre, lote_id, cultivo_id, kg, variedad, preparar_humedad(humedad), lote_origen_id,
                          vacia_id)


def preparar_humedad(humedad) -> Decimal | None:
    """El porcentaje de humedad de un grano, con un decimal."""
    h = numero_opcional(humedad, "humedad", "la humedad", cero=True)
    if h is not None:
        if h < 100:
            h = h.quantize(Decimal("0.1"), ROUND_HALF_UP)
        if h >= 100:
            raise ErrorValidacion("La humedad tiene que ser menos de 100 %.", "humedad")
    return h


def cargar_silobolsa(conn: psycopg.Connection, datos: DatosSilobolsa) -> UUID:
    """Carga la silobolsa con sus kilos. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    for lote, campo in ((datos.lote_id, "lote_id"), (datos.lote_origen_id, "lote_origen_id")):
        if lote is not None and conn.execute(
                "select 1 from lote where establecimiento_id = app.establecimiento_id() and id = %s",
                (lote,)).fetchone() is None:
            raise NoExiste("El lote no existe.", campo)
    if datos.vacia_id is not None and conn.execute(
            "select 1 from producto where establecimiento_id = app.establecimiento_id() and id = %s "
            "and categoria = 'silobolsa'", (datos.vacia_id,)).fetchone() is None:
        raise NoExiste("Esa silobolsa vacía no existe.", "vacia_id")
    with errores_de_la_base(duplicado=_REPETIDA, no_existe="El cultivo no existe.", campo="cultivo_id"):
        return conn.execute("select app.cargar_silobolsa(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            (datos.nombre, datos.lote_id, datos.cultivo_id, datos.fecha, datos.kg, datos.variedad,
                             datos.humedad_pct, datos.lote_origen_id, datos.vacia_id)).fetchone()[0]


@dataclass(frozen=True)
class SilobolsaVacia:
    """Un producto de la categoría silobolsa: de las que se compran y se descuentan al armar una."""
    id: UUID
    nombre: str
    stock: Decimal
    precio_usd: Decimal | None


def silobolsas_vacias(conn: psycopg.Connection) -> list[SilobolsaVacia]:
    """Las clases de silobolsa vacía del establecimiento, con su stock (puede ser cero o negativo, RN-32)."""
    return [SilobolsaVacia(*f) for f in conn.execute(
        "select p.id, app.nombre_visible(p.nombre, p.concentracion_pct), coalesce(s.stock, 0), "
        "case when app.visibilidad() in ('costos', 'todo') then p.precio_promedio_usd end from producto p "
        "left join stock_producto s on s.producto_id = p.id "
        "where p.establecimiento_id = app.establecimiento_id() and p.categoria = 'silobolsa' and p.activo "
        "order by lower(p.nombre), p.id").fetchall()]


@dataclass(frozen=True)
class SilobolsaCargada:
    id: UUID
    nombre: str
    fecha: date
    lote_id: UUID | None             # None: en la casa
    lote: str | None
    campo: str | None
    cultivo_id: UUID
    cultivo: str
    variedad: str | None
    humedad_pct: Decimal | None
    kg: Decimal                      # lo que tiene hoy
    lote_origen_id: UUID | None
    lote_origen: str | None
    campo_origen: str | None
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool
    vacia_id: UUID | None            # la vacía que se descontó del stock al armarla
    vacia: str | None
    kg_al_armarla: Decimal | None = None     # None: se armó con una cosecha, que tiene sus propias cargas (operaciones/granos.py)


# Lo que tiene hoy: lo que entró menos lo que salió, y nada si se avisó que quedó vacía. De una anulada, lo que se le puso.
_CON_ANULADAS = """
    s.id, s.nombre, s.fecha, s.lote_id, l.nombre, ca.nombre, s.cultivo_id, cu.nombre, s.variedad, s.humedad_pct,
    case when s.anulada_en is not null then coalesce(m.kg, 0) when h.vaciada then 0 else h.kg end,
    s.lote_origen_id, lo.nombre, co.nombre, s.origen, s.creado_por,
    case when s.origen = 'administrador' then 'Administrador' else u.nombre end, s.creado_en,
    (app.es_dueno() or s.creado_por = app.usuario_id()), p.id, app.nombre_visible(p.nombre, p.concentracion_pct), m.kg
  from silobolsa s
  left join lateral (
    select x.id, x.kg from movimiento_grano x where x.establecimiento_id = s.establecimiento_id and x.silobolsa_id = s.id
       and x.tipo = 'silobolsa' and (x.anulada_en is null or s.anulada_en is not null) order by x.orden desc limit 1) m on true
  cross join lateral (
    select coalesce(sum(case when x.desde is null then x.kg else -x.kg end), 0) kg,
           coalesce(bool_or(x.tipo = 'vaciado'), false) vaciada
      from movimiento_grano x where x.establecimiento_id = s.establecimiento_id and x.silobolsa_id = s.id
       and x.anulada_en is null) h
  join cultivo cu on cu.id = s.cultivo_id
  left join lote l on l.id = s.lote_id
  left join campo ca on ca.id = l.campo_id
  left join lote lo on lo.id = s.lote_origen_id
  left join campo co on co.id = lo.campo_id
  left join usuario u on u.id = s.creado_por
  left join movimiento_stock ms on ms.establecimiento_id = s.establecimiento_id and ms.silobolsa_id = s.id
  left join producto p on p.id = ms.producto_id
  where s.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and s.anulada_en is null"


_ORDEN = "order by s.fecha desc, s.creado_en desc, s.id"


def listar_silobolsas(conn: psycopg.Connection, cultivo_id: UUID | None = None) -> list[SilobolsaCargada]:
    """Las silobolsas con grano, de la más nueva a la más vieja. Con cultivo_id, solo las de ese grano. Las que ya se
    vaciaron no van; una que quedó en negativo, sí (RN-32)."""
    filas = conn.execute(f"select {_COLUMNAS} and not h.vaciada and h.kg <> 0 "
                         f"and (%s::uuid is null or s.cultivo_id = %s) {_ORDEN}", (cultivo_id, cultivo_id)).fetchall()
    return [SilobolsaCargada(*f) for f in filas]


def _como_se_armo(fila) -> SilobolsaCargada:
    s = SilobolsaCargada(*fila)
    return s if s.kg_al_armarla is None else replace(s, kg=s.kg_al_armarla)


def silobolsas_armadas(conn: psycopg.Connection) -> list[SilobolsaCargada]:
    """Las vigentes que se armaron sin una cosecha, con los kilos que se les puso, aunque ya se hayan vaciado."""
    return [_como_se_armo(f) for f in conn.execute(f"select {_COLUMNAS} and m.id is not null {_ORDEN}").fetchall()]


def silobolsas_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[SilobolsaCargada]:
    """Las silobolsas con esos ids, también las anuladas, sin un orden y con los kilos que se les puso al armarlas. Para el
    historial (operaciones/historial.py)."""
    return [_como_se_armo(f) for f in conn.execute(f"select {_CON_ANULADAS} and s.id = any(%s)", (ids,)).fetchall()]


def obtener_silobolsa(conn: psycopg.Connection, silobolsa_id: UUID) -> SilobolsaCargada:
    fila = conn.execute(f"select {_COLUMNAS} and s.id = %s", (silobolsa_id,)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE)
    return SilobolsaCargada(*fila)


@dataclass(frozen=True)
class TotalPorGrano:
    cultivo_id: UUID
    cultivo: str
    kg: Decimal
    silobolsas: int


def totales_por_grano(silobolsas: list[SilobolsaCargada]) -> list[TotalPorGrano]:
    """Cuánto hay de cada grano, del que más hay al que menos."""
    grupos: dict[UUID, list[SilobolsaCargada]] = {}
    for s in silobolsas:
        grupos.setdefault(s.cultivo_id, []).append(s)
    totales = [TotalPorGrano(c, g[0].cultivo, sum((s.kg for s in g), start=Decimal(0)), len(g))
               for c, g in grupos.items()]
    return sorted(totales, key=lambda t: (-t.kg, t.cultivo))


def nombre_sugerido(conn: psycopg.Connection, ocupados: tuple[str, ...] = ()) -> str:
    """"Silobolsa N", con el primer número que no use ninguna vigente. `ocupados`: otros nombres que tampoco (las
    demás silobolsas del mismo mensaje, que todavía no se cargaron)."""
    nombres = [f[0] for f in conn.execute(
        "select app.normalizar(n) from (select nombre from silobolsa where establecimiento_id = app.establecimiento_id() "
        "and anulada_en is null union all select unnest(%s::text[])) t (n)", (list(ocupados),)).fetchall()]
    usados = {int(m.group(1)) for n in nombres if (m := re.fullmatch(r"silobolsa (\d{1,9})", n))}
    return f"Silobolsa {next(n for n in range(1, len(usados) + 2) if n not in usados)}"


def con_rotulo(nombre: str) -> str:
    """El nombre para una frase: «Silobolsa 3» tal cual; «Fondo» es «Silobolsa Fondo»."""
    return nombre if re.match(r"silo ?bolsa\b", nombre.strip(), re.IGNORECASE) else f"Silobolsa {nombre}"


def hay_silobolsa(conn: psycopg.Connection, nombre: str) -> bool:
    """Si ya hay una vigente con ese nombre, sin mirar mayúsculas ni acentos."""
    return conn.execute(
        "select exists (select 1 from silobolsa where establecimiento_id = app.establecimiento_id() "
        "and anulada_en is null and app.normalizar(nombre) = app.normalizar(%s))", (nombre,)).fetchone()[0]


def anular_silobolsa(conn: psycopg.Connection, silobolsa_id: UUID, motivo: str | None = None) -> None:
    """Anula la silobolsa, sus kilos y el uso de la vacía, que vuelve al stock (RN-09): no se borra, queda marcada con quién,
    cuándo y por qué, y el nombre queda libre. El encargado, solo las suyas. Si tiene cosechas o salidas, primero van esas."""
    try:
        fila = conn.execute(
            "update silobolsa set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
            "where id = %s and anulada_en is null returning id",
            (texto_opcional(motivo, "motivo"), silobolsa_id),
        ).fetchone()
    except psycopg.errors.InsufficientPrivilege as e:
        if "sus propias cargas" not in (e.diag.message_primary or ""):
            raise
        raise SinPermiso("Solo podés anular las silobolsas que cargaste vos.") from None
    except psycopg.errors.CheckViolation as e:
        raise ErrorValidacion("Esa silobolsa tiene cosechas o salidas cargadas: primero hay que anularlas.",
                              codigo=e.diag.message_hint) from None
    if fila is None:
        raise NoExiste(_NO_EXISTE)
