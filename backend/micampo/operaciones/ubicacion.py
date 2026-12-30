"""Ubicación para el pronóstico, en grados decimales."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from micampo.operaciones import ErrorValidacion
from micampo.operaciones.comun import numero

_LATITUDES, _LONGITUDES = (Decimal(-56), Decimal(-21)), (Decimal(-74), Decimal(-53))  # Argentina


@dataclass(frozen=True)
class Ubicacion:
    latitud: Decimal
    longitud: Decimal

    @classmethod
    def desde_columnas(cls, latitud: Decimal | None, longitud: Decimal | None) -> "Ubicacion | None":
        return cls(latitud, longitud) if latitud is not None and longitud is not None else None


def preparar_ubicacion(latitud, longitud) -> Ubicacion:
    """Un punto en la Argentina. Frena un signo olvidado o los números al revés."""
    lat, lon = (numero(v, "ubicacion", nombre, positivo=False)
                for v, nombre in ((latitud, "la latitud"), (longitud, "la longitud")))
    if not (_LATITUDES[0] <= lat <= _LATITUDES[1] and _LONGITUDES[0] <= lon <= _LONGITUDES[1]):
        raise ErrorValidacion("Ese punto no está en la Argentina. Fijate los números y los signos menos.", "ubicacion")
    return Ubicacion(*(v.quantize(Decimal("0.00001"), ROUND_HALF_UP) for v in (lat, lon)))
