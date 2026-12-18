"""Reporte de métricas del bot, por establecimiento y semana (pedido del 17/12/2026; RNF-12, HU-09).

No es parte del servicio: no se despliega (el Dockerfile copia solo micampo/) y solo lee. Las métricas salen de las
vistas metrica_bot_semana y metrica_bot_carga (supabase/migrations/20261217150000_metricas_bot.sql), que solo puede
leer el administrador.

    python -m herramientas.metricas_bot                         # las últimas 4 semanas, todos los establecimientos
    python -m herramientas.metricas_bot --semanas 8 --establecimiento "Estancia"   # filtra por nombre (contiene)

La conexión sale de DATABASE_ADMIN_URL (por defecto, el Supabase local).

Qué mirar primero:
  - % al primer Sí: cargas que salieron sin ninguna vuelta de más. Es lo que más resume "fácil de usar".
  - Trabadas: dos o más respuestas sin avance, vencidas o canceladas después de un "no te entendí".
  - Anuladas y corregidas en el panel: el error que pasó el "Sí" (lo que más importa para que sea confiable).
  - Sin respuesta y demoras: el bot que se queda callado o tarda.
Al final lista las conversaciones trabadas, con el id del mensaje para abrir su línea de tiempo.
"""
import argparse
import os
import sys
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

from micampo.fechas import ahora, fecha_local

URL_LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"

# (columna de metrica_bot_semana, título). El orden es el de importancia.
COLUMNAS = [
    ("semana", "Semana"), ("mensajes", "Mensajes"), ("con_carga", "Cargas"), ("pct_primer_si", "% 1er Sí"),
    ("trabadas", "Trabadas"), ("vueltas_promedio", "Vueltas"), ("anuladas", "Anuladas"),
    ("corregidas_panel", "Corr. panel"), ("sin_respuesta", "Sin resp."), ("demora_mediana_s", "Demora s"),
    ("demora_p95_s", "Demora p95"), ("en_espera", "En espera"), ("no_disponibles", "No disp."),
    ("fuera_de_tema", "Fuera tema"), ("productos_nuevos", "Prod. nuevos"), ("errores", "Errores"),
    ("costo_por_carga_usd", "US$/carga"),
]


def leer(conn: psycopg.Connection, desde: date, establecimiento: str | None = None) -> tuple[list[dict], list[dict]]:
    """Las semanas desde `desde` y las conversaciones trabadas del mismo período, del más nuevo al más viejo."""
    filtro = "and establecimiento ilike %(est)s" if establecimiento else ""
    params = {"desde": desde, "est": f"%{establecimiento}%"}
    cur = conn.cursor(row_factory=dict_row)
    semanas = cur.execute(
        f"select * from metrica_bot_semana where semana >= date_trunc('week', %(desde)s::date) {filtro} "
        "order by establecimiento, semana desc", params).fetchall()
    trabadas = cur.execute(
        "select e.nombre as establecimiento, c.mensaje_id, c.dia, c.tipos, c.estado, c.vueltas, c.sin_avance, "
        "       c.campos_corregidos, left(c.texto, 80) as texto "
        "from metrica_bot_carga c join establecimiento e on e.id = c.establecimiento_id "
        f"where c.trabada and c.dia >= %(desde)s {filtro.replace('establecimiento', 'e.nombre')} "
        "order by e.nombre, c.dia desc", params).fetchall()
    return semanas, trabadas


def _celda(valor) -> str:
    if valor is None:
        return "-"
    if isinstance(valor, date):
        return valor.strftime("%d/%m")
    return str(valor)


def tabla(filas: list[dict]) -> str:
    """Las semanas de un establecimiento como tabla de texto, con las columnas alineadas."""
    datos = [[titulo for _, titulo in COLUMNAS]] + [[_celda(f[c]) for c, _ in COLUMNAS] for f in filas]
    anchos = [max(len(fila[i]) for fila in datos) for i in range(len(COLUMNAS))]
    return "\n".join("  ".join(v.rjust(a) for v, a in zip(fila, anchos)) for fila in datos)


def reporte(semanas: list[dict], trabadas: list[dict]) -> str:
    if not semanas:
        return "No hay mensajes del bot en el período."
    partes = []
    for nombre in dict.fromkeys(f["establecimiento"] for f in semanas):
        partes.append(f"== {nombre} ==\n" + tabla([f for f in semanas if f["establecimiento"] == nombre]))
        suyas = [t for t in trabadas if t["establecimiento"] == nombre]
        if suyas:
            partes.append("Trabadas:\n" + "\n".join(
                f"  {t['dia']:%d/%m} {'+'.join(t['tipos'])} ({t['estado']}, {t['vueltas']} vueltas, "
                f"{t['sin_avance']} sin avance"
                + (f"; corrigió {', '.join(t['campos_corregidos'])}" if t["campos_corregidos"] else "")
                + f") «{t['texto']}» {t['mensaje_id']}" for t in suyas))
    return "\n\n".join(partes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Métricas del bot por establecimiento y semana.")
    parser.add_argument("--semanas", type=int, default=4, help="cuántas semanas hacia atrás (por defecto, 4)")
    parser.add_argument("--establecimiento", help="solo los establecimientos cuyo nombre contiene este texto")
    parser.add_argument("--url", default=os.environ.get("DATABASE_ADMIN_URL", URL_LOCAL))
    args = parser.parse_args(argv)
    desde = fecha_local(ahora()) - timedelta(weeks=args.semanas)   # hoy en Argentina
    with psycopg.connect(args.url) as conn:
        print(reporte(*leer(conn, desde, args.establecimiento)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
