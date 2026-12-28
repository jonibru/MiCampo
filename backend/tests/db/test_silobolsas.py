"""Silobolsas en la base: la bolsa y sus kilos se cargan y se anulan juntos (RN-09, RN-33, RNF-01), los nombres no se
repiten entre las vigentes y un establecimiento nunca toca las de otro (RNF-16)."""
import uuid
from decimal import Decimal

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, nuevo_telefono, uno

CARGAR = "select app.cargar_silobolsa(%s, %s, %s, %s, %s, %s, %s, %s)"


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Silobolsas")
    e["girasol"] = uno(admin, "select id from cultivo where nombre = 'Girasol'")
    return e


def cargar(conn, e, nombre="Silobolsa 1", lote=None, kg=120000, fecha="2026-12-20", variedad=None, humedad=None,
           lote_origen=None, cultivo=None):
    return uno(conn, CARGAR, nombre, lote, cultivo or e["girasol"], fecha, kg, variedad, humedad, lote_origen)


def anular(conn, e, silobolsa, usuario=None):
    return conn.execute("update silobolsa set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'error' "
                        "where id = %s", (usuario or e["dueno"], silobolsa)).rowcount


def test_la_bolsa_y_sus_kilos_se_cargan_juntos(app, est):
    ctx(app, est["encargado"], est["est"], "panel")
    s = cargar(app, est, lote=est["lote"], variedad="NK 3969", humedad=Decimal("10.5"), lote_origen=est["lote"])
    assert filas(app, "select nombre, lote_id, cultivo_id, variedad, humedad_pct, fecha::text, lote_origen_id, "
                      "creado_por, origen, anulada_en from silobolsa where id = %s", s) == [
        ("Silobolsa 1", est["lote"], est["girasol"], "NK 3969", Decimal("10.5"), "2026-12-20", est["lote"],
         est["encargado"], "panel", None)]
    assert filas(app, "select tipo, desde, hacia, kg, cultivo_id, fecha::text, creado_por, origen, camiones, "
                      "precio_bruto_t_usd from movimiento_grano where silobolsa_id = %s", s) == [
        ("silobolsa", None, "bolson", Decimal("120000.00"), est["girasol"], "2026-12-20", est["encargado"], "panel",
         None, None)]


def test_en_la_casa_no_lleva_lote(app, est):
    ctx(app, est["dueno"], est["est"])
    s = cargar(app, est)
    assert filas(app, "select lote_id, lote_origen_id, variedad, humedad_pct from silobolsa where id = %s", s) == [
        (None, None, None, None)]


def test_deja_auditoria_de_la_bolsa_y_del_movimiento(app, est):
    ctx(app, est["dueno"], est["est"])
    s = cargar(app, est)
    m = uno(app, "select id from movimiento_grano where silobolsa_id = %s", s)
    assert filas(app, "select tabla, accion, usuario_id from auditoria where registro_id = any(%s) order by tabla",
                 [s, m]) == [("movimiento_grano", "insert", est["dueno"]), ("silobolsa", "insert", est["dueno"])]


@pytest.mark.parametrize("cambio", [
    {"kg": 0}, {"kg": -5}, {"kg": None}, {"kg": Decimal("NaN")}, {"fecha": None}, {"fecha": "infinity"},
    {"nombre": None}, {"nombre": ""}, {"nombre": " \t​"}, {"nombre": "x" * 61}, {"variedad": ""},
    {"variedad": " "}, {"variedad": "x" * 121}, {"humedad": -1}, {"humedad": 100}, {"humedad": Decimal("NaN")},
])
def test_datos_que_no_valen_no_dejan_nada(app, est, cambio):
    """RNF-01: si algo falla no queda ni la bolsa ni el movimiento."""
    ctx(app, est["dueno"], est["est"])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)), app.transaction():
        cargar(app, est, **cambio)
    assert uno(app, "select count(*) from silobolsa") == 0
    assert uno(app, "select count(*) from movimiento_grano") == 0


def test_el_nombre_no_se_repite_entre_las_vigentes(app, est):
    ctx(app, est["dueno"], est["est"])
    primera = cargar(app, est, "Silobolsa Fondo")
    with pytest.raises(psycopg.errors.UniqueViolation), app.transaction():
        cargar(app, est, "  silobolsa   FONDO")
    anular(app, est, primera)
    cargar(app, est, "Silobolsa Fondo")                      # al anular, el nombre queda libre


def test_dos_establecimientos_pueden_usar_el_mismo_nombre(app, admin, est):
    otro = crear_establecimiento(admin, "Silobolsas vecino")
    ctx(app, est["dueno"], est["est"])
    cargar(app, est)
    ctx(app, otro["dueno"], otro["est"])
    cargar(app, {**otro, "girasol": est["girasol"]})


def test_al_anular_la_bolsa_se_anulan_sus_kilos(app, est):
    ctx(app, est["dueno"], est["est"])
    s, otra = cargar(app, est), cargar(app, est, "Silobolsa 2")
    assert anular(app, est, s) == 1
    assert filas(app, "select anulada_en is not null, anulada_por, motivo_anulacion from movimiento_grano "
                      "where silobolsa_id = %s", s) == [(True, est["dueno"], "error")]
    assert uno(app, "select anulada_en from movimiento_grano where silobolsa_id = %s", otra) is None
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update silobolsa set anulada_en = null, anulada_por = null where id = %s", s)


def test_los_kilos_no_se_anulan_por_su_cuenta(app, est):
    ctx(app, est["dueno"], est["est"])
    s = cargar(app, est)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="anulando la silobolsa"), app.transaction():
        app.execute("update movimiento_grano set anulada_en = now(), anulada_por = %s where silobolsa_id = %s",
                    (est["dueno"], s))


def test_el_encargado_anula_solo_las_suyas(app, est):
    ctx(app, est["dueno"], est["est"])
    del_dueno = cargar(app, est)
    ctx(app, est["encargado"], est["est"])
    propia = cargar(app, est, "Silobolsa 2")
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="sus propias cargas"), app.transaction():
        anular(app, est, del_dueno, est["encargado"])
    assert anular(app, est, propia, est["encargado"]) == 1


def test_el_backend_no_la_crea_a_mano_ni_le_cambia_los_datos(app, est):
    """La bolsa se crea solo con app.cargar_silobolsa: así nunca queda una sin sus kilos, ni kilos sin bolsa."""
    ctx(app, est["dueno"], est["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into silobolsa (establecimiento_id, nombre, cultivo_id, fecha) values (%s, 'X', %s, '2026-12-01')",
          est["est"], est["girasol"])
    s = cargar(app, est)
    falla(app, psycopg.errors.InsufficientPrivilege, "update silobolsa set nombre = 'Otra' where id = %s", s)
    falla(app, psycopg.errors.InsufficientPrivilege, "delete from silobolsa where id = %s", s)
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id) "
          "values (%s, %s, '2026-12-01', 1000, 'silobolsa', 'bolson', %s)", est["est"], est["girasol"], s)
    falla(app, psycopg.errors.CheckViolation,                # sin la columna, el check pide la bolsa
          "insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia) "
          "values (%s, %s, '2026-12-01', 1000, 'silobolsa', 'bolson')", est["est"], est["girasol"])


@pytest.mark.parametrize("columnas", [
    {"desde": "bolson"}, {"hacia": "acopio"}, {"tipo": "ajuste", "desde": "bolson", "hacia": None}])
def test_una_silobolsa_solo_entra_al_bolson(admin, est, columnas):
    """RN-33. Ni como administrador de la base se puede cargar un movimiento de silobolsa mal armado."""
    s = uno(admin, "insert into silobolsa (establecimiento_id, nombre, cultivo_id, fecha, creado_por, origen) "
                   "values (%s, %s, %s, '2026-12-01', %s, 'panel') returning id",
            est["est"], f"S {uuid.uuid4().hex[:8]}", est["girasol"], est["dueno"])
    datos = {"establecimiento_id": est["est"], "cultivo_id": est["girasol"], "fecha": "2026-12-01", "kg": 1000,
             "tipo": "silobolsa", "hacia": "bolson", "silobolsa_id": s, "creado_por": est["dueno"], "origen": "panel",
             **columnas}
    falla(admin, psycopg.errors.CheckViolation,
          f"insert into movimiento_grano ({', '.join(datos)}) values ({', '.join(['%s'] * len(datos))})",
          *datos.values())


def test_los_movimientos_de_antes_siguen_igual(app, est):
    ctx(app, est["dueno"], est["est"])
    app.execute("insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, desde) "
                "values (%s, %s, '2026-12-01', 1000, 'ajuste', 'bolson')", (est["est"], est["girasol"]))
    falla(app, psycopg.errors.CheckViolation,
          "insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, desde) "
          "values (%s, %s, '2026-12-01', 1000, 'inventado', 'bolson')", est["est"], est["girasol"])


# Aislamiento (RNF-16) --------------------------------------------------------------------------------------------

def test_un_establecimiento_no_ve_ni_anula_ni_usa_lo_de_otro(app, admin, est):
    otro = crear_establecimiento(admin, "Silobolsas vecino")
    ctx(app, est["dueno"], est["est"])
    s = cargar(app, est)
    ctx(app, otro["dueno"], otro["est"])
    assert uno(app, "select count(*) from silobolsa") == 0
    assert uno(app, "select count(*) from movimiento_grano") == 0
    assert anular(app, otro, s) == 0
    for lotes in ({"lote": est["lote"]}, {"lote_origen": est["lote"]}):     # un lote del vecino
        with pytest.raises(psycopg.errors.ForeignKeyViolation), app.transaction():
            cargar(app, {**otro, "girasol": est["girasol"]}, **lotes)


def test_sin_contexto_o_sin_ser_miembro_no_se_carga(app, admin, est):
    otro = crear_establecimiento(admin, "Silobolsas vecino")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        cargar(app, est)
    ctx(app, est["dueno"], otro["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        cargar(app, est)
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["encargado"],))
    ctx(app, est["encargado"], est["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        cargar(app, est)


def test_el_origen_administrador_no_se_puede_simular(app, est):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        app.execute("select set_config('app.origen', 'administrador', true)")
        cargar(app, est)


def test_el_administrador_carga_y_anula_con_su_origen(app, admin, est):
    administrador = uno(admin, "insert into usuario (nombre, telefono_whatsapp, es_administrador) "
                               "values ('Admin', %s, true) returning id", nuevo_telefono())
    ctx(app, administrador, None)
    app.execute("select app.entrar_como_administrador(%s)", (est["est"],))
    s = cargar(app, est)
    assert filas(app, "select s.origen, m.origen from silobolsa s join movimiento_grano m on m.silobolsa_id = s.id "
                      "where s.id = %s", s) == [("administrador", "administrador")]
    assert anular(app, est, s, administrador) == 1


def test_un_lote_con_silobolsas_no_se_borra(app, est):
    """RN-07: el lote está en uso, sea porque la bolsa está ahí o porque el grano salió de ahí."""
    ctx(app, est["dueno"], est["est"])
    cargar(app, est, lote_origen=est["lote"])
    falla(app, psycopg.errors.ForeignKeyViolation, "delete from lote where id = %s", est["lote"])


# La vacía que se usa al armarla (28/12/2026, RF-19) --------------------------------------------------------------------

def vacia(conn, e, categoria="silobolsa", precio=80):
    return uno(conn, "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_inicial_usd) "
                     "values (%s, %s, %s, 'unidad', %s) returning id", e["est"], f"Vacía {uuid.uuid4().hex}", categoria, precio)


def armar(conn, e, producto, nombre="Silobolsa 1"):
    return uno(conn, "select app.cargar_silobolsa(%s, null, %s, '2026-12-20', 120000, p_vacia => %s)",
               nombre, e["girasol"], producto)


def test_armar_descuenta_una_vacia_con_su_costo_y_anular_la_devuelve(app, est):
    ctx(app, est["dueno"], est["est"])
    p = vacia(app, est)
    s = armar(app, est, p)
    assert filas(app, "select producto_id, tipo, cantidad, precio_unitario_usd, fecha::text from movimiento_stock "
                      "where silobolsa_id = %s", s) == [(p, "uso", -1, 80, "2026-12-20")]
    assert uno(app, "select stock from stock_producto where producto_id = %s", p) == -1
    anular(app, est, s)
    assert filas(app, "select anulada_por, motivo_anulacion from movimiento_stock where silobolsa_id = %s", s) == [
        (est["dueno"], "error")]
    assert uno(app, "select stock from stock_producto where producto_id = %s", p) == 0


def test_sin_decir_la_vacia_no_descuenta(app, est):
    ctx(app, est["dueno"], est["est"])
    vacia(app, est)
    cargar(app, est)                                         # la llamada de ocho datos, como el backend anterior
    assert uno(app, "select count(*) from movimiento_stock") == 0


def test_la_vacia_tiene_que_ser_una_silobolsa_propia(app, admin, est):
    otro = crear_establecimiento(admin, "Silobolsas vacías vecino")
    ctx(app, otro["dueno"], otro["est"])
    ajena = vacia(app, otro)
    ctx(app, est["dueno"], est["est"])
    for producto in (ajena, vacia(app, est, "otro"), uuid.uuid4()):
        with pytest.raises(psycopg.errors.InvalidParameterValue, match="no existe"), app.transaction():
            armar(app, est, producto)
    assert uno(app, "select count(*) from silobolsa") == 0


def test_el_uso_de_una_armada_no_se_anula_ni_se_inventa_por_su_cuenta(app, est):
    ctx(app, est["encargado"], est["est"])
    p = vacia(app, est, precio=None)
    s = armar(app, est, p)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="anulando la silobolsa"), app.transaction():
        app.execute("update movimiento_stock set anulada_en = now(), anulada_por = %s where silobolsa_id = %s",
                    (est["encargado"], s))
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo, silobolsa_id) "
          "values (%s, %s, '2026-12-20', -1, 'uso', %s)", est["est"], p, s)
    assert anular(app, est, s, est["encargado"]) == 1        # el encargado anula la suya, con su uso
    assert uno(app, "select stock from stock_producto where producto_id = %s", p) == 0
