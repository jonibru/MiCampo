"""API del panel: gasoil como nota, ni costo ni stock, con el precio opcional (decisión del 21/12/2026; RF-45, RN-01,
RN-16, RB-18, RN-09). Contrato: docs/api-panel.md."""
import uuid
from datetime import datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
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
def est(admin):
    d = crear_establecimiento(admin, "Panel combustible")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def carga(**kw):
    return {"fecha": "2026-12-04", "litros": "5000", "precio_litro": "2050", **kw}


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def test_hoy_trajeron_5000_litros_a_2050_pesos(cliente, est, dolar_actual):
    dolar_actual(1640)
    rev = ok(cliente.post("/api/combustible/revisar", json=carga(), headers=est["h_dueno"]))
    assert rev == {"fecha": "2026-12-04", "litros": "5000.00", "moneda": "ARS", "precio_litro": "2050.0000",
                   "importe_total": None}
    c = ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_dueno"])), 201)
    assert (c["litros"], c["moneda"], c["precio_litro"], c["importe_total"], c["tipo_cambio"], c["total_usd"],
            c["precio_litro_usd"]) == ("5000.00", "ARS", "2050.0000", "10250000.00", "1640.0000", "6250.00",
                                       "1.2500")
    assert c["puede_anular"] is True and c["origen"] == "panel"
    lista = ok(cliente.get("/api/combustible", params={"desde": "2026-12-01"}, headers=est["h_dueno"]))
    assert [x["id"] for x in lista["cargas"]] == [c["id"]]
    assert (lista["litros"], lista["total_usd"]) == ("5000.00", "6250.00")


def test_con_el_total_o_en_dolares(cliente, est, dolar_actual):
    dolar_actual(1000)
    total = ok(cliente.post("/api/combustible", json=carga(precio_litro=None, importe_total="3000000"),
                            headers=con_clave(est["h_dueno"])), 201)
    assert (total["precio_litro"], total["importe_total"], total["total_usd"]) == ("600.0000", "3000000.00",
                                                                                   "3000.00")
    usd = ok(cliente.post("/api/combustible", json=carga(moneda="USD", precio_litro="1.25"),
                          headers=con_clave(est["h_dueno"])), 201)
    assert (usd["tipo_cambio"], usd["total_usd"]) == (None, "6250.00")


def test_sin_precio(cliente, est, dolar_actual):
    """Solo litros y fecha. En la lista, el total anotado suma las que tienen precio."""
    dolar_actual(1000)
    rev = ok(cliente.post("/api/combustible/revisar", json=carga(precio_litro=None), headers=est["h_dueno"]))
    assert (rev["litros"], rev["precio_litro"], rev["importe_total"]) == ("5000.00", None, None)
    c = ok(cliente.post("/api/combustible", json={"fecha": "2026-12-04", "litros": "15000"},
                        headers=con_clave(est["h_dueno"])), 201)
    assert c["litros"] == "15000.00"
    assert [c[k] for k in ("precio_litro", "importe_total", "tipo_cambio", "total_usd", "precio_litro_usd")] == [None] * 5
    ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_dueno"])), 201)
    lista = ok(cliente.get("/api/combustible", headers=est["h_dueno"]))
    assert (lista["litros"], lista["total_usd"], len(lista["cargas"])) == ("20000.00", "10250.00", 2)
    historial = ok(cliente.get("/api/historial", headers=est["h_dueno"]))
    assert {x["gasoil"]["total_usd"] for x in historial["cargas"]} == {None, "10250.00"}


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    (carga(importe_total="100"), "precio_litro", "Va el precio por litro o el total, no los dos."),
    (carga(litros=None), "litros", "Faltan los litros."),
    (carga(litros="0"), "litros", "Los litros tienen que ser más que cero."),
    (carga(litros="x"), "litros", "Los litros tienen que ser un número."),
    (carga(litros=5000), "litros", "Los litros tienen que ir como texto, por ejemplo \"12.5\"."),
    (carga(precio_litro="-1"), "precio_litro", "El precio por litro no puede ser negativo."),
    (carga(precio_litro="0"), "precio_litro", "El precio por litro tiene que ser más que cero."),
    (carga(precio_litro=None, importe_total="0"), "importe_total", "El total tiene que ser más que cero."),
    (carga(moneda="EUR"), "moneda", "Elegí la moneda del precio."),
    (carga(fecha="2026-12-05"), "fecha", "La fecha de la carga no puede ser futura."),
    (carga(fecha=None), "fecha", "Falta la fecha."),
    (carga(tipo_cambio="1000"), "tipo_cambio", "El tipo de cambio no se carga: se usa el actual."),
])
def test_mensajes_del_contrato(cliente, est, cuerpo, campo, mensaje):
    r = cliente.post("/api/combustible/revisar", json=cuerpo, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


def test_encargado_sin_costos_carga_y_ve_la_carga_sin_importes(cliente, admin, est, dolar_actual):
    """RB-18: la carga y los litros, sí; precio, total, moneda y tipo de cambio, no."""
    dolar_actual(1000)
    admin.execute("update establecimiento set visibilidad_encargado = 'sin_costos' where id = %s", (est["est"],))
    h = est["h_encargado"]
    rev = ok(cliente.post("/api/combustible/revisar", json=carga(), headers=h))
    c = ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(h)), 201)
    lista = ok(cliente.get("/api/combustible", headers=h))
    for r in (rev, c, lista, *lista["cargas"]):
        assert not {"moneda", "precio_litro", "importe_total", "tipo_cambio", "total_usd",
                    "precio_litro_usd"} & set(r), r
    assert c["litros"] == "5000.00" and lista["litros"] == "5000.00"
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert ok(cliente.get("/api/combustible", headers=h))["cargas"][0]["total_usd"] == "10250.00"


def test_anular_y_el_encargado_solo_lo_suyo(cliente, est, dolar_actual):
    dolar_actual(1000)
    del_dueno = ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_dueno"])), 201)
    suya = ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_encargado"])), 201)
    r = cliente.post(f"/api/combustible/{del_dueno['id']}/anular", json={}, headers=con_clave(est["h_encargado"]))
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo podés anular las cargas de combustible que hiciste "
                                                         "vos.")
    ok(cliente.post(f"/api/combustible/{suya['id']}/anular", json={"motivo": "repetida"},
                    headers=con_clave(est["h_encargado"])), 204)
    ok(cliente.post(f"/api/combustible/{del_dueno['id']}/anular", json=None, headers=con_clave(est["h_dueno"])), 204)
    assert ok(cliente.get("/api/combustible", headers=est["h_dueno"]))["cargas"] == []
    r = cliente.post(f"/api/combustible/{suya['id']}/anular", json={}, headers=con_clave(est["h_dueno"]))
    assert r.status_code == 404


def test_reintento_con_la_misma_clave_no_duplica(cliente, est, dolar_actual):
    dolar_actual(1000)
    h = con_clave(est["h_dueno"])
    a = ok(cliente.post("/api/combustible", json=carga(), headers=h), 201)
    b = ok(cliente.post("/api/combustible", json=carga(), headers=h), 201)
    assert a == b and len(ok(cliente.get("/api/combustible", headers=est["h_dueno"]))["cargas"]) == 1


def test_sin_sesion(cliente):
    assert cliente.get("/api/combustible").status_code == 401
    assert cliente.post("/api/combustible", json=carga()).status_code == 401


def test_otro_establecimiento_no_ve_ni_anula(cliente, admin, est, dolar_actual):
    dolar_actual(1000)
    c = ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_dueno"])), 201)
    otro = crear_establecimiento(admin, "Otro panel combustible")
    h = con_cuenta(admin, otro["dueno"])
    assert ok(cliente.get("/api/combustible", headers=h))["cargas"] == []
    assert cliente.post(f"/api/combustible/{c['id']}/anular", json={}, headers=con_clave(h)).status_code == 404
