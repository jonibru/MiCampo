"""API del panel: el pronóstico de cada campo y de cada zona de lluvia (docs/api-panel.md; RF-01, RF-35, RNF-16, pedidos del
30/12/2026)."""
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


@pytest.fixture
def zona(cliente, est):  # noqa: F811
    return ok(cliente.post("/api/puntos-lluvia", json={"nombre": "Rivas"}, headers=est["h_dueno"]), 201)["id"]


def ubicar_zona(cliente, est, zona, lugar="Salta"):  # noqa: F811
    lat, lon = LUGARES[lugar][0]
    ok(cliente.patch(f"/api/puntos-lluvia/{zona}", json={"ubicacion": {"latitud": lat, "longitud": lon}}, headers=est["h_dueno"]))


def pedir_zona(cliente, est, zona, quien="h_encargado"):  # noqa: F811
    return cliente.get(f"/api/puntos-lluvia/{zona}/pronostico", headers=est[quien])


def pedir(cliente, est, quien="h_encargado"):  # noqa: F811
    return cliente.get(f"/api/campos/{est['campo']}/pronostico", headers=est[quien])


@pytest.mark.parametrize("lugar", LUGARES)
def test_tres_dias_para_el_dueno_y_el_encargado_con_un_solo_pedido(cliente, est, red, lugar):  # noqa: F811
    ubicar(cliente, est, lugar)
    r = ok(pedir(cliente, est))
    franjas, horas = r.pop("franjas"), r.pop("horas")
    assert (len(horas), horas[0]["hora"], horas[-1]["hora"]) == (72, "2026-12-03T00:00:00-03:00", "2026-12-05T23:00:00-03:00")  # con las que pasaron
    assert horas[9] == {"hora": "2026-12-03T09:00:00-03:00", "temp_c": 25, "prob_lluvia": 0, "lluvia_mm": "0", "viento_kmh": 10}
    assert (len(franjas), franjas[-1]["hasta"]) == (21, "2026-12-06T00:00:00-03:00")       # a las 9:40: la de 9 a 12 es la primera
    assert franjas[0] == {"desde": "2026-12-03T09:00:00-03:00", "hasta": "2026-12-03T12:00:00-03:00", "lluvia_mm": "0", "prob_lluvia": 0,
                          "viento_max_kmh": 10, "rafaga_max_kmh": 26, "viento_direccion": "N", "temp_min_c": 25, "temp_max_c": 25,
                          "cielo": "sol", "humedad_min": 60, "humedad_max": 60, "delta_t_min": "5.5", "delta_t_max": "5.5", "delta_t_estado": "bueno"}
    assert (franjas[2]["viento_max_kmh"], franjas[2]["viento_direccion"]) == (22, "SO")     # de 15 a 18
    dia = {"lluvia_mm": "12.4", "prob_lluvia": 80, "viento_min_kmh": 10, "viento_max_kmh": 22, "rafaga_max_kmh": 38, "viento_direccion": "SO",
           "temp_min_c": 21, "temp_max_c": 34, "humedad_min": 60, "humedad_max": 60, "cielo": "lluvia", "cielo_noche": "luna", "horas_sol": 11}
    assert r == {"estado": "listo", "campo": {"id": str(est["campo"]), "nombre": "Campo"}, "actualizado_en": "2026-12-03T09:40:00-03:00",
                 "desactualizado": False, "dias": [{"fecha": f"2026-12-0{d}", **dia} for d in (3, 4, 5)],
                 "delta_t_limites": {"minimo": 2.0, "bueno_hasta": 8.0, "maximo": 10.0},
                 "fuente": {"nombre": "WeatherAPI.com", "url": "https://www.weatherapi.com/"}, "aviso": AVISO}
    assert ok(pedir(cliente, est, "h_dueno")) == {**r, "franjas": franjas, "horas": horas}
    assert len(red.urls) == 1 and "secreta" not in str(r)


def test_dato_viejo_sin_los_dias_que_pasaron_y_la_ventana_no_lo_usa(cliente, est, red, reloj):  # noqa: F811
    ubicar(cliente, est)
    ok(pedir(cliente, est))
    red.respuestas += [TimeoutError()]
    reloj.hora += timedelta(hours=20)
    r = ok(pedir(cliente, est))
    assert (r["desactualizado"], r["actualizado_en"]) == (True, "2026-12-03T09:40:00-03:00")
    assert [d["fecha"] for d in r["dias"]] == ["2026-12-04", "2026-12-05"]
    assert (len(r["horas"]), r["horas"][0]["hora"]) == (48, "2026-12-04T00:00:00-03:00")
    assert r["franjas"][0]["desde"] == "2026-12-04T03:00:00-03:00"                     # son las 5:40 del otro día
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
    assert [dia[k] for k in ("lluvia_mm", "prob_lluvia", "viento_max_kmh", "temp_min_c", "temp_max_c", "cielo")] == [None] * 6


def test_sin_el_viento_de_una_hora_no_hay_minimo_del_dia(cliente, est, red):  # noqa: F811
    ubicar(cliente, est)
    del red.respuestas[0]["forecast"]["forecastday"][0]["hour"][3]["wind_kph"]
    r = ok(pedir(cliente, est))
    assert [(d["viento_min_kmh"], d["viento_max_kmh"]) for d in r["dias"]] == [(None, 22), (10, 22), (10, 22)]
    assert [h["viento_kmh"] for h in r["horas"][2:5]] == [10, None, 10]


def test_una_franja_con_una_hora_sin_lluvia_va_en_null(cliente, est, red):  # noqa: F811
    ubicar(cliente, est)
    red.respuestas[0]["forecast"]["forecastday"][0]["hour"][10]["precip_mm"] = None
    franjas = ok(pedir(cliente, est))["franjas"]
    assert [f["lluvia_mm"] for f in franjas[:2]] == [None, "0"] and franjas[0]["viento_max_kmh"] == 10


def test_sin_humedad_nubes_ni_condicion_el_resto_sigue(cliente, est, red):  # noqa: F811
    ubicar(cliente, est)
    hora = red.respuestas[0]["forecast"]["forecastday"][0]["hour"][10]
    for dato in ("humidity", "cloud", "condition"):
        del hora[dato]
    r = ok(pedir(cliente, est))
    f = r["franjas"][0]
    assert [f[k] for k in ("humedad_min", "humedad_max", "delta_t_min", "delta_t_max", "delta_t_estado", "cielo")] == [None] * 6
    assert (f["temp_min_c"], f["lluvia_mm"], r["franjas"][1]["delta_t_estado"]) == (25, "0", "bueno")
    assert [d["horas_sol"] for d in r["dias"]] == [None, 11, 11]
    assert [(d["humedad_min"], d["humedad_max"]) for d in r["dias"]] == [(None, None), (60, 60), (60, 60)]


def test_el_de_una_zona_es_igual_y_lo_ven_los_dos(cliente, est, zona, red):  # noqa: F811
    assert ok(pedir_zona(cliente, est, zona)) == {"estado": "sin_ubicacion"} and red.urls == []
    ubicar_zona(cliente, est, zona)
    r = ok(pedir_zona(cliente, est, zona))
    assert r["zona"] == {"id": zona, "nombre": "Rivas"} and "campo" not in r
    assert ok(pedir_zona(cliente, est, zona, "h_dueno")) == r
    ubicar(cliente, est)
    del_campo = ok(pedir(cliente, est))
    assert {k: v for k, v in r.items() if k != "zona"} == {k: v for k, v in del_campo.items() if k != "campo"} and len(red.urls) == 1
    assert ok(cliente.get("/api/campos", headers=est["h_dueno"]))["campos"][0]["zonas_lluvia"] == []      # mirar no la asigna


def test_una_zona_archivada_sigue_dando_su_pronostico(cliente, est, zona):  # noqa: F811
    """Como en los campos que la tienen asignada: archivada, su ubicación sigue contando."""
    ubicar_zona(cliente, est, zona)
    ok(cliente.post(f"/api/puntos-lluvia/{zona}/archivar", headers=est["h_dueno"]))
    assert ok(pedir_zona(cliente, est, zona))["estado"] == "listo"


def test_una_zona_ajena_no_existe_y_sin_sesion_no_se_pide(cliente, admin, est, zona, red):  # noqa: F811
    ubicar_zona(cliente, est, zona)
    ok(pedir_zona(cliente, est, zona))
    ajeno = con_cuenta(admin, crear_establecimiento(admin, "Vecino de la zona")["dueno"])
    r = cliente.get(f"/api/puntos-lluvia/{zona}/pronostico", headers=ajeno)
    inexistente = cliente.get("/api/puntos-lluvia/00000000-0000-4000-8000-000000000000/pronostico", headers=est["h_dueno"])
    assert r.status_code == inexistente.status_code == 404 and r.json() == inexistente.json()
    assert r.json()["mensaje"] == "El punto de lluvia no existe."
    assert cliente.get("/api/puntos-lluvia/x/pronostico", headers=est["h_dueno"]).status_code == 404
    assert cliente.get(f"/api/puntos-lluvia/{zona}/pronostico").status_code == 401 and len(red.urls) == 1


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


def test_limite_por_usuario_compartido_con_la_ventana_y_las_zonas(cliente, est, zona):  # noqa: F811
    ubicar(cliente, est)
    ubicar_zona(cliente, est, zona)
    o = guardar(cliente, est)
    ventana = ok(cliente.get(f"/api/ordenes/{o['id']}/ventana", headers=est["h_encargado"]))
    assert (ventana["fuente"]["nombre"], ventana["aviso"]) == ("WeatherAPI.com", AVISO)
    for _ in range(MAXIMO_PRONOSTICO - 1):
        ok(pedir(cliente, est))
    r = pedir(cliente, est)
    assert (r.status_code, r.json()["error"]) == (429, "demasiados_pedidos") and int(r.headers["Retry-After"]) > 60
    assert cliente.get(f"/api/ordenes/{o['id']}/ventana", headers=est["h_encargado"]).status_code == 429
    assert pedir_zona(cliente, est, zona).status_code == 429
    ok(pedir(cliente, est, "h_dueno"))                                # a otra persona no la frena


def test_sin_la_clave_no_hay_pronostico_y_lo_demas_anda(pool, est, reloj):  # noqa: F811
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False, reloj=reloj,
                    verificador=VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR))
    with TestClient(app) as c:
        ubicar(c, est)
        assert ok(pedir(c, est)) == {"estado": "no_disponible"}
