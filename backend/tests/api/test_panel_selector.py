"""API del panel: cambiar entre los establecimientos propios (RF-28, RNF-16). Contrato: docs/api-panel.md.

Solo se pasa a un establecimiento con membresía activa; uno ajeno o dado de baja no existe (404) y la sesión no se
mueve. El elegido queda como el último usado, el mismo que toma el bot."""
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
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 17, 10, 0, tzinfo=ZONA))
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def dos(admin):
    """Un dueño de dos establecimientos (en el segundo, encargado) y un establecimiento ajeno."""
    a = crear_establecimiento(admin, "Selector A")
    b = crear_establecimiento(admin, "Selector B")
    ajeno = crear_establecimiento(admin, "Selector ajeno")
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (a["dueno"], b["est"]))
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (a["est"], a["dueno"]))
    return {"a": a, "b": b, "ajeno": ajeno, "h": con_cuenta(admin, a["dueno"]), "usuario": a["dueno"]}


def elegir(cliente, h, est_id):
    return cliente.post("/api/yo/establecimiento", json={"establecimiento_id": str(est_id)}, headers=h)


def ultimo(admin, usuario):
    return admin.execute("select ultimo_establecimiento_id from usuario where id = %s", (usuario,)).fetchone()[0]


def lotes(cliente, h):
    r = cliente.get("/api/campos", headers=h)
    assert r.status_code == 200, r.text
    return {l["id"] for c in r.json()["campos"] for l in c["lotes"]}


def test_yo_lista_los_establecimientos_activos_del_usuario(cliente, dos):
    yo = cliente.get("/api/yo", headers=dos["h"]).json()
    assert yo["establecimiento"]["id"] == str(dos["a"]["est"])
    assert {(e["id"], e["nombre"], e["rol"]) for e in yo["establecimientos"]} == {
        (str(dos["a"]["est"]), "Selector A", "dueno"), (str(dos["b"]["est"]), "Selector B", "encargado")}


def test_con_un_solo_establecimiento_la_lista_trae_solo_ese(cliente, admin, dos):
    yo = cliente.get("/api/yo", headers=con_cuenta(admin, dos["ajeno"]["dueno"])).json()
    assert [e["id"] for e in yo["establecimientos"]] == [str(dos["ajeno"]["est"])]


def test_cambia_de_establecimiento_y_los_datos_son_los_del_elegido(cliente, admin, dos):
    assert lotes(cliente, dos["h"]) == {str(dos["a"]["lote"])}
    r = elegir(cliente, dos["h"], dos["b"]["est"])
    assert r.status_code == 200, r.text
    assert (r.json()["establecimiento"]["id"], r.json()["rol"]) == (str(dos["b"]["est"]), "encargado")
    assert ultimo(admin, dos["usuario"]) == dos["b"]["est"]
    assert cliente.get("/api/yo", headers=dos["h"]).json()["establecimiento"]["id"] == str(dos["b"]["est"])
    assert lotes(cliente, dos["h"]) == {str(dos["b"]["lote"])}


def test_el_rol_y_la_visibilidad_son_los_del_elegido(cliente, admin, dos):
    """En B es encargado: ve lo que habilitó el dueño de B, no lo de A (RB-18)."""
    admin.execute("update establecimiento set visibilidad_encargado = 'sin_costos' where id = %s", (dos["b"]["est"],))
    yo = elegir(cliente, dos["h"], dos["b"]["est"]).json()
    assert (yo["rol"], yo["visibilidad"]) == ("encargado", "sin_costos")
    yo = elegir(cliente, dos["h"], dos["a"]["est"]).json()
    assert (yo["rol"], yo["visibilidad"]) == ("dueno", "todo")


def test_un_establecimiento_ajeno_no_existe_y_la_sesion_no_se_mueve(cliente, admin, dos):
    r = elegir(cliente, dos["h"], dos["ajeno"]["est"])
    assert (r.status_code, r.json()["error"]) == (404, "no_existe")
    assert ultimo(admin, dos["usuario"]) == dos["a"]["est"]
    assert lotes(cliente, dos["h"]) == {str(dos["a"]["lote"])}


def test_un_establecimiento_que_no_existe_da_lo_mismo_que_uno_ajeno(cliente, dos):
    ajeno = elegir(cliente, dos["h"], dos["ajeno"]["est"]).json()
    inexistente = elegir(cliente, dos["h"], uuid.uuid4()).json()
    assert ajeno == inexistente


def test_con_la_membresia_dada_de_baja_no_se_puede_volver(cliente, admin, dos):
    admin.execute("update membresia set activa = false where usuario_id = %s and establecimiento_id = %s",
                  (dos["usuario"], dos["b"]["est"]))
    assert elegir(cliente, dos["h"], dos["b"]["est"]).status_code == 404
    yo = cliente.get("/api/yo", headers=dos["h"]).json()
    assert [e["id"] for e in yo["establecimientos"]] == [str(dos["a"]["est"])]


def test_el_encargado_tambien_elige_entre_los_suyos(cliente, admin, dos):
    """No hace falta ser dueño: cada uno cambia su propio último establecimiento."""
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (dos["b"]["encargado"], dos["a"]["est"]))
    h = con_cuenta(admin, dos["b"]["encargado"])
    assert elegir(cliente, h, dos["a"]["est"]).json()["establecimiento"]["id"] == str(dos["a"]["est"])


def test_el_bot_toma_el_establecimiento_elegido(cliente, admin, dos):
    elegir(cliente, dos["h"], dos["b"]["est"])
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (dos["usuario"],)).fetchone()[0]
    fila = admin.execute("select establecimiento_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'hola', "
                         "null, now())", (f"wamid.{uuid.uuid4()}", tel.lstrip("+"))).fetchone()
    assert fila[0] == dos["b"]["est"]


@pytest.mark.parametrize("cuerpo, estado", [
    ({}, 422), ({"establecimiento_id": None}, 422), ({"establecimiento_id": "no-es-un-id"}, 422),
    ({"establecimiento_id": 5}, 422), ([], 422)])
def test_pedidos_mal_armados(cliente, admin, dos, cuerpo, estado):
    r = cliente.post("/api/yo/establecimiento", json=cuerpo, headers=dos["h"])
    assert (r.status_code, r.json()["error"]) == (estado, "validacion")
    assert ultimo(admin, dos["usuario"]) == dos["a"]["est"]


def test_sin_sesion_no_cambia_nada(cliente, admin, dos):
    r = cliente.post("/api/yo/establecimiento", json={"establecimiento_id": str(dos["b"]["est"])})
    assert r.status_code == 401
    assert ultimo(admin, dos["usuario"]) == dos["a"]["est"]


def test_queda_en_la_auditoria(cliente, admin, dos):
    elegir(cliente, dos["h"], dos["b"]["est"])
    n = admin.execute("select count(*) from auditoria where tabla = 'usuario' and registro_id = %s "
                      "and accion = 'update' and usuario_id = %s", (dos["usuario"], dos["usuario"])).fetchone()[0]
    assert n >= 1
