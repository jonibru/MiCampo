"""Audios transcriptos por el bot (RB-03, RB-04, RB-25, RNF-12, HU-09, RNF-16).

El audio se baja, se guarda, se transcribe con los nombres del establecimiento como palabras clave y sigue el mismo
camino que un texto. La transcripción y su costo quedan en el mensaje.
"""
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
    assert [p for p, _ in pasos][:4] == ["recibido", "audio_descargado", "transcripto", "borrador"]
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


# "Procesando el audio..." (pedido del 21/12/2026) ------------------------------------------------------------------

def test_avisa_que_procesa_el_audio_antes_de_responder(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    lento = canal.enviar_texto

    def enviar_texto(telefono, texto):      # el aviso tarda más que todo lo demás: igual sale primero
        if texto == textos.AUDIO_PROCESANDO:
            time.sleep(0.5)
        lento(telefono, texto)

    canal.enviar_texto = enviar_texto
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert [t.split(":")[0] for t in canal.textos(est["tel"])] == ["Procesando el audio...", "Lluvia"]
    respuestas = admin.execute("select detalle::text from evento_bot where mensaje_id = %s and paso = 'respuesta'",
                               (m,)).fetchall()
    assert len(respuestas) == 1 and "Procesando" not in respuestas[0][0]    # ni en la charla ni en las métricas


def test_un_texto_no_lleva_el_aviso(pool, canal, modelo, reloj, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {})
    enviar(est["tel"], "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert textos.AUDIO_PROCESANDO not in canal.textos()


def test_un_audio_en_espera_avisa_una_sola_vez(pool, canal, modelo, reloj, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm", "m2": "hoy cayeron 10 mm"})
    enviar(est["tel"], tipo="audio", media_id="m1")
    enviar(est["tel"], tipo="audio", media_id="m2")
    worker.procesar_todo()
    reloj.avanzar(minutes=1)
    enviar(est["tel"], "Sí", enviado_en=reloj())
    worker.procesar_todo()
    assert "10 mm" in canal.ultimo().texto
    assert canal.textos().count(textos.AUDIO_PROCESANDO) == 2


def test_si_el_aviso_falla_la_carga_sigue(pool, canal, modelo, reloj, admin, enviar, est, bajados):
    original = canal.enviar_texto

    def enviar_texto(telefono, texto):
        if texto == textos.AUDIO_PROCESANDO:
            raise OSError("sin conexión")
        original(telefono, texto)

    canal.enviar_texto = enviar_texto
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    m = enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Lluvia: 23 mm")
    assert fila(admin, m)[0] == "esperando_confirmacion"


def test_si_falla_la_transcripcion_el_aviso_sale_antes_del_error(pool, canal, modelo, reloj, enviar, est, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {}, falla=RuntimeError("caído"))
    enviar(est["tel"], tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert canal.textos()[0] == textos.AUDIO_PROCESANDO and len(canal.textos()) == 2


def test_un_numero_desconocido_no_recibe_el_aviso(pool, canal, modelo, reloj, enviar, bajados):
    worker, _, _ = armar(pool, canal, modelo, reloj, {"m1": "ayer llovieron 23 mm"})
    enviar("5490000000199", tipo="audio", media_id="m1")
    worker.procesar_todo()
    assert textos.AUDIO_PROCESANDO not in canal.textos()
