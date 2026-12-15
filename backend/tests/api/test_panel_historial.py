"""API del panel: historial de un lote, GET /api/lotes/{id}/historial (contrato: docs/api-panel.md; RB-18, RB-25,
RNF-16). Cada carga trae el mismo cuerpo que su listado (GET /api/labores, /api/desmontes y /api/lluvias)."""
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool, transaccion
from micampo.fechas import ZONA
from micampo.operaciones import desmontes as des
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones.lluvias import cargar_lluvia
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
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Panel historial")
    e["h_dueno"] = con_cuenta(admin, e["dueno"])
    e["h_encargado"] = con_cuenta(admin, e["encargado"])
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        e["desmonte"] = des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=e["lote"], fecha=date(2026, 11, 10), ha="5", importe="100", por="ha", moneda="USD"))
        e["siembra"] = lab.cargar_labor(conn, lab.preparar_labor(
            hoy=HOY, lote_id=e["lote"], tipo_labor="siembra", fecha=date(2026, 11, 15), ha="10", cultivo_id=soja))
        e["pulv"] = lab.cargar_labor(conn, lab.preparar_labor(
            hoy=HOY, lote_id=e["lote"], tipo_labor="pulverizacion_mosquito", fecha=date(2026, 12, 2), ha="10",
            insumos=[lab.preparar_insumo(0, glifo, None, "l", "2")]))
        e["lluvia"] = cargar_lluvia(conn, date(2026, 11, 12), 30, HOY)
    return e


def url(e, **params):
    return f"/api/lotes/{e['lote']}/historial", params


def get(cliente, e, quien="h_dueno", lote=None, **params):
    return cliente.get(f"/api/lotes/{lote or e['lote']}/historial", params=params, headers=e[quien])


def test_el_historial_del_lote_con_cada_carga_y_su_tipo(cliente, est):
    r = get(cliente, est, desde="2026-11-01", hasta="2026-12-04")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["desde"], cuerpo["hasta"]) == ("2026-11-01", "2026-12-04")
    assert cuerpo["lote"]["id"] == str(est["lote"]) and cuerpo["lote"]["campo"] == "Campo"
    assert cuerpo["lote"]["ciclo"]["estado"] == "abierto"
    assert [(c["tipo"], c["fecha"]) for c in cuerpo["cargas"]] == [
        ("labor", "2026-12-02"), ("labor", "2026-11-15"), ("lluvia", "2026-11-12"), ("desmonte", "2026-11-10")]


@pytest.mark.parametrize("quien", ["h_dueno", "h_encargado"])
def test_cada_carga_trae_el_mismo_cuerpo_que_su_listado(cliente, est, quien):
    """Mismos datos que GET /api/labores, /api/desmontes y /api/lluvias, con los mismos permisos (RB-18)."""
    rango = {"desde": "2026-11-01", "hasta": "2026-12-04"}
    cargas = get(cliente, est, quien, **rango).json()["cargas"]
    h = est[quien]
    labores = cliente.get("/api/labores", params=rango, headers=h).json()["labores"]
    desmontes = cliente.get("/api/desmontes", params=rango, headers=h).json()["desmontes"]
    lluvias = cliente.get("/api/lluvias", params=rango, headers=h).json()["lluvias"]
    assert [c["labor"] for c in cargas if c["tipo"] == "labor"] == labores
    assert [c["desmonte"] for c in cargas if c["tipo"] == "desmonte"] == desmontes
    assert [c["lluvia"] for c in cargas if c["tipo"] == "lluvia"] == lluvias


def test_el_encargado_sin_costos_no_recibe_importes(cliente, est):
    cargas = get(cliente, est, "h_encargado", desde="2026-11-01").json()["cargas"]
    desmonte = next(c["desmonte"] for c in cargas if c["tipo"] == "desmonte")
    assert "costo_usd" not in desmonte and "costo" not in desmonte
    labor = next(c["labor"] for c in cargas if c["tipo"] == "labor")
    assert labor.get("costos") is None
    assert all("costo_usd" not in i for i in labor["insumos"])


def test_filtra_por_tipo_de_labor(cliente, est):
    cargas = get(cliente, est, desde="2026-11-01", tipo_labor="pulverizacion").json()["cargas"]
    assert [(c["tipo"], c["labor"]["id"]) for c in cargas] == [("labor", str(est["pulv"]))]


def test_sin_fechas_es_el_ultimo_anio(cliente, est):
    cuerpo = get(cliente, est).json()
    assert (cuerpo["desde"], cuerpo["hasta"]) == ("2025-12-04", "2026-12-04")
    assert len(cuerpo["cargas"]) == 4


def test_las_anuladas_no_aparecen(cliente, est):
    r = cliente.post(f"/api/labores/{est['pulv']}/anular", json={}, headers=est["h_dueno"])
    assert r.status_code == 204, r.text
    tipos = [c["tipo"] for c in get(cliente, est, desde="2026-11-01").json()["cargas"]]
    assert tipos == ["labor", "lluvia", "desmonte"]


@pytest.mark.parametrize("params, mensaje, campo", [
    ({"tipo_labor": "cosechar"}, "Ese tipo de labor no existe.", "tipo_labor"),
    ({"desde": "2026-12-05", "hasta": "2026-12-01"}, "La fecha desde no puede ser posterior a la fecha hasta.",
     "desde"),
    ({"desde": "ayer"}, "La fecha tiene que ser AAAA-MM-DD.", "desde"),
])
def test_errores_de_validacion(cliente, est, params, mensaje, campo):
    r = get(cliente, est, **params)
    assert r.status_code == 422
    assert (r.json()["mensaje"], r.json()["campo"]) == (mensaje, campo)


def test_un_lote_que_no_existe(cliente, est):
    assert get(cliente, est, lote="no-es-un-id").status_code == 404
    r = get(cliente, est, lote="00000000-0000-0000-0000-000000000000")
    assert (r.status_code, r.json()["mensaje"]) == (404, "El lote no existe.")


def test_aislamiento_el_lote_de_otro_establecimiento_no_existe(cliente, est, admin):
    otro = crear_establecimiento(admin, "Panel historial vecino")
    otro["h_dueno"] = con_cuenta(admin, otro["dueno"])
    r = get(cliente, otro, lote=est["lote"])
    assert (r.status_code, r.json()["mensaje"]) == (404, "El lote no existe.")
