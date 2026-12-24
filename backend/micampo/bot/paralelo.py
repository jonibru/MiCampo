"""Trabajo que corre mientras el worker sigue con el mensaje, para no hacer esperar a la persona."""
import threading
from collections.abc import Callable


class Tarea:
    """Una función que empieza a correr en otro hilo apenas se la crea. No impide que el servicio se apague. No tiene
    que usar la base: cada hilo del worker cuenta con una sola conexión (micampo.bot.worker.HILOS)."""

    def __init__(self, nombre: str, funcion: Callable, *args, **kwargs):
        self._valor = None
        self._falla: Exception | None = None

        def correr() -> None:
            try:
                self._valor = funcion(*args, **kwargs)
            except Exception as e:  # noqa: BLE001 - la recibe quien pide el resultado
                self._falla = e

        self._hilo = threading.Thread(target=correr, name=nombre, daemon=True)
        self._hilo.start()

    def resultado(self):
        """Espera a que termine y devuelve lo que dio la función. Si falló, levanta la misma excepción."""
        self._hilo.join()
        if self._falla is not None:
            raise self._falla
        return self._valor
