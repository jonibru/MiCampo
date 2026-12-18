"""Bolsas enteras (decisión del 17/12/2026; RN-13, RN-14, RN-10): lo que se cuenta en bolsas se mueve en bolsas
enteras, redondeadas para arriba, en las labores y en las compras. Los demás productos no cambian."""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, filas, uno


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Bolsas enteras")


@pytest.fixture
def soja(app, m):
    """Semilla de soja en bolsas de 40 kg, a US$ 30 la bolsa."""
    ctx(app, m["dueno"], m["est"])
    cultivo = uno(app, "select id from cultivo where codigo = 1")
    prod = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad, cultivo_id, kg_por_bolsa, "
                    "semillas_por_bolsa, precio_inicial_usd) values (%s, 'DM test', 'semilla', 'bolsa', %s, 40, 150000, 30) "
                    "returning id", m["est"], cultivo)
    return {"producto": prod, "cultivo": cultivo}


def siembra(app, m, soja, ha):
    return uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) values "
                    "(%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', %s, %s) returning id",
               m["est"], m["lote"], ha, soja["cultivo"])


def insumo(app, m, labor, producto, unidad, dosis=None, cantidad=None):
    return uno(app, "insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, cantidad, unidad) "
                    "values (%s, %s, %s, %s, %s, %s) returning id", m["est"], labor, producto, dosis, cantidad, unidad)


def stock(app, producto):
    return uno(app, "select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s and anulada_en is null",
               producto)


@pytest.mark.parametrize("unidad, dosis, ha, bolsas", [
    ("kg", 60, 77, 116),             # 60 × 77 / 40 = 115,5 → 116
    ("kg", 60, 80, 120),             # justo: 120, no se toca
    ("kg", 60, D("90.01"), 136),     # 135,015 → 136: cualquier fracción sube
    ("bolsa", D("1.5"), 67, 101),    # 100,5 → 101
    ("semilla", 300000, 3, 6),       # 900.000 semillas / 150.000 = 6 justas
    ("semilla", 310000, 3, 7),       # 6,2 → 7
])
def test_la_siembra_descuenta_bolsas_enteras_para_arriba(app, m, soja, unidad, dosis, ha, bolsas):
    s = siembra(app, m, soja, ha)
    i = insumo(app, m, s, soja["producto"], unidad, dosis=dosis)
    cantidad, dosis_guardada, bolsas_guardadas, costo = filas(
        app, "select cantidad, dosis_ha, cantidad_producto, costo_usd from labor_insumo where id = %s", i)[0]
    assert dosis_guardada == D(str(dosis))         # la dosis queda como se dijo
    assert bolsas_guardadas == bolsas
    assert costo == bolsas * 30                    # el costo sale de las bolsas enteras (RN-10)
    assert stock(app, soja["producto"]) == -bolsas
    assert uno(app, "select cantidad from movimiento_stock where labor_insumo_id = %s", i) == -bolsas


def test_con_la_cantidad_total_tambien_redondea(app, m, soja):
    s = siembra(app, m, soja, 50)
    i = insumo(app, m, s, soja["producto"], "kg", cantidad=1001)       # 25,025 bolsas → 26
    assert uno(app, "select cantidad_producto from labor_insumo where id = %s", i) == 26


def test_los_productos_que_no_son_bolsas_no_se_redondean(app, m, soja):
    ctx(app, m["dueno"], m["est"])
    glifo = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_inicial_usd) "
                     "values (%s, 'Glifo test', 'herbicida', 'l', 4) returning id", m["est"])
    lab = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha) values "
                   "(%s, %s, (select id from tipo_labor where codigo = 'pulverizacion_mosquito'), '2026-11-20', 33) "
                   "returning id", m["est"], m["lote"])
    i = insumo(app, m, lab, glifo, "l", dosis=D("1.5"))
    assert uno(app, "select cantidad_producto from labor_insumo where id = %s", i) == D("49.5")


def compra(app, m, producto, cantidad, precio=20):
    c = uno(app, "insert into compra (establecimiento_id, fecha) values (%s, '2026-11-20') returning id", m["est"])
    app.execute("insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario) "
                "values (%s, %s, %s, %s, %s)", (m["est"], c, producto, cantidad, precio))
    return c


def test_una_compra_en_bolsas_con_fraccion_redondea_para_arriba_y_el_total_con_ella(app, m, soja):
    c = compra(app, m, soja["producto"], D("10.5"))
    assert uno(app, "select cantidad from compra_item where compra_id = %s", c) == 11
    assert uno(app, "select total_usd from compra where id = %s", c) == 220
    assert stock(app, soja["producto"]) == 11


def test_una_compra_de_otro_producto_no_se_redondea(app, m):
    ctx(app, m["dueno"], m["est"])
    urea = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad) "
                    "values (%s, 'Urea test', 'fertilizante', 'kg') returning id", m["est"])
    c = compra(app, m, urea, D("10.5"))
    assert uno(app, "select cantidad from compra_item where compra_id = %s", c) == D("10.5")


def test_ningun_movimiento_nuevo_deja_una_fraccion_de_bolsa(app, m, soja):
    """El resguardo en el stock: también alcanza a lo que se agregue después (por ejemplo, ajustes)."""
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="las bolsas van enteras"):
        with app.transaction():
            app.execute("insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo) "
                        "values (%s, %s, '2026-11-20', 2.5, 'ajuste')", (m["est"], soja["producto"]))


def test_un_movimiento_viejo_con_fraccion_se_puede_anular(app, admin, m, soja):
    """Lo cargado antes de la regla se corrige anulando y volviendo a cargar: anular no inserta movimientos."""
    s = siembra(app, m, soja, 77)
    i = insumo(app, m, s, soja["producto"], "kg", dosis=60)
    admin.execute("update movimiento_stock set cantidad = -115.5 where labor_insumo_id = %s", (i,))  # como antes
    ctx(app, m["dueno"], m["est"])
    app.execute("update labor set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'bolsas enteras' "
                "where id = %s", (m["dueno"], s))
    assert stock(app, soja["producto"]) == 0
