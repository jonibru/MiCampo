"""API del panel: gasoil comprado y traído, con el saldo a favor; ni costo ni stock, con el precio opcional (decisiones
del 21 y el 23/12/2026; RF-45, RN-01, RN-16, RN-32, RB-18, RN-09). Contrato: docs/api-panel.md."""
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
    """Una compra, si no se dice otra cosa."""
    return {"tipo": "compra", "fecha": "2026-12-04", "litros": "5000", "precio_litro": "2050", **kw}


def entrega(**kw):
    return {"tipo": "entrega", "fecha": "2026-12-04", "litros": "1500", **kw}


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def test_compra_de_5000_litros_a_2050_pesos(cliente, est, dolar_actual):
    dolar_actual(1640)
    rev = ok(cliente.post("/api/combustible/revisar", json=carga(), headers=est["h_dueno"]))
    assert rev == {"tipo": "compra", "fecha": "2026-12-04", "litros": "5000.00", "moneda": "ARS",
                   "precio_litro": "2050.0000", "importe_total": None, "proveedor": None}
    c = ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_dueno"])), 201)
    assert (c["litros"], c["moneda"], c["precio_litro"], c["importe_total"], c["tipo_cambio"], c["total_usd"],
            c["precio_litro_usd"]) == ("5000.00", "ARS", "2050.0000", "10250000.00", "1640.0000", "6250.00",
                                       "1.2500")
    assert c["puede_anular"] is True and c["origen"] == "panel"
    lista = ok(cliente.get("/api/combustible", params={"desde": "2026-12-01"}, headers=est["h_dueno"]))
    assert [x["id"] for x in lista["cargas"]] == [c["id"]]
    assert (lista["comprado"], lista["traido"], lista["total_usd"]) == ("5000.00", "0.00", "6250.00")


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
    c = ok(cliente.post("/api/combustible", json={"tipo": "compra", "fecha": "2026-12-04", "litros": "15000"},
                        headers=con_clave(est["h_dueno"])), 201)
    assert c["litros"] == "15000.00"
    assert [c[k] for k in ("precio_litro", "importe_total", "tipo_cambio", "total_usd", "precio_litro_usd")] == [None] * 5
    ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(est["h_dueno"])), 201)
    lista = ok(cliente.get("/api/combustible", headers=est["h_dueno"]))
    assert (lista["comprado"], lista["total_usd"], len(lista["cargas"])) == ("20000.00", "10250.00", 2)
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
    (carga(tipo=None), "tipo", "Decí si compraste el gasoil o si te lo trajeron."),
    (carga(tipo="retiro"), "tipo", "Decí si compraste el gasoil o si te lo trajeron."),
    (carga(tipo=1), "tipo", "El tipo tiene que ser un texto."),
    (carga(proveedor=["YPF"]), "proveedor", "El proveedor tiene que ser un texto."),
    (entrega(precio_litro="2050"), "precio_litro", "El precio va en la compra, no en lo que trajeron."),
    (entrega(importe_total="100"), "precio_litro", "El precio va en la compra, no en lo que trajeron."),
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
    assert c["litros"] == "5000.00" and lista["comprado"] == "5000.00"
    assert lista["saldo"]["a_favor"] == "5000.00" and (c["tipo"], c["saldo"]) == ("compra", "5000.00")
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert ok(cliente.get("/api/combustible", headers=h))["cargas"][0]["total_usd"] == "10250.00"


def test_compre_y_me_lo_fueron_trayendo(cliente, est, dolar_actual):
    """El saldo a favor baja con cada entrega, y cada fila dice cuánto quedaba."""
    dolar_actual(1000)
    h = est["h_dueno"]
    lista = ok(cliente.get("/api/combustible", headers=h))
    assert lista["saldo"] == {"a_favor": "0.00", "comprado": "0.00", "traido": "0.00", "tope": "0.00",
                              "nivel": 0}
    compra = ok(cliente.post("/api/combustible", json=carga(fecha="2026-12-01", proveedor=" YPF Tartagal "),
                             headers=con_clave(h)), 201)
    assert (compra["tipo"], compra["proveedor"], compra["saldo"]) == ("compra", "YPF Tartagal", "5000.00")
    for fecha, litros in (("2026-12-02", "1500"), ("2026-12-04", "2000")):
        ok(cliente.post("/api/combustible", json=entrega(fecha=fecha, litros=litros), headers=con_clave(h)), 201)
    lista = ok(cliente.get("/api/combustible", headers=h))
    assert lista["saldo"] == {"a_favor": "1500.00", "comprado": "5000.00", "traido": "3500.00", "tope": "5000.00",
                              "nivel": 30}
    assert [(c["tipo"], c["litros"], c["saldo"]) for c in lista["cargas"]] == [
        ("entrega", "2000.00", "1500.00"), ("entrega", "1500.00", "3500.00"), ("compra", "5000.00", "5000.00")]
    # El período filtra la lista, no el saldo.
    solo_hoy = ok(cliente.get("/api/combustible", params={"desde": "2026-12-04"}, headers=h))
    assert (solo_hoy["comprado"], solo_hoy["traido"], solo_hoy["saldo"]) == ("0.00", "2000.00", lista["saldo"])
    assert [c["saldo"] for c in solo_hoy["cargas"]] == ["1500.00"]


def test_si_trajeron_de_mas_se_guarda_y_el_saldo_queda_negativo(cliente, est):
    h = est["h_encargado"]
    c = ok(cliente.post("/api/combustible", json=entrega(), headers=con_clave(h)), 201)
    assert (c["saldo"], ok(cliente.get("/api/combustible", headers=h))["saldo"]) == ("-1500.00", {
        "a_favor": "-1500.00", "comprado": "0.00", "traido": "1500.00", "tope": "0.00", "nivel": 0})


def test_comprado_y_traido_en_el_momento_no_mueve_el_saldo(cliente, est, dolar_actual):
    dolar_actual(1000)
    h = est["h_dueno"]
    c = ok(cliente.post("/api/combustible", json=carga(tipo="compra_entregada"), headers=con_clave(h)), 201)
    lista = ok(cliente.get("/api/combustible", headers=h))
    assert (c["saldo"], lista["saldo"]["a_favor"], lista["comprado"], lista["traido"]) == (
        "0.00", "0.00", "5000.00", "5000.00")


def test_en_el_historial_la_carga_dice_que_fue(cliente, est, dolar_actual):
    dolar_actual(1000)
    h = est["h_dueno"]
    ok(cliente.post("/api/combustible", json=carga(), headers=con_clave(h)), 201)
    ok(cliente.post("/api/combustible", json=entrega(), headers=con_clave(h)), 201)
    historial = ok(cliente.get("/api/historial", headers=h))
    assert [(x["gasoil"]["tipo"], x["gasoil"]["saldo"]) for x in historial["cargas"]] == [
        ("entrega", "3500.00"), ("compra", "5000.00")]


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
    ajeno = ok(cliente.get("/api/combustible", headers=h))
    assert (ajeno["cargas"], ajeno["saldo"]["a_favor"], ajeno["saldo"]["comprado"]) == ([], "0.00", "0.00")
    assert cliente.post(f"/api/combustible/{c['id']}/anular", json={}, headers=con_clave(h)).status_code == 404
