"""Fixtures comunes: la base de datos descartable de cada corrida de tests (ver base_prueba.py)."""

import psycopg
import pytest
from base_prueba import base_descartable, cluster_descartable, conninfo, conninfo_app


@pytest.fixture(scope="session")
def puerto_postgres():
    with cluster_descartable() as puerto:
        yield puerto


@pytest.fixture(scope="session")
def base_de_prueba(puerto_postgres):
    with base_descartable(puerto_postgres) as base:
        yield base


@pytest.fixture(scope="session")
def admin(base_de_prueba):
    """Conexión administradora (saltea RLS). Solo para preparar datos y mirar el catálogo."""
    with psycopg.connect(conninfo(base_de_prueba), autocommit=True) as c:
        yield c


@pytest.fixture(scope="session")
def app_url(base_de_prueba):
    """Cadena de conexión como el backend (rol micampo_app)."""
    return conninfo_app(base_de_prueba)


@pytest.fixture
def app(app_url):
    """Conexión como el backend (rol micampo_app). Cada test corre en una transacción que se revierte."""
    with psycopg.connect(app_url) as c:
        yield c
        c.rollback()


@pytest.fixture(scope="module")
def catalogo_limpio(admin):
    """El catálogo es global y las conexiones de los tests de operaciones y API confirman: al terminar el módulo se
    borran los productos de catálogo que creó (y se desvinculan sus copias), para que los tests del catálogo
    (tests/db) lo encuentren como lo dejaron las migraciones."""
    antes = {f[0] for f in admin.execute("select id from catalogo_producto").fetchall()}
    yield
    nuevos = [f[0] for f in admin.execute("select id from catalogo_producto").fetchall() if f[0] not in antes]
    if nuevos:
        admin.execute("update producto set catalogo_id = null where catalogo_id = any(%s)", (nuevos,))
        admin.execute("delete from catalogo_producto where id = any(%s)", (nuevos,))


@pytest.fixture
def dolar_actual(admin):
    """Fija el tipo de cambio actual (el último cargado, RN-16) durante el test: dolar_actual(1000) carga una
    cotización con fecha lejana, que pasa a ser la última. Se borra al terminar."""
    ids = []

    def fijar(valor, fuente="automatico"):
        ids.append(admin.execute(
            "insert into tipo_cambio (fecha_hora, valor, fuente) "
            "values ('2099-12-31 15:00-03'::timestamptz + %s * interval '1 minute', %s, %s) returning id",
            (len(ids), valor, fuente)).fetchone()[0])
        return valor

    yield fijar
    if ids:
        admin.execute("delete from tipo_cambio where id = any(%s)", (ids,))
