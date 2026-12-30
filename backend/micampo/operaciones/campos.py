"""Campos y lotes (RF-01, RN-12): crear, editar, listar y borrar si no están en uso (RN-07).

Los crea, cambia y borra solo el dueño; el encargado los ve (decisión del 4/12/2026, lo controla la base).
Las ha totales las suma la base. Corregir las ha limpias de un lote las corrige también en su ciclo abierto o en
preparación, y se rechaza si ese ciclo tiene labores con más ha; los ciclos cerrados conservan las suyas y las labores
no cambian (RN-12, RN-34, decisión del 4/12/2026; lo hace la base).
Cada campo puede tener una o dos zonas de lluvia, y cada lote las propias (RF-35, pedido del 29/12/2026): las del lote le
ganan a las del campo, y sin ninguna vale el promedio de todas. Los mm los calcula micampo/operaciones/lluvias.py.
Cada campo puede tener su ubicación (un punto, 29/12/2026): con ella se pide el pronóstico (operaciones/ventana.py).
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones.comun import errores_de_la_base, numero, texto
from micampo.operaciones.puntos_lluvia import Zona, validar_zonas, zonas_por_id

HA_MAXIMO = Decimal("9999999999.99")
_NO_EXISTE_CAMPO = "El campo no existe."
_NO_EXISTE_LOTE = "El lote no existe."
_LATITUDES, _LONGITUDES = (Decimal(-56), Decimal(-21)), (Decimal(-74), Decimal(-53))      # Argentina
_LOTE_REPETIDO = "Ya hay un lote con ese nombre en este campo."


def normalizar_ha(valor, campo: str, nombre: str) -> Decimal:
    """Hectáreas de un lote: cero o más, con dos decimales (lo que guarda la base). `nombre` solo se usa si
    faltan ("Faltan las ha limpias."); los demás mensajes dicen "las ha", como el contrato."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErrorValidacion(f"Faltan {nombre}.", campo)
    return numero(valor, campo, "las ha", cero=True, maximo=HA_MAXIMO).quantize(Decimal("0.01"), ROUND_HALF_UP)


@dataclass(frozen=True)
class CicloActual:
    id: UUID
    nombre: str
    estado: str
    cultivo_id: UUID | None
    cultivo: str | None
    fecha_inicio: date
    ha_limpias: Decimal


@dataclass(frozen=True)
class Lote:
    id: UUID
    campo_id: UUID
    campo: str
    nombre: str
    ha_limpias: Decimal
    ha_monte: Decimal
    ha_totales: Decimal
    ciclo: CicloActual | None
    zonas: tuple[Zona, ...] = ()                 # las que valen: las propias o, si no tiene, las del campo
    zonas_propias: bool = False


@dataclass(frozen=True)
class Ubicacion:
    latitud: Decimal
    longitud: Decimal


@dataclass(frozen=True)
class Campo:
    id: UUID
    nombre: str
    archivado: bool
    lotes: list[Lote]
    zonas: tuple[Zona, ...] = ()                 # vacía: el promedio de todas
    ubicacion: Ubicacion | None = None


def crear_campo(conn: psycopg.Connection, nombre: str) -> UUID:
    nombre = texto(nombre, "nombre", "el nombre")
    with errores_de_la_base(duplicado="Ya hay un campo con ese nombre."):
        return conn.execute(
            "insert into campo (establecimiento_id, nombre) values (app.establecimiento_id(), %s) returning id",
            (nombre,)).fetchone()[0]


def renombrar_campo(conn: psycopg.Connection, campo_id: UUID, nombre: str) -> None:
    nombre = texto(nombre, "nombre", "el nombre")
    with errores_de_la_base(duplicado="Ya hay un campo con ese nombre."):
        fila = conn.execute("update campo set nombre = %s where id = %s returning id", (nombre, campo_id)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_CAMPO)


def preparar_ubicacion(latitud, longitud) -> Ubicacion:
    """Un punto en la Argentina, en grados decimales. Frena un signo olvidado o los números al revés."""
    lat, lon = (numero(v, "ubicacion", nombre, positivo=False)
                for v, nombre in ((latitud, "la latitud"), (longitud, "la longitud")))
    if not (_LATITUDES[0] <= lat <= _LATITUDES[1] and _LONGITUDES[0] <= lon <= _LONGITUDES[1]):
        raise ErrorValidacion("Ese punto no está en la Argentina. Fijate los números y los signos menos.", "ubicacion")
    return Ubicacion(*(v.quantize(Decimal("0.00001"), ROUND_HALF_UP) for v in (lat, lon)))


def ubicar_campo(conn: psycopg.Connection, campo_id: UUID, ubicacion: Ubicacion | None) -> None:
    """Pone o saca (None) la ubicación del campo. Solo el dueño."""
    lat, lon = (ubicacion.latitud, ubicacion.longitud) if ubicacion else (None, None)
    with errores_de_la_base():
        fila = conn.execute("update campo set latitud = %s, longitud = %s where id = %s returning id",
                            (lat, lon, campo_id)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_CAMPO)


def borrar_campo(conn: psycopg.Connection, campo_id: UUID) -> None:
    """Solo un campo sin lotes ni alquiler cargado (RN-07)."""
    with errores_de_la_base(en_uso="Este campo tiene lotes o alquiler cargado: no se puede borrar, pero lo podés archivar."):
        fila = conn.execute("delete from campo where id = %s returning id", (campo_id,)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_CAMPO)


def crear_lote(conn: psycopg.Connection, campo_id: UUID, nombre: str, ha_limpias, ha_monte=None) -> UUID:
    datos = (texto(nombre, "nombre", "el nombre"), normalizar_ha(ha_limpias, "ha_limpias", "las ha limpias"),
             normalizar_ha(0 if ha_monte is None else ha_monte, "ha_monte", "las ha de monte"))
    with errores_de_la_base(duplicado=_LOTE_REPETIDO, no_existe=_NO_EXISTE_CAMPO):
        return conn.execute(
            "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias, ha_monte) "
            "values (app.establecimiento_id(), %s, %s, %s, %s) returning id", (campo_id, *datos)).fetchone()[0]


def editar_lote(conn: psycopg.Connection, lote_id: UUID, nombre: str | None = None, ha_limpias=None,
                ha_monte=None, zonas: list[UUID] | None = None) -> None:
    """Cambia lo que se manda (None = no cambia). Ver arriba qué pasa con las ha limpias y el ciclo abierto. `zonas`: una o
    dos zonas de lluvia propias; vacía, las del campo."""
    cambios: dict[str, object] = {}
    if nombre is not None:
        cambios["nombre"] = texto(nombre, "nombre", "el nombre")
    if ha_limpias is not None:
        cambios["ha_limpias"] = normalizar_ha(ha_limpias, "ha_limpias", "las ha limpias")
    if ha_monte is not None:
        cambios["ha_monte"] = normalizar_ha(ha_monte, "ha_monte", "las ha de monte")
    if zonas is not None:
        actuales = {z.id for z in obtener_lote(conn, lote_id).zonas}
        cambios["punto_lluvia_id"], cambios["punto_lluvia_2_id"] = validar_zonas(conn, zonas, actuales)
    if not cambios:
        obtener_lote(conn, lote_id)              # nada que cambiar: igual avisa si no existe
        return
    asignar = ", ".join(f"{c} = %s" for c in cambios)       # columnas fijas, no vienen del pedido
    with errores_de_la_base(duplicado=_LOTE_REPETIDO, campo="ha_limpias"):
        fila = conn.execute(f"update lote set {asignar} where id = %s returning id",
                            (*cambios.values(), lote_id)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_LOTE)


def borrar_lote(conn: psycopg.Connection, lote_id: UUID) -> None:
    """Solo un lote sin ciclos, labores ni otras cargas (RN-07)."""
    with errores_de_la_base(en_uso="Este lote ya tiene cargas: no se puede borrar."):
        fila = conn.execute("delete from lote where id = %s returning id", (lote_id,)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_LOTE)


_LOTES = """
    select l.id, l.campo_id, ca.nombre, l.nombre, l.ha_limpias, l.ha_monte, l.ha_totales,
           c.id, app.nombre_ciclo(c.id), c.estado, c.cultivo_id, cu.nombre, c.fecha_inicio, c.ha_limpias,
           l.punto_lluvia_id, l.punto_lluvia_2_id, ca.punto_lluvia_id, ca.punto_lluvia_2_id
    from lote l
    join campo ca on ca.id = l.campo_id
    left join ciclo c on c.lote_id = l.id and c.estado <> 'cerrado'
    left join cultivo cu on cu.id = c.cultivo_id
    where l.establecimiento_id = app.establecimiento_id()"""


def _lote(f, zonas: dict[UUID, Zona]) -> Lote:
    propias, del_campo = ([zonas[z] for z in par if z is not None] for par in (f[14:16], f[16:18]))
    return Lote(*f[:7], CicloActual(*f[7:14]) if f[7] is not None else None, tuple(propias or del_campo), bool(propias))


def listar_campos(conn: psycopg.Connection, archivados: bool = False) -> list[Campo]:
    """Campos con sus lotes, por nombre, y el ciclo abierto o en preparación de cada lote. Los archivados, solo si
    se piden."""
    zonas = zonas_por_id(conn)
    campos = conn.execute("select id, nombre, archivado, latitud, longitud, punto_lluvia_id, punto_lluvia_2_id "
                          "from campo where establecimiento_id = app.establecimiento_id() "
                          "and (%s or not archivado) order by lower(nombre), id", (archivados,)).fetchall()
    lotes = [_lote(f, zonas) for f in conn.execute(_LOTES + " order by lower(l.nombre), l.id").fetchall()]
    return [Campo(cid, nombre, arch, [l for l in lotes if l.campo_id == cid],
                  tuple(zonas[z] for z in suyas if z is not None), Ubicacion(lat, lon) if lat is not None else None)
            for cid, nombre, arch, lat, lon, *suyas in campos]


def archivar_campo(conn: psycopg.Connection, campo_id: UUID, archivado: bool = True) -> None:
    """Saca de las listas (o vuelve a poner) un campo que ya no se trabaja; sus cargas quedan intactas (RN-07,
    RN-09; decisión del 4/12/2026). Solo el dueño, y no con un ciclo abierto en sus lotes (lo controla la base)."""
    with errores_de_la_base():
        fila = conn.execute("update campo set archivado = %s where id = %s returning id",
                            (archivado, campo_id)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_CAMPO)


def obtener_campo(conn: psycopg.Connection, campo_id: UUID) -> Campo:
    campo = next((c for c in listar_campos(conn, archivados=True) if c.id == campo_id), None)
    if campo is None:
        raise NoExiste(_NO_EXISTE_CAMPO)
    return campo


def obtener_lote(conn: psycopg.Connection, lote_id: UUID) -> Lote:
    fila = conn.execute(_LOTES + " and l.id = %s", (lote_id,)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE_LOTE)
    return _lote(fila, zonas_por_id(conn))
