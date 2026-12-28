"""Guardado de los audios del bot en Supabase Storage (RB-03, RNF-16, RNF-17).

El bot no usa la clave secreta de Supabase (saltea todas las reglas de acceso). Entra a Storage como un usuario
técnico de Supabase Auth que solo puede subir y leer en la carpeta privada 'audios-whatsapp'
(migración 20261208120000_audios_bot.sql). Los audios no se reemplazan ni se borran.

Cada audio queda en <establecimiento>/<año>/<mes>/<id del mensaje>.<extensión>.
"""
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Protocol
from uuid import UUID

from micampo.fechas import ZONA

log = logging.getLogger(__name__)

CARPETA = "audios-whatsapp"
CARPETA_DOCUMENTOS = "documentos-whatsapp"      # fotos y PDF (20261228210000_documentos_bot.sql), con el mismo usuario
EXTENSIONES = {"audio/ogg": "ogg", "audio/opus": "opus", "audio/mpeg": "mp3", "audio/mp4": "m4a",
               "audio/aac": "aac", "audio/amr": "amr", "audio/wav": "wav", "audio/webm": "webm",
               "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}


class ErrorAlmacen(Exception):
    """Storage o Auth no aceptaron el pedido. Sin el cuerpo de la respuesta; `estado` es el HTTP, si lo hubo."""

    def __init__(self, detalle: str, estado: int | None = None):
        super().__init__(detalle)
        self.estado = estado


class Almacen(Protocol):
    def guardar(self, ruta: str, datos: bytes, tipo_mime: str) -> None:
        """Guarda el audio. Si ya estaba guardado con esa ruta, no hace nada (se puede reintentar)."""
        ...

    def url_temporal(self, ruta: str, segundos: int = 600) -> str:
        """Enlace para escuchar el audio, que vence a los `segundos` (RNF-17)."""
        ...


def tipo_base(tipo_mime: str) -> str:
    """WhatsApp manda 'audio/ogg; codecs=opus': Storage valida el tipo sin parámetros."""
    return tipo_mime.split(";", 1)[0].strip().lower() or "application/octet-stream"


def ruta_audio(establecimiento: UUID, mensaje: UUID, enviado_en: datetime, tipo_mime: str) -> str:
    local = enviado_en.astimezone(ZONA)
    extension = EXTENSIONES.get(tipo_base(tipo_mime), "bin")
    return f"{establecimiento}/{local:%Y}/{local:%m}/{mensaje}.{extension}"


class AlmacenSupabase:
    """Storage de Supabase con la sesión del usuario técnico. Pide un token nuevo antes de que venza el actual."""

    def __init__(self, url: str, clave_publicable: str, email: str, password: str, timeout: float = 20.0,
                 reloj=time.monotonic, carpeta: str = CARPETA):
        self._carpeta = carpeta
        self._url = url.rstrip("/")
        self._clave = clave_publicable
        self._email = email
        self._password = password
        self._timeout = timeout
        self._reloj = reloj
        self._token: str | None = None
        self._vence = 0.0
        self._candado = threading.Lock()

    # Sesión -------------------------------------------------------------------------------------------------------

    def _pedir(self, metodo: str, ruta: str, cuerpo: bytes | None, cabeceras: dict) -> tuple[int, bytes]:
        pedido = urllib.request.Request(f"{self._url}{ruta}", data=cuerpo, method=metodo,
                                        headers={"apikey": self._clave, **cabeceras})
        try:
            with urllib.request.urlopen(pedido, timeout=self._timeout) as respuesta:
                return respuesta.status, respuesta.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def _entrar(self) -> str:
        estado, cuerpo = self._pedir(
            "POST", "/auth/v1/token?grant_type=password",
            json.dumps({"email": self._email, "password": self._password}).encode(),
            {"Content-Type": "application/json"})
        if estado != 200:
            raise ErrorAlmacen(f"no se pudo entrar como usuario técnico de audios (HTTP {estado})", estado)
        datos = json.loads(cuerpo)
        self._token = datos["access_token"]
        # Un minuto de margen para que no venza en medio de un pedido.
        self._vence = self._reloj() + max(int(datos.get("expires_in", 3600)) - 60, 0)
        return self._token

    def _token_vigente(self, renovar: bool = False) -> str:
        with self._candado:
            if renovar or self._token is None or self._reloj() >= self._vence:
                return self._entrar()
            return self._token

    def _con_sesion(self, metodo: str, ruta: str, cuerpo: bytes | None, cabeceras: dict) -> tuple[int, bytes]:
        estado, respuesta = self._pedir(metodo, ruta, cuerpo,
                                        {**cabeceras, "Authorization": f"Bearer {self._token_vigente()}"})
        if estado in (401, 403) and b"exp" in respuesta.lower():
            # Token vencido antes de lo previsto (por ejemplo, el servicio estuvo dormido): uno nuevo, una vez.
            estado, respuesta = self._pedir(metodo, ruta, cuerpo,
                                            {**cabeceras, "Authorization": f"Bearer {self._token_vigente(True)}"})
        return estado, respuesta

    # Audios -------------------------------------------------------------------------------------------------------

    def _objeto(self, ruta: str) -> str:
        return f"{self._carpeta}/{urllib.parse.quote(ruta)}"

    def guardar(self, ruta: str, datos: bytes, tipo_mime: str) -> None:
        estado, respuesta = self._con_sesion("POST", f"/storage/v1/object/{self._objeto(ruta)}", datos,
                                             {"Content-Type": tipo_base(tipo_mime), "x-upsert": "false"})
        if estado == 200:
            return
        if estado in (400, 409) and b"exists" in respuesta.lower():
            log.info("el audio %s ya estaba guardado", ruta)        # reintento del mismo mensaje (RB-02)
            return
        raise ErrorAlmacen(f"Storage no guardó el audio (HTTP {estado})", estado)

    def url_temporal(self, ruta: str, segundos: int = 600) -> str:
        estado, respuesta = self._con_sesion("POST", f"/storage/v1/object/sign/{self._objeto(ruta)}",
                                             json.dumps({"expiresIn": segundos}).encode(),
                                             {"Content-Type": "application/json"})
        if estado != 200:
            raise ErrorAlmacen(f"Storage no dio el enlace temporal (HTTP {estado})", estado)
        return f"{self._url}/storage/v1{json.loads(respuesta)['signedURL']}"
