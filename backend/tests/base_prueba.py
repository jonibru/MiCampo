"""Postgres privado por sesión de pytest. Solo se conecta al puerto publicado por nuestro contenedor."""
import os
import pathlib
import re
import secrets
import subprocess
import uuid
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg
from psycopg.conninfo import make_conninfo

RAIZ = pathlib.Path(__file__).resolve().parents[2]
MIGRACIONES = sorted((RAIZ / "supabase" / "migrations").glob("*.sql"))
STUB = pathlib.Path(__file__).parent / "db" / "stub_supabase.sql"

# Postgres 17.12.0.009 con la extensión http. Usamos solo los binarios, sin servicios ni datos de Supabase.
DIGEST = "sha256:284152f16ba3f38a86092f53e7b9b7a42a32d01ef9f1f23d430413a1af3b22a5"
IMAGEN = f"public.ecr.aws/supabase/postgres@{DIGEST}"
# Supabase publica la misma imagen, con el mismo digest, en los tres registros (ver preparar_imagen.py).
ORIGENES = (f"docker.io/supabase/postgres@{DIGEST}", f"ghcr.io/supabase/postgres@{DIGEST}", IMAGEN)
_PASSWORD_ADMIN = secrets.token_hex(24)
_PASSWORD_APP = secrets.token_hex(24)


@dataclass(frozen=True)
class Base:
    puerto: int
    nombre: str


def _docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def hay_imagen(referencia):
    try:
        return subprocess.run(["docker", "image", "inspect", referencia], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def imagen_disponible():
    """La referencia por digest que ya está en el equipo; si no hay ninguna, la que Docker tiene que bajar.

    Después de `docker load` (la caché de CI) se pierde el nombre `repo@digest`. Con el almacén de containerd el id
    de la imagen es ese mismo digest, así que correr el id a secas es correr exactamente la imagen fijada.
    """
    return next((referencia for referencia in (DIGEST, *ORIGENES) if hay_imagen(referencia)), IMAGEN)


@contextmanager
def cluster_descartable():
    # Ninguna URL externa, ni siquiera la del Supabase local. No admitir redirecciones de libpq.
    for variable in ("TEST_ADMIN_URL", "PGSERVICE", "PGHOSTADDR", "PGHOST", "PGPORT"):
        if variable in os.environ:
            raise ValueError(f"Quitá {variable} para correr los tests con su propio Postgres descartable")

    contenedor = _docker(
        "run", "-d", "--user", "postgres", "-p", "127.0.0.1::5432", "--entrypoint", "sh", imagen_disponible(),
        "-ec", f"""
        echo {_PASSWORD_ADMIN} > /tmp/pw
        initdb -D /tmp/datos --locale=C.UTF-8 --no-sync -U micampo_test_admin \
            --auth-local=trust --auth-host=scram-sha-256 --pwfile=/tmp/pw
        echo 'host all all all scram-sha-256' >> /tmp/datos/pg_hba.conf
        exec postgres -D /tmp/datos -F -h '*'
        """)
    try:
        destino = _docker("port", contenedor, "5432/tcp")
        puerto = re.fullmatch(r"127\.0\.0\.1:([0-9]{1,5})", destino)
        if not puerto or not 1 <= int(puerto[1]) <= 65535:
            raise ValueError("Docker no publicó un único puerto local para los tests")

        # El login se crea una sola vez dentro del contenedor nuevo, nunca se altera un rol existente.
        _docker("exec", contenedor, "sh", "-ec", f"""
            export PGUSER=micampo_test_admin PGDATABASE=postgres
            for i in $(seq 1 60); do
                if pg_isready -q; then
                    exec psql -X -v ON_ERROR_STOP=1 -c "create role micampo_app login noinherit nobypassrls password '{_PASSWORD_APP}'"
                fi
                sleep 0.5
            done
            exit 1
        """)
        yield int(puerto[1])
    finally:
        _docker("rm", "-f", contenedor)


def conninfo(base: Base, *, app=False) -> str:
    return make_conninfo(host="127.0.0.1", hostaddr="127.0.0.1", port=base.puerto, dbname=base.nombre,
                         user="micampo_app" if app else "micampo_test_admin",
                         password=_PASSWORD_APP if app else _PASSWORD_ADMIN, options="", connect_timeout=5)


def conninfo_app(base: Base) -> str:
    return conninfo(base, app=True)


@contextmanager
def base_descartable(puerto, migraciones=MIGRACIONES):
    base = Base(puerto, f"micampo_test_{uuid.uuid4().hex}")
    with psycopg.connect(conninfo(Base(puerto, "postgres")), autocommit=True) as servidor:
        servidor.execute(f'create database "{base.nombre}"')
        try:
            with psycopg.connect(conninfo(base), autocommit=True) as admin:
                admin.execute(STUB.read_text(encoding="utf-8"))
                for archivo in migraciones:
                    admin.execute(archivo.read_text(encoding="utf-8"))
            yield base
        finally:
            servidor.execute(f'drop database "{base.nombre}" with (force)')
