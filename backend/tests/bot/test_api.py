"""Webhook de WhatsApp de punta a punta: firma, encolado, idempotencia y salud (RB-01, RB-02, RNF-19)."""
import hashlib
import hmac
import json
import time
import uuid

import pytest
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app

SECRETO = "secreto-de-prueba"
VERIFY = "token-de-verificacion"


@pytest.fixture
def cliente(pool, canal, modelo):
    app = crear_app(pool, canal, modelo, SECRETO, VERIFY, con_worker=False)
    with TestClient(app) as c:
        c.app_ = app
        yield c


def webhook_de_texto(telefono, texto, id_canal):
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp",
        "messages": [{"from": telefono.removeprefix("+"), "id": id_canal, "timestamp": str(int(time.time())), "type": "text",
                      "text": {"body": texto}}]}}]}]}


def post(cliente, payload, secreto=SECRETO):
    cuerpo = json.dumps(payload).encode()
    firma = "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return cliente.post("/webhook/whatsapp", content=cuerpo,
                        headers={"X-Hub-Signature-256": firma, "Content-Type": "application/json"})


def contar(admin, id_canal):
    return admin.execute("select count(*) from mensaje_bot where id_canal = %s", (id_canal,)).fetchone()[0]


@pytest.fixture
def tel(admin):
    m = crear_establecimiento(admin, "Webhook")
    return admin.execute("select telefono_whatsapp from usuario where id = %s", (m["dueno"],)).fetchone()[0]


def test_un_webhook_firmado_encola_y_el_worker_responde(cliente, admin, canal, tel):
    id_canal = f"wamid.{uuid.uuid4().hex}"
    r = post(cliente, webhook_de_texto(tel, "llovieron 20 mm", id_canal))
    assert r.status_code == 200
    assert contar(admin, id_canal) == 1
    assert cliente.app_.state.aviso.is_set()          # despierta al worker
    cliente.app_.state.worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Lluvia: 20 mm")


def test_el_mismo_webhook_dos_veces_encola_una_sola_vez(cliente, admin, tel):
    id_canal = f"wamid.{uuid.uuid4().hex}"
    assert post(cliente, webhook_de_texto(tel, "llovieron 20 mm", id_canal)).status_code == 200
    assert post(cliente, webhook_de_texto(tel, "llovieron 20 mm", id_canal)).status_code == 200
    assert contar(admin, id_canal) == 1


def webhook_de_audio(telefono, id_canal, **audio):
    p = webhook_de_texto(telefono, "", id_canal)
    mensaje = p["entry"][0]["changes"][0]["value"]["messages"][0]
    del mensaje["text"]
    mensaje.update(type="audio", audio={"id": "media-9", "mime_type": "audio/ogg; codecs=opus", **audio})
    return p


def test_el_enlace_del_audio_llega_al_canal_antes_de_que_lo_tome_el_worker(cliente, admin, canal, tel):
    """Si se anotara después de encolar, un worker libre podría tomar el mensaje sin el enlace."""
    encolados = []
    canal.recordar_audio = lambda *args: encolados.append((args, contar(admin, id_canal)))
    id_canal, url = f"wamid.{uuid.uuid4().hex}", "https://lookaside.fbsbx.com/a"
    assert post(cliente, webhook_de_audio(tel, id_canal, url=url)).status_code == 200
    assert encolados == [(("media-9", url, "audio/ogg; codecs=opus"), 0)] and contar(admin, id_canal) == 1


def test_un_audio_sin_enlace_entra_igual(cliente, admin, canal, tel):
    canal.recordar_audio = lambda *args: pytest.fail("no hay enlace que anotar")
    id_canal = f"wamid.{uuid.uuid4().hex}"
    assert post(cliente, webhook_de_audio(tel, id_canal)).status_code == 200
    assert contar(admin, id_canal) == 1


def test_sin_firma_o_con_firma_falsa_no_entra_nada(cliente, admin, tel):
    id_canal = f"wamid.{uuid.uuid4().hex}"
    assert post(cliente, webhook_de_texto(tel, "llovieron 20 mm", id_canal), secreto="otro").status_code == 401
    r = cliente.post("/webhook/whatsapp", content=json.dumps(webhook_de_texto(tel, "x", id_canal)).encode())
    assert r.status_code == 401
    assert contar(admin, id_canal) == 0


def test_un_cuerpo_que_no_es_json_se_rechaza(cliente):
    cuerpo = b"no es json"
    firma = "sha256=" + hmac.new(SECRETO.encode(), cuerpo, hashlib.sha256).hexdigest()
    assert cliente.post("/webhook/whatsapp", content=cuerpo, headers={"X-Hub-Signature-256": firma}).status_code == 400


def test_los_avisos_de_entrega_se_aceptan_sin_encolar(cliente):
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.x", "status": "read"}]}}]}]}
    assert post(cliente, payload).status_code == 200


def test_verificacion_de_la_url_por_meta(cliente):
    ok = cliente.get("/webhook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY,
                                                   "hub.challenge": "12345"})
    assert (ok.status_code, ok.text) == (200, "12345")
    mal = cliente.get("/webhook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "otro",
                                                    "hub.challenge": "12345"})
    assert mal.status_code == 403


def test_salud(cliente):
    """Sin saber qué commit corre (en la compu de cada uno), la versión va nula."""
    assert cliente.get("/salud").json() == {"ok": True, "version": None}


def test_la_salud_dice_que_version_corre(pool, canal, modelo):
    """Un backend viejo también contesta ok: con el commit se sabe si lo publicado es lo último (RNF-08, RNF-21)."""
    app = crear_app(pool, canal, modelo, SECRETO, VERIFY, con_worker=False, version="7b34079")
    with TestClient(app) as c:
        assert c.get("/salud").json() == {"ok": True, "version": "7b34079"}


def test_la_salud_dice_la_version_aunque_la_base_no_responda(canal, modelo):
    class PoolCaido:
        def connection(self, *_a, **_k):
            raise RuntimeError("sin base")

    app = crear_app(PoolCaido(), canal, modelo, SECRETO, VERIFY, con_worker=False, version="7b34079")
    r = TestClient(app).get("/salud")
    assert (r.status_code, r.json()) == (503, {"ok": False, "version": "7b34079"})
