"""Transcripción con ElevenLabs Scribe (RB-04, RNF-13), detrás de la interfaz Transcriptor (micampo/bot/modelo.py).

Elegido por el equipo el 12/12/2026 después de comparar con audios reales (herramientas/comparar_transcripcion.py).
Se le pasan como palabras clave los nombres de lotes, campos y productos del establecimiento, para que los escriba
bien. La clave va solo en la variable de entorno ELEVENLABS_API_KEY.
"""
import json
import time
import urllib.error
import urllib.request
import uuid
from decimal import ROUND_HALF_UP, Decimal

from micampo.bot.audios import tipo_base
from micampo.bot.modelo import Uso

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODELO = "scribe_v3"
# US$ por hora de audio, transcripción por lotes, y el adicional por usar palabras clave (precios publicados en
# diciembre de 2026; solo para las métricas, RNF-12). Revisar si cambian.
PRECIO_HORA = Decimal("0.20")
PRECIO_HORA_PALABRAS_CLAVE = Decimal("0.05")
MAX_PALABRAS_CLAVE = 100
MAX_LARGO_CLAVE = 50


class ErrorTranscripcion(Exception):
    """El servicio no devolvió una transcripción usable. `estado` es el HTTP, si lo hubo (micampo.bot.errores)."""

    def __init__(self, detalle: str, estado: int | None = None):
        super().__init__(detalle)
        self.estado = estado


def _formulario(campos: list[tuple[str, str]], audio: bytes, tipo_mime: str) -> tuple[bytes, str]:
    limite = uuid.uuid4().hex
    partes = [f'--{limite}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode() for n, v in campos]
    extension = "ogg" if "ogg" in tipo_mime or "opus" in tipo_mime else "audio"
    partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="audio.{extension}"\r\n'
                  f"Content-Type: {tipo_base(tipo_mime)}\r\n\r\n".encode() + audio + b"\r\n")
    partes.append(f"--{limite}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={limite}"


def limpiar_claves(palabras: list[str]) -> list[str]:
    """Sin repetidas ni vacías, cortas, y hasta el máximo que acepta el servicio."""
    vistas, claves = set(), []
    for p in palabras:
        p = " ".join((p or "").split())
        if p and len(p) <= MAX_LARGO_CLAVE and p.lower() not in vistas:
            vistas.add(p.lower())
            claves.append(p)
    return claves[:MAX_PALABRAS_CLAVE]


def costo(segundos: Decimal, con_claves: bool) -> Decimal:
    por_hora = PRECIO_HORA + (PRECIO_HORA_PALABRAS_CLAVE if con_claves else 0)
    return (por_hora * segundos / 3600).quantize(Decimal("0.000001"), ROUND_HALF_UP)


class TranscriptorElevenLabs:
    def __init__(self, api_key: str, modelo: str = MODELO, timeout: float = 60.0, enviar=None):
        self._clave = api_key
        self._modelo = modelo
        self._timeout = timeout
        self._enviar = enviar or self._post          # para los tests: sin red
        self.version = modelo

    def _post(self, cuerpo: bytes, tipo: str) -> dict:
        pedido = urllib.request.Request(URL, data=cuerpo, method="POST",
                                        headers={"xi-api-key": self._clave, "Content-Type": tipo})
        try:
            with urllib.request.urlopen(pedido, timeout=self._timeout) as respuesta:
                return json.loads(respuesta.read())
        except urllib.error.HTTPError as e:
            # Sin el cuerpo completo en el error: puede traer datos del pedido.
            raise ErrorTranscripcion(f"ElevenLabs respondió HTTP {e.code}", e.code) from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise ErrorTranscripcion(f"ElevenLabs no respondió: {type(e).__name__}") from None

    def transcribir(self, audio: bytes, tipo_mime: str, palabras_clave: list[str] | None = None) -> tuple[str, Uso]:
        claves = limpiar_claves(palabras_clave or [])
        campos = [("model_id", self._modelo), ("language_code", "es"), ("numbers_format", "digits"),
                  ("tag_audio_events", "false")] + [("keyterms", c) for c in claves]
        inicio = time.monotonic()
        datos = self._enviar(*_formulario(campos, audio, tipo_mime))
        duracion_ms = int((time.monotonic() - inicio) * 1000)
        texto = datos.get("text")
        if not isinstance(texto, str):
            raise ErrorTranscripcion("respuesta sin texto")
        # La duración del audio: el final de la última palabra (el servicio cobra por la duración).
        finales = [Decimal(str(w["end"])) for w in datos.get("words") or [] if isinstance(w.get("end"), (int, float))]
        segundos = max(finales, default=Decimal(0))
        return " ".join(texto.split()), Uso("elevenlabs", self._modelo, 0, 0, costo(segundos, bool(claves)),
                                            duracion_ms)
