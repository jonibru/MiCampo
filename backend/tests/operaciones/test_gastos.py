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
from db.helpers import crear_establecimiento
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
        ("Disco", 1, Decimal("0"))]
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
        ("Siembra", Decimal("1500.00")), ("Pulverización con mosquito", Decimal("1300.00")), ("Disco", Decimal("0"))]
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
