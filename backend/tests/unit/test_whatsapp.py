"""Webhook de WhatsApp: firma y lectura de mensajes (RB-01, RB-11, RNF-19)."""
import hashlib
import hmac
import json
from datetime import datetime, timezone

import pytest

from micampo.bot.whatsapp import (MARCA_NO_SOPORTADO, CanalWhatsApp, ErrorMeta, destino_whatsapp, detalle_error_meta, enmascarar,
                                  parsear_webhook, verificar_firma)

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


def _http_error(codigo: int, cuerpo: bytes):
    import io
    import urllib.error
    return urllib.error.HTTPError("https://graph.facebook.com/v23.0/1/messages", codigo, "Bad Request", {}, io.BytesIO(cuerpo))


def test_el_error_de_meta_muestra_codigo_y_motivo():
    cuerpo = (b'{"error": {"message": "(#131030) Recipient phone number not in allowed list", "type": "OAuthException",'
              b' "code": 131030, "error_data": {"messaging_product": "whatsapp"}, "fbtrace_id": "A1b2"}}')
    assert detalle_error_meta(cuerpo) == "código 131030: (#131030) Recipient phone number not in allowed list"
    con_subcodigo = b'{"error": {"message": "Invalid OAuth access token", "code": 190, "error_subcode": 463}}'
    assert detalle_error_meta(con_subcodigo) == "código 190, subcódigo 463: Invalid OAuth access token"


def test_un_cuerpo_que_no_es_json_o_vacio_no_rompe_y_se_acorta():
    assert detalle_error_meta(b"<html>Bad gateway</html>") == "<html>Bad gateway</html>"
    assert detalle_error_meta(b"") == "sin detalle"
    assert detalle_error_meta(b'{"otra": 1}') == '{"otra": 1}'
    assert len(detalle_error_meta(b"x" * 5000)) == 300


def test_enviar_con_error_http_lanza_el_motivo_de_meta(monkeypatch):
    cuerpo = b'{"error": {"message": "Recipient phone number not in allowed list", "code": 131030}}'

    def falla(pedido, timeout=None):
        raise _http_error(400, cuerpo)

    monkeypatch.setattr("urllib.request.urlopen", falla)
    canal = CanalWhatsApp("TOKEN-SECRETO", "123")
    with pytest.raises(ErrorMeta) as e:
        canal.enviar_texto("+5493735533546", "hola")
    assert e.value.estado == 400
    assert "131030" in str(e.value) and "not in allowed list" in str(e.value)
    assert "TOKEN-SECRETO" not in str(e.value)


def test_el_envio_exitoso_sigue_igual(monkeypatch):
    import io
    pedidos = []

    class Respuesta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def ok(pedido, timeout=None):
        pedidos.append(pedido)
        return Respuesta(b"{}")

    monkeypatch.setattr("urllib.request.urlopen", ok)
    CanalWhatsApp("T", "123").enviar_texto("+5493735533546", "hola")
    assert pedidos[0].full_url.endswith("/123/messages")
    assert b'"to": "543735533546"' in pedidos[0].data


def _bajar(monkeypatch, metadatos: dict, audio: bytes, *, maximo: int | None = None):
    """Simula Meta: primero los datos del archivo (con la URL) y después el archivo. Devuelve lo leído."""
    import io
    import json as _json
    leidos = []

    class Respuesta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            leidos.append(n)
            return super().read(n)

    def abrir(pedido, timeout=None):
        if pedido.full_url.endswith("/media-1"):
            return Respuesta(_json.dumps(metadatos).encode())
        return Respuesta(audio)

    monkeypatch.setattr("urllib.request.urlopen", abrir)
    if maximo is not None:
        monkeypatch.setattr("micampo.bot.whatsapp.TAMANO_MAXIMO_AUDIO", maximo)
    return CanalWhatsApp("TOKEN", "123").descargar_media("media-1"), leidos


def test_un_audio_normal_se_baja_entero(monkeypatch):
    (datos, tipo), _ = _bajar(monkeypatch, {"url": "https://meta.test/a", "mime_type": "audio/ogg",
                                            "file_size": 5}, b"12345", maximo=10)
    assert (datos, tipo) == (b"12345", "audio/ogg")


def test_un_audio_que_meta_informa_enorme_no_se_baja(monkeypatch):
    from micampo.bot.canal import AudioMuyGrande
    with pytest.raises(AudioMuyGrande):
        _bajar(monkeypatch, {"url": "https://meta.test/a", "mime_type": "audio/ogg", "file_size": 11}, b"x", maximo=10)


def test_un_audio_mas_grande_de_lo_que_dice_se_corta_sin_leerlo_entero(monkeypatch):
    from micampo.bot.canal import AudioMuyGrande
    with pytest.raises(AudioMuyGrande):
        _bajar(monkeypatch, {"url": "https://meta.test/a", "mime_type": "audio/ogg"}, b"x" * 50, maximo=10)


# Documentos y botones con su propio texto (23/12/2026) ----------------------------------------------------------------

def test_un_documento_se_sube_y_se_manda_con_su_nombre(monkeypatch):
    import io
    pedidos = []

    class Respuesta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def abrir(pedido, timeout=None):
        pedidos.append(pedido)
        return Respuesta(b'{"id": "MEDIA-1"}' if pedido.full_url.endswith("/media") else b"{}")

    monkeypatch.setattr("urllib.request.urlopen", abrir)
    CanalWhatsApp("T", "123").enviar_documento("+5493735533546", "Orden 001.pdf", b"%PDF-1.7\r\n\x00\xff", "application/pdf")
    subida, envio = pedidos
    assert subida.full_url.endswith("/123/media") and subida.get_header("Authorization") == "Bearer T"
    separador = subida.get_header("Content-type").removeprefix("multipart/form-data; boundary=")
    partes = subida.data.split(f"--{separador}".encode())
    assert partes[0] == b"" and partes[-1] == b"--\r\n" and len(partes) == 5
    assert partes[1] == b'\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\nwhatsapp\r\n'
    assert partes[2] == b'\r\nContent-Disposition: form-data; name="type"\r\n\r\napplication/pdf\r\n'
    assert partes[3] == (b'\r\nContent-Disposition: form-data; name="file"; filename="Orden 001.pdf"\r\n'
                         b"Content-Type: application/pdf\r\n\r\n%PDF-1.7\r\n\x00\xff\r\n")
    assert envio.full_url.endswith("/123/messages")
    assert json.loads(envio.data) == {"messaging_product": "whatsapp", "to": "543735533546", "type": "document",
                                      "document": {"id": "MEDIA-1", "filename": "Orden 001.pdf"}}


def test_un_boton_puede_decir_mas_que_su_titulo():
    """Un botón de un mensaje viejo se puede tocar más tarde: el de la orden dice de cuál es."""
    def boton(id_, titulo):
        return parsear_webhook(webhook({"id": "w", "from": "549", "timestamp": "1764763200", "type": "interactive",
                                        "interactive": {"type": "button_reply", "button_reply": {"id": id_, "title": titulo}}}))[0].texto
    assert boton("texto:Mandame el PDF de la orden 1", "Mandamela en PDF") == "Mandame el PDF de la orden 1"
    assert boton("si", "Sí") == "Sí"
