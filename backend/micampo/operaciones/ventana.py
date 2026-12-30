"""La mejor ventana para pulverizar con mosquito en las próximas 24 horas (RF-46, pedidos del 29 y 30/12/2026).

Reglas fijas sobre el pronóstico por hora (micampo/pronostico.py), sin modelo de lenguaje: con los mismos datos, siempre
da lo mismo. Es una ayuda para planificar, no un permiso para aplicar: quien aplica mide en el lote y sigue el marbete.

Una hora sirve si las condiciones valen cuando empieza y cuando termina:
  * Delta T (temperatura menos bulbo húmedo) de 2 a 8; de 8 a 10, con cuidado.
  * Viento de 5 a 15 km/h; de 15 a 20, con antideriva. Con ráfagas de más de 25, se avisa.
  * Sin lluvia probable en esa hora ni en las 6 siguientes.
  * De noche y a menos de 2 horas de la salida o la puesta del sol puede haber inversión térmica: se pide viento de 11
    km/h o más y se avisa siempre.
El día y la noche van por separado, porque depende del producto (lo decide la persona). La mejor es la más larga de las
buenas; si no hay, la más larga de las que piden cuidado. Una hora sin datos no sirve: no se adivina.
"""
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from micampo.fechas import NOMBRES_DIA, ZONA
from micampo.pronostico import Momento, Tiempo

HORAS = 24                               # con las 6 sin lluvia, siempre entra en los 3 días del pronóstico
HORAS_SIN_LLUVIA = 6
MINIMO_HORAS = 2
DELTA_T = (2.0, 8.0, 10.0)               # mínimo, hasta dónde es buena y máximo
VIENTO = (5.0, 15.0, 20.0)
VIENTO_NOCHE = 11.0
RAFAGA = 25.0
CERCA_DEL_SOL = timedelta(hours=2)
LLUVIA_MM = 0.1
LLUVIA_PROBABLE = 40.0                   # % de probabilidad
HORA = timedelta(hours=1)

ANTIDERIVA = "Usar antideriva: viento de más de 15 km/h."
INVERSION = "Puede haber inversión térmica: fijate que el aire se mueva antes de arrancar."
DELTA_ALTO = "Delta T de más de 8: la gota se evapora rápido, conviene gota gruesa."
MEDIR = "Es un pronóstico: medí el viento y el Delta T en el lote antes de arrancar, y seguí el marbete."

_MOTIVOS = {"lluvia": "hay lluvia probable en esas horas o en las 6 siguientes", "viento_alto": "el viento pasa los 20 km/h",
            "viento_bajo": "hay muy poco viento", "delta_alto": "el Delta T pasa de 10", "delta_bajo": "el Delta T no llega a 2",
            "sin_datos": "faltan datos del pronóstico"}


def _presion_vapor(t: float) -> float:
    """hPa, sobre agua (Magnus)."""
    return 6.112 * math.exp(17.62 * t / (243.12 + t))


def delta_t(temperatura: float, humedad: float) -> float:
    """Temperatura menos la de bulbo húmedo, que sale de la ecuación del psicrómetro ventilado a nivel del mar."""
    actual = _presion_vapor(temperatura) * min(max(humedad, 0.0), 100.0) / 100
    abajo, arriba = temperatura - 40, temperatura
    for _ in range(40):
        medio = (abajo + arriba) / 2
        if _presion_vapor(medio) - 0.000662 * 1013.25 * (temperatura - medio) < actual:
            abajo = medio
        else:
            arriba = medio
    return temperatura - arriba


def delta_t_de(horas: Iterable[Momento]) -> tuple[float, float, str] | tuple[None, None, None]:
    """El Delta T mínimo y máximo de esas horas y cómo es: `bueno`, `cuidado`, `alto` o `bajo`, con los límites de la ventana.
    Manda la peor hora. Sin horas, o si a una le falta la temperatura o la humedad, no hay ninguno de los tres."""
    horas = list(horas)
    if not horas or any(None in (m.temperatura, m.humedad) for m in horas):
        return None, None, None
    deltas = [delta_t(m.temperatura, m.humedad) for m in horas]
    menor, mayor = min(deltas), max(deltas)
    estado = ("alto" if mayor > DELTA_T[2] else "bajo" if menor < DELTA_T[0] else "cuidado" if mayor > DELTA_T[1] else "bueno")
    return menor, mayor, estado


@dataclass(frozen=True)
class _Hora:
    inicio: datetime
    de_dia: bool
    delta: tuple[float, ...]
    viento: tuple[float, ...]
    rafaga: float
    motivos: tuple[str, ...]             # por qué no sirve; vacío: sirve
    avisos: tuple[str, ...]              # qué cuidar; vacío: es buena


@dataclass(frozen=True)
class Ventana:
    desde: datetime
    hasta: datetime
    delta_t: tuple[float, float]
    viento: tuple[float, float]
    rafaga: float
    avisos: tuple[str, ...]              # vacío: buena

    @property
    def cuando(self) -> str:
        """Con el día y la fecha, nunca «mañana»: el texto se puede leer o reenviar otro día."""
        def dia(d: datetime) -> str:
            return f"{NOMBRES_DIA[d.weekday()]} {d.day}/{d.month}"
        if self.desde.date() == self.hasta.date():
            return f"{dia(self.desde)} de {self.desde.hour} a {self.hasta.hour} h"
        return f"{dia(self.desde)} a las {self.desde.hour} h hasta el {dia(self.hasta)} a las {self.hasta.hour} h"


    @property
    def resumen(self) -> str:
        """«Delta T de 3 a 7, viento de 8 a 14 km/h, ráfagas de hasta 17.»"""
        def rango(par) -> str:
            a, b = (f"{v:.0f}" for v in par)
            return a if a == b else f"{a} a {b}"
        return (f"Delta T de {rango(self.delta_t)}, viento de {rango(self.viento)} km/h, "
                f"ráfagas de hasta {self.rafaga:.0f}. Sin lluvia probable hasta {HORAS_SIN_LLUVIA} horas después.")


@dataclass(frozen=True)
class Ventanas:
    dia: Ventana | None
    noche: Ventana | None
    motivo_dia: str | None               # por qué no hay, si no hay
    motivo_noche: str | None


def _es_de_dia(inicio: datetime, sol: Iterable[tuple[datetime, datetime]]) -> bool:
    return any(sale + CERCA_DEL_SOL <= inicio and inicio + HORA <= pone - CERCA_DEL_SOL for sale, pone in sol)


def _llueve(m: Momento) -> bool:
    return m.lluvia >= LLUVIA_MM or m.prob_lluvia >= LLUVIA_PROBABLE


def _evaluar(inicio: datetime, por_hora: dict[datetime, Momento], tiempo: Tiempo) -> _Hora:
    de_dia = _es_de_dia(inicio, tiempo.sol)
    puntas = [por_hora.get(inicio), por_hora.get(inicio + HORA)]
    # WeatherAPI no aclara si la lluvia y la ráfaga anotadas a una hora son las de antes o las de después: se miran las dos.
    siguientes = [por_hora.get(inicio + HORA * n) for n in range(HORAS_SIN_LLUVIA + 2)]
    if (any(m is None or None in (m.temperatura, m.humedad, m.viento, m.rafaga) for m in puntas)
            or any(m is None or None in (m.lluvia, m.prob_lluvia) for m in siguientes)):
        return _Hora(inicio, de_dia, (), (), 0, ("sin_datos",), ())
    delta = tuple(delta_t(m.temperatura, m.humedad) for m in puntas)
    viento, rafaga = tuple(m.viento for m in puntas), max(m.rafaga for m in puntas)
    motivos = [m for m, pasa in (
        ("lluvia", any(map(_llueve, siguientes))), ("viento_alto", max(viento) > VIENTO[2]),
        ("viento_bajo", min(viento) < (VIENTO[0] if de_dia else VIENTO_NOCHE)), ("delta_alto", max(delta) > DELTA_T[2]),
        ("delta_bajo", min(delta) < DELTA_T[0])) if pasa]
    avisos = [a for a, pasa in (
        (INVERSION, not de_dia), (ANTIDERIVA, max(viento) > VIENTO[1]), (DELTA_ALTO, max(delta) > DELTA_T[1]),
        ("rafagas", rafaga > RAFAGA)) if pasa]
    return _Hora(inicio, de_dia, delta, viento, rafaga, tuple(motivos), tuple(avisos))


def _seguidas(horas: list[_Hora]) -> list[list[_Hora]]:
    grupos: list[list[_Hora]] = []
    for h in horas:
        if grupos and grupos[-1][-1].inicio + HORA == h.inicio:
            grupos[-1].append(h)
        else:
            grupos.append([h])
    return [g for g in grupos if len(g) >= MINIMO_HORAS]


def _armar(horas: list[_Hora]) -> Ventana:
    delta, viento = ([v for h in horas for v in getattr(h, que)] for que in ("delta", "viento"))
    rafaga = max(h.rafaga for h in horas)
    avisos = dict.fromkeys(a for h in horas for a in h.avisos)
    return Ventana(horas[0].inicio, horas[-1].inicio + HORA, (min(delta), max(delta)), (min(viento), max(viento)), rafaga,
                   tuple(f"Ráfagas de hasta {rafaga:.0f} km/h." if a == "rafagas" else a for a in avisos))


def _mejor(horas: list[_Hora]) -> tuple[Ventana | None, str | None]:
    sirven = [h for h in horas if not h.motivos]
    grupos = _seguidas([h for h in sirven if not h.avisos]) or _seguidas(sirven)
    if grupos:
        return _armar(max(grupos, key=len)), None            # a igual largo, la primera
    if sirven:
        return None, f"no hay {MINIMO_HORAS} horas seguidas que sirvan"
    motivos = Counter(m for h in horas for m in h.motivos)
    return None, _MOTIVOS[motivos.most_common(1)[0][0]] if motivos else "no quedan horas en ese plazo"


def calcular(tiempo: Tiempo, ahora: datetime) -> Ventanas:
    """La mejor de día y la mejor de noche, desde la próxima hora en punto."""
    ahora = ahora.astimezone(ZONA)
    primera = ahora.replace(minute=0, second=0, microsecond=0)
    if primera < ahora:
        primera += HORA
    por_hora = {m.hora: m for m in tiempo.momentos}
    horas = [_evaluar(primera + HORA * n, por_hora, tiempo) for n in range(HORAS)]
    (dia, sin_dia), (noche, sin_noche) = (_mejor([h for h in horas if h.de_dia is d]) for d in (True, False))
    return Ventanas(dia, noche, sin_dia, sin_noche)
