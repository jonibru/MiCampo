"""API del panel: el pronóstico de cada campo (docs/api-panel.md; RF-01, RNF-16, pedido del 30/12/2026)."""
from datetime import datetime, timedelta

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from api.test_panel_ordenes import est, guardar, ok, pool  # noqa: F401  (fixtures)
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.fechas import ZONA
from micampo.panel.auth import VerificadorTokens
from micampo.panel.limites import MAXIMO_PRONOSTICO
from micampo.pronostico import AVISO, WeatherApi
from weatherapi import LUGARES, Red, respuesta


class Reloj:
    def __init__(self):
        self.hora = datetime(2026, 12, 3, 9, 40, tzinfo=ZONA)

    def __call__(self):
        return self.hora


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def red():
    return Red(respuesta())


@pytest.fixture
def cliente(pool, red, reloj):  # noqa: F811
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False, reloj=reloj,
                    pronostico=WeatherApi("secreta", reloj=reloj, abrir=red, dormir=lambda _s: None),
                    verificador=VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR))
    with TestClient(app) as c:
        yield c


def ubicar(cliente, est, lugar="Salta"):  # noqa: F811
    lat, lon = LUGARES[lugar][0]
    ok(cliente.patch(f"/api/campos/{est['campo']}", json={"ubicacion": {"latitud": lat, "longitud": lon}}, headers=est["h_dueno"]))


def pedir(cliente, est, quien="h_encargado"):  # noqa: F811
    return cliente.get(f"/api/campos/{est['campo']}/pronostico", headers=est[quien])


@pytest.mark.parametrize("lugar", LUGARES)
def test_tres_dias_para_el_dueno_y_el_encargado_con_un_solo_pedido(cliente, est, red, lugar):  # noqa: F811
    ubicar(cliente, est, lugar)
    r = ok(pedir(cliente, est))
    dia = {"lluvia_mm": "12.4", "prob_lluvia": 80, "viento_max_kmh": 22, "rafaga_max_kmh": 38, "viento_direccion": "SO",
           "temp_min_c": 21, "temp_max_c": 34}
    assert r == {"estado": "listo", "campo": {"id": str(est["campo"]), "nombre": "Campo"}, "actualizado_en": "2026-12-03T09:40:00-03:00",
                 "desactualizado": False, "dias": [{"fecha": f"2026-12-0{d}", **dia} for d in (3, 4, 5)],
                 "fuente": {"nombre": "WeatherAPI.com", "url": "https://www.weatherapi.com/"}, "aviso": AVISO}
    assert ok(pedir(cliente, est, "h_dueno")) == r
    assert len(red.urls) == 1 and "secreta" not in str(r)


def test_dato_viejo_sin_los_dias_que_pasaron_y_la_ventana_no_lo_usa(cliente, est, red, reloj):  # noqa: F811
    ubicar(cliente, est)
    ok(pedir(cliente, est))
    red.respuestas += [TimeoutError()]
    reloj.hora += timedelta(hours=20)
    r = ok(pedir(cliente, est))
    assert (r["desactualizado"], r["actualizado_en"]) == (True, "2026-12-03T09:40:00-03:00")
    assert [d["fecha"] for d in r["dias"]] == ["2026-12-04", "2026-12-05"]
    o = guardar(cliente, est)
    assert ok(cliente.get(f"/api/ordenes/{o['id']}/ventana", headers=est["h_dueno"])) == {"estado": "no_disponible"}


def test_sin_ubicacion_o_sin_pronostico(cliente, est, red):  # noqa: F811
    assert ok(pedir(cliente, est)) == {"estado": "sin_ubicacion"} and red.urls == []
    ubicar(cliente, est)
    red.respuestas[:] = [TimeoutError()]
    assert ok(pedir(cliente, est)) == {"estado": "no_disponible"}


def test_lo_que_no_vino_va_en_null(cliente, est, red):  # noqa: F811
    ubicar(cliente, est)
    red.respuestas[0]["forecast"]["forecastday"][0]["day"] = {}
    dia = ok(pedir(cliente, est))["dias"][0]
    assert [dia[k] for k in ("lluvia_mm", "prob_lluvia", "viento_max_kmh", "temp_min_c", "temp_max_c")] == [None] * 5


def test_un_campo_ajeno_no_existe_y_sin_sesion_no_se_pide(cliente, admin, est, red):  # noqa: F811
    ubicar(cliente, est)
    ajeno = con_cuenta(admin, crear_establecimiento(admin, "Vecino pronóstico")["dueno"])
    r = cliente.get(f"/api/campos/{est['campo']}/pronostico", headers=ajeno)
    assert (r.status_code, r.json()["mensaje"]) == (404, "El campo no existe.")
    assert cliente.get("/api/campos/x/pronostico", headers=est["h_dueno"]).status_code == 404
    assert cliente.get(f"/api/campos/{est['campo']}/pronostico").status_code == 401
    assert red.urls == []
    ok(pedir(cliente, est))
    r = cliente.get(f"/api/campos/{est['campo']}/pronostico", headers=ajeno)        # tampoco si ya está en la caché
    assert (r.status_code, r.json()["mensaje"]) == (404, "El campo no existe.") and len(red.urls) == 1


def test_limite_por_usuario_compartido_con_la_ventana(cliente, est):  # noqa: F811
    ubicar(cliente, est)
    o = guardar(cliente, est)
    ventana = ok(cliente.get(f"/api/ordenes/{o['id']}/ventana", headers=est["h_encargado"]))
    assert (ventana["fuente"]["nombre"], ventana["aviso"]) == ("WeatherAPI.com", AVISO)
    for _ in range(MAXIMO_PRONOSTICO - 1):
        ok(pedir(cliente, est))
    r = pedir(cliente, est)
    assert (r.status_code, r.json()["error"]) == (429, "demasiados_pedidos") and int(r.headers["Retry-After"]) > 60
    assert cliente.get(f"/api/ordenes/{o['id']}/ventana", headers=est["h_encargado"]).status_code == 429
    ok(pedir(cliente, est, "h_dueno"))                                # a otra persona no la frena


def test_sin_la_clave_no_hay_pronostico_y_lo_demas_anda(pool, est, reloj):  # noqa: F811
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False, reloj=reloj,
                    verificador=VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR))
    with TestClient(app) as c:
        ubicar(c, est)
        assert ok(pedir(c, est)) == {"estado": "no_disponible"}
