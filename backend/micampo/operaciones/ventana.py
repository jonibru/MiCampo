"""Cuándo conviene pulverizar con mosquito en las próximas 48 horas (RF-46, pedidos del 29 y 30/12/2026).

Reglas fijas sobre el pronóstico por hora (micampo/pronostico.py), sin modelo de lenguaje: con los mismos datos, siempre
da lo mismo. Es una ayuda para planificar, no un permiso para aplicar: quien aplica mide en el lote y sigue el marbete.

Una hora sirve si las condiciones valen cuando empieza y cuando termina:
  * Delta T (temperatura menos bulbo húmedo) de 2 a 8; de 8 a 10, con cuidado.
  * Viento de 5 a 15 km/h; de 15 a 20, con antideriva. Con ráfagas de más de 25, se avisa.
  * Sin lluvia probable en esa hora ni en las 6 siguientes.
  * De noche y a menos de 2 horas de la salida o la puesta del sol puede haber inversión térmica: se pide viento de 11
    km/h o más y se avisa siempre.
Con esas horas se arman tramos de 2 a 6 horas, día por día, empezando por hoy:
  * De día, hasta dos. Primero las horas buenas; si no hay, las que piden cuidado. De unas horas seguidas sale un solo tramo,
    las primeras 6: dos tramos están siempre separados por 3 horas o más, para no decir «de 8 a 12 y de 13 a 17».
  * Uno que no llega a 6 puede seguir a la tardecita, si lo único que cambia es la inversión térmica: se dice desde qué hora.
  * De noche, uno por día y por noche, el más largo, también a 3 horas o más de todos los demás: hay productos que van mejor
    sin sol y eso lo decide la persona. Si el viento afloja una hora en el medio, no son dos.
Ningún tramo termina después de las 48 horas contadas desde ahora, no desde la próxima hora en punto. Una hora sin datos no
sirve: no se adivina. El pronóstico llega hasta el final de pasado mañana y hay que ver las 6 horas de después: a partir de
las 17 se mira un poco menos de 48 horas, y se dice hasta cuándo (`alcance`).
"""
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from micampo.fechas import NOMBRES_DIA, ZONA
from micampo.pronostico import Momento, Tiempo

PLAZO = timedelta(hours=48)               # desde ahora, con los minutos
HORAS = PLAZO // timedelta(hours=1)
HORAS_SIN_LLUVIA = 6
MINIMO_HORAS, MAXIMO_HORAS = 2, 6        # de cada tramo
SEPARACION = timedelta(hours=3)          # entre dos tramos: con menos, en los hechos es uno solo
TRAMOS_DE_DIA = 2                        # por día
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
INVERSION_DESDE = "Desde las {hora} h puede haber inversión térmica: fijate que el aire se siga moviendo."
DELTA_ALTO = "Delta T de más de 8: la gota se evapora rápido, conviene gota gruesa."
RAFAGAS = "Ráfagas de más de 25 km/h."
SIN_LLUVIA = f"Sin lluvia probable en esas horas ni en las {HORAS_SIN_LLUVIA} siguientes."
ALCANCE = "Por ahora el pronóstico alcanza para mirar hasta las {hora} h del {dia}."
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
    temperatura: tuple[float, ...]
    humedad: tuple[float, ...]
    delta: tuple[float, ...]
    viento: tuple[float, ...]
    rafaga: float
    motivos: tuple[str, ...]             # por qué no sirve; vacío: sirve
    avisos: tuple[str, ...]              # qué cuidar; vacío: es buena


def nombre_dia(d: date) -> str:
    """Con el día y la fecha, nunca «mañana»: el texto se puede leer o reenviar otro día."""
    return f"{NOMBRES_DIA[d.weekday()]} {d.day}/{d.month}"


def rango(par: tuple[float, float]) -> str:
    """«8 a 14», o «8» si redondeados dan lo mismo."""
    a, b = (str(round(v)) for v in par)         # round: sin «-0»
    return a if a == b else f"{a} a {b}"


@dataclass(frozen=True)
class Tramo:
    desde: datetime
    hasta: datetime
    de_noche: bool                       # de noche o cerca del amanecer y el atardecer, desde que arranca
    temperatura: tuple[float, float]     # la más baja y la más alta; igual los que siguen
    humedad: tuple[float, float]
    delta_t: tuple[float, float]
    viento: tuple[float, float]
    rafaga: float
    avisos: tuple[str, ...]              # vacío: bueno
    poco_sol_desde: datetime | None = None           # desde cuándo puede haber inversión térmica; None: en todo el tramo hay sol

    @property
    def horario(self) -> str:
        """«de 8 a 12 h»; si pasa la medianoche, «de 21 a 3 h del viernes 4/12»."""
        if self.hasta.date() == self.desde.date():
            return f"de {self.desde.hour} a {self.hasta.hour} h"
        if self.hasta.hour == 0:
            return f"de {self.desde.hour} a 24 h"
        return f"de {self.desde.hour} a {self.hasta.hour} h del {nombre_dia(self.hasta)}"

    @property
    def resumen(self) -> str:
        """«Delta T de 3 a 7, viento de 8 a 14 km/h, ráfagas de hasta 17.»"""
        return f"Delta T de {rango(self.delta_t)}, viento de {rango(self.viento)} km/h, ráfagas de hasta {self.rafaga:.0f}."


@dataclass(frozen=True)
class DiaVentana:
    fecha: date
    tramos: tuple[Tramo, ...]            # por hora
    motivo: str | None                   # por qué no hay ninguno de día; None: hay, o ya no quedan horas de día

    @property
    def nombre(self) -> str:
        return nombre_dia(self.fecha)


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
        return _Hora(inicio, de_dia, (), (), (), (), 0, ("sin_datos",), ())
    delta = tuple(delta_t(m.temperatura, m.humedad) for m in puntas)
    viento, rafaga = tuple(m.viento for m in puntas), max(m.rafaga for m in puntas)
    motivos = [m for m, pasa in (
        ("lluvia", any(map(_llueve, siguientes))), ("viento_alto", max(viento) > VIENTO[2]),
        ("viento_bajo", min(viento) < (VIENTO[0] if de_dia else VIENTO_NOCHE)), ("delta_alto", max(delta) > DELTA_T[2]),
        ("delta_bajo", min(delta) < DELTA_T[0])) if pasa]
    avisos = [a for a, pasa in (
        (INVERSION, not de_dia), (ANTIDERIVA, max(viento) > VIENTO[1]), (DELTA_ALTO, max(delta) > DELTA_T[1]),
        (RAFAGAS, rafaga > RAFAGA)) if pasa]
    temperatura, humedad = tuple(m.temperatura for m in puntas), tuple(m.humedad for m in puntas)
    return _Hora(inicio, de_dia, temperatura, humedad, delta, viento, rafaga, tuple(motivos), tuple(avisos))


def _seguidas(horas: list[_Hora]) -> list[list[_Hora]]:
    grupos: list[list[_Hora]] = []
    for h in horas:
        if grupos and grupos[-1][-1].inicio + HORA == h.inicio:
            grupos[-1].append(h)
        else:
            grupos.append([h])
    return [g for g in grupos if len(g) >= MINIMO_HORAS]


def _armar(horas: list[_Hora]) -> Tramo:
    rangos = [(min(v := [x for h in horas for x in getattr(h, que)]), max(v)) for que in ("temperatura", "humedad", "delta", "viento")]
    rafaga = max(h.rafaga for h in horas)
    avisos = list(dict.fromkeys(a for h in horas for a in h.avisos))
    poco_sol = next((h.inicio for h in horas if not h.de_dia), None)
    if poco_sol and horas[0].de_dia:
        avisos[avisos.index(INVERSION)] = INVERSION_DESDE.format(hora=poco_sol.hour)
    return Tramo(horas[0].inicio, horas[-1].inicio + HORA, not horas[0].de_dia, *rangos, rafaga, tuple(avisos), poco_sol)


def _lejos(horas: list[_Hora], otras: list[_Hora]) -> bool:
    return horas[0].inicio - otras[-1].inicio - HORA >= SEPARACION or otras[0].inicio - horas[-1].inicio - HORA >= SEPARACION


def _elegir(grupos: list[list[_Hora]], cuantos: int) -> list[list[_Hora]]:
    """Los más largos (a igual largo, el primero), a 3 horas o más uno del otro."""
    elegidos: list[list[_Hora]] = []
    for g in sorted((g[:MAXIMO_HORAS] for g in grupos), key=len, reverse=True):
        if len(elegidos) < cuantos and all(_lejos(g, e) for e in elegidos):
            elegidos.append(g)
    return elegidos


def _noche(h: _Hora) -> date:
    """De qué noche es: la que empieza ese día, hasta el mediodía siguiente."""
    return (h.inicio - timedelta(hours=12)).date()


def _elegir_noches(grupos: list[list[_Hora]]) -> list[list[_Hora]]:
    """Los más largos (a igual largo, el primero): uno por día y uno por noche, a 3 horas o más uno del otro."""
    elegidos: list[list[_Hora]] = []
    for g in sorted((g[:MAXIMO_HORAS] for g in grupos), key=len, reverse=True):
        if all(_lejos(g, e) and _noche(g[0]) != _noche(e[0]) and g[0].inicio.date() != e[0].inicio.date() for e in elegidos):
            elegidos.append(g)
    return elegidos


def _seguir(tramo: list[_Hora], por_inicio: dict[datetime, _Hora]) -> list[_Hora]:
    """El tramo de día con las horas de la tardecita que sigan igual de bien, salvo por la inversión térmica."""
    tramo = list(tramo)
    while (len(tramo) < MAXIMO_HORAS and (h := por_inicio.get(tramo[-1].inicio + HORA)) and not h.de_dia and not h.motivos
           and set(h.avisos) <= {INVERSION, *tramo[0].avisos}):
        tramo.append(h)
    return tramo


def _motivo(horas: list[_Hora]) -> str:
    if any(not h.motivos for h in horas):
        return f"no hay {MINIMO_HORAS} horas seguidas que sirvan"
    return _MOTIVOS[Counter(m for h in horas for m in h.motivos).most_common(1)[0][0]]


def _ultima(tiempo: Tiempo) -> datetime:
    """La última hora con las 6 de después a la vista."""
    return max(m.hora for m in tiempo.momentos) - HORA * (HORAS_SIN_LLUVIA + 1)


def alcance(tiempo: Tiempo, ahora: datetime) -> str | None:
    """Hasta cuándo se pudo mirar, si el pronóstico no llega a las 48 horas."""
    fin = _ultima(tiempo) + HORA
    if fin + HORA > ahora + PLAZO:
        return None
    return ALCANCE.format(hora=fin.hour, dia=nombre_dia(fin))


def calcular(tiempo: Tiempo, ahora: datetime) -> tuple[DiaVentana, ...]:
    """Los tramos de cada día, desde la próxima hora en punto. El día en que termina el plazo va solo si tiene alguno."""
    ahora = ahora.astimezone(ZONA)
    primera = ahora.replace(minute=0, second=0, microsecond=0)
    if primera < ahora:
        primera += HORA
    por_hora = {m.hora: m for m in tiempo.momentos}
    ultima = min(_ultima(tiempo), ahora + PLAZO - HORA)
    inicios = [i for n in range(HORAS) if (i := primera + HORA * n) <= ultima]
    horas = [_evaluar(i, por_hora, tiempo) for i in inicios]
    por_inicio = {h.inicio: h for h in horas}
    fechas = list(dict.fromkeys(i.date() for i in inicios))

    de_dia: list[list[_Hora]] = []
    for f in fechas:
        sirven = [h for h in horas if h.inicio.date() == f and h.de_dia and not h.motivos]
        grupos = _seguidas([h for h in sirven if not h.avisos]) or _seguidas(sirven)
        de_dia += [_seguir(t, por_inicio) for t in _elegir(grupos, TRAMOS_DE_DIA)]

    # Las horas de noche que quedan a 3 o más de los tramos de día. Si uno siguió a la tardecita, esa noche ya está dicha.
    noches = [g for g in _seguidas([h for h in horas if not h.de_dia and not h.motivos])
              if not any(h in t for t in de_dia for h in g)]
    libres = [h for g in noches for h in g if all(_lejos([h], t) for t in de_dia)]
    de_noche = _elegir_noches(_seguidas(libres))

    salida = []
    for n, f in enumerate(fechas):
        tramos = tuple(_armar(t) for t in sorted(de_dia + de_noche, key=lambda t: t[0].inicio) if t[0].inicio.date() == f)
        con_sol = [h for h in horas if h.inicio.date() == f and h.de_dia]
        motivo = _motivo(con_sol) if len(con_sol) >= MINIMO_HORAS and all(t.de_noche for t in tramos) else None
        if tramos or (motivo and n < 2):
            salida.append(DiaVentana(f, tramos, motivo))
    return tuple(salida)
