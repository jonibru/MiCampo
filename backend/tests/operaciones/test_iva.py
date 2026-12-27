"""IVA de insumos y gasoil (pedido del 26/12/2026; RN-01, RN-10, RB-18): se calcula al mostrarlo y nunca está sumado.

El ejemplo aprobado: herbicida por US$ 2.100 y fertilizante por US$ 1.800 son US$ 3.900, más 441 (21%) y 189 (10,5%).
"""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones import combustible as comb
from micampo.operaciones import compras as com
from micampo.operaciones import gastos as g
from micampo.operaciones import iva
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p

HOY = date(2026, 12, 3)
MES = (date(2026, 11, 1), date(2026, 12, 31))


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    e = crear_establecimiento(admin, "IVA")
    e["soja"] = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with como(pool, e) as conn:
        iva.fijar_muestra_iva(conn, True)
        e["glifo"] = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        e["urea"] = p.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="0.5")
        e["propia"] = p.crear_producto(conn, nombre="Soja Uso Propio", categoria="semilla", unidad="bolsa",
                                       precio_usd="10", cultivo_id=e["soja"], kg_por_bolsa="40")
    return e


def comprar(conn, *items, moneda="USD", con_iva=None):
    return com.obtener_compra(conn, com.cargar_compra(conn, com.preparar_compra(
        hoy=HOY, fecha=HOY, moneda=moneda, con_iva=con_iva,
        items=[com.preparar_item(n, i[0], None, i[1], i[2]) for n, i in enumerate(items)])))


def gasoil(conn, tipo="compra", **kw):
    return comb.obtener_combustible(conn, comb.cargar_combustible(conn, comb.preparar_combustible(
        hoy=HOY, tipo=tipo, fecha=HOY, litros="1000", **kw)))


def lineas(x):
    return [(str(l.alicuota.normalize()), l.base_usd, l.iva_usd) for l in x.lineas]


DOS = [("21", D("2100.00"), D("441.00")), ("10.5", D("1800.00"), D("189.00"))]


def test_la_compra_separa_las_dos_alicuotas(pool, est):
    with como(pool, est) as conn:
        c = comprar(conn, (est["glifo"], "420", "5"), (est["urea"], "3000", "0.6"))
    assert c.total_usd == D("3900.00")                                   # el costo no cambia
    assert lineas(c.iva) == DOS
    assert c.total_usd + c.iva.sumar("iva_usd") == D("4530.00")


def test_la_semilla_de_uso_propio_no_lleva(pool, est):
    with como(pool, est) as conn:
        c = comprar(conn, (est["propia"], "10", "10"))
        assert (c.total_usd, c.iva.lineas) == (D("100.00"), ())
        con = comprar(conn, (est["propia"], "10", "10"), con_iva=True)
    assert (con.total_usd, con.items[0].precio_con_iva) == (D("100.00"), None)


@pytest.mark.parametrize("cantidad,precio", [("400", "5"), ("30000", "0.5"), ("7", "3.33"), ("5000", "0.03055")])
def test_con_iva_incluido_se_guarda_el_costo_sin_iva_y_el_total_da_lo_que_se_dijo(pool, est, cantidad, precio):
    """Nunca se suma otra vez, y no se pierden centavos aunque el precio sin IVA se guarde con 8 decimales."""
    with como(pool, est) as conn:
        c = comprar(conn, (est["glifo"], cantidad, precio), con_iva=True)
    [i] = c.items
    assert i.precio_unitario == (D(precio) / D("1.21")).quantize(D("0.00000001"))
    assert i.precio_con_iva == D(precio)
    assert i.precio_promedio_usd == i.precio_unitario.quantize(D("0.0001"))    # la referencia, sin IVA (RN-04)
    dicho = (D(cantidad) * D(precio)).quantize(D("0.01"))
    assert c.total_usd + c.iva.sumar("iva_usd") == dicho
    assert c.total_usd == (D(cantidad) * i.precio_unitario).quantize(D("0.01"))


def test_cada_producto_con_su_alicuota_si_el_precio_es_con_iva(pool, est):
    with como(pool, est) as conn:
        c = comprar(conn, (est["glifo"], "100", "121"), (est["urea"], "100", "110.5"), con_iva=True)
    assert [i.precio_unitario for i in c.items] == [D("100.0000"), D("100.0000")]
    assert [x[1:] for x in lineas(c.iva)] == [(D("10000.00"), D("2100.00")), (D("10000.00"), D("1050.00"))]


def test_en_pesos_el_iva_va_en_las_dos_monedas(pool, est):
    with como(pool, est) as conn:
        c = comprar(conn, (est["glifo"], "10", "121000"), moneda="ARS", con_iva=True)
    [l] = c.iva.lineas
    assert (l.base_ars, l.iva_ars, l.base_usd, l.iva_usd) == (D("1000000.00"), D("210000.00"), D("1000.00"), D("210.00"))
    assert c.monto_ars == D("1000000.00")


def test_un_renglon_sin_precio_no_suma_iva(pool, est):
    with como(pool, est) as conn:
        nuevo = p.crear_producto(conn, nombre="Sin precio", categoria="herbicida", unidad="l")
        assert comprar(conn, (nuevo, "10", None)).iva.lineas == ()
        # Y el que se valúa al de referencia, sí: es el costo que se muestra.
        assert lineas(comprar(conn, (est["glifo"], "10", None)).iva) == [("21", D("40.00"), D("8.40"))]


@pytest.mark.parametrize("dicho,base,impuesto", [(None, "1000.00", "210.00"), (True, "1000.00", "210.00"),
                                                (False, "1210.00", "254.10")])
def test_el_gasoil_viene_con_el_iva_adentro_salvo_que_se_diga(pool, est, dicho, base, impuesto):
    with como(pool, est) as conn:
        c = gasoil(conn, moneda="USD", precio_litro="1.21", con_iva=dicho)
    assert c.total_usd == D("1210.00")                                   # se guarda como se dijo
    assert lineas(c.iva) == [("21", D(base), D(impuesto))]


def test_el_gasoil_con_iva_suma_justo_lo_que_se_pago(pool, est):
    with como(pool, est) as conn:
        [l] = gasoil(conn, moneda="ARS", total="1000001").iva.lineas
    assert l.base_ars + l.iva_ars == D("1000001") and l.base_usd + l.iva_usd == D("1000.00")


def test_lo_que_trajeron_y_lo_que_no_tiene_precio_no_llevan_iva(pool, est, admin):
    """Una entrega de antes puede tener precio: contarla sería repetir el IVA de la compra."""
    with como(pool, est) as conn:
        assert gasoil(conn).iva is None
        entrega = gasoil(conn, tipo="compra_entregada", moneda="USD", precio_litro="1").id
    admin.execute("update combustible set tipo = 'entrega' where id = %s", (entrega,))
    with como(pool, est) as conn:
        assert comb.obtener_combustible(conn, entrega).iva is None


def aplicar(conn, e, lote, *insumos, fecha=date(2026, 11, 20), tipo="fertilizacion"):
    return lab.obtener_labor(conn, lab.cargar_labor(conn, lab.preparar_labor(
        hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=fecha, ha="100", contratado=True, precio_ha_declarado="7",
        insumos=[lab.preparar_insumo(n, prod, None, u, d) for n, (prod, u, d) in enumerate(insumos)])))


def test_el_gasto_lleva_aparte_el_iva_de_lo_aplicado_y_no_el_de_lo_comprado(pool, est):
    """Lo comprado no toca el lote hasta aplicarlo; los servicios no llevan; el total queda como siempre."""
    with como(pool, est) as conn:
        comprar(conn, (est["glifo"], "9000", "4"))
        gasoil(conn, moneda="USD", precio_litro="1")
        assert g.gasto_periodo(conn, *MES).iva.lineas == ()
        labor = aplicar(conn, est, est["lote"], (est["glifo"], "l", "2"), (est["urea"], "kg", "100"))
        # 200 l a US$ 4 y 10.000 kg a US$ 0,5; el servicio, 100 ha a US$ 7.
        esperado = [("21", D("800.00"), D("168.00")), ("10.5", D("5000.00"), D("525.00"))]
        assert (labor.costos.costo_total_usd, lineas(labor.costos.iva)) == (D("6500.00"), esperado)
        [ciclo] = g.gasto_lote(conn, est["lote"])
        periodo = g.gasto_periodo(conn, *MES)
        todo = g.gasto_establecimiento(conn, 2026)
        assert [x.total_usd for x in (ciclo, periodo, todo)] == [D("6500.00")] * 3
        assert [lineas(x.iva) for x in (ciclo, periodo, todo)] == [esperado] * 3
        # Anulada, no cuenta (RN-09).
        lab.anular_labor(conn, labor.id)
        assert g.gasto_periodo(conn, *MES).iva.lineas == ()


def test_el_iva_del_total_no_depende_de_como_se_agrupe(pool, est):
    """Se redondea una vez sobre la suma: la campaña, el período y el establecimiento dan lo mismo."""
    from micampo.operaciones import campos
    with como(pool, est) as conn:
        otro = campos.crear_lote(conn, est["campo"], "Lote 2", "100")
        for lote in (est["lote"], otro):
            lab.cargar_labor(conn, lab.preparar_labor(
                hoy=HOY, lote_id=lote, tipo_labor="siembra", fecha=date(2026, 11, 10), ha="100", cultivo_id=est["soja"],
                contratado=True, precio_ha_declarado="7",
                insumos=[lab.preparar_insumo(0, est["glifo"], None, "l", "0.0103")]))
        campana = g.gasto_campana(conn, est["soja"], 2026)
        ivas = [lineas(x.iva) for x in (campana, g.gasto_periodo(conn, *MES), g.gasto_establecimiento(conn, 2026))]
    assert ivas[0] == ivas[1] == ivas[2] and len(campana.ciclos) == 2
    [(_, base, impuesto)] = ivas[0]
    assert base == campana.insumos_usd and impuesto == (base * D("0.21")).quantize(D("0.01"))


def test_prenderlo_y_apagarlo_no_cambia_ningun_costo_guardado(pool, est, admin):
    def guardado():
        return [admin.execute(f"select to_jsonb(t) from {t} t where establecimiento_id = %s order by id",
                              (est["est"],)).fetchall() for t in ("compra", "compra_item", "labor", "labor_insumo",
                                                                  "movimiento_stock", "combustible", "producto")]
    with como(pool, est) as conn:
        compra = comprar(conn, (est["glifo"], "10", "5"), con_iva=True).id
        gas = gasoil(conn, moneda="USD", precio_litro="1").id
        labor = aplicar(conn, est, est["lote"], (est["glifo"], "l", "2")).id
    antes = guardado()
    with como(pool, est) as conn:
        assert iva.fijar_muestra_iva(conn, False) is False
        # Apagado no aparece en ningún lado.
        assert com.obtener_compra(conn, compra).iva is None
        assert comb.obtener_combustible(conn, gas).iva is None
        assert lab.obtener_labor(conn, labor).costos.iva is None
        assert g.gasto_periodo(conn, *MES).iva is None and g.gasto_establecimiento(conn, 2026).iva is None
        assert g.gasto_lote(conn, est["lote"])[0].iva is None
        iva.fijar_muestra_iva(conn, True)
        assert com.obtener_compra(conn, compra).iva.sumar("iva_usd") > 0
    assert guardado() == antes


def test_el_encargado_no_lo_cambia_y_lo_ve_solo_si_ve_costos(pool, est, admin):
    with pytest.raises(SinPermiso, match="Solo el dueño"):
        with como(pool, est, "encargado") as conn:
            iva.fijar_muestra_iva(conn, False)
    with como(pool, est, "encargado") as conn:
        # Lo que dijo se guarda bien aunque no vea nada.
        c = comprar(conn, (est["glifo"], "10", "12.1"), con_iva=True)
        assert (iva.muestra_iva(conn), iva.iva_prendido(conn), c.iva) == (False, True, None)
        assert c.items[0].precio_unitario == D("10.0000")
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    with como(pool, est, "encargado") as conn:
        assert com.obtener_compra(conn, c.id).iva.sumar("iva_usd") == D("21.00")


@pytest.mark.parametrize("valor", [None, "true", 1])
def test_datos_invalidos(pool, est, valor):
    with como(pool, est) as conn:
        with pytest.raises(ErrorValidacion):
            iva.fijar_muestra_iva(conn, valor)
    if valor is not None:
        with pytest.raises(ErrorValidacion, match="con IVA o sin IVA"):
            com.preparar_compra(hoy=HOY, fecha=HOY, moneda=None, items=[object()], con_iva=valor)
        with pytest.raises(ErrorValidacion, match="con IVA o sin IVA"):
            comb.preparar_combustible(hoy=HOY, tipo="compra", fecha=HOY, litros="1", con_iva=valor)
