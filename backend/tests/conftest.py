"""Fixtures comunes: la base de datos descartable de cada corrida de tests (ver base_prueba.py)."""
import uuid

import psycopg
import pytest
from base_prueba import ADMIN_URL, MIGRACIONES, PASSWORD_APP, STUB, conninfo
from psycopg.conninfo import conninfo_to_dict


@pytest.fixture(scope="session")
def base_de_prueba():
    nombre = f"micampo_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(conninfo(conninfo_to_dict(ADMIN_URL).get("dbname", "postgres")), autocommit=True) as c:
        c.execute(f'create database "{nombre}"')
    with psycopg.connect(conninfo(nombre), autocommit=True) as admin:
        admin.execute(STUB.read_text(encoding="utf-8"))
        for archivo in MIGRACIONES:
            admin.execute(archivo.read_text(encoding="utf-8"))
        admin.execute(f"alter role micampo_app login password '{PASSWORD_APP}'")
    yield nombre
    with psycopg.connect(conninfo(conninfo_to_dict(ADMIN_URL).get("dbname", "postgres")), autocommit=True) as c:
        c.execute(f'drop database "{nombre}" with (force)')


@pytest.fixture(scope="session")
def admin(base_de_prueba):
    """Conexión administradora (saltea RLS). Solo para preparar datos y mirar el catálogo."""
    with psycopg.connect(conninfo(base_de_prueba), autocommit=True) as c:
        yield c


@pytest.fixture(scope="session")
def app_url(base_de_prueba):
    """Cadena de conexión como el backend (rol micampo_app)."""
    return conninfo(base_de_prueba, "micampo_app", PASSWORD_APP)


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
