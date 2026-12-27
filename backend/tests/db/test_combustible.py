"""Gasoil en la base: ni costo ni stock, con el precio opcional (decisión del 21/12/2026; RF-45, RN-01, RN-16, RN-09).
Comprado o traído, con su proveedor (decisión del 23/12/2026)."""
from decimal import Decimal as D

import psycopg
import pytest
from base_prueba import MIGRACIONES, base_descartable, conninfo
from helpers import crear_establecimiento, ctx, falla, uno


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Combustible")


def cargar(app, m, **extra):
    datos = {"establecimiento_id": m["est"], "fecha": "2026-12-04", "litros": 5000, **extra}
    cols = list(datos)
    return uno(app, f"insert into combustible ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) "
                    "returning id", *datos.values())


def fila(app, id_):
    return app.execute("select litros, moneda, precio_litro, total, tipo_cambio, tipo_cambio_fuente, total_usd, "
                       "precio_litro_usd from combustible where id = %s", (id_,)).fetchone()


def test_en_pesos_por_litro_con_el_dolar_actual(app, m, dolar_actual):
    """"Hoy trajeron 5000 litros de gasoil a 2050 pesos el litro"."""
    dolar_actual(1640)
    ctx(app, m["encargado"], m["est"])
    c = cargar(app, m, precio_litro=2050)                          # pesos por defecto
    assert fila(app, c) == (5000, "ARS", 2050, None, 1640, "automatico", D("6250.00"), D("1.2500"))


def test_en_pesos_con_el_total_de_la_factura(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    c = cargar(app, m, litros=3, total=10_000)
    assert fila(app, c)[3:] == (10_000, 1000, "automatico", D("10.00"), D("3.3333"))


def test_en_dolares_sin_tipo_de_cambio(app, m):
    ctx(app, m["dueno"], m["est"])
    c = cargar(app, m, moneda="USD", precio_litro=D("1.2"))
    assert fila(app, c) == (5000, "USD", D("1.2"), None, None, None, D("6000.00"), D("1.2000"))


@pytest.mark.parametrize("moneda", ["ARS", "USD"])
def test_sin_precio_queda_sin_importes(app, m, dolar_actual, moneda):
    """El precio es opcional: sin precio no hay tipo de cambio ni dólares."""
    dolar_actual(1000)
    ctx(app, m["encargado"], m["est"])
    assert fila(app, cargar(app, m, moneda=moneda)) == (5000, moneda, None, None, None, None, None, None)


def test_sin_precio_no_hace_falta_la_cotizacion(admin, m):
    with admin.transaction(force_rollback=True):
        admin.execute("delete from tipo_cambio")
        admin.execute("insert into combustible (establecimiento_id, fecha, litros, creado_por, origen) "
                      "values (%s, '2026-12-04', 10, %s, 'administrador')", (m["est"], m["dueno"]))


@pytest.mark.parametrize("extra", [
    {"precio_litro": 2050, "total": 10_250_000},                # los dos
    {"precio_litro": 0}, {"total": 0}, {"precio_litro": -1},
    {"precio_litro": 2050, "litros": 0},
    {"precio_litro": 2050, "moneda": "EUR"},
    {"precio_litro": D("NaN")},
])
def test_datos_invalidos(app, m, dolar_actual, extra):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            cargar(app, m, **extra)


def test_el_tipo_de_cambio_y_los_dolares_los_pone_la_base(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    for col, valor in (("tipo_cambio", 1), ("tipo_cambio_fuente", "manual"), ("total_usd", 1),
                       ("precio_litro_usd", 1)):
        falla(app, psycopg.errors.InsufficientPrivilege,
              f"insert into combustible (establecimiento_id, fecha, litros, precio_litro, {col}) "
              f"values (%s, '2026-12-04', 10, 2050, %s)", m["est"], valor)


def test_sin_ninguna_cotizacion_en_pesos_no_entra(admin, m):
    """Solo antes de la primera descarga del tipo de cambio."""
    with pytest.raises(psycopg.errors.CheckViolation, match="todavía no hay tipo de cambio"):
        with admin.transaction():
            admin.execute("delete from tipo_cambio")
            admin.execute("insert into combustible (establecimiento_id, fecha, litros, precio_litro, creado_por) "
                          "values (%s, '2026-12-04', 10, 2050, %s)", (m["est"], m["dueno"]))


def test_no_es_stock_ni_toca_labores_ni_costos_del_mes(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    antes = [uno(app, f"select count(*) from {t}") for t in ("movimiento_stock", "producto", "costo_general", "labor")]
    cargar(app, m, precio_litro=2050)
    assert [uno(app, f"select count(*) from {t}") for t in ("movimiento_stock", "producto", "costo_general",
                                                             "labor")] == antes


def test_se_anula_y_el_encargado_solo_anula_lo_suyo(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    del_dueno = cargar(app, m, precio_litro=2050)
    ctx(app, m["encargado"], m["est"])
    suya = cargar(app, m, precio_litro=2050)
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update combustible set anulada_en = now(), anulada_por = app.usuario_id() where id = %s", del_dueno)
    app.execute("update combustible set anulada_en = now(), anulada_por = app.usuario_id() where id = %s", (suya,))
    falla(app, psycopg.errors.InsufficientPrivilege, "update combustible set litros = 1 where id = %s", del_dueno)
    falla(app, psycopg.errors.InsufficientPrivilege, "delete from combustible")


def test_queda_en_la_auditoria(admin, app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["encargado"], m["est"])
    c = cargar(app, m, precio_litro=2050)
    app.commit()
    assert uno(admin, "select count(*) from auditoria where tabla = 'combustible' and registro_id = %s "
                    "and accion = 'insert' and usuario_id = %s", c, m["encargado"]) == 1


def test_aislamiento_entre_establecimientos(app, admin, m, dolar_actual):
    dolar_actual(1000)
    otro = crear_establecimiento(admin, "Otro combustible")
    ctx(app, m["dueno"], m["est"])
    c = cargar(app, m, precio_litro=2050)
    ctx(app, otro["dueno"], otro["est"])
    assert uno(app, "select count(*) from combustible where id = %s", c) == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            cargar(app, m, precio_litro=2050)                   # en el establecimiento ajeno


# ---------------------------------------------------------------- comprado y traído (23/12/2026)

@pytest.mark.parametrize("tipo", ["compra", "entrega", "compra_entregada"])
def test_cada_carga_dice_si_se_compro_o_se_trajo(app, m, tipo):
    ctx(app, m["encargado"], m["est"])
    assert uno(app, "select tipo from combustible where id = %s", cargar(app, m, tipo=tipo)) == tipo


def test_sin_tipo_es_comprado_y_traido_como_lo_de_antes(app, m):
    """El backend anterior a este cambio no manda el tipo: una carga suya no mueve el saldo."""
    ctx(app, m["dueno"], m["est"])
    assert app.execute("select tipo, proveedor from combustible where id = %s",
                       (cargar(app, m),)).fetchone() == ("compra_entregada", None)


@pytest.mark.parametrize("extra", [{"tipo": "retiro"}, {"tipo": ""}, {"proveedor": ""}, {"proveedor": "  "},
                                   {"proveedor": "\u200b"}])
def test_tipo_o_proveedor_invalido(app, m, extra):
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            cargar(app, m, **extra)


def test_el_tipo_no_se_cambia_despues(app, m):
    """Se anula y se carga de nuevo (RN-09)."""
    ctx(app, m["dueno"], m["est"])
    c = cargar(app, m, tipo="compra")
    falla(app, psycopg.errors.InsufficientPrivilege, "update combustible set tipo = 'entrega' where id = %s", c)
    falla(app, psycopg.errors.InsufficientPrivilege, "update combustible set proveedor = 'YPF' where id = %s", c)


# ---------------------------------------------------------------- las dos cargas de La Victoria

@pytest.fixture(scope="module")
def correccion(puerto_postgres):
    """El bloque de la migración que clasifica las cargas de La Victoria, tal cual."""
    sql = next(a for a in MIGRACIONES if a.name.endswith("_gasoil_comprado_y_traido.sql")).read_text(encoding="utf-8")
    # El bloque recorre TODOS los establecimientos llamados La Victoria, nombre que también usa el bot.
    with base_descartable(puerto_postgres) as base:
        with psycopg.connect(conninfo(base), autocommit=True) as admin:
            yield admin, sql[sql.index("do $$"):]


def victoria(admin, *litros, nombre="La Victoria"):
    est = crear_establecimiento(admin, nombre)
    for l in litros:
        admin.execute("insert into combustible (establecimiento_id, fecha, litros, creado_por, origen) "
                      "values (%s, '2026-12-04', %s, %s, 'administrador')", (est["est"], l, est["dueno"]))
    return est


def tipos(admin, est):
    return dict(admin.execute("select litros::int, tipo from combustible where establecimiento_id = %s "
                              "and anulada_en is null", (est["est"],)).fetchall())


@pytest.mark.parametrize("nombre", ["La Victoria", "Establecimiento La Victoria"])     # el segundo, en la nube
def test_la_victoria_queda_con_una_compra_y_una_entrega(correccion, nombre):
    admin, sql = correccion
    with admin.transaction(force_rollback=True):
        v = victoria(admin, 60000, 15000, 800, nombre=nombre)
        otro = victoria(admin, 60000, 15000, nombre="Las Marías")
        admin.execute(sql)
        assert tipos(admin, v) == {60000: "compra", 15000: "entrega", 800: "compra_entregada"}
        assert set(tipos(admin, otro).values()) == {"compra_entregada"}
        assert uno(admin, "select count(*) from auditoria where tabla = 'combustible' and accion = 'update' "
                          "and establecimiento_id = %s", v["est"]) == 2


def test_la_correccion_no_cuenta_las_anuladas(correccion):
    admin, sql = correccion
    with admin.transaction(force_rollback=True):
        v = victoria(admin, 60000, 15000, 15000)
        admin.execute("update combustible set anulada_en = now(), anulada_por = %s where id = (select id from "
                      "combustible where establecimiento_id = %s and litros = 15000 limit 1)", (v["dueno"], v["est"]))
        admin.execute(sql)
        assert tipos(admin, v) == {60000: "compra", 15000: "entrega"}


@pytest.mark.parametrize("litros", [(60000,), (15000,), (60000, 15000, 15000), ()])
def test_si_no_son_esas_dos_cargas_la_migracion_frena(correccion, litros):
    admin, sql = correccion
    with pytest.raises(psycopg.errors.RaiseException, match="La Victoria: se esperaba una carga de gasoil"):
        with admin.transaction():
            victoria(admin, *litros)
            admin.execute(sql)


def test_sin_la_victoria_la_correccion_no_hace_nada(correccion):
    admin, sql = correccion
    admin.execute(sql)
