"""Tipo de cambio: descarga automática y carga a mano (RF-21, RN-16, RN-01).

Es el dólar divisa (mayorista), uno solo para todos los establecimientos. Toda carga en pesos usa el tipo de
cambio actual: el último cargado (app.tipo_cambio_actual), sea cual sea la fecha de la carga. Solo en la venta se
puede elegir otro.

Fuente: la cotización del dólar que publica el BCRA (api.bcra.gob.ar, estadísticas cambiarias), una por día hábil,
sin clave. Queda detrás de `Fuente`, así se puede cambiar sin tocar el resto.

Uso (desde la carpeta backend):
    python -m micampo.tipo_cambio                    # trae la última cotización oficial
    python -m micampo.tipo_cambio --manual 1625,50   # carga una a mano (es la actual desde ahora, fuente "manual")

Se corre 5 minutos después de que abre el mercado y 5 antes de que cierre (ver README). La conexión sale de
DATABASE_ADMIN_URL (por defecto, el Supabase local): el backend (micampo_app) solo puede leer el tipo de cambio.

Reglas:
  * Se guarda solo la última cotización publicada, con la fecha de su día a las 15 h (cierre del mayorista). Si
    ya estaba, no se duplica: correrla de más es seguro.
  * Se piden los últimos días, no solo hoy: un lunes o después de un feriado, la última es la del día hábil anterior.
  * Una cotización a mano es la actual desde que se carga, hasta que llega una del BCRA de un día posterior.
  * Si la fuente devuelve algo que no es una cotización válida, no se carga nada.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Protocol
from zoneinfo import ZoneInfo

import psycopg

ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
HORA_COTIZACION = time(15, 0)
DIAS_HACIA_ATRAS = 10
URL_BCRA = "https://api.bcra.gob.ar/estadisticascambiarias/v1.0/Cotizaciones/USD"
URL_LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"


class CotizacionInvalida(Exception):
    """La fuente respondió algo que no se puede tomar como cotización. No se carga nada."""


class Fuente(Protocol):
    def cotizaciones(self, desde: date, hasta: date) -> list[tuple[date, Decimal]]:
        """Las cotizaciones (día, pesos por dólar) entre esas fechas, inclusive."""
        ...


def _valor(texto: str | Decimal | int | float) -> Decimal:
    try:
        valor = Decimal(str(texto).strip().replace(",", "."))
    except InvalidOperation:
        raise CotizacionInvalida(f"'{texto}' no es un número") from None
    if not valor.is_finite() or valor <= 0:
        raise CotizacionInvalida(f"'{texto}' no es una cotización válida")
    return valor.quantize(Decimal("0.0001"))


def leer_respuesta_bcra(cuerpo: bytes | str) -> list[tuple[date, Decimal]]:
    """Interpreta la respuesta de estadísticas cambiarias del BCRA (una cotización por día hábil)."""
    try:
        datos = json.loads(cuerpo, parse_float=Decimal)
        resultados = datos["results"]
        cotizaciones = []
        for dia in resultados:
            fecha = date.fromisoformat(dia["fecha"])
            usd = [d for d in dia["detalle"] if d.get("codigoMoneda") == "USD"]
            if len(usd) != 1:
                raise CotizacionInvalida(f"el {fecha:%d/%m/%Y} no trae una sola cotización del dólar")
            cotizaciones.append((fecha, _valor(usd[0]["tipoCotizacion"])))
    except CotizacionInvalida:
        raise
    except (ValueError, KeyError, TypeError) as e:
        raise CotizacionInvalida(f"la respuesta del BCRA no tiene el formato esperado ({e})") from None
    fechas = [f for f, _ in cotizaciones]
    if len(set(fechas)) != len(fechas):
        raise CotizacionInvalida("la respuesta del BCRA repite un día")
    return cotizaciones


@dataclass
class FuenteBCRA:
    url: str = URL_BCRA
    timeout: float = 30

    def cotizaciones(self, desde: date, hasta: date) -> list[tuple[date, Decimal]]:
        consulta = urllib.parse.urlencode({"fechadesde": desde.isoformat(), "fechahasta": hasta.isoformat()})
        pedido = urllib.request.Request(f"{self.url}?{consulta}", headers={"Accept": "application/json",
                                                # el BCRA rechaza (403) el agente por defecto de urllib
                                                "User-Agent": "MiCampo/1.0"})
        try:
            with urllib.request.urlopen(pedido, timeout=self.timeout) as r:
                cuerpo = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:  # el BCRA responde 404 cuando en el rango no hay ningún día hábil
                return []
            raise
        return leer_respuesta_bcra(cuerpo)


class SinCotizacion(Exception):
    """La fuente no trajo ninguna cotización en los últimos días."""


@dataclass
class Resultado:
    fecha: date
    valor: Decimal
    nueva: bool  # False: ya estaba cargada


def actualizar(conn: psycopg.Connection, fuente: Fuente, hoy: date) -> Resultado:
    """Trae la última cotización publicada y la guarda si no estaba."""
    desde = hoy - timedelta(days=DIAS_HACIA_ATRAS)
    cotizaciones = [(f, v) for f, v in fuente.cotizaciones(desde, hoy) if desde <= f <= hoy]
    if not cotizaciones:
        raise SinCotizacion(f"el BCRA no publicó ninguna cotización desde el {desde:%d/%m/%Y}")
    fecha, valor = max(cotizaciones)
    valor = _valor(valor)
    with conn.transaction():
        fila = conn.execute(
            "insert into tipo_cambio (fecha_hora, valor, fuente) values (%s, %s, 'automatico') "
            "on conflict (tipo_dolar, fecha_hora) do nothing returning id",
            (datetime.combine(fecha, HORA_COTIZACION, tzinfo=ZONA), valor)).fetchone()
    return Resultado(fecha, valor, nueva=fila is not None)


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
            res = actualizar(conn, fuente or FuenteBCRA(), datetime.now(ZONA).date())
    except (CotizacionInvalida, SinCotizacion) as e:
        print(f"No se cargó el tipo de cambio: {e}", file=sys.stderr)
        return 1
    except OSError as e:  # sin conexión, el BCRA caído o respondiendo con error
        print(f"No se pudo descargar el tipo de cambio: {e}", file=sys.stderr)
        return 1
    estado = "cargada" if res.nueva else "ya estaba cargada"
    print(f"Última cotización oficial: {res.fecha:%d/%m/%Y}, $ {_pesos(res.valor)} ({estado}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
