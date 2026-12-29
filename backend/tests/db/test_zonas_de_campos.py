"""La zona de lluvia de cada campo y de cada lote, en la base: aislamiento, permisos y combinaciones (RF-35, RNF-16)."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx


def punto(conn, est, nombre):
    return conn.execute("insert into punto_lluvia (establecimiento_id, nombre) values (%s, %s) returning id",
                        (est["est"], nombre)).fetchone()[0]


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Zonas")
    e["campo"] = admin.execute("insert into campo (establecimiento_id, nombre) values (%s, 'La Loma') returning id",
                               (e["est"],)).fetchone()[0]
    e["lote"] = admin.execute("insert into lote (establecimiento_id, campo_id, nombre) values (%s, %s, 'Lote 1') returning id",
                              (e["est"], e["campo"])).fetchone()[0]
    e["casa"], e["rivas"] = (punto(admin, e, n) for n in ("Casa", "Rivas"))
    return e


@pytest.mark.parametrize("tabla", ["campo", "lote"])
def test_no_se_usa_una_zona_de_otro_establecimiento(app, admin, est, tabla):
    ajena = punto(admin, crear_establecimiento(admin, "Zonas vecino"), "Casa")
    ctx(app, est["dueno"], est["est"])
    for columnas, valores in (("punto_lluvia_id = %s", (ajena,)),
                              ("punto_lluvia_id = %s, punto_lluvia_2_id = %s", (est["casa"], ajena))):
        with pytest.raises(psycopg.errors.ForeignKeyViolation), app.transaction():
            app.execute(f"update {tabla} set {columnas} where id = %s", (*valores, est[tabla]))


@pytest.mark.parametrize("tabla", ["campo", "lote"])
def test_la_cambia_solo_el_dueno_y_queda_en_la_auditoria(app, est, tabla):
    ctx(app, est["encargado"], est["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo el dueño"), app.transaction():
        app.execute(f"update {tabla} set punto_lluvia_id = %s where id = %s", (est["casa"], est[tabla]))
    ctx(app, est["dueno"], est["est"])
    app.execute(f"update {tabla} set punto_lluvia_id = %s where id = %s", (est["casa"], est[tabla]))
    antes, despues = app.execute(
        "select antes ->> 'punto_lluvia_id', despues ->> 'punto_lluvia_id' from auditoria "
        "where tabla = %s and registro_id = %s and accion = 'update'", (tabla, est[tabla])).fetchone()
    assert (antes, despues) == (None, str(est["casa"]))


@pytest.mark.parametrize("tabla", ["campo", "lote"])
@pytest.mark.parametrize("primera, segunda", [("casa", "casa"), (None, "casa")])
def test_combinaciones_que_no_valen(app, est, tabla, primera, segunda):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        app.execute(f"update {tabla} set punto_lluvia_id = %s, punto_lluvia_2_id = %s where id = %s",
                    (est.get(primera), est[segunda], est[tabla]))
