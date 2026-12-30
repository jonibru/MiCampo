"""Una respuesta de WeatherAPI armada a mano, con la forma que documenta, y una red falsa."""
import io
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

# Punto cargado, el que se manda (un decimal) y la zona horaria con la que contesta.
LUGARES = {"Salta": (("-24.78921", "-65.41032"), "-24.8,-65.4", "America/Argentina/Salta"),
           "Jujuy": (("-24.18583", "-65.29954"), "-24.2,-65.3", "America/Argentina/Jujuy"),
           "Formosa": (("-26.17753", "-58.17814"), "-26.2,-58.2", "America/Argentina/Cordoba"),
           "Chaco": (("-27.21438", "-61.18795"), "-27.2,-61.2", "America/Argentina/Cordoba"),
           "Tucumán": (("-26.80829", "-65.21759"), "-26.8,-65.2", "America/Argentina/Tucuman"),
           "Santiago del Estero": (("-27.79511", "-64.26149"), "-27.8,-64.3", "America/Argentina/Cordoba"),
           "Corrientes": (("-29.18190", "-58.07890"), "-29.2,-58.1", "America/Argentina/Cordoba"),
           "Misiones": (("-27.48710", "-55.11990"), "-27.5,-55.1", "America/Argentina/Cordoba"),
           "Santa Fe": (("-31.25030", "-61.48670"), "-31.3,-61.5", "America/Argentina/Cordoba"),
           "Córdoba": (("-33.12320", "-64.34930"), "-33.1,-64.3", "America/Argentina/Cordoba"),
           "Entre Ríos": (("-33.00940", "-58.51720"), "-33.0,-58.5", "America/Argentina/Cordoba"),
           "Buenos Aires": (("-33.88950", "-60.57360"), "-33.9,-60.6", "America/Argentina/Buenos_Aires"),
           "La Pampa": (("-35.65660", "-63.75680"), "-35.7,-63.8", "America/Argentina/Salta")}


def respuesta(zona="America/Argentina/Salta", desde=date(2026, 12, 3), dias=3, **hora):
    """3 días iguales; el viento más fuerte, a las 15, del sudoeste. `hora` pisa ese dato en todas las horas."""
    def una(dia, n):
        cuando = datetime(dia.year, dia.month, dia.day, n, tzinfo=ZoneInfo(zona))
        viento = 22.3 if n == 15 else 10.1
        return {"time_epoch": int(cuando.timestamp()), "time": f"{dia} {n:02}:00", "temp_c": 25.0, "humidity": 60, "wind_kph": viento,
                "gust_kph": viento + 15.4, "wind_dir": "SW" if n == 15 else "N", "precip_mm": 0.0, "chance_of_rain": 0,
                "cloud": 25, "is_day": int(6 <= n < 20), "condition": {"code": 1000}} | hora
    fechas = [desde + timedelta(days=n) for n in range(dias)]
    return {"location": {"name": "x", "tz_id": zona}, "forecast": {"forecastday": [{
        "date": str(d), "day": {"maxtemp_c": 34.4, "mintemp_c": 20.6, "maxwind_kph": 22.3, "totalprecip_mm": 12.44, "daily_chance_of_rain": 80,
                                 "condition": {"code": 1183}},
        "astro": {"sunrise": "05:40 AM", "sunset": "07:58 PM"}, "hour": [una(d, n) for n in range(24)]} for d in fechas]}}


class Red:
    """Contesta lo que se le da, en orden: un cuerpo o una excepción."""

    def __init__(self, *respuestas):
        self.respuestas, self.urls, self.esperas = list(respuestas), [], []

    def __call__(self, url, timeout):
        self.urls.append(url)
        self.esperas.append(timeout)
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r if isinstance(r, bytes) else json.dumps(r).encode())
