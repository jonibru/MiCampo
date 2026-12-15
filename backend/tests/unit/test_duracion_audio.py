"""Duración de un audio .ogg (Opus o Vorbis), leída de sus encabezados, sin decodificarlo."""
import struct

from micampo.bot.duracion_audio import duracion_audio


def pagina(granulo: int, cuerpo: bytes, tipo: int = 0) -> bytes:
    """Una página Ogg con un solo segmento (el CRC no se controla al leer la duración)."""
    return (b"OggS" + bytes([0, tipo]) + struct.pack("<q", granulo) + struct.pack("<III", 1, 0, 0)
            + bytes([1, len(cuerpo)]) + cuerpo)


def opus(segundos: float, pre_skip: int = 312) -> bytes:
    cabecera = b"OpusHead" + bytes([1, 1]) + struct.pack("<HI", pre_skip, 16000) + b"\x00\x00\x00"
    granulo = round(segundos * 48000) + pre_skip
    return (pagina(0, cabecera, tipo=2) + pagina(0, b"OpusTags" + b"\x00" * 8)
            + pagina(48000, b"x" * 200) + pagina(granulo, b"y" * 200, tipo=4))


def vorbis(segundos: float, frecuencia: int = 44100) -> bytes:
    cabecera = b"\x01vorbis" + struct.pack("<IBI", 0, 1, frecuencia) + b"\x00" * 13
    return pagina(0, cabecera, tipo=2) + pagina(round(segundos * frecuencia), b"z" * 100, tipo=4)


def test_una_nota_de_voz_opus_da_su_duracion():
    assert abs(duracion_audio(opus(200), "audio/ogg; codecs=opus") - 200) < 0.01
    assert abs(duracion_audio(opus(12.5), "audio/ogg") - 12.5) < 0.01


def test_vorbis_usa_su_frecuencia():
    assert abs(duracion_audio(vorbis(90, 22050), "audio/ogg") - 90) < 0.01


def test_si_la_ultima_pagina_no_cierra_un_paquete_usa_la_anterior():
    datos = opus(30) + pagina(-1, b"w" * 50)
    assert abs(duracion_audio(datos, "audio/ogg") - 30) < 0.01


def test_lo_que_no_se_puede_leer_da_none():
    assert duracion_audio(b"audio-m1", "audio/ogg") is None             # no es Ogg
    assert duracion_audio(b"", "audio/ogg") is None
    assert duracion_audio(b"OggS\x00", "audio/ogg") is None             # cortado
    assert duracion_audio(pagina(0, b"desconocido") + pagina(9999, b"a"), "audio/ogg") is None   # códec desconocido
    assert duracion_audio(b"ID3" + b"\x00" * 100, "audio/mpeg") is None    # otros formatos: no se mide
