"""Mantener despierto el backend del piloto con pg_cron (decisión del 15/12/2026; RNF-21).

Se prueba app.despertar_backend sin salir a internet: una URL a la que nadie escucha (127.0.0.1, puerto 9) tiene que
quedar como texto, sin error, para que la corrida de pg_cron no falle con ruido. La programación solo existe en la
base de Supabase.
"""
import psycopg
import pytest

NADIE_ESCUCHA = "http://127.0.0.1:9/salud"


def test_si_el_backend_no_responde_no_hay_error(admin):
    resultado = admin.execute("select app.despertar_backend(%s)", (NADIE_ESCUCHA,)).fetchone()[0]
    assert resultado.startswith(f"{NADIE_ESCUCHA} no respondió: ")


def test_una_falla_no_arruina_la_transaccion(admin):
    """Lo que venga después en la misma conexión sigue andando: la falla queda adentro de la función."""
    admin.autocommit = False
    try:
        admin.execute("select app.despertar_backend(%s)", (NADIE_ESCUCHA,))
        assert admin.execute("select 1").fetchone()[0] == 1
    finally:
        admin.rollback()
        admin.autocommit = True


@pytest.mark.parametrize("url", [None, "", "   ", "micampo-backend.onrender.com/salud", "ftp://x/salud",
                                 "https://", "https://con espacio/salud", "https://x/sal ud"])
def test_una_url_mal_escrita_es_error(admin, url):
    """Eso es un error de configuración, no del backend: sí tiene que verse."""
    with pytest.raises(psycopg.errors.RaiseException, match="no es una URL"):
        admin.execute("select app.despertar_backend(%s)", (url,))


def test_solo_el_administrador_despierta_al_backend(admin):
    """Ni el backend ni los roles de Supabase hacen pedidos web desde la base."""
    for rol in ("micampo_app", "anon", "authenticated"):
        puede = admin.execute("select has_function_privilege(%s, 'app.despertar_backend(text)', 'execute')",
                              (rol,)).fetchone()[0]
        assert not puede, f"{rol} puede ejecutar app.despertar_backend"
