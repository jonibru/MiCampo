"""El pronóstico del tiempo por hora, para la ventana de pulverización (RF-46, pedido del 29/12/2026).

Hoy sale de Open-Meteo (open-meteo.com), detrás de `Pronostico`: se puede cambiar sin tocar el resto. Con
OPEN_METEO_API_KEY usa el servicio pago; sin ella, el gratuito, que es solo para uso no comercial. Los datos llevan
atribución (CC BY 4.0): la muestran el panel y el bot.

Al servicio va solo el punto, redondeado a dos decimales (cerca de 1 km): ni el campo ni el establecimiento. Lo que trae
se recuerda en memoria una hora. No es un dato de la persona: si se pierde, se vuelve a pedir.
"""
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from micampo.fechas import ZONA

log = logging.getLogger(__name__)

VALIDEZ = 3600.0             # segundos que se recuerda un pronóstico
VALIDEZ_FALLA = 60.0         # y una falla: con el servicio caído no se espera en cada pedido
RECORDADOS = 500
DIAS = 4                     # hoy y tres más: alcanza para mirar 48 horas y la lluvia de las siguientes
_VARIABLES = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_gusts_10m", "precipitation",
              "precipitation_probability")


class PronosticoNoDisponible(Exception):
    """El servicio no contestó, o contestó algo que no se entiende."""


@dataclass(frozen=True)
class Momento:
    """El tiempo a una hora en punto. La ráfaga y la lluvia son las de la hora que termina ahí. None: no vino."""
    hora: datetime
    temperatura: float | None        # °C
    humedad: float | None            # %
    viento: float | None             # km/h, a 10 m
    rafaga: float | None             # km/h
    lluvia: float | None             # mm
    prob_lluvia: float | None        # %


@dataclass(frozen=True)
class Tiempo:
    momentos: tuple[Momento, ...]
    sol: tuple[tuple[datetime, datetime], ...]       # salida y puesta de cada día


class Pronostico(Protocol):
    def tiempo(self, latitud: Decimal, longitud: Decimal) -> Tiempo:
        """El pronóstico de ese punto. PronosticoNoDisponible si no se pudo traer."""
        ...


class OpenMeteo:
    def __init__(self, clave: str | None = None, espera: float = 6.0, reloj: Callable[[], float] = time.monotonic,
                 abrir=urllib.request.urlopen):
        self._clave = clave
        self._espera = espera
        self._reloj = reloj
        self._abrir = abrir
        self._recordados: dict[tuple[Decimal, Decimal], tuple[Tiempo | None, float]] = {}
        self._candado = threading.Lock()

    def tiempo(self, latitud: Decimal, longitud: Decimal) -> Tiempo:
        punto = round(latitud, 2), round(longitud, 2)
        with self._candado:
            tiempo, vence = self._recordados.get(punto, (None, 0.0))
        if self._reloj() >= vence:
            try:
                tiempo = leer(self._pedir(*punto))
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                # Ni el error entero ni la dirección: lleva la clave.
                log.warning("no se pudo traer el pronóstico: %s %s", type(e).__name__, getattr(e, "code", ""))
                tiempo = None
            with self._candado:
                self._recordados.pop(punto, None)
                self._recordados[punto] = tiempo, self._reloj() + (VALIDEZ if tiempo else VALIDEZ_FALLA)
                while len(self._recordados) > RECORDADOS:                # salen los más viejos
                    del self._recordados[next(iter(self._recordados))]
        if tiempo is None:
            raise PronosticoNoDisponible()
        return tiempo

    def _pedir(self, latitud: Decimal, longitud: Decimal) -> dict:
        datos = {"latitude": str(latitud), "longitude": str(longitud), "hourly": ",".join(_VARIABLES), "daily": "sunrise,sunset",
                 "timezone": str(ZONA), "forecast_days": DIAS, "wind_speed_unit": "kmh"}
        servidor = "api.open-meteo.com"
        if self._clave:
            servidor, datos["apikey"] = "customer-api.open-meteo.com", self._clave
        with self._abrir(f"https://{servidor}/v1/forecast?{urllib.parse.urlencode(datos)}", timeout=self._espera) as r:
            return json.loads(r.read())


def _numero(valor) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValueError("un dato no es un número")
    return float(valor)


def _hora(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=ZONA)


def leer(datos: dict) -> Tiempo:
    """La respuesta de Open-Meteo. ValueError, KeyError o TypeError si no tiene la forma esperada."""
    por_hora, por_dia = datos["hourly"], datos["daily"]
    columnas = [por_hora[v] for v in _VARIABLES]
    momentos = tuple(Momento(_hora(h), *map(_numero, valores))
                     for h, *valores in zip(por_hora["time"], *columnas, strict=True))
    sol = tuple((_hora(a), _hora(b)) for a, b in zip(por_dia["sunrise"], por_dia["sunset"], strict=True))
    if not momentos or not sol:
        raise ValueError("vino vacío")
    return Tiempo(momentos, sol)
