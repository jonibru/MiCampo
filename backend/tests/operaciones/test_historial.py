"""Historial de un lote: las cargas de un lote o de varios (labores, desmonte) y las lluvias del establecimiento,
sin anuladas, por fecha de la carga (RB-25). La usan el bot y GET /api/lotes/{id}/historial.

Decisión del 15/12/2026: el "historial" del bot son las cargas de un lote o período; el "quién cargó qué" (RF-38)
queda en el panel. Las lluvias son del establecimiento (RF-35): se suman al historial de cualquier lote.
"""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import campos as c
from micampo.operaciones import desmontes as des
from micampo.operaciones import historial as hist
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones.lluvias import anular_lluvia, cargar_lluvia

HOY = date(2026, 12, 4)
DESDE, HASTA = date(2026, 11, 1), HOY


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def labor(conn, lote, tipo, fecha, ha="10", **kw):
    return lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=fecha, ha=ha,
                                                     **kw))


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Lote 1 (100 ha limpias, 20 de monte): desmonte el 10/11, siembra el 15/11, pulverizaciones el 20/11 (mosquito)
    y el 2/12 (dron contratado). Lote 2: una fertilización el 1/12. Lluvias del establecimiento el 12/11 y el 3/12."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Historial")
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with como(pool, e) as conn:
        e["lote2"] = c.crear_lote(conn, e["campo"], "Lote 2", "50")
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        e["desmonte"] = des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=e["lote"], fecha=date(2026, 11, 10), ha="5", importe="100", por="ha", moneda="USD"))
        e["siembra"] = labor(conn, e["lote"], "siembra", date(2026, 11, 15), cultivo_id=soja)
        e["pulv1"] = labor(conn, e["lote"], "pulverizacion_mosquito", date(2026, 11, 20),
                           insumos=[lab.preparar_insumo(0, glifo, None, "l", "2")])
        e["pulv2"] = labor(conn, e["lote"], "pulverizacion_dron", date(2026, 12, 2), contratado=True)
        e["fert"] = labor(conn, e["lote2"], "fertilizacion", date(2026, 12, 1))
        e["lluvia1"] = cargar_lluvia(conn, date(2026, 11, 12), 30, HOY)
        e["lluvia2"] = cargar_lluvia(conn, date(2026, 12, 3), 12, HOY)
    return e


def resumen(entradas):
    """(tipo, fecha, id) de cada entrada."""
    return [(x.tipo, x.fecha, x.id) for x in entradas]


def test_junta_labores_desmonte_y_lluvias_de_la_mas_nueva_a_la_mas_vieja(pool, est):
    with como(pool, est) as conn:
        r = hist.historial(conn, [est["lote"]], DESDE, HASTA)
    assert resumen(r) == [
        ("lluvia", date(2026, 12, 3), est["lluvia2"]),
        ("labor", date(2026, 12, 2), est["pulv2"]),
        ("labor", date(2026, 11, 20), est["pulv1"]),
        ("labor", date(2026, 11, 15), est["siembra"]),
        ("lluvia", date(2026, 11, 12), est["lluvia1"]),
        ("desmonte", date(2026, 11, 10), est["desmonte"]),
    ]
    assert r[2].labor.insumos[0].producto == "Glifosato"
    assert r[5].desmonte.ha == 5


def test_solo_del_lote_pedido_o_de_varios(pool, est):
    with como(pool, est) as conn:
        solo2 = hist.historial(conn, [est["lote2"]], DESDE, HASTA)
        ambos = hist.historial(conn, [est["lote"], est["lote2"]], DESDE, HASTA)
    assert [x.id for x in solo2 if x.tipo != "lluvia"] == [est["fert"]]
    assert {x.id for x in ambos if x.tipo == "labor"} == {est["pulv2"], est["pulv1"], est["siembra"], est["fert"]}


def test_filtra_por_periodo(pool, est):
    with como(pool, est) as conn:
        r = hist.historial(conn, [est["lote"]], date(2026, 11, 14), date(2026, 11, 30))
    assert [x.id for x in r] == [est["pulv1"], est["siembra"]]


def test_filtra_por_tipo_de_labor_sin_lluvias_ni_desmonte(pool, est):
    """«Pulverización» es la familia: mosquito, dron y avión."""
    with como(pool, est) as conn:
        pulv = hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="pulverizacion")
        siembra = hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="siembra")
        dron = hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="pulverizacion_dron")
    assert [x.id for x in pulv] == [est["pulv2"], est["pulv1"]]
    assert [x.id for x in siembra] == [est["siembra"]]
    assert [x.id for x in dron] == [est["pulv2"]]


def test_un_tipo_de_labor_que_no_existe(pool, est):
    with como(pool, est) as conn, pytest.raises(ErrorValidacion) as e:
        hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="cosechar")
    assert (str(e.value), e.value.campo) == ("Ese tipo de labor no existe.", "tipo_labor")


def test_las_anuladas_no_aparecen(pool, est):
    with como(pool, est) as conn:
        lab.anular_labor(conn, est["pulv1"])
        des.anular_desmonte(conn, est["desmonte"])
        anular_lluvia(conn, est["lluvia1"])
    with como(pool, est) as conn:
        r = hist.historial(conn, [est["lote"]], DESDE, HASTA)
    assert [x.id for x in r] == [est["lluvia2"], est["pulv2"], est["siembra"]]


def test_solo_del_ciclo_abierto(pool, est):
    """«¿Cuándo arrancó la siembra?» mira el ciclo abierto: lo de un ciclo cerrado no cuenta."""
    with como(pool, est) as conn:
        conn.execute("select app.cerrar_lote(%s, %s)", (est["lote"], date(2026, 12, 3)))
    with como(pool, est) as conn:
        assert hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="siembra", ciclo_abierto=True) == []
        assert [x.id for x in hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="siembra")] == \
            [est["siembra"]]


def test_el_encargado_sin_costos_no_recibe_importes(pool, est):
    """RB-18: las labores vienen sin costos (como en GET /api/labores)."""
    with como(pool, est, "encargado") as conn:
        r = hist.historial(conn, [est["lote"]], DESDE, HASTA, tipo_labor="pulverizacion")
    assert all(x.labor.costos is None for x in r)
    assert r[1].labor.insumos[0].costo_usd is None


def test_aislamiento_otro_establecimiento_no_ve_nada(pool, est, admin):
    """RNF-16: con el lote ajeno no aparece ninguna carga, ni las lluvias del dueño del lote."""
    otro = crear_establecimiento(admin, "Historial vecino")
    with como(pool, otro) as conn:
        r = hist.historial(conn, [est["lote"]], DESDE, HASTA)
    assert r == []
