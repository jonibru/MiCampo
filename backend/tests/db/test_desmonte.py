"""Desmonte en la base (RF-02, RN-18, RN-15, RN-01, RN-16, RN-09; decisión del 4/12/2026): pasa ha de monte a
limpias, su costo va al establecimiento, solo antes de la siembra, y al anularlo se revierte."""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, uno


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Desmonte")     # Lote 1: 100 ha limpias y 20 de monte


def desmontar(app, m, ha, **extra):
    datos = {"establecimiento_id": m["est"], "lote_id": m["lote"], "fecha": "2026-12-04", "ha": ha, **extra}
    if "costo_ha" not in datos and "costo_total" not in datos:
        datos["costo_ha"] = 2000
    cols = list(datos)
    return uno(app, f"insert into desmonte ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) "
                    "returning id", *datos.values())


def ha_lote(conn, m):
    return conn.execute("select ha_limpias, ha_monte from lote where id = %s", (m["lote"],)).fetchone()


def anular(app, id_):
    app.execute("update desmonte set anulada_en = now(), anulada_por = app.usuario_id() where id = %s", (id_,))


def ciclo(admin, m, estado):
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    return uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                      "fecha_inicio, estado) values (%s, %s, %s, %s, 100, '2026-09-01', %s) returning id",
               m["est"], m["lote"], soja, 2026 if estado == "abierto" else None, estado)


def test_pasa_ha_de_monte_a_limpias_y_el_costo_va_en_dolares(app, m):
    ctx(app, m["dueno"], m["est"])
    d = desmontar(app, m, 15)                                     # US$ 2000/ha por defecto en dólares
    assert ha_lote(app, m) == (115, 5)
    assert app.execute("select moneda, costo_ha, costo_total, tipo_cambio, costo_usd from desmonte where id = %s",
                       (d,)).fetchone() == ("USD", 2000, None, None, D("30000.00"))


def test_en_pesos_con_el_total_y_el_dolar_actual(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    d = desmontar(app, m, D("2.5"), moneda="ARS", costo_total=5_000_000)
    assert app.execute("select tipo_cambio, tipo_cambio_fuente, costo_usd from desmonte where id = %s",
                       (d,)).fetchone() == (1000, "automatico", D("5000.00"))


def test_el_encargado_desmonta_aunque_no_pueda_tocar_el_lote(app, m):
    ctx(app, m["encargado"], m["est"])
    desmontar(app, m, 20)
    assert ha_lote(app, m) == (120, 0)
    falla(app, psycopg.errors.InsufficientPrivilege, "update lote set ha_monte = 5 where id = %s", m["lote"])


def test_como_maximo_las_ha_de_monte_que_quedan(app, m):
    ctx(app, m["dueno"], m["est"])
    desmontar(app, m, 12)
    with pytest.raises(psycopg.errors.CheckViolation, match="el lote tiene 8 ha de monte: no se pueden desmontar "
                                                            "8,5") as e:
        with app.transaction():
            desmontar(app, m, D("8.5"))
    assert e.value.diag.message_hint == "ha_de_monte"
    assert ha_lote(app, m) == (112, 8)


def test_con_el_ciclo_abierto_se_rechaza(app, admin, m):
    ciclo(admin, m, "abierto")
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="ya está sembrado") as e:
        with app.transaction():
            desmontar(app, m, 5)
    assert e.value.diag.message_hint == "lote_sembrado"
    assert ha_lote(app, m) == (100, 20)


def test_con_el_ciclo_en_preparacion_el_ciclo_toma_las_ha_nuevas(app, admin, m):
    c = ciclo(admin, m, "en_preparacion")
    ctx(app, m["encargado"], m["est"])
    d = desmontar(app, m, 10)
    assert uno(app, "select ha_limpias from ciclo where id = %s", c) == 110
    anular(app, d)
    assert uno(app, "select ha_limpias from ciclo where id = %s", c) == 100
    assert ha_lote(app, m) == (100, 20)


def test_anular_devuelve_las_ha_a_monte(app, m):
    ctx(app, m["dueno"], m["est"])
    d = desmontar(app, m, 7)
    anular(app, d)
    assert ha_lote(app, m) == (100, 20)
    falla(app, psycopg.errors.InsufficientPrivilege, "update desmonte set anulada_en = null where id = %s", d)


def test_no_se_anula_si_el_lote_ya_no_tiene_esas_ha_limpias(app, m):
    ctx(app, m["dueno"], m["est"])
    d = desmontar(app, m, 10)
    app.execute("update lote set ha_limpias = 5 where id = %s", (m["lote"],))
    with pytest.raises(psycopg.errors.CheckViolation, match="el lote tiene 5 ha limpias: no se puede deshacer un "
                                                            "desmonte de 10 ha"):
        with app.transaction():
            anular(app, d)


def test_el_encargado_anula_solo_lo_suyo(app, m):
    ctx(app, m["dueno"], m["est"])
    del_dueno = desmontar(app, m, 1)
    ctx(app, m["encargado"], m["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="sus propias cargas"):
        with app.transaction():
            anular(app, del_dueno)
    suyo = desmontar(app, m, 2)
    anular(app, suyo)
    assert ha_lote(app, m) == (101, 19)


@pytest.mark.parametrize("extra", [
    {"costo_ha": None},                                           # sin costo
    {"costo_ha": 1, "costo_total": 1},                            # los dos
    {"costo_ha": -1}, {"costo_total": -1},
    {"moneda": "EUR"},
    {"costo_ha": D("NaN")},
    {"ha": 0},
])
def test_datos_invalidos(app, m, extra):
    ctx(app, m["dueno"], m["est"])
    ha = extra.pop("ha", 1)
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            desmontar(app, m, ha, **extra)


def test_en_pesos_sin_tipo_de_cambio_se_rechaza(app, admin, m):
    if uno(admin, "select count(*) from tipo_cambio"):
        pytest.skip("hay cotizaciones cargadas en la base de prueba")
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="todavía no hay tipo de cambio"):
        desmontar(app, m, 1, moneda="ARS")


@pytest.mark.parametrize("columna, valor", [("costo_usd", 1), ("tipo_cambio", 1000),
                                            ("tipo_cambio_fuente", "manual")])
def test_el_backend_no_pone_el_costo_en_dolares_ni_el_tipo_de_cambio(app, m, columna, valor):
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            desmontar(app, m, 1, **{columna: valor})


@pytest.mark.parametrize("cambio", ["ha = 1", "costo_ha = 1", "lote_id = lote_id", "costo_usd = 0"])
def test_no_se_edita_se_anula_y_se_vuelve_a_cargar(app, m, cambio):
    ctx(app, m["dueno"], m["est"])
    d = desmontar(app, m, 3)
    falla(app, psycopg.errors.InsufficientPrivilege, f"update desmonte set {cambio} where id = %s", d)


def test_queda_auditado(app, admin, m):
    ctx(app, m["encargado"], m["est"])
    d = desmontar(app, m, 4)
    app.commit()
    assert uno(admin, "select count(*) from auditoria where tabla = 'desmonte' and registro_id = %s "
                      "and accion = 'insert' and usuario_id = %s", d, m["encargado"]) == 1
    assert uno(admin, "select count(*) from auditoria where tabla = 'lote' and registro_id = %s", m["lote"]) >= 1


def test_otro_establecimiento_no_ve_ni_anula(app, admin, m):
    otro = crear_establecimiento(admin, "Otro desmonte")
    ctx(app, m["dueno"], m["est"])
    d = desmontar(app, m, 1)
    ctx(app, otro["dueno"], otro["est"])
    assert uno(app, "select count(*) from desmonte where id = %s", d) == 0
    assert app.execute("update desmonte set anulada_en = now() where id = %s returning id", (d,)).fetchone() is None
    falla(app, psycopg.errors.ForeignKeyViolation,
          "insert into desmonte (establecimiento_id, lote_id, fecha, ha, costo_ha) values (%s, %s, '2026-12-04', 1, 1)",
          otro["est"], m["lote"])
