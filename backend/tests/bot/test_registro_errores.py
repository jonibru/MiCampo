"""Registro de los errores de los servicios externos (tarea 8, 17/12/2026; RNF-16).

Cada servicio que falla deja su registro en evento_bot ({servicio, estado, mensaje}, sin secretos), en una transacción
propia: si la carga se revierte, el registro queda. Si registrar falla, el bot sigue. Los errores sin mensaje
(webhook, bucle del worker) van a error_sistema, agrupados. Aislamiento: cada error con su establecimiento.
"""
import hashlib
import hmac
import json
import time
import uuid

import psycopg
import pytest
from db.helpers import crear_establecimiento, ctx
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.bot import errores, textos
from micampo.bot.audios import ErrorAlmacen
from micampo.bot.cargas.lluvia import Lluvia
from micampo.bot.modelo import ErrorModelo, Uso
from micampo.bot.transcripcion_elevenlabs import ErrorTranscripcion
from micampo.bot.whatsapp import ErrorMeta
from micampo.bot.worker import Worker

TOKEN_META = "EAAGm0PX4ZCpsBAKeyFalsaDePrueba1234567890abcdef"
CLAVE_ANTHROPIC = "sk-ant-api03-ClaveFalsaDePrueba_abcdefghijklmnop"
SECRETOS = (TOKEN_META, CLAVE_ANTHROPIC, "Bearer", "secreto-de-prueba", "5491122334455")


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot errores")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    return datos


def errores_de(admin, m):
    return [r[0] for r in admin.execute(
        "select detalle from evento_bot where mensaje_id = %s and paso = 'error' order by creado_en", (m,)).fetchall()]


def sin_secretos(detalle):
    texto = json.dumps(detalle, ensure_ascii=False)
    for s in SECRETOS:
        assert s not in texto, (s, texto)


class CanalQueNoEnvia:
    """WhatsApp rechaza todo envío, con un motivo que trae datos que no deben quedar."""
    nombre = "falso"

    def __init__(self, error: Exception):
        self.error = error

    def enviar_texto(self, telefono, texto):
        raise self.error

    def enviar_opciones(self, telefono, texto, opciones):
        raise self.error

    def mostrar_escribiendo(self, id_canal):
        raise self.error

    def descargar_media(self, media_id):
        return b"audio-" + media_id.encode(), "audio/ogg"


class Transcriptor:
    version = "falso-stt"

    def __init__(self, falla=None, texto="llovieron 20 mm"):
        self.falla, self.texto = falla, texto

    def transcribir(self, audio, tipo_mime, palabras_clave=None):
        if self.falla:
            raise self.falla
        return self.texto, Uso("elevenlabs", "falso-stt", 0, 0, 0, 1)


# Cada servicio que falla deja su registro ----------------------------------------------------------------------------

def test_whatsapp_que_no_entrega_deja_el_error_con_estado_y_sin_secretos(pool, modelo, reloj, admin, enviar, est):
    error = ErrorMeta(400, f"código 131030: Recipient phone number not in allowed list, token {TOKEN_META}")
    worker = Worker(pool, CanalQueNoEnvia(error), modelo, reloj)
    m = enviar(est["tel_dueno"], "hola")
    worker.procesar_todo()
    [detalle] = errores_de(admin, m)
    assert detalle["servicio"] == "whatsapp" and detalle["estado"] == 400
    assert detalle["mensaje"].startswith("ErrorMeta: código 131030: Recipient phone number not in allowed list")
    sin_secretos(detalle)


def test_el_modelo_caido_deja_el_error_y_el_mensaje_queda_en_error(worker, canal, modelo, admin, enviar, est):
    modelo.falla = ErrorModelo("APIStatusError (overloaded_error)", 529)
    m = enviar(est["tel_dueno"], "llovieron 20 mm")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "modelo", "estado": 529,
                                     "mensaje": "ErrorModelo: APIStatusError (overloaded_error)"}]
    assert admin.execute("select estado, error from mensaje_bot where id = %s", (m,)).fetchone() == (
        "error", "ErrorModelo: APIStatusError (overloaded_error)")
    assert canal.ultimo().texto == textos.ERROR


def test_la_transcripcion_que_falla_deja_el_error(pool, canal, modelo, reloj, admin, enviar, est):
    canal.descargar_media = lambda media_id: (b"audio-x", "audio/ogg")
    worker = Worker(pool, canal, modelo, reloj, transcriptor=Transcriptor(ErrorTranscripcion("ElevenLabs respondió HTTP 503", 503)))
    m = enviar(est["tel_dueno"], tipo="audio", media_id="media-stt")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "transcripcion", "estado": 503,
                                     "mensaje": "ErrorTranscripcion: ElevenLabs respondió HTTP 503"}]
    assert canal.ultimo().texto == textos.ERROR


def test_la_descarga_del_audio_que_falla_deja_el_error(pool, canal, modelo, reloj, admin, enviar, est):
    def falla(media_id):
        raise ErrorMeta(404, "código 100: Unsupported get request")
    canal.descargar_media = falla
    worker = Worker(pool, canal, modelo, reloj, transcriptor=Transcriptor())
    m = enviar(est["tel_dueno"], tipo="audio", media_id="media-404")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "descarga_audio", "estado": 404,
                                     "mensaje": "ErrorMeta: código 100: Unsupported get request"}]


def test_la_descarga_sin_red_deja_solo_el_tipo_del_error(pool, canal, modelo, reloj, admin, enviar, est):
    def falla(media_id):
        raise TimeoutError(f"https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1&token={TOKEN_META}")
    canal.descargar_media = falla
    worker = Worker(pool, canal, modelo, reloj, transcriptor=Transcriptor())
    m = enviar(est["tel_dueno"], tipo="audio", media_id="media-red")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "descarga_audio", "estado": None, "mensaje": "TimeoutError"}]


def test_el_almacen_que_falla_deja_el_error_y_el_mensaje_sigue(pool, canal, modelo, reloj, admin, enviar, est):
    class Almacen:
        def guardar(self, ruta, datos, tipo):
            raise ErrorAlmacen("Storage no guardó el audio (HTTP 500)", 500)
    canal.descargar_media = lambda media_id: (b"audio-x", "audio/ogg")
    worker = Worker(pool, canal, modelo, reloj, Almacen(), Transcriptor())
    m = enviar(est["tel_dueno"], tipo="audio", media_id="media-alm")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "almacen", "estado": 500,
                                     "mensaje": "ErrorAlmacen: Storage no guardó el audio (HTTP 500)"}]
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "esperando_confirmacion"


def test_el_envio_a_un_numero_desconocido_que_falla_tambien_queda(pool, modelo, reloj, admin, enviar):
    worker = Worker(pool, CanalQueNoEnvia(ErrorMeta(400, "código 131026: Message undeliverable")), modelo, reloj)
    m = enviar("+5490000000001", "hola")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "whatsapp", "estado": 400,
                                     "mensaje": "ErrorMeta: código 131026: Message undeliverable"}]
    assert admin.execute("select establecimiento_id from evento_bot where mensaje_id = %s and paso = 'error'",
                         (m,)).fetchone()[0] is None


def test_una_falla_interna_guarda_solo_el_tipo(worker, modelo, admin, enviar, est):
    modelo.falla = psycopg.errors.UniqueViolation(f"Key (telefono)=(5491122334455) already exists {CLAVE_ANTHROPIC}")
    m = enviar(est["tel_dueno"], "llovieron 20 mm")
    worker.procesar_todo()
    assert errores_de(admin, m) == [{"servicio": "interno", "estado": None, "mensaje": "UniqueViolation"}]


# Una carga que se revierte conserva el registro -----------------------------------------------------------------------

def test_la_carga_que_se_revierte_conserva_el_registro_del_error(worker, canal, admin, enviar, est, monkeypatch):
    tel = est["tel_dueno"]
    enviar(tel, "llovieron 12 mm")
    worker.procesar_todo()
    original = Lluvia.ejecutar

    def ejecutar_y_fallar(self, conn, datos, hoy):
        original(self, conn, datos, hoy)                      # la lluvia llega a insertarse...
        raise ErrorModelo("APIConnectionError", None)         # ...y algo externo falla antes del commit
    monkeypatch.setattr(Lluvia, "ejecutar", ejecutar_y_fallar)
    si = enviar(tel, "si")
    worker.procesar_todo()

    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0
    assert errores_de(admin, si) == [{"servicio": "modelo", "estado": None, "mensaje": "ErrorModelo: APIConnectionError"}]
    assert canal.ultimo().texto == textos.ERROR


# Un error al registrar no corta el bot ---------------------------------------------------------------------------------

def test_si_registrar_el_error_falla_el_bot_igual_responde(worker, canal, modelo, admin, enviar, est, monkeypatch):
    def base_caida(*args, **kwargs):
        raise psycopg.OperationalError("la base no responde")
    monkeypatch.setattr(errores, "transaccion", base_caida)
    modelo.falla = ErrorModelo("caído")
    m = enviar(est["tel_dueno"], "llovieron 20 mm")
    worker.procesar_todo()                                    # no levanta nada
    assert canal.ultimo().texto == textos.ERROR
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "error"
    assert errores_de(admin, m) == []


def test_si_registrar_el_error_de_envio_falla_el_bot_sigue_con_el_proximo(pool, modelo, reloj, admin, enviar, est,
                                                                          monkeypatch):
    monkeypatch.setattr(errores, "transaccion", lambda *a, **k: (_ for _ in ()).throw(OSError("sin base")))
    worker = Worker(pool, CanalQueNoEnvia(ErrorMeta(500, "sin servicio")), modelo, reloj)
    m1 = enviar(est["tel_dueno"], "hola")
    m2 = enviar(est["tel_encargado"], "hola")
    assert worker.procesar_todo() == 2
    for m in (m1, m2):
        assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] != "procesando"


# Aislamiento entre establecimientos ------------------------------------------------------------------------------------

def test_el_error_de_un_establecimiento_no_lo_ve_otro(worker, modelo, admin, app, enviar, est):
    otro = crear_establecimiento(admin, "Bot errores otro")
    modelo.falla = ErrorModelo("caído")
    m = enviar(est["tel_dueno"], "llovieron 20 mm")
    desconocido = enviar("+5490000000002", "hola")
    worker.procesar_todo()

    def ve(usuario, establecimiento):
        ctx(app, usuario, establecimiento)
        return {r[0] for r in app.execute("select mensaje_id from evento_bot where paso = 'error'").fetchall()}

    assert m in ve(est["dueno"], est["est"])
    assert m not in ve(otro["dueno"], otro["est"])
    assert desconocido not in ve(est["dueno"], est["est"]) | ve(otro["dueno"], otro["est"])   # sin establecimiento
    assert admin.execute("select establecimiento_id from evento_bot where mensaje_id = %s and paso = 'error'",
                         (m,)).fetchone()[0] == est["est"]


# Errores sin mensaje: webhook y bucle del worker -----------------------------------------------------------------------

SECRETO = "secreto-de-prueba"


@pytest.fixture
def cliente(pool, canal, modelo):
    app = crear_app(pool, canal, modelo, SECRETO, "verificar", con_worker=False)
    with TestClient(app) as c:
        c.app_ = app
        yield c


def veces(admin, servicio, motivo):
    fila = admin.execute("select veces, estado_http from error_sistema where servicio = %s and motivo = %s "
                         "and dia = (now() at time zone 'America/Argentina/Buenos_Aires')::date",
                         (servicio, motivo)).fetchone()
    return fila or (0, None)


def firmado(cuerpo: bytes) -> dict:
    return {"X-Hub-Signature-256": "sha256=" + hmac.new(SECRETO.encode(), cuerpo, hashlib.sha256).hexdigest()}


def test_la_firma_invalida_queda_agrupada_y_sin_el_cuerpo(cliente, admin):
    antes = veces(admin, "webhook", "firma inválida")[0]
    cuerpo = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": "5491122334455"}]}}]}]}).encode()
    assert cliente.post("/webhook/whatsapp", content=cuerpo, headers={"X-Hub-Signature-256": "sha256=falsa"}).status_code == 401
    assert veces(admin, "webhook", "firma inválida") == (antes + 1, 401)
    filas = admin.execute("select motivo from error_sistema").fetchall()
    assert all("5491122334455" not in f[0] for f in filas)


def test_una_tanda_de_firmas_invalidas_no_escribe_una_vez_por_pedido(cliente, admin):
    antes = veces(admin, "webhook", "firma inválida")[0]
    for _ in range(20):
        assert cliente.post("/webhook/whatsapp", content=b"{}").status_code == 401
    # La primera se escribe; las otras 19 se juntan en memoria hasta la próxima escritura (10 segundos).
    assert veces(admin, "webhook", "firma inválida")[0] == antes + 1
    errores_sistema = cliente.app_.state.worker.errores_sistema
    errores_sistema._escrito_en.clear()                       # pasaron los 10 segundos
    assert cliente.post("/webhook/whatsapp", content=b"{}").status_code == 401
    assert veces(admin, "webhook", "firma inválida")[0] == antes + 21


def test_el_cuerpo_que_no_se_puede_leer_queda_registrado(cliente, admin):
    motivo = "cuerpo que no se puede leer: JSONDecodeError"
    antes = veces(admin, "webhook", motivo)[0]
    cuerpo = b"no es json"
    assert cliente.post("/webhook/whatsapp", content=cuerpo, headers=firmado(cuerpo)).status_code == 400
    assert veces(admin, "webhook", motivo) == (antes + 1, 400)


def test_si_registrar_falla_el_webhook_responde_igual(cliente, monkeypatch):
    monkeypatch.setattr(errores, "transaccion", lambda *a, **k: (_ for _ in ()).throw(OSError("sin base")))
    cliente.app_.state.worker.errores_sistema._escrito_en.clear()
    assert cliente.post("/webhook/whatsapp", content=b"{}").status_code == 401


def test_una_falla_del_bucle_del_worker_queda_registrada(pool, canal, modelo, reloj, admin, monkeypatch):
    import threading
    worker = Worker(pool, canal, modelo, reloj)
    parar, aviso = threading.Event(), threading.Event()

    def falla():
        parar.set()
        raise psycopg.OperationalError("connection to server at 10.0.0.1 failed: password authentication failed")
    monkeypatch.setattr(worker, "liberar_trabados", falla)
    antes = veces(admin, "worker", "bucle: OperationalError")[0]
    worker.correr(aviso, parar, espera=0)
    assert veces(admin, "worker", "bucle: OperationalError") == (antes + 1, None)


# El detalle nunca lleva secretos ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("texto", [
    f"Authorization: Bearer {TOKEN_META}",
    f"token={TOKEN_META} y api_key={CLAVE_ANTHROPIC}",
    f"xi-api-key: abc123 password=hunter2 secret: shh {CLAVE_ANTHROPIC}",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJhLWZhbHNh",
    "llamó al +54 9 11 2233-4455 y a jonibru@example.com",
])
def test_limpiar_saca_claves_tokens_telefonos_y_emails(texto):
    limpio = errores.limpiar(texto)
    for s in (TOKEN_META, CLAVE_ANTHROPIC, "hunter2", "shh", "abc123", "eyJhbGci", "2233-4455", "@example.com"):
        assert s not in limpio, (s, limpio)


def test_el_detalle_es_corto():
    d = errores.detalle("whatsapp", ErrorMeta(400, "x" * 5 + " palabra" * 200))
    assert len(d["mensaje"]) <= errores.LARGO_MAXIMO and set(d) == {"servicio", "estado", "mensaje"}


def test_el_error_de_la_api_de_anthropic_va_sin_el_cuerpo():
    import anthropic
    from micampo.bot.modelo_claude import motivo_error_api
    cuerpo = {"type": "error", "error": {"type": "overloaded_error", "message": f"Overloaded {CLAVE_ANTHROPIC}"},
              "request_id": "req_" + uuid.uuid4().hex}
    e = anthropic.APIStatusError.__new__(anthropic.APIStatusError)    # como lo arma el SDK, sin red
    Exception.__init__(e, f"Error code: 529 - {cuerpo}")
    e.status_code, e.body = 529, cuerpo
    assert motivo_error_api(e) == ("APIStatusError (overloaded_error)", 529)
    d = errores.detalle("modelo", ErrorModelo(*motivo_error_api(e)))
    assert d == {"servicio": "modelo", "estado": 529, "mensaje": "ErrorModelo: APIStatusError (overloaded_error)"}


def test_una_excepcion_ajena_guarda_solo_su_tipo():
    e = RuntimeError(f"pedido con Authorization Bearer {TOKEN_META} y cuerpo {{'to': '5491122334455'}}")
    assert errores.detalle("interno", e) == {"servicio": "interno", "estado": None, "mensaje": "RuntimeError"}


def test_un_servicio_desconocido_queda_como_interno():
    assert errores.detalle("otro", ValueError("x"))["servicio"] == "interno"


def test_el_agrupado_en_memoria_suma_lo_juntado(monkeypatch):
    escritos = []

    class Conn:
        def execute(self, sql, params):
            escritos.append(params)

    class Tx:
        def __enter__(self):
            return Conn()

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(errores, "transaccion", lambda pool: Tx())
    momento = [0.0]
    registro = errores.ErroresSinMensaje(None, intervalo=10, reloj=lambda: momento[0])
    for _ in range(5):
        registro.registrar("webhook", "firma inválida", 401)
    momento[0] = 11
    registro.registrar("webhook", "firma inválida", 401)
    registro.registrar("webhook", "otro motivo", 400)
    assert escritos == [("webhook", "firma inválida", 401, 1), ("webhook", "firma inválida", 401, 5),
                        ("webhook", "otro motivo", 400, 1)]
