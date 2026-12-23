"""Canal de WhatsApp Cloud API (RB-01, RB-11, RNF-19).

- Cada webhook se verifica con la firma X-Hub-Signature-256 (HMAC-SHA256 del cuerpo con el secreto de la app).
- Del webhook se toman solo los mensajes; los avisos de entrega y lectura se ignoran.
- Las respuestas de los botones llegan como texto (el título del botón, o el que lleva en su id: canal.CON_TEXTO),
  igual que si la persona lo escribiera.
- Un documento se sube primero a Meta y después se manda por su id.
- Al mandar, el texto liso del bot se pasa a formato de WhatsApp (micampo.bot.formato).
"""
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from micampo.bot.canal import CON_TEXTO, TAMANO_MAXIMO_AUDIO, AudioMuyGrande, MensajeEntrante, Opcion
from micampo.bot.formato import formatear

log = logging.getLogger(__name__)

# Mensajes que el bot no interpreta (fotos, ubicaciones, stickers): entran como texto con esta marca, para responder
# con el texto fijo de fuera de tema sin pasar por el modelo.
MARCA_NO_SOPORTADO = "[no soportado] "


class ErrorMeta(Exception):
    """Meta rechazó el pedido. Lleva el motivo que da la API (código y mensaje) y no solo el número HTTP, para
    poder ver en los logs y en el evento del bot por qué falló (por ejemplo, destinatario fuera de la lista)."""

    def __init__(self, estado: int, detalle: str):
        super().__init__(f"Meta respondió {estado}: {detalle}")
        self.estado = estado
        self.detalle = detalle


def detalle_error_meta(cuerpo: bytes) -> str:
    """El motivo de un error de la API de Meta, corto y sin datos de la persona ni claves."""
    texto = cuerpo.decode("utf-8", errors="replace")
    try:
        error = json.loads(texto)["error"]
        codigo = f"código {error.get('code')}"
        if error.get("error_subcode"):
            codigo += f", subcódigo {error['error_subcode']}"
        mensaje = str(error.get("message", "")).strip()
        detalle = f"{codigo}: {mensaje}" if mensaje else codigo
    except (ValueError, KeyError, TypeError, AttributeError):
        detalle = " ".join(texto.split())
    return detalle[:300] or "sin detalle"


def _abrir(pedido: urllib.request.Request, timeout: float):
    """urlopen que, ante un error HTTP, deja en la excepción el motivo que informa Meta."""
    try:
        return urllib.request.urlopen(pedido, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            cuerpo = e.read()
        except Exception:  # noqa: BLE001 - si no se puede leer el cuerpo, igual se informa el estado
            cuerpo = b""
        raise ErrorMeta(e.code, detalle_error_meta(cuerpo)) from e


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
        id_ = str(respuesta.get("id") or "")
        return id_.removeprefix(CON_TEXTO) if id_.startswith(CON_TEXTO) else respuesta.get("title")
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
        self._mandar("messages", json.dumps(cuerpo).encode(), "application/json")

    def _mandar(self, destino: str, datos: bytes, tipo: str) -> bytes:
        pedido = urllib.request.Request(f"{self._url}/{self._phone_number_id}/{destino}", data=datos, method="POST",
                                        headers={"Authorization": f"Bearer {self._token}", "Content-Type": tipo})
        with _abrir(pedido, self._timeout) as respuesta:
            return respuesta.read()

    @staticmethod
    def _destino(telefono: str) -> str:
        return destino_whatsapp(telefono)

    def enviar_texto(self, telefono: str, texto: str) -> None:
        self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "text",
                    "text": {"body": formatear(texto)[:4096]}})

    def enviar_opciones(self, telefono: str, texto: str, opciones: list[Opcion]) -> None:
        # WhatsApp admite hasta 3 botones, de hasta 20 caracteres, y un cuerpo de hasta 1024. Un texto más largo (varias
        # cargas juntas, una labor con muchos productos) no se corta: va como texto y los botones con su último párrafo.
        texto = formatear(texto)
        while len(texto) > 1024 and "\n\n" in texto:
            antes, texto = texto.split("\n\n", 1)
            self.enviar_texto(telefono, antes)
        botones = [{"type": "reply", "reply": {"id": o.id, "title": o.titulo[:20]}} for o in opciones[:3]]
        self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "interactive",
                    "interactive": {"type": "button", "body": {"text": formatear(texto)[:1024]}, "action": {"buttons": botones}}})

    def enviar_documento(self, telefono: str, nombre: str, contenido: bytes, tipo_mime: str) -> None:
        separador = uuid.uuid4().hex
        partes = [(f'name="{campo}"', valor.encode()) for campo, valor in (("messaging_product", "whatsapp"), ("type", tipo_mime))]
        partes.append((f'name="file"; filename="{nombre}"\r\nContent-Type: {tipo_mime}', contenido))
        cuerpo = b"".join(f"--{separador}\r\nContent-Disposition: form-data; {cabecera}\r\n\r\n".encode() + valor + b"\r\n"
                          for cabecera, valor in partes) + f"--{separador}--\r\n".encode()
        media = json.loads(self._mandar("media", cuerpo, f"multipart/form-data; boundary={separador}"))
        self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "document",
                    "document": {"id": media["id"], "filename": nombre}})

    def descargar_media(self, media_id: str) -> tuple[bytes, str]:
        cabeceras = {"Authorization": f"Bearer {self._token}"}
        pedido = urllib.request.Request(f"{self._url}/{media_id}", headers=cabeceras)
        with _abrir(pedido, self._timeout) as respuesta:
            datos = json.loads(respuesta.read())
        if int(datos.get("file_size") or 0) > TAMANO_MAXIMO_AUDIO:       # lo que informa Meta: ni se baja
            raise AudioMuyGrande()
        with _abrir(urllib.request.Request(datos["url"], headers=cabeceras), self._timeout) as respuesta:
            contenido = respuesta.read(TAMANO_MAXIMO_AUDIO + 1)           # nunca más que el tope, diga lo que diga
        if len(contenido) > TAMANO_MAXIMO_AUDIO:
            raise AudioMuyGrande()
        return contenido, datos.get("mime_type", "application/octet-stream")
