"""API del panel: puntos de lluvia y mediciones por punto (docs/api-panel.md; RF-35, RNF-01, RNF-16)."""
import uuid

import pytest
from api.test_panel_lluvias import cliente, con_cuenta, est, pool  # noqa: F401  (fixtures)
from db.helpers import crear_establecimiento

HOY = "2026-12-03"


def crear(cliente, h, nombre):
    r = cliente.post("/api/puntos-lluvia", json={"nombre": nombre}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def puntos(cliente, est):
    return {n: crear(cliente, est["h_dueno"], n) for n in ("Casa", "Rivas", "Estancia", "Gustavo")}


def cuerpo(puntos, **mm):
    return {"fecha": HOY, "mediciones": [{"punto_id": puntos.get(n), "mm": v} for n, v in mm.items()]}


def test_comparacion_zonas_de_los_ultimos_30_dias(cliente, est, puntos):
    h = est["h_dueno"]
    for fecha, medidas in [("2026-11-03", {"Casa": "99"}), ("2026-11-04", {"Casa": "6.5"}),
                           (HOY, {"Rivas": "0", "Gustavo": "20"}), (HOY, {"general": "4"})]:
        r = cliente.post("/api/lluvias/mediciones", json={**cuerpo(puntos, **medidas), "fecha": fecha}, headers=h)
        assert r.status_code == 201, r.text
    assert cliente.post(f"/api/puntos-lluvia/{puntos['Gustavo']}/archivar", headers=h).status_code == 200
    r = cliente.get("/api/lluvias?desde=2026-11-01", headers=est["h_encargado"])
    assert r.json()["zonas_por_dia"][HOY] == {id: nombre for nombre, id in puntos.items()}
    assert r.json()["comparacion_zonas"] == {
        "general_mm": "4.0",
        "zonas": [{"id": puntos["Casa"], "mm": "6.5", "total_mm": "10.5", "sin_medir": [HOY]},
                  {"id": puntos["Estancia"], "mm": None, "total_mm": "4.0", "sin_medir": ["2026-11-04", HOY]},
                  {"id": puntos["Rivas"], "mm": "0.0", "total_mm": "4.0", "sin_medir": ["2026-11-04"]}],
    }
    assert r.json()["dias"][-1] == {"fecha": HOY, "mm": "9.0", "puntos": 4}


def test_comparacion_distingue_cero_medido_y_zona_sin_registros(cliente, est, puntos):
    h = est["h_dueno"]
    r = cliente.post("/api/lluvias/mediciones", json=cuerpo(puntos, Rivas="0"), headers=h)
    assert r.status_code == 201, r.text
    zonas = cliente.get("/api/lluvias", headers=h).json()["comparacion_zonas"]["zonas"]
    totales = {zona["id"]: zona["total_mm"] for zona in zonas}
    assert totales[puntos["Rivas"]] == "0.0"
    assert totales[puntos["Casa"]] is None


def test_puntos_crear_listar_renombrar_y_archivar(cliente, est, puntos):
    h = est["h_dueno"]
    assert [p["nombre"] for p in cliente.get("/api/puntos-lluvia", headers=h).json()["puntos"]] == [
        "Casa", "Estancia", "Gustavo", "Rivas"]
    r = cliente.patch(f"/api/puntos-lluvia/{puntos['Rivas']}", json={"nombre": "Lo de Rivas"}, headers=h)
    assert r.json() == {"id": puntos["Rivas"], "nombre": "Lo de Rivas", "archivado": False, "ubicacion": None}
    assert cliente.post(f"/api/puntos-lluvia/{puntos['Casa']}/archivar", headers=h).json()["archivado"] is True
    assert len(cliente.get("/api/puntos-lluvia", headers=h).json()["puntos"]) == 3
    assert len(cliente.get("/api/puntos-lluvia?archivados=1", headers=h).json()["puntos"]) == 4
    assert cliente.post(f"/api/puntos-lluvia/{puntos['Casa']}/desarchivar", headers=h).json()["archivado"] is False


def test_errores_de_los_puntos(cliente, est, puntos):
    h = est["h_dueno"]
    r = cliente.post("/api/puntos-lluvia", json={"nombre": "casa"}, headers=h)
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "nombre", "Ya hay un punto de lluvia con ese nombre.")
    assert cliente.post("/api/puntos-lluvia", json={"nombre": 3}, headers=h).status_code == 422
    assert cliente.patch(f"/api/puntos-lluvia/{uuid.uuid4()}", json={"nombre": "X"}, headers=h).status_code == 404
    assert cliente.get("/api/puntos-lluvia").status_code == 401


def test_el_encargado_crea_y_carga_pero_no_archiva(cliente, est):
    punto = crear(cliente, est["h_encargado"], "Molino")
    r = cliente.post(f"/api/puntos-lluvia/{punto}/archivar", headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")


def test_solo_el_dueño_pone_o_saca_la_ubicacion(cliente, admin, est, puntos):
    h = est["h_dueno"]
    h_enc = est["h_encargado"]
    ruta = f"/api/puntos-lluvia/{puntos['Casa']}"
    ubicacion = {"latitud": "-27.56853", "longitud": "-61.13742"}
    assert cliente.patch(ruta, headers=h_enc, json={"ubicacion": ubicacion}).status_code == 403
    assert cliente.post("/api/puntos-lluvia", headers=h_enc, json={"nombre": "Norte", "ubicacion": ubicacion}).status_code == 403
    otro = con_cuenta(admin, crear_establecimiento(admin, "Vecino zona")["dueno"])
    assert cliente.patch(ruta, headers=otro, json={"ubicacion": ubicacion}).status_code == 404

    r = cliente.patch(ruta, headers=h, json={"nombre": "Casco", "ubicacion": {**ubicacion, "latitud": "27.56853"}})
    assert (r.status_code, r.json()["campo"]) == (422, "ubicacion")
    casa = next(p for p in cliente.get("/api/puntos-lluvia", headers=h_enc).json()["puntos"] if p["id"] == puntos["Casa"])
    assert (casa["nombre"], casa["ubicacion"]) == ("Casa", None)
    assert cliente.patch(ruta, headers=h, json={"ubicacion": ubicacion}).json()["ubicacion"] == ubicacion
    assert cliente.patch(ruta, headers=h, json={"nombre": "Casco"}).json()["ubicacion"] == ubicacion
    assert cliente.patch(ruta, headers=h_enc, json={"ubicacion": None}).status_code == 403
    assert cliente.patch(ruta, headers=h, json={"ubicacion": None}).json()["ubicacion"] is None


def test_revisar_y_guardar_mediciones(cliente, est, puntos):
    h, datos = est["h_dueno"], cuerpo(puntos, Casa="15", Rivas="20", Estancia="40", Gustavo="15")
    r = cliente.post("/api/lluvias/mediciones/revisar", json=datos, headers=h).json()
    assert (r["promedio_mm"], r["puntos"], r["avisos"], r["mediciones"][0]) == ("22.5", 4, [], {"punto_id": puntos["Casa"], "mm": "15.0"})
    r = cliente.post("/api/lluvias/mediciones", json=datos, headers=h)
    assert r.status_code == 201 and (r.json()["promedio_mm"], r.json()["puntos"]) == ("22.5", 4)
    assert r.json()["lluvias"][0]["punto"] == {"id": puntos["Casa"], "nombre": "Casa"}
    lista = cliente.get("/api/lluvias", headers=h).json()
    assert (lista["total_mm"], lista["dias"], len(lista["lluvias"])) == ("22.5", [{"fecha": HOY, "mm": "22.5", "puntos": 4}], 4)
    r = cliente.post("/api/lluvias/mediciones/revisar", json=cuerpo(puntos, Casa="3"), headers=h).json()
    assert r["avisos"] == ["Ojo: ese día ya hay 15 mm cargados en Casa."]


def test_los_puntos_sin_cargar_cuentan_como_cero_y_la_general_en_todos(cliente, est, puntos):
    h = est["h_dueno"]
    assert cliente.post("/api/lluvias/mediciones", json=cuerpo(puntos, Casa="20"), headers=h).json()["promedio_mm"] == "5.0"
    assert cliente.post("/api/lluvias", json={"fecha": HOY, "mm": "3"}, headers=h).status_code == 201
    lista = cliente.get("/api/lluvias", headers=h).json()
    assert (lista["dias"], len(lista["lluvias"])) == ([{"fecha": HOY, "mm": "8.0", "puntos": 4}], 2)
    assert lista["zonas_por_dia"] == {HOY: {id: nombre for nombre, id in puntos.items()}}


def test_la_misma_clave_no_carga_dos_veces(cliente, est, puntos):
    h = {**est["h_dueno"], "Idempotency-Key": str(uuid.uuid4())}
    datos = cuerpo(puntos, Casa="15", Rivas="20")
    primera, segunda = (cliente.post("/api/lluvias/mediciones", json=datos, headers=h) for _ in range(2))
    assert primera.json() == segunda.json()
    assert len(cliente.get("/api/lluvias", headers=h).json()["lluvias"]) == 2


@pytest.mark.parametrize("mediciones, campo", [
    ([], "mediciones"), ("x", "mediciones"), ([3], "mediciones"), ([{"punto_id": None}], "mediciones.0.mm"),
    ([{"punto_id": None, "mm": 5}], "mediciones.0.mm"), ([{"punto_id": "x", "mm": "5"}], "mediciones.0.punto_id"),
    ([{"punto_id": None, "mm": "5"}, {"punto_id": str(uuid.uuid4()), "mm": "5"}], "mediciones.1.punto_id"),
    ([{"punto_id": None, "mm": "1001"}], "mediciones.0.mm")])
def test_mediciones_que_no_valen(cliente, est, mediciones, campo):
    r = cliente.post("/api/lluvias/mediciones", json={"fecha": HOY, "mediciones": mediciones}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, campo)
    assert cliente.get("/api/lluvias", headers=est["h_dueno"]).json()["lluvias"] == []


def test_no_se_ven_ni_se_usan_los_puntos_de_otro_establecimiento(cliente, admin, est, puntos):
    otro = crear_establecimiento(admin, "Puntos API vecino")
    h = con_cuenta(admin, otro["dueno"])
    assert cliente.get("/api/puntos-lluvia?archivados=1", headers=h).json() == {"puntos": []}
    assert cliente.patch(f"/api/puntos-lluvia/{puntos['Casa']}", json={"nombre": "X"}, headers=h).status_code == 404
    assert cliente.post("/api/lluvias/mediciones", json=cuerpo(puntos, Casa="5"), headers=h).status_code == 422
