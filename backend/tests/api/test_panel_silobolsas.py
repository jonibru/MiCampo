"""API del panel: silobolsas (RN-33, RF-43, RB-18, RN-09, RNF-01, RNF-16). Contrato: docs/api-panel.md."""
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
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 23, 10, 0, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def est(admin):
    d = crear_establecimiento(admin, "Panel silobolsas")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    for nombre in ("Girasol", "Soja"):
        d[nombre] = str(admin.execute("select id from cultivo where nombre = %s", (nombre,)).fetchone()[0])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def carga(e, **kw):
    return {"fecha": "2026-12-23", "nombre": "Silobolsa 1", "cultivo_id": e["Girasol"], "toneladas": "120", **kw}


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def guardar(cliente, e, quien="h_dueno", **kw):
    return ok(cliente.post("/api/silobolsas", json=carga(e, **kw), headers=con_clave(e[quien])), 201)


def test_se_carga_se_lista_y_se_abre(cliente, est):
    lote = str(est["lote"])
    s = guardar(cliente, est, "h_encargado", lote_id=lote, variedad="NK 3969", humedad="10.5", lote_origen_id=lote)
    donde = {"id": lote, "nombre": "Lote 1", "campo": "Campo"}
    assert {k: v for k, v in s.items() if k not in ("id", "creado_en")} == {
        "nombre": "Silobolsa 1", "fecha": "2026-12-23", "lote": donde,
        "cultivo": {"id": est["Girasol"], "nombre": "Girasol"}, "toneladas": "120", "variedad": "NK 3969",
        "humedad": "10.5", "lote_origen": donde, "vacia": None, "origen": "panel",
        "creado_por": {"id": str(est["encargado"]), "nombre": "Encargado"}, "puede_anular": True}
    lista = ok(cliente.get("/api/silobolsas", headers=est["h_dueno"]))
    assert lista == {"nombre_sugerido": "Silobolsa 2",
                     "totales": [{"cultivo": s["cultivo"], "campana": None, "toneladas": "120", "silobolsas": 1,
                                  "ids": [s["id"]]}], "silobolsas": [s]}
    assert ok(cliente.get(f"/api/silobolsas/{s['id']}", headers=est["h_dueno"])) == s


def test_en_la_casa_con_lo_minimo(cliente, est):
    s = guardar(cliente, est, toneladas="85.55")
    assert (s["lote"], s["lote_origen"], s["variedad"], s["humedad"], s["toneladas"]) == (None, None, None, None, "85.55")


def test_sin_ninguna(cliente, est):
    assert ok(cliente.get("/api/silobolsas", headers=est["h_encargado"])) == {
        "nombre_sugerido": "Silobolsa 1", "totales": [], "silobolsas": []}


def test_totales_por_grano(cliente, est):
    guardar(cliente, est)
    guardar(cliente, est, nombre="Silobolsa 2", toneladas="89.5")
    guardar(cliente, est, nombre="Silobolsa 3", cultivo_id=est["Soja"], toneladas="150")
    assert [(t["cultivo"]["nombre"], t["toneladas"], t["silobolsas"])
            for t in ok(cliente.get("/api/silobolsas", headers=est["h_dueno"]))["totales"]] == [
        ("Girasol", "209.5", 2), ("Soja", "150", 1)]


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"fecha": None}, "fecha", "Falta la fecha."),
    ({"fecha": "2026-12-24"}, "fecha", "La fecha de la silobolsa no puede ser futura."),
    ({"nombre": " "}, "nombre", "Falta el nombre."),
    ({"nombre": 3}, "nombre", "El nombre tiene que ser un texto."),
    ({"cultivo_id": None}, "cultivo_id", "Elegí el grano."),
    ({"cultivo_id": "girasol"}, "cultivo_id", "El cultivo no existe."),
    ({"lote_id": "lote 1"}, "lote_id", "El lote no existe."),
    ({"lote_origen_id": "lote 1"}, "lote_origen_id", "El lote no existe."),
    ({"toneladas": None}, "toneladas", "Falta la cantidad."),
    ({"toneladas": 120}, "toneladas", 'La cantidad tiene que ir como texto, por ejemplo "12.5".'),
    ({"toneladas": "0"}, "toneladas", "La cantidad tiene que ser más que cero."),
    ({"toneladas": "120000"}, "toneladas", "Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?"),
    ({"humedad": "100"}, "humedad", "La humedad tiene que ser menos de 100 %."),
    ({"variedad": ["x"]}, "variedad", "La variedad tiene que ser un texto."),
])
def test_mensajes_del_contrato(cliente, est, cambio, campo, mensaje):
    r = cliente.post("/api/silobolsas", json=carga(est, **cambio), headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)
    assert ok(cliente.get("/api/silobolsas", headers=est["h_dueno"]))["silobolsas"] == []


def test_el_nombre_repetido_se_marca_en_el_campo(cliente, est):
    guardar(cliente, est)
    r = cliente.post("/api/silobolsas", json=carga(est, nombre="silobolsa 1"), headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (
        422, "nombre", "Ya hay una silobolsa con ese nombre.")


def test_un_reintento_con_la_misma_clave_no_carga_dos(cliente, est):
    """RNF-01, RB-02."""
    h = con_clave(est["h_encargado"])
    primera = ok(cliente.post("/api/silobolsas", json=carga(est), headers=h), 201)
    assert ok(cliente.post("/api/silobolsas", json=carga(est), headers=h), 201) == primera
    assert len(ok(cliente.get("/api/silobolsas", headers=est["h_dueno"]))["silobolsas"]) == 1


def test_anular_y_el_encargado_solo_lo_suyo(cliente, est):
    del_dueno, suya = guardar(cliente, est), guardar(cliente, est, "h_encargado", nombre="Fondo")
    assert ok(cliente.get(f"/api/silobolsas/{del_dueno['id']}", headers=est["h_encargado"]))["puede_anular"] is False
    r = cliente.post(f"/api/silobolsas/{del_dueno['id']}/anular", json={}, headers=con_clave(est["h_encargado"]))
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo podés anular las silobolsas que cargaste vos.")
    ok(cliente.post(f"/api/silobolsas/{suya['id']}/anular", json={"motivo": "repetida"},
                    headers=con_clave(est["h_encargado"])), 204)
    r = cliente.post(f"/api/silobolsas/{suya['id']}/anular", json=None, headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["mensaje"]) == (404, "La silobolsa no existe o ya está anulada.")
    assert cliente.get(f"/api/silobolsas/{suya['id']}", headers=est["h_dueno"]).status_code == 404
    r = cliente.post(f"/api/silobolsas/{del_dueno['id']}/anular", json={"motivo": 1}, headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"]) == (422, "motivo")
    lista = ok(cliente.get("/api/silobolsas", headers=est["h_dueno"]))
    assert [s["id"] for s in lista["silobolsas"]] == [del_dueno["id"]]


def test_el_historial_del_lote_trae_las_que_estan_ahi(cliente, est, admin):
    lote = str(est["lote"])
    en_el_lote = guardar(cliente, est, lote_id=lote)
    guardar(cliente, est, nombre="En la casa", lote_origen_id=lote)
    cargas = ok(cliente.get(f"/api/lotes/{lote}/historial", headers=est["h_encargado"]))["cargas"]
    assert [(c["tipo"], c["fecha"], c["silobolsa"]["id"]) for c in cargas] == [
        ("silobolsa", "2026-12-23", en_el_lote["id"])]


def test_sin_sesion_y_aislamiento(cliente, est, admin):
    """RNF-16: otro establecimiento no la ve, no la abre, no la anula y no usa sus lotes."""
    assert cliente.get("/api/silobolsas").status_code == 401
    s = guardar(cliente, est, lote_id=str(est["lote"]))
    otro = crear_establecimiento(admin, "Panel silobolsas vecino")
    h = con_cuenta(admin, otro["dueno"])
    assert ok(cliente.get("/api/silobolsas", headers=h)) == {"nombre_sugerido": "Silobolsa 1", "totales": [],
                                                            "silobolsas": []}
    assert cliente.get(f"/api/silobolsas/{s['id']}", headers=h).status_code == 404
    assert cliente.get("/api/silobolsas/1", headers=h).status_code == 404
    assert cliente.post(f"/api/silobolsas/{s['id']}/anular", json={}, headers=con_clave(h)).status_code == 404
    for campo in ("lote_id", "lote_origen_id"):
        r = cliente.post("/api/silobolsas", json=carga(est, **{campo: str(est["lote"])}), headers=con_clave(h))
        assert (r.status_code, r.json()["mensaje"]) == (404, "El lote no existe.")


# La vacía que se descuenta al armarla (28/12/2026; RF-19, RN-09, RN-15) -------------------------------------------------

@pytest.fixture
def vacia(pool, est):
    from datetime import date

    from micampo.db import transaccion
    from micampo.operaciones import compras, productos
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        p = productos.crear_producto(conn, nombre="Silobolsas", categoria="silobolsa", unidad="unidad")
        compras.cargar_compra(conn, compras.preparar_compra(
            hoy=date(2026, 12, 23), fecha=date(2026, 12, 20), moneda="USD", items=[compras.preparar_item(0, p, None, "14", "80")]))
    return str(p)


def gasto(cliente, e):
    g = ok(cliente.get("/api/establecimiento/gasto", headers=e["h_dueno"]))
    return g["usos_usd"], g["usos"], g["total_usd"]


def stock(cliente, e, producto):
    lista = ok(cliente.get("/api/productos", headers=e["h_dueno"]))["productos"]
    return next(p["stock"] for p in lista if p["producto_id"] == producto)


def test_armarla_baja_el_stock_y_suma_al_gasto_del_establecimiento(cliente, est, vacia):
    assert gasto(cliente, est) == ("0", 0, "0") and float(stock(cliente, est, vacia)) == 14      # comprar no es gasto
    s = guardar(cliente, est, "h_encargado", lote_id=str(est["lote"]), vacia_id=vacia)
    assert s["vacia"] == {"id": vacia, "nombre": "Silobolsas"}
    assert gasto(cliente, est) == ("80.00", 1, "80.00") and float(stock(cliente, est, vacia)) == 13
    [uso] = ok(cliente.get("/api/usos", headers=est["h_dueno"]))["usos"]
    assert (uso["silobolsa"], uso["puede_anular"]) == ({"id": s["id"], "nombre": "Silobolsa 1"}, False)
    r = cliente.post(f"/api/usos/{uso['id']}/anular", json={}, headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["mensaje"]) == (
        403, "Ese uso es de una silobolsa armada: para anularlo, anulá la silobolsa.")
    ok(cliente.post(f"/api/silobolsas/{s['id']}/anular", json={}, headers=con_clave(est["h_dueno"])), 204)
    assert gasto(cliente, est) == ("0", 0, "0") and float(stock(cliente, est, vacia)) == 14


def test_sin_vacia_no_descuenta(cliente, est, vacia):
    assert guardar(cliente, est)["vacia"] is None
    assert guardar(cliente, est, nombre="Otra", vacia_id=None)["vacia"] is None
    assert float(stock(cliente, est, vacia)) == 14


def test_la_vacia_de_otro_establecimiento_no_existe(cliente, est, vacia, admin):
    otro = crear_establecimiento(admin, "Panel vacías vecino")
    h = con_cuenta(admin, otro["dueno"])
    r = cliente.post("/api/silobolsas", json=carga(est, vacia_id=vacia), headers=con_clave(h))
    assert (r.status_code, r.json()["mensaje"]) == (404, "Esa silobolsa vacía no existe.")
