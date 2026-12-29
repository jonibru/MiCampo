"""Productos, compras, stock y precio promedio (RF-03 a RF-07, RF-19, RN-03, RN-04, RN-13, RN-14, RN-32)."""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import codigo_libre, crear_establecimiento, ctx, falla, filas, uno


@pytest.fixture
def m(admin):
    """Establecimiento nuevo por test, para que el stock y los promedios arranquen de cero."""
    return crear_establecimiento(admin, "Productos")


def producto(app, m, nombre="Glifosato 48%", categoria="herbicida", unidad="l", precio=None, **extra):
    cols = ["establecimiento_id", "nombre", "categoria", "unidad", "precio_inicial_usd", *extra]
    vals = [m["est"], nombre, categoria, unidad, precio, *extra.values()]
    return uno(app, f"insert into producto ({', '.join(cols)}) values ({', '.join(['%s'] * len(vals))}) returning id", *vals)


def compra(app, m, items, fecha="2026-11-20", moneda="USD", tc=None):
    """items: lista de (producto, cantidad, precio en la moneda de la compra o None)."""
    c = uno(app, "insert into compra (establecimiento_id, fecha, moneda, tipo_cambio) "
                 "values (%s, %s, %s, %s) returning id", m["est"], fecha, moneda, tc)
    for prod, cant, precio in items:
        app.execute("insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario) "
                    "values (%s, %s, %s, %s, %s)", (m["est"], c, prod, cant, precio))
    return c


def salida(app, m, prod, cantidad, tipo="uso_repuesto", fecha="2026-11-21"):
    return uno(app, "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo) "
                    "values (%s, %s, %s, %s, %s) returning id", m["est"], prod, fecha, -cantidad, tipo)


def stock(app, prod):
    return uno(app, "select stock from stock_producto where producto_id = %s", prod)


def promedio(app, prod):
    return uno(app, "select precio_promedio_usd from producto where id = %s", prod)


def anular(app, tabla, id_, usuario):
    app.execute(f"update {tabla} set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'prueba' where id = %s",
                (usuario, id_))


# Alta de productos -------------------------------------------------------------------------

def test_el_promedio_arranca_en_el_precio_inicial_o_pendiente(app, m):
    ctx(app, m["encargado"], m["est"])
    con = producto(app, m, precio=4.5)
    sin = producto(app, m, nombre="Atrazina")
    assert promedio(app, con) == D("4.5") and promedio(app, sin) is None
    assert stock(app, con) == 0


def test_no_se_puede_inventar_el_promedio_al_crear(app, m):
    ctx(app, m["dueno"], m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_promedio_usd) values (%s, 'X', 'otro', 'kg', 1)",
          m["est"])


def test_unidad_categoria_y_promedio_no_se_editan(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=4)
    for sql in ("update producto set unidad = 'kg' where id = %s",
                "update producto set categoria = 'fungicida' where id = %s",
                "update producto set precio_promedio_usd = 1 where id = %s"):
        falla(app, psycopg.errors.InsufficientPrivilege, sql, p)
    app.execute("update producto set nombre = 'Glifosato 48%% Atanor' where id = %s", (p,))


def test_semillas_en_bolsas_con_peso_y_cultivo(app, m):
    ctx(app, m["dueno"], m["est"])
    soja = uno(app, "select id from cultivo where nombre = 'Soja'")
    producto(app, m, "Soja DM 46i20", "semilla", "bolsa", 30, cultivo_id=soja, variedad="DM 46i20", kg_por_bolsa=40)
    falla(app, psycopg.errors.CheckViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad) values (%s, 'Semilla sin peso', 'semilla', 'bolsa')", m["est"])
    falla(app, psycopg.errors.CheckViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, cultivo_id, kg_por_bolsa) values (%s, 'Semilla en kg', 'semilla', 'kg', %s, 40)",
          m["est"], soja)
    falla(app, psycopg.errors.CheckViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad) values (%s, 'Urea en bolsas', 'fertilizante', 'bolsa')", m["est"])


def test_repuestos_por_unidad_con_tipo_y_modelo(app, m):
    ctx(app, m["dueno"], m["est"])
    producto(app, m, "Filtro de aceite", "repuesto", "unidad", 25, tipo_repuesto="filtro", modelo="filtro para el 3530",
             notas="el del motor, no el hidráulico")
    for sql in (
        "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto) values (%s, 'Sin modelo', 'repuesto', 'unidad', 'filtro')",
        "insert into producto (establecimiento_id, nombre, categoria, unidad, modelo) values (%s, 'Sin tipo', 'repuesto', 'unidad', 'X1')",
        "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto, modelo) values (%s, 'Correa en kg', 'repuesto', 'kg', 'correa', 'B52')",
        "insert into producto (establecimiento_id, nombre, categoria, unidad) values (%s, 'Glifo por unidad', 'herbicida', 'unidad')",
        "insert into producto (establecimiento_id, nombre, categoria, unidad, notas) values (%s, 'Glifo con notas', 'herbicida', 'l', 'x')",
        "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto) values (%s, 'Herbicida con tipo', 'herbicida', 'l', 'filtro')",
    ):
        falla(app, psycopg.errors.CheckViolation, sql, m["est"])


def test_las_cubiertas_llevan_rodado_y_los_demas_repuestos_no(app, m):
    ctx(app, m["dueno"], m["est"])
    producto(app, m, "Cubierta trasera", "repuesto", "unidad", 900, tipo_repuesto="cubierta", modelo="Firestone", rodado="18.4-38")
    falla(app, psycopg.errors.CheckViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto, modelo) values (%s, 'Cubierta', 'repuesto', 'unidad', 'cubierta', 'Pirelli')",
          m["est"])
    falla(app, psycopg.errors.CheckViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto, modelo, rodado) values (%s, 'Filtro', 'repuesto', 'unidad', 'filtro', 'F1', '18.4-38')",
          m["est"])


def test_el_mismo_repuesto_no_se_carga_dos_veces_con_otra_escritura(app, m):
    ctx(app, m["dueno"], m["est"])
    producto(app, m, "Correa", "repuesto", "unidad", tipo_repuesto="correa", modelo="correa 48cm")
    falla(app, psycopg.errors.UniqueViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto, modelo) values (%s, 'CORREA', 'repuesto', 'unidad', 'correa', '  Correa   48CM ')",
          m["est"])
    # otro nombre con el mismo modelo es otra cosa: un espejo y un paragolpes del mismo vehículo no se pisan
    producto(app, m, "Espejo", "repuesto", "unidad", tipo_repuesto="otro", modelo="Isuzu")
    producto(app, m, "Paragolpes", "repuesto", "unidad", tipo_repuesto="otro", modelo="Isuzu")
    # mismo nombre, otro modelo: son dos repuestos distintos
    producto(app, m, "Correa", "repuesto", "unidad", tipo_repuesto="correa", modelo="correa 52cm")
    # misma marca de cubierta con otro rodado: también distintos
    producto(app, m, "Cubierta", "repuesto", "unidad", tipo_repuesto="cubierta", modelo="Firestone", rodado="18.4-38")
    producto(app, m, "Cubierta", "repuesto", "unidad", tipo_repuesto="cubierta", modelo="Firestone", rodado="14.9-24")
    falla(app, psycopg.errors.UniqueViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto, modelo, rodado) values (%s, 'Cubierta', 'repuesto', 'unidad', 'cubierta', 'firestone', '18.4-38')",
          m["est"])


def test_el_modelo_y_el_tipo_de_un_repuesto_no_se_editan_pero_las_notas_si(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, "Filtro", "repuesto", "unidad", tipo_repuesto="filtro", modelo="F1")
    falla(app, psycopg.errors.InsufficientPrivilege, "update producto set modelo = 'F2' where id = %s", p)
    falla(app, psycopg.errors.InsufficientPrivilege, "update producto set tipo_repuesto = 'correa' where id = %s", p)
    app.execute("update producto set notas = 'comprado en la cooperativa' where id = %s", (p,))


def test_dos_concentraciones_son_dos_productos_y_el_nombre_no_se_repite(app, m):
    ctx(app, m["dueno"], m["est"])
    producto(app, m, "Glifosato 48%")
    producto(app, m, "Glifosato 66%")
    falla(app, psycopg.errors.UniqueViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad) values (%s, 'glifosato 48%%', 'herbicida', 'l')", m["est"])


def test_el_catalogo_es_de_solo_lectura(app, admin, m):
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) values (%s, 'Cat 2,4-D', 'herbicida', 'l', 6)",
                  (codigo_libre(admin, "herbicida"),))
    ctx(app, m["encargado"], m["est"])
    assert uno(app, "select precio_referencia_usd from catalogo_producto where nombre = 'Cat 2,4-D'") == 6
    falla(app, psycopg.errors.InsufficientPrivilege, "insert into catalogo_producto (nombre, categoria, unidad) values ('X', 'otro', 'kg')")
    falla(app, psycopg.errors.InsufficientPrivilege, "update catalogo_producto set precio_referencia_usd = 1")


# Precio de referencia: el último informado (decisión del 13/12/2026; antes, promedio ponderado RN-04) -------------

def test_la_compra_con_precio_fija_el_precio_de_referencia(app, m):
    """Con precios que suben, el promedio tardaba en alcanzar el real: vale el de la última compra."""
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    compra(app, m, [(p, 100, 12)])
    assert (stock(app, p), promedio(app, p)) == (100, 12)
    compra(app, m, [(p, 100, 14)], fecha="2026-11-21")
    assert (stock(app, p), promedio(app, p)) == (200, 14)
    compra(app, m, [(p, 50, 18)], fecha="2026-11-22")
    assert promedio(app, p) == 18


def test_la_compra_sin_precio_se_valua_al_de_referencia_y_no_lo_cambia(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    c = compra(app, m, [(p, 40, None)])
    assert filas(app, "select precio_unitario, precio_unitario_usd, precio_de_referencia from compra_item "
                      "where compra_id = %s", c) == [(10, 10, True)]
    assert (uno(app, "select total_usd from compra where id = %s", c), promedio(app, p)) == (400, 10)
    compra(app, m, [(p, 10, 12)], fecha="2026-11-21")
    compra(app, m, [(p, 10, None)], fecha="2026-11-22")     # valuada a 12: no es «la última informada»
    assert promedio(app, p) == 12


def test_no_se_puede_declarar_un_precio_como_de_referencia(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    c = uno(app, "insert into compra (establecimiento_id, fecha, moneda) values (%s, '2026-11-20', 'USD') returning id",
            m["est"])
    # Lo pone el sistema: el backend ni siquiera puede escribir la columna.
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario, "
          "precio_de_referencia) values (%s, %s, %s, 5, 30, true)", m["est"], c, p)


def test_el_cambio_manual_fija_el_precio_y_queda_cada_cambio(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    compra(app, m, [(p, 100, 12)], fecha="2026-01-10")
    app.execute("select app.cambiar_precio_producto(%s, 15)", (p,))
    app.execute("select app.cambiar_precio_producto(%s, 16)", (p,))
    assert promedio(app, p) == 16
    assert [f[0] for f in filas(app, "select precio_usd from precio_producto where producto_id = %s order by orden",
                                p)] == [15, 16]                                   # no se pisa el anterior
    compra(app, m, [(p, 10, 17)], fecha=uno(app, "select (now() at time zone 'America/Argentina/Buenos_Aires')::date"))
    assert promedio(app, p) == 17                                                   # el mismo día, lo último cargado
    falla(app, psycopg.errors.InsufficientPrivilege,                                # solo con la función
          "insert into precio_producto (establecimiento_id, producto_id, precio_usd) values (%s, %s, 1)", m["est"], p)


def test_cambiar_el_precio_no_toca_los_costos_ya_cargados(app, m):
    """RN-10: la salida guarda el precio del momento."""
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, "Correa", "repuesto", "unidad", 15, tipo_repuesto="correa", modelo="B52")
    uso = salida(app, m, p, 2)
    app.execute("select app.cambiar_precio_producto(%s, 40)", (p,))
    assert (uno(app, "select precio_unitario_usd from movimiento_stock where id = %s", uso), promedio(app, p)) == (15, 40)


def test_quien_cambia_el_precio(app, m):
    """RN-30: el dueño, o el encargado con los costos habilitados."""
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    ctx(app, m["encargado"], m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.cambiar_precio_producto(%s, 11)", p)
    ctx(app, m["dueno"], m["est"])
    app.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (m["est"],))
    ctx(app, m["encargado"], m["est"])
    app.execute("select app.cambiar_precio_producto(%s, 11)", (p,))
    assert promedio(app, p) == 11
    for malo in ("-1", "NaN"):
        falla(app, psycopg.errors.InvalidParameterValue, f"select app.cambiar_precio_producto(%s, '{malo}')", p)


def test_el_precio_de_otro_establecimiento_no_se_cambia(app, m, admin):
    otro = crear_establecimiento(admin, "Otro precio")
    ctx(app, otro["dueno"], otro["est"])
    ajeno = producto(app, otro, precio=10)
    ctx(app, m["dueno"], m["est"])
    falla(app, psycopg.errors.InvalidParameterValue, "select app.cambiar_precio_producto(%s, 99)", ajeno)
    ctx(app, otro["dueno"], otro["est"])
    assert promedio(app, ajeno) == 10


def test_compra_sin_precio_suma_stock_y_mantiene_el_promedio(app, m):
    ctx(app, m["encargado"], m["est"])
    p = producto(app, m, precio=10)
    compra(app, m, [(p, 100, 12)])
    compra(app, m, [(p, 40, None)], fecha="2026-11-21")
    assert (stock(app, p), promedio(app, p)) == (140, 12)


def test_producto_pendiente_toma_el_precio_de_la_primera_compra_con_precio(app, m):
    ctx(app, m["encargado"], m["est"])
    p = producto(app, m)
    compra(app, m, [(p, 10, None)])
    assert promedio(app, p) is None
    compra(app, m, [(p, 10, 7.5)], fecha="2026-11-21")
    assert promedio(app, p) == D("7.5")


def test_stock_negativo_se_permite_se_marca_y_la_compra_siguiente_define_el_promedio(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, "Filtro", "repuesto", "unidad", 20, tipo_repuesto="filtro", modelo="F1")
    mov = salida(app, m, p, 3)
    revisar, resultante, precio = filas(app, "select revisar, stock_resultante, precio_unitario_usd from movimiento_stock where id = %s", mov)[0]
    assert (revisar, resultante, precio) == (True, -3, 20)
    compra(app, m, [(p, 10, 30)], fecha="2026-11-22")
    assert (stock(app, p), promedio(app, p)) == (7, 30)


def test_una_salida_queda_costeada_al_promedio_del_momento(app, m):
    """RN-10: el costo queda fijo aunque después cambie el promedio."""
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, "Correa", "repuesto", "unidad", tipo_repuesto="correa", modelo="B52")
    compra(app, m, [(p, 10, 15)])
    uso = salida(app, m, p, 2, fecha="2026-11-23")
    compra(app, m, [(p, 10, 25)], fecha="2026-11-24")
    assert uno(app, "select precio_unitario_usd from movimiento_stock where id = %s", uso) == 15
    assert uno(app, "select revisar from movimiento_stock where id = %s", uso) is False


def test_compra_en_pesos_se_guarda_en_dolares_con_el_original(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    c = compra(app, m, [(p, 100, 12000), (p, 50, None)], moneda="ARS")
    assert uno(app, "select precio_unitario_usd from compra_item where compra_id = %s and not precio_de_referencia", c) == 12
    # La línea sin precio va al de referencia (12, el de la línea anterior), también en pesos.
    assert filas(app, "select total_usd, monto_ars, tipo_cambio, tipo_cambio_fuente from compra where id = %s", c) == [
        (D("1800.00"), D("1800000.00"), 1000, "automatico")]
    assert promedio(app, p) == 12


def test_compra_no_lleva_tipo_de_cambio_dicho(app, m):
    """Desde el 4/12/2026 el tipo de cambio no se dice: va el actual (RN-16)."""
    ctx(app, m["dueno"], m["est"])
    for moneda in ("ARS", "USD"):
        falla(app, psycopg.errors.CheckViolation,
              "insert into compra (establecimiento_id, fecha, moneda, tipo_cambio) values (%s, current_date, %s, 1000)",
              m["est"], moneda)
    falla(app, psycopg.errors.InsufficientPrivilege,  # la fuente la pone el sistema
          "insert into compra (establecimiento_id, fecha, moneda, tipo_cambio_fuente) "
          "values (%s, current_date, 'ARS', 'automatico')", m["est"])


ORIGINAL = ("insert into compra (establecimiento_id, fecha, moneda, monto_original_ars, tipo_cambio_original, "
            "tipo_cambio_original_fuente) values (%s, current_date, %s, %s, %s, %s) returning id")


def test_rn01_una_compra_en_dolares_guarda_el_original_en_pesos_sin_cambiar_ninguna_cuenta(app, m, dolar_actual):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=4)
    c = uno(app, ORIGINAL, m["est"], "USD", D("1624000"), 1624, "factura")
    app.execute("insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario) "
                "values (%s, %s, %s, 100, 5)", (m["est"], c, p))
    guardada = ("select total_usd, monto_ars, tipo_cambio, monto_original_ars, tipo_cambio_original, "
                "tipo_cambio_original_fuente from compra where id = %s")
    esperado = [(D("500.00"), None, None, D("1624000.00"), D("1624.0000"), "factura")]
    assert filas(app, guardada, c) == esperado and (stock(app, p), promedio(app, p)) == (100, 5)
    falla(app, psycopg.errors.InsufficientPrivilege, "update compra set tipo_cambio_original = 1 where id = %s", c)
    anular(app, "compra", c, m["dueno"])                     # RN-09: el dato queda en la anulada
    assert filas(app, guardada, c) == esperado and stock(app, p) == 0


@pytest.mark.parametrize("moneda, monto, cambio, fuente", [
    ("ARS", 1000, 1624, "factura"),                          # en pesos, el original es la compra
    ("USD", 1000, None, None), ("USD", None, 1624, "factura"), ("USD", 1000, 1624, None),      # van los tres o ninguno
    ("USD", 0, 1624, "factura"), ("USD", 1000, 0, "factura"), ("USD", 1000, -1, "factura"),
    ("USD", "NaN", 1624, "factura"), ("USD", 1000, "NaN", "factura"), ("USD", 1000, 1624, "manual")])
def test_rn01_el_original_en_pesos_va_completo_y_solo_en_dolares(app, m, dolar_actual, moneda, monto, cambio, fuente):
    dolar_actual(1000)
    ctx(app, m["dueno"], m["est"])
    falla(app, psycopg.errors.CheckViolation, ORIGINAL, m["est"], moneda, monto, cambio, fuente)


def test_compra_en_pesos_de_cualquier_fecha_toma_el_dolar_actual(app, m, dolar_actual):
    dolar_actual(100)
    dolar_actual(110, "manual")
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=10)
    for fecha in ("2021-06-10", "2026-11-20"):
        c = compra(app, m, [(p, 10, 1650)], fecha=fecha, moneda="ARS")
        assert filas(app, "select tipo_cambio, tipo_cambio_fuente, total_usd from compra where id = %s", c) == [(110, "manual", 150)]


def test_items_de_una_misma_compra_se_procesan_en_el_orden_de_carga(app, m):
    """Todos los movimientos de una transacción tienen la misma hora: el orden no puede quedar al azar."""
    ctx(app, m["dueno"], m["est"])
    for _ in range(5):
        p = producto(app, m, nombre=f"P{uno(app, 'select gen_random_uuid()')}", precio=10)
        compra(app, m, [(p, 100, 12), (p, 50, None), (p, 50, 20), (p, 10, None)])
        # 12; sin precio (sigue 12); 20; sin precio (sigue 20): la última con precio de la misma compra
        assert promedio(app, p) == 20


def test_una_factura_vieja_cargada_tarde_no_pisa_el_precio_mas_nuevo(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m)
    compra(app, m, [(p, 100, 20)], fecha="2026-11-20")
    compra(app, m, [(p, 100, 10)], fecha="2026-11-01")   # cargada después, pero ocurrió antes
    assert (stock(app, p), promedio(app, p)) == (200, 20)


# Anulación (RN-09, RF-13) ---------------------------------------------------------------------

def test_anular_una_compra_revierte_el_stock_y_recalcula_el_promedio(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m)
    compra(app, m, [(p, 100, 10)])
    c2 = compra(app, m, [(p, 100, 20)], fecha="2026-11-21")
    assert promedio(app, p) == 20
    anular(app, "compra", c2, m["dueno"])                     # vuelve al de la compra anterior
    assert (stock(app, p), promedio(app, p)) == (100, 10)
    assert uno(app, "select count(*) from movimiento_stock where anulada_en is not null") == 1


def test_anular_una_compra_no_cambia_el_costo_de_lo_ya_usado(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, "Cubierta", "repuesto", "unidad", tipo_repuesto="cubierta", modelo="Firestone", rodado="18.4-38")
    c = compra(app, m, [(p, 4, 500)])
    uso = salida(app, m, p, 2)
    anular(app, "compra", c, m["dueno"])
    assert uno(app, "select precio_unitario_usd from movimiento_stock where id = %s", uso) == 500
    assert stock(app, p) == -2


def test_no_se_agregan_items_a_una_compra_anulada(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    c = compra(app, m, [(p, 1, 1)])
    anular(app, "compra", c, m["dueno"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad) values (%s, %s, %s, 1)", m["est"], c, p)


def test_una_anulacion_no_se_deshace(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    c = compra(app, m, [(p, 1, 1)])
    anular(app, "compra", c, m["dueno"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update compra set anulada_en = null, anulada_por = null where id = %s", c)


def test_la_anulacion_queda_a_nombre_de_quien_anula(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    c = compra(app, m, [(p, 1, 1)])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update compra set anulada_en = now(), anulada_por = %s where id = %s", m["encargado"], c)


def test_el_encargado_anula_solo_sus_cargas(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    del_dueno = compra(app, m, [(p, 1, 1)])
    ctx(app, m["encargado"], m["est"])
    propia = compra(app, m, [(p, 1, 1)])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update compra set anulada_en = now(), anulada_por = %s where id = %s", m["encargado"], del_dueno)
    anular(app, "compra", propia, m["encargado"])
    ctx(app, m["dueno"], m["est"])
    lluvia = uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, current_date, 5) returning id", m["est"])
    ctx(app, m["encargado"], m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "update lluvia set mm = 50 where id = %s", lluvia)


def test_el_dueno_corrige_cargas_del_encargado(app, m):
    ctx(app, m["encargado"], m["est"])
    lluvia = uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, current_date, 5) returning id", m["est"])
    ctx(app, m["dueno"], m["est"])
    assert app.execute("update lluvia set mm = 15 where id = %s", (lluvia,)).rowcount == 1


def test_no_se_cambia_quien_hizo_una_carga(app, m):
    ctx(app, m["dueno"], m["est"])
    lluvia = uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, current_date, 5) returning id", m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "update lluvia set creado_por = %s where id = %s", m["encargado"], lluvia)
    falla(app, psycopg.errors.InsufficientPrivilege, "update lluvia set origen = 'bot' where id = %s", lluvia)


def test_anular_un_uso_de_repuesto_devuelve_el_stock(app, m):
    ctx(app, m["encargado"], m["est"])
    p = producto(app, m, "Filtro aire", "repuesto", "unidad", 10, tipo_repuesto="filtro", modelo="A1")
    compra(app, m, [(p, 5, 10)])
    uso = salida(app, m, p, 2)
    anular(app, "movimiento_stock", uso, m["encargado"])
    assert stock(app, p) == 5


# Reglas de los movimientos ---------------------------------------------------------------------

def test_los_movimientos_de_compra_solo_los_genera_la_compra(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo) values (%s, %s, current_date, 5, 'compra')",
          m["est"], p)
    c = compra(app, m, [(p, 1, 1)])
    mov = uno(app, "select m.id from movimiento_stock m join compra_item i on i.id = m.compra_item_id where i.compra_id = %s", c)
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update movimiento_stock set anulada_en = now(), anulada_por = %s where id = %s", m["dueno"], mov)


def test_uso_de_repuesto_solo_para_repuestos(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    falla(app, psycopg.errors.CheckViolation,
          "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo) values (%s, %s, current_date, -1, 'uso_repuesto')",
          m["est"], p)


def test_un_ajuste_no_tiene_precio_ni_cambia_el_promedio(app, m):
    ctx(app, m["encargado"], m["est"])
    p = producto(app, m, precio=8)
    compra(app, m, [(p, 10, 8)])
    aj = uno(app, "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo, motivo) "
                  "values (%s, %s, current_date, -2, 'ajuste', 'pérdida') returning id", m["est"], p)
    assert uno(app, "select precio_unitario_usd from movimiento_stock where id = %s", aj) is None
    assert (stock(app, p), promedio(app, p)) == (8, 8)


def test_los_items_de_compra_no_se_editan(app, m):
    ctx(app, m["dueno"], m["est"])
    p = producto(app, m, precio=1)
    c = compra(app, m, [(p, 1, 1)])
    falla(app, psycopg.errors.InsufficientPrivilege, "update compra_item set cantidad = 100 where compra_id = %s", c)
    falla(app, psycopg.errors.InsufficientPrivilege, "update compra set total_usd = 0 where id = %s", c)


def test_la_compra_hereda_quien_y_desde_donde_en_sus_movimientos(app, m):
    msg = "00000000-0000-0000-0000-0000000000cc"
    ctx(app, m["encargado"], m["est"], origen="bot", mensaje=msg)
    p = producto(app, m, precio=1)
    compra(app, m, [(p, 3, 2)])
    assert filas(app, "select creado_por, origen, mensaje_id::text from movimiento_stock") == [(m["encargado"], "bot", msg)]


# Precio pendiente ------------------------------------------------------------------------------

def test_el_dueno_fija_un_precio_pendiente(app, m):
    ctx(app, m["encargado"], m["est"])
    p = producto(app, m)
    compra(app, m, [(p, 10, None)])
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.fijar_precio_pendiente(%s, 9)", p)
    ctx(app, m["dueno"], m["est"])
    app.execute("select app.fijar_precio_pendiente(%s, 9)", (p,))
    assert promedio(app, p) == 9
    falla(app, psycopg.errors.InvalidParameterValue, "select app.fijar_precio_pendiente(%s, 11)", p)


# Aislamiento -----------------------------------------------------------------------------------

def test_productos_y_stock_aislados_entre_establecimientos(app, admin, m):
    otro = crear_establecimiento(admin, "Otro")
    ctx(app, otro["dueno"], otro["est"])
    ajeno = producto(app, otro, precio=1)
    compra(app, otro, [(ajeno, 10, 1)])
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from producto") == 0
    assert uno(app, "select count(*) from stock_producto") == 0
    assert uno(app, "select count(*) from movimiento_stock") == 0
    c = uno(app, "insert into compra (establecimiento_id, fecha) values (%s, current_date) returning id", m["est"])
    falla(app, psycopg.errors.ForeignKeyViolation,
          "insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad) values (%s, %s, %s, 1)", m["est"], c, ajeno)
    falla(app, psycopg.errors.InvalidParameterValue, "select app.fijar_precio_pendiente(%s, 5)", ajeno)


# Catálogo precargado: el producto se crea solo al usarlo ------------------------------------

@pytest.fixture
def catalogo(admin):
    """Un catálogo chico con nombres únicos por test (el catálogo es global)."""
    sufijo = str(uno(admin, "select gen_random_uuid()"))[:8]
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    ids = {}
    for clave, nombre, cat, unidad, precio, extra in [
        ("glifo48", f"Glifosato 48% {sufijo}", "herbicida", "l", 4.5, {}),
        ("glifo66", f"Glifosato 66% {sufijo}", "herbicida", "l", 6.0, {}),
        ("24d", f"2,4-D {sufijo}", "herbicida", "l", 5.0, {}),
        ("soja", f"Soja DM 46i20 {sufijo}", "semilla", "bolsa", 30, {"cultivo_id": soja, "kg_por_bolsa": 40}),
        ("cubierta", f"Cubierta trasera {sufijo}", "repuesto", "unidad", 900,
         {"tipo_repuesto": "cubierta", "modelo": f"Firestone {sufijo}", "rodado": "18.4-38"}),
    ]:
        cols = ["codigo", "nombre", "categoria", "unidad", "precio_referencia_usd", *extra]
        vals = [codigo_libre(admin, cat), nombre, cat, unidad, precio, *extra.values()]
        ids[clave] = uno(admin, f"insert into catalogo_producto ({', '.join(cols)}) values ({', '.join(['%s'] * len(vals))}) returning id", *vals)
    ids["sufijo"] = sufijo
    return ids


def test_usar_un_producto_del_catalogo_lo_crea_una_sola_vez(app, m, catalogo):
    ctx(app, m["encargado"], m["est"])
    p1 = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["glifo48"])
    p2 = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["glifo48"])
    assert p1 == p2
    assert filas(app, "select categoria, unidad, precio_promedio_usd, catalogo_id from producto where id = %s", p1) == [
        ("herbicida", "l", D("4.5"), catalogo["glifo48"])]
    compra(app, m, [(p1, 20, 5)])
    assert stock(app, p1) == 20


def test_cada_establecimiento_tiene_su_propia_copia_y_su_promedio(app, admin, m, catalogo):
    otro = crear_establecimiento(admin, "Otro catálogo")
    ctx(app, m["dueno"], m["est"])
    mio = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["24d"])
    compra(app, m, [(mio, 10, 8)])
    ctx(app, otro["dueno"], otro["est"])
    suyo = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["24d"])
    assert suyo != mio and promedio(app, suyo) == 5 and stock(app, suyo) == 0


def test_semilla_del_catalogo_con_peso_tipico_o_el_que_diga_el_usuario(app, admin, m, catalogo):
    ctx(app, m["dueno"], m["est"])
    p = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["soja"])
    assert uno(app, "select kg_por_bolsa from producto where id = %s", p) == 40
    otro = crear_establecimiento(admin, "Otra semilla")
    ctx(app, otro["dueno"], otro["est"])
    p2 = uno(app, "select app.producto_desde_catalogo(%s, 42.5)", catalogo["soja"])
    assert uno(app, "select kg_por_bolsa from producto where id = %s", p2) == D("42.5")


def test_cubierta_del_catalogo_trae_modelo_y_rodado(app, m, catalogo):
    ctx(app, m["dueno"], m["est"])
    p = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["cubierta"])
    assert filas(app, "select tipo_repuesto, rodado from producto where id = %s", p) == [("cubierta", "18.4-38")]


def test_un_producto_inactivo_del_catalogo_no_se_puede_usar_por_primera_vez(app, admin, m, catalogo):
    admin.execute("update catalogo_producto set activo = false where id = %s", (catalogo["glifo66"],))
    ctx(app, m["dueno"], m["est"])
    falla(app, psycopg.errors.InvalidParameterValue, "select app.producto_desde_catalogo(%s)", catalogo["glifo66"])


# Búsqueda aproximada (RB-06, RB-19) ---------------------------------------------------------

def test_buscar_encuentra_en_el_catalogo_sin_acentos_ni_mayusculas(app, m, catalogo):
    ctx(app, m["dueno"], m["est"])
    res = filas(app, "select nombre, origen from app.buscar_productos(%s, 'herbicida', 2)", f"GLIFOSATO {catalogo['sufijo']}")
    assert {r[0] for r in res} == {f"Glifosato 48% {catalogo['sufijo']}", f"Glifosato 66% {catalogo['sufijo']}"}
    assert {r[1] for r in res} == {"catalogo"}


def test_un_producto_ya_copiado_aparece_como_propio_y_no_duplicado(app, m, catalogo):
    ctx(app, m["dueno"], m["est"])
    p = uno(app, "select app.producto_desde_catalogo(%s)", catalogo["24d"])
    res = filas(app, "select producto_id, catalogo_id, origen from app.buscar_productos(%s, null, 10)", f"2,4-D {catalogo['sufijo']}")
    assert (p, catalogo["24d"], "propio") in res
    assert not any(r[1] == catalogo["24d"] and r[2] == "catalogo" for r in res)


def test_los_productos_propios_quedan_en_su_establecimiento_y_fuera_del_catalogo(app, admin, m):
    otro = crear_establecimiento(admin, "Ajeno 2")
    ctx(app, m["dueno"], m["est"])
    producto(app, m, "Mezcla casera Don Pedro")
    ctx(app, otro["dueno"], otro["est"])
    assert not any(r[0] == "Mezcla casera Don Pedro"
                   for r in filas(app, "select nombre from app.buscar_productos('Mezcla casera Don Pedro', null, 20)"))
    assert uno(app, "select count(*) from catalogo_producto where nombre = 'Mezcla casera Don Pedro'") == 0


def test_el_bot_encuentra_el_repuesto_existente_aunque_se_diga_distinto(app, m):
    ctx(app, m["dueno"], m["est"])
    correa = producto(app, m, "Correa", "repuesto", "unidad", tipo_repuesto="correa", modelo="correa 48cm")
    producto(app, m, "Correa", "repuesto", "unidad", tipo_repuesto="correa", modelo="correa 120cm")
    producto(app, m, "Filtro", "repuesto", "unidad", tipo_repuesto="filtro", modelo="filtro para el 3530")
    primero = filas(app, "select producto_id from app.buscar_productos('la correa de 48 cm', 'repuesto', 3)")[0][0]
    assert primero == correa
    filtro = filas(app, "select modelo from app.buscar_productos('filtro del 3530', 'repuesto', 1)")[0][0]
    assert filtro == "filtro para el 3530"


def test_buscar_no_muestra_productos_de_otro_establecimiento(app, admin, m):
    otro = crear_establecimiento(admin, "Otro buscador")
    ctx(app, otro["dueno"], otro["est"])
    producto(app, otro, "Correa", "repuesto", "unidad", tipo_repuesto="correa", modelo="correa secreta 77")
    ctx(app, m["dueno"], m["est"])
    assert all(r[0] != "correa secreta 77" for r in filas(app, "select modelo from app.buscar_productos('correa secreta 77', null, 20)"))
