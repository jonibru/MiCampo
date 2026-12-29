"""El cliente de Open-Meteo, sin salir a la red."""
import io
import json
import logging
import urllib.error
import urllib.parse
from decimal import Decimal

import pytest
from clima import a_las
from micampo.pronostico import OpenMeteo, PronosticoNoDisponible

PUNTO = Decimal("-33.12345"), Decimal("-61.98765")


def respuesta(**cambios):
    horas = {"time": ["2026-12-03T00:00", "2026-12-03T01:00"], "temperature_2m": [20.1, 19], "relative_humidity_2m": [60, 61],
             "wind_speed_10m": [10.2, 9], "wind_gusts_10m": [20, 21.5], "precipitation": [0, 0.4], "precipitation_probability": [5, None]}
    return {"hourly": horas | cambios, "daily": {"time": ["2026-12-03"], "sunrise": ["2026-12-03T05:40"], "sunset": ["2026-12-03T19:58"]}}


class Red:
    def __init__(self, *respuestas):
        self.respuestas, self.urls = list(respuestas), []

    def __call__(self, url, timeout):
        self.urls.append(url)
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r if isinstance(r, bytes) else json.dumps(r).encode())


def test_lee_las_horas_en_la_hora_de_argentina_y_manda_solo_el_punto_redondeado():
    red = Red(respuesta())
    t = OpenMeteo(abrir=red).tiempo(*PUNTO)
    assert [m.hora for m in t.momentos] == [a_las(0), a_las(1)]
    assert (t.momentos[1].lluvia, t.momentos[1].rafaga, t.momentos[1].prob_lluvia) == (0.4, 21.5, None)
    assert t.sol[0][0].isoformat() == "2026-12-03T05:40:00-03:00"
    partes = urllib.parse.urlsplit(red.urls[0])
    datos = dict(urllib.parse.parse_qsl(partes.query))
    assert partes.hostname == "api.open-meteo.com" and "apikey" not in datos
    assert (datos["latitude"], datos["longitude"]) == ("-33.12", "-61.99")
    assert (datos["timezone"], datos["wind_speed_unit"]) == ("America/Argentina/Buenos_Aires", "kmh")


def test_con_la_clave_usa_el_servicio_pago():
    red = Red(respuesta())
    OpenMeteo("secreta", abrir=red).tiempo(*PUNTO)
    assert red.urls[0].startswith("https://customer-api.open-meteo.com/") and "apikey=secreta" in red.urls[0]


def test_se_recuerda_una_hora():
    reloj, red = [1000.0], Red(respuesta(), respuesta())
    p = OpenMeteo(reloj=lambda: reloj[0], abrir=red)
    p.tiempo(*PUNTO)
    reloj[0] += 3599
    p.tiempo(PUNTO[0] + Decimal("0.001"), PUNTO[1])                  # cae en el mismo cuadro
    assert len(red.urls) == 1
    reloj[0] += 2
    p.tiempo(*PUNTO)
    assert len(red.urls) == 2


@pytest.mark.parametrize("falla", [
    urllib.error.HTTPError("https://x/?apikey=secreta", 429, "demasiados", {}, None), TimeoutError(), b"<html>", {"error": True},
    respuesta(temperature_2m=[1]), respuesta(wind_speed_10m=["10", 3]), respuesta(time=["ayer", "hoy"]), [], respuesta() | {"daily": None}])
def test_una_falla_no_rompe_ni_se_repite_enseguida_ni_deja_la_clave_en_el_log(falla, caplog):
    reloj, red = [1000.0], Red(falla, respuesta())
    p = OpenMeteo("secreta", reloj=lambda: reloj[0], abrir=red)
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            with pytest.raises(PronosticoNoDisponible):
                p.tiempo(*PUNTO)
    assert len(red.urls) == 1 and "secreta" not in caplog.text and "33.12" not in caplog.text
    reloj[0] += 61
    assert p.tiempo(*PUNTO).momentos
