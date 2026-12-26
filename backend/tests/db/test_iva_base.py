"""IVA (pedido del 26/12/2026): el interruptor del establecimiento y lo que guarda cada compra."""
from decimal import Decimal

import psycopg
import pytest
from db.helpers import crear_establecimiento, ctx, falla


@pytest.fixture
def dos(admin):
    return crear_establecimiento(admin, "IVA A"), crear_establecimiento(admin, "IVA B")


def prendido(admin, e):
    return admin.execute("select muestra_iva from establecimiento where id = %s", (e["est"],)).fetchone()[0]


def test_arranca_apagado_y_lo_prende_solo_el_dueno(admin, app, dos):
    a, _ = dos
    assert prendido(admin, a) is False
    cambiar = "update establecimiento set muestra_iva = true where id = %s returning id"
    with app.transaction():
        ctx(app, a["encargado"], a["est"])
        assert app.execute(cambiar, (a["est"],)).fetchone() is None
    assert prendido(admin, a) is False
    with app.transaction():
        ctx(app, a["dueno"], a["est"])
        assert app.execute(cambiar, (a["est"],)).fetchone() is not None
    assert prendido(admin, a) is True
    assert admin.execute("select count(*) from auditoria where establecimiento_id = %s and tabla = 'establecimiento' "
                         "and despues ->> 'muestra_iva' = 'true'", (a["est"],)).fetchone()[0] == 1


def test_un_dueno_no_cambia_el_de_otro_establecimiento(admin, app, dos):
    a, b = dos
    with app.transaction():
        ctx(app, a["dueno"], a["est"])
        app.execute("update establecimiento set muestra_iva = true")            # sin filtro: RLS deja solo el suyo
    assert (prendido(admin, a), prendido(admin, b)) == (True, False)


def test_el_precio_con_iva_no_puede_ser_menor_que_el_costo_ni_ir_solo(admin, app, dos, dolar_actual):
    a, _ = dos
    dolar_actual(1000)
    producto = admin.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, creado_por) "
                             "values (%s, 'Cletodim', 'herbicida', 'l', %s) returning id", (a["est"], a["dueno"])).fetchone()[0]
    with app.transaction():
        ctx(app, a["dueno"], a["est"])
        compra = app.execute("insert into compra (establecimiento_id, fecha, moneda) values (%s, '2026-12-01', 'USD') "
                             "returning id", (a["est"],)).fetchone()[0]
        renglon = ("insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario, "
                   "precio_con_iva) values (%s, %s, %s, 1, %s, %s)")
        falla(app, psycopg.errors.CheckViolation, renglon, a["est"], compra, producto, Decimal(5), Decimal(4))
        falla(app, psycopg.errors.CheckViolation, renglon, a["est"], compra, producto, Decimal(5), Decimal("NaN"))
        app.execute(renglon, (a["est"], compra, producto, Decimal(10), Decimal("12.1")))
        # El costo es siempre el precio sin IVA.
        assert app.execute("select total_usd from compra where id = %s", (compra,)).fetchone()[0] == Decimal("10.00")


def test_el_gasoil_de_antes_queda_con_el_iva_adentro(app, dos):
    """Sin decir nada (como lo cargado antes de este cambio), el precio trae el IVA."""
    a, _ = dos
    with app.transaction():
        ctx(app, a["dueno"], a["est"])
        assert app.execute("insert into combustible (establecimiento_id, tipo, fecha, litros, moneda, precio_litro) values "
                           "(%s, 'compra', '2026-12-01', 10, 'USD', 1) returning precio_con_iva",
                           (a["est"],)).fetchone()[0] is True
