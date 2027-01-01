"""Worker del bot: toma mensajes de la cola y los lleva por un flujo fijo (RB-01 a RB-25).

    mensaje nuevo -> clasificar -> extraer cada carga -> revisar con reglas fijas -> preguntar lo que falta
                  -> pedir confirmación (Sí, Corregir, Cancelar) -> ejecutar en una sola transacción

- El modelo solo clasifica y extrae; el sistema valida y ejecuta, y solo después del "Sí" (RB-05, RB-07, RB-09).
- Un borrador en confirmación por vez por persona. Lo que llega mientras tanto y no es la respuesta queda en espera
  y se confirma después, en el orden en que se mandó (RB-22).
- Lo que queda sin responder (RB-22, 25/12/2026): el worker revisa cada minuto y manda un recordatorio, uno solo. Una
  carga, a los 30 minutos, y vence a las 3 horas; anular o corregir algo ya cargado, a los 10, y vence a los 30. Cuenta
  desde la pregunta. Que venció se avisa cuando la persona vuelve a escribir.
- El estado vive en mensaje_bot (estado y borrador) y cada paso queda en evento_bot (HU-09).
- Audios (RB-03, RB-04): con transcriptor, el audio se baja, se guarda, se transcribe una sola vez (queda en
  mensaje_bot.transcripcion) y sigue el mismo camino que un texto. Sin transcriptor, se guarda y se avisa.
- "escribiendo…" de WhatsApp (pedido del 23/12/2026, en lugar del mensaje "Procesando el audio..."): sale apenas se
  toma un audio, o antes de llamar al modelo si es un texto. Lo que se contesta en el momento («Sí») no lo lleva, ni
  un mensaje que queda en espera: ahí no hay respuesta en camino.
- Para responder antes (pedido del 23/12/2026) hay trabajo que corre a la vez: el audio se guarda mientras se responde, los
  datos se leen mientras el modelo clasifica (micampo.bot.adelanto) y las cargas de un mensaje se leen todas juntas.
- Idempotencia: la cola no repite un id de mensaje (app.encolar_mensaje) y la carga se ejecuta en la misma
  transacción que marca el borrador como ejecutado (RB-02).
- Una consulta con varios lotes o productos posibles los lista numerados y guarda las opciones en su borrador
  ("elegir"). Si el mensaje siguiente de la persona elige uno ("el 2", "el de La Loma", "el 66"), se responde con
  ese; si no, sigue su camino: la consulta no bloquea nada (pedido del 15/12/2026; el stock, tarea 9).
- Errores de los servicios externos (WhatsApp, modelo, transcripción, descarga y guardado del audio): quedan en
  evento_bot, paso 'error', con {servicio, estado, mensaje} y sin secretos, en una transacción propia: si la carga se
  revierte, el error queda. Los que no tienen mensaje (el bucle) van a error_sistema (micampo.bot.errores).
- "Deshacer" (RB-10, HU-03) anula la última carga de la persona después de mostrarla y recibir el "Sí"
  (ver micampo/bot/deshacer.py).
- Varias cargas de un mismo mensaje (o una labor en varios lotes) se confirman juntas, en un solo mensaje numerado: "Sí" carga todas, «la 2 fue
  ayer» corrige esa, «la 2 no» la saca, "Cancelar" no carga ninguna. Antes se completa lo que le falta a cada una,
  de a una pregunta (decisión del 17/12/2026; los mensajes distintos siguen en cola, de a uno, RB-22).
- Corregir o anular una carga reciente (decisión del 17/12/2026, amplía RB-10): «me equivoqué, fue con dron», «borrá
  la otra». El modelo elige cuál de las últimas cargas de la persona (7 días) y qué quiere; el sistema muestra cómo
  queda y, con el "Sí", anula la anterior y carga la corregida en la misma transacción (RF-13). Si no se sabe cuál,
  se pregunta con la lista.
- Órdenes para el plaguero (23/12/2026; mejoras de diciembre, punto B): no mueven stock ni costos, así que se guardan sin
  el "Sí", apenas no les falta nada, después de las cargas del mismo mensaje. El texto de la orden va en un mensaje solo,
  para reenviar. "Hecho" carga la labor de la orden, con el "Sí" de siempre (D1).
- ¿Orden o ya hecha? (pedido del 26/12/2026): «ayer fumigamos» es una labor; «armame la orden», una orden. Si no se sabe
  («vamos a fumigar», «cargar una aplicación»), se pregunta antes que nada, con los datos ya leídos ("momento", en labor.py).
- La orden de una aplicación (26/12/2026): se pide sin repetir los datos («haceme la orden»), mientras se confirma o ya
  cargada. Si se cargó, la orden queda hecha con esa labor (labor.orden_id): no se carga dos veces. Al cargar una
  pulverización se ofrece con un botón.
- Aviso de compra (D6): si un producto pasó a negativo con una labor recién cargada, se ofrece cargar la compra. No bloquea
  nada: queda en el borrador del mensaje del "Sí" ("comprar") y vale para el mensaje siguiente.
- Interruptor y límite diario (RB-12, HU-10): antes de nada, la base decide si el mensaje se procesa
  (app.controlar_mensaje). Con el bot apagado o pasados los 150 mensajes del día, no se llama al modelo y se avisa
  una sola vez.

Borrador de un mensaje con cargas (mensaje_bot.borrador):
    {"referencia": "2026-12-03",            día del mensaje, base de "hoy", "ayer"... (RB-25)
     "cargas": [{"tipo": "lluvia" | "labor" | "combustible" | "compra" | "silobolsa" | "cosecha" | "envio" | "venta" |
     "alquiler_grano" | "ajuste_grano" | "silobolsa_vacia" | "orden" | "uso", "datos": {...},
                 "estado": "pendiente" | "ejecutada" | "cancelada",
                 "registro_id": ...}],
     "actual": 0,                           la carga que se está confirmando
     "espera": "confirmacion" | "dato" | "correccion",
     "campo": "mm",                         el dato preguntado, si espera == "dato"
     "opciones": [["compra", "Los compré"], ...],   los botones de esa pregunta, si tiene
     "preguntado_en": "...",                hora de la última pregunta: de ahí cuentan los plazos (RB-22)
     "preguntado_en_base": "...",           desde cuándo está esa pregunta, con el reloj de la base (para saber qué llegó
                                            después); si se repite igual, sigue la primera
     "preguntada": [0, "...", "..."],       la carga, lo que espera y el texto de esa pregunta, para saber si se repite igual
     "recordar_en": "...",                  cuándo toca el recordatorio; no está si ya salió
     "recordado_en": "...",                 cuándo salió
     "vence_en": "...",                     hasta cuándo vale el "Sí"
     "omitidas": ["compra"],                cargas del mensaje que el bot todavía no hace
     "pregunta": "...",                     el texto de la última pregunta: el modelo interpreta la respuesta con ella
     "intentos": 1,                         respuestas seguidas que no cambiaron nada (a la segunda, la salida)
     "mapa": [2, 3, 5],                     si la lista se achicó: el número original de cada opción que quedó
     "grupo": true,                         se están confirmando juntas todas las pendientes
     "elegida": 1}                          la carga del grupo que la persona nombró sin decir qué cambia
Una labor con su orden pedida lleva "con_orden": true (y "solo_orden" si la labor no se carga); cuando no queda ninguna carga
por resolver se agrega la orden, con "labor": {"registro_id", "mensaje_id", "carga"} si la labor quedó cargada.
Una carga que corrige otra ya hecha lleva "reemplaza": {"tipo", "registro_id", "resumen"} y, si no es una labor, "datos":
como estaba, para no guardar una corrección que no cambia nada.
Las respuestas ("Sí", una corrección) son otros mensajes: llevan {"respuesta_a": id, "accion": ...}.
"""
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from micampo.bot import consulta_lluvia, consulta_lote, consulta_pronostico, consulta_ventana, consultas, contexto, deshacer, errores, textos, zona_ubicacion
from micampo.bot.adelanto import CONSULTA, adivinar
from micampo.bot.audios import Almacen, ruta_audio
from micampo.bot.canal import CON_TEXTO, TAMANO_MAXIMO_AUDIO, AudioMuyGrande, Canal, Opcion
from micampo.bot.cargas import Revision, TipoCarga
from micampo.bot.cargas import factura as cargas_factura
from micampo.bot.cargas.comun import a_texto, candidatos_por_nombre, elegido, elegido_por_nombre, fmt_numero
from micampo.bot.cargas.combustible import Combustible
from micampo.bot.cargas.compra import Compra
from micampo.bot.cargas.granos import Cosecha, SalidaGrano
from micampo.bot.cargas.labor import Labor, es_cosecha, numeros_de_orden, relacionar
from micampo.bot.cargas.lluvia import Lluvia
from micampo.bot.cargas.orden import (Orden, confirma_y_pide, es_del_lugar, es_hecho, es_la_misma, habla_de_la_mezcla, mezcla_dicha, poner_por_tachada,
                                      pide_orden, pide_pdf, solo_la_orden)
from micampo.bot.cargas.productos import UNIDAD_TEXTO
from micampo.bot.cargas.silobolsa import CALCULADOS, Silobolsa
from micampo.bot.cargas.uso import CargaUso
from micampo.bot.duracion_audio import duracion_audio
from micampo.bot.errores import ErroresSinMensaje, FallaServicio
from micampo.bot.modelo import FragmentoCarga, ModeloLenguaje, Transcriptor, Uso
from micampo.bot.paralelo import Tarea
from micampo.bot.whatsapp import MARCA_NO_SOPORTADO, MARCA_UBICACION, enmascarar, es_archivo_que_no_se_lee
from micampo.db import transaccion
from micampo.fechas import ahora, fecha_local
from micampo.lector.archivo import ErrorArchivo
from micampo.lector.archivo import abrir as abrir_archivo
from micampo.lector.formato import VERSION as VERSION_LECTOR
from micampo.lector.lectura import leer as leer_documento
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.ubicacion import preparar_ubicacion
from micampo.operaciones.comun import es_dueno
from micampo.operaciones.orden_pdf import generar_pdf, nombre_archivo
from micampo.operaciones.ordenes import OrdenCargada, listar_ordenes, obtener_orden, poner_a_labor, texto_whatsapp
from micampo.operaciones.productos import pasaron_a_negativo
from micampo.operaciones.puntos_lluvia import listar_puntos, ubicar_punto
from micampo.operaciones.usos import obtener_uso
from micampo.operaciones.valores import listar_cultivos
from micampo.pronostico import Pronostico

log = logging.getLogger(__name__)

ESPERA_ELECCION = timedelta(minutes=30)     # para elegir de la lista de una consulta o contestar el aviso de compra


@dataclass(frozen=True)
class Plazo:
    """Cuánto se espera una respuesta, desde la pregunta (RB-22, decisión del 25/12/2026)."""
    recordar: timedelta
    vencer: timedelta


PLAZO_CARGA = Plazo(recordar=timedelta(minutes=30), vencer=timedelta(hours=3))
PLAZO_CAMBIO = Plazo(recordar=timedelta(minutes=10), vencer=timedelta(minutes=30))      # anular o corregir algo ya cargado
# una carga dicha para varios lotes, puntos de lluvia, bolsas, destinos del grano o productos usados, que se separa
EN_VARIOS = ("labor", "lluvia", "silobolsa", "cosecha", "orden", "uso")
PALABRAS_ELEGIR = 6     # una elección por nombre es corta: «el lote molino del campo casa»; una carga nueva, no
# Un mensaje que llega más de 30 minutos después de enviado no se procesa: Meta reintenta hasta 7 días un aviso que
# no pudo entregar (por ejemplo, con el servicio dormido) y responder tarde confunde. La hora es la que marca
# WhatsApp al recibirlo (un mensaje escrito sin señal llega con la hora en que vuelve la conexión).
EDAD_MAXIMA = timedelta(minutes=30)
LIMITE_DIARIO = 150     # mensajes por persona por día de Argentina (RB-12)
# Un audio más largo no se transcribe: se guarda (RB-03) y se pide en partes (decisión del equipo, 14/12/2026).
# Si se cambia, cambiar también textos.AUDIO_LARGO.
DURACION_MAXIMA_AUDIO = 180     # segundos
# Mensajes que se atienden a la vez, de personas distintas (22/12/2026). Los de una misma persona van de a uno: lo
# cuida la base (app.tomar_mensaje). Cada hilo usa una conexión: si se sube, subir también el máximo de db.crear_pool.
HILOS = 4
LECTURAS_A_LA_VEZ = 4   # cargas de un mismo mensaje que se le piden juntas al modelo
ARMAN_SILOBOLSAS = ("silobolsa", "cosecha")
SACAN_GRANO = ("envio", "venta", "alquiler_grano", "ajuste_grano", "silobolsa_vacia")
MUEVEN_GRANO = ARMAN_SILOBOLSAS + SACAN_GRANO
OPCIONES_CONFIRMACION = [Opcion("si", "Sí"), Opcion("corregir", "Corregir"), Opcion("cancelar", "Cancelar")]
OPCIONES_NO = [Opcion("corregir", "Corregir"), Opcion("cancelar", "Cancelar")]
OPCIONES_DESHACER = [Opcion("si", "Sí"), Opcion("cancelar", "Cancelar")]
OPCIONES_SALIDA = [Opcion("cancelar", "Cancelar")]
OPCIONES_GRUPO = [Opcion("si", "Sí, cargar todas"), Opcion("corregir", "Corregir"), Opcion("cancelar", "Cancelar todas")]
# Con la orden pedida: «Solo la orden» no carga la aplicación. Cancelar se puede escribir (WhatsApp muestra hasta 3 botones).
OPCIONES_CON_ORDEN = [Opcion("si", "Sí"), Opcion("corregir", "Corregir"),
                      Opcion(CON_TEXTO + textos.SOLO_LA_ORDEN, textos.SOLO_LA_ORDEN)]
MOTIVO_DESHACER = "Deshecha por WhatsApp"
MOTIVO_CORREGIDA = "Corregida por WhatsApp"
DIAS_MODIFICAR = 7          # cuánto para atrás se puede corregir o anular por el bot
CARGAS_A_BUSCAR = 60        # entre cuántas de esos días busca el modelo la que nombró la persona (28/12/2026)
CARGAS_A_MOSTRAR = 8        # cuántas se listan para elegir si no se sabe cuál es
_ORDINALES = {"primera": 1, "segunda": 2, "tercera": 3, "cuarta": 4, "quinta": 5, "sexta": 6, "septima": 7,
              "octava": 8}
_NUM_CARGA = r"(\d{1,2}|" + "|".join(_ORDINALES) + r")"
# «la 2 fue ayer», «en la segunda son 30 mm», «carga 3: …», «cancelá la 2», «sacá la tercera»
_REFERENCIA = re.compile(r"^(?:(?P<quitar>cancela|cancelala|saca|sacala|quita|quitala|borra|borrala|elimina)\s+)?"
                         r"(?:en\s+)?(?:la|carga)\s+(?:carga\s+)?(?:numero\s+|nro\s+)?" + _NUM_CARGA + r"\b\s*(?P<resto>.*)$")
_PREFIJO_ORIGINAL = re.compile(r"^\W*(?:en\s+)?(?:la|carga)\s+(?:carga\s+)?(?:n[uú]mero\s+|nro\.?\s+)?"
                               r"(?:\d{1,2}|primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava)\b[\s:,.\-]*",
                               re.IGNORECASE)
_SACAR = {"no", "no va", "no la cargues", "no la quiero", "no se carga", "afuera", "sacala", "cancelala", "esa no",
          "borrala", "quitala", "no la cargues nada", "no esa no"}
TIPOS: dict[str, TipoCarga] = {"lluvia": Lluvia(), "labor": Labor(), "combustible": Combustible(),
                               "compra": Compra(), "silobolsa": Silobolsa(), "orden": Orden(), "uso": CargaUso(),
                               "cosecha": Cosecha(),
                               **{t: SalidaGrano(t) for t in SACAN_GRANO}}


@dataclass
class Salida:
    """Lo que se manda a la persona cuando la transacción terminó bien."""
    textos: list[str] = field(default_factory=list)
    opciones: list[Opcion] | None = None    # botones del último texto
    archivos: list[tuple[str, bytes]] = field(default_factory=list)   # PDF (nombre y contenido); van antes que los textos
    saludo_en: int = 0                      # en qué texto va el saludo del día: nunca en uno para reenviar


@dataclass
class Contexto:
    mensaje: dict
    usuario: UUID
    establecimiento: UUID
    uso: Uso = field(default_factory=Uso)
    contexto: str | None = None     # lo que recibe el modelo además del mensaje (micampo.bot.contexto)
    anterior: dict | None = None    # el mensaje anterior de la persona (ver _anterior)
    saludo: str | None = None       # nombre con el que se saluda; se gasta en la primera respuesta que sale
    aviso: Tarea | None = None      # el envío de "escribiendo…": la respuesta sale después
    guardado: Tarea | None = None   # el audio que se está guardando mientras se responde
    adelanto: tuple[str, Tarea] | None = None   # (tipo o "consulta", la llamada al modelo que se pidió antes de saber)
    lista_previa: list[str] | None = None   # las cargas de «¿cuál querés corregir?» que este mensaje no eligió
    tomado: float = field(default_factory=time.monotonic)   # cuándo se empezó con el mensaje, para medir la espera


def _es_orden(carga: dict) -> bool:
    return carga["tipo"] == "orden"


def _sin_lo_calculado(datos):
    """El borrador sin lo que el sistema recalcula en cada revisión de una silobolsa o de su compra."""
    if isinstance(datos, dict):
        return {k: _sin_lo_calculado(v) for k, v in datos.items() if k not in CALCULADOS}
    return [_sin_lo_calculado(v) for v in datos] if isinstance(datos, list) else datos


def _es_lista(pregunta: str | None) -> bool:
    return "\n1. " in (pregunta or "")


_DE_UNA_VENTA = ("precio", "precio_por", "en_pesos", "tipo_cambio", "condicion_2", "comprador")


def _dijo_algo(tipo: str, extraido: dict | None) -> bool:
    """Si el modelo leyó algún dato en la respuesta. En las cargas de grano todo lo que se lee se puede corregir: si nada cambió,
    es que ya estaba. En una labor o una compra puede ser un dato que no va («150 litros», sin producto)."""
    no_cuentan = ("accion", "opcion", "partes") + (_DE_UNA_VENTA if tipo in SACAN_GRANO and tipo != "venta" else ())
    return any(v not in (None, False, "", "no_dice", []) for k, v in (extraido or {}).items() if k not in no_cuentan)


def _lo_mostrado(carga: dict, revision: Revision) -> list:
    """Lo que la confirmación dice de una carga que mueve grano."""
    return [TIPOS[carga["tipo"]].resumen(carga["datos"]), list(revision.detalle), list(revision.avisos)]


def _es_aplicacion(carga: dict) -> bool:
    """Una pulverización de la que se puede armar la orden y que no salió de una."""
    return carga["tipo"] == "labor" and Orden.sirve(carga["datos"]) and not (
        carga["datos"].get("orden_id") or carga["datos"].get("de_orden"))


def _plazo(b: dict) -> Plazo:
    """El de una carga nueva o el de cambiar una ya hecha: anularla, elegir cuál o confirmar cómo queda corregida."""
    cambia = "deshacer" in b or "modificar" in b or any(
        carga.get("reemplaza") and carga["estado"] == "pendiente" for carga in b["cargas"])
    return PLAZO_CAMBIO if cambia else PLAZO_CARGA


def _quedo_hecha(carga: dict) -> str:
    """" La Orden 001 quedó hecha." si la labor recién cargada era la de una orden."""
    orden = carga["tipo"] == "labor" and carga["datos"].get("orden")
    return textos.ORDEN_HECHA.format(orden=orden) if orden else ""


def _aviso_de_uso(conn, carga: dict, registro: UUID) -> str:
    """RN-32: si el uso recién cargado dejó el stock negativo, con el stock de ahora: pudo cambiar desde la pregunta."""
    aviso = obtener_uso(conn, registro).aviso if carga["tipo"] == "uso" else None
    return f" {aviso}" if aviso else ""


def _resumen(d: dict) -> str:
    """"Lluvia: 23 mm el miércoles 2/12/2026" de la carga a deshacer."""
    tipo = TIPOS[d["tipo"]]
    titulo, resumen = tipo.titulo.capitalize(), tipo.resumen(d["datos"])
    return resumen if resumen.startswith(titulo) else f"{titulo}: {resumen}"     # sin repetir «Silobolsa: Silobolsa 3…»


class Worker:
    def __init__(self, pool: ConnectionPool, canal: Canal, modelo: ModeloLenguaje,
                 reloj: Callable[[], datetime] = ahora, almacen: Almacen | None = None,
                 transcriptor: Transcriptor | None = None, panel_url: str | None = None, saludar: bool = False,
                 almacen_documentos: Almacen | None = None, pronostico: Pronostico | None = None):
        self.pool = pool
        self.canal = canal
        self.modelo = modelo
        self.reloj = reloj
        self.pronostico = pronostico       # sin él, no se sabe cuándo conviene pulverizar
        self.almacen_documentos = almacen_documentos
        self.almacen = almacen      # sin almacén configurado, los audios no se guardan (se avisa al arrancar)
        self.transcriptor = transcriptor   # sin transcriptor, el bot contesta que todavía no escucha audios
        self.panel_url = panel_url         # la ayuda lo nombra; sin él, no
        self.saludar = saludar             # el primer mensaje del día empieza con "Hola {nombre}"
        self.errores_sistema = ErroresSinMensaje(pool)   # errores sin mensaje; también los usa el webhook

    # Cola --------------------------------------------------------------------------------------------------------

    def liberar_trabados(self, minutos: int = 10) -> int:
        with transaccion(self.pool) as conn:
            return conn.execute("select app.liberar_mensajes_trabados(%s)", (minutos,)).fetchone()[0]

    def limpiar_claves(self) -> int:
        """Borra las claves contra duplicados del panel de más de 72 horas (mantenimiento; ya no valen)."""
        with transaccion(self.pool) as conn:
            return conn.execute("select app.limpiar_claves_idempotencia()").fetchone()[0]

    def procesar_siguiente(self, aviso: threading.Event | None = None) -> bool:
        """Procesa un mensaje de la cola. Devuelve False si no había ninguno. Al tomar uno prende `aviso`, para que
        otro hilo libre mire si hay más mientras este trabaja."""
        with transaccion(self.pool) as conn:
            mensaje = conn.cursor(row_factory=dict_row).execute("select * from app.tomar_mensaje()").fetchone()
        if mensaje is None:
            return False
        if aviso is not None:
            aviso.set()
        inicio = time.monotonic()
        try:
            self._procesar(mensaje)
        except Exception as e:  # noqa: BLE001 - cualquier falla deja el mensaje en error y avisa
            log.exception("error procesando el mensaje %s de %s", mensaje["id"], enmascarar(mensaje["telefono"]))
            self._marcar_error(mensaje, e)
        finally:
            log.info("mensaje %s procesado en %d ms", mensaje["id"], int((time.monotonic() - inicio) * 1000))
        return True

    def procesar_todo(self, maximo: int = 100) -> int:
        cantidad = 0
        while cantidad < maximo and self.procesar_siguiente():
            cantidad += 1
        return cantidad

    def arrancar(self, aviso: threading.Event, parar: threading.Event) -> list[threading.Thread]:
        """Prende los HILOS del worker en el mismo servicio que la API. Se apagan con `parar` y `aviso`."""
        hilos = [threading.Thread(target=self.correr, args=(aviso, parar), kwargs={"mantener": n == 0},
                                  name=f"worker-bot-{n + 1}", daemon=True) for n in range(HILOS)]
        for hilo in hilos:
            hilo.start()
        return hilos

    def correr(self, aviso: threading.Event, parar: threading.Event, espera: float = 2.0,
               mantener: bool = True) -> None:
        """Bucle de un hilo del worker. El webhook lo despierta con `aviso`. `mantener`: además hace el mantenimiento
        de cada minuto (lo hace uno solo). Al apagar termina el mensaje en curso y no toma otro."""
        ultimo_rescate = ultimo_recordatorio = 0.0
        while not parar.is_set():
            try:
                if mantener and (not ultimo_rescate or time.monotonic() - ultimo_rescate > 60):
                    self.liberar_trabados()
                    self.limpiar_claves()
                    ultimo_rescate = time.monotonic()
                if mantener and (not ultimo_recordatorio or time.monotonic() - ultimo_recordatorio > 60):
                    ultimo_recordatorio = time.monotonic()      # antes: si falla, se prueba en un minuto y se sigue atendiendo
                    while not parar.is_set() and self.recordar_siguiente():
                        aviso.set()                             # un «Sí» pudo quedar esperando a que saliera
                if self.procesar_siguiente(aviso):
                    continue
            except Exception as e:  # noqa: BLE001 - el bucle no se cae por un error de base
                log.exception("error en el bucle del worker")
                self.errores_sistema.registrar("worker", f"bucle: {type(e).__name__}")
            aviso.wait(espera)
            aviso.clear()

    def recordar_siguiente(self) -> bool:
        """Manda el recordatorio de una pregunta sin responder (RB-22). Devuelve False si no había ninguno para mandar.
        Mientras esta transacción sigue abierta, los mensajes de esa persona esperan (app.tomar_recordatorio): un «Sí» que
        llega justo se atiende después. Se anota antes de mandar, en otra transacción: si el servicio se corta en el medio,
        no se manda dos veces."""
        with transaccion(self.pool) as turno:
            p = turno.cursor(row_factory=dict_row).execute("select * from app.tomar_recordatorio(%s)",
                                                           (self.reloj(),)).fetchone()
            if p is None:
                return False
            c, b = Contexto(p, p["usuario_id"], p["establecimiento_id"]), p["borrador"]
            falla, salida = None, Salida()
            try:
                salida = self._recordatorio(b)
            except Exception as e:  # noqa: BLE001 - un borrador que no se puede mostrar no frena a los demás
                log.exception("no se pudo armar el recordatorio del mensaje %s", p["id"])
                falla = e
            b.pop("recordar_en", None)
            b["recordado_en"] = self.reloj().isoformat()
            with self._tx(c, p["id"]) as conn:
                if falla is None:
                    self._evento(c, p["id"], "recordatorio",
                                 {"texto": salida.textos[0], "opciones": [o.id for o in salida.opciones or []]}, conn=conn)
                self._guardar(conn, c, p["id"], "esperando_confirmacion", b)
            if falla is not None:
                errores.registrar_en_mensaje(self.pool, p, "interno", falla)
            self._enviar_a(p["telefono"], salida, p["id"], None, p)
        return True

    def _recordatorio(self, b: dict) -> Salida:
        """El texto del recordatorio: qué quedó, qué falta y hasta qué hora se espera, con los botones de la pregunta."""
        vence = datetime.fromisoformat(b["vence_en"])
        if "deshacer" in b:
            return Salida([textos.recordar_anular(_resumen(b["deshacer"]), vence)], OPCIONES_DESHACER)
        if "modificar" in b:
            return Salida([textos.recordar_cual(b["pregunta"], vence)])
        carga, opciones = b["cargas"][b["actual"]], self._opciones(b)
        falta = None
        if b["espera"] == "dato":
            falta = f"Me falta: {b['pregunta']}"
        elif b["espera"] == "correccion":          # dijo que algo estaba mal: no se le ofrece cargarla así
            falta = f"Querías corregir algo. {b['pregunta']}"
        if b.get("grupo"):
            lineas = [f"{i + 1}. {_resumen(b['cargas'][i])}." for i in self._pendientes(b)]
            return Salida([textos.recordar_grupo(lineas, vence, falta)], opciones)
        return Salida([textos.recordar_carga(_resumen(carga), vence, falta, corrige=bool(carga.get("reemplaza")),
                                             completa=b["espera"] != "dato")], opciones)

    # Flujo -------------------------------------------------------------------------------------------------------

    def _procesar(self, m: dict) -> None:
        if self.reloj() - m["enviado_en"] > EDAD_MAXIMA and not self._estuvo_en_espera(m):
            self._descartar(m)
            return
        if self._frenado(m):
            return
        if m["usuario_id"] is None:
            self._numero_desconocido(m)
            return
        if m["establecimiento_id"] is None or not self._es_miembro(m):
            self._cerrar_sin_contexto(m, "rechazado", textos.SIN_ESTABLECIMIENTO, "sin establecimiento activo")
            return
        c = Contexto(m, m["usuario_id"], m["establecimiento_id"])
        try:
            self._atender(c)
        finally:
            self._esperar_aviso(c)      # si algo falló, el mensaje de error también sale después
            self._terminar_guardado(c)
        self._sumar_descartado(c)

    def _atender(self, c: Contexto) -> None:
        m = c.mensaje
        pendiente = self._pendiente(c)
        if (m["tipo"] == "audio" and self.transcriptor is not None and not m.get("transcripcion")
                and not (pendiente is not None and self._llego_antes(m, pendiente))):
            self._mostrar_escribiendo(c)
        if self.saludar:
            c.saludo = self._nombre_para_saludar(c)
        if m["tipo"] == "audio" and self.transcriptor is not None and not self._transcribir(c):
            return
        if pendiente is not None and self._vencido(pendiente):
            salida = self._vencer(c, pendiente)
            accion = None if m["tipo"] == "documento" else textos.interpretar_respuesta(m["texto"])
            if accion is not None:   # era la respuesta a lo que se venció: no hay nada más que hacer
                self._cerrar(c, "rechazado", salida, error="respuesta a una carga vencida")
                return
            self._enviar(c, salida)
            pendiente = None
        if (m["texto"] or "").startswith(MARCA_UBICACION):
            self._ubicacion(c, pendiente)
        elif pendiente is not None:
            self._responder_pendiente(c, pendiente)
        else:
            self._mensaje_nuevo(c)

    def _mensaje_nuevo(self, c: Contexto) -> None:
        m = c.mensaje
        if m["tipo"] == "documento":
            self._documento(c)
            return
        if m["tipo"] == "audio" and m.get("texto") is None:
            self._guardar_audio(c)
            self._cerrar(c, "rechazado", Salida([textos.AUDIO_NO_DISPONIBLE]), error="audio sin transcriptor")
            return
        texto = m["texto"]
        if texto.startswith(MARCA_NO_SOPORTADO):
            respuesta = textos.ARCHIVO_NO_SE_LEE if es_archivo_que_no_se_lee(texto) else textos.FUERA_DE_TEMA
            self._cerrar(c, "fuera_de_tema", Salida([respuesta]))
            return
        if deshacer.es_deshacer(texto):
            self._pedir_deshacer(c)
            return
        ubicacion = self._zona_preguntada(c)
        if ubicacion is not None and self._zona_de_la_ubicacion(c, ubicacion):
            return
        if textos.es_saludo(texto):          # «hola»: una bienvenida fija, sin modelo
            self._cerrar(c, "consulta_respondida", Salida([textos.BIENVENIDA]))
            return
        if self._eleccion_de_consulta(c) or self._respuesta_a_la_compra(c) or self._mandar_pdf(c):
            return
        cortesia = textos.cortesia(texto)
        if cortesia:                         # «gracias», «👍»: sin modelo
            self._cerrar(c, "consulta_respondida", Salida([cortesia]))
            return
        if textos.es_ayuda(texto):
            self._ayuda(c, time.monotonic())
            return
        if self._orden_de_lo_cargado(c, pide_orden(texto)):
            return
        if es_hecho(texto):
            self._hecho(c)
            return
        if textos.interpretar_respuesta(texto) is not None:
            self._cerrar(c, "rechazado", Salida([textos.NADA_PENDIENTE]), error="respuesta sin carga pendiente")
            return

        inicio = time.monotonic()
        self._adelantar(c)
        clasificacion, uso = self.modelo.clasificar(texto, contexto=self._contexto(c))
        c.uso = c.uso.sumar(uso)
        if clasificacion.intencion == "otro":
            self._evento(c, m["id"], "borrador", {"intencion": "otro"}, inicio)
            if ubicacion is not None:        # quiso contestar de qué zona es: la pregunta sigue abierta
                self._repreguntar_zona(c, ubicacion)
                return
            self._cerrar(c, "fuera_de_tema", Salida([textos.FUERA_DE_TEMA]))
            return
        if clasificacion.intencion == "consulta":
            self._consulta(c, inicio)
            return
        if clasificacion.intencion == "modificar":
            self._modificar(c, inicio)
            return
        if clasificacion.intencion == "ayuda":
            self._ayuda(c, inicio)
            return

        referencia = fecha_local(m["enviado_en"])
        cargas, omitidas, extracciones, avisos = [], [], [], []
        # «aplicacion»: no se sabe si ya se hizo. Se lee como una labor y se pregunta.
        fragmentos = [FragmentoCarga("labor", f.fragmento) if f.tipo == "aplicacion" else f for f in clasificacion.cargas]
        leidas = iter(self._leer_cargas(c, [f for f in fragmentos if f.tipo in TIPOS]))
        for fragmento, dicho in zip(fragmentos, clasificacion.cargas):
            if fragmento.tipo == "orden_hecha":
                if not self._hay_ordenes(c):
                    avisos = [textos.SIN_ORDENES]
                    continue
                extraido, uso = self.modelo.extraer("labor", fragmento.fragmento, contexto=self._contexto(c))
                c.uso = c.uso.sumar(uso)
                extracciones.append({"tipo": fragmento.tipo, "fragmento": fragmento.fragmento, "extraido": extraido})
                cargas.append({"tipo": "labor", "estado": "pendiente",
                               "datos": TIPOS["labor"].de_una_orden(fragmento.fragmento, extraido, referencia)})
                continue
            tipo = TIPOS.get(fragmento.tipo)
            if tipo is None:
                omitidas.append(fragmento.tipo)
                continue
            extraido, uso = next(leidas)
            c.uso = c.uso.sumar(uso)
            extracciones.append({"tipo": fragmento.tipo, "fragmento": fragmento.fragmento, "extraido": extraido})
            if fragmento.tipo == "labor" and es_cosecha(extraido):         # no se carga como labor «otra»
                fragmento, tipo = FragmentoCarga("cosecha", fragmento.fragmento), TIPOS["cosecha"]
                extraido, uso = self.modelo.extraer("cosecha", fragmento.fragmento, contexto=self._contexto(c))
                c.uso = c.uso.sumar(uso)
                extracciones.append({"tipo": "cosecha", "fragmento": fragmento.fragmento, "extraido": extraido})
            datos = tipo.desde_extraccion(extraido, referencia)
            if fragmento.tipo == "orden":
                tipo.marcar_sin_aclarar(datos["insumos"], fragmento.fragmento)
            if fragmento.tipo == "labor":
                tipo.marcar_sin_aclarar(datos["insumos"], fragmento.fragmento)
                tipo.marcar_sueltos(datos, fragmento.fragmento)
                tipo.marcar_momento(datos, sin_aclarar=dicho.tipo == "aplicacion")
                if datos.get("momento") and habla_de_la_mezcla(fragmento.fragmento):
                    extraido, uso = self.modelo.extraer("orden", fragmento.fragmento, contexto=self._contexto(c))
                    c.uso = c.uso.sumar(uso)
                    datos.update(mezcla_dicha(extraido))
                    poner_por_tachada(datos["insumos"], extraido, fragmento.fragmento)
            cargas.append({"tipo": fragmento.tipo, "datos": datos, "estado": "pendiente"})
            if fragmento.tipo == "combustible" and sum(f.tipo == "combustible" for f in fragmentos) == 1:
                entrega = tipo.entrega_aparte(datos, fragmento.fragmento)
                if entrega is not None:
                    cargas.append({"tipo": fragmento.tipo, "datos": entrega, "estado": "pendiente"})
        relacionar([carga["datos"] for carga in cargas if carga["tipo"] == "labor" and not carga["datos"].get("de_orden")])
        self._evento(c, m["id"], "borrador", {"intencion": "carga", "cargas": extracciones, "omitidas": omitidas},
                     inicio)

        if not cargas:
            if avisos and not omitidas:
                self._cerrar(c, "rechazado", Salida(avisos), error="no hay órdenes pendientes")
            else:
                que = ", ".join(textos.NOMBRES_TIPO.get(t, t) for t in dict.fromkeys(omitidas)) or "eso"
                self._cerrar(c, "rechazado", Salida([textos.NO_DISPONIBLE.format(que=que)]),
                             error=f"cargas no disponibles: {omitidas}")
            return

        if self._ordenes_de_lo_dicho(c, cargas, referencia):
            return
        cargas.sort(key=_es_orden)               # las órdenes, al final: se arman sin el Sí
        if _es_orden(cargas[-1]) and not _es_orden(cargas[0]):
            avisos.append(textos.ORDEN_DESPUES)
        self._abrir(c, cargas, omitidas, avisos + self._avisos_omitidas(omitidas))

    def _abrir(self, c: Contexto, cargas: list[dict], omitidas: list[str] | None = None,
               avisos: list[str] | None = None) -> None:
        """El borrador de un mensaje con cargas: pregunta lo que falta o pide el Sí."""
        m = c.mensaje
        borrador = {"referencia": fecha_local(m["enviado_en"]).isoformat(), "cargas": cargas, "actual": 0,
                    "omitidas": omitidas or []}
        salida = Salida(avisos or [])
        with self._tx(c, m["id"]) as conn:
            en_cola = self._en_cola(conn, c)
            if en_cola and not _es_orden(cargas[0]):
                salida.textos.append(textos.VARIAS_EN_COLA.format(n=en_cola + 1))
            self._seguir(conn, c, m["id"], borrador, salida)
        self._enviar(c, salida)

    # Fotos y PDF (pedido del 28/12/2026) -------------------------------------------------------------------------------

    def _documento(self, c: Contexto) -> None:
        """Una foto o un PDF: si es una factura de compra, arma el borrador de la compra (cargas/factura.py). El archivo se
        guarda aunque no se pueda cargar, para revisarlo después (HU-09)."""
        m = c.mensaje
        self._mostrar_escribiendo(c)
        try:
            datos, tipo = self.canal.descargar_media(m["media_id"])
        except AudioMuyGrande:
            self._cerrar(c, "rechazado", Salida([textos.DOCUMENTO_RECHAZADO["tamano"]]), error="documento muy grande")
            return
        except Exception as e:  # noqa: BLE001
            raise FallaServicio("descarga_documento", e) from e
        self._guardar_en_paralelo(c, datos, tipo)
        try:
            archivo = abrir_archivo(datos, tipo)
        except ErrorArchivo as e:
            self._cerrar(c, "rechazado", Salida([textos.DOCUMENTO_RECHAZADO.get(e.motivo, textos.DOCUMENTO_ROTO)]),
                         error=f"documento que no se puede abrir: {e.motivo}")
            return
        inicio = time.monotonic()
        lectura, uso = leer_documento(archivo, self.modelo.leer_documento, cargas_factura.CATEGORIAS, m.get("texto"),
                                      fecha_local(self.reloj()))
        c.uso = c.uso.sumar(uso)
        with self._tx(c, m["id"]) as conn:
            self._evento(c, m["id"], "documento_leido",
                         {"version": VERSION_LECTOR, "qr": lectura.qr is not None, "datos": lectura.datos,
                          "avisos": lectura.avisos}, inicio, conn=conn)
            conn.execute("select app.actualizar_mensaje(%s, p_transcripcion => %s)",
                         (m["id"], cargas_factura.resumen(lectura)))
            cultivos = [x.nombre for x in listar_cultivos(conn)]
        que = lectura.datos["tipo_documento"]
        if que != "factura":
            self._cerrar(c, "rechazado", Salida([textos.DOCUMENTO_NO_ES_FACTURA.format(que=textos.DOCUMENTO_NOMBRES[que])]),
                         error=f"documento que no es una factura: {que}")
            return
        if not lectura.datos["legible"]:
            self._cerrar(c, "rechazado", Salida([textos.DOCUMENTO_NO_SE_LEE]), error="documento ilegible")
            return
        de_factura = cargas_factura.pasar(lectura, cultivos)
        if not de_factura.extraido["items"]:
            self._cerrar(c, "rechazado", Salida(de_factura.sin_compra), error="factura sin productos")
            return
        compra = TIPOS["compra"].desde_extraccion(de_factura.extraido, fecha_local(m["enviado_en"]))
        compra["factura"] = de_factura.factura
        self._evento(c, m["id"], "borrador", {"intencion": "carga", "cargas": [{"tipo": "compra", "documento": True,
                                                                                "extraido": de_factura.extraido}]})
        self._abrir(c, [{"tipo": "compra", "datos": compra, "estado": "pendiente"}], avisos=de_factura.avisos)

    def _adelantar(self, c: Contexto) -> None:
        """Si las palabras del mensaje dan una pista, pide la segunda llamada al modelo sin esperar la clasificación."""
        texto, para_el_modelo = c.mensaje["texto"], self._contexto(c)
        tipo = adivinar(texto)
        if tipo == CONSULTA:
            c.adelanto = tipo, Tarea("adelanto", self.modelo.elegir_consulta, texto, contexto=para_el_modelo)
        elif tipo is not None:
            c.adelanto = tipo, Tarea("adelanto", self.modelo.extraer, tipo, texto, contexto=para_el_modelo)

    @staticmethod
    def _usar_adelanto(c: Contexto, tipo: str, texto: str) -> Tarea | None:
        """Lo adelantado, solo si es exactamente la llamada que hay que hacer: del mismo tipo y con el mismo texto (la
        clasificación puede recortar el mensaje). Se usa una vez."""
        if c.adelanto is None or c.adelanto[0] != tipo or texto != c.mensaje["texto"]:
            return None
        tarea, c.adelanto = c.adelanto[1], None
        log.info("mensaje %s: se usó lo adelantado (%s)", c.mensaje["id"], tipo)
        return tarea

    def _leer_cargas(self, c: Contexto, fragmentos: list[FragmentoCarga]) -> list[tuple[dict, Uso]]:
        """Los datos de cada carga del mensaje, en el mismo orden. Se le piden al modelo todas a la vez."""
        para_el_modelo, lecturas = self._contexto(c), []
        with ThreadPoolExecutor(LECTURAS_A_LA_VEZ, "lectura") as hilos:
            for f in fragmentos:
                adelanto = self._usar_adelanto(c, f.tipo, f.fragmento)
                lecturas.append(adelanto.resultado if adelanto is not None else
                                hilos.submit(self.modelo.extraer, f.tipo, f.fragmento, contexto=para_el_modelo).result)
            return [leer() for leer in lecturas]

    def _sumar_descartado(self, c: Contexto) -> None:
        """Lo adelantado que no se usó también se paga: se suma al costo del mensaje (RNF-12). La respuesta ya salió:
        esperarlo no demora a nadie, y nada de esto puede terminar en un mensaje de error para la persona."""
        if c.adelanto is None:
            return
        (tipo, tarea), c.adelanto = c.adelanto, None
        log.info("mensaje %s: se descartó lo adelantado (%s)", c.mensaje["id"], tipo)
        try:
            _, uso = tarea.resultado()
            c.uso = c.uso.sumar(uso)
            with self._tx(c, c.mensaje["id"]) as conn:
                conn.execute("select app.actualizar_mensaje(%s, p_metricas => %s::jsonb)",
                             (c.mensaje["id"], json.dumps(self._metricas(c))))
        except Exception as e:  # noqa: BLE001
            log.warning("no se sumó el costo de lo adelantado del mensaje %s: %s", c.mensaje["id"], type(e).__name__)

    @staticmethod
    def _en_cola(conn, c: Contexto) -> int:
        """Los otros mensajes de la persona que esperan su turno."""
        return conn.execute("select count(*) from mensaje_bot where usuario_id = %s and estado in ('recibido', 'en_espera') "
                            "and id <> %s", (c.usuario, c.mensaje["id"])).fetchone()[0]

    @staticmethod
    def _avisos_omitidas(omitidas: list[str]) -> list[str]:
        """Lo que el bot no carga de un mensaje (el borrador lo deja anotado en «omitidas»)."""
        if not omitidas:
            return []
        que = ", ".join(textos.NOMBRES_TIPO.get(t, t) for t in dict.fromkeys(omitidas))
        return [f"Todavía no puedo cargar {que} por acá: eso cargalo desde el panel."]

    @staticmethod
    def _pasar_a_cosecha(b: dict) -> None:
        """Al contestar o corregir, una labor pendiente resultó ser una cosecha («fue cosecha de girasol»): sigue como
        cosecha, con lo que ya se sabía."""
        for carga in b["cargas"]:
            if carga["estado"] == "pendiente" and carga["tipo"] == "labor" and es_cosecha(carga["datos"]):
                carga.update(tipo="cosecha", datos=TIPOS["cosecha"].de_una_labor(carga["datos"]))

    def _seguir_corregido(self, conn, c: Contexto, p: dict, b: dict, salida: Salida, correcciones: list) -> None:
        """Después de una corrección: vuelve a preguntar."""
        self._pasar_a_cosecha(b)
        self._seguir(conn, c, p["id"], b, salida, correcciones=correcciones)

    def _consulta(self, c: Contexto, inicio: float, recordar: dict | None = None) -> None:
        """RB-17: el modelo elige la consulta y el período; el sistema calcula con la operación del panel.
        `recordar`: la carga pendiente, si la consulta llegó en el medio; se repite su pregunta al final."""
        m = c.mensaje
        adelanto = self._usar_adelanto(c, CONSULTA, m["texto"])
        eleccion, uso = (adelanto.resultado() if adelanto is not None else
                         self.modelo.elegir_consulta(m["texto"], contexto=self._contexto(c)))
        c.uso = c.uso.sumar(uso)
        clima = self._clima(c, eleccion)
        with self._tx(c, m["id"]) as conn:
            self._evento(c, m["id"], "borrador", {"intencion": "consulta", "eleccion": eleccion}, inicio, conn=conn)
            texto, detalle = consultas.responder(conn, eleccion, fecha_local(m["enviado_en"]), clima)
            borrador = {"consulta": eleccion}
            if isinstance(texto, consulta_lote.Elegir):
                if recordar is None and eleccion.get("consulta") in consultas.CON_ELECCION:
                    borrador["elegir"] = {"opciones": [n for n, _ in texto.opciones],
                                          "ids": [i for _, i in texto.opciones],
                                          "preguntado_en": self.reloj().isoformat()}
                    detalle = {**detalle, "opciones": borrador["elegir"]["opciones"]}
                else:                           # hay una carga esperando respuesta: no se esperan dos cosas
                    texto = texto.sin_elegir
            texto = str(texto)
            self._evento(c, m["id"], "ejecutado", {**detalle, "respuesta": texto}, conn=conn)
            self._guardar(conn, c, m["id"], "consulta_respondida", borrador)
        salida = Salida(consulta_lluvia.mensajes_por_zona(texto) if eleccion.get("consulta") == "lluvia_por_zona" else [texto])
        if recordar is not None:
            b = recordar["borrador"]
            salida.textos.append(f"{textos.SIGO_ESPERANDO} {b.get('pregunta') or ''}".strip())
            salida.opciones = self._opciones(b)
        self._enviar(c, salida)

    def _clima(self, c: Contexto, eleccion: dict) -> consulta_ventana.Clima | None:
        """El tiempo, para la ventana y el pronóstico. Se pide entre dos transacciones: ninguna espera a otro servicio."""
        de_que = {"ventana": consulta_ventana, **dict.fromkeys(consulta_pronostico.CONSULTAS, consulta_pronostico)}.get(eleccion.get("consulta"))
        if de_que is None:
            return None
        with self._tx(c, c.mensaje["id"]) as conn:
            puntos = de_que.ubicaciones(conn, eleccion)
        return consulta_ventana.pedir(self.pronostico, puntos, self.reloj())

    def _ubicacion(self, c: Contexto, pendiente: dict | None) -> None:
        """Una ubicación compartida: pregunta de qué zona es. Se guarda recién con la respuesta (RB-07)."""
        m = c.mensaje
        if pendiente is not None:                # no se esperan dos respuestas a la vez (RB-22)
            b = pendiente["borrador"]
            salida = Salida([textos.UBICACION_DESPUES, f"{textos.SIGO_ESPERANDO} {b.get('pregunta') or ''}".strip()])
            salida.opciones = self._opciones(b)
            self._cerrar(c, "consulta_respondida", salida)
            return
        with self._tx(c, m["id"]) as conn:
            dueno, zonas = es_dueno(conn), listar_puntos(conn)
        try:
            u = preparar_ubicacion(*m["texto"].removeprefix(MARCA_UBICACION).split(" ", 1))
        except (ErrorValidacion, TypeError):
            u = None
        falta = (textos.UBICACION_SOLO_DUENO if not dueno else textos.UBICACION_NO_SIRVE if u is None
                 else textos.UBICACION_SIN_ZONAS if not zonas else None)
        if falta:
            self._cerrar(c, "consulta_respondida", Salida([falta]))
            return
        self._preguntar_zona(c, {"latitud": str(u.latitud), "longitud": str(u.longitud)}, zona_ubicacion.preguntar(zonas))

    def _preguntar_zona(self, c: Contexto, u: dict, pregunta: zona_ubicacion.Pregunta, antes: str | None = None) -> None:
        """Pregunta la zona de la ubicación `u` y la deja abierta en este mensaje, para leer el que sigue."""
        borrador = {"ubicacion": {"latitud": u["latitud"], "longitud": u["longitud"], "pregunta": pregunta.texto,
                                  "opciones": pregunta.opciones, "propuesta": pregunta.propuesta,
                                  "preguntado_en": self.reloj().isoformat()}}
        with self._tx(c, c.mensaje["id"]) as conn:
            self._guardar(conn, c, c.mensaje["id"], "consulta_respondida", borrador)
        self._enviar(c, Salida([f"{antes}\n\n{pregunta.texto}" if antes else pregunta.texto],
                               [Opcion("si", "Sí"), Opcion("no", "No")] if pregunta.propuesta else None))

    def _zona_preguntada(self, c: Contexto) -> dict | None:
        """La ubicación que espera su zona, o None. Se saltean los mensajes que no se pudieron leer (un audio sin palabras, un
        archivo): no cierran la pregunta."""
        m = c.mensaje
        with self._tx(c, m["id"]) as conn:
            fila = conn.execute(
                "select borrador -> 'ubicacion' from mensaje_bot where usuario_id = %s and id <> %s and creado_en < %s "
                "and estado not in ('rechazado', 'fuera_de_tema', 'error') order by creado_en desc limit 1",
                (c.usuario, m["id"], m["creado_en"])).fetchone()
        u = fila[0] if fila else None
        if not u or "opciones" not in u or self.reloj() - datetime.fromisoformat(u["preguntado_en"]) > ESPERA_ELECCION:
            return None
        return u

    def _repreguntar_zona(self, c: Contexto, u: dict) -> None:
        self._preguntar_zona(c, u, zona_ubicacion.Pregunta(u["pregunta"], u["opciones"], u["propuesta"]), textos.UBICACION_NO_ENTENDI)

    def _zona_de_la_ubicacion(self, c: Contexto, u: dict) -> bool:
        """La respuesta a «¿de qué zona es esta ubicación?», escrita o por audio. Devuelve False si el mensaje es otra cosa."""
        m = c.mensaje
        with self._tx(c, m["id"]) as conn:
            zonas, campos, dueno = listar_puntos(conn), listar_campos(conn), es_dueno(conn)
            todas = listar_puntos(conn, archivados=True)         # la de un campo puede estar archivada
        if not dueno:                                            # dejó de serlo después de la pregunta
            self._cerrar(c, "consulta_respondida", Salida([textos.UBICACION_SOLO_DUENO]))
            return True
        accion = textos.interpretar_respuesta(m["texto"])
        if accion == "no" and u["propuesta"] and len(zonas) > 1:         # no es esa: que elija otra
            self._preguntar_zona(c, u, zona_ubicacion.de_cual(zonas))
            return True
        if accion in ("no", "cancelar"):
            self._cerrar(c, "consulta_respondida", Salida([textos.UBICACION_NO_GUARDADA]))
            return True
        zona = zona_ubicacion.buscar(todas, u["propuesta"]) if accion == "si" else None
        if zona is None:                         # sin un «Sí» a una zona propuesta no se guarda nada (dueño, 30/12/2026)
            if accion is not None or textos.es_saludo(m["texto"]) or textos.cortesia(m["texto"]):
                self._repreguntar_zona(c, u)
                return True
            opciones = [z for i in u["opciones"] if (z := zona_ubicacion.buscar(todas, i)) is not None]
            lugar = zona_ubicacion.leer(m["texto"], zonas, campos, opciones)
            if lugar is None:
                return False
            pregunta = zona_ubicacion.confirmar(lugar, zonas)
            repetida = pregunta.propuesta is not None and pregunta.propuesta == u["propuesta"]
            self._preguntar_zona(c, u, pregunta, textos.UBICACION_FALTA_EL_SI if repetida else None)
            return True
        with self._tx(c, m["id"]) as conn:
            ubicar_punto(conn, zona.id, preparar_ubicacion(u["latitud"], u["longitud"]))
            self._evento(c, m["id"], "ejecutado", {"tipo": "ubicacion_zona", "registro_id": str(zona.id)}, conn=conn)
            self._guardar(conn, c, m["id"], "consulta_respondida")
        self._enviar(c, Salida([zona_ubicacion.guardada(zona, campos, habia=zona.ubicacion is not None)]))
        return True

    def _anterior(self, c: Contexto) -> dict:
        """El mensaje anterior de la persona. Se busca una vez por mensaje."""
        if c.anterior is None:
            m = c.mensaje
            with self._tx(c, m["id"]) as conn:
                c.anterior = conn.cursor(row_factory=dict_row).execute(
                    "select id, estado, borrador from mensaje_bot where usuario_id = %s and id <> %s and creado_en < %s "
                    "order by creado_en desc limit 1", (c.usuario, m["id"], m["creado_en"])).fetchone() or {}
        return c.anterior

    def _eleccion_de_consulta(self, c: Contexto) -> bool:
        """Si el mensaje anterior de la persona fue una consulta que ofreció lotes o productos y este elige uno (por
        el número o por el nombre), responde la misma consulta con ese. Devuelve False si no es una elección."""
        m = c.mensaje
        anterior = self._anterior(c)
        e = (anterior.get("borrador") or {}).get("elegir")
        if not e or anterior["estado"] != "consulta_respondida":
            return False
        if self.reloj() - datetime.fromisoformat(e["preguntado_en"]) > ESPERA_ELECCION:
            return False
        k = elegido(m["texto"], len(e["opciones"]))
        if k is None and len(textos.normalizar(m["texto"]).split()) <= PALABRAS_ELEGIR:
            k = elegido_por_nombre(m["texto"], e["opciones"])
        if k is None:
            return False
        consulta = anterior["borrador"]["consulta"]
        if consulta.get("consulta") == "stock":
            eleccion = {**consulta, "producto": consulta_lote.POR_ID + e["ids"][k]}
        else:
            eleccion = {**consulta, "lote": consulta_lote.POR_ID + e["ids"][k], "campo": None}
        inicio = time.monotonic()
        clima = self._clima(c, eleccion)
        with self._tx(c, m["id"]) as conn:
            self._evento(c, m["id"], "borrador", {"intencion": "consulta", "eleccion": eleccion, "opcion": k + 1,
                                                  "respuesta_a": str(anterior["id"])}, inicio, conn=conn)
            texto, detalle = consultas.responder(conn, eleccion, fecha_local(m["enviado_en"]), clima)
            texto = str(getattr(texto, "sin_elegir", texto))
            self._evento(c, m["id"], "ejecutado", {**detalle, "respuesta": texto}, conn=conn)
            self._guardar(conn, c, m["id"], "consulta_respondida",
                          {"consulta": eleccion, "respuesta_a": str(anterior["id"])})
        mensajes = consulta_lluvia.mensajes_por_zona(texto) if eleccion.get("consulta") == "lluvia_por_zona" else [texto]
        self._enviar(c, Salida(mensajes))
        return True

    def _ayuda(self, c: Contexto, inicio: float) -> None:
        m = c.mensaje
        self._evento(c, m["id"], "borrador", {"intencion": "ayuda"}, inicio)
        with self._tx(c, m["id"]) as conn:
            establecimiento = conn.execute("select nombre from establecimiento where id = app.establecimiento_id()"
                                           ).fetchone()
        self._cerrar(c, "consulta_respondida",
                     Salida([textos.ayuda(establecimiento[0] if establecimiento else None, self.panel_url)]))

    def _responder_pendiente(self, c: Contexto, p: dict) -> None:
        m = c.mensaje
        b = p["borrador"]
        if self._llego_antes(m, p):
            # Llegó antes de que se hiciera la pregunta (por ejemplo, varios audios grabados sin señal que llegan
            # juntos): no puede ser la respuesta. Queda en espera y vuelve a la cola cuando se resuelva la carga
            # pendiente (RB-22).
            with self._tx(c, m["id"]) as conn:
                # Queda en la línea de tiempo: si no, un mensaje esperando no deja rastro (métricas, 17/12/2026).
                self._evento(c, m["id"], "en_espera", {"motivo": "llego_antes_de_la_pregunta",
                                                       "pendiente": str(p["id"])}, conn=conn)
                self._guardar(conn, c, m["id"], "en_espera")
            return
        if m["tipo"] == "documento":        # nunca es la respuesta: se guarda y se lee cuando le toque
            self._guardar_en_paralelo(c)
            self._dejar_en_espera(c, p, time.monotonic())
            return
        if m["tipo"] == "audio" and m.get("texto") is None:
            self._guardar_audio(c)
            self._cerrar(c, "rechazado", Salida([textos.AUDIO_NO_DISPONIBLE]), error="audio sin transcriptor")
            return

        if self._mandar_pdf(c, p):
            return
        if "deshacer" in b:
            self._responder_deshacer(c, p)
            return
        if "modificar" in b:
            self._responder_modificar(c, p)
            return
        if es_archivo_que_no_se_lee(m["texto"]):        # no es la respuesta: se le dice qué mandar y se repite la pregunta
            self._responder(c, p, b, "archivo", Salida([textos.ARCHIVO_NO_SE_LEE, b["pregunta"]], self._opciones(b)))
            return
        if self._descartar_reparto_viejo(c, p):
            return
        if self._sumar_orden(c, p):
            return
        if es_hecho(m["texto"]) and not b["cargas"][b["actual"]]["datos"].get("de_orden") and self._hay_ordenes(c):
            self._dejar_en_espera(c, p, time.monotonic())        # la que espera el Sí va primero (diseño, punto B)
            return
        accion = textos.interpretar_respuesta(m["texto"])
        espera = b["espera"]
        tipo = TIPOS[b["cargas"][b["actual"]]["tipo"]]
        if espera == "dato" and textos.duda(m["texto"]):      # se avisa cuando conteste, con esto o con lo que siga
            b["duda"] = {"texto": m["texto"], "campo": b.get("campo"), "carga": b["actual"]}
        if deshacer.es_deshacer(m["texto"]):
            # Hay una carga sin confirmar: no se adivina si "deshacer" es cancelar esta o anular la anterior.
            self._responder(c, p, b, "deshacer", Salida(
                [textos.DESHACER_CON_PENDIENTE], OPCIONES_CONFIRMACION if espera == "confirmacion" else None))
            return
        if accion is None and textos.es_ayuda(m["texto"]) and espera == "dato":
            self._sin_avance(c, p, "ayuda", None, time.monotonic())
            return
        if accion is None and (textos.cortesia(m["texto"]) or textos.es_saludo(m["texto"])):
            self._repreguntar(c, p, "cortesia")      # «gracias», «👍»: ni confirma ni cancela (RB-07), y sin modelo
            return
        if b.get("grupo") and espera in ("confirmacion", "correccion"):
            self._responder_grupo(c, p, accion)
        elif accion == "si" and espera == "dato" and (b.get("campo") in tipo.campos_si_no
                                                      or (b.get("campo") or "").endswith((".parecido", ".nuevo"))):
            self._corregir(c, p)              # "¿Fue contratada?", "¿Es Roundup?" -> "Sí": es el dato, no confirma
        elif accion == "cancelar":
            self._cancelar(c, p)
        elif accion == "si" and espera == "confirmacion":
            self._ejecutar(c, p)
        elif accion == "si" or (accion == "corregir" and espera == "correccion"):
            self._repreguntar(c, p, accion)
        elif accion == "corregir":
            b["espera"] = "correccion"
            self._responder(c, p, b, "corregir",
                            Salida([textos.PEDIR_CORRECCION.format(ejemplo=tipo.ejemplo_correccion)]))
        elif accion == "no" and espera == "confirmacion":
            self._responder(c, p, b, "no", Salida([textos.CORREGIR_O_CANCELAR], OPCIONES_NO))
        else:
            self._corregir(c, p)

    def _descartar_reparto_viejo(self, c: Contexto, p: dict) -> bool:
        """Al publicar el reparto en bolsas enteras (26/12/2026) puede quedar un borrador a medio confirmar con la cuenta
        anterior, que descuenta de más: no se carga y se pide de nuevo. Lo demás del mensaje sigue. La corrección de una
        carga ya hecha no entra: conserva las bolsas que ya tenía. Devuelve si había una."""
        m, b = c.mensaje, p["borrador"]
        labores = [i for i in self._pendientes(b) if b["cargas"][i]["tipo"] == "labor"]
        sin_marca = [i for i in labores if not b["cargas"][i].get("reemplaza")
                     and not b["cargas"][i]["datos"].get("reparto_entero")]
        if not sin_marca:
            return False
        with self._tx(c, p["id"]) as conn:
            preguntas = [f[0] for f in conn.execute(
                "select detalle ->> 'texto' from evento_bot where mensaje_id = %s and paso = 'pregunta' "
                "and detalle ->> 'texto' like %s", (p["id"], "%¿Reparto parejo %")).fetchall()]
        de = {i: b["cargas"][i]["datos"].get("varios") for i in labores}
        no_quiso = {de[i] for i in labores if b["cargas"][i]["datos"].get("reparto") is False} - {None}
        viejas = [i for i in sin_marca if de[i] not in no_quiso
                  and TIPOS["labor"].con_reparto_viejo(b["cargas"][i]["datos"], preguntas)]
        accion = textos.interpretar_respuesta(m["texto"])
        if accion == "cancelar":
            return False
        if not viejas:                           # es de antes, pero no tiene esa cuenta: sigue como uno nuevo
            for i in sin_marca:
                b["cargas"][i]["datos"]["reparto_entero"] = True
            return False
        varios = {de[i] for i in viejas} - {None}
        viejas = [i for i in labores if i in viejas or de[i] in varios]
        for i in viejas:
            b["cargas"][i]["estado"] = "cancelada"
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "reparto_viejo", "cargas": viejas}, conn=conn)
            salida = Salida([textos.REPARTO_VIEJO.format(resumen="; ".join(_resumen(b["cargas"][i]) for i in viejas))])
            if accion is None:
                salida.textos[0] += f" {textos.MENSAJE_NO_TOMADO}"
            self._siguiente(conn, c, p, b, salida)
            self._guardar(conn, c, m["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "reparto_viejo"})
        self._enviar(c, salida)
        return True

    # Pasos -------------------------------------------------------------------------------------------------------

    def _corregir(self, c: Contexto, p: dict) -> None:
        """Toma el texto como el dato preguntado o como una corrección del borrador (RB-08, HU-02)."""
        m, b = c.mensaje, p["borrador"]
        carga = b["cargas"][b["actual"]]
        tipo = TIPOS[carga["tipo"]]
        referencia = datetime.fromisoformat(b["referencia"]).date()
        nuevos = None
        if b["espera"] == "dato":
            nuevos = tipo.respuesta_directa(carga["datos"], b["campo"], self._numero_original(b, m["texto"]),
                                            referencia)
        inicio = time.monotonic()
        extraido, accion = None, "responde"
        if (nuevos is None and b["espera"] == "dato" and carga["tipo"] in MUEVEN_GRANO and _es_lista(b.get("pregunta"))
                and textos.interpretar_respuesta(m["texto"]) == "no"):
            self._sin_avance(c, p, "no", None, inicio)         # «no» a «¿a qué silobolsa?» no dice cuál ni cancela
            return
        if nuevos is None:
            # La misma llamada de siempre, con la pregunta que se hizo: el modelo interpreta la respuesta en su
            # contexto y dice si eligió una opción de la lista o si no quiere seguir. Las reglas deciden qué se hace.
            extraido, uso = self.modelo.extraer(carga["tipo"], m["texto"], carga["datos"], pregunta=b.get("pregunta"),
                                                contexto=self._contexto(c))
            c.uso = c.uso.sumar(uso)
            accion = extraido.get("accion") or "responde"
            if accion == "cancelar":
                self._cancelar(c, p)
                return
            if accion == "otra_cosa" and self._otra_cosa(c, p, inicio):
                return
            base, elegida = carga["datos"], self._opcion_elegida(b, tipo, carga["datos"], extraido, referencia)
            if elegida is not None:
                base = elegida
            nuevos, cambios = tipo.corregir(base, extraido, referencia, texto=m["texto"],
                                            campo=b.get("campo") if b["espera"] == "dato" else None)
            if elegida is not None:
                cambios = [{"campo": b["campo"], "antes": None, "despues": f"opción {extraido['opcion']}"}] + cambios
        else:
            cambios = [{"campo": k, "antes": carga["datos"].get(k), "despues": v}
                       for k, v in nuevos.items() if carga["datos"].get(k) != v and k != "fecha_dicha"]
        if not cambios and accion == "confirmar" and b["espera"] == "confirmacion" and textos.afirma(m["texto"]):
            # El modelo entendió un Sí que las reglas no («Eh, sí, sí, Carlos»), y el mensaje dice sí y no dice no.
            self._ejecutar_grupo(c, p) if b.get("grupo") else self._ejecutar(c, p)
            return
        if not cambios:
            self._sin_avance(c, p, accion, extraido, inicio)
            return
        b["intentos"] = 0
        carga["datos"] = nuevos
        self._anotar_duda(b, carga, m["texto"], (extraido or {}).get("opcion"))
        correcciones = (p["correcciones"] or []) + [
            {**cambio, "texto": m["texto"], "mensaje_id": str(m["id"]), "tipo": carga["tipo"]} for cambio in cambios]
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "correccion", "extraido": extraido, "cambios": cambios},
                         inicio, conn=conn)
            salida = Salida()
            self._seguir_corregido(conn, c, p, b, salida, correcciones)
            self._guardar(conn, c, m["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "correccion"})
        self._enviar(c, salida)

    @staticmethod
    def _anotar_duda(b: dict, carga: dict, texto: str, opcion) -> None:
        """Si la pregunta que se acaba de contestar se contestó dudando, el aviso queda en la carga hasta el Sí. Una
        corrección en la confirmación lo saca: ya lo leyó y está cambiando los datos."""
        duda = b.pop("duda", None)
        if b["espera"] != "dato":
            carga.pop("dudas", None)
            return
        if not duda or (duda["campo"], duda["carga"]) != (b.get("campo"), b["actual"]):
            return
        opciones = dict(re.findall(r"^(\d+)\. (.+)$", b.get("pregunta") or "", re.M))   # la lista que se le mostró
        if not isinstance(opcion, int) or isinstance(opcion, bool):
            k = elegido(texto, len(opciones))
            opcion = None if k is None else k + 1
        tomada = re.sub(r" \(US\$ [^()]*\)$", "", opciones.get(str(opcion), ""))
        aviso = textos.aviso_duda(duda["texto"], None if tomada.startswith("Sí") else tomada)
        carga.setdefault("dudas", []).append(aviso)

    def _otra_cosa(self, c: Contexto, p: dict, inicio: float) -> bool:
        """El mensaje no responde a la pregunta: es otra carga o una consulta (RB-22). Otra carga queda en espera
        y se hace después de esta; una consulta se responde y se vuelve a la carga pendiente. Si no es ninguna de
        las dos, devuelve False y sigue como una respuesta que no se entendió."""
        m, b = c.mensaje, p["borrador"]
        clasificacion, uso = self.modelo.clasificar(m["texto"], contexto=self._contexto(c))
        c.uso = c.uso.sumar(uso)
        if clasificacion.intencion != "otro" and (b.get("duda") or {}).get("texto") == m["texto"]:
            b.pop("duda")        # no contestaba la pregunta: su «creo que» es de otra cosa
        if clasificacion.intencion == "consulta":
            self._consulta(c, inicio, recordar=p)
            return True
        if clasificacion.intencion == "modificar":      # una carga ya hecha: después de resolver esta
            self._responder(c, p, b, "modificar", Salida([textos.MODIFICAR_CON_PENDIENTE, b.get("pregunta") or ""],
                                                         self._opciones(b)))
            return True
        if clasificacion.intencion != "carga":
            return False
        self._dejar_en_espera(c, p, inicio)
        return True

    def _dejar_en_espera(self, c: Contexto, p: dict, inicio: float) -> None:
        """Otra carga mientras se espera la respuesta de una: queda en espera y se repite la pregunta (RB-22)."""
        m, b = c.mensaje, p["borrador"]
        opciones = self._opciones(b)
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(m["id"]), "accion": "otra_carga"},
                         inicio, conn=conn)
            self._marcar_pregunta(conn, b, b.get("pregunta"), contesto=False)     # vuelve a contar el plazo (RB-22)
            self._guardar(conn, c, p["id"], "esperando_confirmacion", b)
            # Vuelve a la cola cuando se resuelva la carga pendiente, como lo que llega antes de la pregunta.
            self._evento(c, m["id"], "en_espera", {"motivo": "otra_carga", "pendiente": str(p["id"])}, conn=conn)
            self._guardar(conn, c, m["id"], "en_espera")
        self._enviar(c, Salida([textos.OTRA_CARGA_EN_ESPERA, b.get("pregunta") or ""], opciones))

    @staticmethod
    def _opcion_elegida(b: dict, tipo: TipoCarga, datos: dict, extraido: dict, referencia) -> dict | None:
        """La opción de la lista que el modelo entendió («el del molino», «el de 66»), tomada como si hubiera
        respondido ese número. Solo si la pregunta tenía una lista numerada: un número suelto no es una dosis."""
        opcion = extraido.get("opcion")
        if (not isinstance(opcion, int) or isinstance(opcion, bool) or b["espera"] != "dato" or not b.get("campo")
                or "\n1. " not in (b.get("pregunta") or "")):
            return None
        if b.get("mapa"):                       # la lista achicada se numera de nuevo: vuelve al número original
            if not 1 <= opcion <= len(b["mapa"]):
                return None
            opcion = b["mapa"][opcion - 1]
        return tipo.respuesta_directa(datos, b["campo"], str(opcion), referencia)

    @staticmethod
    def _numero_original(b: dict, texto: str) -> str:
        """Un número de la lista achicada («2») pasado al de la lista original, que es la que conoce la carga."""
        mapa = b.get("mapa")
        if not mapa:
            return texto
        k = elegido(texto, len(mapa))
        if k is not None:
            return str(mapa[k])
        # «el tercero» con dos en la lista achicada: no se busca en la original, que la persona ya no ve.
        return "0" if elegido(texto, 99) is not None else texto

    def _achicar_lista(self, b: dict, texto: str) -> str | None:
        """Si la respuesta descarta opciones de la lista pero deja más de una («Glifosato» entre tres glifosatos y un
        glufosinato), la pregunta con las que quedan, numeradas de nuevo; «Ninguno, crearlo nuevo» sigue al final.
        Anota en el borrador a qué número original va cada una. None si la respuesta no achica la lista."""
        lineas = re.findall(r"^(\d+)\. (.+)$", b.get("pregunta") or "", re.M)
        if not lineas:
            return None
        mapa = b.get("mapa") or [int(n) for n, _ in lineas]
        opciones = [(mapa[int(n) - 1] if int(n) <= len(mapa) else int(n), t) for n, t in lineas]
        nuevo = [o for o in opciones if textos.normalizar(o[1]).startswith("ninguno")]
        elegibles = [o for o in opciones if o not in nuevo]
        quedan = [elegibles[k] for k in candidatos_por_nombre(texto, [t for _, t in elegibles])]
        if not 1 < len(quedan) < len(elegibles):
            return None
        lista = quedan + nuevo
        b["mapa"] = [n for n, _ in lista]
        return "\n".join([textos.QUEDAN.format(dicho=textos.citar(texto), n=len(quedan)),
                          *(f"{k}. {t}" for k, (_, t) in enumerate(lista, 1))])

    def _sin_avance(self, c: Contexto, p: dict, accion: str, extraido: dict | None, inicio: float) -> None:
        """Una respuesta que no cambió nada. La primera vez se repite la pregunta; desde la segunda, un mensaje con
        lo que hay, lo que falta y la salida, para que nadie quede dando vueltas sin saber por qué."""
        m, b = c.mensaje, p["borrador"]
        carga = b["cargas"][b["actual"]]
        tipo = TIPOS[carga["tipo"]]
        b["intentos"] = b.get("intentos", 0) + 1
        estado = "esperando_confirmacion"
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "sin_cambios", "interpretacion": accion,
                          "extraido": extraido, "intentos": b["intentos"]}, inicio, conn=conn)
            salida = Salida()
            resumen = _resumen(carga)
            achicada = self._achicar_lista(b, m["texto"]) if b["espera"] == "dato" else None
            if achicada:
                b["intentos"] = 0                                  # descartó opciones: es un avance
                salida.textos.append(achicada)
                self._marcar_pregunta(conn, b, achicada)
                self._evento(c, p["id"], "pregunta", {"texto": achicada, "opciones": [], "mapa": b["mapa"]},
                             conn=conn)
            elif b.get("grupo"):
                # Se repiten todas: «no entendí» solo no dice qué hay que confirmar (nota del 17/12/2026).
                grupo = b.get("texto_grupo") or b.get("pregunta") or ""
                texto = textos.NO_ENTENDI_GRUPO.format(dicho=textos.citar(m["texto"]), grupo=grupo)
                b.pop("elegida", None)
                salida.textos.append(texto)
                salida.opciones = self._opciones(b)
                self._marcar_pregunta(conn, b, grupo)
                self._evento(c, p["id"], "pregunta", {"texto": texto, "opciones": [o.id for o in salida.opciones]},
                             conn=conn)
            elif b["espera"] == "confirmacion":
                texto = (textos.SIN_AVANCE_CONFIRMACION.format(resumen=resumen) if b["intentos"] >= 2
                         else textos.YA_LO_TENGO.format(resumen=resumen)
                         if carga["tipo"] in MUEVEN_GRANO and _dijo_algo(carga["tipo"], extraido)
                         else textos.no_entendi(m["texto"], resumen))
                salida.textos.append(texto)
                salida.opciones = self._opciones(b)
                self._marcar_pregunta(conn, b, b.get("pregunta"))   # el modelo sigue viendo lo que se confirma
                self._evento(c, p["id"], "pregunta", {"texto": texto, "opciones": [o.id for o in salida.opciones]},
                             conn=conn)
            elif b["intentos"] >= 2:
                texto = textos.SIN_AVANCE_DATO.format(resumen=resumen, pregunta=b.get("pregunta") or "")
                salida.textos.append(texto)
                salida.opciones = OPCIONES_SALIDA
                self._marcar_pregunta(conn, b, b.get("pregunta"))   # la respuesta se sigue leyendo con la pregunta
                self._evento(c, p["id"], "pregunta", {"texto": texto, "opciones": ["cancelar"]}, conn=conn)
            else:
                prefijo = (textos.AYUDA_PREGUNTA if accion == "ayuda" else textos.CON_EL_NUMERO
                           if textos.interpretar_respuesta(m["texto"]) == "no" and _es_lista(b.get("pregunta"))
                           else textos.NO_ENTENDI_DATO.format(dicho=textos.citar(m["texto"])))
                if b.get("mapa"):                                  # se repite la lista achicada, no la entera
                    texto = f"{prefijo} {b['pregunta']}"
                    salida.textos.append(texto)
                    self._marcar_pregunta(conn, b, b.get("pregunta"))
                    self._evento(c, p["id"], "pregunta", {"texto": texto, "opciones": [], "mapa": b["mapa"]},
                                 conn=conn)
                else:
                    estado = self._preguntar(conn, c, p["id"], b, salida, prefijo=prefijo)
            self._guardar(conn, c, p["id"], estado, b)
            self._guardar(conn, c, m["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "sin_cambios"})
        self._enviar(c, salida)

    def _marcar_pregunta(self, conn, b: dict, texto: str | None, contesto: bool = True) -> None:
        """Anota la pregunta y su hora: el plazo vuelve a contar (RB-22)."""
        b["pregunta"] = texto
        antes, desde = b.get("preguntada"), b.get("preguntado_en_base")
        self._marcar_hora(conn, b, contesto)
        # Se pide confirmar otra vez lo mismo: un «Sí» mandado después de verlo la primera vez es la respuesta, aunque el bot
        # todavía estuviera contestando otro mensaje (conversación del 17/12/2026). Con cualquier cambio, no (RB-07).
        if desde and antes == b["preguntada"] and b.get("espera") == "confirmacion":
            b["preguntado_en_base"] = desde

    def _marcar_hora(self, conn, b: dict, contesto: bool = True) -> None:
        """La hora de la pregunta y sus plazos (RB-22). Si la persona `contesto`, lo que se pregunta ahora puede tener su
        recordatorio; si no (llegó otra carga), el plazo vuelve a empezar pero no se le recuerda dos veces lo mismo."""
        ahora_, plazo = self.reloj(), _plazo(b)
        b["preguntado_en"] = ahora_.isoformat()
        b["preguntado_en_base"] = conn.execute("select clock_timestamp()").fetchone()[0].isoformat()
        b["preguntada"] = [b.get("actual"), b.get("espera"), b.get("pregunta")]
        b["vence_en"] = (ahora_ + plazo.vencer).isoformat()
        if contesto:
            b.pop("recordado_en", None)
        if "recordado_en" not in b:
            b["recordar_en"] = (ahora_ + plazo.recordar).isoformat()

    def _repreguntar(self, c: Contexto, p: dict, accion: str) -> None:
        b = p["borrador"]
        with self._tx(c, p["id"]) as conn:
            salida = Salida()
            con_numero = accion == "si" and b["espera"] == "dato" and _es_lista(b.get("pregunta"))
            self._seguir(conn, c, p["id"], b, salida, prefijo=textos.CON_EL_NUMERO if con_numero else None)
            self._guardar(conn, c, c.mensaje["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": accion})
        self._enviar(c, salida)

    def _ejecutar(self, c: Contexto, p: dict) -> None:
        """El "Sí": ejecuta la carga actual en la misma transacción que deja todo anotado (RB-09, RNF-01)."""
        m, b = c.mensaje, p["borrador"]
        carga = b["cargas"][b["actual"]]
        tipo = TIPOS[carga["tipo"]]
        hoy = fecha_local(self.reloj())
        salida = Salida()
        respuesta = {"respuesta_a": str(p["id"]), "accion": "si"}
        with self._tx(c, p["id"]) as conn:
            # Se vuelve a mirar dentro de la transacción: si ya se ejecutó, no se carga dos veces (RB-02).
            self._tomar_turno(conn)
            estado = conn.execute("select estado from mensaje_bot where id = %s", (p["id"],)).fetchone()[0]
            if estado != "esperando_confirmacion" or carga["estado"] != "pendiente":
                self._guardar(conn, c, m["id"], "rechazado", {"respuesta_a": str(p["id"]), "accion": "si"},
                              error="la carga ya no estaba pendiente")
                salida.textos.append(textos.NADA_PENDIENTE)
            else:
                revisiones = {b["actual"]: self._revisar(conn, b, b["actual"], hoy)}
                self._mirar_la_correccion(conn, b, revisiones, hoy)
                revision = revisiones[b["actual"]]
                self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(m["id"]), "accion": "si"}, conn=conn)
                self._comparar_con_lo_mostrado(carga, revision)
                if revision.falta or revision.cambio:
                    # Algo dejó de valer entre la pregunta y el "Sí" (raro): se vuelve a preguntar.
                    salida.textos += [revision.cambio] if revision.cambio else []
                    self._seguir(conn, c, p["id"], b, salida)
                elif self._sin_cambios(carga, revision):
                    carga["estado"] = "cancelada"
                    salida.textos.append(textos.NADA_CAMBIADO)
                    self._siguiente(conn, c, p, b, salida)
                else:
                    self._evento(c, p["id"], "confirmado", {"carga": b["actual"]}, conn=conn)
                    # El contexto de esta transacción lleva el id del mensaje con el borrador: la carga queda
                    # unida a ese mensaje (mensaje_id) y a su audio o texto original.
                    registro = self._ejecutar_carga(conn, c, p["id"], b["actual"], carga, hoy)
                    salida.textos.append(
                        textos.CORREGIDA.format(nombre=tipo.nombre, resumen=tipo.resumen(carga["datos"]))
                        if carga.get("reemplaza")
                        else f"Listo, cargué {tipo.nombre}: {tipo.resumen(carga['datos'])}.{_quedo_hecha(carga)}")
                    salida.textos[-1] += _aviso_de_uso(conn, carga, registro)
                    self._siguiente(conn, c, p, b, salida)
                    respuesta |= self._ofrecer_compra(conn, c, b, [registro] if tipo.tipo == "labor" else [], salida)
                    self._ofrecer_orden(conn, c, b, [carga], salida)
                self._guardar(conn, c, m["id"], "ejecutado", respuesta)
        self._enviar(c, salida)

    def _cancelar(self, c: Contexto, p: dict, solo_orden: bool = False) -> None:
        """Cancela la carga que se está confirmando; si se confirmaban juntas, todas (las que quedaban pendientes).
        `solo_orden`: las aplicaciones no se cargan, pero sus órdenes se arman igual."""
        b = p["borrador"]
        canceladas = self._pendientes(b) if b.get("grupo") else self._las_de_la_correccion(b, b["actual"])
        for i in canceladas:
            b["cargas"][i]["estado"] = "cancelada"
            if solo_orden and b["cargas"][i].get("con_orden"):
                b["cargas"][i]["solo_orden"] = True
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(c.mensaje["id"]), "accion": "cancelar", "carga": b["actual"],
                          "cargas": canceladas}, conn=conn)
            cancelada = getattr(TIPOS[b["cargas"][b["actual"]]["tipo"]], "cancelada", textos.CANCELADO)
            # Con «Solo la orden» no hace falta decir que no se cargó: llega la orden.
            salida = Salida([] if solo_orden else [textos.NINGUNA_CARGADA if len(canceladas) > 1 else cancelada])
            self._siguiente(conn, c, p, b, salida)
            self._guardar(conn, c, c.mensaje["id"], "cancelado", {"respuesta_a": str(p["id"]), "accion": "cancelar"})
        self._enviar(c, salida)

    def _siguiente(self, conn, c: Contexto, p: dict, b: dict, salida: Salida) -> None:
        """Pasa a la próxima carga del mismo mensaje, o cierra el mensaje (HU-21: si se cancela una, siguen las otras)."""
        self._agregar_ordenes(conn, b, p["id"])
        pendientes = self._pendientes(b)
        if pendientes:
            b["actual"] = pendientes[0]
            self._seguir(conn, c, p["id"], b, salida)
            return
        alguna = any(carga["estado"] == "ejecutada" for carga in b["cargas"])
        self._guardar(conn, c, p["id"], "ejecutado" if alguna else "cancelado", b)

    def _vencer(self, c: Contexto, p: dict) -> Salida:
        b = p["borrador"]
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "error", {"motivo": "venció sin respuesta", "preguntado_en": b["preguntado_en"]},
                         conn=conn)
            self._guardar(conn, c, p["id"], "vencido", b)
        if "deshacer" in b:
            return Salida([textos.DESHACER_VENCIDO.format(resumen=_resumen(b["deshacer"]))])
        if "modificar" in b:
            return Salida([textos.MODIFICAR_VENCIDO])
        indices = self._pendientes(b) if b.get("grupo") else [b["actual"]]
        resumen = "; ".join((r := _resumen(b["cargas"][i]))[0].lower() + r[1:] for i in indices)
        return Salida([textos.VENCIDO.format(resumen=resumen)])

    # Deshacer (RB-10, HU-03) ---------------------------------------------------------------------------------------

    def _pedir_deshacer(self, c: Contexto) -> None:
        """Busca la última carga de la persona y pide confirmación mostrándola. Antes prueba la anulación y la
        descarta, así no se pide un "Sí" para algo que la base no deja anular (por ejemplo, un ciclo cerrado)."""
        m = c.mensaje
        inicio = time.monotonic()
        with self._tx(c, m["id"]) as conn:
            ultima = deshacer.ultima_carga(conn, c.usuario, {t: tipo.tabla for t, tipo in TIPOS.items()})
            if ultima is None:
                self._evento(c, m["id"], "borrador", {"intencion": "deshacer", "carga": None}, inicio, conn=conn)
                self._guardar(conn, c, m["id"], "rechazado", error="no hay carga para deshacer")
                salida = Salida([textos.NADA_PARA_DESHACER])
            else:
                d = {"tipo": ultima.tipo, "registro_id": str(ultima.registro_id),
                     "mensaje_id": str(ultima.mensaje_id), "datos": ultima.datos}
                self._evento(c, m["id"], "borrador", {"intencion": "deshacer", "carga": d,
                                                      "anulada": ultima.anulada}, inicio, conn=conn)
                problema = None if ultima.anulada else self._probar_anulacion(conn, d)
                if ultima.anulada:
                    self._guardar(conn, c, m["id"], "rechazado", error="la última carga ya está anulada")
                    salida = Salida([textos.YA_DESHECHA.format(resumen=_resumen(d))])
                elif problema:
                    self._guardar(conn, c, m["id"], "rechazado", error=f"no se puede deshacer: {problema}")
                    salida = Salida([textos.NO_SE_PUEDE_DESHACER.format(resumen=_resumen(d), motivo=problema)])
                else:
                    b = {"deshacer": d, "espera": "confirmacion"}
                    texto = textos.CONFIRMAR_DESHACER.format(resumen=_resumen(d))
                    self._marcar_hora(conn, b)
                    self._evento(c, m["id"], "pregunta", {"texto": texto, "opciones": ["si", "cancelar"]}, conn=conn)
                    self._guardar(conn, c, m["id"], "esperando_confirmacion", b)
                    salida = Salida([texto], OPCIONES_DESHACER)
        self._enviar(c, salida)

    def _probar_anulacion(self, conn, d: dict) -> str | None:
        """Anula dentro de un punto de guardado que siempre se descarta. Devuelve por qué no se puede, o None."""
        try:
            with conn.transaction(force_rollback=True):
                TIPOS[d["tipo"]].anular(conn, UUID(d["registro_id"]), MOTIVO_DESHACER)
        except (ErrorValidacion, SinPermiso) as e:
            return str(e)
        return None

    def _responder_deshacer(self, c: Contexto, p: dict) -> None:
        m, b = c.mensaje, p["borrador"]
        accion = textos.interpretar_respuesta(m["texto"])
        if accion in ("cancelar", "no"):
            with self._tx(c, p["id"]) as conn:
                self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(m["id"]), "accion": accion},
                             conn=conn)
                self._guardar(conn, c, p["id"], "cancelado", b)
                self._guardar(conn, c, m["id"], "cancelado", {"respuesta_a": str(p["id"]), "accion": accion})
            self._enviar(c, Salida([textos.DESHACER_CANCELADO]))
        elif accion == "si":
            self._ejecutar_deshacer(c, p)
        else:
            self._responder(c, p, b, "sin_cambios", Salida([textos.SI_O_CANCELAR], OPCIONES_DESHACER))

    def _ejecutar_deshacer(self, c: Contexto, p: dict) -> None:
        """El "Sí": anula con la operación del panel, en la misma transacción que deja todo anotado (RF-13)."""
        m, b = c.mensaje, p["borrador"]
        d = b["deshacer"]
        tipo = TIPOS[d["tipo"]]
        with self._tx(c, p["id"]) as conn:
            self._tomar_turno(conn)
            estado = conn.execute("select estado from mensaje_bot where id = %s", (p["id"],)).fetchone()[0]
            if estado != "esperando_confirmacion":
                self._guardar(conn, c, m["id"], "rechazado", {"respuesta_a": str(p["id"]), "accion": "si"},
                              error="el pedido de deshacer ya no estaba pendiente")
                salida = Salida([textos.NADA_PENDIENTE])
            else:
                self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(m["id"]), "accion": "si"}, conn=conn)
                try:
                    with conn.transaction():
                        tipo.anular(conn, UUID(d["registro_id"]), MOTIVO_DESHACER)
                except (ErrorValidacion, SinPermiso) as e:
                    # Cambió algo entre la pregunta y el "Sí" (la anularon desde el panel, se cerró el ciclo).
                    self._evento(c, p["id"], "error", {"deshacer": str(e)}, conn=conn)
                    self._guardar(conn, c, p["id"], "rechazado", b, error=f"no se pudo deshacer: {e}")
                    salida = Salida([textos.NO_SE_PUEDE_DESHACER.format(resumen=_resumen(d), motivo=e)])
                else:
                    self._evento(c, p["id"], "confirmado", {"deshacer": d["registro_id"]}, conn=conn)
                    self._evento(c, p["id"], "ejecutado", {"anulada": d["registro_id"], "tipo": d["tipo"]}, conn=conn)
                    self._guardar(conn, c, p["id"], "ejecutado", b)
                    salida = Salida([f"Listo, anulé {tipo.nombre}: {tipo.resumen(d['datos'])}."])
                self._guardar(conn, c, m["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "si"})
        self._enviar(c, salida)

    def _seguir(self, conn, c: Contexto, mensaje_id: UUID, b: dict, salida: Salida, *, prefijo: str | None = None,
                correcciones: list | None = None) -> None:
        """Pregunta lo que sigue y guarda el borrador."""
        estado = self._preguntar(conn, c, mensaje_id, b, salida, prefijo)
        self._guardar(conn, c, mensaje_id, estado, b, correcciones=correcciones)

    def _preguntar(self, conn, c: Contexto, mensaje_id: UUID, b: dict, salida: Salida, prefijo: str | None = None) -> str:
        """Revisa las cargas pendientes con reglas fijas y arma la pregunta: el dato que le falta a la primera que esté
        incompleta o, si están todas completas, la confirmación (de todas juntas si son varias, 17/12/2026). Las órdenes
        completas no se confirman: se guardan. Devuelve el estado en que queda el mensaje."""
        b.pop("mapa", None)                    # una pregunta nueva trae su lista completa y sus botones
        b.pop("opciones", None)
        b.pop("sin_cambios", None)
        hoy = fecha_local(self.reloj())
        pendientes = self._pendientes(b)
        revisiones = {}
        for i in self._en_orden(b, pendientes):
            if self._definir(b, i):              # dijo que quería la orden: ya no es una labor, y va después de las cargas
                return self._preguntar(conn, c, mensaje_id, b, salida, prefijo)
            carga = b["cargas"][i]
            revision = self._revisar(conn, b, i, hoy)
            self._evento(c, mensaje_id, "validacion",
                         {"carga": i, "falta": revision.falta, "error": revision.error, "avisos": revision.avisos},
                         conn=conn)
            if revision.falta == "imposible":
                return self._no_se_puede(conn, c, mensaje_id, b, i, revision, salida, prefijo)
            if revision.falta:
                tipo = TIPOS[carga["tipo"]]
                b.update(actual=i, grupo=False, espera="dato", campo=revision.falta)
                b.pop("elegida", None)
                texto = b["pregunta"] = tipo.pregunta(carga["datos"], revision)
                iguales = [x for x in b["cargas"] if _es_orden(x) == _es_orden(carga)]
                if len(iguales) > 1:
                    texto = (f"Carga {i + 1} de {len(iguales)}. {texto}" if not _es_orden(carga)
                             else f"{carga['datos'].get('lote_nombre') or 'Orden'}: {texto}")
                if revision.opciones:
                    b["opciones"] = [list(o) for o in revision.opciones]
                elif revision.falta == "bloqueo":                 # que se vea cómo salir
                    b["opciones"] = [[o.id, o.titulo] for o in OPCIONES_SALIDA]
                self._hacer_pregunta(conn, c, mensaje_id, b, salida, texto, self._opciones(b), prefijo)
                return "esperando_confirmacion"
            if self._separar(b, i):              # una labor en varios lotes: una carga por lote, y se revisan todas
                return self._preguntar(conn, c, mensaje_id, b, salida, prefijo)
            revisiones[i] = revision
        if self._repartir_de_nuevo(conn, b, pendientes):
            return self._preguntar(conn, c, mensaje_id, b, salida, prefijo)
        self._mirar_la_correccion(conn, b, revisiones, hoy)
        for i, revision in revisiones.items():
            if revision.falta:
                return self._no_se_puede(conn, c, mensaje_id, b, i, revision, salida, prefijo)
        con_dudas = {i: replace(r, avisos=[*r.avisos, *b["cargas"][i].get("dudas", [])])     # solo para mostrar
                     for i, r in revisiones.items()}
        if _es_orden(b["cargas"][pendientes[0]]):
            salida.textos += [a for i in pendientes for a in b["cargas"][i].get("dudas", [])]
            self._armar_ordenes(conn, c, mensaje_id, b, pendientes, salida)
            return "ejecutado"
        b.update(espera="confirmacion", campo=None, actual=pendientes[0], grupo=len(pendientes) > 1)
        b.pop("elegida", None)
        if b["grupo"]:
            texto = b["pregunta"] = b["texto_grupo"] = self._texto_grupo(b, pendientes, con_dudas)
        else:
            texto = b["pregunta"] = self._confirmacion(b["cargas"][pendientes[0]], con_dudas[pendientes[0]])
            if self._sin_cambios(b["cargas"][pendientes[0]], revisiones[pendientes[0]]):
                b["sin_cambios"] = True
        for i in pendientes:
            if b["cargas"][i]["tipo"] in MUEVEN_GRANO:
                b["cargas"][i]["mostrado"] = _lo_mostrado(b["cargas"][i], revisiones[i])
        self._hacer_pregunta(conn, c, mensaje_id, b, salida, texto, self._opciones(b), prefijo)
        return "esperando_confirmacion"

    def _no_se_puede(self, conn, c: Contexto, mensaje_id: UUID, b: dict, i: int, revision: Revision, salida: Salida,
                     prefijo: str | None) -> str:
        """Una corrección que no se puede hacer: se cierra, con todas sus partes, y se sigue con las otras cargas. No hay nada que
        contestar."""
        for k in self._las_de_la_correccion(b, i):
            b["cargas"][k]["estado"] = "cancelada"
        salida.textos.append(f"{revision.error}\n{textos.QUEDO_COMO_ESTABA}")
        if self._pendientes(b):
            return self._preguntar(conn, c, mensaje_id, b, salida, prefijo)
        return "ejecutado" if any(x["estado"] == "ejecutada" for x in b["cargas"]) else "cancelado"

    @staticmethod
    def _las_de_la_correccion(b: dict, i: int) -> list[int]:
        """La carga i y, si corrige una cosecha repartiéndola, las otras partes sin confirmar: valen todas o ninguna, porque la
        primera anula la cosecha entera y las otras solas serían kilos de más."""
        parte_de = b["cargas"][i].get("parte_de")
        return [k for k, otra in enumerate(b["cargas"])
                if k == i or parte_de and otra.get("parte_de") == parte_de and otra["estado"] == "pendiente"]

    def _mirar_la_correccion(self, conn, b: dict, revisiones: dict[int, Revision], hoy) -> None:
        """Una cosecha que se corrige repartiéndola: lo que ya había salido se compara con todas las partes cargadas. Si no
        alcanza, no se puede ninguna; si es de un acopio, se avisa en la última."""
        primera = next((i for i in revisiones if b["cargas"][i].get("parte_de") and b["cargas"][i].get("reemplaza")), None)
        if primera is None or any(r.falta for r in revisiones.values()):
            return
        partes = self._las_de_la_correccion(b, primera)
        copias = [deepcopy(b["cargas"][k]) for k in partes]
        try:
            with conn.transaction(force_rollback=True):
                self._anular_anterior(conn, copias[0])
                for copia in copias:
                    TIPOS["cosecha"].ejecutar(conn, copia["datos"], hoy)
                avisos = TIPOS["cosecha"].alcanza(conn, copias[0]["datos"])
        except (ErrorValidacion, SinPermiso) as e:
            revisiones[primera] = Revision(falta="imposible", error=str(e))
            return
        ultima = revisiones[partes[-1]]
        revisiones[partes[-1]] = replace(ultima, avisos=[*ultima.avisos, *avisos])

    @staticmethod
    def _en_orden(b: dict, indices: list[int]) -> list[int]:
        """El orden en que se revisan: el del mensaje, con lo que mueve grano después de las compras (la silobolsa vacía que
        se descuenta puede ser una de esas)."""
        compra = any(b["cargas"][i]["tipo"] == "compra" for i in indices)
        return sorted(indices, key=lambda i: compra and b["cargas"][i]["tipo"] in MUEVEN_GRANO)

    @staticmethod
    def _definir(b: dict, i: int) -> bool:
        """Lo contestado a «¿Armo la orden de trabajo o ya se aplicó?». Devuelve si la labor pasó a ser una orden."""
        carga = b["cargas"][i]
        momento = carga["datos"].get("momento") if carga["tipo"] == "labor" else None
        if momento == "orden":
            carga.update(tipo="orden", datos=Orden.de_lo_dicho(carga["datos"], datetime.fromisoformat(b["referencia"]).date()))
            return True
        if momento == "las_dos":
            carga["con_orden"] = True
        return False

    @staticmethod
    def _separar(b: dict, i: int) -> bool:
        """Pasa la carga i, si es de varios lotes, a una por lote (pedido del 21/12/2026). Si corrige una ya hecha, la
        reemplaza la de su lote y las otras son nuevas."""
        carga = b["cargas"][i]
        separadas = TIPOS[carga["tipo"]].separar(carga["datos"]) if carga["tipo"] in EN_VARIOS else None
        if not separadas:
            return False
        nueva = {"tipo": carga["tipo"], "estado": "pendiente", **({"con_orden": True} if carga.get("con_orden") else {}),
                 **({"dudas": carga["dudas"]} if carga.get("dudas") else {})}
        anterior = carga.get("reemplaza")
        propio = {}
        if carga["tipo"] == "cosecha":
            propio["reparto"] = uuid4().hex      # las que se dijeron juntas, por si después corrigen el total
            if parte_de := carga.get("parte_de") or (anterior or {}).get("registro_id"):
                propio["parte_de"] = parte_de
        suya = TIPOS["labor"].la_corregida(separadas, anterior["registro_id"]) if anterior and carga["tipo"] == "labor" else 0
        b["cargas"][i:i + 1] = [{**(carga if n == suya else nueva), **propio, "datos": datos}
                                for n, datos in enumerate(separadas)]
        return True

    @staticmethod
    def _repartir_de_nuevo(conn, b: dict, pendientes: list[int]) -> bool:
        """Un total en bolsas dicho para varios lotes, según las ha con que quedó cada uno. Devuelve si cambió algo: hay
        que revisarlas otra vez."""
        labores: dict[str, list[dict]] = {}
        for i in pendientes:
            datos = b["cargas"][i]["datos"]
            if b["cargas"][i]["tipo"] == "labor" and datos.get("varios"):
                labores.setdefault(datos["varios"], []).append(datos)
        return any([TIPOS["labor"].repartir_de_nuevo(conn, cargas) for cargas in labores.values()])

    def _hacer_pregunta(self, conn, c: Contexto, mensaje_id: UUID, b: dict, salida: Salida, texto: str,
                        opciones: list[Opcion] | None, prefijo: str | None) -> None:
        if prefijo:
            texto = f"{prefijo} {texto}"
        self._marcar_hora(conn, b)
        salida.textos.append(texto)
        salida.opciones = opciones
        self._evento(c, mensaje_id, "pregunta", {"texto": texto, "opciones": [o.id for o in opciones or []]}, conn=conn)

    @staticmethod
    def _pendientes(b: dict) -> list[int]:
        """Lo que falta resolver ahora: primero las cargas; cuando no queda ninguna, las órdenes."""
        pendientes = [i for i, carga in enumerate(b["cargas"]) if carga["estado"] == "pendiente"]
        return [i for i in pendientes if not _es_orden(b["cargas"][i])] or pendientes

    @staticmethod
    def _opciones(b: dict) -> list[Opcion] | None:
        """Los botones de la pregunta que está esperando respuesta."""
        if b.get("espera") == "dato" and b.get("opciones"):
            return [Opcion(id_, titulo) for id_, titulo in b["opciones"]]
        if b.get("espera") != "confirmacion":
            return None
        if b.get("grupo"):
            return OPCIONES_GRUPO
        if b.get("sin_cambios"):
            return OPCIONES_SALIDA
        return OPCIONES_CON_ORDEN if b["cargas"][b["actual"]].get("con_orden") else OPCIONES_CONFIRMACION

    def _revisar(self, conn, b: dict, i: int, hoy) -> Revision:
        """La revisión de reglas fijas de una carga. La que corrige una carga ya hecha se revisa como si la anterior ya
        estuviera anulada (si no, por ejemplo, el stock o las ha se contarían dos veces) y sin dejar nada hecho."""
        if b["cargas"][i]["tipo"] in SACAN_GRANO:   # lo que hay para sacar depende de las otras cargas del mensaje
            with conn.transaction(force_rollback=True):
                self._hacer_las_de_antes(conn, b, i, hoy)
                return self._revisar_sola(conn, b, i, hoy)
        carga = b["cargas"][i]
        primera = b["cargas"][self._las_de_la_correccion(b, i)[0]]
        if primera is not carga and primera.get("reemplaza"):       # otra parte de la misma corrección: la cosecha vieja ya no está
            try:
                with conn.transaction(force_rollback=True):
                    self._anular_anterior(conn, deepcopy(primera))
                    return self._revisar_sola(conn, b, i, hoy)
            except (ErrorValidacion, SinPermiso) as e:
                return Revision(falta="imposible", error=f"No puedo corregir esa carga: {e}")
        return self._revisar_sola(conn, b, i, hoy)

    def _hacer_las_de_antes(self, conn, b: dict, i: int, hoy) -> None:
        """Carga lo que mueve grano y va antes en el mismo mensaje, en un punto de guardado que después se descarta: «mandé 30
        al acopio y vendí el resto» saca el resto de lo que queda después del envío."""
        orden = self._en_orden(b, self._pendientes(b))
        antes = [b["cargas"][k] for k in orden[:orden.index(i)]] if i in orden else []
        arman = any(carga["tipo"] in ARMAN_SILOBOLSAS for carga in antes)
        for carga in antes:
            if carga["tipo"] not in MUEVEN_GRANO and not (arman and carga["tipo"] == "compra"):
                continue
            copia = deepcopy(carga)
            try:
                with conn.transaction():
                    if copia.get("reemplaza"):
                        self._anular_anterior(conn, copia)
                    TIPOS[copia["tipo"]].ejecutar(conn, copia["datos"], hoy)
            except (ErrorValidacion, SinPermiso):
                continue                         # lo dice su propia revisión

    def _revisar_sola(self, conn, b: dict, i: int, hoy) -> Revision:
        carga = b["cargas"][i]
        tipo = TIPOS[carga["tipo"]]
        if carga["tipo"] in ARMAN_SILOBOLSAS:
            self._mirar_las_otras(b, i)
            carga["datos"]["en_partes"] = bool(carga.get("parte_de"))
        elif carga["tipo"] in SACAN_GRANO:
            orden = self._en_orden(b, self._pendientes(b))
            tipo.mirar_las_de_antes(carga["datos"], [b["cargas"][k]["datos"] for k in orden[:orden.index(i)]
                                                     if b["cargas"][k]["tipo"] in SACAN_GRANO] if i in orden else [])
        anterior = carga.get("reemplaza")
        if not anterior:                           # la segunda de una corrección a varios lotes es una carga nueva
            carga["datos"].pop("corrige_id", None)
            revision = tipo.revisar(conn, carga["datos"], hoy)
            if carga["tipo"] == "cosecha" and not revision.falta:
                # Recién ahora se sabe de qué lote es y a qué silobolsa va: con eso se suman las de antes del mismo mensaje.
                sumado = [carga["datos"].get(k) for k in ("kg_antes", "kg_en_bolsa")]
                self._mirar_las_otras(b, i)
                if sumado != [carga["datos"].get(k) for k in ("kg_antes", "kg_en_bolsa")]:
                    revision = tipo.revisar(conn, carga["datos"], hoy)
            return revision
        try:
            with conn.transaction(force_rollback=True):
                self._anular_anterior(conn, carga)
                return tipo.revisar(conn, carga["datos"], hoy)
        except (ErrorValidacion, SinPermiso) as e:
            return Revision(falta="imposible", error=f"No puedo corregir esa carga: {e}")

    @staticmethod
    def _mirar_las_otras(b: dict, i: int) -> None:
        """Lo que una silobolsa o una cosecha tiene que saber de las otras cargas pendientes del mismo mensaje."""
        datos = b["cargas"][i]["datos"]
        pendientes = [(k, otra) for k, otra in enumerate(b["cargas"]) if k != i and otra["estado"] == "pendiente"]
        # Dos bolsas del mismo mensaje no pueden llevar el mismo nombre.
        arman = [(k, otra) for k, otra in pendientes if otra["tipo"] in ARMAN_SILOBOLSAS]
        datos["otros_nombres"] = [otra["datos"]["nombre"] for _, otra in arman
                                  if otra["datos"].get("nombre") and not otra["datos"].get("comparte")]     # esa va a la misma
        # La vacía que se descuenta puede ser de una compra del mismo mensaje: «compré 10 y puse 1 en el lote».
        datos["vacias_compradas"] = [v for _, otra in pendientes if otra["tipo"] == "compra"
                                     for v in TIPOS["compra"].silobolsas(otra["datos"])]
        datos["vacias_antes"] = [otra["datos"]["vacia"] for k, otra in arman if k < i and otra["datos"].get("vacia")]
        if b["cargas"][i]["tipo"] == "cosecha":
            TIPOS["cosecha"].sumar_las_de_antes(
                datos, [otra["datos"] for k, otra in pendientes if k < i and otra["tipo"] == "cosecha"],
                [otra["datos"] for k, otra in pendientes if k < i and otra["tipo"] in SACAN_GRANO])

    @staticmethod
    def _anular_anterior(conn, carga: dict) -> None:
        """Anula la carga que esta corrige. La labor guarda a cuál corrige, para conservar lo que no se tocó (RN-10)."""
        anterior = carga["reemplaza"]
        registro = UUID(anterior["registro_id"])
        if carga["tipo"] == anterior["tipo"] and carga["tipo"] in ("labor", "silobolsa"):
            TIPOS[carga["tipo"]].al_corregir(conn, registro, carga["datos"])
            if anterior.get("datos"):            # también en la original, para saber si la corrección cambia algo
                TIPOS[carga["tipo"]].al_corregir(conn, registro, anterior["datos"])
        elif carga["tipo"] == anterior["tipo"] and carga["tipo"] in ("cosecha", "venta"):
            TIPOS[carga["tipo"]].al_corregir(conn, registro, carga["datos"], anterior["datos"])
        TIPOS[anterior["tipo"]].anular(conn, registro, MOTIVO_CORREGIDA)

    @staticmethod
    def _comparar_con_lo_mostrado(carga: dict, revision: Revision) -> None:
        """El "Sí" vale por lo que decía la confirmación. Si entró o salió grano mientras tanto y cambian la cantidad, de dónde
        sale o cuánto queda, se muestra de nuevo (RB-07)."""
        if "mostrado" in carga and not (revision.falta or revision.cambio) and (
                carga["mostrado"] != _lo_mostrado(carga, revision)):
            revision.cambio = textos.CAMBIARON_LOS_NUMEROS

    @staticmethod
    def _sin_cambios(carga: dict, revision: Revision) -> bool:
        """Si corrige una ya hecha y la deja igual: no se anula ni se guarda nada (28/12/2026)."""
        anterior = carga.get("reemplaza")
        if not anterior or carga["tipo"] != anterior["tipo"]:
            return False
        if carga["tipo"] == "labor":
            return not revision.cambios
        return _sin_lo_calculado(carga["datos"]) == _sin_lo_calculado(anterior.get("datos") or {})

    def _ejecutar_carga(self, conn, c: Contexto, mensaje_id: UUID, i: int, carga: dict, hoy) -> UUID:
        """Ejecuta una carga confirmada. Si corrige una ya hecha, primero anula esa, en la misma transacción (RF-13)."""
        anterior = carga.get("reemplaza")
        if anterior:
            self._anular_anterior(conn, carga)
        registro = TIPOS[carga["tipo"]].ejecutar(conn, carga["datos"], hoy)
        carga["estado"], carga["registro_id"] = "ejecutada", str(registro)
        detalle = {"carga": i, "tipo": carga["tipo"], "registro_id": str(registro)}
        if anterior:
            detalle["anulada"] = anterior["registro_id"]
        self._evento(c, mensaje_id, "ejecutado", detalle, conn=conn)
        return registro

    @classmethod
    def _confirmacion(cls, carga: dict, revision: Revision) -> str:
        tipo = TIPOS[carga["tipo"]]
        texto = tipo.confirmacion(carga["datos"], revision)
        anterior = carga.get("reemplaza")
        cambios = tipo.confirmacion_cambios(carga["datos"], revision) if anterior and carga["tipo"] == "labor" else None
        if cambios:
            texto = "\n".join([textos.CORRIJO_LABOR.format(resumen=anterior["resumen"]), cambios, textos.CORRIJO])
        elif anterior:
            texto = (textos.CORRECCION_DE.format(nombre=tipo.nombre, resumen=anterior["resumen"]) + "\n"
                     + texto.removesuffix(textos.LA_CARGO)
                     + (textos.NO_CAMBIA_NADA if cls._sin_cambios(carga, revision) else textos.CORRIJO))
        elif carga.get("con_orden"):
            texto = texto.removesuffix(textos.LA_CARGO) + textos.LA_CARGO_Y_ORDEN
        elif revision.aclarar_servicio:
            texto = texto.removesuffix(textos.LA_CARGO) + textos.SI_FUE_SERVICIO + "\n" + textos.LA_CARGO
        return texto

    def _texto_grupo(self, b: dict, pendientes: list[int], revisiones: dict) -> str:
        """Todas las cargas pendientes en un mensaje, numeradas como en el mensaje original, con un renglón en blanco
        entre cada una (pedido del 17/12/2026: legible, para cargar todo junto o elegir cuál corregir). Va liso: el
        formato de WhatsApp (negritas, emoji de cada carga) lo pone el canal (micampo.bot.formato)."""
        partes = [textos.GRUPO_TITULO.format(n=len(pendientes))]
        juntas = self._varios_lotes(b, pendientes, revisiones)
        gasoil = [revisiones[i] for i in pendientes if b["cargas"][i]["tipo"] == "combustible"]
        if len(gasoil) > 1:
            TIPOS["combustible"].acumular(gasoil)
        for i in pendientes:
            if i in juntas:                      # una labor en varios lotes: un solo bloque, en lugar de la primera
                partes += [juntas[i]] if juntas[i] else []
                continue
            carga = b["cargas"][i]
            if self._sin_cambios(carga, revisiones[i]):
                partes.append(f"{i + 1}. " + textos.QUEDA_IGUAL.format(resumen=_resumen(carga)))
                continue
            texto = self._confirmacion(carga, revisiones[i])
            for cierre in (textos.LA_CARGO, textos.CORRIJO, textos.LA_CARGO_Y_ORDEN):
                texto = texto.removesuffix(cierre).rstrip("\n")
            texto = texto.removesuffix(textos.SI_FUE_SERVICIO).rstrip("\n")     # una sola vez, al final
            partes.append(f"{i + 1}. {texto}")
        if any(b["cargas"][i].get("con_orden") for i in pendientes):
            partes.append(textos.GRUPO_Y_ORDENES)
        elif any(revisiones[i].aclarar_servicio for i in pendientes):
            partes.append(textos.SI_FUE_SERVICIO)
        partes.append(textos.CONFIRMAR_GRUPO.format(n=len(pendientes)))
        return "\n\n".join(partes)

    @staticmethod
    def _varios_lotes(b: dict, pendientes: list[int], revisiones: dict) -> dict[int, str]:
        """El bloque de cada labor en varios lotes, en su primera carga; las otras van con un texto vacío. Si se corrigió
        alguna y ya no son iguales, no hay bloque: cada una va completa."""
        juntas = {}
        for i in pendientes:
            varios = b["cargas"][i]["datos"].get("varios")
            bloque = [k for k in pendientes if varios and b["cargas"][k]["datos"].get("varios") == varios]
            if len(bloque) < 2 or i != bloque[0] or any(b["cargas"][k].get("reemplaza") for k in bloque):
                continue
            texto = TIPOS[b["cargas"][i]["tipo"]].confirmacion_varios([(k + 1, b["cargas"][k]["datos"], revisiones[k])
                                                        for k in bloque])
            if texto:
                juntas.update({k: "" for k in bloque})
                juntas[i] = texto
        return juntas

    # Órdenes para el plaguero (mejoras de diciembre, punto B) ----------------------------------------------------------

    def _hay_ordenes(self, c: Contexto) -> bool:
        with self._tx(c, c.mensaje["id"]) as conn:
            return bool(listar_ordenes(conn, solo_pendientes=True))

    def _armar_ordenes(self, conn, c: Contexto, mensaje_id: UUID, b: dict, pendientes: list[int], salida: Salida) -> None:
        """Guarda las órdenes completas. Cada texto va en un mensaje solo, sin saludo ni preguntas, listo para reenviar; las
        instrucciones y el botón del PDF, en otro."""
        hoy, datos, hechas = fecha_local(self.reloj()), [], []
        antes = len(salida.textos)
        for i in pendientes:
            carga = b["cargas"][i]
            registro = self._ejecutar_carga(conn, c, mensaje_id, i, carga, hoy)
            self._unir_a_su_labor(conn, b, carga, registro)
            orden = obtener_orden(conn, registro)
            hechas.append(orden.estado == "hecha")
            salida.textos.append(texto_whatsapp(orden))
            datos.append(carga["datos"])
        varias = len(datos) > 1
        if all(hechas):
            notas = [textos.ORDENES_LISTAS_HECHAS if varias else textos.ORDEN_LISTA_HECHA.format(orden=datos[0]["orden"])]
        else:
            notas = [textos.ORDENES_LISTAS if varias else textos.ORDEN_LISTA]
        if any(d["tachadas_solas"] for d in datos) and not all(hechas):
            notas.append(textos.ORDEN_TACHADAS)
        notas += [textos.ORDEN_REEMPLAZA.format(orden=d["reemplaza_a"]) for d in datos if d["reemplaza_a"]]
        if not all(hechas):                       # no pide el Sí: lo que se eligió sin preguntar se dice acá (RB-26)
            elegidos = [i["nombre"] for d in datos for i in d["insumos"] if i.pop("por_stock", False)]   # se dice una sola vez
            notas += [textos.ORDEN_POR_STOCK.format(producto=nombre) for nombre in dict.fromkeys(elegidos)]
        notas += [textos.ORDEN_TANQUE.format(equipo=d["equipo"]) for d in datos if d["tanque_guardado"]]
        salida.textos.append("\n\n".join(notas))
        salida.saludo_en = 0 if antes else len(salida.textos) - 1
        salida.opciones = self._boton_pdf([d["numero"] for d in datos])

    @staticmethod
    def _boton_pdf(de_ordenes: list[int]) -> list[Opcion]:
        numeros, varias = [str(n) for n in de_ordenes], len(de_ordenes) > 1
        cuales = f"las órdenes {', '.join(numeros[:-1])} y {numeros[-1]}" if varias else f"la orden {numeros[0]}"
        return [Opcion(f"{CON_TEXTO}Mandame el PDF de {cuales}", "Mandamelas en PDF" if varias else "Mandamela en PDF")]

    # La orden de una aplicación (26/12/2026) ------------------------------------------------------------------------------

    def _sumar_orden(self, c: Contexto, p: dict) -> bool:
        """«Haceme la orden» mientras se confirma una aplicación: la orden se arma apenas se resuelva, con lo que quede. Con
        «sí, y haceme la orden» además se carga; con «solo la orden», no. Devuelve False si no pide eso."""
        b, texto = p["borrador"], c.mensaje["texto"]
        lugar = pide_orden(texto)
        if lugar is None or b.get("campo") == "momento" and b["espera"] == "dato":     # ahí es la respuesta
            return False
        indices = [i for i in (self._pendientes(b) if b.get("grupo") else [b["actual"]]) if _es_aplicacion(b["cargas"][i])]
        nombres = [(d.get("lote_nombre") or d.get("lote_dicho"), d.get("campo_dicho"))
                   for d in (b["cargas"][i]["datos"] for i in indices)]
        if not indices or lugar and not any(es_del_lugar(lugar, *n) for n in nombres):
            return False
        for i, nombre in zip(indices, nombres):
            if es_del_lugar(lugar, *nombre):
                b["cargas"][i]["con_orden"] = True
        todas = len(indices) == (len(self._pendientes(b)) if b.get("grupo") else 1)     # no hay otra cosa por confirmar
        if solo_la_orden(texto) and todas and not lugar:
            self._cancelar(c, p, solo_orden=True)
        elif b["espera"] == "confirmacion" and confirma_y_pide(texto):
            self._ejecutar_grupo(c, p) if b.get("grupo") else self._ejecutar(c, p)
        else:
            with self._tx(c, p["id"]) as conn:
                self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(c.mensaje["id"]), "accion": "con_orden"},
                             conn=conn)
                salida = Salida()
                self._seguir(conn, c, p["id"], b, salida,
                             prefijo=textos.ORDEN_DESPUES if b["espera"] == "dato" else None)
                self._guardar(conn, c, c.mensaje["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "con_orden"})
            self._enviar(c, salida)
        return True

    @staticmethod
    def _agregar_ordenes(conn, b: dict, mensaje_id: UUID) -> None:
        """Cuando no queda ninguna carga por resolver, suma las órdenes pedidas: con lo que se cargó o, si se quiso solo la
        orden, con lo que se dijo."""
        if any(carga["estado"] == "pendiente" and not _es_orden(carga) for carga in b["cargas"]):
            return
        referencia = datetime.fromisoformat(b["referencia"]).date()
        for i, carga in enumerate(list(b["cargas"])):
            if not carga.pop("con_orden", False):
                continue
            if carga["estado"] == "ejecutada" and _es_aplicacion(carga):
                registro = carga["registro_id"]
                b["cargas"].append({
                    "tipo": "orden", "estado": "pendiente",
                    "datos": TIPOS["orden"].de_una_labor(conn, UUID(registro), carga["datos"], referencia),
                    "labor": {"registro_id": registro, "mensaje_id": str(mensaje_id), "carga": i}})
            elif carga.pop("solo_orden", False):
                b["cargas"].append({"tipo": "orden", "estado": "pendiente", "datos": Orden.de_lo_dicho(carga["datos"], referencia)})

    def _unir_a_su_labor(self, conn, b: dict, carga: dict, orden_id: UUID) -> None:
        """La orden de una aplicación ya cargada queda hecha con esa labor. Se anota también en la carga, para que corregirla
        no la separe de su orden."""
        labor = carga.get("labor")
        if not labor:
            return
        try:
            with conn.transaction():
                poner_a_labor(conn, orden_id, UUID(labor["registro_id"]))
        except ErrorValidacion:                  # la anularon mientras se preguntaba algo: la orden queda pendiente
            return
        suyo = {"orden_id": str(orden_id), "orden": carga["datos"]["orden"]}
        propia = b["cargas"][labor["carga"]] if labor["carga"] < len(b["cargas"]) else {}
        if propia.get("registro_id") == labor["registro_id"]:
            propia["datos"].update(suyo)
            return
        conn.execute("select app.actualizar_mensaje(%s, p_borrador => ("
                     "  select jsonb_set(m.borrador, %s, (m.borrador #> %s) || %s::jsonb) from mensaje_bot m where m.id = %s))",
                     (labor["mensaje_id"], ruta := ["cargas", str(labor["carga"]), "datos"], ruta, json.dumps(suyo),
                      labor["mensaje_id"]))

    def _aplicaciones_dichas(self, conn, c: Contexto, lugar: set[str], dicho: dict) -> tuple[list[dict], list[OrdenCargada], bool]:
        """Las aplicaciones del último mensaje de la persona que tuvo alguna (de ese lugar), si fue en la última media hora
        (o en el último día, si nombra «la aplicación», como el botón); cargadas o canceladas. `dicho`: el equipo, las tachadas,
        el tanque, el caldo, las ha y los productos de esta orden, si se dijeron. Devuelve las cargas para armar sus órdenes, las órdenes que ya tenían y si hubo alguna con un
        equipo que no lleva orden."""
        filas = conn.execute(
            "select id, borrador from mensaje_bot where usuario_id = %s and id <> %s and jsonb_exists(borrador, 'cargas') "
            "and estado in ('ejecutado', 'cancelado') and actualizado_en > now() - %s order by creado_en desc limit 20",
            (c.usuario, c.mensaje["id"],
             timedelta(days=1) if "aplicacion" in textos.normalizar(c.mensaje["texto"]) else ESPERA_ELECCION)).fetchall()
        referencia = fecha_local(c.mensaje["enviado_en"])
        campos = {str(l.id): campo.nombre for campo in listar_campos(conn) for l in campo.lotes} if lugar else {}
        mezcla = {clave: dicho[clave] for clave in ("tachadas", "tanque", "caldo") if dicho.get(clave)}
        for mensaje_id, b in filas:
            nuevas, viejas, otro_equipo = [], [], False
            for i, carga in enumerate(b["cargas"]):
                d = carga["datos"]
                if carga["tipo"] != "labor" or d.get("tipo") != "pulverizacion" or not d.get("insumos") or not es_del_lugar(
                        lugar, d.get("lote_nombre") or d.get("lote_dicho"),
                        f"{d.get('campo_dicho') or ''} {campos.get(d.get('lote_id')) or ''}") or not es_la_misma(dicho, d):
                    continue
                if dicho.get("equipo") and dicho["equipo"] != (d.get("equipo") or "mosquito"):
                    continue
                if dicho.get("insumos") and d.get("de_orden"):   # la que hizo una orden: si repite los productos, es otra
                    continue
                d = {**d, **mezcla}
                if carga["estado"] == "ejecutada":
                    vigente = conn.execute("select orden_id from labor where id = %s and anulada_en is null",
                                           (carga["registro_id"],)).fetchone()
                    if vigente is None:
                        continue
                    if vigente[0]:
                        viejas.append(obtener_orden(conn, vigente[0]))
                    elif not Orden.sirve(d):
                        otro_equipo = True
                    else:
                        nuevas.append({"tipo": "orden", "estado": "pendiente",
                                       "datos": TIPOS["orden"].de_una_labor(conn, UUID(carga["registro_id"]), d, referencia),
                                       "labor": {"registro_id": carga["registro_id"], "mensaje_id": str(mensaje_id), "carga": i}})
                elif carga["estado"] == "cancelada" and not d.get("de_orden"):
                    nuevas.append({"tipo": "orden", "estado": "pendiente", "datos": Orden.de_lo_dicho(d, referencia)})
            if nuevas or viejas or otro_equipo:
                return nuevas, viejas, otro_equipo
        return [], [], False

    def _orden_de_lo_cargado(self, c: Contexto, lugar: set[str] | None, dicho: dict | None = None) -> bool:
        """«Haceme la orden» después de cargar una aplicación: con esos datos, sin repetirlos. Si ya tenía una, manda esa.
        Devuelve False si no pide eso o no hay de qué: el mensaje sigue su camino."""
        if lugar is None:
            return False
        m = c.mensaje
        with self._tx(c, m["id"]) as conn:
            nuevas, viejas, otro_equipo = self._aplicaciones_dichas(conn, c, lugar, dicho or {})
        if nuevas:
            self._evento(c, m["id"], "borrador", {"intencion": "orden_de_aplicacion", "cargas": len(nuevas)})
            self._abrir(c, nuevas)
        elif viejas:
            nota = "\n".join(textos.ORDEN_QUE_YA_TENIA.format(orden=o.nombre) for o in viejas)
            self._cerrar(c, "consulta_respondida",
                         Salida([*map(texto_whatsapp, viejas), nota], self._boton_pdf([o.numero for o in viejas]),
                                saludo_en=len(viejas)))
        elif otro_equipo:
            self._cerrar(c, "rechazado", Salida([textos.ORDEN_OTRO_EQUIPO]), error="la aplicación no lleva orden")
        else:
            return False
        return True

    def _ordenes_de_lo_dicho(self, c: Contexto, cargas: list[dict], referencia) -> bool:
        """Una orden pedida sin decir los productos, o con los mismos, es la de la aplicación del mismo mensaje («fumigamos
        Aranda con… y haceme la orden») o la de la recién hablada. Devuelve True si ya se contestó."""
        aplicaciones = [carga for carga in cargas if _es_aplicacion(carga)]
        for orden in [carga for carga in cargas if _es_orden(carga) and not carga["datos"]["todo_el_campo"]]:
            d = orden["datos"]
            lugar = {p for p in textos.normalizar(f"{d.get('lote_dicho') or ''} {d.get('campo_dicho') or ''}").split()
                     if p not in ("lote", "campo", "el", "la", "los", "las", "de", "del")}
            suyas = [a for a in aplicaciones if es_del_lugar(lugar, a["datos"].get("lote_dicho"), a["datos"].get("campo_dicho"))
                     and es_la_misma(d, a["datos"])]
            for a in suyas:
                a["datos"].update({clave: d.get(clave) for clave in ("tachadas", "tanque", "caldo")})
                if a["datos"].get("momento"):    # «vamos a fumigar… armame la orden»: ya dijo cuál de las dos
                    a["datos"]["momento"] = "orden"
                else:
                    a["con_orden"] = True
            if suyas:
                cargas.remove(orden)
            elif len(cargas) == 1 and not {"nueva", "otra"} & set(textos.normalizar(c.mensaje["texto"]).split()):
                return self._orden_de_lo_cargado(c, lugar, d)
        return False

    def _ofrecer_orden(self, conn, c: Contexto, b: dict, cargadas: list[dict], salida: Salida) -> None:
        """Después de cargar una aplicación, un botón para armar su orden. No pregunta nada: si no se toca, no pasa nada."""
        suyas = [carga["datos"] for carga in cargadas if _es_aplicacion(carga) and carga["datos"]["insumos"]]
        if not suyas or self._pendientes(b) or self._en_cola(conn, c):
            return
        if any(_es_orden(carga) for carga in b["cargas"]):       # ya la pidió: salió recién
            return
        boton = (Opcion(CON_TEXTO + textos.PEDIR_ORDEN.format(lote=textos.citar(suyas[0]["lote_nombre"], 80)), "Armar la orden")
                 if len(suyas) == 1 else Opcion(CON_TEXTO + textos.PEDIR_ORDENES, "Armar las órdenes"))
        salida.opciones = [*(salida.opciones or []), boton]

    def _hecho(self, c: Contexto) -> None:
        """«Hecho»: la labor de la orden pendiente, para confirmar. No carga nada sin el Sí (D1)."""
        m = c.mensaje
        self._evento(c, m["id"], "borrador", {"intencion": "orden_hecha"})
        if not self._hay_ordenes(c):
            self._cerrar(c, "rechazado", Salida([textos.SIN_ORDENES]), error="no hay órdenes pendientes")
            return
        datos = TIPOS["labor"].de_una_orden(m["texto"], {}, fecha_local(m["enviado_en"]))
        self._abrir(c, [{"tipo": "labor", "datos": datos, "estado": "pendiente"}])

    def _mandar_pdf(self, c: Contexto, p: dict | None = None) -> bool:
        """«Mandamela en PDF»: el archivo solo, para reenviar. `p`: la carga que espera respuesta, que sigue igual. Devuelve
        False si el mensaje no pide eso."""
        m = c.mensaje
        lugar = pide_pdf(m["texto"])
        if lugar is None:
            return False
        numeros = numeros_de_orden(m["texto"])
        with self._tx(c, m["id"]) as conn:
            todas = listar_ordenes(conn)
            if lugar:                            # «…de Las 80»: la última de ese lote, primero las pendientes
                elegidas = [o for o in todas if lugar <= set(textos.normalizar(f"{o.lote} {o.campo}").split())][:1]
                if not elegidas:
                    return False
            elif numeros:
                elegidas = [o for o in reversed(todas) if o.numero in numeros]
            else:
                elegidas = self._ultimas_ordenes(conn, c, todas)
            pendientes = [o for o in todas if o.estado == "pendiente"]
            elegidas = elegidas or (pendientes if len(pendientes) == 1 and not numeros else [])
            if elegidas:
                self._mostrar_escribiendo(c)     # armar y subir el archivo lleva unos segundos
            salida = Salida(archivos=[(nombre_archivo(o), generar_pdf(o)) for o in elegidas])
            if not elegidas:
                salida.textos.append(textos.NO_ENCONTRE_ORDEN.format(n=numeros[0]) if numeros
                                     else textos.QUE_PDF if pendientes else textos.SIN_ORDENES)
            self._guardar(conn, c, m["id"], "consulta_respondida", {"pdf": [o.nombre for o in elegidas]})
        if p is not None and "cargas" in p["borrador"]:
            salida.textos.append(f"{textos.SIGO_ESPERANDO} {p['borrador'].get('pregunta') or ''}".strip())
            salida.opciones = self._opciones(p["borrador"])
        self._enviar(c, salida)
        return True

    @staticmethod
    def _ultimas_ordenes(conn, c: Contexto, todas: list[OrdenCargada]) -> list[OrdenCargada]:
        """Las que el bot le armó a la persona en su último mensaje con órdenes, si fue en el último día."""
        ids = {f[0] for f in conn.execute(
            "select e.detalle ->> 'registro_id' from evento_bot e where e.paso = 'ejecutado' and e.detalle ->> 'tipo' = 'orden' "
            "and e.mensaje_id = (select x.mensaje_id from evento_bot x join mensaje_bot m on m.id = x.mensaje_id "
            "  where m.usuario_id = %s and x.paso = 'ejecutado' and x.detalle ->> 'tipo' = 'orden' "
            "  and x.creado_en > now() - interval '1 day' order by x.creado_en desc limit 1)", (c.usuario,)).fetchall()}
        return [o for o in reversed(todas) if str(o.id) in ids]

    # Aviso de compra (D6) ------------------------------------------------------------------------------------------

    def _ofrecer_compra(self, conn, c: Contexto, b: dict, labores: list[UUID], salida: Salida) -> dict:
        """Si un producto pasó a negativo con esas labores, pregunta si se carga la compra. Lo que se anota en el mensaje
        del Sí. No se pregunta si queda algo por responder ni si hay mensajes en cola."""
        if not labores or salida.opciones or self._pendientes(b) or self._en_cola(conn, c):
            return {}
        negativos = pasaron_a_negativo(conn, labores)
        if not negativos:
            return {}

        def cuanto(n) -> str:
            return f"{fmt_numero(n.stock)} {UNIDAD_TEXTO.get(n.unidad, n.unidad)}".replace("-", "−")
        texto = (textos.QUEDO_NEGATIVO.format(producto=negativos[0].nombre, stock=cuanto(negativos[0])) if len(negativos) == 1
                 else textos.QUEDARON_NEGATIVOS.format(lista="\n".join(f"- {n.nombre}: {cuanto(n)}" for n in negativos)))
        productos = ", ".join(n.nombre for n in negativos)
        salida.textos.append(texto)
        salida.opciones = [Opcion(CON_TEXTO + textos.citar(textos.SI_CARGAR_COMPRA.format(productos=productos), 200), "Sí, cargar"),
                           Opcion(CON_TEXTO + textos.DESPUES_COMPRA, "Después")]
        self._evento(c, c.mensaje["id"], "pregunta", {"texto": texto, "opciones": ["si", "despues"]}, conn=conn)
        return {"comprar": {"productos": [{"id": str(n.producto_id), "nombre": n.nombre, "unidad": n.unidad} for n in negativos],
                            "preguntado_en": self.reloj().isoformat()}}

    def _respuesta_a_la_compra(self, c: Contexto) -> bool:
        """La respuesta al aviso de compra, si fue en el mensaje anterior: el Sí abre la compra de siempre con el producto
        puesto. Devuelve False si no la contesta: el mensaje sigue su camino."""
        m = c.mensaje
        oferta = (self._anterior(c).get("borrador") or {}).get("comprar")
        if oferta and self.reloj() - datetime.fromisoformat(oferta["preguntado_en"]) > ESPERA_ELECCION:
            oferta = None
        respuesta = textos.respuesta_a_la_compra(m["texto"])
        if (oferta and respuesta == "despues") or textos.normalizar(m["texto"]) == textos.normalizar(textos.DESPUES_COMPRA):
            self._cerrar(c, "consulta_respondida", Salida([textos.COMPRA_DESPUES]))
            return True
        if not oferta or respuesta != "si":
            return False
        self._evento(c, m["id"], "borrador", {"intencion": "comprar", "productos": oferta["productos"]})
        datos = TIPOS["compra"].de_productos(oferta["productos"], fecha_local(m["enviado_en"]))
        self._abrir(c, [{"tipo": "compra", "datos": datos, "estado": "pendiente"}])
        return True

    # Varias cargas juntas (decisión del 17/12/2026) -----------------------------------------------------------------

    def _responder_grupo(self, c: Contexto, p: dict, accion: str | None) -> None:
        """La respuesta a la confirmación de varias cargas juntas. Las reglas fijas primero (Sí, Cancelar, «la 2 no»,
        «la 2 fue ayer»); si no alcanzan, el modelo dice a cuál se refiere y qué quiere, y el sistema lo revisa."""
        m, b = c.mensaje, p["borrador"]
        pendientes = self._pendientes(b)
        if accion == "si":
            self._ejecutar_grupo(c, p)
            return
        if accion == "cancelar":
            self._cancelar(c, p)
            return
        if accion == "corregir":
            b["espera"] = "correccion"
            self._responder(c, p, b, "corregir", Salida([textos.PEDIR_CORRECCION_GRUPO]))
            return
        if accion == "no":
            self._responder(c, p, b, "no", Salida([textos.CORREGIR_O_CANCELAR_GRUPO], OPCIONES_NO))
            return
        inicio = time.monotonic()
        texto = m["texto"]
        k, quitar, resto = self._referencia(texto, len(b["cargas"]))
        if k is not None and k in pendientes:
            if quitar or textos.normalizar(resto) in _SACAR:
                self._quitar(c, p, [k], inicio)
            elif not resto.strip():
                b["elegida"] = k
                carga = b["cargas"][k]
                pregunta = textos.QUE_CAMBIA.format(k=k + 1, resumen=_resumen(carga))
                b["espera"] = "correccion"
                self._responder(c, p, b, "elegir", Salida([pregunta]))
            else:
                self._corregir_grupo(c, p, [k], resto, inicio)
            return
        if b.get("elegida") in pendientes:
            self._corregir_grupo(c, p, [b["elegida"]], texto, inicio)
            return
        lista = [f"{_resumen(carga)}" + ("" if carga["estado"] == "pendiente" else " (ya no va)")
                 for carga in b["cargas"]]
        eleccion, uso = self.modelo.elegir_cargas(texto, lista, "pendientes", contexto=self._contexto(c))
        c.uso = c.uso.sumar(uso)
        elegidas = [n - 1 for n in eleccion.get("cargas") or []
                    if isinstance(n, int) and not isinstance(n, bool) and n - 1 in pendientes]
        que = eleccion.get("accion")
        if que == "corregir" and not elegidas:
            varios = {b["cargas"][i]["datos"].get("varios") for i in pendientes}
            if len(varios) == 1 and None not in varios:       # una labor en varios lotes: «fue ayer» vale para todos
                self._corregir_grupo(c, p, pendientes, texto, inicio, sin_decir_cual=True)
                return
        if que == "confirmar" and textos.afirma(texto):
            self._ejecutar_grupo(c, p)
        elif que == "quitar" and elegidas:
            self._quitar(c, p, elegidas, inicio)
        elif que == "corregir" and elegidas:
            self._corregir_grupo(c, p, elegidas, texto, inicio)
        elif que == "otra_cosa" and self._otra_cosa(c, p, inicio):
            return
        else:
            self._sin_avance(c, p, que or "no_se_entiende", eleccion, inicio)

    @staticmethod
    def _referencia(texto: str, n: int) -> tuple[int | None, bool, str]:
        """«la 2 fue ayer» -> (1, False, "fue ayer"); «sacá la 3» -> (2, True, ""). El resto sale del texto original,
        con sus comas y puntos («la 1 fueron 2,5 litros»)."""
        m = _REFERENCIA.match(textos.normalizar(texto))
        if not m:
            return None, False, ""
        numero = m.group(2)
        k = int(numero) if numero.isdigit() else _ORDINALES[numero]
        if not 1 <= k <= n:
            return None, False, ""
        sin_verbo = re.sub(r"^\W*(?:cancel[aá](?:la)?|sac[aá](?:la)?|quit[aá](?:la)?|borr[aá](?:la)?|elimin[aá])\s+", "",
                           texto, flags=re.IGNORECASE)
        resto = _PREFIJO_ORIGINAL.sub("", sin_verbo, count=1).strip()
        return k - 1, bool(m.group("quitar")), resto

    def _quitar(self, c: Contexto, p: dict, indices: list[int], inicio: float) -> None:
        """Saca del grupo las cargas que la persona no quiere; las demás siguen (HU-21)."""
        m, b = c.mensaje, p["borrador"]
        for i in indices:
            b["cargas"][i]["estado"] = "cancelada"
        for i in indices:                        # la que sigue pasa a ser la que reemplaza a la cosecha que se corrige
            siguen = self._las_de_la_correccion(b, i)
            siguen.remove(i)
            if siguen and b["cargas"][i].get("reemplaza"):
                b["cargas"][siguen[0]]["reemplaza"] = b["cargas"][i].pop("reemplaza")
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "quitar", "cargas": indices}, inicio, conn=conn)
            salida = Salida([textos.QUITADA.format(k=", ".join(str(i + 1) for i in indices))])
            if self._pendientes(b):
                self._seguir(conn, c, p["id"], b, salida)
            else:
                salida.textos[-1] = textos.NINGUNA_CARGADA
                self._siguiente(conn, c, p, b, salida)
            self._guardar(conn, c, m["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "quitar"})
        self._enviar(c, salida)

    def _corregir_grupo(self, c: Contexto, p: dict, indices: list[int], texto: str, inicio: float,
                        sin_decir_cual: bool = False) -> None:
        """Corrige una o más cargas del grupo con lo que dijo la persona y vuelve a mostrar todas. `sin_decir_cual`: es
        una labor en varios lotes y se corrigen todos, salvo que el cambio sea propio de un lote (sus ha): ahí se
        pregunta cuál."""
        m, b = c.mensaje, p["borrador"]
        referencia = datetime.fromisoformat(b["referencia"]).date()
        cambios, leidos, totales = [], {}, None
        repartos = {b["cargas"][i].get("reparto") for i in indices}
        for i in indices:
            carga = b["cargas"][i]
            tipo = TIPOS[carga["tipo"]]
            varios = carga["datos"].get("varios")
            # Los lotes de una misma labor: lo que vale para todos se lee una vez.
            extraido = totales[i] if totales else leidos.get(varios)
            if extraido is None:
                extraido, uso = self.modelo.extraer(carga["tipo"], texto, carga["datos"], contexto=self._contexto(c))
                c.uso = c.uso.sumar(uso)
                if varios and not tipo.de_un_lote(extraido):
                    leidos[varios] = extraido
                elif len(indices) > 1 and len(repartos) == 1 and None not in repartos and extraido.get("cantidad") is not None:
                    suyas = [k for k in self._pendientes(b) if b["cargas"][k].get("reparto") in repartos]    # «eran 200 en total»
                    nuevas = tipo.repartir_total([b["cargas"][k]["datos"] for k in suyas], extraido) if suyas == sorted(indices) else None
                    if nuevas is None:
                        b["espera"] = "correccion"
                        self._responder(c, p, b, "corregir", Salida([textos.PEDIR_CORRECCION_GRUPO]))
                        return
                    totales = dict(zip(suyas, nuevas))
                    extraido = totales[i]
                elif sin_decir_cual:
                    b["espera"] = "correccion"
                    self._responder(c, p, b, "corregir", Salida([textos.PEDIR_CORRECCION_GRUPO]))
                    return
            nuevos, hechos = tipo.corregir(carga["datos"], extraido, referencia, texto=texto)
            if hechos:
                carga["datos"] = nuevos
                carga.pop("dudas", None)         # la está corrigiendo: ya leyó el aviso
                cambios += [{**cambio, "carga": i} for cambio in hechos]
        if not cambios:
            self._sin_avance(c, p, "responde", None, inicio)
            return
        b["intentos"] = 0
        correcciones = (p["correcciones"] or []) + [
            {**cambio, "texto": m["texto"], "mensaje_id": str(m["id"]), "tipo": b["cargas"][cambio["carga"]]["tipo"]}
            for cambio in cambios]
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "correccion", "cambios": cambios}, inicio, conn=conn)
            salida = Salida()
            self._seguir_corregido(conn, c, p, b, salida, correcciones)
            self._guardar(conn, c, m["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": "correccion"})
        self._enviar(c, salida)

    def _ejecutar_grupo(self, c: Contexto, p: dict) -> None:
        """El "Sí" a varias cargas: se cargan todas en una sola transacción; si una dejó de valer, no se carga ninguna
        y se pregunta lo que le falta (RB-09, RNF-01)."""
        m, b = c.mensaje, p["borrador"]
        hoy = fecha_local(self.reloj())
        salida = Salida()
        respuesta = {"respuesta_a": str(p["id"]), "accion": "si"}
        with self._tx(c, p["id"]) as conn:
            self._tomar_turno(conn)
            estado = conn.execute("select estado from mensaje_bot where id = %s", (p["id"],)).fetchone()[0]
            pendientes = self._pendientes(b)
            if estado != "esperando_confirmacion" or not pendientes:
                self._guardar(conn, c, m["id"], "rechazado", {"respuesta_a": str(p["id"]), "accion": "si"},
                              error="la carga ya no estaba pendiente")
                salida.textos.append(textos.NADA_PENDIENTE)
            else:
                self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(m["id"]), "accion": "si",
                                                               "cargas": pendientes}, conn=conn)
                # En el mismo orden que al preguntar. Si a una le falta algo, las que siguen no se pueden revisar todavía.
                por_indice = {}
                for i in self._en_orden(b, pendientes):
                    por_indice[i] = self._revisar(conn, b, i, hoy)
                    if por_indice[i].falta:
                        break
                self._mirar_la_correccion(conn, b, por_indice, hoy)
                for i, revision in por_indice.items():
                    self._comparar_con_lo_mostrado(b["cargas"][i], revision)
                revisiones = [por_indice[i] for i in pendientes if i in por_indice]
                if any(r.falta or r.cambio for r in revisiones):
                    salida.textos += dict.fromkeys(r.cambio for r in revisiones if r.cambio)
                    self._seguir(conn, c, p["id"], b, salida)          # algo dejó de valer (raro)
                else:
                    lineas, labores = {}, []
                    for i, r in zip(pendientes, revisiones):
                        if self._sin_cambios(b["cargas"][i], r):      # la corrección agregó un lote y este quedó igual
                            b["cargas"][i]["estado"] = "cancelada"
                            lineas[i] = "- " + textos.QUEDA_IGUAL.format(resumen=_resumen(b["cargas"][i]))
                    hechas = [i for i in pendientes if i not in lineas]
                    # Primero las compras: una silobolsa puede descontar una vacía que se compra en el mismo mensaje.
                    for i in sorted(hechas, key=lambda i: b["cargas"][i]["tipo"] != "compra"):
                        carga = b["cargas"][i]
                        self._evento(c, p["id"], "confirmado", {"carga": i}, conn=conn)
                        registro = self._ejecutar_carga(conn, c, p["id"], i, carga, hoy)
                        labores += [registro] if carga["tipo"] == "labor" else []
                        lineas[i] = f"- {_resumen(carga)}.{_quedo_hecha(carga)}{_aviso_de_uso(conn, carga, registro)}"
                    salida.textos.append("\n".join([textos.CARGADAS_GRUPO.format(n=len(hechas)) if len(hechas) > 1 else "Listo:"]
                                                   + [lineas[i] for i in pendientes]))
                    self._siguiente(conn, c, p, b, salida)
                    respuesta |= self._ofrecer_compra(conn, c, b, labores, salida)
                    self._ofrecer_orden(conn, c, b, [b["cargas"][i] for i in hechas], salida)
                self._guardar(conn, c, m["id"], "ejecutado", respuesta)
        self._enviar(c, salida)

    # Corregir o anular una carga ya hecha (decisión del 17/12/2026, amplía RB-10) -------------------------------------

    def _modificar(self, c: Contexto, inicio: float) -> None:
        """«me equivoqué, fue con dron», «borrá la otra»: el modelo elige cuál de las cargas de los últimos días y qué
        quiere hacer. Si pueden ser varias, se pregunta con esas; si no se sabe, con las labores que nombra o
        las últimas. La misma lista no se muestra dos veces seguidas: si no sirvió, se dice cómo nombrar la carga (logs del
        27/12/2026)."""
        m = c.mensaje
        with self._tx(c, m["id"]) as conn:
            recientes = deshacer.recientes(conn, c.usuario, {t: tipo.tabla for t, tipo in TIPOS.items()},
                                           DIAS_MODIFICAR, CARGAS_A_BUSCAR)
            # Además, las labores que nombra, aunque sean más viejas, de otra persona o del panel (28/12/2026).
            labor, vistas = TIPOS["labor"], {r.registro_id for r in recientes}
            nombradas = labor.nombradas(conn, m["texto"], fecha_local(self.reloj()))
            otras = [{"tipo": "labor", "registro_id": str(l.id), "mensaje_id": None, "datos": labor.de_una_cargada(l)}
                     for l in nombradas if l.id not in vistas]
        if not recientes and not otras:
            self._evento(c, m["id"], "borrador", {"intencion": "modificar", "recientes": 0}, inicio)
            self._cerrar(c, "rechazado", Salida([textos.NADA_PARA_MODIFICAR.format(dias=DIAS_MODIFICAR)]),
                         error="no hay cargas recientes para modificar")
            return
        opciones = [{"tipo": r.tipo, "registro_id": str(r.registro_id), "mensaje_id": str(r.mensaje_id),
                     "datos": r.datos} for r in recientes] + otras
        eleccion, uso = self.modelo.elegir_cargas(m["texto"], [_resumen(d) for d in opciones], "cargadas",
                                                  contexto=self._contexto(c))
        c.uso = c.uso.sumar(uso)
        accion = eleccion.get("accion") if eleccion.get("accion") in ("corregir", "anular") else None
        numeros = [n for n in eleccion.get("cargas") or []
                   if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(opciones)]
        self._evento(c, m["id"], "borrador", {"intencion": "modificar", "eleccion": eleccion,
                                              "recientes": len(opciones)}, inicio)
        if accion and len(numeros) == 1:
            self._modificar_carga(c, accion, opciones[numeros[0] - 1], m["texto"])
            return
        ids = {str(l.id) for l in nombradas}
        if numeros:
            opciones = [opciones[n - 1] for n in dict.fromkeys(numeros)]
        elif ids and labor.solo_labores(m["texto"]):
            opciones = [o for o in opciones if o["registro_id"] in ids]
        else:                                    # puede ser otra carga: las últimas, con lugar para las labores viejas
            viejas = otras[:max(CARGAS_A_MOSTRAR // 2, CARGAS_A_MOSTRAR - len(recientes))]
            opciones = opciones[:len(recientes)][:CARGAS_A_MOSTRAR - len(viejas)] + viejas
        opciones = opciones[:CARGAS_A_MOSTRAR]
        if c.lista_previa == [d["registro_id"] for d in opciones]:
            self._cerrar(c, "rechazado", Salida([textos.NO_ENCUENTRO_LA_CARGA.format(dias=DIAS_MODIFICAR)]),
                         error="no se encontró la carga para modificar")
            return
        que = {"anular": "anular", "corregir": "corregir"}.get(accion, "cambiar")
        cual = (textos.CUAL_LABOR if all(o["registro_id"] in ids for o in opciones)
                else textos.CUAL_CARGA if any(o["mensaje_id"] is None for o in opciones) else textos.CUAL_MODIFICAR)
        pregunta = "\n".join([cual.format(que=que)]
                             + [f"{k}. {_resumen(d)}" for k, d in enumerate(opciones, 1)] + [textos.RESPONDE_NUMERO])
        b = {"modificar": {"accion": accion, "texto": m["texto"], "opciones": opciones}, "espera": "dato",
             "pregunta": pregunta}
        with self._tx(c, m["id"]) as conn:
            self._marcar_pregunta(conn, b, pregunta)
            self._evento(c, m["id"], "pregunta", {"texto": pregunta, "opciones": []}, conn=conn)
            self._guardar(conn, c, m["id"], "esperando_confirmacion", b)
        self._enviar(c, Salida([pregunta]))

    def _responder_modificar(self, c: Contexto, p: dict) -> None:
        """La respuesta a «¿cuál querés cambiar?». Si no elige ninguna, se deja eso y el mensaje sigue como nuevo."""
        m, b = c.mensaje, p["borrador"]
        mod = b["modificar"]
        opciones = mod["opciones"]
        k = elegido(m["texto"], len(opciones))
        if k is None and len(textos.normalizar(m["texto"]).split()) <= PALABRAS_ELEGIR:
            k = elegido_por_nombre(m["texto"], [_resumen(d) for d in opciones])
        with self._tx(c, p["id"]) as conn:
            self._evento(c, p["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "elegir", "opcion": None if k is None else k + 1},
                         conn=conn)
            self._guardar(conn, c, p["id"], "ejecutado" if k is not None else "cancelado", b)
        if k is None and textos.interpretar_respuesta(m["texto"]) in ("cancelar", "no"):
            self._cerrar(c, "cancelado", Salida([textos.NADA_CAMBIADO]))
            return
        if k is None:
            c.lista_previa = [d["registro_id"] for d in opciones]
            self._mensaje_nuevo(c)
            return
        accion = mod["accion"] or ("anular" if re.search(r"borr|anul|elimin|sac[aá]|dos veces|repetid",
                                                         textos.normalizar(mod["texto"])) else "corregir")
        self._modificar_carga(c, accion, opciones[k], mod["texto"])

    def _modificar_carga(self, c: Contexto, accion: str, d: dict, texto: str) -> None:
        """Anular: se confirma como "deshacer". Corregir: un borrador nuevo con la carga corregida, que anula la
        anterior al confirmarse; si no se entiende qué cambia, se muestra igual y se pide la corrección."""
        m = c.mensaje
        if accion == "anular":
            with self._tx(c, m["id"]) as conn:
                problema = self._probar_anulacion(conn, d)
                if problema:
                    self._guardar(conn, c, m["id"], "rechazado", error=f"no se puede anular: {problema}")
                    salida = Salida([textos.NO_SE_PUEDE_DESHACER.format(resumen=_resumen(d), motivo=problema)
                                     .replace("tu última carga", "esa carga")])
                else:
                    b = {"deshacer": d, "espera": "confirmacion"}
                    texto_pregunta = textos.CONFIRMAR_ANULAR.format(resumen=_resumen(d))
                    self._marcar_pregunta(conn, b, texto_pregunta)
                    self._evento(c, m["id"], "pregunta", {"texto": texto_pregunta, "opciones": ["si", "cancelar"]},
                                 conn=conn)
                    self._guardar(conn, c, m["id"], "esperando_confirmacion", b)
                    salida = Salida([texto_pregunta], OPCIONES_DESHACER)
            self._enviar(c, salida)
            return
        tipo = TIPOS[d["tipo"]]
        if d["tipo"] == "labor":
            d = {**d, "datos": tipo.para_corregir(d["datos"])}
        elif d["tipo"] in SACAN_GRANO:
            d = {**d, "datos": tipo.ya_cargada(d["datos"])}
        referencia = fecha_local(m["enviado_en"])
        inicio = time.monotonic()
        extraido, uso = self.modelo.extraer(d["tipo"], texto, d["datos"], contexto=self._contexto(c))
        c.uso = c.uso.sumar(uso)
        nuevos, cambios = tipo.corregir(d["datos"], extraido, referencia, texto=texto)
        if _es_orden(d) and not cambios:         # sin el Sí de por medio, no se rehace por las dudas
            self._cerrar(c, "rechazado", Salida([textos.ORDEN_QUE_CAMBIA]), error="no se entendió qué corregir")
            return
        carga = {"tipo": d["tipo"], "datos": nuevos, "estado": "pendiente",
                 "reemplaza": {"tipo": d["tipo"], "registro_id": d["registro_id"], "resumen": tipo.resumen(d["datos"]),
                               **({} if d["tipo"] == "labor" else {"datos": d["datos"]})}}
        borrador = {"referencia": referencia.isoformat(), "cargas": [carga], "actual": 0, "omitidas": []}
        correcciones = [{**cambio, "texto": texto, "mensaje_id": str(m["id"]), "tipo": d["tipo"],
                         "reemplaza": d["registro_id"]} for cambio in cambios]
        with self._tx(c, m["id"]) as conn:
            self._evento(c, m["id"], "respuesta_usuario",
                         {"mensaje_id": str(m["id"]), "accion": "correccion", "reemplaza": d["registro_id"],
                          "extraido": extraido, "cambios": cambios}, inicio, conn=conn)
            salida = Salida()
            self._seguir(conn, c, m["id"], borrador, salida, correcciones=correcciones or None,
                         prefijo=None if cambios else textos.NO_ENTENDI_DATO.format(dicho=textos.citar(texto)))
        self._enviar(c, salida)

    def _responder(self, c: Contexto, p: dict, b: dict, accion: str, salida: Salida) -> None:
        """Respuesta que no cambia los datos (Corregir, "no"): la pregunta se renueva y vuelve a contar el plazo."""
        with self._tx(c, p["id"]) as conn:
            if "cargas" in b:
                self._marcar_pregunta(conn, b, salida.textos[-1])
            else:
                self._marcar_hora(conn, b)
            self._evento(c, p["id"], "respuesta_usuario", {"mensaje_id": str(c.mensaje["id"]), "accion": accion}, conn=conn)
            self._evento(c, p["id"], "pregunta", {"texto": salida.textos[-1]}, conn=conn)
            self._guardar(conn, c, p["id"], "esperando_confirmacion", b)
            self._guardar(conn, c, c.mensaje["id"], "ejecutado", {"respuesta_a": str(p["id"]), "accion": accion})
        self._enviar(c, salida)

    # Base y canal ------------------------------------------------------------------------------------------------

    def _mostrar_escribiendo(self, c: Contexto) -> None:
        """Muestra "escribiendo…" en el chat, en paralelo, para no sumarle demora a la respuesta."""
        if c.aviso is None:
            c.aviso = Tarea("escribiendo", self.canal.mostrar_escribiendo, c.mensaje["id_canal"])

    def _esperar_aviso(self, c: Contexto) -> None:
        """La respuesta borra "escribiendo…": si el pedido llegara después, quedaría sin que venga nada. Si falló, el
        error queda en la línea de tiempo y el mensaje sigue."""
        aviso, c.aviso = c.aviso, None
        if aviso is None:
            return
        try:
            aviso.resultado()
        except Exception as e:  # noqa: BLE001
            log.warning("no se pudo mostrar «escribiendo…» en el mensaje %s: %s", c.mensaje["id"], type(e).__name__)
            errores.registrar_en_mensaje(self.pool, c.mensaje, "whatsapp", e)

    def _transcribir(self, c: Contexto) -> bool:
        """RB-04: baja el audio, lo guarda (RB-03) y lo transcribe con los nombres del establecimiento como palabras
        clave. La transcripción queda en el mensaje y el mensaje sigue como un texto. Un audio que vuelve a la cola
        (en espera) usa la transcripción guardada: no se paga dos veces. Devuelve False si no hay nada que procesar.
        El audio se guarda en paralelo: la persona no espera por eso."""
        m = c.mensaje
        if m.get("transcripcion"):
            m["texto"] = m["transcripcion"]
            self._guardar_en_paralelo(c)        # solo si no llegó a guardarse (el servicio se cayó en el medio)
            return True
        try:
            datos, tipo = self.canal.descargar_media(m["media_id"])
        except AudioMuyGrande:
            self._cerrar(c, "rechazado", Salida([textos.AUDIO_LARGO]),
                         error=f"audio de más de {TAMANO_MAXIMO_AUDIO // (1024 * 1024)} MB")
            return False
        except Exception as e:  # noqa: BLE001 - llega al worker como falla de la descarga (micampo.bot.errores)
            raise FallaServicio("descarga_audio", e) from e
        self._guardar_en_paralelo(c, datos, tipo)
        segundos = duracion_audio(datos, tipo)
        if segundos is not None and segundos > DURACION_MAXIMA_AUDIO:
            self._cerrar(c, "rechazado", Salida([textos.AUDIO_LARGO]),
                         error=f"audio de {segundos:.0f} s: pasa los {DURACION_MAXIMA_AUDIO} s")
            return False
        with self._tx(c, m["id"]) as conn:
            claves = self._palabras_clave(conn)
        inicio = time.monotonic()
        try:
            texto, uso = self.transcriptor.transcribir(datos, tipo, claves)
        except Exception as e:  # noqa: BLE001
            raise FallaServicio("transcripcion", e) from e
        c.uso = c.uso.sumar(uso)            # el costo de la transcripción va en el del mensaje (RNF-12)
        with self._tx(c, m["id"]) as conn:
            self._evento(c, m["id"], "transcripto",
                         {"texto": texto, "proveedor": uso.proveedor, "version": self.transcriptor.version,
                          "costo_usd": str(uso.costo_usd), "palabras_clave": len(claves)}, inicio, conn=conn)
            if texto:
                conn.execute("select app.actualizar_mensaje(%s, p_transcripcion => %s)", (m["id"], texto))
        if not texto:
            self._cerrar(c, "rechazado", Salida([textos.AUDIO_SIN_TEXTO]), error="audio sin palabras")
            return False
        m["transcripcion"] = m["texto"] = texto
        return True

    @staticmethod
    def _palabras_clave(conn) -> list[str]:
        """Los nombres que más se equivocan al transcribir, en orden de prioridad (el servicio acepta hasta 100 y
        corta el resto): campos y lotes en uso, productos activos del establecimiento, nombres del catálogo y las
        marcas del catálogo (sus alias que empiezan con mayúscula: «Roundup Control Max», «Karate»; los que van en
        minúscula son abreviaturas, «glifo 66», «cleto»). Del catálogo, solo lo que el establecimiento todavía no
        tiene como propio. Así «cipermetrina» o «Gesaprim» se escriben bien aunque nunca se hayan cargado (17/12)."""
        filas = conn.execute(
            "with propios as (select catalogo_id from producto "
            "                 where establecimiento_id = app.establecimiento_id() and catalogo_id is not null), "
            "catalogo as (select * from catalogo_producto c "
            "             where c.activo and c.categoria <> 'repuesto' and c.id not in (select catalogo_id from propios)) "
            "select nombre from ("
            " select 1 as orden, nombre, null::timestamptz as creado, '' as codigo from campo "
            " where establecimiento_id = app.establecimiento_id() and not archivado "
            " union all "
            " select 2, l.nombre, null, '' from lote l join campo c on c.id = l.campo_id "
            " where l.establecimiento_id = app.establecimiento_id() and not c.archivado "
            " union all "
            " select 2, nombre, null, '' from punto_lluvia "
            " where establecimiento_id = app.establecimiento_id() and not archivado "
            " union all "
            " select 3, nombre, creado_en, '' from producto where establecimiento_id = app.establecimiento_id() and activo "
            " union all "
            " select 4, nombre, null, codigo::text from catalogo "
            " union all "
            " select 5, a, null, codigo::text from catalogo, unnest(alias) a where a ~ '^[[:upper:]]'"
            ") x order by orden, creado desc nulls last, codigo, nombre").fetchall()
        return [f[0] for f in filas]

    def _guardar_audio(self, c: Contexto) -> None:
        """Baja el audio y lo guarda antes de seguir (cuando no se transcribe)."""
        self._guardar_en_paralelo(c)
        self._terminar_guardado(c)

    def _guardar_en_paralelo(self, c: Contexto, datos: bytes | None = None, tipo: str | None = None) -> None:
        """Guarda el audio, la foto o el PDF en su carpeta privada (RB-03) mientras el mensaje sigue: el id de Meta vence a los pocos
        días y el audio original tiene que quedar para revisarlo después (HU-09, RF-38). Sin `datos`, además lo baja.
        Lo cierra `_terminar_guardado`."""
        m = c.mensaje
        documento = m["tipo"] == "documento"
        almacen = self.almacen_documentos if documento else self.almacen
        if almacen is None or m.get("ruta_audio") or c.guardado is not None:
            return

        def guardar(datos, tipo) -> tuple[dict | None, FallaServicio | None, int]:
            """Lo que se anota en la línea de tiempo, o la falla, y cuánto tardó."""
            inicio = time.monotonic()
            servicio, detalle, falla = "descarga_documento" if documento else "descarga_audio", None, None
            try:
                if datos is None:
                    datos, tipo = self.canal.descargar_media(m["media_id"])
                servicio = "almacen"
                ruta = ruta_audio(c.establecimiento, m["id"], m["enviado_en"], tipo)
                almacen.guardar(ruta, datos, tipo)
                detalle = {"ruta": ruta, "bytes": len(datos), "tipo": tipo}
            except Exception as e:  # noqa: BLE001
                log.exception("no se pudo guardar el archivo del mensaje %s", m["id"])
                falla = FallaServicio(servicio, e)
            return detalle, falla, int((time.monotonic() - inicio) * 1000)

        c.guardado = Tarea("guardar-audio", guardar, datos, tipo)

    def _terminar_guardado(self, c: Contexto) -> None:
        """Espera a que el audio termine de guardarse y anota dónde quedó, o por qué no se pudo. Casi siempre la
        respuesta ya salió: nada de esto puede terminar en un mensaje de error para la persona."""
        guardado, c.guardado = c.guardado, None
        if guardado is None:
            return
        m = c.mensaje
        detalle, falla, duracion_ms = guardado.resultado()
        if falla is not None:
            errores.registrar_en_mensaje(self.pool, m, falla.servicio, falla, duracion_ms)
            return
        try:
            with self._tx(c, m["id"]) as conn:
                conn.execute("select app.actualizar_mensaje(%s, p_ruta_audio => %s)", (m["id"], detalle["ruta"]))
                paso = "documento_descargado" if m["tipo"] == "documento" else "audio_descargado"
                self._evento(c, m["id"], paso, detalle, duracion_ms=duracion_ms, conn=conn)
            m["ruta_audio"] = detalle["ruta"]
        except Exception:  # noqa: BLE001
            log.exception("no se pudo anotar el archivo del mensaje %s", m["id"])

    def _contexto(self, c: Contexto) -> str:
        """Lo arma una vez por mensaje: la fecha del mensaje, los lotes y la charla reciente. Lo pide toda llamada al
        modelo, así que es donde un texto muestra "escribiendo…" (un audio ya lo mostró al llegar)."""
        if c.contexto is None:
            self._mostrar_escribiendo(c)
            with self._tx(c, c.mensaje["id"]) as conn:
                c.contexto = contexto.armar(conn, c.usuario, c.mensaje["id"], fecha_local(c.mensaje["enviado_en"]))
        return c.contexto

    @staticmethod
    def _tomar_turno(conn) -> None:
        """Los "Sí" de un mismo establecimiento se ejecutan de a uno; el turno se suelta al terminar la transacción. Una
        confirmación puede tocar varios lotes: si dos personas confirman los mismos en distinto orden, cada una
        esperaría el lote que tiene la otra y la base cortaría a una. No frena al panel ni a otros establecimientos."""
        conn.execute("select pg_advisory_xact_lock(hashtextextended('cargas:' || app.establecimiento_id()::text, 0))")

    def _tx(self, c: Contexto, mensaje_id: UUID):
        return transaccion(self.pool, c.usuario, c.establecimiento, "bot", mensaje_id)

    def _frenado(self, m: dict) -> bool:
        """Interruptor y límite diario (RB-12, HU-10). La base decide y deja el mensaje rechazado con el motivo; acá
        solo se manda el aviso, que sale una vez por apagada (pausa) o una vez por día (límite)."""
        with transaccion(self.pool) as conn:
            decision = conn.execute("select app.controlar_mensaje(%s, %s)", (m["id"], LIMITE_DIARIO)).fetchone()[0]
        if decision == "procesar":
            return False
        log.info("mensaje %s de %s frenado: %s", m["id"], enmascarar(m["telefono"]), decision)
        if decision == "pausa_avisar":
            self._enviar_a(m["telefono"], Salida([textos.EN_PAUSA]), m["id"], None, m)
        elif decision == "limite_avisar":
            self._enviar_a(m["telefono"], Salida([textos.LIMITE_DIARIO.format(n=LIMITE_DIARIO)]), m["id"], None, m)
        return True

    def _es_miembro(self, m: dict) -> bool:
        with transaccion(self.pool, m["usuario_id"], m["establecimiento_id"], "bot", m["id"]) as conn:
            return conn.execute("select app.es_miembro()").fetchone()[0]

    def _pendiente(self, c: Contexto) -> dict | None:
        """El borrador de esta persona que espera respuesta (hay uno como mucho, RB-22)."""
        with self._tx(c, c.mensaje["id"]) as conn:
            fila = conn.cursor(row_factory=dict_row).execute(
                "select id, borrador, correcciones, tokens_entrada, tokens_salida, costo_usd from mensaje_bot "
                "where usuario_id = %s and estado = 'esperando_confirmacion' and id <> %s "
                "order by enviado_en limit 1", (c.usuario, c.mensaje["id"])).fetchone()
        return fila

    @staticmethod
    def _llego_antes(m: dict, p: dict) -> bool:
        """Si el mensaje llegó antes de la pregunta pendiente. Las dos horas son de la base, así no importa si los
        relojes están corridos."""
        return m["creado_en"] < datetime.fromisoformat(p["borrador"]["preguntado_en_base"])

    def _vencido(self, p: dict) -> bool:
        b = p["borrador"]
        if "vence_en" not in b:         # preguntado antes del 25/12/2026
            return self.reloj() - datetime.fromisoformat(b["preguntado_en"]) > _plazo(b).vencer
        return self.reloj() > datetime.fromisoformat(b["vence_en"])

    def _metricas(self, c: Contexto) -> dict:
        """Lo que costó el mensaje (RNF-12). La duración suma la de cada llamada, aunque corran a la vez."""
        version = self.modelo.version_modelos
        if c.mensaje["tipo"] == "audio" and self.transcriptor is not None:
            version += f"+{self.transcriptor.version}"
        return {"version_prompt": self.modelo.version_prompt, "version_modelos": version,
                "proveedor": c.uso.proveedor, "tokens_entrada": c.uso.tokens_entrada,
                "tokens_salida": c.uso.tokens_salida, "costo_usd": str(c.uso.costo_usd),
                "duracion_ms": c.uso.duracion_ms}

    def _guardar(self, conn, c: Contexto, mensaje_id: UUID, estado: str, borrador: dict | None = None,
                 correcciones: list | None = None, error: str | None = None) -> None:
        metricas = self._metricas(c) if mensaje_id == c.mensaje["id"] and c.uso.modelo else None
        conn.execute("select app.actualizar_mensaje(%s, %s, null, %s::jsonb, %s::jsonb, null, %s, %s::jsonb)",
                     (mensaje_id, estado, json.dumps(borrador) if borrador is not None else None,
                      json.dumps(correcciones) if correcciones is not None else None, error,
                      json.dumps(metricas) if metricas else None))

    def _evento(self, c: Contexto, mensaje_id: UUID, paso: str, detalle: dict | None = None,
                inicio: float | None = None, conn=None, duracion_ms: int | None = None) -> None:
        if inicio is not None:
            duracion_ms = int((time.monotonic() - inicio) * 1000)
        sql = "select app.registrar_evento(%s, %s, %s::jsonb, %s)"
        params = (mensaje_id, paso, json.dumps(detalle, default=str) if detalle is not None else None, duracion_ms)
        if conn is not None:
            conn.execute(sql, params)
        else:
            with self._tx(c, mensaje_id) as nueva:
                nueva.execute(sql, params)

    def _cerrar(self, c: Contexto, estado: str, salida: Salida, error: str | None = None) -> None:
        with self._tx(c, c.mensaje["id"]) as conn:
            self._guardar(conn, c, c.mensaje["id"], estado, error=error)
        self._enviar(c, salida)

    def _cerrar_sin_contexto(self, m: dict, estado: str, texto: str, error: str) -> None:
        """Número desconocido o sin establecimiento activo: se anota con lo que el mensaje ya tenía."""
        with transaccion(self.pool, m["usuario_id"], m["establecimiento_id"], "bot", m["id"]) as conn:
            conn.execute("select app.actualizar_mensaje(%s, %s, p_error => %s)", (m["id"], estado, error))
        self._enviar_a(m["telefono"], Salida([texto]), m["id"], None, m)

    def _numero_desconocido(self, m: dict) -> None:
        """Puede ser el código con el que se activa el WhatsApp de una cuenta nueva (RF-23). Lo decide la base, sin
        modelo; hasta que se activa, ese número es un desconocido más: no se bajan audios ni se carga nada."""
        with transaccion(self.pool, mensaje=m["id"]) as conn:
            resultado = conn.execute("select app.verificar_telefono(%s)", (m["id"],)).fetchone()[0]
            estado, error = ("ejecutado", None) if resultado == "verificado" else (
                "rechazado", "número no registrado" if resultado == "nada" else f"teléfono sin verificar: {resultado}")
            conn.execute("select app.actualizar_mensaje(%s, %s, p_error => %s)", (m["id"], estado, error))
        self._enviar_a(m["telefono"], Salida([textos.VERIFICACION[resultado]]), m["id"], None, m)

    def _estuvo_en_espera(self, m: dict) -> bool:
        """Si el mensaje vuelve de esperar que se resuelva otra carga (RB-22): llegó a tiempo y el bot lo demoró."""
        if m["usuario_id"] is None:
            return False
        with transaccion(self.pool, m["usuario_id"], m["establecimiento_id"], "bot", m["id"]) as conn:
            return conn.execute("select exists (select 1 from evento_bot where mensaje_id = %s and paso = 'en_espera')",
                                (m["id"],)).fetchone()[0]

    def _descartar(self, m: dict) -> None:
        """Mensaje demorado: queda registrado como rechazado, sin procesar y sin responder. Nada se guarda."""
        minutos = int((self.reloj() - m["enviado_en"]).total_seconds() // 60)
        log.info("mensaje %s de %s descartado: llegó %d minutos después de enviado", m["id"],
                 enmascarar(m["telefono"]), minutos)
        with transaccion(self.pool, m["usuario_id"], m["establecimiento_id"], "bot", m["id"]) as conn:
            conn.execute("select app.actualizar_mensaje(%s, 'rechazado', p_error => %s)",
                         (m["id"], f"mensaje demorado: llegó {minutos} minutos después de enviado"))

    def _marcar_error(self, m: dict, e: Exception) -> None:
        """La transacción de lo que se estaba haciendo ya se revirtió. El error se anota primero, en su propia
        transacción, así queda aunque marcar el mensaje falle (por ejemplo, si ya había terminado)."""
        servicio = errores.servicio_de(e)
        errores.registrar_en_mensaje(self.pool, m, servicio, e)
        try:
            with transaccion(self.pool, m["usuario_id"], m["establecimiento_id"], "bot", m["id"]) as conn:
                conn.execute("select app.actualizar_mensaje(%s, 'error', p_error => %s)",
                             (m["id"], errores.detalle(servicio, e)["mensaje"]))
        except Exception:  # noqa: BLE001
            log.exception("no se pudo marcar el error del mensaje %s", m["id"])
        self._enviar_a(m["telefono"], Salida([textos.ERROR]), m["id"], None, m)

    def _enviar(self, c: Contexto, salida: Salida) -> None:
        if not salida.archivos:              # con un archivo, se espera recién después de subirlo (_enviar_a)
            self._esperar_aviso(c)
        if c.saludo and salida.textos:
            salida.textos[salida.saludo_en] = textos.saludar(c.saludo, salida.textos[salida.saludo_en])
            c.saludo = None
        self._enviar_a(c.mensaje["telefono"], salida, c.mensaje["id"], c, c.mensaje)

    def _nombre_para_saludar(self, c: Contexto) -> str | None:
        """El primer nombre de la persona si este es su primer mensaje del día (día de Argentina), si no None. No
        cuentan los mensajes que no recibieron respuesta: los demorados y los que frenó la pausa o el límite."""
        m = c.mensaje
        with self._tx(c, m["id"]) as conn:
            hubo = conn.execute(
                "select exists (select 1 from mensaje_bot where usuario_id = %s and id <> %s and frenado_por is null "
                "and (enviado_en at time zone 'America/Argentina/Buenos_Aires')::date = %s "
                "and (creado_en, id) < (%s, %s) and coalesce(error, '') not like 'mensaje demorado%%')",
                (c.usuario, m["id"], fecha_local(m["enviado_en"]), m["creado_en"], m["id"])).fetchone()[0]
            if hubo:
                return None
            fila = conn.execute("select nombre from usuario where id = app.usuario_id()").fetchone()
        partes = fila[0].split() if fila else []
        return partes[0] if partes else None

    def _enviar_a(self, telefono: str, salida: Salida, mensaje_id: UUID, c: Contexto | None, m: dict) -> None:
        """Manda la respuesta después de guardar. Si el canal falla, el error queda en la línea de tiempo del
        mensaje `m` (también el de un número desconocido o un aviso de pausa); lo guardado no se deshace. Lo que se
        responde queda en la línea de tiempo (paso 'respuesta'): también es la charla que ve el modelo."""
        if c is not None and (salida.textos or salida.archivos):
            try:
                self._evento(c, mensaje_id, "respuesta",
                             {"textos": [f"[{nombre}]" for nombre, _ in salida.archivos] + salida.textos})
            except Exception:  # noqa: BLE001 - no anotar la respuesta no impide mandarla
                log.exception("no se pudo anotar la respuesta del mensaje %s", mensaje_id)
        inicio = time.monotonic()
        for nombre, contenido in salida.archivos:
            try:
                documento = self.canal.subir_documento(nombre, contenido, "application/pdf")
                self._esperar_aviso(c)
                self.canal.enviar_documento(telefono, nombre, documento)
            except Exception as e:  # noqa: BLE001 - puede fallar solo el archivo: se avisa y sigue lo demás
                log.exception("no se pudo enviar un archivo a %s", enmascarar(telefono))
                errores.registrar_en_mensaje(self.pool, m, "whatsapp", e)
                salida.textos.insert(0, textos.PDF_NO_SALIO)
                self._esperar_aviso(c)
                break
        for i, texto in enumerate(salida.textos):
            try:
                if i == len(salida.textos) - 1 and salida.opciones:
                    self.canal.enviar_opciones(telefono, texto, salida.opciones)
                else:
                    self.canal.enviar_texto(telefono, texto)
            except Exception as e:  # noqa: BLE001
                log.exception("no se pudo enviar la respuesta a %s", enmascarar(telefono))
                errores.registrar_en_mensaje(self.pool, m, "whatsapp", e)
                return
        if c is not None and (salida.textos or salida.archivos):
            # Lo que esperó la persona. «procesado en» incluye además lo que se termina después de responder.
            fin = time.monotonic()
            log.info("mensaje %s respondido en %d ms, %d de mandar la respuesta", m["id"], int((fin - c.tomado) * 1000),
                     int((fin - inicio) * 1000))
