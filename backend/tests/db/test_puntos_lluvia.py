"""Puntos de lluvia en la base: aislamiento, permisos y nombres (RF-35, RN-07, RNF-16)."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx


def crear(conn, est, nombre):
    return conn.execute("insert into punto_lluvia (establecimiento_id, nombre) values (%s, %s) returning id",
                        (est["est"], nombre)).fetchone()[0]


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Puntos")


def test_un_establecimiento_no_ve_ni_crea_ni_usa_los_puntos_de_otro(app, admin, est):
    otro = crear_establecimiento(admin, "Puntos vecino")
    ajeno = crear(admin, otro, "Rivas")
    ctx(app, est["dueno"], est["est"])
    assert app.execute("select count(*) from punto_lluvia").fetchone()[0] == 0
    assert app.execute("update punto_lluvia set nombre = 'Mío' where id = %s", (ajeno,)).rowcount == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        crear(app, otro, "Otro")
    with pytest.raises(psycopg.errors.ForeignKeyViolation), app.transaction():
        app.execute("insert into lluvia (establecimiento_id, fecha, mm, punto_id) values (%s, '2026-12-01', 5, %s)",
                    (est["est"], ajeno))


def test_el_encargado_crea_pero_solo_el_dueno_cambia_y_nadie_borra(app, est):
    ctx(app, est["encargado"], est["est"])
    punto = crear(app, est, "Casa")
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo el dueño"), app.transaction():
        app.execute("update punto_lluvia set archivado = true where id = %s", (punto,))
    ctx(app, est["dueno"], est["est"])
    app.execute("update punto_lluvia set archivado = true where id = %s", (punto,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        app.execute("delete from punto_lluvia where id = %s", (punto,))


def test_la_ubicacion_queda_en_la_auditoria(app, est):
    ctx(app, est["dueno"], est["est"])
    punto = crear(app, est, "Casa")
    app.execute("update punto_lluvia set latitud = -27.56853, longitud = -61.13742 where id = %s", (punto,))
    assert app.execute(
        "select antes ->> 'latitud', despues ->> 'latitud', despues ->> 'longitud' "
        "from auditoria where tabla = 'punto_lluvia' and registro_id = %s and accion = 'update'",
        (punto,)).fetchone() == (None, "-27.56853", "-61.13742")


@pytest.mark.parametrize("lat, lon", [("-27", None), (None, "-61"), ("-91", "-61"), ("-27", "181"), ("NaN", "-61")])
def test_ubicacion_de_zona_incompleta_o_invalida(app, est, lat, lon):
    ctx(app, est["dueno"], est["est"])
    punto = crear(app, est, "Casa")
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        app.execute("update punto_lluvia set latitud = %s, longitud = %s where id = %s", (lat, lon, punto))


@pytest.mark.parametrize("nombre", ["", " \t", "\u200b", "General", " general ", "x" * 61])
def test_nombres_que_no_valen(app, est, nombre):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        crear(app, est, nombre)


def test_no_se_repite_el_nombre_aunque_cambien_mayusculas_o_acentos(app, est):
    ctx(app, est["dueno"], est["est"])
    crear(app, est, "Sánchez")
    with pytest.raises(psycopg.errors.UniqueViolation), app.transaction():
        crear(app, est, " sanchez")


def test_la_base_anota_cuando_se_archivo(app, est):
    ctx(app, est["dueno"], est["est"])
    punto = crear(app, est, "Casa")

    def cambiar(**columnas):
        sets = ", ".join(f"{c} = %s" for c in columnas)
        return app.execute(f"update punto_lluvia set {sets} where id = %s returning archivado_en",
                           (*columnas.values(), punto)).fetchone()[0]
    archivado = cambiar(archivado=True)
    assert archivado is not None
    assert cambiar(nombre="Casa vieja", archivado_en=None) == archivado      # no se pisa a mano
    assert cambiar(archivado=False) is None
