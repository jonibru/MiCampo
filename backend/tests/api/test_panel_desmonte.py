"""API del panel: desmonte (RF-02, RN-18, RN-15, RN-01, RN-16, RB-18, RN-09; decisión del 4/12/2026).
Contrato: docs/api-panel.md."""
import uuid
from datetime import datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento, uno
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
    d = crear_establecimiento(admin, "Panel desmonte")       # Lote 1: 100 ha limpias y 20 de monte
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def carga(est, costo=None, **kw):
    return {"lote_id": str(est["lote"]), "fecha": "2026-12-04", "ha": "15",
            "costo": {"importe": "2000", "por": "ha", **(costo or {})}, **kw}


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def ha_lote(admin, est):
    return admin.execute("select ha_limpias, ha_monte from lote where id = %s", (est["lote"],)).fetchone()


def test_desmontar_15_ha_a_2000_dolares(cliente, admin, est):
    rev = ok(cliente.post("/api/desmontes/revisar", json=carga(est), headers=est["h_dueno"]))
    assert rev == {"lote_id": str(est["lote"]), "fecha": "2026-12-04", "ha": "15.00",
                   "costo": {"importe": "2000.0000", "por": "ha", "moneda": "USD"}}
    assert ha_lote(admin, est) == (100, 20)                  # revisar no guarda
    d = ok(cliente.post("/api/desmontes", json=carga(est), headers=con_clave(est["h_dueno"])), 201)
    assert d["lote"] == {"id": str(est["lote"]), "nombre": "Lote 1", "campo": "Campo"}
    assert (d["ha"], d["costo"], d["costo_usd"]) == (
        "15.00", {"importe": "2000.0000", "por": "ha", "moneda": "USD", "tipo_cambio": None}, "30000.00")
    assert d["puede_anular"] is True and d["origen"] == "panel"
    assert ha_lote(admin, est) == (115, 5)
    lista = ok(cliente.get("/api/desmontes", params={"desde": "2026-12-01"}, headers=est["h_dueno"]))
    assert [x["id"] for x in lista["desmontes"]] == [d["id"]]
    assert (lista["ha"], lista["costo_usd"]) == ("15.00", "30000.00")


def test_en_pesos_con_el_total(cliente, est, dolar_actual):
    dolar_actual(1000)
    d = ok(cliente.post("/api/desmontes", json=carga(est, {"importe": "5000000", "por": "total", "moneda": "ARS"},
                                                    ha="2.5"), headers=con_clave(est["h_dueno"])), 201)
    assert (d["costo"], d["costo_usd"]) == (
        {"importe": "5000000.00", "por": "total", "moneda": "ARS", "tipo_cambio": "1000.0000"}, "5000.00")


def test_filtro_por_lote(cliente, admin, est):
    otro = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_monte) values (%s, %s, 'Lote 2', 50) "
                      "returning id", est["est"], est["campo"])
    ok(cliente.post("/api/desmontes", json=carga(est), headers=con_clave(est["h_dueno"])), 201)
    d2 = ok(cliente.post("/api/desmontes", json=carga(est, lote_id=str(otro)), headers=con_clave(est["h_dueno"])), 201)
    lista = ok(cliente.get("/api/desmontes", params={"lote_id": str(otro)}, headers=est["h_dueno"]))
    assert [x["id"] for x in lista["desmontes"]] == [d2["id"]]


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"lote_id": None}, "lote_id", "Falta el lote."),
    ({"ha": "0"}, "ha", "Las ha tienen que ser más que cero."),
    ({"ha": "x"}, "ha", "Las ha tienen que ser un número."),
    ({"ha": "21"}, "ha", "El lote tiene 20 ha de monte: no se pueden desmontar 21."),
    ({"fecha": "2026-12-05"}, "fecha", "La fecha del desmonte no puede ser futura."),
    ({"fecha": None}, "fecha", "Falta la fecha."),
    ({"costo": None}, "costo.importe", "Falta el costo."),
    ({"costo": {"importe": "2000"}}, "costo.por", "Elegí si el costo es por ha o total."),
    ({"costo": {"importe": "2000", "por": "ha", "moneda": "EUR"}}, "costo.moneda", "Elegí la moneda del costo."),
    ({"costo": {"importe": "-1", "por": "ha"}}, "costo.importe", "El importe no puede ser negativo."),
    ({"costo": {"importe": "2000", "por": "ha", "tipo_cambio": "1000"}}, "costo.tipo_cambio",
     "El tipo de cambio no se carga: se usa el actual."),
])
def test_mensajes_del_contrato(cliente, est, cambio, campo, mensaje):
    cuerpo = {**carga(est), **cambio}
    r = cliente.post("/api/desmontes/revisar", json=cuerpo, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


def test_lote_inexistente(cliente, est):
    r = cliente.post("/api/desmontes/revisar", json=carga(est, lote_id=str(uuid.uuid4())), headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"]) == (404, "El lote no existe.")


def test_con_el_lote_sembrado_se_rechaza_al_revisar_y_al_guardar(cliente, admin, est):
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    admin.execute("insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, "
                  "estado) values (%s, %s, %s, 2026, 100, '2026-09-01', 'abierto')", (est["est"], est["lote"], soja))
    for url, h in (("/api/desmontes/revisar", est["h_dueno"]), ("/api/desmontes", con_clave(est["h_dueno"]))):
        r = cliente.post(url, json=carga(est), headers=h)
        assert (r.status_code, r.json()["campo"], r.json()["codigo"]) == (422, "lote_id", "lote_sembrado"), r.text
        assert r.json()["mensaje"] == "El lote ya está sembrado: el desmonte se carga antes de la siembra."
    assert ha_lote(admin, est) == (100, 20)


def test_al_guardar_la_base_controla_las_ha_de_monte(cliente, admin, est):
    ok(cliente.post("/api/desmontes", json=carga(est, ha="12"), headers=con_clave(est["h_dueno"])), 201)
    r = cliente.post("/api/desmontes", json=carga(est, ha="8.5"), headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"], r.json()["codigo"]) == (422, "ha", "ha_de_monte"), r.text
    assert r.json()["mensaje"] == "El lote tiene 8 ha de monte: no se pueden desmontar 8,5."


def test_encargado_sin_costos_desmonta_y_no_ve_importes(cliente, admin, est):
    """RB-18: el lote y las ha, sí; el costo, no."""
    admin.execute("update establecimiento set visibilidad_encargado = 'sin_costos' where id = %s", (est["est"],))
    h = est["h_encargado"]
    rev = ok(cliente.post("/api/desmontes/revisar", json=carga(est), headers=h))
    d = ok(cliente.post("/api/desmontes", json=carga(est), headers=con_clave(h)), 201)
    lista = ok(cliente.get("/api/desmontes", headers=h))
    for r in (rev, d, lista, *lista["desmontes"]):
        assert not {"costo", "costo_usd", "costo_ha", "moneda", "tipo_cambio"} & set(r), r
    assert d["ha"] == "15.00" and lista["ha"] == "15.00"
    assert ha_lote(admin, est) == (115, 5)
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert ok(cliente.get("/api/desmontes", headers=h))["desmontes"][0]["costo_usd"] == "30000.00"


def test_anular_revierte_y_el_encargado_solo_lo_suyo(cliente, admin, est):
    del_dueno = ok(cliente.post("/api/desmontes", json=carga(est, ha="5"), headers=con_clave(est["h_dueno"])), 201)
    suyo = ok(cliente.post("/api/desmontes", json=carga(est, ha="3"), headers=con_clave(est["h_encargado"])), 201)
    assert ha_lote(admin, est) == (108, 12)
    r = cliente.post(f"/api/desmontes/{del_dueno['id']}/anular", json={}, headers=con_clave(est["h_encargado"]))
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo podés anular los desmontes que cargaste vos.")
    ok(cliente.post(f"/api/desmontes/{suyo['id']}/anular", json={"motivo": "repetido"},
                    headers=con_clave(est["h_encargado"])), 204)
    ok(cliente.post(f"/api/desmontes/{del_dueno['id']}/anular", json=None, headers=con_clave(est["h_dueno"])), 204)
    assert ha_lote(admin, est) == (100, 20)
    assert ok(cliente.get("/api/desmontes", headers=est["h_dueno"]))["desmontes"] == []
    r = cliente.post(f"/api/desmontes/{suyo['id']}/anular", json={}, headers=con_clave(est["h_dueno"]))
    assert r.status_code == 404


def test_no_se_anula_si_el_lote_ya_no_tiene_las_ha_limpias(cliente, admin, est):
    d = ok(cliente.post("/api/desmontes", json=carga(est, ha="10"), headers=con_clave(est["h_dueno"])), 201)
    admin.execute("update lote set ha_limpias = 5 where id = %s", (est["lote"],))
    r = cliente.post(f"/api/desmontes/{d['id']}/anular", json={}, headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"]) == (422, "ha"), r.text
    assert r.json()["mensaje"] == "El lote tiene 5 ha limpias: no se puede deshacer un desmonte de 10 ha."


def test_reintento_con_la_misma_clave_no_duplica(cliente, admin, est):
    h = con_clave(est["h_dueno"])
    a = ok(cliente.post("/api/desmontes", json=carga(est), headers=h), 201)
    b = ok(cliente.post("/api/desmontes", json=carga(est), headers=h), 201)
    assert a == b and ha_lote(admin, est) == (115, 5)


def test_sin_sesion(cliente, est):
    assert cliente.get("/api/desmontes").status_code == 401
    assert cliente.post("/api/desmontes", json=carga(est)).status_code == 401


def test_otro_establecimiento_no_ve_ni_anula_ni_usa_el_lote(cliente, admin, est):
    d = ok(cliente.post("/api/desmontes", json=carga(est), headers=con_clave(est["h_dueno"])), 201)
    otro = crear_establecimiento(admin, "Otro panel desmonte")
    h = con_cuenta(admin, otro["dueno"])
    assert ok(cliente.get("/api/desmontes", headers=h))["desmontes"] == []
    assert cliente.post(f"/api/desmontes/{d['id']}/anular", json={}, headers=con_clave(h)).status_code == 404
    r = cliente.post("/api/desmontes", json=carga(est), headers=con_clave(h))
    assert (r.status_code, r.json()["mensaje"]) == (404, "El lote no existe."), r.text
