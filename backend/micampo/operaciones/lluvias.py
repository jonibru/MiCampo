"""Lluvias por establecimiento: fecha, mm y, si se dice, el punto donde se midió; solo como registro (RF-35).

Una lluvia se carga general o por puntos (pedido del 23/12/2026). La general cuenta en todos los puntos. Por puntos, los
mm del día son el promedio de todos los puntos en uso, y el que quedó sin cargar cuenta como 0. Lo de un mismo día se
suma: mm del día = general + (suma de los puntos / cantidad de puntos).
En cada día cuentan los puntos que estaban en uso en su última carga por puntos, más los que tengan dato: así, agregar o
archivar un punto no cambia los días ya cargados. El total de un período es la suma de los días, redondeados a un
decimal, y coincide con el calendario.

La lluvia de un lote (pedido del 29/12/2026) es la de sus zonas: general + promedio de sus zonas, y la que quedó sin
cargar cuenta como 0. Un día en que ninguna de sus zonas contaba (todavía no existían o ya estaban archivadas) vale el
promedio de todas, igual que en un lote sin zona.
"""
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.puntos_lluvia import Punto, listar_puntos, obtener_punto

MM_MAXIMO = Decimal("1000")


def normalizar_mm(valor) -> Decimal:
    """Los mm se guardan con un decimal; se redondea acá para mostrar en la confirmación lo mismo que se guarda."""
    try:
        crudo = Decimal(str(valor).replace(",", "."))
        if not crudo.is_finite():
            raise ErrorValidacion("Los mm tienen que ser un número.", "mm")
        if crudo < 0:                           # antes de redondear: -0,04 es negativo, no 0
            raise ErrorValidacion("Los mm no pueden ser negativos.", "mm")
        mm = crudo.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ErrorValidacion("Los mm tienen que ser un número.", "mm") from None
    return mm.copy_abs()                        # "-0" se muestra y se guarda como 0.0


def validar_lluvia(fecha: date, mm, hoy: date) -> Decimal:
    """Reglas fijas de una lluvia. Devuelve los mm normalizados."""
    mm = normalizar_mm(mm)
    if mm < 0:
        raise ErrorValidacion("Los mm no pueden ser negativos.", "mm")
    if mm > MM_MAXIMO:
        raise ErrorValidacion(f"No puede haber más de {MM_MAXIMO:.0f} mm en una lluvia.", "mm")
    if fecha > hoy:
        raise ErrorValidacion("La fecha de la lluvia no puede ser futura.", "fecha")
    return mm


def _punto_en_uso(conn: psycopg.Connection, punto_id: UUID) -> Punto:
    try:
        punto = obtener_punto(conn, punto_id)
    except NoExiste as e:
        raise ErrorValidacion(str(e), "punto_id") from None
    if punto.archivado:
        raise ErrorValidacion(f"El punto {punto.nombre} está archivado.", "punto_id")
    return punto


def cargar_lluvia(conn: psycopg.Connection, fecha: date, mm, hoy: date, punto_id: UUID | None = None) -> UUID:
    """Carga una lluvia. Quién, desde dónde y desde qué mensaje los pone la base con el contexto."""
    mm = validar_lluvia(fecha, mm, hoy)
    if punto_id is not None:
        _punto_en_uso(conn, punto_id)
    return conn.execute(
        "insert into lluvia (establecimiento_id, fecha, mm, punto_id) "
        "values (app.establecimiento_id(), %s, %s, %s) returning id",
        (fecha, mm, punto_id),
    ).fetchone()[0]


def validar_mediciones(conn: psycopg.Connection, fecha: date, mediciones: list[tuple[UUID | None, object]],
                       hoy: date) -> list[tuple[Punto | None, Decimal]]:
    """Las mediciones de un día en varios puntos (el formulario del panel). Cada error dice de cuál es."""
    if not mediciones:
        raise ErrorValidacion("Escribí los mm de al menos un punto.", "mediciones")
    if len({p for p, _ in mediciones}) < len(mediciones):
        raise ErrorValidacion("Hay un punto repetido.", "mediciones")
    revisadas = []
    for n, (punto_id, mm) in enumerate(mediciones):
        try:
            revisadas.append((_punto_en_uso(conn, punto_id) if punto_id else None, validar_lluvia(fecha, mm, hoy)))
        except ErrorValidacion as e:
            raise ErrorValidacion(str(e), e.campo if e.campo == "fecha" else f"mediciones.{n}.{e.campo}") from None
    return revisadas


def cargar_mediciones(conn: psycopg.Connection, fecha: date, mediciones: list[tuple[UUID | None, object]],
                      hoy: date) -> list[UUID]:
    """Una lluvia por punto, todas en la misma transacción (RNF-01)."""
    return [cargar_lluvia(conn, fecha, mm, hoy, punto.id if punto else None)
            for punto, mm in validar_mediciones(conn, fecha, mediciones, hoy)]


# Los puntos que cuentan cada día con lluvia (`m`), con la general de ese día y lo propio. Parámetros: desde y hasta.
_MEDIDOS = """
  with l as (
    select fecha, punto_id, mm, creado_en from lluvia
    where establecimiento_id = app.establecimiento_id() and fecha between %s and %s and anulada_en is null
  ), d as (
    select fecha, coalesce(sum(mm) filter (where punto_id is null), 0) as general,
      max(creado_en) filter (where punto_id is not null) as cargada
    from l group by fecha
  ), propios as (
    select fecha, punto_id, sum(mm) as mm from l where punto_id is not null group by fecha, punto_id
  ), m as (
    select d.fecha, d.general, p.id as punto_id, p.nombre, x.mm as propio
    from d join punto_lluvia p on p.establecimiento_id = app.establecimiento_id()
    left join propios x on x.fecha = d.fecha and x.punto_id = p.id
    where x.punto_id is not null
      or (p.creado_en <= d.cargada and (p.archivado_en is null or p.archivado_en > d.cargada))
  )"""


@dataclass(frozen=True)
class DiaLluvia:
    """Lo cargado un día. Las claves de los puntos son su id (como texto) o, si todavía no se creó, otra cualquiera."""
    general: Decimal | None = None                            # None: no hay lluvia general
    propios: dict[str, Decimal] = field(default_factory=dict)  # lo cargado en cada punto
    contados: dict[str, str] = field(default_factory=dict)     # los puntos que cuentan ese día, con su nombre
    en_uso: dict[str, str] = field(default_factory=dict)       # los que contarían con una carga más por puntos

    @property
    def mm(self) -> Decimal:
        media = sum(self.propios.values(), Decimal("0")) / len(self.contados) if self.contados else Decimal("0")
        return ((self.general or Decimal("0")) + media).quantize(Decimal("0.1"), ROUND_HALF_UP)

    @property
    def sin_dato(self) -> list[str]:
        return [nombre for clave, nombre in self.contados.items() if clave not in self.propios]

    def con(self, nuevas: Iterable[tuple[str | None, str | None, Decimal]]) -> "DiaLluvia":
        """Cómo quedaría el día al sumar esas lluvias: (clave del punto o None si es general, nombre, mm)."""
        general, propios, contados = self.general, dict(self.propios), dict(self.contados)
        for clave, nombre, mm in nuevas:
            if clave is None:
                general = (general or Decimal("0")) + mm
            else:
                propios[clave] = propios.get(clave, Decimal("0")) + mm
                contados = {**contados, **self.en_uso, clave: nombre}
        return DiaLluvia(general, propios, contados, self.en_uso)


def dia_de_lluvia(conn: psycopg.Connection, fecha: date) -> DiaLluvia:
    general = conn.execute("select sum(mm) from lluvia where establecimiento_id = app.establecimiento_id() "
                           "and fecha = %s and punto_id is null and anulada_en is null", (fecha,)).fetchone()[0]
    medidos = conn.execute(f"{_MEDIDOS} select punto_id, nombre, propio from m order by lower(nombre)",
                           (fecha, fecha)).fetchall()
    return DiaLluvia(general, {str(p): mm for p, _, mm in medidos if mm is not None}, {str(p): n for p, n, _ in medidos},
                     {str(p.id): p.nombre for p in listar_puntos(conn)})


def por_punto(conn: psycopg.Connection, desde: date, hasta: date) -> list[tuple[UUID, str, Decimal]]:
    """(id, nombre, mm) de cada punto que cuenta en el período: lo suyo más lo general."""
    return conn.execute(
        f"{_MEDIDOS} select punto_id, nombre, coalesce(sum(propio), 0) + (select sum(general) from d) from m "
        "group by punto_id, nombre order by lower(nombre)", (desde, hasta)).fetchall()


@dataclass(frozen=True)
class DiaDeZonas:
    fecha: date
    mm: Decimal
    zonas: tuple[str, ...]                                   # las que se usaron; vacía, el promedio de todas o la general
    puntos: int                                              # cuántos puntos se promediaron; 0, solo la general
    sin_medir: tuple[str, ...]                               # las del lote sin dato ese día, que cuentan como 0


Zonas = frozenset[UUID]                                      # las de un lote; vacía, sin zona


def _dias_con_puntos(conn: psycopg.Connection, desde: date, hasta: date) -> dict[date, tuple[Decimal, dict]]:
    """De cada día con lluvia: la general y, de cada punto que cuenta, su nombre y lo suyo (None si no se cargó)."""
    dias: dict[date, tuple[Decimal, dict]] = {}
    for fecha, general, punto, nombre, propio in conn.execute(
            f"{_MEDIDOS} select d.fecha, d.general, m.punto_id, m.nombre, m.propio from d left join m on m.fecha = d.fecha "
            "order by d.fecha, lower(m.nombre)", (desde, hasta)).fetchall():
        puntos = dias.setdefault(fecha, (general, {}))[1]
        if punto is not None:
            puntos[punto] = (nombre, propio)
    return dias


def lluvia_de_zonas(conn: psycopg.Connection, desde: date, hasta: date,
                    grupos: Iterable[Zonas]) -> dict[Zonas, list[DiaDeZonas]]:
    """Los mm de cada día para cada grupo de zonas (las de un lote), del día más viejo al más nuevo."""
    dias = _dias_con_puntos(conn, desde, hasta)

    def dia(fecha: date, general: Decimal, puntos: dict, zonas: Zonas) -> DiaDeZonas:
        suyas = {p: x for p, x in puntos.items() if p in zonas}
        usados = list((suyas or puntos).values())
        media = sum((mm or Decimal("0") for _, mm in usados), Decimal("0")) / max(len(usados), 1)
        return DiaDeZonas(fecha, (general + media).quantize(Decimal("0.1"), ROUND_HALF_UP),
                          tuple(n for n, _ in suyas.values()), len(usados),
                          tuple(n for n, mm in suyas.values() if mm is None))
    return {z: [dia(f, *x, z) for f, x in dias.items()] for z in set(grupos)}


def lluvias_que_cuentan(conn: psycopg.Connection, desde: date, hasta: date, grupos: Iterable[Zonas]) -> set[UUID] | None:
    """Los ids de las lluvias (también las anuladas) que cuentan para alguno de esos grupos de zonas: la general, la de sus
    zonas y, los días en que ninguna contaba, las de todas. None: cuentan todas."""
    grupos = set(grupos)
    if not all(grupos):
        return None
    dias = _dias_con_puntos(conn, desde, hasta)

    def cuenta(fecha: date, punto: UUID | None, zonas: Zonas) -> bool:
        return punto is None or punto in zonas or fecha in dias and not zonas & dias[fecha][1].keys()
    return {i for i, fecha, punto in conn.execute(
        "select id, fecha, punto_id from lluvia where establecimiento_id = app.establecimiento_id() "
        "and fecha between %s and %s", (desde, hasta)).fetchall() if any(cuenta(fecha, punto, z) for z in grupos)}


def mm_cargados_el(conn: psycopg.Connection, fecha: date) -> Decimal | None:
    """Los mm de ese día (sin anuladas). None si no hay nada."""
    dias = resumen_lluvia(conn, fecha, fecha).dias
    return dias[0][1] if dias else None


def formatear_mm(valor) -> str:
    """Para mostrar: 20 → "20", 12.5 → "12,5"."""
    return f"{Decimal(valor):.1f}".removesuffix(".0").replace(".", ",")


def avisos_lluvia(conn: psycopg.Connection, fecha: date, punto_id: UUID | None = None, *,
                  en_punto: bool = False) -> list[str]:
    """Avisos que no frenan la carga, los mismos en el bot y en el panel: ese día ya hay lluvia cargada. En un punto se
    miran ese punto y la general, que se suma a todos. `en_punto` sin id: un punto que todavía no se creó."""
    dia = dia_de_lluvia(conn, fecha)
    if punto_id is None and not en_punto:
        if dia.general is None and not dia.propios:
            return []
        como = " (promedio de los puntos)" if len(dia.contados) > 1 else ""
        return [f"Ojo: ese día ya hay {formatear_mm(dia.mm)} mm cargados{como}."]
    clave, avisos = str(punto_id), []
    if clave in dia.propios:
        avisos.append(f"Ojo: ese día ya hay {formatear_mm(dia.propios[clave])} mm cargados en {dia.contados[clave]}.")
    if dia.general is not None:
        avisos.append(f"Ojo: ese día ya hay {formatear_mm(dia.general)} mm de lluvia general, que se suman a todos los "
                      "puntos.")
    return avisos


def avisos_mediciones(conn: psycopg.Connection, fecha: date, puntos: list[UUID | None]) -> list[str]:
    """Los avisos de varias mediciones del mismo día, sin repetir."""
    return list(dict.fromkeys(a for p in puntos for a in avisos_lluvia(conn, fecha, p)))


@dataclass(frozen=True)
class ResumenLluvia:
    desde: date
    hasta: date
    total_mm: Decimal
    dias: list[tuple[date, Decimal]]
    puntos: dict[date, int] = field(default_factory=dict)    # cuántos puntos se promedian cada día; 0, solo general
    zonas_por_dia: dict[date, dict[str, str]] = field(default_factory=dict)


def resumen_lluvia(conn: psycopg.Connection, desde: date, hasta: date, punto_id: UUID | None = None, *,
                   incluir_zonas: bool = False) -> ResumenLluvia:
    """Total y detalle por día entre dos fechas (inclusive), sin anuladas: el promedio de los puntos o, con `punto_id`,
    lo de ese punto más lo general (los días en que no se cargó ninguno de los dos no figuran)."""
    if punto_id is None:
        zonas = "jsonb_object_agg(m.punto_id, m.nombre) filter (where m.punto_id is not null)" if incluir_zonas else "null"
        filas = conn.execute(
            f"{_MEDIDOS} select d.fecha, round(d.general + coalesce(sum(m.propio), 0) / greatest(count(m.punto_id), 1), 1), "
            f"count(m.punto_id), {zonas} from d left join m on m.fecha = d.fecha group by d.fecha, d.general order by d.fecha",
            (desde, hasta)).fetchall()
    else:
        filas = conn.execute(
            f"{_MEDIDOS} select fecha, sum(mm), 1, null from l where punto_id is null or punto_id = %s "
            "group by fecha order by fecha", (desde, hasta, punto_id)).fetchall()
    return ResumenLluvia(desde, hasta, sum((mm for _, mm, _, _ in filas), Decimal("0")),
                         [(f, mm) for f, mm, _, _ in filas], {f: n for f, _, n, _ in filas},
                         {f: zonas for f, _, _, zonas in filas if zonas})


@dataclass(frozen=True)
class LluviaCargada:
    id: UUID
    fecha: date
    mm: Decimal
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: datetime
    puede_anular: bool
    punto_id: UUID | None = None
    punto: str | None = None                     # None: general


_CON_ANULADAS = """
    l.id, l.fecha, l.mm, l.origen, l.creado_por,
    case when l.origen = 'administrador' then 'Administrador' else u.nombre end, l.creado_en,
    (app.es_dueno() or l.creado_por = app.usuario_id()), l.punto_id, p.nombre
  from lluvia l left join usuario u on u.id = l.creado_por left join punto_lluvia p on p.id = l.punto_id
  where l.establecimiento_id = app.establecimiento_id()"""

_COLUMNAS = f"{_CON_ANULADAS} and l.anulada_en is null"


def listar_lluvias(conn: psycopg.Connection, desde: date, hasta: date) -> list[LluviaCargada]:
    """Cada lluvia vigente entre dos fechas (inclusive), de la más nueva a la más vieja, con su id para anularla.

    puede_anular sigue la misma regla que app.reglas_carga: el dueño, cualquiera; el encargado, solo las suyas.
    Lo que cargó el administrador figura a nombre de "Administrador" (decisión del 3/12/2026). Otro nombre puede
    faltar si esa persona no es visible para el usuario (RLS).
    """
    filas = conn.execute(
        f"select {_COLUMNAS} and l.fecha between %s and %s order by l.fecha desc, l.creado_en desc", (desde, hasta)
    ).fetchall()
    return [LluviaCargada(*f) for f in filas]


@dataclass(frozen=True)
class MedicionZona:
    punto: Punto
    mm: Decimal | None
    total_mm: Decimal | None
    sin_medir: tuple[date, ...]


def comparar_zonas(lluvias: Iterable[LluviaCargada], puntos: Iterable[Punto]) -> tuple[list[MedicionZona], Decimal | None]:
    """Totales para el panel y el bot. Una zona sin carga propia ni general tiene total None."""
    zonas = [p for p in puntos if not p.archivado]
    propias: dict[UUID, dict[date, Decimal]] = {p.id: {} for p in zonas}
    general = None
    for lluvia in lluvias:
        if lluvia.punto_id is None:
            general = (general or Decimal("0")) + lluvia.mm
        elif lluvia.punto_id in propias:
            dias = propias[lluvia.punto_id]
            dias[lluvia.fecha] = dias.get(lluvia.fecha, Decimal("0")) + lluvia.mm
    fechas = {fecha for dias in propias.values() for fecha in dias}
    resumen = []
    for zona in zonas:
        dias = propias[zona.id]
        mm = sum(dias.values(), Decimal("0")) if dias else None
        total = (mm or Decimal("0")) + (general or Decimal("0")) if mm is not None or general is not None else None
        resumen.append(MedicionZona(zona, mm, total, tuple(sorted(fechas - dias.keys()))))
    return resumen, general


def lluvias_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[LluviaCargada]:
    """Las lluvias con esos ids, también las anuladas, sin un orden. Para el historial (operaciones/historial.py)."""
    return [LluviaCargada(*f) for f in conn.execute(f"select {_CON_ANULADAS} and l.id = any(%s)", (ids,)).fetchall()]


def obtener_lluvia(conn: psycopg.Connection, lluvia_id: UUID) -> LluviaCargada:
    fila = conn.execute(f"select {_COLUMNAS} and l.id = %s", (lluvia_id,)).fetchone()
    if fila is None:
        raise NoExiste("La lluvia no existe o ya está anulada.")
    return LluviaCargada(*fila)


def anular_lluvia(conn: psycopg.Connection, lluvia_id: UUID, motivo: str | None = None) -> None:
    """Anula una lluvia (RN-09): no se borra, queda marcada con quién, cuándo y por qué.

    Un motivo en blanco va nulo, nunca vacío. Si el encargado intenta anular una carga ajena, la base lo frena
    (app.reglas_carga) y acá se avisa con SinPermiso; la transacción queda abortada y quien llama la descarta.
    """
    try:
        fila = conn.execute(
            "update lluvia set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "
            "where id = %s and anulada_en is null returning id",
            (texto_opcional(motivo, "motivo"), lluvia_id),
        ).fetchone()
    except psycopg.errors.InsufficientPrivilege as e:
        if "sus propias cargas" not in (e.diag.message_primary or ""):
            raise
        raise SinPermiso("Solo podés anular las lluvias que cargaste vos.") from None
    if fila is None:
        raise NoExiste("La lluvia no existe o ya está anulada.")
