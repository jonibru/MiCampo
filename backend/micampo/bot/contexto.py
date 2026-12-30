"""Contexto que el bot le pasa al modelo junto con cada mensaje (decisión del 15/12/2026; RB-05, RB-17).

Para que el modelo interprete más del mensaje y no dependa de frases fijas, recibe:
- la fecha y la campaña actual;
- los campos y lotes del establecimiento, con el cultivo y el estado del ciclo de cada lote (así entiende «el lote
  del molino de la casa» como el Lote molino del Campo Casa);
- los puntos donde se mide la lluvia y los cultivos;
- los últimos mensajes de la persona (de la última media hora) con lo que respondió el bot, para entender un mensaje
  que sigue a otro («el lote molino del campo casa» después de «no encontré ese lote»).

Con eso el modelo solo entiende mejor: sigue eligiendo la consulta y sus parámetros o extrayendo los datos en un
esquema fijo. Los números los calcula el sistema, que también valida y resuelve cada nombre contra la base (RB-17).
El estado de la conversación vive en mensaje_bot y evento_bot (cada respuesta queda como paso 'respuesta'), no en
la memoria del modelo.
"""
from datetime import date
from uuid import UUID

import psycopg

from micampo.bot.whatsapp import MARCA_UBICACION
from micampo.fechas import formatear_fecha
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.gastos import campana_actual
from micampo.operaciones.puntos_lluvia import listar_puntos

MAX_MENSAJES = 6           # mensajes anteriores de la charla
MINUTOS = 30               # lo que tiene más de media hora ya no es la misma charla
MAX_LOTES = 80
MAX_PUNTOS = 40
MAX_TEXTO = 500            # de cada mensaje y de cada respuesta


def _corto(texto: str) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= MAX_TEXTO else texto[:MAX_TEXTO - 1] + "…"


def _dicho(texto: str) -> str:
    """Lo que dijo la persona. De una ubicación compartida, solo que la mandó: el modelo no necesita el punto (RNF-16)."""
    return "[ubicación compartida]" if texto.startswith(MARCA_UBICACION) else _corto(texto)


def _lugares(conn: psycopg.Connection) -> list[str]:
    lineas, total = [], 0
    for campo in listar_campos(conn):
        lotes = []
        for lote in campo.lotes[:max(0, MAX_LOTES - total)]:
            ciclo = lote.ciclo
            if ciclo is None:
                estado = "sin ciclo"
            elif ciclo.estado == "en_preparacion":
                estado = f"{ciclo.cultivo}, en preparación" if ciclo.cultivo else "en preparación"
            else:
                estado = ciclo.nombre
            lotes.append(f"{lote.nombre} ({estado})")
        total += len(lotes)
        lineas.append(f"- {campo.nombre}: " + (", ".join(lotes) if lotes else "sin lotes"))
    return lineas


def charla(conn: psycopg.Connection, usuario: UUID, mensaje_id: UUID) -> list[tuple[str, str]]:
    """(lo que dijo la persona, lo que respondió el bot) de sus mensajes anteriores, del más viejo al más nuevo."""
    filas = conn.execute(
        """select coalesce(m.transcripcion, m.texto),
                  (select string_agg(x.t, E'\n' order by e.creado_en, x.n)
                     from evento_bot e
                     cross join lateral jsonb_array_elements_text(e.detalle -> 'textos') with ordinality as x(t, n)
                    where e.mensaje_id = m.id and e.paso = 'respuesta')
             from mensaje_bot m, mensaje_bot actual
            where actual.id = %s and m.usuario_id = %s and m.id <> actual.id
              and m.creado_en < actual.creado_en
              and m.creado_en > actual.creado_en - make_interval(mins => %s)
            order by m.creado_en desc limit %s""", (mensaje_id, usuario, MINUTOS, MAX_MENSAJES)).fetchall()
    return [(_dicho(dicho or ""), _corto(respuesta or "")) for dicho, respuesta in reversed(filas)]


def armar(conn: psycopg.Connection, usuario: UUID, mensaje_id: UUID, referencia: date) -> str:
    anio = campana_actual(referencia)
    lineas = [f"Hoy es {formatear_fecha(referencia)}. Campaña actual: {anio}/{(anio + 1) % 100:02d}.",
              "Campos del establecimiento y sus lotes (entre paréntesis, el cultivo o el estado del ciclo):"]
    lineas += _lugares(conn) or ["- (no hay campos cargados)"]
    puntos = [p.nombre for p in listar_puntos(conn)[:MAX_PUNTOS]]
    if puntos:
        lineas.append("Puntos de lluvia: " + ", ".join(puntos) + ".")
    cultivos = [f[0] for f in conn.execute("select nombre from cultivo order by nombre").fetchall()]
    if cultivos:
        lineas.append("Cultivos: " + ", ".join(cultivos) + ".")
    anteriores = charla(conn, usuario, mensaje_id)
    if anteriores:
        lineas.append("Charla reciente con esta persona (del más viejo al más nuevo):")
        for dicho, respuesta in anteriores:
            lineas.append(f"Persona: {dicho}")
            if respuesta:
                lineas.append(f"Bot: {respuesta}")
    return "\n".join(lineas)
