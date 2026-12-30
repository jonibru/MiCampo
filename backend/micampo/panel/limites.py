"""Límites de la API (auditoría de seguridad del 14/12/2026; valores decididos por el equipo).

- LimitePedidos: hasta 300 pedidos por minuto por cuenta del panel (ventana deslizante). Eran 60, pero abrir Inicio ya
  hace 7 y usando la app rápido se llegaba (decisión del 28/12/2026). Es por cuenta y no por IP:
  así no se esquiva cambiando de IP y no depende de los encabezados del proxy. Vive en la memoria del proceso, que
  hoy es uno solo (--workers 1). Con varias instancias, cada una contaría aparte: habría que pasarlo a la base.
- Altas (RF-23): hasta 20 intentos cada 10 minutos entre todos, porque todavía no hay cuenta con la cual contar.
- Pronóstico (30/12/2026): hasta 60 consultas por hora por usuario, entre el de los campos y la ventana de las órdenes. El
  cupo de WeatherAPI es de todos: cambiando la ubicación de un campo, una sola cuenta lo podría gastar. El tope del
  día, entre todos, está en micampo/pronostico.py.
- LimiteCuerpo: ningún pedido trae un cuerpo de más de 1 MB (413), ni la API ni el webhook. Se corta apenas se pasa,
  aunque el pedido no declare su largo, para que nadie llene la memoria del servicio.
"""
import json
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Hashable

MAXIMO_PEDIDOS = 300
VENTANA_SEGUNDOS = 60
MAXIMO_ALTAS = 20
VENTANA_ALTAS = 600
MAXIMO_PRONOSTICO = 60
VENTANA_PRONOSTICO = 3600
MAXIMO_CUERPO = 1024 * 1024


class LimitePedidos:
    def __init__(self, maximo: int = MAXIMO_PEDIDOS, ventana: float = VENTANA_SEGUNDOS,
                 reloj: Callable[[], float] = time.monotonic):
        self.maximo, self.ventana, self._reloj = maximo, ventana, reloj
        self._pedidos: dict[Hashable, deque[float]] = {}
        self._candado = threading.Lock()

    def permitir(self, clave: Hashable) -> bool:
        """Anota el pedido y dice si entra en el límite. El que se pasa no se anota: no alarga la espera."""
        ahora = self._reloj()
        desde = ahora - self.ventana
        with self._candado:
            if len(self._pedidos) > 10_000:           # limpieza de vez en cuando: las cuentas que ya no piden
                self._pedidos = {k: v for k, v in self._pedidos.items() if v and v[-1] > desde}
            marcas = self._pedidos.setdefault(clave, deque())
            while marcas and marcas[0] <= desde:
                marcas.popleft()
            if len(marcas) >= self.maximo:
                return False
            marcas.append(ahora)
            return True

    def espera(self, clave: Hashable) -> int:
        """En cuántos segundos se libera un lugar (para Retry-After): cuando el pedido más viejo sale de la ventana."""
        ahora = self._reloj()
        with self._candado:
            marcas = self._pedidos.get(clave)
            if not marcas or len(marcas) < self.maximo:
                return 1
            return max(1, math.ceil(marcas[0] + self.ventana - ahora))


class _CuerpoGrande(Exception):
    pass


class LimiteCuerpo:
    """Middleware ASGI. Mira el largo declarado y, además, cuenta lo que va llegando."""

    def __init__(self, app, maximo: int = MAXIMO_CUERPO):
        self.app, self.maximo = app, maximo

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declarado = dict(scope["headers"]).get(b"content-length")
        if declarado is not None:
            try:
                largo = int(declarado)
            except ValueError:
                largo = self.maximo + 1
            if largo > self.maximo:
                await _responder_413(send)
                return

        recibido = 0
        respondio = False

        async def recibir():
            nonlocal recibido
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                recibido += len(mensaje.get("body", b""))
                if recibido > self.maximo:
                    raise _CuerpoGrande()
            return mensaje

        async def enviar(mensaje):
            nonlocal respondio
            if mensaje["type"] == "http.response.start":
                respondio = True
            await send(mensaje)

        try:
            await self.app(scope, recibir, enviar)
        except _CuerpoGrande:
            if respondio:
                raise
            await _responder_413(send)


async def _responder_413(send) -> None:
    cuerpo = json.dumps({"error": "pedido_grande", "mensaje": "El pedido es demasiado grande.", "campo": None},
                        ensure_ascii=False).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(cuerpo)).encode())]})
    await send({"type": "http.response.body", "body": cuerpo})
