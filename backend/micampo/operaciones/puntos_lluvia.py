"""Puntos de lluvia: los lugares donde se mide (RF-35, pedido del 22/12/2026).

Los crean el dueño y el encargado; los renombra y archiva solo el dueño (lo controla la base). No se borran: se
archivan, y sus mediciones siguen contando (RN-07, RN-09). Una lluvia sin punto es general: vale para todos.
Cada campo se asocia con una o dos zonas (así se llaman los puntos en pantalla), y un lote puede tener las propias
(pedido del 29/12/2026).
"""
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones.comun import errores_de_la_base, texto
from micampo.operaciones.ubicacion import Ubicacion

LARGO_MAXIMO = 60
_NO_EXISTE = "El punto de lluvia no existe."
_REPETIDO = "Ya hay un punto de lluvia con ese nombre."
# Formas de decir «en general»: no son un punto.
_GENERALES = {"general", "en general", "campo", "establecimiento", "todo", "todos", "todos lados", "todas partes",
              "todo campo", "todo establecimiento", "todo el campo", "todo el establecimiento", "aca", "aqui"}
_DELANTE = re.compile(r"^(?:en |lo de |la de |el de |de |el |la |los |las |lo )+(?=\S)")
PARECIDO = 0.85


@dataclass(frozen=True)
class Punto:
    id: UUID
    nombre: str
    archivado: bool
    ubicacion: Ubicacion | None = None


@dataclass(frozen=True)
class Zona:
    """Un punto de lluvia, como la zona de un campo o de un lote."""
    id: UUID
    nombre: str
    ubicacion: Ubicacion | None = None


MAXIMO_ZONAS = 2


def _plano(nombre: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", sin_acentos.lower()).split())


def clave(nombre: str) -> str:
    """Para comparar nombres dichos: sin acentos, «en», «lo de» ni artículos («en lo de Gustavo» es «gustavo»)."""
    plano = _plano(nombre)
    return _DELANTE.sub("", plano) or plano


def es_general(nombre: str) -> bool:
    return clave(nombre) in _GENERALES or _plano(nombre) in _GENERALES


def sonido(c: str) -> str:
    """Lo que se confunde al transcribir: Ribas/Rivas, Sánchez/Sánches, Hernández/Ernández."""
    for a, b in (("v", "b"), ("z", "s"), ("ce", "se"), ("ci", "si"), ("ll", "y"), ("h", "")):
        c = c.replace(a, b)
    return c


def suena_igual(uno: str, otro: str) -> bool:
    """Si dos nombres se escriben casi igual («Ribas», «Rivas»). Los números tienen que ser los mismos."""
    uno, otro = sonido(clave(uno)), sonido(clave(otro))
    return (re.findall(r"\d+", uno) == re.findall(r"\d+", otro) and min(len(uno), len(otro)) >= 4
            and SequenceMatcher(None, uno, otro).ratio() >= PARECIDO)


def _normalizar(nombre) -> str:
    limpio = " ".join(texto(nombre, "nombre", "el nombre").split())
    if len(limpio) > LARGO_MAXIMO:
        raise ErrorValidacion(f"El nombre no puede tener más de {LARGO_MAXIMO} letras.", "nombre")
    if es_general(limpio):
        raise ErrorValidacion("Ese nombre es para la lluvia general. Elegí otro.", "nombre")
    return limpio


def listar_puntos(conn: psycopg.Connection, archivados: bool = False) -> list[Punto]:
    return [Punto(pid, nombre, arch, Ubicacion.desde_columnas(lat, lon)) for pid, nombre, arch, lat, lon in conn.execute(
        "select id, nombre, archivado, latitud, longitud from punto_lluvia where establecimiento_id = app.establecimiento_id() "
        "and (%s or not archivado) order by lower(nombre), id", (archivados,)).fetchall()]


def obtener_punto(conn: psycopg.Connection, punto_id: UUID) -> Punto:
    punto = next((p for p in listar_puntos(conn, archivados=True) if p.id == punto_id), None)
    if punto is None:
        raise NoExiste(_NO_EXISTE)
    return punto


def crear_punto(conn: psycopg.Connection, nombre, ubicacion: Ubicacion | None = None) -> UUID:
    nombre = _normalizar(nombre)
    lat, lon = (ubicacion.latitud, ubicacion.longitud) if ubicacion else (None, None)
    with errores_de_la_base(duplicado=_REPETIDO):
        return conn.execute("insert into punto_lluvia (establecimiento_id, nombre, latitud, longitud) "
                            "values (app.establecimiento_id(), %s, %s, %s) returning id", (nombre, lat, lon)).fetchone()[0]


def ubicar_punto(conn: psycopg.Connection, punto_id: UUID, ubicacion: Ubicacion | None) -> None:
    lat, lon = (ubicacion.latitud, ubicacion.longitud) if ubicacion else (None, None)
    with errores_de_la_base():
        fila = conn.execute("update punto_lluvia set latitud = %s, longitud = %s where id = %s returning id",
                            (lat, lon, punto_id)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE)


def _cambiar(conn, punto_id: UUID, columna: str, valor) -> None:
    with errores_de_la_base(duplicado=_REPETIDO):            # columna fija, no viene del pedido
        fila = conn.execute(f"update punto_lluvia set {columna} = %s where id = %s returning id",
                            (valor, punto_id)).fetchone()
    if fila is None:
        raise NoExiste(_NO_EXISTE)


def renombrar_punto(conn: psycopg.Connection, punto_id: UUID, nombre) -> None:
    _cambiar(conn, punto_id, "nombre", _normalizar(nombre))


def archivar_punto(conn: psycopg.Connection, punto_id: UUID, archivado: bool = True) -> None:
    _cambiar(conn, punto_id, "archivado", archivado)


def zonas_por_id(conn: psycopg.Connection) -> dict[UUID, Zona]:
    """Todas, también las archivadas: un campo puede seguir asociado a una, y sus días viejos cuentan."""
    return {p.id: Zona(p.id, p.nombre, p.ubicacion) for p in listar_puntos(conn, archivados=True)}


def validar_zonas(conn: psycopg.Connection, zonas: list[UUID], actuales: set[UUID]) -> tuple[UUID | None, UUID | None]:
    """Una o dos zonas en uso, sin repetir. Una archivada vale solo si ya estaba (`actuales`)."""
    if len(zonas) > MAXIMO_ZONAS:
        raise ErrorValidacion(f"Se pueden elegir hasta {MAXIMO_ZONAS} zonas.", "zonas_lluvia")
    if len(set(zonas)) < len(zonas):
        raise ErrorValidacion("Elegiste dos veces la misma zona.", "zonas_lluvia")
    puntos = {p.id: p for p in listar_puntos(conn, archivados=True)}
    for z in zonas:
        if z not in puntos:
            raise ErrorValidacion("Esa zona de lluvia no existe.", "zonas_lluvia")
        if puntos[z].archivado and z not in actuales:
            raise ErrorValidacion(f"La zona {puntos[z].nombre} está archivada.", "zonas_lluvia")
    return (*zonas, None, None)[:2]


def fijar_campos(conn: psycopg.Connection, punto_id: UUID, campo_ids: list[UUID]) -> None:
    """Los campos (sin los archivados) que cuentan la lluvia de esta zona: a los de la lista se les suma y a los demás se les
    saca. Un campo que ya tenía otra queda entre las dos. Todos o ninguno. Solo el dueño (lo controla la base)."""
    punto = obtener_punto(conn, punto_id)
    elegidos = set(campo_ids)
    with errores_de_la_base():
        campos = conn.execute(
            "select id, nombre, punto_lluvia_id, punto_lluvia_2_id from campo where establecimiento_id = app.establecimiento_id() "
            "and not archivado order by id for update", ()).fetchall()
        if elegidos - {f[0] for f in campos}:
            raise ErrorValidacion("Uno de los campos no existe o está archivado.", "campos")
        for campo_id, nombre, *suyas in campos:
            zonas = [z for z in suyas if z is not None]
            if (punto_id in zonas) == (campo_id in elegidos):
                continue
            if campo_id not in elegidos:
                zonas.remove(punto_id)
            elif punto.archivado:
                raise ErrorValidacion(f"La zona {punto.nombre} está archivada.", "campos")
            elif len(zonas) == MAXIMO_ZONAS:
                otras = " y ".join(obtener_punto(conn, z).nombre for z in zonas)
                raise ErrorValidacion(f"{nombre} ya tiene dos zonas: {otras}. Sacale una primero.", "campos")
            else:
                zonas.append(punto_id)
            conn.execute("update campo set punto_lluvia_id = %s, punto_lluvia_2_id = %s where id = %s",
                         (*(*zonas, None, None)[:2], campo_id))


def buscar_punto(conn: psycopg.Connection, dicho: str) -> Punto | None:
    """El punto que se nombró: el nombre igual o, si no hay, uno solo que se escriba casi igual («Ribas», Rivas). Los
    archivados, solo por el nombre igual. «Casa nueva» no es «Casa», ni «Lote 1» es «Lote 2»."""
    puntos = listar_puntos(conn, archivados=True)
    iguales = ([p for p in puntos if _plano(p.nombre) == _plano(dicho)]
               or [p for p in puntos if clave(p.nombre) == clave(dicho)])
    if iguales:
        return next((p for p in iguales if not p.archivado), iguales[0])
    casi = [p for p in puntos if not p.archivado and suena_igual(p.nombre, dicho)]
    return casi[0] if len(casi) == 1 else None
