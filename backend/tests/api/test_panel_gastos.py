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
                                     "labores": 1, "total_usd": "1300.00", "incompletas": 0}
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
