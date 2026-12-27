"""El mismo ciclo de vida protege la base normal y la de migraciones parciales."""
import psycopg
import pytest
from base_prueba import Base, base_descartable, conninfo


@pytest.mark.parametrize("fallo", ["migracion", "test", "ninguno"])
def test_siempre_borra_la_base_creada(puerto_postgres, tmp_path, fallo):
    archivo = tmp_path / "migracion.sql"
    archivo.write_text("select 1/0" if fallo == "migracion" else "select 1", encoding="utf-8")
    with psycopg.connect(conninfo(Base(puerto_postgres, "postgres")), autocommit=True) as servidor:
        def bases():
            return servidor.execute("select datname from pg_database order by datname").fetchall()

        antes = bases()
        if fallo == "migracion":
            with pytest.raises(psycopg.errors.DivisionByZero):
                with base_descartable(puerto_postgres, [archivo]):
                    pytest.fail("La migración tenía que fallar antes del yield")
        elif fallo == "test":
            with pytest.raises(RuntimeError, match="falló el test"):
                with base_descartable(puerto_postgres, [archivo]):
                    raise RuntimeError("falló el test")
        else:
            with base_descartable(puerto_postgres, [archivo]) as base:
                assert (base.nombre,) in bases()
        assert bases() == antes


def test_la_aplicacion_inicia_sesion_sin_privilegios_de_admin(app):
    assert app.execute("select session_user, current_user, current_setting('is_superuser')").fetchone() == (
        "micampo_app", "micampo_app", "off")
