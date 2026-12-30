"""La ubicación de cada campo, en la base: quién la cambia, auditoría y aislamiento (RF-01, RF-46, RNF-16)."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx


def campo(admin, e):
    return admin.execute("insert into campo (establecimiento_id, nombre) values (%s, 'La Loma') returning id", (e["est"],)).fetchone()[0]


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Ubicaciones")
    return e | {"campo": campo(admin, e)}


def ubicar(conn, campo_id, lat, lon):
    return conn.execute("update campo set latitud = %s, longitud = %s where id = %s", (lat, lon, campo_id)).rowcount


def test_la_cambia_solo_el_dueno_y_queda_en_la_auditoria(app, est):
    ctx(app, est["encargado"], est["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        ubicar(app, est["campo"], "-33.1", "-61.5")
    ctx(app, est["dueno"], est["est"])
    assert ubicar(app, est["campo"], "-33.1", "-61.5") == 1
    assert app.execute("select antes ->> 'latitud', despues ->> 'latitud' from auditoria where tabla = 'campo' and registro_id = %s "
                       "and accion = 'update'", (est["campo"],)).fetchone() == (None, "-33.10000")


def test_no_se_ve_ni_se_cambia_la_de_otro_establecimiento(app, admin, est):
    ajeno = campo(admin, crear_establecimiento(admin, "Ubicaciones vecino"))
    ubicar(admin, ajeno, "-33.1", "-61.5")
    ctx(app, est["dueno"], est["est"])
    assert ubicar(app, ajeno, "-34", "-60") == 0
    assert app.execute("select count(*) from campo where latitud is not null").fetchone()[0] == 0


@pytest.mark.parametrize("lat, lon", [("-33", None), (None, "-61"), ("-91", "-61"), ("-33", "181"), ("NaN", "-61"), ("-33", "NaN")])
def test_puntos_que_no_valen(app, est, lat, lon):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        ubicar(app, est["campo"], lat, lon)
