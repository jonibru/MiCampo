"""Tabla clave_idempotencia: cada usuario ve solo sus claves, el backend no borra y la limpieza respeta las 72 horas."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, uno

H = "a" * 64


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Claves")


def anotar(app, est, usuario, clave, respuesta='{"monto": "100"}'):
    ctx(app, usuario, est["est"])
    return uno(app, "insert into clave_idempotencia (establecimiento_id, clave, operacion, huella, estado_http, respuesta) "
                    "values (%s, %s, 'POST /api/compras', %s, 201, %s) returning id", est["est"], clave, H, respuesta)


def test_el_encargado_no_ve_las_claves_del_dueno(app, est):
    """RB-18: la respuesta guardada puede traer importes."""
    anotar(app, est, est["dueno"], "k-dueno")
    ctx(app, est["encargado"], est["est"])
    assert uno(app, "select count(*) from clave_idempotencia") == 0
    ctx(app, est["dueno"], est["est"])
    assert uno(app, "select count(*) from clave_idempotencia") == 1
    app.rollback()


def test_no_se_anota_a_nombre_de_otro(app, est):
    ctx(app, est["encargado"], est["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into clave_idempotencia (establecimiento_id, usuario_id, clave, operacion, huella, estado_http) "
          "values (%s, %s, 'k', 'POST /api/lluvias', %s, 201)", est["est"], est["dueno"], H)


def test_el_backend_no_borra_ni_cambia_de_dueno_una_clave(app, est):
    k = anotar(app, est, est["dueno"], "k-borrar")
    falla(app, psycopg.errors.InsufficientPrivilege, "delete from clave_idempotencia where id = %s", k)
    k = anotar(app, est, est["dueno"], "k-dueno-2")
    falla(app, psycopg.errors.InsufficientPrivilege, "update clave_idempotencia set usuario_id = %s where id = %s",
          est["encargado"], k)


def test_otro_establecimiento_no_ve_las_claves(app, admin, est):
    anotar(app, est, est["dueno"], "k-aislada")
    app.commit()
    otro = crear_establecimiento(admin, "Claves vecino")
    ctx(app, otro["dueno"], otro["est"])
    assert uno(app, "select count(*) from clave_idempotencia") == 0
    app.rollback()


@pytest.mark.parametrize("clave", ["", "con espacio", "x" * 201, "tab\tx"])
def test_claves_invalidas(app, est, clave):
    ctx(app, est["dueno"], est["est"])
    falla(app, psycopg.errors.CheckViolation,
          "insert into clave_idempotencia (establecimiento_id, clave, operacion, huella, estado_http) "
          "values (%s, %s, 'POST /api/lluvias', %s, 201)", est["est"], clave, H)


def test_la_limpieza_borra_solo_las_vencidas(app, admin, est):
    vieja = anotar(app, est, est["dueno"], "k-vieja")
    nueva = anotar(app, est, est["dueno"], "k-nueva")
    app.commit()
    admin.execute("update clave_idempotencia set creado_en = now() - interval '73 hours' where id = %s", (vieja,))
    admin.execute("update clave_idempotencia set creado_en = now() - interval '71 hours' where id = %s", (nueva,))
    ctx(app, None, None)
    assert uno(app, "select app.limpiar_claves_idempotencia()") >= 1
    app.commit()
    assert [r[0] for r in admin.execute("select id from clave_idempotencia where id in (%s, %s)", (vieja, nueva))] == [nueva]
