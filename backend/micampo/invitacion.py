"""Genera un código de invitación para crear una cuenta en el panel (RF-23; docs/decisiones-para-el-google-doc.md).

    python -m micampo.invitacion --para "Juan Pérez"            # vence en 7 días
    python -m micampo.invitacion --para "Juan Pérez" --dias 2

Sirve una sola vez. El código se muestra una única vez: en la base queda solo su hash. Como el catálogo y el tipo de
cambio, escribe con la conexión de administrador (DATABASE_ADMIN_URL; por defecto, el Supabase local).
"""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

import psycopg

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.comun import texto
from micampo.operaciones.cuenta import hash_invitacion, nuevo_codigo_invitacion

URL_LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"


def generar(conn: psycopg.Connection, para: str, dias: int = 7) -> tuple[str, datetime]:
    """Guarda la invitación y devuelve el código y cuándo vence."""
    para = texto(para, "para", "para quién es")
    if not 1 <= dias <= 30:
        raise ErrorValidacion("Los días tienen que ser de 1 a 30.", "dias")
    codigo = nuevo_codigo_invitacion()
    vence = datetime.now(timezone.utc) + timedelta(days=dias)
    conn.execute("insert into public.invitacion (codigo_hash, para, vence_en) values (%s, %s, %s)",
                 (hash_invitacion(codigo), para, vence))
    return codigo, vence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Genera un código de invitación para crear una cuenta.")
    parser.add_argument("--para", required=True, help="a quién se lo das (queda anotado)")
    parser.add_argument("--dias", type=int, default=7, help="en cuántos días vence (de 1 a 30; por defecto, 7)")
    parser.add_argument("--url", default=os.environ.get("DATABASE_ADMIN_URL") or URL_LOCAL)
    args = parser.parse_args(argv)
    try:
        with psycopg.connect(args.url) as conn:
            codigo, vence = generar(conn, args.para, args.dias)
            base = conn.info.host
    except ErrorValidacion as e:
        print(e, file=sys.stderr)
        return 1
    print(f"Código para {args.para}: {codigo}")
    print(f"Sirve una vez y vence el {vence.astimezone(ZONA):%d/%m/%Y a las %H:%M}. Base: {base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
