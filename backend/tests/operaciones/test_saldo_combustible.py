"""El saldo de gasoil a favor: lo comprado menos lo que trajeron (RF-45, decisión del 23/12/2026; RN-09, RN-32)."""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import combustible as op
from micampo.operaciones.autoria import quien_cargo

HOY = date(2026, 12, 23)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Saldo de gasoil")


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def cargar(conn, tipo, dia, litros, **kw):
    return op.cargar_combustible(conn, op.preparar_combustible(hoy=HOY, tipo=tipo, fecha=date(2026, 12, dia),
                                                               litros=litros, **kw))


def saldos(conn):
    """De la carga más vieja a la más nueva."""
    return [int(c.saldo) for c in reversed(op.listar_combustible(conn, date(2026, 12, 1), HOY))]


def resumen(conn):
    s = op.saldo_combustible(conn)
    return tuple(int(x) for x in (s.a_favor, s.comprado, s.traido, s.tope)) + (s.nivel,)


def test_sin_cargas_es_cero(pool, est):
    with como(pool, est) as conn:
        assert resumen(conn) == (0, 0, 0, 0, 0)


def test_la_victoria(pool, est):
    """60.000 comprados y 15.000 traídos: quedan 45.000 y el camión a tres cuartos."""
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "60000")
        cargar(conn, "entrega", 5, "15000")
        assert resumen(conn) == (45000, 60000, 15000, 60000, 75)


def test_el_camion_se_llena_de_nuevo_con_cada_compra(pool, est):
    """El tope es lo que había a favor después de la última compra, no todo lo comprado desde siempre."""
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "5000")
        cargar(conn, "entrega", 2, "4000")
        assert resumen(conn) == (1000, 5000, 4000, 5000, 20)
        cargar(conn, "compra", 3, "3000")
        assert resumen(conn) == (4000, 8000, 4000, 4000, 100)
        cargar(conn, "entrega", 4, "3999")
        assert resumen(conn) == (1, 8000, 7999, 4000, 1)               # queda algo: no se ve vacío
        cargar(conn, "entrega", 5, "1")
        assert resumen(conn) == (0, 8000, 8000, 4000, 0)


def test_el_saldo_corrido_va_por_fecha_y_no_por_orden_de_carga(pool, est):
    """La compra se cargó después, con su fecha: las entregas posteriores se descuentan de ella."""
    with como(pool, est) as conn:
        cargar(conn, "entrega", 5, "1000")
        assert (saldos(conn), resumen(conn)) == ([-1000], (-1000, 0, 1000, 0, 0))
        cargar(conn, "compra", 1, "5000")
        assert (saldos(conn), resumen(conn)) == ([5000, 4000], (4000, 5000, 1000, 5000, 80))


def test_comprado_y_traido_no_mueve_el_saldo_ni_el_tope(pool, est):
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "5000")
        cargar(conn, "entrega", 2, "2500")
        cargar(conn, "compra_entregada", 3, "800")
        assert saldos(conn) == [5000, 2500, 2500]
        assert resumen(conn) == (2500, 5800, 3300, 5000, 50)


def test_una_compra_que_no_cubre_lo_que_ya_trajeron(pool, est):
    with como(pool, est) as conn:
        cargar(conn, "entrega", 1, "3000")
        cargar(conn, "compra", 2, "1000")
        assert (saldos(conn), resumen(conn)) == ([-3000, -2000], (-2000, 1000, 3000, -2000, 0))


def test_anular_devuelve_el_saldo(pool, est):
    """RN-09: la anulada no cuenta, y las de después se recalculan solas."""
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "5000")
        entrega = cargar(conn, "entrega", 2, "2000")
        cargar(conn, "entrega", 3, "500")
        assert saldos(conn) == [5000, 3000, 2500]
        op.anular_combustible(conn, entrega)
        assert (saldos(conn), resumen(conn)[0]) == ([5000, 4500], 4500)
        [anulada] = op.combustible_por_id(conn, [entrega])
        assert (anulada.tipo, anulada.saldo) == ("entrega", None)


def test_el_saldo_no_depende_del_periodo(pool, est):
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "5000")
        cargar(conn, "entrega", 10, "2000")
        [c] = op.listar_combustible(conn, date(2026, 12, 5), HOY)
        assert c.saldo == 3000


def test_el_gasoil_de_otro_establecimiento_no_cuenta(pool, admin, est):
    """RNF-16."""
    otro = crear_establecimiento(admin, "Otro saldo de gasoil")
    with como(pool, otro) as conn:
        cargar(conn, "compra", 1, "9000")
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "100")
        assert (saldos(conn), resumen(conn)[0]) == ([100], 100)


def test_el_encargado_ve_el_mismo_saldo(pool, est):
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "5000")
    with como(pool, est, "encargado") as conn:
        cargar(conn, "entrega", 2, "1000")
        assert resumen(conn) == (4000, 5000, 1000, 5000, 80)


def test_decimales(pool, est):
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "1000.50")
        cargar(conn, "entrega", 2, "0.25")
        assert op.saldo_combustible(conn).a_favor == D("1000.25")


@pytest.mark.parametrize("kw, campo", [
    ({"tipo": None}, "tipo"), ({"tipo": "otro"}, "tipo"),
    ({"tipo": "entrega", "precio_litro": "10"}, "precio_litro"), ({"tipo": "entrega", "total": "10"}, "precio_litro"),
])
def test_lo_que_no_va(kw, campo):
    with pytest.raises(ErrorValidacion) as e:
        op.preparar_combustible(**{"hoy": HOY, "fecha": HOY, "litros": "10", **kw})
    assert e.value.campo == campo


def test_un_proveedor_en_blanco_va_nulo():
    d = op.preparar_combustible(hoy=HOY, tipo="compra", fecha=HOY, litros="10", proveedor=" \u200b ")
    assert d.proveedor is None


def test_quien_cargo_dice_si_fue_compra_o_entrega(pool, est):
    with como(pool, est) as conn:
        cargar(conn, "compra", 1, "5000")
        cargar(conn, "entrega", 2, "2000")
        assert [a.que for a in quien_cargo(conn, date(2026, 12, 1), HOY, tipo="gasoil")] == [
            "Gasoil que trajeron, 2000 litros", "Compra de gasoil, 5000 litros"]
