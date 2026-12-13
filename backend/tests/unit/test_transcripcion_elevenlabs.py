"""Transcriptor de ElevenLabs Scribe (RB-04): el pedido que arma, el costo y los errores, sin red.

El test real (test_transcripcion_real) llama al servicio solo si están ELEVENLABS_API_KEY y ELEVENLABS_AUDIO_PRUEBA
(la ruta de un audio): si no, se saltea.
"""
import os
import pathlib
from decimal import Decimal

import pytest
from micampo.bot.transcripcion_elevenlabs import (MAX_PALABRAS_CLAVE, ErrorTranscripcion, TranscriptorElevenLabs,
                                                  costo, limpiar_claves)


def campos(cuerpo: bytes) -> list[tuple[str, str]]:
    partes = []
    for parte in cuerpo.split(b"Content-Disposition: form-data; name=\"")[1:]:
        nombre, _, resto = parte.partition(b"\"")
        if nombre == b"file":
            continue
        valor = resto.split(b"\r\n\r\n", 1)[1].split(b"\r\n", 1)[0]
        partes.append((nombre.decode(), valor.decode()))
    return partes


def test_arma_el_pedido_con_las_palabras_clave_y_calcula_el_costo():
    enviados = []

    def enviar(cuerpo, tipo):
        enviados.append((cuerpo, tipo))
        return {"text": "  ayer   llovieron 23 mm en El Bajo ",
                "words": [{"text": "ayer", "start": 0.1, "end": 0.5}, {"text": "Bajo", "start": 3.0, "end": 36.0}]}

    t = TranscriptorElevenLabs("clave", enviar=enviar)
    texto, uso = t.transcribir(b"OggS...", "audio/ogg; codecs=opus", ["El Bajo", "La Loma", "el bajo", ""])
    assert texto == "ayer llovieron 23 mm en El Bajo"
    cuerpo, tipo = enviados[0]
    assert tipo.startswith("multipart/form-data; boundary=")
    assert campos(cuerpo) == [("model_id", "scribe_v3"), ("language_code", "es"), ("numbers_format", "digits"),
                              ("tag_audio_events", "false"), ("keyterms", "El Bajo"), ("keyterms", "La Loma")]
    assert b"Content-Type: audio/ogg\r\n\r\nOggS..." in cuerpo
    # 36 segundos a US$ 0,25 por hora (0,20 más 0,05 por las palabras clave).
    assert (uso.proveedor, uso.modelo, uso.costo_usd) == ("elevenlabs", "scribe_v3", Decimal("0.002500"))


def test_sin_palabras_clave_no_paga_el_adicional():
    assert costo(Decimal(3600), False) == Decimal("0.200000")
    assert costo(Decimal(3600), True) == Decimal("0.250000")


def test_limpia_las_palabras_clave():
    largas = ["x" * 51] + [f"Lote {n}" for n in range(200)]
    claves = limpiar_claves(largas)
    assert len(claves) == MAX_PALABRAS_CLAVE and "x" * 51 not in claves


def test_una_respuesta_sin_texto_es_un_error():
    t = TranscriptorElevenLabs("clave", enviar=lambda cuerpo, tipo: {"detail": "algo"})
    with pytest.raises(ErrorTranscripcion):
        t.transcribir(b"audio", "audio/ogg")


@pytest.mark.skipif(not (os.environ.get("ELEVENLABS_API_KEY") and os.environ.get("ELEVENLABS_AUDIO_PRUEBA")),
                    reason="sin ELEVENLABS_API_KEY o ELEVENLABS_AUDIO_PRUEBA: no se llama al servicio real")
def test_transcripcion_real():
    ruta = pathlib.Path(os.environ["ELEVENLABS_AUDIO_PRUEBA"])
    texto, uso = TranscriptorElevenLabs(os.environ["ELEVENLABS_API_KEY"]).transcribir(
        ruta.read_bytes(), "audio/ogg", ["El Bajo"])
    assert texto and uso.costo_usd > 0
