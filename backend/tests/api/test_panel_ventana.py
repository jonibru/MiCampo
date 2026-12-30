"""API del panel: la ubicación de cada campo y la ventana para pulverizar de una orden (docs/api-panel.md; RF-46, RF-01)."""
from datetime import datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from api.test_panel_ordenes import con_clave, est, guardar, ok, pool  # noqa: F401  (fixtures)
from clima import PronosticoFalso, tiempo
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.fechas import ZONA
from micampo.operaciones.ventana import MEDIR
from micampo.panel.auth import VerificadorTokens
from micampo.pronostico import AVISO, FUENTE

PUNTO = {"latitud": "-33.12346", "longitud": "-61.5"}


@pytest.fixture
def pronostico():
    return PronosticoFalso(tiempo())


@pytest.fixture
def cliente(pool, pronostico):
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False, pronostico=pronostico,
                    verificador=VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR),
                    reloj=lambda: datetime(2026, 12, 3, 7, 12, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


def ubicar(cliente, est, punto, quien="h_dueno"):
    return cliente.patch(f"/api/campos/{est['campo']}", json={"ubicacion": punto}, headers=est[quien])


def ventana(cliente, est, o, quien="h_encargado"):
    return ok(cliente.get(f"/api/ordenes/{o['id']}/ventana", headers=est[quien]))


def test_poner_cambiar_y_sacar_la_ubicacion(cliente, est):
    c = ok(ubicar(cliente, est, {"latitud": "-33,123456", "longitud": "-61.5"}))
    assert (c["ubicacion"], c["nombre"]) == (PUNTO, "Campo")
    c = ok(cliente.patch(f"/api/campos/{est['campo']}", json={"nombre": "La Loma"}, headers=est["h_dueno"]))
    assert (c["ubicacion"], c["nombre"]) == (PUNTO, "La Loma")          # renombrar no la toca
    assert ok(ubicar(cliente, est, None))["ubicacion"] is None


@pytest.mark.parametrize("punto", [
    {}, "x", [1], {"latitud": "-33"}, {"latitud": -33.1, "longitud": -61.5}, {"latitud": "x", "longitud": "-61"}, {"latitud": "NaN", "longitud": "-61"},
    {"latitud": "33.1", "longitud": "-61.5"}, {"latitud": "-61.5", "longitud": "-33.1"}, {"latitud": "-1e30", "longitud": "-61"}])
def test_ubicaciones_que_no_valen(cliente, est, punto):
    r = ubicar(cliente, est, punto)
    assert (r.status_code, r.json()["campo"]) == (422, "ubicacion")


def test_el_encargado_no_la_cambia_ni_nadie_de_otro_establecimiento(cliente, admin, est):
    assert ubicar(cliente, est, PUNTO, "h_encargado").status_code == 403
    otro = crear_establecimiento(admin, "Vecino ventana")
    h = con_cuenta(admin, otro["dueno"])
    assert cliente.patch(f"/api/campos/{est['campo']}", json={"ubicacion": PUNTO}, headers=h).status_code == 404
    assert cliente.get(f"/api/ordenes/{guardar(cliente, est)['id']}/ventana", headers=h).status_code == 404


def test_la_ventana_de_una_orden(cliente, est, pronostico):
    ok(ubicar(cliente, est, PUNTO))
    v = ventana(cliente, est, guardar(cliente, est))
    assert v == {
        "estado": "lista", "nota": MEDIR, "fuente": FUENTE, "aviso": AVISO, "noche": {"cuando": None, "motivo": "hay muy poco viento"},
        "dia": {"cuando": "jueves 3/12 de 8 a 18 h", "desde": "2026-12-03T08:00:00-03:00", "hasta": "2026-12-03T18:00:00-03:00",
                "con_cuidado": False, "avisos": [],
                "resumen": "Delta T de 5, viento de 10 km/h, ráfagas de hasta 15. Sin lluvia probable hasta 6 horas después."}}
    assert pronostico.pedidos == [("-33.12346", "-61.50000")]


def test_sin_ubicacion_o_sin_pronostico_la_orden_sigue_andando(cliente, est, pronostico):
    o = guardar(cliente, est)
    assert ventana(cliente, est, o) == {"estado": "sin_ubicacion"}
    ok(ubicar(cliente, est, PUNTO))
    pronostico.dado = None
    assert ventana(cliente, est, o) == {"estado": "no_disponible"}


def test_no_va_en_una_hecha_ni_con_dron(cliente, est, pronostico):
    ok(ubicar(cliente, est, PUNTO))
    dron, hecha = guardar(cliente, est, equipo="dron"), guardar(cliente, est)
    ok(cliente.post(f"/api/ordenes/{hecha['id']}/hecha", json={}, headers=con_clave(est["h_dueno"])), 201)
    assert [ventana(cliente, est, o) for o in (dron, hecha)] == [{"estado": "no_corresponde"}] * 2
    assert pronostico.pedidos == []
