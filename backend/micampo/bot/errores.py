"""Registro de los errores de los servicios externos (tarea 8, decisión del 17/12/2026; RNF-16).

- Un error atado a un mensaje va a evento_bot, paso 'error', con el establecimiento del mensaje. El detalle es solo
  {"servicio", "estado" (HTTP o None), "mensaje"}: nunca tokens, claves, encabezados ni cuerpos completos.
- Un error sin mensaje (webhook, bucle del worker) va a error_sistema, agrupado por día, servicio y motivo. Solo
  se ve por SQL (backend/README.md).
- Cada registro va en su propia transacción: si la carga se revierte, el error queda. Y si registrarlo falla, se
  loguea y el bot sigue: nunca corta lo que se estaba haciendo.
"""
import json
import logging
import re
import threading
import time

from micampo.bot.audios import ErrorAlmacen
from micampo.bot.modelo import ErrorModelo
from micampo.bot.transcripcion_elevenlabs import ErrorTranscripcion
from micampo.db import transaccion

log = logging.getLogger(__name__)

SERVICIOS = ("whatsapp", "descarga_audio", "descarga_documento", "almacen", "transcripcion", "modelo", "interno")
LARGO_MAXIMO = 200

# Lo que nunca va al detalle, aunque venga en el texto de una excepción.
_SECRETOS = [
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer […]"),
    (re.compile(r"(?i)\b(api[_-]?key|token|password|secret|apikey|xi-api-key|authorization)\b\s*[:=]\s*\S+"), r"\1=[…]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "[…]"),             # claves de Anthropic
    (re.compile(r"\bEAA[A-Za-z0-9]{10,}"), "[…]"),               # tokens de Meta
    (re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"), "[…]"),   # JWT
    (re.compile(r"[A-Za-z0-9_\-]{32,}"), "[…]"),                 # cualquier tira larga que parezca una clave
    (re.compile(r"\+?\d[\d\s\-]{7,}\d"), "[…]"),                 # teléfonos y números largos
    (re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+"), "[…]"),          # emails
]


class FallaServicio(Exception):
    """Un servicio externo falló en un paso del bot. Lleva el servicio para el registro; la causa va en __cause__."""

    def __init__(self, servicio: str, causa: BaseException):
        super().__init__(f"{servicio}: {type(causa).__name__}")
        self.servicio = servicio
        self.causa = causa


def limpiar(texto: str | None) -> str:
    """Una línea corta y sin nada que parezca una clave, un teléfono o un email."""
    texto = " ".join(str(texto or "").split())
    for patron, reemplazo in _SECRETOS:
        texto = patron.sub(reemplazo, texto)
    if len(texto) > LARGO_MAXIMO:
        texto = texto[:LARGO_MAXIMO - 1] + "…"
    return texto or "sin detalle"


def detalle(servicio: str, e: BaseException) -> dict:
    """El detalle de un error para evento_bot: el servicio, el estado HTTP si lo hay y un mensaje corto."""
    if isinstance(e, FallaServicio):
        servicio, e = e.servicio, e.causa
    estado = getattr(e, "estado", None)
    if not isinstance(estado, int):
        estado = None
    # Los errores propios de cada cliente ya traen un texto pensado para esto; de los demás, solo el tipo.
    propio = getattr(e, "detalle", None) or (str(e) if _es_de_cliente(e) else "")
    mensaje = type(e).__name__ + (f": {propio}" if propio else "")
    return {"servicio": servicio if servicio in SERVICIOS else "interno", "estado": estado, "mensaje": limpiar(mensaje)}


def _es_de_cliente(e: BaseException) -> bool:
    """Excepciones de los clientes de Mi Campo, que arman su mensaje sin cuerpos ni claves."""
    return type(e).__module__.startswith("micampo.")


def servicio_de(e: BaseException) -> str:
    """El servicio de una excepción que llegó hasta el worker sin envolver."""
    if isinstance(e, FallaServicio):
        return e.servicio
    if isinstance(e, ErrorModelo):
        return "modelo"
    if isinstance(e, ErrorTranscripcion):
        return "transcripcion"
    if isinstance(e, ErrorAlmacen):
        return "almacen"
    return "interno"


def registrar_en_mensaje(pool, mensaje: dict, servicio: str, e: BaseException, duracion_ms: int | None = None) -> None:
    """Anota el error en la línea de tiempo del mensaje, en una transacción propia. Nunca levanta una excepción."""
    try:
        with transaccion(pool, mensaje.get("usuario_id"), mensaje.get("establecimiento_id"), "bot",
                         mensaje["id"]) as conn:
            conn.execute("select app.registrar_evento(%s, 'error', %s::jsonb, %s)",
                         (mensaje["id"], json.dumps(detalle(servicio, e)), duracion_ms))
    except Exception:  # noqa: BLE001 - registrar el error nunca corta el bot
        log.exception("no se pudo registrar el error de %s del mensaje %s", servicio, mensaje.get("id"))


class ErroresSinMensaje:
    """Suma los errores sin mensaje (webhook, bucle del worker) a error_sistema. El webhook es público: para que una
    tanda de pedidos falsos no sea una escritura en la base por pedido, los repetidos se juntan en memoria y se
    escriben como mucho una vez por `intervalo` segundos por motivo, con la cantidad acumulada: lo juntado se suma
    con el próximo error de ese motivo, y si el servicio se apaga antes, se pierde (queda en los logs). Nunca
    levanta una excepción."""

    def __init__(self, pool, intervalo: float = 10.0, reloj=time.monotonic):
        self._pool = pool
        self._intervalo = intervalo
        self._reloj = reloj
        self._candado = threading.Lock()
        self._pendientes: dict[tuple, int] = {}
        self._escrito_en: dict[tuple, float] = {}

    def registrar(self, servicio: str, motivo: str, estado_http: int | None = None) -> None:
        clave = (servicio, limpiar(motivo), estado_http)
        with self._candado:
            self._pendientes[clave] = self._pendientes.get(clave, 0) + 1
            ahora = self._reloj()
            anterior = self._escrito_en.get(clave)
            if anterior is not None and ahora - anterior < self._intervalo:
                return
            veces = self._pendientes.pop(clave)
            self._escrito_en[clave] = ahora
        try:
            with transaccion(self._pool) as conn:
                conn.execute("select app.registrar_error_sistema(%s, %s, %s, %s)", (*clave, veces))
        except Exception:  # noqa: BLE001 - registrar el error nunca corta el bot ni el webhook
            log.exception("no se pudo registrar el error de %s: %s", servicio, clave[1])
