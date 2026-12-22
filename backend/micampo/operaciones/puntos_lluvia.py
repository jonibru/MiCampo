"""Puntos de lluvia: los lugares donde se mide (RF-35, pedido del 22/12/2026).

Los crean el dueño y el encargado; los renombra y archiva solo el dueño (lo controla la base). No se borran: se
archivan, y sus mediciones siguen contando (RN-07, RN-09). Una lluvia sin punto es «General».
"""
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones.comun import errores_de_la_base, texto

GENERAL = "General"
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


def _plano(nombre: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", sin_acentos.lower()).split())


def clave(nombre: str) -> str:
    """Para comparar nombres dichos: sin acentos, «en», «lo de» ni artículos («en lo de Gustavo» es «gustavo»)."""
    plano = _plano(nombre)
    return _DELANTE.sub("", plano) or plano


def es_general(nombre: str) -> bool:
    return clave(nombre) in _GENERALES or _plano(nombre) in _GENERALES


def _sonido(c: str) -> str:
    """Lo que se confunde al transcribir: Ribas/Rivas, Sánchez/Sánches, Hernández/Ernández."""
    for a, b in (("v", "b"), ("z", "s"), ("ce", "se"), ("ci", "si"), ("ll", "y"), ("h", "")):
        c = c.replace(a, b)
    return c


def _normalizar(nombre) -> str:
    limpio = " ".join(texto(nombre, "nombre", "el nombre").split())
    if len(limpio) > LARGO_MAXIMO:
        raise ErrorValidacion(f"El nombre no puede tener más de {LARGO_MAXIMO} letras.", "nombre")
    if es_general(limpio):
        raise ErrorValidacion("Ese nombre es para la lluvia general. Elegí otro.", "nombre")
    return limpio


def listar_puntos(conn: psycopg.Connection, archivados: bool = False) -> list[Punto]:
    return [Punto(*f) for f in conn.execute(
        "select id, nombre, archivado from punto_lluvia where establecimiento_id = app.establecimiento_id() "
        "and (%s or not archivado) order by lower(nombre), id", (archivados,)).fetchall()]


def obtener_punto(conn: psycopg.Connection, punto_id: UUID) -> Punto:
    punto = next((p for p in listar_puntos(conn, archivados=True) if p.id == punto_id), None)
    if punto is None:
        raise NoExiste(_NO_EXISTE)
    return punto


def crear_punto(conn: psycopg.Connection, nombre) -> UUID:
    nombre = _normalizar(nombre)
    with errores_de_la_base(duplicado=_REPETIDO):
        return conn.execute("insert into punto_lluvia (establecimiento_id, nombre) "
                            "values (app.establecimiento_id(), %s) returning id", (nombre,)).fetchone()[0]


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


def buscar_punto(conn: psycopg.Connection, dicho: str) -> Punto | None:
    """El punto que se nombró: el nombre igual o, si no hay, uno solo que se escriba casi igual («Ribas», Rivas). Los
    archivados, solo por el nombre igual. «Casa nueva» no es «Casa», ni «Lote 1» es «Lote 2»."""
    puntos = listar_puntos(conn, archivados=True)
    iguales = ([p for p in puntos if _plano(p.nombre) == _plano(dicho)]
               or [p for p in puntos if clave(p.nombre) == clave(dicho)])
    if iguales:
        return next((p for p in iguales if not p.archivado), iguales[0])
    buscado = _sonido(clave(dicho))

    def parecido(p: Punto) -> bool:
        otro = _sonido(clave(p.nombre))
        return (re.findall(r"\d+", otro) == re.findall(r"\d+", buscado) and min(len(otro), len(buscado)) >= 4
                and SequenceMatcher(None, otro, buscado).ratio() >= PARECIDO)
    casi = [p for p in puntos if not p.archivado and parecido(p)]
    return casi[0] if len(casi) == 1 else None
