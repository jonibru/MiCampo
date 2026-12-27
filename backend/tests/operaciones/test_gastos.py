"""Gasto por lote, ciclo y campaña (RN-10, RN-15, RN-18, RN-20, RF-39, RB-18, HU-08; decisiones del 15/12/2026).

- El gasto de un ciclo son sus costos de producción: labores (servicio + insumos, con el costo guardado al cargarlas)
  y embolsado. Las anuladas no cuentan. Las de costo incompleto suman lo que tienen y se cuentan aparte.
- El desmonte es gasto del establecimiento (RN-18): no suma al lote; se informa aparte.
- Sin filtro, el gasto del lote es el de su ciclo en curso o, si no tiene, el del último cerrado.
- La campaña es grano + año agrícola: no se suman granos distintos.
- Solo dueño o encargado con costos habilitados.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento, labor_vieja_con_temporales
from micampo.db import crear_pool, transaccion
from micampo.operaciones import SinPermiso
from micampo.operaciones import campos as c
from micampo.operaciones import desmontes as des
from micampo.operaciones import gastos as g
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p

HOY = date(2026, 12, 3)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def labor(conn, lote, tipo, fecha, ha, **kw):
    return lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=fecha, ha=ha,
                                                     **kw))


def cultivo(admin, nombre):
    return admin.execute("select id from cultivo where nombre = %s", (nombre,)).fetchone()[0]


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Lote 1 (100 ha limpias, 20 de monte):
    - Soja 2025/26: siembra 10/11/2025 (100 ha a US$ 8) y embolsado US$ 150; cerrado el 10/4/2026.
    - Desmonte de 5 ha a US$ 100 el 10/5/2026 (el lote queda con 105 ha limpias).
    - Soja 2026/27: siembra 15/11 (100 ha a US$ 10 = 1000), mosquito 20/11 (100 ha a US$ 5 = 500, más glifosato
      2 l/ha a US$ 4 = 800), disco 25/11 sin precio (incompleto) y una fertilización de US$ 700 anulada.
    Lote 2 (50 ha): Soja 2026/27, siembra 20/11 (50 ha a US$ 10 = 500).
    Lote 3 (30 ha): Maíz 2026/27, siembra 22/11 (30 ha a US$ 20 = 600)."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Gastos")
    soja, maiz = cultivo(admin, "Soja"), cultivo(admin, "Maíz")
    e["soja"], e["maiz"] = soja, maiz
    with como(pool, e) as conn:
        labor(conn, e["lote"], "siembra", date(2025, 11, 10), "100", cultivo_id=soja, contratado=True,
              precio_ha_declarado="8")
        e["ciclo_viejo"] = lab.cerrar_lote(conn, e["lote"], date(2026, 4, 10), HOY)
        e["desmonte"] = des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=e["lote"], fecha=date(2026, 5, 10), ha="5", importe="100", por="ha", moneda="USD"))
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        e["siembra"] = labor(conn, e["lote"], "siembra", date(2026, 11, 15), "100", cultivo_id=soja, contratado=True,
                             precio_ha_declarado="10")
        labor(conn, e["lote"], "pulverizacion_mosquito", date(2026, 11, 20), "100", contratado=True,
              precio_ha_declarado="5", insumos=[lab.preparar_insumo(0, glifo, None, "l", "2")])
        e["disco"] = labor(conn, e["lote"], "disco", date(2026, 11, 25), "100")
        anulada = labor(conn, e["lote"], "fertilizacion", date(2026, 11, 26), "100", contratado=True,
                        precio_ha_declarado="7")
        lab.anular_labor(conn, anulada)
        e["lote2"] = c.crear_lote(conn, e["campo"], "Lote 2", "50")
        labor(conn, e["lote2"], "siembra", date(2026, 11, 20), "50", cultivo_id=soja, contratado=True,
              precio_ha_declarado="10")
        e["lote3"] = c.crear_lote(conn, e["campo"], "Lote 3", "30")
        labor(conn, e["lote3"], "siembra", date(2026, 11, 22), "30", cultivo_id=maiz, contratado=True,
              precio_ha_declarado="20")
    admin.execute("insert into cosecha (establecimiento_id, ciclo_id, fecha, kg, destino, costo_embolsado_usd, "
                  "creado_por, origen) values (%s, %s, '2026-04-05', 300000, 'bolson', 150, %s, 'panel')",
                  (e["est"], e["ciclo_viejo"], e["dueno"]))
    return e


def test_gasto_del_lote_es_el_del_ciclo_en_curso(pool, est):
    """Servicio + insumos de las labores vigentes; la anulada no cuenta; el disco sin precio se cuenta aparte."""
    with como(pool, est) as conn:
        [ciclo] = g.gasto_lote(conn, est["lote"])
    assert (ciclo.ciclo, ciclo.estado, ciclo.lote, ciclo.campo) == ("Soja 2026/27", "abierto", "Lote 1", "Campo")
    assert (ciclo.servicios_usd, ciclo.insumos_usd, ciclo.embolsado_usd) == (Decimal("1500.00"), Decimal("800.00"),
                                                                           Decimal("0"))
    assert ciclo.total_usd == Decimal("2300.00")
    assert (ciclo.labores, ciclo.incompletas) == (3, 1)
    assert ciclo.ha_limpias == Decimal("105.00")
    assert ciclo.total_ha_usd == Decimal("21.90")                     # 2300 / 105, redondeado
    assert [(r.nombre, r.labores, r.total_usd) for r in ciclo.por_labor] == [
        ("Pulverización con mosquito", 1, Decimal("1300.00")), ("Siembra", 1, Decimal("1000.00")),
        ("Disco desencontrado", 1, Decimal("0"))]
    assert all(isinstance(x, Decimal) for x in (ciclo.total_usd, ciclo.servicios_usd, ciclo.insumos_usd))


def test_el_desmonte_va_aparte_y_no_suma(pool, est):
    """RN-18: el desmonte es gasto del establecimiento. Se informa con el ciclo para el que se hizo (desde el cierre
    del anterior), pero no entra en el total."""
    with como(pool, est) as conn:
        [ciclo] = g.gasto_lote(conn, est["lote"])
        [viejo] = g.gasto_lote(conn, est["lote"], campana_anio=2025)
    assert [(d.id, d.fecha, d.ha, d.costo_usd) for d in ciclo.desmontes] == [
        (est["desmonte"], date(2026, 5, 10), Decimal("5.00"), Decimal("500.00"))]
    assert ciclo.total_usd == Decimal("2300.00")
    assert viejo.desmontes == []


def test_el_ciclo_cerrado_suma_el_embolsado(pool, est):
    """RN-20: el embolsado de la cosecha es costo del ciclo."""
    with como(pool, est) as conn:
        [viejo] = g.gasto_lote(conn, est["lote"], campana_anio=2025)
    assert (viejo.ciclo, viejo.estado, viejo.fecha_cierre) == ("Soja 2025/26", "cerrado", date(2026, 4, 10))
    assert (viejo.servicios_usd, viejo.embolsado_usd, viejo.total_usd) == (Decimal("800.00"), Decimal("150.00"),
                                                                           Decimal("950.00"))


def test_sin_ciclo_en_curso_es_el_ultimo_cerrado(pool, est):
    with como(pool, est) as conn:
        cerrado = g.gasto_lote(conn, est["lote"], campana_anio=2026)[0].ciclo_id
        lab.cerrar_lote(conn, est["lote"], date(2026, 12, 1), HOY)
        [ciclo] = g.gasto_lote(conn, est["lote"])
    assert (ciclo.ciclo_id, ciclo.estado) == (cerrado, "cerrado")


def test_un_lote_sin_ciclos_no_tiene_gasto(pool, est):
    with como(pool, est) as conn:
        vacio = c.crear_lote(conn, est["campo"], "Lote vacío", "10")
        assert g.gasto_lote(conn, vacio) == []


def test_filtro_por_cultivo(pool, est):
    with como(pool, est) as conn:
        assert g.gasto_lote(conn, est["lote"], cultivo_id=est["maiz"]) == []
        assert [x.ciclo for x in g.gasto_lote(conn, est["lote"], cultivo_id=est["soja"])] == ["Soja 2026/27",
                                                                                             "Soja 2025/26"]


def test_gasto_de_la_campana_suma_los_lotes_de_ese_grano(pool, est):
    """RF-39: la campaña es grano + año agrícola. El maíz no entra en la soja."""
    with como(pool, est) as conn:
        soja = g.gasto_campana(conn, est["soja"], 2026)
        maiz = g.gasto_campana(conn, est["maiz"], 2026)
    assert soja.nombre == "Soja 2026/27"
    assert [x.lote for x in soja.ciclos] == ["Lote 1", "Lote 2"]
    assert soja.total_usd == Decimal("2800.00")                        # 2300 + 500
    assert soja.ha_limpias == Decimal("155.00")
    assert soja.total_ha_usd == Decimal("18.06")                        # 2800 / 155
    assert (soja.labores, soja.incompletas) == (4, 1)
    assert [(r.nombre, r.total_usd) for r in soja.por_labor] == [
        ("Siembra", Decimal("1500.00")), ("Pulverización con mosquito", Decimal("1300.00")), ("Disco desencontrado", Decimal("0"))]
    assert (maiz.nombre, maiz.total_usd) == ("Maíz 2026/27", Decimal("600.00"))


def test_cultivos_de_una_campana(pool, est):
    with como(pool, est) as conn:
        assert [n for _i, n in g.cultivos_de_la_campana(conn, 2026)] == ["Maíz", "Soja"]
        assert [n for _i, n in g.cultivos_de_la_campana(conn, 2025)] == ["Soja"]


@pytest.mark.parametrize("visibilidad, ve", [("sin_costos", False), ("costos", True), ("todo", True)])
def test_permisos_por_rol(pool, admin, est, visibilidad, ve):
    """RB-18, HU-08: el encargado ve el gasto solo si el dueño le habilitó los costos."""
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
    if ve:
        with como(pool, est, "encargado") as conn:
            assert g.gasto_lote(conn, est["lote"])[0].total_usd == Decimal("2300.00")
            assert g.gasto_campana(conn, est["soja"], 2026).total_usd == Decimal("2800.00")
        return
    for llamada in (lambda conn: g.gasto_lote(conn, est["lote"]), lambda conn: g.gasto_campana(conn, est["soja"], 2026)):
        with pytest.raises(SinPermiso):
            with como(pool, est, "encargado") as conn:
                llamada(conn)


def test_aislamiento_entre_establecimientos(pool, admin, est):
    otro = crear_establecimiento(admin, "Gastos vecino")
    with como(pool, otro) as conn:
        assert g.gasto_lote(conn, est["lote"]) == []
        vacia = g.gasto_campana(conn, est["soja"], 2026)
    assert (vacia.ciclos, vacia.total_usd, vacia.total_ha_usd) == ([], Decimal("0"), None)


# Costo por ha de cada labor (pedido del 15/12/2026) ---------------------------------------------------------------

def test_cada_labor_tiene_su_costo_por_ha(pool, est):
    """Sobre las ha limpias del ciclo o de la campaña, como el total."""
    with como(pool, est) as conn:
        [ciclo] = g.gasto_lote(conn, est["lote"])
        soja = g.gasto_campana(conn, est["soja"], 2026)
    assert [(r.nombre, r.total_ha_usd) for r in ciclo.por_labor] == [
        ("Pulverización con mosquito", Decimal("12.38")), ("Siembra", Decimal("9.52")), ("Disco desencontrado", Decimal("0.00"))]
    assert [(r.nombre, r.total_ha_usd) for r in soja.por_labor][0] == ("Siembra", Decimal("9.68"))   # 1500 / 155


# Qué le falta a cada labor con costo incompleto (mejora 2) --------------------------------------------------------

def test_las_incompletas_dicen_que_les_falta(pool, est):
    with como(pool, est) as conn:
        randap = p.crear_producto(conn, nombre="Randap", categoria="herbicida", unidad="l")     # sin precio
        pulv = labor(conn, est["lote"], "pulverizacion_mosquito", date(2026, 11, 28), "100", contratado=True,
                     precio_ha_declarado="5", insumos=[lab.preparar_insumo(0, randap, None, "l", "1")])
        [ciclo] = g.gasto_lote(conn, est["lote"])
        soja = g.gasto_campana(conn, est["soja"], 2026)
    assert ciclo.incompletas == 2
    assert [(x.labor_id, x.fecha, x.tipo_labor, x.lote, x.falta) for x in ciclo.pendientes] == [
        (est["disco"], date(2026, 11, 25), "Disco desencontrado", "Lote 1", ["el valor de referencia de Disco desencontrado"]),
        (pulv, date(2026, 11, 28), "Pulverización con mosquito", "Lote 1", ["el precio de Randap"])]
    assert [x.labor_id for x in soja.pendientes] == [est["disco"], pulv]


def test_carpida_y_otra_incompletas_dicen_que_les_falta(pool, admin, est):
    """Decisión del 17/12/2026: la carpida pide su valor de referencia; "otra", el costo; una carpida vieja con
    temporales sin pago ya no se completa con un valor de referencia: hay que anularla y cargarla de nuevo."""
    with como(pool, est) as conn:
        carpida = labor(conn, est["lote2"], "carpida", date(2026, 11, 26), "10")
        otra = labor(conn, est["lote2"], "otra", date(2026, 11, 27), "10", descripcion="juntar palos")
        ciclo = lab.obtener_labor(conn, carpida).ciclo_id
    vieja = labor_vieja_con_temporales(admin, est, ciclo, fecha="2026-11-28", ha=10, lote=est["lote2"])
    admin.execute("update carpida set pago_dia_usd = null where labor_id = %s", (vieja,))   # sin pago: incompleta
    admin.execute("update labor set costo_servicio_usd = null, costo_total_usd = 0, costo_total_ha_usd = 0, "
                  "costo_incompleto = true where id = %s", (vieja,))
    with como(pool, est) as conn:
        [ciclo] = g.gasto_lote(conn, est["lote2"])
    assert [(x.labor_id, x.falta) for x in ciclo.pendientes] == [
        (carpida, ["el valor de referencia de Carpida manual"]),
        (otra, ["el costo del servicio"]),
        (vieja, ["el costo del servicio (tiene temporales sin pago: anulala y cargala de nuevo)"])]


# Gasto del establecimiento en una campaña (mejora 1) --------------------------------------------------------------

def gasoil(conn, fecha, litros, precio):
    from micampo.operaciones import combustible as comb
    return comb.cargar_combustible(conn, comb.preparar_combustible(hoy=HOY, tipo="compra", fecha=fecha,
                                                                   litros=litros, precio_litro=precio, moneda="USD"))


def test_gasto_del_establecimiento_en_la_campana(pool, est):
    """Todos los granos de la campaña más los desmontes del año agrícola (1/5 al 30/4; RN-15, RN-18). Cada grano va aparte;
    el total los junta. El gasoil no suma: el precio de cada labor ya lo incluye (decisión del 21/12/2026)."""
    with como(pool, est) as conn:
        gasoil(conn, date(2026, 6, 1), "1000", "1")
        gasoil(conn, date(2026, 4, 30), "500", "1")                     # de la campaña anterior
        e = g.gasto_establecimiento(conn, 2026)
        anterior = g.gasto_establecimiento(conn, 2025)
    assert (e.nombre, e.desde, e.hasta) == ("2026/27", date(2026, 5, 1), date(2027, 4, 30))
    assert [(x.nombre, x.total_usd) for x in e.campanas] == [("Soja 2026/27", Decimal("2800.00")),
                                                             ("Maíz 2026/27", Decimal("600.00"))]
    assert e.produccion_usd == Decimal("3400.00")
    assert (e.desmontes_usd, e.desmontes_ha) == (Decimal("500.00"), Decimal("5.00"))
    assert e.total_usd == Decimal("3900.00")
    assert e.ha == Decimal("185.00")
    assert e.total_ha_usd == Decimal("18.38")                           # 3400 / 185: sin los desmontes
    assert e.incompletas == 1
    assert (anterior.total_usd, anterior.desmontes_usd) == (Decimal("950.00"), Decimal("0"))


def test_gasto_del_establecimiento_suma_los_lotes_en_preparacion(pool, est):
    """Un barbecho en un lote sin cultivo todavía es gasto de la campaña en que se hace."""
    with como(pool, est) as conn:
        lote4 = c.crear_lote(conn, est["campo"], "Lote 4", "40")
        labor(conn, lote4, "pulverizacion_mosquito", date(2026, 11, 30), "40", contratado=True,
              precio_ha_declarado="5")
        e = g.gasto_establecimiento(conn, 2026)
    assert [(x.lote, x.total_usd) for x in e.en_preparacion] == [("Lote 4", Decimal("200.00"))]
    assert e.produccion_usd == Decimal("3600.00")
    assert (e.ha, e.total_ha_usd) == (Decimal("185.00"), Decimal("18.38"))   # 3400 / 185: el barbecho va aparte


# Gasto de un período (logs: «los costos de este mes del lote molino») ---------------------------------------------

def test_gasto_de_un_lote_en_un_periodo(pool, est):
    with como(pool, est) as conn:
        noviembre = g.gasto_periodo(conn, date(2026, 11, 1), date(2026, 11, 30), lote_ids=[est["lote"]])
        diciembre = g.gasto_periodo(conn, date(2026, 12, 1), date(2026, 12, 3), lote_ids=[est["lote"]])
    assert noviembre.total_usd == Decimal("2300.00")
    assert (noviembre.ha, noviembre.total_ha_usd) == (Decimal("105.00"), Decimal("21.90"))
    assert [r.nombre for r in noviembre.por_labor] == ["Pulverización con mosquito", "Siembra", "Disco desencontrado"]
    assert noviembre.desmontes_usd == Decimal("0")
    assert diciembre.total_usd == Decimal("0") and diciembre.labores == 0


def test_gasto_del_establecimiento_en_un_periodo_suma_desmontes_y_no_gasoil(pool, est):
    with como(pool, est) as conn:
        gasoil(conn, date(2026, 11, 2), "100", "1")
        mayo_a_noviembre = g.gasto_periodo(conn, date(2026, 5, 1), date(2026, 11, 30))
    assert mayo_a_noviembre.labores_usd == Decimal("3400.00")
    assert mayo_a_noviembre.desmontes_usd == Decimal("500.00")
    assert mayo_a_noviembre.total_usd == Decimal("3900.00")


def usar(conn, producto, fecha, cantidad):
    from micampo.operaciones import usos
    return usos.cargar_uso(conn, usos.preparar_uso(hoy=HOY, fecha=fecha, producto_id=producto, cantidad=cantidad))


def test_lo_usado_de_silobolsas_repuestos_y_otros_es_del_establecimiento(pool, est):
    """RN-15, RF-19 (dueño, 27/12/2026): suma en el gasto del establecimiento, por año y por período, y nunca en un lote ni en
    un grano. Con el costo del momento (RN-10); comprado sin usar y anulado no cuentan."""
    from micampo.operaciones import usos
    with como(pool, est) as conn:
        antes = g.gasto_establecimiento(conn, 2026), g.gasto_lote(conn, est["lote"])
        bolsa = p.crear_producto(conn, nombre="Silobolsa 9x75", categoria="silobolsa", unidad="unidad", precio_usd="400")
        filtro = p.crear_producto(conn, nombre="Filtro de aceite", categoria="repuesto", unidad="unidad", precio_usd="25.5",
                                  tipo_repuesto="filtro", modelo="JD 6110")
        cano = p.crear_producto(conn, nombre="Caño", categoria="otro", unidad="m", precio_usd="0.333")
        usar(conn, bolsa, date(2026, 11, 20), "1")
        usar(conn, filtro, date(2026, 11, 21), "2")
        usar(conn, cano, date(2026, 12, 1), "10")
        usar(conn, bolsa, date(2026, 4, 30), "3")                       # de la campaña anterior
        usos.anular_uso(conn, usar(conn, bolsa, date(2026, 11, 22), "5"))
        e, anterior = g.gasto_establecimiento(conn, 2026), g.gasto_establecimiento(conn, 2025)
        noviembre = g.gasto_periodo(conn, date(2026, 11, 1), date(2026, 11, 30))
        del_lote = g.gasto_periodo(conn, date(2026, 11, 1), date(2026, 11, 30), lote_ids=[est["lote"]])
        lote = g.gasto_lote(conn, est["lote"])
    assert (e.usos_usd, e.usos, e.usos_sin_precio) == (Decimal("454.33"), 3, 0)      # 400 + 51 + 3,33
    assert e.total_usd == antes[0].total_usd + Decimal("454.33")
    assert (e.produccion_usd, e.total_ha_usd, e.campanas) == (antes[0].produccion_usd, antes[0].total_ha_usd,
                                                            antes[0].campanas)
    assert (anterior.usos_usd, anterior.total_usd) == (Decimal("1200.00"), Decimal("2150.00"))
    assert (noviembre.usos_usd, noviembre.usos, noviembre.total_usd) == (Decimal("451.00"), 2, Decimal("3851.00"))
    assert (del_lote.usos_usd, del_lote.usos, del_lote.total_usd) == (Decimal("0"), 0, Decimal("2300.00"))
    assert lote == antes[1]


def test_un_uso_sin_precio_se_cuenta_para_avisar(pool, est):
    with como(pool, est) as conn:
        arena = p.crear_producto(conn, nombre="Arena", categoria="otro", unidad="kg")
        usar(conn, arena, date(2026, 11, 20), "50")
        e = g.gasto_establecimiento(conn, 2026)
    assert (e.usos_usd, e.usos, e.usos_sin_precio, e.total_usd) == (Decimal("0"), 1, 1, Decimal("3900.00"))


def comprar_usd(conn, producto, precio, cantidad="1"):
    compra = conn.execute("insert into compra (establecimiento_id, fecha) values (app.establecimiento_id(), '2026-12-01') "
                          "returning id").fetchone()[0]
    conn.execute("insert into compra_item (establecimiento_id, compra_id, producto_id, cantidad, precio_unitario) "
                 "values (app.establecimiento_id(), %s, %s, %s, %s)", (compra, producto, cantidad, precio))


@pytest.mark.parametrize("como_llega", ["pendiente", "cambio", "compra", "compra_del_encargado"])
def test_un_uso_sin_precio_se_completa_cuando_el_producto_tiene_uno(pool, est, como_llega):
    """RN-10: igual que en las labores. Los que ya tenían costo y los anulados no se tocan."""
    from micampo.operaciones import usos
    with como(pool, est) as conn:
        filtro = p.crear_producto(conn, nombre="Filtro", categoria="repuesto", unidad="unidad", tipo_repuesto="filtro",
                                  modelo="JD 6110")
        cano = p.crear_producto(conn, nombre="Caño", categoria="otro", unidad="m")
        usar(conn, filtro, date(2026, 11, 20), "2")
        usar(conn, cano, date(2026, 11, 20), "3")                        # otro producto: sigue sin precio
        anulado = usar(conn, filtro, date(2026, 11, 21), "5")
        usos.anular_uso(conn, anulado)
        assert g.gasto_establecimiento(conn, 2026).usos_sin_precio == 2
    with como(pool, est, "encargado" if como_llega == "compra_del_encargado" else "dueno") as conn:
        if como_llega == "pendiente":
            p.fijar_precio_pendiente(conn, filtro, "50")
        elif como_llega == "cambio":
            p.cambiar_precio(conn, filtro, "50")
        else:
            comprar_usd(conn, filtro, "50")
    with como(pool, est) as conn:
        e = g.gasto_establecimiento(conn, 2026)
        assert (e.usos_usd, e.usos, e.usos_sin_precio, e.total_usd) == (
            Decimal("100.00"), 2, 1, Decimal("4000.00"))
        p.cambiar_precio(conn, filtro, "80")                              # lo ya completado no cambia (RN-10)
        assert g.gasto_establecimiento(conn, 2026).usos_usd == Decimal("100.00")
        assert conn.execute("select precio_unitario_usd from movimiento_stock where id = %s",
                            (anulado,)).fetchone()[0] is None


def test_completar_un_uso_no_toca_al_vecino(pool, admin, est):
    """RNF-16."""
    otro = crear_establecimiento(admin, "Vecino sin precio")
    with como(pool, otro) as conn:
        usar(conn, p.crear_producto(conn, nombre="Filtro", categoria="otro", unidad="unidad"), date(2026, 11, 20), "1")
    with como(pool, est) as conn:
        mio = p.crear_producto(conn, nombre="Filtro", categoria="otro", unidad="unidad")
        usar(conn, mio, date(2026, 11, 20), "1")
        p.cambiar_precio(conn, mio, "50")
        assert g.gasto_establecimiento(conn, 2026).usos_sin_precio == 0
    with como(pool, otro) as conn:
        assert g.gasto_establecimiento(conn, 2026).usos_sin_precio == 1


def test_lo_usado_en_otro_establecimiento_no_suma(pool, admin, est):
    """RNF-16."""
    otro = crear_establecimiento(admin, "Vecino")
    with como(pool, otro) as conn:
        usar(conn, p.crear_producto(conn, nombre="Silobolsa", categoria="silobolsa", unidad="unidad", precio_usd="400"),
             date(2026, 11, 20), "1")
        assert g.gasto_establecimiento(conn, 2026).usos_usd == Decimal("400.00")
    with como(pool, est) as conn:
        assert g.gasto_establecimiento(conn, 2026).usos == 0


def test_el_iva_de_lo_usado_va_con_el_del_establecimiento_y_no_se_suma(pool, est):
    from micampo.operaciones import iva
    with como(pool, est) as conn:
        iva.fijar_muestra_iva(conn, True)
        usar(conn, p.crear_producto(conn, nombre="Silobolsa", categoria="silobolsa", unidad="unidad", precio_usd="400"),
             date(2026, 11, 20), "1")
        e = g.gasto_establecimiento(conn, 2026)
        mes = g.gasto_periodo(conn, date(2026, 11, 1), date(2026, 11, 30))
        lote = g.gasto_lote(conn, est["lote"])[0]
    assert e.total_usd == Decimal("4300.00")
    assert e.iva.sumar("iva_usd") == mes.iva.sumar("iva_usd") == Decimal("252.00")       # 21% de 800 + 400
    assert lote.iva.sumar("iva_usd") == Decimal("168.00")


def test_los_gastos_nuevos_piden_ver_costos(pool, admin, est):
    for llamada in (lambda conn: g.gasto_establecimiento(conn, 2026),
                    lambda conn: g.gasto_periodo(conn, date(2026, 11, 1), date(2026, 11, 30))):
        with pytest.raises(SinPermiso):
            with como(pool, est, "encargado") as conn:
                llamada(conn)
