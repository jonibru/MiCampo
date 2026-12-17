"""El bot guarda cada audio en la carpeta privada antes de responder (RB-03, HU-09, RF-38, RNF-17)."""
from datetime import datetime

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.audios import ErrorAlmacen
from micampo.bot.worker import Worker
from micampo.fechas import ZONA


class AlmacenFalso:
    def __init__(self, falla: Exception | None = None):
        self.guardados: dict[str, tuple[bytes, str]] = {}
        self.falla = falla

    def guardar(self, ruta, datos, tipo_mime):
        if self.falla:
            raise self.falla
        self.guardados[ruta] = (datos, tipo_mime)

    def url_temporal(self, ruta, segundos=600):
        return f"https://temporal/{ruta}?vence={segundos}"


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot audios")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    return datos


@pytest.fixture
def con_audio(canal):
    bajados = []

    def descargar_media(media_id):
        bajados.append(media_id)
        return b"OggS-audio-" + media_id.encode(), "audio/ogg; codecs=opus"

    canal.descargar_media = descargar_media
    return bajados


def mensaje(admin, m):
    return admin.execute("select estado, ruta_audio from mensaje_bot where id = %s", (m,)).fetchone()


def pasos(admin, m):
    return [r[0] for r in admin.execute("select paso from evento_bot where mensaje_id = %s order by creado_en",
                                        (m,)).fetchall()]


def test_guarda_el_audio_y_deja_la_ruta_en_el_mensaje(pool, canal, modelo, reloj, admin, enviar, est, con_audio):
    almacen = AlmacenFalso()
    worker = Worker(pool, canal, modelo, reloj, almacen)
    enviado = datetime(2026, 12, 3, 9, 30, tzinfo=ZONA)
    m = enviar(est["tel"], tipo="audio", media_id="media-1", enviado_en=enviado)

    worker.procesar_todo()

    ruta = f"{est['est']}/2026/12/{m}.ogg"
    assert almacen.guardados == {ruta: (b"OggS-audio-media-1", "audio/ogg; codecs=opus")}
    assert mensaje(admin, m) == ("rechazado", ruta)            # sin transcriptor todavía, pero el audio quedó
    assert pasos(admin, m) == ["recibido", "audio_descargado", "respuesta"]
    assert canal.ultimo().texto == textos.AUDIO_NO_DISPONIBLE
    assert modelo.llamadas == []


def test_el_mes_de_la_ruta_es_el_de_argentina(pool, canal, modelo, reloj, admin, enviar, est, con_audio):
    """Un audio del 30/11 a las 23 h de Argentina ya es 1/12 en UTC: va a la carpeta de noviembre."""
    almacen = AlmacenFalso()
    reloj.momento = datetime(2026, 11, 30, 23, 5, tzinfo=ZONA)   # dentro de los 30 minutos (mensajes demorados)
    m = enviar(est["tel"], tipo="audio", media_id="media-2", enviado_en=datetime(2026, 11, 30, 23, 0, tzinfo=ZONA))
    Worker(pool, canal, modelo, reloj, almacen).procesar_todo()
    assert mensaje(admin, m)[1] == f"{est['est']}/2026/11/{m}.ogg"


def test_si_no_se_puede_guardar_queda_anotado_y_la_persona_recibe_respuesta(pool, canal, modelo, reloj, admin, enviar,
                                                                           est, con_audio):
    worker = Worker(pool, canal, modelo, reloj, AlmacenFalso(ErrorAlmacen("Storage caído")))
    m = enviar(est["tel"], tipo="audio", media_id="media-3")

    worker.procesar_todo()

    assert mensaje(admin, m) == ("rechazado", None)
    assert pasos(admin, m) == ["recibido", "error", "respuesta"]
    detalle = admin.execute("select detalle from evento_bot where mensaje_id = %s and paso = 'error'", (m,)).fetchone()[0]
    assert detalle == {"servicio": "almacen", "estado": None, "mensaje": "ErrorAlmacen: Storage caído"}
    assert canal.ultimo().texto == textos.AUDIO_NO_DISPONIBLE


def test_si_whatsapp_no_entrega_el_audio_tampoco_se_traba(pool, canal, modelo, reloj, admin, enviar, est):
    def falla(media_id):
        raise TimeoutError("Meta no respondió")

    canal.descargar_media = falla
    m = enviar(est["tel"], tipo="audio", media_id="media-4")
    Worker(pool, canal, modelo, reloj, AlmacenFalso()).procesar_todo()
    assert mensaje(admin, m) == ("rechazado", None)
    assert canal.ultimo().texto == textos.AUDIO_NO_DISPONIBLE


def test_sin_almacen_no_baja_el_audio(worker, canal, admin, enviar, est, con_audio):
    m = enviar(est["tel"], tipo="audio", media_id="media-5")
    worker.procesar_todo()
    assert con_audio == []
    assert mensaje(admin, m) == ("rechazado", None)


def test_un_numero_no_registrado_no_guarda_audio(pool, canal, modelo, reloj, admin, enviar, con_audio):
    """Sin usuario no hay consentimiento ni establecimiento: el audio no se baja (RNF-04)."""
    almacen = AlmacenFalso()
    enviar("+5491100000000", tipo="audio", media_id="media-6")
    Worker(pool, canal, modelo, reloj, almacen).procesar_todo()
    assert con_audio == [] and almacen.guardados == {}
    assert canal.ultimo().texto == textos.NO_REGISTRADO


def test_un_audio_mientras_hay_una_carga_pendiente_tambien_se_guarda(pool, canal, modelo, reloj, admin, enviar, est,
                                                                      con_audio):
    almacen = AlmacenFalso()
    worker = Worker(pool, canal, modelo, reloj, almacen)
    enviar(est["tel"], "llovieron 10 mm")
    worker.procesar_todo()                                      # queda esperando el Sí
    reloj.avanzar(minutes=1)
    m = enviar(est["tel"], tipo="audio", media_id="media-7", enviado_en=reloj())
    worker.procesar_todo()
    assert mensaje(admin, m)[1] is not None
    assert len(almacen.guardados) == 1
