"""El pronóstico del tiempo, por hora, cada 3 horas y por día (RF-46, pedidos del 29 y 30/12/2026): lo usan la ventana para
pulverizar y el pronóstico de cada campo y de cada zona de lluvia.

Sale de WeatherAPI.com, detrás de `Pronostico`: se puede cambiar sin tocar el resto. Sus términos piden nombrar la fuente y
avisar que puede fallar (FUENTE y AVISO), y no dejan usar un pronóstico guardado de más de 24 horas (VENCE).

Al servicio va solo el punto, redondeado a un decimal (unos 10 km): ni el campo ni el establecimiento. Los campos cercanos
comparten el pedido. Lo que trae se recuerda en memoria: no es un dato de la persona y, si se pierde, se vuelve a pedir.
"""
import http.client
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Protocol
from zoneinfo import ZoneInfo

from micampo.fechas import ZONA, ahora

log = logging.getLogger(__name__)

DIRECCION = "https://api.weatherapi.com/v1/forecast.json"
FUENTE = {"nombre": "WeatherAPI.com", "url": "https://www.weatherapi.com/"}
AVISO = ("Es un pronóstico general y puede fallar en tu campo. No lo uses como única base para decisiones de seguridad: "
         "consultá también al Servicio Meteorológico Nacional.")

DIAS = 3                                   # hoy y dos más: lo que da el plan gratuito
VALIDEZ = timedelta(minutes=60)            # hasta cuándo no se vuelve a pedir (PRONOSTICO_MINUTOS)
VENCE = timedelta(hours=24)                # después no se puede mostrar ni como desactualizado
HORAS_FRANJA = 3                           # bloques fijos: de 0 a 3, de 3 a 6 y así hasta las 24
ESPERA_FALLA = timedelta(minutes=1)        # con el servicio caído no se espera en cada pedido
ESPERA_CUENTA = timedelta(minutes=15)      # clave rechazada o cupo agotado: no se arregla solo en un minuto
ESPERA_REINTENTO = 1.0                     # segundos, si el servicio no dice cuántos
MAXIMO_REINTENTO = 5.0                     # si pide esperar más, no se reintenta
MAXIMO_POR_DIA = 3000                      # pedidos entre todos: 31 días así entran en los 100.000 del plan gratuito
RECORDADOS = 500
_RUMBOS = {"N": "N", "NNE": "NNE", "NE": "NE", "ENE": "ENE", "E": "E", "ESE": "ESE", "SE": "SE", "SSE": "SSE", "S": "S",
           "SSW": "SSO", "SW": "SO", "WSW": "OSO", "W": "O", "WNW": "ONO", "NW": "NO", "NNW": "NNO"}

# Qué se dibuja con cada condición de WeatherAPI, de día y de noche. Los códigos son los de
# https://www.weatherapi.com/docs/weather_conditions.json (30/12/2026: son 60). La niebla va como nublado y el aguanieve como
# lluvia. Quedan afuera, sin dibujo, el humo y el polvo (1012 a 1048, salvo la neblina, 1030) y la nieve: no hay uno que los
# muestre sin engañar. Un código que no está tampoco se dibuja.
_CIELOS = {codigo: dibujos for dibujos, codigos in (
    (("sol", "luna"), (1000,)),
    (("solnube", "nubenoche"), (1003,)),
    (("nube", "nubenoche"), (1006, 1009, 1030, 1135, 1147)),
    (("lluvia", "lluvia"), (1063, 1069, 1072, 1150, 1153, 1168, 1171, 1180, 1183, 1186, 1189, 1192, 1195, 1198, 1201, 1204, 1207, 1237,
                            1240, 1243, 1246, 1249, 1252, 1261, 1264)),
    (("tormenta", "tormenta"), (1087, 1273, 1276, 1279, 1282))) for codigo in codigos}
_DE_DIA = {"luna": "sol", "nubenoche": "solnube"}              # el mismo cielo, para el resumen de un día
_SEVERIDAD = {"sol": 0, "luna": 0, "solnube": 1, "nubenoche": 1, "nube": 2, "lluvia": 3, "tormenta": 4}


class PronosticoNoDisponible(Exception):
    """El servicio no contestó, o contestó algo que no se entiende."""


@dataclass(frozen=True)
class Momento:
    """El tiempo a una hora en punto. None: no vino, o vino un valor imposible."""
    hora: datetime
    temperatura: float | None        # °C
    humedad: float | None            # %
    viento: float | None             # km/h, a 10 m
    rafaga: float | None             # km/h
    lluvia: float | None             # mm
    prob_lluvia: float | None        # %
    viento_direccion: str | None = None              # de dónde viene, en español («SO»)
    nubes: float | None = None                       # % de cielo tapado
    cielo: str | None = None                         # el dibujo (_CIELOS)


@dataclass(frozen=True)
class Franja:
    """El resumen de 3 horas. None: a alguna de las 3 le falta ese dato."""
    desde: datetime
    hasta: datetime
    lluvia: float | None             # mm, la suma
    prob_lluvia: float | None        # %, la más alta
    viento_max: float | None         # km/h
    rafaga_max: float | None         # km/h
    viento_direccion: str | None     # a la hora de más viento
    temp_min: float | None           # °C
    temp_max: float | None
    humedad_min: float | None = None                 # %
    humedad_max: float | None = None
    cielo: str | None = None                         # el más severo
    horas: tuple[Momento, ...] = ()                  # las 3; vacío si falta alguna


@dataclass(frozen=True)
class Dia:
    fecha: date
    lluvia: float | None             # mm
    prob_lluvia: float | None        # %
    viento_max: float | None         # km/h
    rafaga_max: float | None         # km/h
    viento_direccion: str | None     # de dónde viene a la hora de más viento, en español («SO»)
    temp_min: float | None           # °C
    temp_max: float | None
    cielo: str | None = None
    cielo_noche: str | None = None                   # desde que se pone el sol
    horas_sol: int | None = None                     # estimadas (_horas_sol)
    prob_lluvia_parcial: bool = False                 # faltan datos para estimar la probabilidad de todo el día


@dataclass(frozen=True)
class Tiempo:
    momentos: tuple[Momento, ...]
    sol: tuple[tuple[datetime, datetime], ...]       # salida y puesta de cada día
    dias: tuple[Dia, ...] = ()
    actualizado_en: datetime | None = None           # cuándo lo trajimos nosotros
    desactualizado: bool = False


class Pronostico(Protocol):
    def tiempo(self, latitud: Decimal, longitud: Decimal, viejo: bool = False) -> Tiempo:
        """El pronóstico de ese punto. Con `viejo`, si no se puede traer sirve el último de menos de 24 horas, marcado
        como desactualizado. PronosticoNoDisponible si no hay."""
        ...


@dataclass
class _Recordado:
    tiempo: Tiempo | None = None
    no_antes: datetime | None = None                 # después de una falla
    candado: threading.Lock = field(default_factory=threading.Lock)      # un solo pedido a la vez por punto


class WeatherApi:
    def __init__(self, clave: str, validez: timedelta = VALIDEZ, espera: float = 5.0, reloj: Callable[[], datetime] = ahora,
                 abrir=urllib.request.urlopen, dormir: Callable[[float], None] = time.sleep, maximo: int = MAXIMO_POR_DIA):
        self._clave, self._validez, self._espera = clave, validez, espera
        self._reloj, self._abrir, self._dormir = reloj, abrir, dormir
        self._recordados: dict[tuple[Decimal, Decimal], _Recordado] = {}
        self._pausa_hasta: datetime | None = None    # de toda la cuenta
        self._maximo, self._dia, self._pedidos = maximo, None, 0         # los de hoy, entre todos
        self._candado = threading.Lock()

    def tiempo(self, latitud: Decimal, longitud: Decimal, viejo: bool = False) -> Tiempo:
        punto = round(latitud, 1), round(longitud, 1)
        r = self._recordado(punto)
        with r.candado:
            momento = self._reloj()
            if r.tiempo and momento - r.tiempo.actualizado_en < self._validez:
                return r.tiempo
            if all(hasta is None or momento >= hasta for hasta in (r.no_antes, self._pausa_hasta)):
                nuevo = self._traer(punto)
                momento = self._reloj()
                if nuevo:
                    r.tiempo, r.no_antes = replace(nuevo, actualizado_en=momento), None
                    return r.tiempo
                r.no_antes = momento + ESPERA_FALLA
            if viejo and r.tiempo and momento - r.tiempo.actualizado_en < VENCE:
                return replace(r.tiempo, desactualizado=True)
        raise PronosticoNoDisponible()

    def _recordado(self, punto: tuple[Decimal, Decimal]) -> _Recordado:
        limite = self._reloj() - VENCE
        with self._candado:
            for p in [p for p, r in self._recordados.items() if (t := r.tiempo) and t.actualizado_en <= limite]:
                del self._recordados[p]
            r = self._recordados.setdefault(punto, _Recordado())
            while len(self._recordados) > RECORDADOS:                    # salen los más viejos
                del self._recordados[next(iter(self._recordados))]
            return r

    def _cabe(self) -> bool:
        """Cuenta un pedido más, si no se llegó al tope del día (de la Argentina)."""
        with self._candado:
            hoy = self._reloj().astimezone(ZONA).date()
            if hoy != self._dia:
                self._dia, self._pedidos = hoy, 0
            self._pedidos += 1
            if self._pedidos == self._maximo + 1:
                log.error("se llegó al tope del día de pedidos a WeatherAPI (%s): no se pide más hasta mañana", self._maximo)
            return self._pedidos <= self._maximo

    def _traer(self, punto: tuple[Decimal, Decimal]) -> Tiempo | None:
        """None si no se pudo. Un solo reintento, y solo ante 429 o 5xx: si no contesta, ya se esperó bastante.
        En el registro nunca van la dirección ni el error entero: la dirección lleva la clave."""
        if not self._cabe():
            return None
        for reintento in (False, True):
            try:
                return leer(self._pedir(*punto))
            except urllib.error.HTTPError as e:
                estado, codigo, pide = e.code, _codigo(e), _segundos((e.headers or {}).get("Retry-After"))
            except (OSError, http.client.HTTPException) as e:
                log.warning("no se pudo traer el pronóstico: %s", type(e).__name__)
                return None
            except (ValueError, LookupError, TypeError, AttributeError, OverflowError) as e:
                log.warning("el pronóstico vino con otra forma: %s", type(e).__name__)
                return None
            log.warning("no se pudo traer el pronóstico: HTTP %s, código %s", estado, codigo)
            if estado in (401, 403):
                log.error("WeatherAPI rechaza la cuenta (HTTP %s, código %s): revisar la clave y el cupo del mes", estado, codigo)
                self._pausa_hasta = self._reloj() + ESPERA_CUENTA
                return None
            if reintento or not (estado == 429 or estado >= 500) or pide > MAXIMO_REINTENTO or not self._cabe():
                return None
            self._dormir(pide)
        return None

    def _pedir(self, latitud: Decimal, longitud: Decimal) -> dict:
        datos = {"key": self._clave, "q": f"{latitud},{longitud}", "days": DIAS, "aqi": "no", "alerts": "no"}
        with self._abrir(f"{DIRECCION}?{urllib.parse.urlencode(datos)}", timeout=self._espera) as r:
            return json.loads(r.read())


def _codigo(e: urllib.error.HTTPError) -> int | None:
    """El código propio de WeatherAPI (2007: se acabó el cupo del mes)."""
    try:
        return int(json.loads(e.read(10_000))["error"]["code"])
    except Exception:  # noqa: BLE001  es solo para el registro
        return None


def _segundos(texto: str | None) -> float:
    """Retry-After. Sin él, o si viene como fecha, la espera de siempre."""
    return float(texto) if texto and texto.isascii() and texto.isdigit() else ESPERA_REINTENTO


def _numero(datos: dict, clave: str, minimo: float, maximo: float) -> float | None:
    """None si no vino o es imposible: nunca se toma como 0. ValueError si no es un número."""
    valor = datos.get(clave)
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValueError("un dato no es un número")
    return float(valor) if minimo <= valor <= maximo else None


def _momento(h: dict) -> Momento:
    # Con time_epoch y no con el texto: cerca de Bolivia la hora local del punto puede ser otra.
    return Momento(datetime.fromtimestamp(h["time_epoch"], ZONA), _numero(h, "temp_c", -60, 60), _numero(h, "humidity", 0, 100),
                   _numero(h, "wind_kph", 0, 400), _numero(h, "gust_kph", 0, 400), _numero(h, "precip_mm", 0, 2000),
                   _numero(h, "chance_of_rain", 0, 100), _RUMBOS.get(h.get("wind_dir")),
                   _numero(h, "cloud", 0, 100), _cielo(h, h.get("is_day")))


def _cielo(datos: dict, de_dia: object) -> str | None:
    """El dibujo de esa condición. None si no vino, si no se sabe si es de día o si el código no está en la tabla."""
    condicion = datos.get("condition")
    codigo = condicion.get("code") if isinstance(condicion, dict) else None
    dibujos = _CIELOS.get(codigo) if isinstance(codigo, int) else None
    return dibujos[0 if de_dia else 1] if dibujos and de_dia in (0, 1) else None


def _mas_severo(cielos: list[str | None]) -> str | None:
    """A igual severidad, el de la primera hora."""
    return _de_todas(lambda todos: max(todos, key=_SEVERIDAD.__getitem__), cielos)


def _horas_sol(momentos: list[Momento], sale: datetime, pone: datetime) -> int | None:
    """Estimación nuestra, no un dato del servicio: cada hora entre la salida y la puesta suma lo que no tapan las nubes, y las
    de los bordes, solo su parte. None si a alguna le falta la nubosidad."""
    por_hora = {m.hora: m.nubes for m in momentos}
    hora, total = sale.replace(minute=0, second=0), 0.0
    while hora < pone:
        nubes = por_hora.get(hora)
        if nubes is None:
            return None
        fin = hora + timedelta(hours=1)
        total += (min(fin, pone) - max(hora, sale)) / timedelta(hours=1) * (1 - nubes / 100)
        hora = fin
    return round(total)


def _de_todas(cuenta: Callable, valores: list[float | None]) -> float | None:
    """None si a alguna hora le falta el dato: nunca se muestra uno parcial."""
    return cuenta(valores) if valores and None not in valores else None


def _rumbo(momentos: list[Momento]) -> str | None:
    """De dónde viene el viento a la hora en que es más fuerte."""
    vientos = [m.viento for m in momentos]
    fuerte = _de_todas(max, vientos)
    return None if fuerte is None else momentos[vientos.index(fuerte)].viento_direccion


def _medianoche(dia: date, zona: ZoneInfo) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=zona)


def horas_del_dia(momentos: Iterable[Momento], fecha: date) -> list[Momento]:
    """Las horas en punto disponibles de ese día argentino, ordenadas y sin contar repetidas."""
    por_hora = {m.hora: m for m in momentos}
    medianoche = _medianoche(fecha, ZONA)
    return [m for n in range(24) if (m := por_hora.get(medianoche + timedelta(hours=n))) is not None]


def _dia(d: dict, momentos: list[Momento], zona: ZoneInfo) -> Dia:
    """El resumen de un día de la Argentina. La ráfaga máxima y la dirección no vienen por día: salen de las horas, si están todas.

    El resumen del servicio es del día del punto. Si ahí es otra hora (cerca de Bolivia), ese día no es el de la Argentina, y
    los milímetros y lo demás salen de las horas: si no, la lluvia de las 23 de allá, que acá es de las 0 del día siguiente, iría al día equivocado."""
    dia, fecha = d["day"], date.fromisoformat(d["date"])
    horas = horas_del_dia(momentos, fecha)
    prob = _numero(dia, "daily_chance_of_rain", 0, 100)
    if any(_medianoche(f, zona) != _medianoche(f, ZONA) for f in (fecha, fecha + timedelta(days=1))):
        return _dia_de_las_horas(fecha, horas, prob)
    rafaga = _de_todas(max, [m.rafaga for m in horas]) if len(horas) == 24 else None
    rumbo = _rumbo(horas) if len(horas) == 24 else None
    return Dia(fecha, _numero(dia, "totalprecip_mm", 0, 2000), prob,
               _numero(dia, "maxwind_kph", 0, 400), rafaga, rumbo,
               _numero(dia, "mintemp_c", -60, 60), _numero(dia, "maxtemp_c", -60, 60), _cielo(dia, 1))


def _dia_de_las_horas(fecha: date, horas: list[Momento], prob_del_servicio: float | None) -> Dia:
    """La lluvia nunca se subestima. La probabilidad de todo el día es más alta que la de cada hora: no se publica menos que la que
    da el servicio para esa fecha, aunque su día esté corrido. Si falta alguna hora no hay milímetros, ni un 0 %, ni un cielo sin
    lluvia: en esa hora puede llover."""
    probs = [m.prob_lluvia for m in horas if m.prob_lluvia is not None]
    prob = max([*probs, *([] if prob_del_servicio is None else [prob_del_servicio])], default=None)
    prob_parcial = len(probs) < 24
    if prob_parcial:
        prob = prob or None
    cielo = _mas_severo([_DE_DIA.get(m.cielo, m.cielo) for m in horas])
    if len(horas) < 24:
        cielo = cielo if cielo in ("lluvia", "tormenta") else None
        return Dia(fecha, None, prob, None, None, None, None, None, cielo, prob_lluvia_parcial=prob_parcial)
    lluvia = _de_todas(sum, [m.lluvia for m in horas])
    temperaturas = [m.temperatura for m in horas]
    return Dia(fecha, lluvia, prob, _de_todas(max, [m.viento for m in horas]), _de_todas(max, [m.rafaga for m in horas]), _rumbo(horas),
               _de_todas(min, temperaturas), _de_todas(max, temperaturas), cielo, prob_lluvia_parcial=prob_parcial)


def franjas(tiempo: Tiempo, ahora: datetime) -> list[Franja]:
    """Cada 3 horas de la Argentina, desde la que está en curso hasta el fin del último día."""
    por_hora = {m.hora: m for m in tiempo.momentos}
    salida = []
    for d in tiempo.dias:
        for n in range(0, 24, HORAS_FRANJA):
            desde = datetime(d.fecha.year, d.fecha.month, d.fecha.day, n, tzinfo=ZONA)
            hasta = desde + timedelta(hours=HORAS_FRANJA)
            if hasta <= ahora:
                continue
            horas = [por_hora.get(desde + timedelta(hours=h)) for h in range(HORAS_FRANJA)]
            if None in horas:
                salida.append(Franja(desde, hasta, *[None] * 7))
                continue
            temperaturas, humedades = [m.temperatura for m in horas], [m.humedad for m in horas]
            salida.append(Franja(desde, hasta, _de_todas(sum, [m.lluvia for m in horas]), _de_todas(max, [m.prob_lluvia for m in horas]),
                                 _de_todas(max, [m.viento for m in horas]), _de_todas(max, [m.rafaga for m in horas]), _rumbo(horas),
                                 _de_todas(min, temperaturas), _de_todas(max, temperaturas), _de_todas(min, humedades),
                                 _de_todas(max, humedades), _mas_severo([m.cielo for m in horas]), tuple(horas)))
    return salida


def leer(datos: dict) -> Tiempo:
    """La respuesta de WeatherAPI. ValueError, LookupError, TypeError, AttributeError u OverflowError si no tiene la forma
    esperada."""
    zona = ZoneInfo(datos["location"]["tz_id"])
    momentos, sol = [], []
    for d in datos["forecast"]["forecastday"]:
        momentos += [_momento(h) for h in d["hour"]]
        sol.append(tuple(datetime.strptime(f"{d['date']} {d['astro'][que]}", "%Y-%m-%d %I:%M %p").replace(tzinfo=zona).astimezone(ZONA)
                         for que in ("sunrise", "sunset")))
    if not momentos:
        raise ValueError("vino vacío")
    # Con todas las horas ya leídas: un día de acá puede tener horas de dos días de allá.
    dias = [_dia(d, momentos, zona) for d in datos["forecast"]["forecastday"]]
    for n, (sale, pone) in enumerate(sol):
        # La noche que empieza ese día: hasta que vuelve a salir el sol o hasta la última hora que haya.
        amanece = sol[n + 1][0] if n + 1 < len(sol) else datetime.max.replace(tzinfo=ZONA)
        noche = [m.cielo for m in momentos if pone <= m.hora < amanece]
        dias[n] = replace(dias[n], cielo_noche=_mas_severo(noche), horas_sol=_horas_sol(momentos, sale, pone))
    return Tiempo(tuple(momentos), tuple(sol), tuple(dias))
