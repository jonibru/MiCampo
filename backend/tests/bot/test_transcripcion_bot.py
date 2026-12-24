"""Audios transcriptos por el bot (RB-03, RB-04, RB-25, RNF-12, HU-09, RNF-16).

El audio se baja, se guarda, se transcribe con los nombres del establecimiento como palabras clave y sigue el mismo
camino que un texto. La transcripción y su costo quedan en el mensaje.
"""
import re
import threading
import time
import uuid
from decimal import Decimal

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.bot import textos
from micampo.bot.modelo import Uso
from micampo.bot.worker import Worker


class TranscriptorFalso:
    version = "falso-stt"

    def __init__(self, textos_por_media: dict[str, str], falla: Exception | None = None):
        self.textos = textos_por_media
        self.falla = falla
        self.llamadas: list[tuple[bytes, str, list[str]]] = []

    def transcribir(self, audio, tipo_mime, palabras_clave=None):
        self.llamadas.append((audio, tipo_mime, list(palabras_clave or [])))
        if self.falla:
            raise self.falla
        media = audio.decode().removeprefix("audio-")
        return self.textos.get(media, ""), Uso("elevenlabs", "falso-stt", 0, 0, Decimal("0.000150"), 7)


class AlmacenFalso:
    def __init__(self):
        self.guardados = {}

    def guardar(self, ruta, datos, tipo_mime):
        self.guardados[ruta] = datos

    def url_temporal(self, ruta, segundos=600):
        return ruta


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot transcripción")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    return datos


@pytest.fixture
def bajados(canal):
    lista = []

    def descargar_media(media_id):
        lista.append(media_id)
        return f"audio-{media_id}".encode(), "audio/ogg; codecs=opus"

    canal.descargar_media = descargar_media
    return lista


def armar(pool, canal, modelo, reloj, textos_por_media, **kw):
    transcriptor = TranscriptorFalso(textos_por_media, **kw)
    almacen = AlmacenFalso()
    return Worker(pool, canal, modelo, reloj, almacen, transcriptor), transcriptor, almacen


def fila(admin, m):
    return admin.execute("select estado, transcripcion, ruta_audio is not null, version_modelos, costo_usd "
                         "from mensaje_bot where id = %s", (m,)).fetchone()


def test_rb04_un_audio_se_transcribe_y_sigue_como_un_texto(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    worker, transcriptor, almacen = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 23 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."   # RB-25: "ayer" del audio
    assert bajados == ["m1"]                                    # se baja una sola vez para guardar y transcribir
    assert len(almacen.guardados) == 1
    estado, transcripcion, guardado, version, costo = fila(admin, m)
    assert (estado, transcripcion, guardado, version) == ("esperando_confirmacion", "ayer llovieron 23 mm", True,
                                                          "falso-1+falso-stt")
    assert costo > Decimal("0.000150")                          # transcripción más modelo (RNF-12)
    # HU-09: la línea de tiempo muestra audio, transcripción y borrador.
    pasos = admin.execute("select paso, detalle from evento_bot where mensaje_id = %s order by creado_en",
                          (m,)).fetchall()
    # El audio se anota al final: se guarda mientras se responde.
    assert [p for p, _ in pasos] == ["recibido", "transcripto", "borrador", "validacion", "pregunta", "respuesta",
                                     "audio_descargado"]
    detalle = dict(pasos)["transcripto"]
    assert detalle["texto"] == "ayer llovieron 23 mm" and detalle["costo_usd"] == "0.000150"

    enviar(est["tel"], "Sí")
    worker.procesar_todo()
    assert admin.execute("select mensaje_id from lluvia where establecimiento_id = %s",
                         (est["est"],)).fetchone()[0] == m


def test_el_si_tambien_puede_ser_un_audio(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "hoy cayeron 10 mm", "si": "Sí."})
    enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    reloj.avanzar(minutes=1)
    enviar(est["tel"], tipo="audio", media_id="si", enviado_en=reloj())
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Listo, cargué la lluvia: 10 mm")


def test_palabras_clave_del_establecimiento_y_de_ningun_otro(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    otro = crear_establecimiento(admin, "Otro")
    admin.execute("update lote set nombre = 'Lote ajeno zq' where id = %s", (otro["lote"],))
    admin.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, creado_por) "
                  "values (%s, 'Zqherbicida', 'herbicida', 'l', %s)", (est["est"], est["dueno"]))
    admin.execute("update campo set nombre = 'Campo archivado zq', archivado = true where id = %s", (est["campo"],))
    nuevo_campo = admin.execute("insert into campo (establecimiento_id, nombre) values (%s, 'La Loma') returning id",
                                (est["est"],)).fetchone()[0]
    admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'El Bajo', 30)",
                  (est["est"], nuevo_campo))
    worker, transcriptor, _ = armar(pool, canal, modelo, reloj, {"m1": "hola"})
    enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    claves = transcriptor.llamadas[0][2]
    assert {"La Loma", "El Bajo", "Zqherbicida"} <= set(claves)
    assert "Lote ajeno zq" not in claves and "Campo archivado zq" not in claves


def test_palabras_clave_suman_nombres_y_marcas_del_catalogo(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    """Pedido del 17/12/2026: «cipermetrina» se transcribió «hipermetrina» porque el transcriptor solo conocía los
    productos propios. Van primero los del establecimiento; del catálogo, el nombre y las marcas (alias con
    mayúscula), sin abreviaturas, sin los dados de baja y sin lo que el establecimiento ya tiene como propio."""
    s = uuid.uuid4().hex[:6]
    nuevos = []
    try:
        def catalogo(nombre, alias, activo=True):
            nuevos.append(admin.execute(
                "insert into catalogo_producto (codigo, nombre, categoria, unidad, alias, activo) "
                "values (%s, %s, 'insecticida', 'l', %s, %s) returning id",
                (codigo_libre(admin, "insecticida"), nombre, alias, activo)).fetchone()[0])
            return nuevos[-1]

        catalogo(f"Zqcipermetrina{s}", [f"Zqmarca{s}", f"zqabrev{s}"])
        catalogo(f"Zqbaja{s}", [], activo=False)
        ya_propio = catalogo(f"Zqpropio{s}", [f"Zqmarcapropia{s}"])
        admin.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, catalogo_id, creado_por) "
                      "values (%s, %s, 'insecticida', 'l', %s, %s)", (est["est"], f"Zqpropio{s}", ya_propio,
                                                                       est["dueno"]))
        worker, transcriptor, _ = armar(pool, canal, modelo, reloj, {"m1": "hola"})
        enviar(est["tel"], tipo="audio", media_id="m1")
        worker.procesar_todo()
        claves = transcriptor.llamadas[0][2]
        assert {f"Zqcipermetrina{s}", f"Zqmarca{s}", f"Zqpropio{s}"} <= set(claves)
        assert not {f"zqabrev{s}", f"Zqbaja{s}", f"Zqmarcapropia{s}"} & set(claves)
        # Lo propio va antes que el catálogo: si hay más de 100, se corta lo menos importante.
        assert claves.index(f"Zqpropio{s}") < claves.index(f"Zqcipermetrina{s}") < claves.index(f"Zqmarca{s}")
    finally:
        admin.execute("delete from producto where catalogo_id = any(%s)", (nuevos,))
        admin.execute("delete from catalogo_producto where id = any(%s)", (nuevos,))


def test_un_audio_sin_palabras_no_llama_al_modelo(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": ""})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.AUDIO_SIN_TEXTO
    assert modelo.llamadas == []
    assert fila(admin, m)[:2] == ("rechazado", None)


def test_si_falla_la_transcripcion_avisa_y_no_carga_nada(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    worker, _, almacen = armar(pool, canal, modelo, reloj, {}, falla=RuntimeError("ElevenLabs respondió HTTP 500"))
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.ERROR
    assert fila(admin, m)[0] == "error"
    assert len(almacen.guardados) == 1                          # el audio quedó guardado igual (RB-03)


# El audio se guarda mientras se responde (RB-03; pedido del 23/12/2026) -----------------------------------------------

def test_guardar_el_audio_no_demora_la_respuesta(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    worker, _, almacen = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    respondido, llego_antes = threading.Event(), []
    mandar, guardar = canal.enviar_opciones, almacen.guardar

    def enviar_opciones(*args):
        mandar(*args)
        respondido.set()

    def guardar_lento(*args):               # termina recién cuando la persona ya tiene la respuesta
        llego_antes.append(respondido.wait(timeout=5))
        guardar(*args)

    canal.enviar_opciones, almacen.guardar = enviar_opciones, guardar_lento
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert llego_antes == [True]
    assert len(almacen.guardados) == 1 and fila(admin, m)[2]    # y el audio igual queda guardado y anotado


def test_si_no_se_puede_anotar_el_audio_la_persona_no_recibe_un_error(pool, canal, modelo, reloj, admin, enviar, est,
                                                                      bajados):
    """La respuesta ya salió: un problema de la base al anotar la ruta no puede contradecirla."""
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    mandar = canal.enviar_opciones

    def sin_base(*args):
        raise RuntimeError("base caída")

    def enviar_opciones(*args):
        mandar(*args)
        worker._tx = sin_base

    canal.enviar_opciones = enviar_opciones
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert [t.split(":")[0] for t in canal.textos()] == ["Lluvia"]
    assert fila(admin, m)[0] == "esperando_confirmacion"


def test_un_audio_transcripto_que_no_llego_a_guardarse_se_guarda_al_reintentar(pool, canal, modelo, reloj, admin,
                                                                               enviar, est, bajados):
    """El servicio se cayó después de transcribir y antes de guardar: el mensaje vuelve a la cola y el audio no se
    pierde (RB-03), sin pagar otra transcripción."""
    worker, transcriptor, almacen = armar(pool, canal, modelo, reloj, {"m1": "otra cosa"})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    admin.execute("update mensaje_bot set transcripcion = 'ayer llovieron 23 mm' where id = %s", (m,))
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Lluvia: 23 mm") and transcriptor.llamadas == []
    assert len(almacen.guardados) == 1 and fila(admin, m)[2]


def test_un_audio_en_espera_no_se_transcribe_dos_veces(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    """HU-22: dos audios grabados sin señal llegan juntos; el segundo espera y después usa su transcripción."""
    worker, transcriptor, _ = armar(pool, canal, modelo, reloj, {"a1": "ayer llovieron 20 mm",
                                                                 "a2": "hoy llovieron 5 mm"})
    momento = reloj()
    enviar(est["tel"], tipo="audio", media_id="a1", enviado_en=momento)
    a2 = enviar(est["tel"], tipo="audio", media_id="a2", enviado_en=momento)
    worker.procesar_todo()
    assert fila(admin, a2)[:2] == ("en_espera", "hoy llovieron 5 mm")
    reloj.avanzar(minutes=1)
    enviar(est["tel"], "Sí", enviado_en=reloj())
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 5 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    assert [media.decode() for media, _, _ in transcriptor.llamadas] == ["audio-a1", "audio-a2"]


def test_sin_transcriptor_sigue_avisando_que_no_escucha_audios(worker, canal, admin, enviar, est, bajados):
    enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.AUDIO_NO_DISPONIBLE


# Audios largos o pesados (auditoría de seguridad 14/12/2026; decisión del equipo: hasta 3 minutos) ---------------

def nota_de_voz(segundos: float) -> bytes:
    """Un .ogg Opus mínimo que dice durar `segundos` (ver tests/unit/test_duracion_audio.py)."""
    from unit.test_duracion_audio import opus
    return opus(segundos)


def con_audio(canal, datos: bytes | None = None, falla: Exception | None = None):
    def descargar_media(media_id):
        if falla:
            raise falla
        return datos, "audio/ogg; codecs=opus"
    canal.descargar_media = descargar_media


def test_un_audio_de_mas_de_3_minutos_no_se_transcribe_y_se_avisa(pool, canal, modelo, reloj, admin, enviar, est):
    worker, transcriptor, almacen = armar(pool, canal, modelo, reloj, {})
    con_audio(canal, nota_de_voz(181))
    m = enviar(est["tel"], tipo="audio", media_id="largo")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.AUDIO_LARGO
    assert "3 minutos" in textos.AUDIO_LARGO
    assert transcriptor.llamadas == [] and modelo.llamadas == []     # no se paga la transcripción
    assert len(almacen.guardados) == 1                               # el audio queda guardado igual (RB-03)
    estado, error = admin.execute("select estado, error from mensaje_bot where id = %s", (m,)).fetchone()
    assert estado == "rechazado" and error == "audio de 181 s: pasa los 180 s"


def test_un_audio_de_hasta_3_minutos_se_transcribe(pool, canal, modelo, reloj, admin, enviar, est):
    worker, transcriptor, _ = armar(pool, canal, modelo, reloj, {})
    con_audio(canal, nota_de_voz(179))
    enviar(est["tel"], tipo="audio", media_id="justo")
    transcriptor.transcribir = lambda audio, tipo, claves=None: (
        "ayer llovieron 23 mm", Uso("elevenlabs", "falso-stt", 0, 0, Decimal("0"), 7))
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 23 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


def test_un_audio_demasiado_pesado_no_se_baja_y_se_avisa(pool, canal, modelo, reloj, admin, enviar, est):
    from micampo.bot.canal import AudioMuyGrande
    worker, transcriptor, almacen = armar(pool, canal, modelo, reloj, {})
    con_audio(canal, falla=AudioMuyGrande())
    m = enviar(est["tel"], tipo="audio", media_id="pesado")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.AUDIO_LARGO
    assert transcriptor.llamadas == [] and almacen.guardados == {}
    estado, error = admin.execute("select estado, error from mensaje_bot where id = %s", (m,)).fetchone()
    assert estado == "rechazado" and error == "audio de más de 25 MB"


# "escribiendo…" de WhatsApp (pedido del 23/12/2026; reemplaza a "Procesando el audio...") --------------------------

def id_canal(admin, m):
    return admin.execute("select id_canal from mensaje_bot where id = %s", (m,)).fetchone()[0]


def test_un_audio_muestra_escribiendo_y_recibe_un_solo_mensaje(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.escribiendo == [id_canal(admin, m)]            # una vez, sobre el mensaje de la persona
    assert [t.split(":")[0] for t in canal.textos(est["tel"])] == ["Lluvia"]


def test_escribiendo_nunca_llega_despues_de_la_respuesta(pool, canal, modelo, reloj, enviar, est, bajados):
    """Se borra cuando llega la respuesta: si saliera después, quedaría «escribiendo…» sin que venga nada."""
    enviados_al_terminar = []

    def lento(id_canal):
        time.sleep(0.5)
        enviados_al_terminar.append(len(canal.enviados))

    canal.mostrar_escribiendo = lento
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert enviados_al_terminar == [0] and len(canal.enviados) == 1


def test_un_texto_que_va_al_modelo_muestra_escribiendo(worker, canal, admin, enviar, est):
    m = enviar(est["tel"], "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert canal.escribiendo == [id_canal(admin, m)]


def test_un_si_escrito_no_muestra_escribiendo(worker, canal, enviar, est):
    """Se contesta en el momento, sin el modelo: esperar al indicador solo demoraría la respuesta."""
    enviar(est["tel"], "ayer llovieron 23 mm")
    worker.procesar_todo()
    canal.escribiendo.clear()
    enviar(est["tel"], "Sí")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Listo, cargué la lluvia") and canal.escribiendo == []


def test_un_audio_que_queda_en_espera_muestra_escribiendo_recien_en_su_turno(pool, canal, modelo, reloj, admin, enviar,
                                                                             est, bajados):
    """Mientras espera no hay respuesta en camino: el bot está esperando que la persona conteste la anterior."""
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm", "m2": "hoy cayeron 10 mm"})
    m1 = enviar(est["tel"], tipo="audio", media_id="m1")
    m2 = enviar(est["tel"], tipo="audio", media_id="m2")
    worker.procesar_todo()
    assert fila(admin, m2)[0] == "en_espera" and canal.escribiendo == [id_canal(admin, m1)]
    reloj.avanzar(minutes=1)
    enviar(est["tel"], "Sí", enviado_en=reloj())
    worker.procesar_todo()
    assert "10 mm" in canal.ultimo().texto
    assert canal.escribiendo == [id_canal(admin, m1), id_canal(admin, m2)]


def test_si_no_se_puede_mostrar_escribiendo_la_carga_sigue(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    def falla(id_canal):
        raise OSError("sin conexión")

    canal.mostrar_escribiendo = falla
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Lluvia: 23 mm")
    assert fila(admin, m)[0] == "esperando_confirmacion"
    assert admin.execute("select detalle ->> 'servicio' from evento_bot where mensaje_id = %s and paso = 'error'",
                         (m,)).fetchall() == [("whatsapp",)]


def test_si_falla_la_transcripcion_solo_llega_el_error(pool, canal, modelo, reloj, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {}, falla=RuntimeError("caído"))
    enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert len(canal.escribiendo) == 1 and canal.textos() == [textos.ERROR]


# Cuánto espera la persona -------------------------------------------------------------------------------------------

def test_el_log_dice_cuanto_se_tardo_en_responder_sin_contar_el_guardado(pool, canal, modelo, reloj, enviar, est, bajados,
                                                                          caplog):
    """«procesado en» incluye guardar el audio, que termina después de responder (23/12/2026)."""
    caplog.set_level("INFO", logger="micampo.bot.worker")
    worker, _, almacen = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    guardar = almacen.guardar

    def lento(*a):
        time.sleep(0.6)
        return guardar(*a)
    almacen.guardar = lento
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    lineas = [r.getMessage() for r in caplog.records if str(m) in r.getMessage() and " ms" in r.getMessage()]
    respondido, procesado = (re.fullmatch(patron, linea) for patron, linea in zip(
        (rf"mensaje {m} respondido en (\d+) ms, (\d+) de mandar la respuesta", rf"mensaje {m} procesado en (\d+) ms"),
        lineas, strict=True))
    assert int(respondido[2]) <= int(respondido[1]) < int(procesado[1]) and int(procesado[1]) >= 600


def test_si_la_respuesta_no_sale_el_log_no_dice_que_respondio(worker, canal, enviar, est, caplog):
    caplog.set_level("INFO", logger="micampo.bot.worker")

    def falla(*a):
        raise OSError("sin conexión")
    canal.enviar_opciones = canal.enviar_texto = falla
    enviar(est["tel"], "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert "procesado en" in caplog.text and "respondido en" not in caplog.text


def test_un_numero_desconocido_no_ve_escribiendo(pool, canal, modelo, reloj, enviar, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    enviar("5490000000199", tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.escribiendo == []
