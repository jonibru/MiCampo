"""API del panel: la zona de lluvia de cada campo y lote (docs/api-panel.md; RF-35)."""
import uuid

import pytest
from api.test_panel_lluvias import cliente, con_cuenta, est, pool  # noqa: F401  (fixtures)

HOY = "2026-12-03"


@pytest.fixture
def x(cliente, est):
    h = est["h_dueno"]

    def crear(ruta, **datos):
        r = cliente.post(ruta, json=datos, headers=h)
        assert r.status_code == 201, r.text
        return r.json()["id"]
    ids = {n: crear("/api/puntos-lluvia", nombre=n) for n in ("Casa", "Rivas")}
    ids["campo"] = crear("/api/campos", nombre="Campo con zonas")
    return ids | {n: crear("/api/lotes", campo_id=ids["campo"], nombre=n, ha_limpias="10") for n in ("L1", "L2")}


def campo(cliente, h, x):
    return next(c for c in cliente.get("/api/campos", headers=h).json()["campos"] if c["id"] == x["campo"])


def test_elegir_los_campos_de_una_zona_y_la_excepcion_de_un_lote(cliente, est, x):
    h = est["h_dueno"]
    assert campo(cliente, h, x)["zonas_lluvia"] == []
    r = cliente.put(f"/api/puntos-lluvia/{x['Casa']}/campos", json={"campos": [x["campo"]]}, headers=h)
    assert (r.status_code, r.json()["nombre"]) == (200, "Casa")
    r = cliente.patch(f"/api/lotes/{x['L2']}", json={"zonas_lluvia": [x["Rivas"]]}, headers=h)
    assert r.json()["zonas_lluvia"] == {"propias": True, "zonas": [{"id": x["Rivas"], "nombre": "Rivas"}]}
    c = campo(cliente, h, x)
    assert c["zonas_lluvia"] == [{"id": x["Casa"], "nombre": "Casa"}]
    assert c["lotes"][0]["zonas_lluvia"] == {"propias": False, "zonas": [{"id": x["Casa"], "nombre": "Casa"}]}

    datos = {"fecha": HOY, "mediciones": [{"punto_id": x["Casa"], "mm": "20"}]}
    assert cliente.post("/api/lluvias/mediciones", json=datos, headers=h).status_code == 201
    lista = cliente.get("/api/lluvias", headers=h).json()
    assert lista["total_mm"] == "10.0"
    assert {tuple(g["zonas"]): g["dias"] for g in lista["por_zonas"]} == {
        (x["Casa"],): [{"fecha": HOY, "mm": "20.0", "sin_medir": []}],
        (x["Rivas"],): [{"fecha": HOY, "mm": "0.0", "sin_medir": ["Rivas"]}]}

    def del_lote(lote):
        cuerpo = cliente.get(f"/api/lotes/{x[lote]}/historial", headers=h).json()
        assert cuerpo["lote"]["zonas_lluvia"]["propias"] is (lote == "L2")
        return [c["lluvia"]["mm"] for c in cuerpo["cargas"] if c["tipo"] == "lluvia"]
    assert (del_lote("L1"), del_lote("L2")) == (["20.0"], [])
    assert cliente.get(f"/api/historial?lote={x['L2']}", headers=h).json()["total"] == 0


def test_sin_zonas_elegidas_no_hay_nada_por_zonas(cliente, est, x):
    assert cliente.get("/api/lluvias", headers=est["h_dueno"]).json()["por_zonas"] == []


@pytest.mark.parametrize("cuerpo", [{}, {"campos": "x"}, {"campos": [None]}, {"campos": ["x"]}, {"campos": [str(uuid.uuid4())]}])
def test_campos_que_no_valen(cliente, est, x, cuerpo):
    r = cliente.put(f"/api/puntos-lluvia/{x['Casa']}/campos", json=cuerpo, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "campos")


@pytest.mark.parametrize("zonas", ["x", [3], ["x"], [str(uuid.uuid4())]])
def test_zonas_que_no_valen(cliente, est, x, zonas):
    r = cliente.patch(f"/api/lotes/{x['L1']}", json={"zonas_lluvia": zonas}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "zonas_lluvia")


def test_el_encargado_no_las_cambia(cliente, est, x):
    r = cliente.put(f"/api/puntos-lluvia/{x['Casa']}/campos", json={"campos": [x["campo"]]}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")
