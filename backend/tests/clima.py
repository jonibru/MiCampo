"""Un pronóstico armado a mano para los tests: 4 días iguales, con sol de 6 a 20, y lo que se cambie hora por hora."""
from dataclasses import replace
from datetime import datetime, timedelta

from micampo.fechas import ZONA
from micampo.pronostico import Momento, PronosticoNoDisponible, Tiempo

BASE = datetime(2026, 12, 3, tzinfo=ZONA)            # jueves


def a_las(hora, dia=3):
    return datetime(2026, 12, dia, tzinfo=ZONA) + timedelta(hours=hora)


def tiempo(cambios=None, **base):
    """`cambios`: {momento: {dato: valor}}. De base: Delta T de unos 5, viento de 10 y ráfagas de 15: todo el día es bueno."""
    comun = {"temperatura": 25.0, "humedad": 60.0, "viento": 10.0, "rafaga": 15.0, "lluvia": 0.0, "prob_lluvia": 0.0} | base
    momentos = [Momento(BASE + timedelta(hours=n), **comun) for n in range(96)]
    return Tiempo(tuple(replace(m, **(cambios or {}).get(m.hora, {})) for m in momentos),
                  tuple((BASE + timedelta(days=d, hours=6), BASE + timedelta(days=d, hours=20)) for d in range(4)))


class PronosticoFalso:
    def __init__(self, tiempo=None):
        self.dado = tiempo
        self.pedidos = []

    def tiempo(self, latitud, longitud, viejo=False):
        self.pedidos.append((str(latitud), str(longitud)))
        if self.dado is None:
            raise PronosticoNoDisponible()
        return self.dado
