"""Adaptador de canal (Parte 2, sección 1; RNF-13).

El bot habla con el canal de mensajería solo por acá: llegó un mensaje, bajar un audio y mandar una respuesta.
Transcripción, borradores, validación, operaciones y trazas no saben por qué canal vino el mensaje. Hoy el único
canal es WhatsApp (micampo.bot.whatsapp); Telegram sería otro adaptador, sin tocar el resto.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol


@dataclass(frozen=True)
class MensajeEntrante:
    id_canal: str              # id del mensaje en el canal: la clave de idempotencia (RB-02)
    telefono: str              # como lo manda el canal; la base lo normaliza
    tipo: Literal["texto", "audio", "documento"]      # documento: una foto o un PDF
    texto: str | None          # en un documento, lo que se escribió debajo
    media_id: str | None
    enviado_en: datetime       # hora que pone el canal (con zona), no la de llegada (RB-25)
    media_url: str | None = None    # el enlace para bajar el audio, si el canal ya lo manda con el mensaje
    media_tipo: str | None = None   # el tipo del archivo que informa el canal


# Lo más grande que se baja de un audio: lo mismo que acepta la carpeta de audios (25 MB, migración
# 20261208120000_audios_bot.sql). Frena un archivo enorme antes de que llene la memoria del servicio.
TAMANO_MAXIMO_AUDIO = 25 * 1024 * 1024


class AudioMuyGrande(Exception):
    """El audio pesa más que TAMANO_MAXIMO_AUDIO: no se baja entero."""


# Un botón manda su título, como si la persona lo escribiera. Si su id empieza así, manda lo que sigue: se puede tocar
# mucho después, y así dice de qué era («Mandame el PDF de la orden 1»).
CON_TEXTO = "texto:"


@dataclass(frozen=True)
class Opcion:
    id: str
    titulo: str


class Canal(Protocol):
    nombre: str

    def enviar_texto(self, telefono: str, texto: str) -> None: ...

    def enviar_opciones(self, telefono: str, texto: str, opciones: list[Opcion]) -> None:
        """Un mensaje con botones de respuesta (por ejemplo Sí, Corregir, Cancelar)."""
        ...

    def subir_documento(self, nombre: str, contenido: bytes, tipo_mime: str) -> str:
        """Deja el archivo en el canal y devuelve su id, para `enviar_documento`. La persona todavía no recibe nada."""
        ...

    def enviar_documento(self, telefono: str, nombre: str, documento_id: str) -> None:
        """Un archivo ya subido, sin ningún texto: listo para reenviar."""
        ...

    def mostrar_escribiendo(self, id_canal: str) -> None:
        """Muestra "escribiendo…" en el chat hasta que llegue la respuesta. `id_canal`: el mensaje que se responde."""
        ...

    def recordar_audio(self, media_id: str, url: str, tipo_mime: str) -> None:
        """Anota el enlace que llegó con el mensaje, para que descargar_media se ahorre pedirlo. Es solo un atajo: si
        no sirve o se pierde (vive en memoria), el audio se baja igual."""
        ...

    def descargar_media(self, media_id: str) -> tuple[bytes, str]:
        """Devuelve el contenido y su tipo (por ejemplo audio/ogg). AudioMuyGrande si pasa TAMANO_MAXIMO_AUDIO."""
        ...
