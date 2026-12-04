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
    tipo: Literal["texto", "audio"]
    texto: str | None
    media_id: str | None
    enviado_en: datetime       # hora que pone el canal (con zona), no la de llegada (RB-25)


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

    def descargar_media(self, media_id: str) -> tuple[bytes, str]:
        """Devuelve el contenido y su tipo (por ejemplo audio/ogg)."""
        ...
