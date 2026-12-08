"""Canal de WhatsApp Cloud API (RB-01, RB-11, RNF-19).

- Cada webhook se verifica con la firma X-Hub-Signature-256 (HMAC-SHA256 del cuerpo con el secreto de la app).
- Del webhook se toman solo los mensajes; los avisos de entrega y lectura se ignoran.
- Las respuestas de los botones llegan como texto (el título del botón), igual que si la persona lo escribiera.
"""
import hashlib
import hmac
import json
import logging
import urllib.request
from datetime import datetime, timezone

from micampo.bot.canal import MensajeEntrante, Opcion

log = logging.getLogger(__name__)

# Mensajes que el bot no interpreta (fotos, ubicaciones, stickers): entran como texto con esta marca, para responder
# con el texto fijo de fuera de tema sin pasar por el modelo.
MARCA_NO_SOPORTADO = "[no soportado] "


def verificar_firma(cuerpo: bytes, firma: str | None, secreto: str) -> bool:
    """True si el cuerpo lo firmó Meta con el secreto de la app."""
    if not firma or not secreto or not firma.startswith("sha256="):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma.removeprefix("sha256="))


def _texto_del_mensaje(m: dict) -> str | None:
    tipo = m.get("type")
    if tipo == "text":
        return (m.get("text") or {}).get("body")
    if tipo == "interactive":
        interactivo = m.get("interactive") or {}
        respuesta = interactivo.get("button_reply") or interactivo.get("list_reply") or {}
        return respuesta.get("title")
    if tipo == "button":
        return (m.get("button") or {}).get("text")
    return None


def parsear_webhook(payload: dict) -> list[MensajeEntrante]:
    """Saca los mensajes entrantes de un webhook de WhatsApp."""
    mensajes = []
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            valor = cambio.get("value") or {}
            for m in valor.get("messages") or []:
                id_canal, telefono, momento = m.get("id"), m.get("from"), m.get("timestamp")
                if not id_canal or not telefono or not momento:
                    continue
                enviado_en = datetime.fromtimestamp(int(momento), tz=timezone.utc)
                if m.get("type") == "audio" and (m.get("audio") or {}).get("id"):
                    mensajes.append(MensajeEntrante(id_canal, telefono, "audio", None, m["audio"]["id"], enviado_en))
                    continue
                texto = _texto_del_mensaje(m)
                if texto is None or not texto.strip():
                    texto = MARCA_NO_SOPORTADO + str(m.get("type"))
                mensajes.append(MensajeEntrante(id_canal, telefono, "texto", texto, None, enviado_en))
    return mensajes


def destino_whatsapp(telefono: str) -> str:
    """Número al que se le responde. Un celular argentino llega como 549 + 10 dígitos, pero la API de Meta
    rechaza ese formato si el número está en la lista de destinatarios permitidos (error 131030): hay que
    mandarlo sin el 9 (54 + 10 dígitos), y Meta lo entrega al mismo WhatsApp."""
    digitos = "".join(c for c in telefono if c.isdigit())
    if len(digitos) == 13 and digitos.startswith("549"):
        return "54" + digitos[3:]
    return digitos


def enmascarar(telefono: str) -> str:
    """Para los logs: nunca el número completo (Parte 2, observabilidad)."""
    digitos = "".join(c for c in telefono if c.isdigit())
    return "…" + digitos[-4:] if len(digitos) > 4 else "…"


class CanalWhatsApp:
    nombre = "whatsapp"

    def __init__(self, token: str, phone_number_id: str, version_api: str = "v23.0", timeout: float = 10.0):
        self._token = token
        self._url = f"https://graph.facebook.com/{version_api}"
        self._phone_number_id = phone_number_id
        self._timeout = timeout

    def _post(self, cuerpo: dict) -> None:
        pedido = urllib.request.Request(
            f"{self._url}/{self._phone_number_id}/messages",
            data=json.dumps(cuerpo).encode(),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(pedido, timeout=self._timeout) as respuesta:
            respuesta.read()

    @staticmethod
    def _destino(telefono: str) -> str:
        return destino_whatsapp(telefono)

    def enviar_texto(self, telefono: str, texto: str) -> None:
        self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "text",
                    "text": {"body": texto[:4096]}})

    def enviar_opciones(self, telefono: str, texto: str, opciones: list[Opcion]) -> None:
        # WhatsApp admite hasta 3 botones, de hasta 20 caracteres, y un cuerpo de hasta 1024.
        botones = [{"type": "reply", "reply": {"id": o.id, "title": o.titulo[:20]}} for o in opciones[:3]]
        self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "interactive",
                    "interactive": {"type": "button", "body": {"text": texto[:1024]}, "action": {"buttons": botones}}})

    def descargar_media(self, media_id: str) -> tuple[bytes, str]:
        cabeceras = {"Authorization": f"Bearer {self._token}"}
        pedido = urllib.request.Request(f"{self._url}/{media_id}", headers=cabeceras)
        with urllib.request.urlopen(pedido, timeout=self._timeout) as respuesta:
            datos = json.loads(respuesta.read())
        with urllib.request.urlopen(urllib.request.Request(datos["url"], headers=cabeceras),
                                    timeout=self._timeout) as respuesta:
            return respuesta.read(), datos.get("mime_type", "application/octet-stream")
