"""Operación de compras de insumos (RF-04, RF-05, RN-01, RN-04, RN-09, RN-16, RB-19, RB-29, RNF-16)."""
import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import compras as op
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

HOY = date(2026, 12, 3)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Compras")
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48")
        datos["urea"] = prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg")
    return datos


def como(pool, est, quien="dueno"):
    return transaccion(pool, est[quien], est["est"], "panel")


def compra(items, moneda=None, fecha=HOY, proveedor=None):
    return op.preparar_compra(hoy=HOY, fecha=fecha, moneda=moneda, proveedor=proveedor,
                              items=[op.preparar_item(n, *i) for n, i in enumerate(items)])


def stock_y_promedio(admin, producto):
    return admin.execute("select coalesce(s.stock, 0), p.precio_promedio_usd from producto p "
                         "left join stock_producto s on s.producto_id = p.id where p.id = %s", (producto,)).fetchone()


def test_rf04_rf05_la_compra_suma_stock_y_el_precio_actualiza_el_promedio(pool, admin, est):
    with como(pool, est) as conn:
        op.cargar_compra(conn, compra([(est["glifo"], None, 100, "5")]))
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("100.000"), Decimal("5.0000"))   # stock en 0: el precio
    with como(pool, est) as conn:
        c = op.cargar_compra(conn, compra([(est["glifo"], None, 100, "7")], proveedor="La cooperativa"))
        cargada = op.obtener_compra(conn, c)
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("200.000"), Decimal("7.0000"))   # el último
    assert (cargada.total_usd, cargada.moneda, cargada.proveedor, cargada.origen) == (
        Decimal("700.00"), "USD", "La cooperativa", "panel")
    assert cargada.items[0].producto == "Glifosato 48%" and cargada.items[0].stock == Decimal("200.000")


def test_rn04_sin_precio_suma_stock_y_el_promedio_no_cambia(pool, admin, est):
    with como(pool, est) as conn:
        op.cargar_compra(conn, compra([(est["glifo"], None, 50, None)]))
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("50.000"), Decimal("4.0000"))


def test_rn01_en_pesos_guarda_dolares_con_el_original_y_el_tipo_de_cambio(pool, admin, est):
    with como(pool, est) as conn:
        c = op.obtener_compra(conn, op.cargar_compra(conn, compra([(est["glifo"], None, 10, "5000")], moneda="ARS")))
    assert (c.moneda, c.tipo_cambio, c.monto_ars, c.total_usd) == ("ARS", Decimal("1000.0000"), Decimal("50000.00"),
                                                                    Decimal("50.00"))
    assert c.items[0].precio_unitario_usd == Decimal("5.0000")


def test_rn01_en_dolares_con_el_original_en_pesos_no_cambia_nada_mas(pool, admin, est):
    """La misma compra con y sin el dato de la factura: iguales el total, el precio, el stock y el de referencia."""
    original = op.MontoOriginal(Decimal("1210000"), Decimal("1624"))
    datos = compra([(est["glifo"], None, 100, "5")])
    vistas = []
    for d in (datos, replace(datos, original=original)):
        with como(pool, est) as conn:
            revisada, _ = op.revisar_compra(conn, d)
            c = op.obtener_compra(conn, op.cargar_compra(conn, d))
            assert revisada.original == c.original == d.original
            vistas.append((c.moneda, c.tipo_cambio, c.monto_ars, c.total_usd, c.items))
            op.anular_compra(conn, c.id)
            [anulada] = op.compras_por_id(conn, [c.id])
            assert anulada.original == d.original
    assert vistas[0] == vistas[1] and vistas[0][:4] == ("USD", None, None, Decimal("500.00"))


def test_varios_productos_en_una_compra(pool, admin, est):
    with como(pool, est) as conn:
        c = op.obtener_compra(conn, op.cargar_compra(conn, compra([(est["glifo"], None, 20, "4"),
                                                                    (est["urea"], None, 1000, "0.6")])))
    assert [(i.producto, i.cantidad) for i in c.items] == [("Glifosato 48%", Decimal("20.000")),
                                                           ("Urea", Decimal("1000.000"))]
    assert c.total_usd == Decimal("680.00")
    assert stock_y_promedio(admin, est["urea"]) == (Decimal("1000.000"), Decimal("0.6000"))  # estaba pendiente


def test_rb19_un_producto_del_catalogo_se_agrega_al_cargar(pool, admin, est):
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                        "values (%s, %s, 'herbicida', 'l', 8) returning id",
                        (codigo_libre(admin, "herbicida"), f"Zqcompra{uuid.uuid4().hex[:6]}")).fetchone()[0]
    with como(pool, est) as conn:
        op.cargar_compra(conn, compra([(None, cat, 10, None)]))
    producto = admin.execute("select id from producto where catalogo_id = %s and establecimiento_id = %s",
                             (cat, est["est"])).fetchone()[0]
    assert stock_y_promedio(admin, producto) == (Decimal("10.000"), Decimal("8.0000"))


def test_rb29_revisar_avisa_un_precio_cinco_veces_fuera_del_promedio_y_no_guarda(pool, admin, est):
    with como(pool, est) as conn:
        c, avisos = op.revisar_compra(conn, compra([(est["glifo"], None, 10, "25"), (est["urea"], None, 5, "1")]))
    assert [(a.producto, a.texto) for a in avisos] == [
        ("Glifosato 48%", "Glifosato 48%: ¿US$ 25,00 por litro? El promedio es US$ 4,00.")]
    assert c.total_usd == Decimal("255.00")
    assert stock_y_promedio(admin, est["glifo"]) == (0, Decimal("4.0000"))      # nada quedó guardado
    with como(pool, est) as conn:
        _, avisos = op.revisar_compra(conn, compra([(est["glifo"], None, 10, "15")]))
        assert avisos == []
        # En pesos se compara en dólares: 25.000 pesos a 1000 son US$ 25.
        _, avisos = op.revisar_compra(conn, compra([(est["glifo"], None, 10, "25000")], moneda="ARS"))
        assert len(avisos) == 1


@pytest.mark.parametrize(("items", "kw", "campo"), [
    ([], {}, "items"),
    ([(uuid.uuid4(), None, 0, None)], {}, "items.0.cantidad"),
    ([(uuid.uuid4(), None, -3, None)], {}, "items.0.cantidad"),
    ([(uuid.uuid4(), None, 5, "-1")], {}, "items.0.precio_unitario"),
    ([(None, None, 5, None)], {}, "items.0.producto"),
    ([(uuid.uuid4(), None, 5, None)], {"moneda": "EUR"}, "moneda"),
    ([(uuid.uuid4(), None, 5, None)], {"fecha": date(2026, 12, 4)}, "fecha"),
])
def test_datos_invalidos(items, kw, campo):
    with pytest.raises(ErrorValidacion) as e:
        compra(items, **kw)
    assert e.value.campo == campo


def test_anular_revierte_el_stock_y_recalcula_el_promedio(pool, admin, est):
    with como(pool, est) as conn:
        op.cargar_compra(conn, compra([(est["glifo"], None, 100, "5")]))
        c = op.cargar_compra(conn, compra([(est["glifo"], None, 100, "7")]))
    with como(pool, est) as conn:
        op.anular_compra(conn, c, "repetida")
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("100.000"), Decimal("5.0000"))
    assert admin.execute("select anulada_por, motivo_anulacion from compra where id = %s", (c,)).fetchone() == (
        est["dueno"], "repetida")
    with como(pool, est) as conn, pytest.raises(NoExiste):
        op.anular_compra(conn, c)


def test_el_encargado_sin_costos_carga_con_precio_y_solo_anula_las_suyas(pool, admin, est):
    with como(pool, est, "encargado") as conn:
        propia = op.cargar_compra(conn, compra([(est["glifo"], None, 10, "5")]))
    with como(pool, est) as conn:
        del_dueno = op.cargar_compra(conn, compra([(est["glifo"], None, 10, None)]))
    with pytest.raises(SinPermiso):
        with como(pool, est, "encargado") as conn:
            op.anular_compra(conn, del_dueno)
    with como(pool, est, "encargado") as conn:
        op.anular_compra(conn, propia)
    assert admin.execute("select count(*) from compra where establecimiento_id = %s and anulada_en is null",
                         (est["est"],)).fetchone()[0] == 1


def test_no_se_compra_un_producto_de_otro_establecimiento(pool, admin, est):
    otro = crear_establecimiento(admin, "Compras, otro")
    with pytest.raises(NoExiste):
        with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
            op.cargar_compra(conn, compra([(est["glifo"], None, 10, None)]))
    with pytest.raises(NoExiste):          # tampoco la ve ni la anula
        with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
            c = None
            with como(pool, est) as c_conn:
                c = op.cargar_compra(c_conn, compra([(est["glifo"], None, 10, None)]))
            op.anular_compra(conn, c)
    assert stock_y_promedio(admin, est["glifo"])[0] == Decimal("10.000")
