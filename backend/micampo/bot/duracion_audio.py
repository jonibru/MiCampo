"""Duración de un audio, leída de los encabezados del archivo, sin decodificarlo.

Las notas de voz de WhatsApp son Ogg con Opus. En un Ogg, cada página dice hasta qué muestra llega el audio
(granule position): la última página, dividida por la frecuencia, da la duración. Opus siempre cuenta a 48 kHz y
descuenta las muestras de arranque (pre-skip); Vorbis dice su frecuencia en el primer encabezado.

Lo que no se puede leer (otros formatos, un archivo cortado o raro) da None: el audio no se frena por la duración,
solo por el tamaño.
"""
import struct

_CAPTURA = b"OggS"
_ENCABEZADO = 27                # bytes fijos de una página Ogg, antes de la tabla de segmentos


def duracion_audio(datos: bytes, tipo_mime: str) -> float | None:
    """Segundos de audio, o None si no se puede saber."""
    if not datos.startswith(_CAPTURA):
        return None
    try:
        frecuencia, pre_skip = _codec(datos)
        granulo = _ultimo_granulo(datos)
    except (struct.error, IndexError, ValueError):
        return None
    if frecuencia is None or granulo is None:
        return None
    return max(granulo - pre_skip, 0) / frecuencia


def _codec(datos: bytes) -> tuple[int | None, int]:
    """Frecuencia de muestreo de los granulos y muestras de arranque, del primer paquete del archivo."""
    segmentos = datos[26]
    cuerpo = datos[_ENCABEZADO + segmentos:]
    if cuerpo.startswith(b"OpusHead"):
        (pre_skip,) = struct.unpack_from("<H", cuerpo, 10)
        return 48000, pre_skip
    if cuerpo.startswith(b"\x01vorbis"):
        (frecuencia,) = struct.unpack_from("<I", cuerpo, 12)
        return (frecuencia or None), 0
    return None, 0


def _ultimo_granulo(datos: bytes) -> int | None:
    """El granulo de la última página que lo tiene (-1 = la página no cierra ningún paquete)."""
    fin = len(datos)
    while (inicio := datos.rfind(_CAPTURA, 0, fin)) >= 0:
        # versión 0 y marcas válidas: descarta un "OggS" que aparezca por casualidad adentro del audio
        if inicio + _ENCABEZADO <= len(datos) and datos[inicio + 4] == 0 and datos[inicio + 5] < 8:
            (granulo,) = struct.unpack_from("<q", datos, inicio + 6)
            if granulo >= 0:
                return granulo
        fin = inicio
    return None
