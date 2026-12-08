"""Fixtures de los tests de base de datos.

La base descartable y las conexiones (admin, app) están en tests/conftest.py.
"""
import pytest
from helpers import crear_establecimiento


@pytest.fixture(scope="session")
def mundo(admin):
    """Dos establecimientos completos e independientes: A y B."""
    return {"A": crear_establecimiento(admin, "A"), "B": crear_establecimiento(admin, "B")}
