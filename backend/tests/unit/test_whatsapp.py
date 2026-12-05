"""Webhook de WhatsApp: firma y lectura de mensajes (RB-01, RB-11, RNF-19)."""
import hashlib
import hmac
import json
from datetime import datetime, timezone

from micampo.bot.whatsapp import MARCA_NO_SOPORTADO, destino_whatsapp, enmascarar, parsear_webhook, verificar_firma

SECRETO = "secreto-de-prueba"


def firmar(cuerpo: bytes, secreto: str = SECRETO) -> str:
    return "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


def webhook(*mensajes, statuses=None) -> dict:
    valor = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "123"}}
    if mensajes:
        valor["messages"] = list(mensajes)
    if statuses:
        valor["statuses"] = statuses
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": valor}]}]}


def test_la_firma_valida_pasa_y_cualquier_cambio_la_rompe():
    cuerpo = json.dumps(webhook()).encode()
    assert verificar_firma(cuerpo, firmar(cuerpo), SECRETO)
    assert not verificar_firma(cuerpo + b" ", firmar(cuerpo), SECRETO)
    assert not verificar_firma(cuerpo, firmar(cuerpo, "otro"), SECRETO)
    assert not verificar_firma(cuerpo, None, SECRETO)
    assert not verificar_firma(cuerpo, firmar(cuerpo).removeprefix("sha256="), SECRETO)
    assert not verificar_firma(cuerpo, firmar(cuerpo, ""), "")   # sin secreto configurado, nada pasa


def test_lee_texto_audio_y_botones():
    mensajes = parsear_webhook(webhook(
        {"from": "5491122334455", "id": "wamid.1", "timestamp": "1796300000", "type": "text", "text": {"body": "llovieron 20"}},
        {"from": "5491122334455", "id": "wamid.2", "timestamp": "1796300010", "type": "audio",
         "audio": {"id": "media-9", "mime_type": "audio/ogg; codecs=opus", "voice": True}},
        {"from": "5491122334455", "id": "wamid.3", "timestamp": "1796300020", "type": "interactive",
         "interactive": {"type": "button_reply", "button_reply": {"id": "si", "title": "Sí"}}},
    ))
    assert [(m.id_canal, m.tipo, m.texto, m.media_id) for m in mensajes] == [
        ("wamid.1", "texto", "llovieron 20", None),
        ("wamid.2", "audio", None, "media-9"),
        ("wamid.3", "texto", "Sí", None),
    ]
    assert mensajes[0].enviado_en == datetime.fromtimestamp(1796300000, tz=timezone.utc)


def test_ignora_los_avisos_de_entrega_y_lo_incompleto():
    assert parsear_webhook(webhook(statuses=[{"id": "wamid.x", "status": "read"}])) == []
    assert parsear_webhook(webhook({"from": "549", "type": "text", "text": {"body": "sin id"}})) == []
    assert parsear_webhook({}) == []


def test_lo_que_no_es_texto_ni_audio_entra_marcado():
    [m] = parsear_webhook(webhook({"from": "5491122334455", "id": "wamid.4", "timestamp": "1796300000",
                                   "type": "image", "image": {"id": "img"}}))
    assert m.tipo == "texto" and m.texto == MARCA_NO_SOPORTADO + "image"


def test_los_logs_no_llevan_el_numero_completo():
    assert enmascarar("+5491122334455") == "…4455"


def test_a_un_celular_argentino_se_le_responde_sin_el_9():
    # WhatsApp manda 549 + 10 dígitos; la API solo acepta 54 + 10 dígitos para la lista de permitidos.
    assert destino_whatsapp("+5493735533546") == "543735533546"
    assert destino_whatsapp("5491122334455") == "541122334455"
    # Un fijo argentino, otro país o un número raro quedan como están.
    assert destino_whatsapp("+541122334455") == "541122334455"
    assert destino_whatsapp("+59899123456") == "59899123456"
    assert destino_whatsapp("+15551560369") == "15551560369"
    assert destino_whatsapp("54912345") == "54912345"
