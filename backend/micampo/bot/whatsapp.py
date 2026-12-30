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
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

from micampo.bot.canal import CON_TEXTO, TAMANO_MAXIMO_AUDIO, AudioMuyGrande, MensajeEntrante, Opcion
from micampo.bot.formato import formatear
from micampo.lector.archivo import se_puede_leer

log = logging.getLogger(__name__)

# Mensajes que el bot no interpreta (stickers, contactos): entran como texto con esta marca, para responder
# con el texto fijo de fuera de tema sin pasar por el modelo.
MARCA_NO_SOPORTADO = "[no soportado] "
# Una ubicación compartida: el punto, en grados decimales («[ubicación] -33.12345 -61.54321»).
MARCA_UBICACION = "[ubicación] "
# Los que son archivos (no un sticker ni una ubicación): se le pide una foto o un PDF. Una imagen llega así si es de un
# formato que no se lee.
_ARCHIVOS = ("video", "document", "image")

# El webhook trae el enlace del audio (Meta lo suma desde fines de 2025): bajarlo directo ahorra pedírselo a la API. Se
# recuerda en memoria, porque el webhook y el worker corren en el mismo servicio. Dura 5 minutos; se usa hasta los 4.
VALIDEZ_ENLACE = 4 * 60         # segundos
MAXIMO_TEXTO = 4096                    # caracteres de un mensaje de texto
ENLACES_RECORDADOS = 200
SERVIDORES_DE_META = (".fbsbx.com", ".facebook.com", ".fbcdn.net", ".whatsapp.net")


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


def es_de_meta(url: str) -> bool:
    """Si el enlace es de un servidor de Meta, por https: con el pedido viaja el token."""
    if not isinstance(url, str):
        return False
    try:
        partes = urllib.parse.urlsplit(url)
        return partes.scheme == "https" and (partes.hostname or "").endswith(SERVIDORES_DE_META)
    except ValueError:
        return False


def verificar_firma(cuerpo: bytes, firma: str | None, secreto: str) -> bool:
    """True si el cuerpo lo firmó Meta con el secreto de la app."""
    if not firma or not secreto or not firma.startswith("sha256="):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma.removeprefix("sha256="))


def es_archivo_que_no_se_lee(texto: str) -> bool:
    return texto in {MARCA_NO_SOPORTADO + tipo for tipo in _ARCHIVOS}


def _texto_del_mensaje(m: dict) -> str | None:
    tipo = m.get("type")
    if tipo == "text":
        return (m.get("text") or {}).get("body")
    if tipo == "interactive":
        interactivo = m.get("interactive") or {}
        respuesta = interactivo.get("button_reply") or interactivo.get("list_reply") or {}
        id_ = str(respuesta.get("id") or "")
        return id_.removeprefix(CON_TEXTO) if id_.startswith(CON_TEXTO) else respuesta.get("title")
    if tipo == "location":
        lugar = m.get("location") or {}
        punto = lugar.get("latitude"), lugar.get("longitude")
        return None if None in punto else MARCA_UBICACION + " ".join(map(str, punto))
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
                    audio = m["audio"]
                    mensajes.append(MensajeEntrante(id_canal, telefono, "audio", None, audio["id"], enviado_en,
                                                    audio.get("url"), audio.get("mime_type")))
                    continue
                archivo = m.get(m["type"]) if m.get("type") in ("image", "document") else None
                if isinstance(archivo, dict) and archivo.get("id") and se_puede_leer(archivo.get("mime_type")):
                    mensajes.append(MensajeEntrante(id_canal, telefono, "documento",
                                                    (archivo.get("caption") or "").strip() or None, archivo["id"], enviado_en,
                                                    archivo.get("url"), archivo["mime_type"]))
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


def partir(texto: str, maximo: int = MAXIMO_TEXTO) -> list[str]:
    """Un texto más largo de lo que admite WhatsApp, en varios mensajes y sin perder nada. Se corta entre párrafos, nunca
    entre un título y su lista; si un párrafo solo no entra, entre renglones."""
    if len(texto) <= maximo:
        return [texto]
    parrafos: list[str] = []
    for p in texto.split("\n\n"):
        if parrafos and (p.startswith("- ") or parrafos[-1].rstrip("*").endswith(":")):
            parrafos[-1] += f"\n\n{p}"
        else:
            parrafos.append(p)
    partes = [""]

    def sumar(pedazo: str, union: str) -> None:
        if partes[-1] and len(partes[-1]) + len(union) + len(pedazo) <= maximo:
            partes[-1] += union + pedazo
        elif partes[-1]:
            partes.append(pedazo)
        else:
            partes[-1] = pedazo

    for p in parrafos:
        if len(p) <= maximo:
            sumar(p, "\n\n")
            continue
        for n, renglon in enumerate(p.split("\n")):
            for desde in range(0, max(len(renglon), 1), maximo):
                sumar(renglon[desde:desde + maximo], "\n\n" if n == 0 else "\n")
    return [limpia for p in partes if (limpia := p.strip("\n"))]


class CanalWhatsApp:
    nombre = "whatsapp"

    def __init__(self, token: str, phone_number_id: str, version_api: str = "v23.0", timeout: float = 10.0,
                 reloj=time.monotonic):
        self._token = token
        self._url = f"https://graph.facebook.com/{version_api}"
        self._phone_number_id = phone_number_id
        self._timeout = timeout
        self._reloj = reloj
        self._enlaces: dict[str, tuple[str, str, float]] = {}      # media_id -> (enlace, tipo, cuándo vence)
        self._candado = threading.Lock()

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
        for parte in partir(formatear(texto)):
            self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "text", "text": {"body": parte}})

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

    def subir_documento(self, nombre: str, contenido: bytes, tipo_mime: str) -> str:
        separador = uuid.uuid4().hex
        partes = [(f'name="{campo}"', valor.encode()) for campo, valor in (("messaging_product", "whatsapp"), ("type", tipo_mime))]
        partes.append((f'name="file"; filename="{nombre}"\r\nContent-Type: {tipo_mime}', contenido))
        cuerpo = b"".join(f"--{separador}\r\nContent-Disposition: form-data; {cabecera}\r\n\r\n".encode() + valor + b"\r\n"
                          for cabecera, valor in partes) + f"--{separador}--\r\n".encode()
        return json.loads(self._mandar("media", cuerpo, f"multipart/form-data; boundary={separador}"))["id"]

    def enviar_documento(self, telefono: str, nombre: str, documento_id: str) -> None:
        self._post({"messaging_product": "whatsapp", "to": self._destino(telefono), "type": "document",
                    "document": {"id": documento_id, "filename": nombre}})

    def mostrar_escribiendo(self, id_canal: str) -> None:
        # Además marca el mensaje como leído. WhatsApp lo saca al llegar la respuesta o a los 25 segundos.
        self._post({"messaging_product": "whatsapp", "status": "read", "message_id": id_canal,
                    "typing_indicator": {"type": "text"}})

    def recordar_audio(self, media_id: str, url: str, tipo_mime: str) -> None:
        if not es_de_meta(url):
            log.warning("el enlace de un audio no es de Meta: no se usa")
            return
        with self._candado:
            self._enlaces[media_id] = (url, tipo_mime, self._reloj() + VALIDEZ_ENLACE)
            while len(self._enlaces) > ENLACES_RECORDADOS:              # salen los más viejos
                del self._enlaces[next(iter(self._enlaces))]

    def descargar_media(self, media_id: str) -> tuple[bytes, str]:
        directo = self._bajar_directo(media_id)
        if directo is not None:
            return directo
        with self._pedir(f"{self._url}/{media_id}") as respuesta:
            datos = json.loads(respuesta.read())
        if int(datos.get("file_size") or 0) > TAMANO_MAXIMO_AUDIO:       # lo que informa Meta: ni se baja
            raise AudioMuyGrande()
        with self._pedir(datos["url"]) as respuesta:
            contenido = self._leer(respuesta)
        return contenido, datos.get("mime_type", "application/octet-stream")

    def _bajar_directo(self, media_id: str) -> tuple[bytes, str] | None:
        """El audio por el enlace que trajo el webhook. None si no hay uno vigente o no sirvió: se baja como siempre."""
        with self._candado:
            url, tipo, vence = self._enlaces.pop(media_id, (None, "", 0.0))
        if url is None or self._reloj() >= vence:
            return None
        try:
            with self._pedir(url) as respuesta:
                if respuesta.headers.get_content_maintype() == "text" or respuesta.headers.get_content_subtype() == "json":
                    raise ValueError("no es un audio")
                contenido = self._leer(respuesta)
            if not contenido:
                raise ValueError("vino vacío")
        except AudioMuyGrande:
            raise
        except Exception as e:  # noqa: BLE001 - queda el camino de siempre. El enlace no va al log: abre el audio
            log.warning("el enlace del webhook no sirvió para bajar el audio (%s, HTTP %s): se pide otro",
                        type(e).__name__, getattr(e, "estado", None))
            return None
        log.info("audio bajado con el enlace del webhook")
        return contenido, tipo

    def _pedir(self, url: str):
        return _abrir(urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token}"}), self._timeout)

    @staticmethod
    def _leer(respuesta) -> bytes:
        contenido = respuesta.read(TAMANO_MAXIMO_AUDIO + 1)               # nunca más que el tope, diga lo que diga
        if len(contenido) > TAMANO_MAXIMO_AUDIO:
            raise AudioMuyGrande()
        return contenido
