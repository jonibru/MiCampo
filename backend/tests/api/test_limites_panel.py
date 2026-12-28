"""Límites de la API (auditoría de seguridad 14/12/2026; 300 pedidos por minuto por cuenta desde el 28/12/2026).

- Cada cuenta del panel tiene hasta 300 pedidos por minuto; el que se pasa recibe 429 y no se ejecuta nada.
  El límite es por cuenta, no por IP: no se puede esquivar cambiando de IP ni falsear con encabezados de proxy.
- Ningún pedido puede traer un cuerpo de más de 1 MB (413), tampoco el webhook.
"""
from datetime import datetime

import pytest
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
from micampo.panel.auth import VerificadorTokens
from micampo.panel.limites import MAXIMO_PEDIDOS, LimitePedidos

from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def cliente(pool, reloj):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA),
                    limite_pedidos=LimitePedidos(maximo=3, ventana=60, reloj=reloj))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Panel límites")
    datos["h_dueno"] = con_cuenta(admin, datos["dueno"])
    datos["h_encargado"] = con_cuenta(admin, datos["encargado"])
    return datos


def test_el_pedido_que_pasa_el_limite_da_429_y_no_carga_nada(cliente, est, admin):
    for _ in range(3):
        assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 200
    r = cliente.post("/api/lluvias", headers=est["h_dueno"], json={"fecha": "2026-12-02", "mm": "17"})
    assert r.status_code == 429
    assert r.json() == {"error": "demasiados_pedidos", "mensaje": "Demasiados pedidos. Esperá un momento.",
                        "campo": None}
    assert r.headers["retry-after"] == "60"
    n = admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0]
    assert n == 0


def test_el_limite_es_por_cuenta(cliente, est):
    for _ in range(3):
        cliente.get("/api/yo", headers=est["h_dueno"])
    assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 429
    assert cliente.get("/api/yo", headers=est["h_encargado"]).status_code == 200


def test_pasado_el_minuto_se_puede_volver_a_pedir(cliente, est, reloj):
    for _ in range(3):
        cliente.get("/api/yo", headers=est["h_dueno"])
    reloj.t += 30
    assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 429
    reloj.t += 31                                    # la ventana es deslizante: cuenta el último minuto
    assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 200


def test_avisa_cuantos_segundos_faltan(cliente, est, reloj):
    cliente.get("/api/yo", headers=est["h_dueno"])
    reloj.t += 40.5
    for _ in range(2):
        cliente.get("/api/yo", headers=est["h_dueno"])
    r = cliente.get("/api/yo", headers=est["h_dueno"])
    assert (r.status_code, r.headers["retry-after"]) == (429, "20")     # el primero sale a los 60 s: faltan 19,5
    reloj.t += 20
    assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 200


def test_el_tope_por_defecto_alcanza_para_usar_la_app_rapido():
    limite = LimitePedidos(reloj=lambda: 0.0)
    assert MAXIMO_PEDIDOS == 300
    assert all(limite.permitir("cuenta") for _ in range(300))
    assert not limite.permitir("cuenta")


def test_el_navegador_puede_leer_cuanto_esperar(pool):
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    origenes_panel=["https://panel.ejemplo"])
    with TestClient(app) as c:
        r = c.get("/salud", headers={"Origin": "https://panel.ejemplo"})
    assert r.headers["access-control-expose-headers"] == "Retry-After"


def test_cambiar_la_ip_no_esquiva_el_limite(cliente, est):
    for i in range(3):
        cliente.get("/api/yo", headers={**est["h_dueno"], "X-Forwarded-For": f"10.0.0.{i}"})
    r = cliente.get("/api/yo", headers={**est["h_dueno"], "X-Forwarded-For": "10.0.0.99"})
    assert r.status_code == 429


def test_sin_sesion_da_401_y_no_gasta_el_limite_de_nadie(cliente, est):
    for _ in range(5):
        assert cliente.get("/api/yo").status_code == 401
    assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 200


def test_un_cuerpo_de_mas_de_1_mb_da_413(cliente, est, admin):
    grande = '{"fecha": "2026-12-02", "mm": "17", "relleno": "' + "x" * (1024 * 1024) + '"}'
    r = cliente.post("/api/lluvias", headers={**est["h_dueno"], "Content-Type": "application/json"},
                     content=grande)
    assert r.status_code == 413
    assert r.json() == {"error": "pedido_grande", "mensaje": "El pedido es demasiado grande.", "campo": None}
    n = admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0]
    assert n == 0


def test_un_cuerpo_grande_sin_largo_declarado_tambien_se_corta(cliente, est):
    def trozos():                                    # sin Content-Length: llega por partes
        yield b'{"relleno": "'
        for _ in range(20):
            yield b"x" * 65536
        yield b'"}'
    r = cliente.post("/api/lluvias", headers={**est["h_dueno"], "Content-Type": "application/json"},
                     content=trozos())
    assert r.status_code == 413


def test_el_webhook_tambien_tiene_tope(cliente):
    r = cliente.post("/webhook/whatsapp", content=b"x" * (1024 * 1024 + 1))
    assert r.status_code == 413


def test_un_cuerpo_normal_pasa(cliente, est):
    r = cliente.post("/api/lluvias", headers=est["h_dueno"], json={"fecha": "2026-12-02", "mm": "17"})
    assert r.status_code == 201
