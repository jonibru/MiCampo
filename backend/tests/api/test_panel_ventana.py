"""API del panel: la ubicación de cada campo y la ventana para pulverizar de una orden (docs/api-panel.md; RF-46, RF-01)."""
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from api.test_panel_ordenes import con_clave, est, guardar, ok, pool  # noqa: F401  (fixtures)
from clima import PronosticoFalso, tiempo
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.fechas import ZONA
from micampo.operaciones.ventana import MEDIR, SIN_LLUVIA
from micampo.panel.auth import VerificadorTokens
from micampo.pronostico import AVISO, FUENTE

PUNTO = {"latitud": "-33.12346", "longitud": "-61.5"}


@pytest.fixture
def pronostico():
    return PronosticoFalso(replace(tiempo(), actualizado_en=datetime(2026, 12, 3, 7, tzinfo=ZONA)))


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
        "estado": "tramos", "nota": f"{SIN_LLUVIA} {MEDIR}", "fuente": FUENTE, "aviso": AVISO, "actualizado_en": "2026-12-03T07:00:00-03:00", "dias": [
            {"fecha": f"2026-12-0{n}", "nombre": nombre, "motivo": None, "tramos": [
                {"horario": "de 8 a 14 h", "desde": f"2026-12-0{n}T08:00:00-03:00", "hasta": f"2026-12-0{n}T14:00:00-03:00", "de_noche": False,
                 "con_cuidado": False, "avisos": [], "resumen": "Delta T de 5, viento de 10 km/h, ráfagas de hasta 15."}]}
            for n, nombre in ((3, "jueves 3/12"), (4, "viernes 4/12"))]}
    assert pronostico.pedidos == [("-33.12346", "-61.50000")]


def test_la_nota_dice_hasta_cuando_alcanza_el_pronostico(cliente, est, pronostico):
    ok(ubicar(cliente, est, PUNTO))
    pronostico.dado = replace(pronostico.dado, momentos=pronostico.dado.momentos[:48])
    v = ventana(cliente, est, guardar(cliente, est))
    assert v["nota"] == f"{SIN_LLUVIA} Por ahora el pronóstico alcanza para mirar hasta las 17 h del viernes 4/12. {MEDIR}"


def test_pronostico_y_orden_comparten_la_ubicacion_heredada_en_cada_consulta(cliente, est, pronostico):
    pronostico.dado = replace(pronostico.dado, actualizado_en=datetime(2026, 12, 3, 7, tzinfo=ZONA))
    h = est["h_dueno"]
    ruta_campo = f"/api/campos/{est['campo']}"
    ruta_zonas = "/api/puntos-lluvia"
    orden = guardar(cliente, est)

    def consulta(ubicacion, zonas=()):
        campo, = ok(cliente.get("/api/campos", headers=h))["campos"]
        assert campo["ubicacion_heredada_de"] == [{"id": z["id"], "nombre": z["nombre"]} for z in zonas]
        pronostico.pedidos.clear()
        p = ok(cliente.get(f"{ruta_campo}/pronostico", headers=est["h_encargado"]))
        v = ventana(cliente, est, orden)
        if ubicacion is None:
            assert p["estado"] == v["estado"] == "sin_ubicacion" and not pronostico.pedidos
        else:
            assert (p["estado"], v["estado"]) == ("listo", "tramos")
            assert [tuple(map(Decimal, punto)) for punto in pronostico.pedidos] == [tuple(map(Decimal, ubicacion))] * 2
        return campo["ubicacion"]

    assert consulta(None) is None
    casa = ok(cliente.post(ruta_zonas, headers=h, json={"nombre": "Casa", "ubicacion": PUNTO}), 201)
    rivas = ok(cliente.post(ruta_zonas, headers=h, json={"nombre": "Rivas"}), 201)
    for z in (casa, rivas):
        ok(cliente.put(f"{ruta_zonas}/{z['id']}/campos", headers=h, json={"campos": [str(est["campo"])]}))
    assert consulta(("-33.12346", "-61.5"), (casa,)) is None

    ruta_rivas = f"{ruta_zonas}/{rivas['id']}"
    ok(cliente.patch(ruta_rivas, headers=h, json={"ubicacion": {"latitud": "-33.72345", "longitud": "-62.3"}}))
    assert consulta(("-33.423455", "-61.9"), (casa, rivas)) is None
    ok(cliente.post(f"{ruta_rivas}/archivar", headers=h))
    assert consulta(("-33.423455", "-61.9"), (casa, rivas)) is None

    propia = {"latitud": "-30", "longitud": "-60"}
    ok(ubicar(cliente, est, propia))
    assert consulta(("-30", "-60")) == propia
    ok(ubicar(cliente, est, None))
    assert consulta(("-33.423455", "-61.9"), (casa, rivas)) is None

    ok(cliente.patch(ruta_rivas, headers=h, json={"ubicacion": None}))
    assert consulta(("-33.12346", "-61.5"), (casa,)) is None
    ok(cliente.put(f"{ruta_zonas}/{casa['id']}/campos", headers=h, json={"campos": []}))
    assert consulta(None) is None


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
