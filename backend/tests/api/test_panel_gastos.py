"""API del panel: gasto por lote y por campaña, GET /api/lotes/{id}/gasto y GET /api/campanas/gasto (contrato:
docs/api-panel.md; RN-10, RN-18, RF-39, RB-18, HU-08, RNF-16). Misma operación que el bot (micampo.operaciones.gastos).
"""
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool, transaccion
from micampo.fechas import ZONA
from micampo.operaciones import desmontes as des
from micampo.operaciones import gastos
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.panel.auth import VerificadorTokens

HOY = date(2026, 12, 4)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


@pytest.fixture(scope="module")
def cliente(pool):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 4, 10, 0, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Lote 1: desmonte de 5 ha a US$ 100 (10/11), siembra de soja (100 ha a US$ 10) y mosquito (100 ha a US$ 5,
    con glifosato 2 l/ha a US$ 4) y un disco sin precio."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Panel gastos")
    e["h_dueno"] = con_cuenta(admin, e["dueno"])
    e["h_encargado"] = con_cuenta(admin, e["encargado"])
    e["soja"] = str(admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0])
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        e["desmonte"] = des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=e["lote"], fecha=date(2026, 11, 10), ha="5", importe="100", por="ha", moneda="USD"))
        for tipo, fecha, kw in (("siembra", date(2026, 11, 15), {"cultivo_id": e["soja"], "contratado": True,
                                                                  "precio_ha_declarado": "10"}),
                                ("pulverizacion_mosquito", date(2026, 11, 20), {
                                    "contratado": True, "precio_ha_declarado": "5",
                                    "insumos": [lab.preparar_insumo(0, glifo, None, "l", "2")]}),
                                ("disco", date(2026, 11, 25), {})):
            lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=e["lote"], tipo_labor=tipo, fecha=fecha,
                                                      ha="100", **kw))
    return e


def test_gasto_del_lote(cliente, est):
    r = cliente.get(f"/api/lotes/{est['lote']}/gasto", headers=est["h_dueno"])
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["lote"]["nombre"] == "Lote 1"
    [ciclo] = cuerpo["ciclos"]
    assert {k: ciclo[k] for k in ("nombre", "estado", "servicios_usd", "insumos_usd", "embolsado_usd", "total_usd",
                                  "total_ha_usd", "ha_limpias", "labores", "incompletas")} == {
        "nombre": "Soja 2026/27", "estado": "abierto", "servicios_usd": "1500.00", "insumos_usd": "800.00",
        "embolsado_usd": "0", "total_usd": "2300.00", "total_ha_usd": "21.90", "ha_limpias": "105.00",
        "labores": 3, "incompletas": 1}
    assert ciclo["por_labor"][0] == {"tipo_labor": "pulverizacion_mosquito", "nombre": "Pulverización con mosquito",
                                     "labores": 1, "total_usd": "1300.00", "total_ha_usd": "12.38",
                                     "incompletas": 0}
    assert ciclo["cultivo"] == {"id": est["soja"], "nombre": "Soja"} and ciclo["campana"] == 2026
    assert ciclo["desmontes"] == [{"id": str(est["desmonte"]), "fecha": "2026-11-10", "ha": "5.00",
                                   "costo_usd": "500.00"}]


def test_gasto_del_lote_por_campana_y_cultivo(cliente, est):
    r = cliente.get(f"/api/lotes/{est['lote']}/gasto", params={"campana": "2025"}, headers=est["h_dueno"])
    assert r.status_code == 200 and r.json()["ciclos"] == []
    r = cliente.get(f"/api/lotes/{est['lote']}/gasto", params={"campana": "2026", "cultivo_id": est["soja"]},
                    headers=est["h_dueno"])
    assert [c["nombre"] for c in r.json()["ciclos"]] == ["Soja 2026/27"]


def test_gasto_de_la_campana(cliente, est):
    r = cliente.get("/api/campanas/gasto", params={"cultivo_id": est["soja"], "campana": "2026"},
                    headers=est["h_dueno"])
    assert r.status_code == 200, r.text
    c = r.json()
    assert (c["nombre"], c["total_usd"], c["ha_limpias"], c["total_ha_usd"]) == ("Soja 2026/27", "2300.00",
                                                                                  "105.00", "21.90")
    assert [x["lote"]["nombre"] for x in c["ciclos"]] == ["Lote 1"]


@pytest.mark.parametrize("params, campo", [({"campana": "2026"}, "cultivo_id"),
                                           ({"cultivo_id": "x", "campana": "2026"}, "cultivo_id"),
                                           ({"campana": "dos mil"}, "campana")])
def test_campana_con_datos_invalidos(cliente, est, params, campo):
    params = {"cultivo_id": est["soja"], **params} if campo == "campana" else params
    r = cliente.get("/api/campanas/gasto", params=params, headers=est["h_dueno"])
    assert r.status_code == 422, r.text
    assert r.json()["campo"] == campo


def test_lote_inexistente(cliente, est):
    r = cliente.get("/api/lotes/00000000-0000-0000-0000-000000000000/gasto", headers=est["h_dueno"])
    assert r.status_code == 404


@pytest.mark.parametrize("visibilidad, estado", [("sin_costos", 403), ("costos", 200), ("todo", 200)])
def test_permisos_del_encargado(cliente, admin, est, visibilidad, estado):
    """RB-18, HU-08: sin costos habilitados, 403 con el mismo mensaje que el bot."""
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
    for url, params in ((f"/api/lotes/{est['lote']}/gasto", {}),
                        ("/api/campanas/gasto", {"cultivo_id": est["soja"], "campana": "2026"})):
        r = cliente.get(url, params=params, headers=est["h_encargado"])
        assert r.status_code == estado, r.text
        if estado == 403:
            assert r.json()["error"] == "sin_permiso" and r.json()["mensaje"] == gastos.SIN_PERMISO


def test_aislamiento(cliente, admin, est):
    otro = crear_establecimiento(admin, "Panel gastos vecino")
    h = con_cuenta(admin, otro["dueno"])
    assert cliente.get(f"/api/lotes/{est['lote']}/gasto", headers=h).status_code == 404
    r = cliente.get("/api/campanas/gasto", params={"cultivo_id": est["soja"], "campana": "2026"}, headers=h)
    assert r.status_code == 200 and (r.json()["ciclos"], r.json()["total_usd"]) == ([], "0")


# Pedido del 15/12/2026: costo por ha de cada labor, qué falta, establecimiento y período ------------------------

def test_cada_labor_trae_su_costo_por_ha_y_lo_que_falta(cliente, est):
    [ciclo] = cliente.get(f"/api/lotes/{est['lote']}/gasto", headers=est["h_dueno"]).json()["ciclos"]
    assert [(r["nombre"], r["total_ha_usd"]) for r in ciclo["por_labor"]] == [
        ("Pulverización con mosquito", "12.38"), ("Siembra", "9.52"), ("Disco desencontrado", "0.00")]
    [pendiente] = ciclo["pendientes"]
    assert (pendiente["fecha"], pendiente["tipo_labor"], pendiente["lote"]["nombre"], pendiente["falta"]) == (
        "2026-11-25", "Disco desencontrado", "Lote 1", ["el valor de referencia de Disco desencontrado"])


def test_gasto_del_establecimiento(cliente, est):
    for params in ({}, {"campana": "2026"}):
        r = cliente.get("/api/establecimiento/gasto", params=params, headers=est["h_dueno"])
        assert r.status_code == 200, r.text
        e = r.json()
        assert (e["nombre"], e["desde"], e["hasta"]) == ("2026/27", "2026-05-01", "2027-04-30")
        assert (e["produccion_usd"], e["desmontes_usd"], e["desmontes_ha"], e["total_usd"],
                e["ha"], e["total_ha_usd"], e["incompletas"]) == (
            "2300.00", "500.00", "5.00", "2800.00", "105.00", "21.90", 1)
        assert not any("gasoil" in k for k in e)
        assert [c["nombre"] for c in e["campanas"]] == ["Soja 2026/27"] and "ciclos" not in e["campanas"][0]
        assert e["en_preparacion"] == [] and len(e["pendientes"]) == 1
    r = cliente.get("/api/establecimiento/gasto", params={"campana": "2025"}, headers=est["h_dueno"])
    assert (r.json()["total_usd"], r.json()["campanas"]) == ("0", [])


def test_lo_usado_sale_en_el_gasto_del_establecimiento_y_no_en_el_del_lote(cliente, pool, est):
    """RF-19, RN-15 (27/12/2026)."""
    from micampo.operaciones import productos, usos
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        bolsa = productos.crear_producto(conn, nombre="Silobolsa", categoria="silobolsa", unidad="unidad", precio_usd="400")
        usos.cargar_uso(conn, usos.preparar_uso(hoy=date(2026, 12, 4), fecha=date(2026, 11, 20), producto_id=bolsa, cantidad="1"))
    e = cliente.get("/api/establecimiento/gasto", headers=est["h_dueno"]).json()
    assert (e["usos_usd"], e["usos"], e["usos_sin_precio"], e["total_usd"]) == ("400.00", 1, 0, "3200.00")
    mes = {"desde": "2026-11-01", "hasta": "2026-11-30"}
    g = cliente.get("/api/gasto", params=mes, headers=est["h_dueno"]).json()
    assert (g["usos_usd"], g["usos"], g["usos_sin_precio"], g["total_usd"]) == ("400.00", 1, 0, "3200.00")
    g = cliente.get("/api/gasto", params={**mes, "lote_id": est["lote"]}, headers=est["h_dueno"]).json()
    assert (g["usos_usd"], g["usos"], g["total_usd"]) == ("0", 0, "2300.00")
    assert cliente.get("/api/establecimiento/gasto", headers=est["h_encargado"]).status_code == 403


def test_gasto_por_periodo(cliente, est):
    r = cliente.get("/api/gasto", params={"desde": "2026-11-01", "hasta": "2026-11-30", "lote_id": est["lote"]},
                    headers=est["h_dueno"])
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["lote"]["nombre"] == "Lote 1"
    assert (g["labores_usd"], g["desmontes_usd"], g["total_usd"], g["labores"], g["incompletas"]) == (
        "2300.00", "0", "2300.00", 3, 1)
    assert [d["costo_usd"] for d in g["desmontes"]] == ["500.00"]          # del lote: aparte, no suma (RN-18)
    r = cliente.get("/api/gasto", params={"desde": "2026-11-01"}, headers=est["h_dueno"])
    g = r.json()
    assert (g["lote"], g["hasta"], g["desmontes_usd"], g["total_usd"]) == (None, "2026-12-04", "500.00", "2800.00")
    r = cliente.get("/api/gasto", params={"desde": "2026-11-21", "hasta": "2026-11-30"}, headers=est["h_dueno"])
    assert (r.json()["total_usd"], r.json()["labores"]) == ("0.00", 1)       # solo el disco, sin precio


@pytest.mark.parametrize("params, campo", [({}, "desde"), ({"desde": "ayer"}, "desde"),
                                           ({"desde": "2026-12-01", "hasta": "2026-11-01"}, "desde"),
                                           ({"desde": "2020-01-01", "hasta": "2026-11-01"}, "desde"),
                                           ({"desde": "2026-11-01", "hasta": "2026-02-30"}, "hasta"),
                                           ({"desde": "2026-11-01", "lote_id": "x"}, "lote_id"),
                                           ({"desde": "2026-11-01",
                                             "lote_id": "00000000-0000-0000-0000-000000000000"}, "lote_id")])
def test_periodo_con_datos_invalidos(cliente, est, params, campo):
    r = cliente.get("/api/gasto", params=params, headers=est["h_dueno"])
    assert r.status_code == 422, r.text
    assert r.json()["campo"] == campo


@pytest.mark.parametrize("visibilidad, estado", [("sin_costos", 403), ("costos", 200)])
def test_permisos_del_encargado_en_establecimiento_y_periodo(cliente, admin, est, visibilidad, estado):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
    for url, params in (("/api/establecimiento/gasto", {}), ("/api/gasto", {"desde": "2026-11-01"})):
        r = cliente.get(url, params=params, headers=est["h_encargado"])
        assert r.status_code == estado, r.text


def test_aislamiento_del_establecimiento_y_el_periodo(cliente, admin, est):
    otro = crear_establecimiento(admin, "Panel gastos vecino 2")
    h = con_cuenta(admin, otro["dueno"])
    assert cliente.get("/api/establecimiento/gasto", headers=h).json()["total_usd"] == "0"
    assert cliente.get("/api/gasto", params={"desde": "2026-11-01"}, headers=h).json()["total_usd"] == "0"
    r = cliente.get("/api/gasto", params={"desde": "2026-11-01", "lote_id": est["lote"]}, headers=h)
    assert r.status_code == 422 and r.json()["campo"] == "lote_id"
