"""Tipo de cambio: descarga automática y carga a mano (RF-21, RN-16, RN-01).

Es el dólar divisa (mayorista), uno solo para todos los establecimientos. Toda carga en pesos usa el tipo de
cambio actual: el último cargado (app.tipo_cambio_actual), sea cual sea la fecha de la carga. Solo en la venta se
puede elegir otro.

Fuente: el dólar mayorista de DolarApi (dolarapi.com, sin clave), que se actualiza durante la rueda: así se tiene
la cotización del día y no la del cierre anterior (decisión del 4/12/2026). Se toma el valor de venta. Queda detrás
de `Fuente`, así se puede cambiar sin tocar el resto.

Uso (desde la carpeta backend):
    python -m micampo.tipo_cambio                    # trae la cotización del momento
    python -m micampo.tipo_cambio --manual 1625,50   # carga una a mano (es la actual desde ahora, fuente "manual")

La base lo descarga sola, con pg_cron, a la mañana y a la tarde (horarios en el README). La conexión sale de
DATABASE_ADMIN_URL (por defecto, el Supabase local): el backend (micampo_app) solo puede leer el tipo de cambio.

Reglas:
  * Se guarda con la hora de actualización que informa la fuente. Si ya estaba, no se duplica: correrla de más es
    seguro (por ejemplo, un feriado trae la del último día hábil, que ya estaba).
  * Una cotización a mano es la actual desde que se carga, hasta que llega una descargada de un momento posterior.
  * Si la fuente devuelve algo que no es una cotización válida, con fecha futura o de hace más de 10 días, no se
    carga nada.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Protocol
from zoneinfo import ZoneInfo

import psycopg

ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
DIAS_HACIA_ATRAS = 10
TOLERANCIA_FUTURO = timedelta(hours=1)
URL_DOLARAPI = "https://dolarapi.com/v1/dolares/mayorista"
URL_LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"


class CotizacionInvalida(Exception):
    """La fuente respondió algo que no se puede tomar como cotización. No se carga nada."""


class Fuente(Protocol):
    def ultima(self) -> tuple[datetime, Decimal]:
        """La última cotización: cuándo se actualizó y cuántos pesos por dólar."""
        ...


def _valor(texto: str | Decimal | int | float) -> Decimal:
    try:
        valor = Decimal(str(texto).strip().replace(",", "."))
    except InvalidOperation:
        raise CotizacionInvalida(f"'{texto}' no es un número") from None
    if not valor.is_finite() or valor <= 0:
        raise CotizacionInvalida(f"'{texto}' no es una cotización válida")
    return valor.quantize(Decimal("0.0001"))


def leer_respuesta_dolarapi(cuerpo: bytes | str) -> tuple[datetime, Decimal]:
    """Interpreta la respuesta de DolarApi para el dólar mayorista: el valor de venta y su hora de actualización."""
    try:
        datos = json.loads(cuerpo, parse_float=Decimal)
        if datos.get("moneda") != "USD" or datos.get("casa") != "mayorista":
            raise CotizacionInvalida("la respuesta no es la del dólar mayorista")
        momento = datetime.fromisoformat(datos["fechaActualizacion"].replace("Z", "+00:00"))
        if momento.tzinfo is None:
            raise CotizacionInvalida("la fecha de actualización no trae zona horaria")
        venta = datos["venta"]
        if venta is None or isinstance(venta, bool):
            raise CotizacionInvalida("la respuesta no trae el valor de venta")
        return momento.astimezone(ZONA), _valor(venta)
    except CotizacionInvalida:
        raise
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise CotizacionInvalida(f"la respuesta de DolarApi no tiene el formato esperado ({e})") from None


@dataclass
class FuenteDolarApi:
    url: str = URL_DOLARAPI
    timeout: float = 30

    def ultima(self) -> tuple[datetime, Decimal]:
        pedido = urllib.request.Request(self.url, headers={"Accept": "application/json", "User-Agent": "MiCampo/1.0"})
        with urllib.request.urlopen(pedido, timeout=self.timeout) as r:
            return leer_respuesta_dolarapi(r.read())


class SinCotizacion(Exception):
    """La última cotización de la fuente es de hace más de DIAS_HACIA_ATRAS días."""


@dataclass
class Resultado:
    momento: datetime
    valor: Decimal
    nueva: bool  # False: ya estaba cargada


def actualizar(conn: psycopg.Connection, fuente: Fuente, ahora: datetime) -> Resultado:
    """Trae la última cotización y la guarda, con su hora de actualización, si no estaba."""
    momento, valor = fuente.ultima()
    valor = _valor(valor)
    if momento > ahora + TOLERANCIA_FUTURO:
        raise CotizacionInvalida(f"la cotización viene con fecha futura ({momento:%d/%m/%Y %H:%M})")
    if momento < ahora - timedelta(days=DIAS_HACIA_ATRAS):
        raise SinCotizacion(f"la última cotización es del {momento:%d/%m/%Y}")
    with conn.transaction():
        fila = conn.execute(
            "insert into tipo_cambio (fecha_hora, valor, fuente) values (%s, %s, 'automatico') "
            "on conflict (tipo_dolar, fecha_hora) do nothing returning id", (momento, valor)).fetchone()
    return Resultado(momento.astimezone(ZONA), valor, nueva=fila is not None)


def cargar_manual(conn: psycopg.Connection, valor: str | Decimal, ahora: datetime | None = None) -> Decimal:
    """Cotización a mano del administrador: rige desde ahora (RN-16)."""
    valor = _valor(valor)
    with conn.transaction():
        conn.execute("insert into tipo_cambio (fecha_hora, valor, fuente) values (%s, %s, 'manual')",
                     (ahora or datetime.now(ZONA), valor))
    return valor


def _pesos(valor: Decimal) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def main(argv: list[str] | None = None, fuente: Fuente | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trae o carga a mano el tipo de cambio actual (dólar divisa).")
    parser.add_argument("--manual", help="cargar una cotización a mano, en pesos por dólar (es la actual desde ahora)")
    parser.add_argument("--url", default=os.environ.get("DATABASE_ADMIN_URL", URL_LOCAL))
    args = parser.parse_args(argv)
    try:
        with psycopg.connect(args.url) as conn:
            if args.manual is not None:
                valor = cargar_manual(conn, args.manual)
                print(f"Cargado a mano: US$ 1 = $ {_pesos(valor)}. Es el tipo de cambio actual desde ahora.")
                return 0
            res = actualizar(conn, fuente or FuenteDolarApi(), datetime.now(ZONA))
    except (CotizacionInvalida, SinCotizacion) as e:
        print(f"No se cargó el tipo de cambio: {e}", file=sys.stderr)
        return 1
    except OSError as e:  # sin conexión, la fuente caída o respondiendo con error
        print(f"No se pudo descargar el tipo de cambio: {e}", file=sys.stderr)
        return 1
    estado = "cargada" if res.nueva else "ya estaba cargada"
    print(f"Dólar mayorista del {res.momento:%d/%m/%Y %H:%M}: $ {_pesos(res.valor)} ({estado}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
