"""API del panel: IVA de insumos y gasoil (pedido del 26/12/2026; RB-18, RNF-16). Contrato: docs/api-panel.md, "IVA"."""
import json
from datetime import datetime

import pytest
from api.test_panel_compras import con_clave, ok
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool, transaccion
from micampo.fechas import ZONA
from micampo.operaciones import productos as prod
from micampo.panel.auth import VerificadorTokens


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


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
    d = crear_establecimiento(admin, "Panel IVA")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    with transaccion(pool, d["dueno"], d["est"], "panel") as conn:
        d["glifo"] = str(prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="5"))
        d["urea"] = str(prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="0.6"))
    return d


def prender(cliente, e, valor=True):
    return ok(cliente.put("/api/configuracion/iva", json={"muestra_iva": valor}, headers=e["h_dueno"]))


def compra(e, **kw):
    return {"fecha": "2026-12-03", "moneda": "USD",
            "items": [{"producto_id": e["glifo"], "cantidad": "420", "precio_unitario": "5"},
                      {"producto_id": e["urea"], "cantidad": "3000", "precio_unitario": "0.6"}], **kw}


def gasoil(**kw):
    return {"tipo": "compra", "fecha": "2026-12-03", "litros": "1000", "moneda": "ARS", "precio_litro": "1210", **kw}


def linea(alicuota, base, iva, base_ars=None, iva_ars=None):
    return {"alicuota": alicuota, "base_usd": base, "iva_usd": iva, "base_ars": base_ars, "iva_ars": iva_ars}


LINEAS = [linea("21", "2100.00", "441.00"), linea("10.5", "1800.00", "189.00")]


def test_solo_el_dueno_lo_cambia(cliente, est):
    assert ok(cliente.get("/api/yo", headers=est["h_dueno"]))["muestra_iva"] is False
    r = cliente.put("/api/configuracion/iva", json={"muestra_iva": True}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")
    assert prender(cliente, est) == {"muestra_iva": True}
    assert ok(cliente.get("/api/yo", headers=est["h_dueno"]))["muestra_iva"] is True
    assert ok(cliente.get("/api/yo", headers=est["h_encargado"]))["muestra_iva"] is False      # no ve costos
    for valor in (None, "sí", 1):
        r = cliente.put("/api/configuracion/iva", json={"muestra_iva": valor}, headers=est["h_dueno"])
        assert (r.status_code, r.json()["campo"]) == (422, "muestra_iva")


def test_no_pasa_de_un_establecimiento_a_otro(cliente, est, admin):
    otro = crear_establecimiento(admin, "Otro IVA")
    h = con_cuenta(admin, otro["dueno"])
    prender(cliente, est)
    assert ok(cliente.get("/api/yo", headers=h))["muestra_iva"] is False
    assert ok(cliente.get("/api/compras", headers=h)).get("iva") is None


def test_compras(cliente, est):
    prender(cliente, est)
    total = {"lineas": LINEAS, "iva_usd": "630.00", "costo_usd": "3900.00", "total_usd": "4530.00"}
    propio = {**total, "costo_ars": None, "total_ars": None}
    rev = ok(cliente.post("/api/compras/revisar", json=compra(est), headers=est["h_dueno"]))
    assert (rev["total_usd"], rev["iva"]) == ("3900.00", propio)
    nueva = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    lista = ok(cliente.get("/api/compras", headers=est["h_dueno"]))
    assert (nueva["iva"], lista["compras"][0]["iva"], lista["iva"]) == (propio, propio, total)
    [historial] = ok(cliente.get("/api/historial", headers=est["h_dueno"]))["cargas"]
    assert historial["compra"]["iva"] == propio


def test_compra_con_el_iva_incluido(cliente, est):
    prender(cliente, est)
    items = [{"producto_id": est["glifo"], "cantidad": "10", "precio_unitario": "121000"}]
    c = ok(cliente.post("/api/compras", json=compra(est, moneda="ARS", items=items, precios_con_iva=True),
                        headers=con_clave(est["h_dueno"])), 201)
    assert (c["items"][0]["precio_unitario"], c["items"][0]["precio_con_iva"]) == ("100000.0000", "121000.0000")
    assert c["iva"] == {"lineas": [linea("21", "1000.00", "210.00", "1000000.00", "210000.00")], "iva_usd": "210.00",
                        "costo_usd": "1000.00", "total_usd": "1210.00", "costo_ars": "1000000.00", "total_ars": "1210000.00"}
    r = cliente.post("/api/compras/revisar", json=compra(est, precios_con_iva="no"), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "precios_con_iva")


def test_gasoil(cliente, est):
    prender(cliente, est)
    rev = ok(cliente.post("/api/combustible/revisar", json=gasoil(), headers=est["h_dueno"]))
    assert rev["precio_con_iva"] is True                                  # lo habitual, sin decir nada
    assert rev["iva"] == {"lineas": [linea("21", None, None, "1000000.00", "210000.00")], "iva_usd": None,
                          "costo_usd": None, "total_usd": None, "costo_ars": "1000000.00", "total_ars": "1210000.00"}
    con = ok(cliente.post("/api/combustible", json=gasoil(), headers=con_clave(est["h_dueno"])), 201)
    sin = ok(cliente.post("/api/combustible", json=gasoil(precio_con_iva=False), headers=con_clave(est["h_dueno"])), 201)
    assert (con["importe_total"], con["iva"]["costo_ars"], con["iva"]["total_ars"]) == (
        "1210000.00", "1000000.00", "1210000.00")
    assert (sin["importe_total"], sin["iva"]["costo_ars"], sin["iva"]["total_ars"]) == (
        "1210000.00", "1210000.00", "1464100.00")
    lista = ok(cliente.get("/api/combustible", headers=est["h_dueno"]))
    assert (lista["iva"]["costo_usd"], lista["iva"]["iva_usd"], lista["iva"]["total_usd"]) == ("2210.00", "464.10", "2674.10")
    sin_precio = ok(cliente.post("/api/combustible/revisar", json=gasoil(precio_litro=None), headers=est["h_dueno"]))
    assert "iva" not in sin_precio


def test_labor_y_gasto(cliente, est):
    prender(cliente, est)
    labor = {"lote_id": str(est["lote"]), "fecha": "2026-12-01", "tipo": "fertilizacion", "ha": "100",
             "contratado": True, "costo_real": {"importe": "10", "por": "ha", "moneda": "USD"},
             "insumos": [{"producto_id": est["glifo"], "unidad": "l", "dosis_ha": "4.2"},
                         {"producto_id": est["urea"], "unidad": "kg", "dosis_ha": "30"}]}
    aparte = {"lineas": LINEAS, "iva_usd": "630.00"}
    rev = ok(cliente.post("/api/labores/revisar", json=labor, headers=est["h_dueno"]))
    assert rev["costos"]["iva"] == aparte, rev["costos"]
    nueva = ok(cliente.post("/api/labores", json=labor, headers=con_clave(est["h_dueno"])), 201)
    assert (nueva["costos"]["costo_total_usd"], nueva["costos"]["iva"]) == ("4900.00", aparte)
    h = est["h_dueno"]
    lote = ok(cliente.get(f"/api/lotes/{est['lote']}/gasto", headers=h))["ciclos"][0]
    todo = ok(cliente.get("/api/establecimiento/gasto", headers=h))
    periodo = ok(cliente.get("/api/gasto?desde=2026-12-01", headers=h))
    assert [(x["total_usd"], x["iva"]) for x in (lote, todo, periodo)] == [("4900.00", aparte)] * 3


def test_apagado_o_sin_costos_no_viaja_nada_de_iva(cliente, est):
    """Ni una clave: tampoco lo que cargó el encargado, ni un reintento."""
    prender(cliente, est)
    for h in (est["h_dueno"], est["h_encargado"]):
        ok(cliente.post("/api/compras", json=compra(est, precios_con_iva=True), headers=con_clave(h)), 201)
        ok(cliente.post("/api/combustible", json=gasoil(), headers=con_clave(h)), 201)

    def todo(h):
        return json.dumps([
            ok(cliente.post("/api/compras/revisar", json=compra(est), headers=h)), ok(cliente.get("/api/compras", headers=h)),
            ok(cliente.post("/api/combustible/revisar", json=gasoil(), headers=h)),
            ok(cliente.get("/api/combustible", headers=h)), ok(cliente.get("/api/historial", headers=h))])
    assert '"iva"' in todo(est["h_dueno"])
    assert "iva" not in todo(est["h_encargado"]).replace("Privada", "")
    prender(cliente, est, False)
    assert "iva" not in todo(est["h_dueno"]) and "iva" not in json.dumps(
        ok(cliente.get("/api/establecimiento/gasto", headers=est["h_dueno"])))
