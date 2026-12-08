"""Conexión a la base descartable de los tests (la usan tests/conftest.py y algunos tests).

Cada sesión de tests crea una base de datos vacía, le aplica las migraciones de supabase/migrations
y la borra al final. No toca los datos de tu Supabase local ni de la nube.

Variables de entorno:
  TEST_ADMIN_URL  conexión con un usuario administrador (por defecto, el Supabase local:
                  postgresql://postgres:postgres@127.0.0.1:54322/postgres)
"""
import os
import pathlib

from psycopg.conninfo import conninfo_to_dict, make_conninfo

RAIZ = pathlib.Path(__file__).resolve().parents[2]
MIGRACIONES = sorted((RAIZ / "supabase" / "migrations").glob("*.sql"))
STUB = pathlib.Path(__file__).parent / "db" / "stub_supabase.sql"
ADMIN_URL = os.environ.get("TEST_ADMIN_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres")
PASSWORD_APP = "micampo_local"  # la misma que supabase/seed.sql, para no cambiar la de tu entorno local


def conninfo(dbname: str, user: str | None = None, password: str | None = None) -> str:
    datos = conninfo_to_dict(ADMIN_URL)
    datos["dbname"] = dbname
    if user:
        datos["user"] = user
        datos["password"] = password
    return make_conninfo(**datos)
