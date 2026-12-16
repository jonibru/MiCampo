"""Más contexto para el modelo (decisión del 15/12/2026; RB-05, RB-17, HU-09).

El modelo recibe la fecha, los campos y lotes con su ciclo, los cultivos y la charla reciente de la persona (con lo
que respondió el bot), para interpretar el mensaje en vez de depender de frases fijas. Sigue eligiendo de un
conjunto fijo: los números y la validación son del sistema. Cada respuesta del bot queda en la línea de tiempo
(paso 'respuesta').
"""
import pytest
from db.helpers import crear_establecimiento
from micampo.bot import contexto as ctx
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import campos as c

NO_ENCONTRE = "¿cuánto se gastó en el lote del molino de la Loma?"
SIGUE = "Te digo el Lote molino, el que está en el Campo Casa."     # largo: no es elegir de la lista


@pytest.fixture
def est(admin, pool):
    """Campo Sanchez (Lote 1) y Campo Casa (Lote frente, Lote molino)."""
    e = crear_establecimiento(admin, "Bot contexto")
    e["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e["dueno"],)).fetchone()[0]
    e["tel_enc"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                 (e["encargado"],)).fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        c.renombrar_campo(conn, e["campo"], "Campo Sanchez")
        casa = c.crear_campo(conn, "Campo Casa")
        e["frente"] = c.crear_lote(conn, casa, "Lote frente", "77")
        e["molino"] = c.crear_lote(conn, casa, "Lote molino", "110")
    return e


def test_el_modelo_recibe_la_fecha_los_lotes_y_los_cultivos(worker, enviar, est, modelo):
    enviar(est["tel"], "cómo está el clima")
    worker.procesar_todo()
    llamada, texto = modelo.contextos[-1]
    assert llamada == "clasificar"
    assert texto.startswith("Hoy es jueves 3/12/2026. Campaña actual: 2026/27.")
    assert "- Campo Casa: Lote frente (sin ciclo), Lote molino (sin ciclo)" in texto
    assert "- Campo Sanchez: Lote 1 (sin ciclo)" in texto
    assert "Cultivos: " in texto and "Soja" in texto
    assert "Charla reciente" not in texto                 # primer mensaje: no hay charla


def test_cada_respuesta_queda_en_la_linea_de_tiempo(worker, admin, enviar, est):
    m = enviar(est["tel"], "hola")
    worker.procesar_todo()
    detalle = admin.execute("select detalle from evento_bot where mensaje_id = %s and paso = 'respuesta'",
                            (m,)).fetchone()[0]
    assert detalle == {"textos": [worker.canal.ultimo().texto]}


def test_un_mensaje_que_sigue_a_otro_llega_con_la_charla(worker, canal, enviar, est, modelo):
    modelo.clasificaciones[NO_ENCONTRE] = Clasificacion("consulta")
    modelo.consultas[NO_ENCONTRE] = {"consulta": "gasto", "lote": "del molino de la Loma"}
    enviar(est["tel"], NO_ENCONTRE)
    worker.procesar_todo()
    no_encontre = canal.ultimo().texto
    assert no_encontre.startswith("No encontré")
    # El modelo, con la charla, entiende que completa la consulta anterior: la elige completa.
    modelo.clasificaciones[SIGUE] = Clasificacion("consulta")
    modelo.consultas[SIGUE] = {"consulta": "gasto", "lote": "Lote molino", "campo": "Campo Casa"}
    enviar(est["tel"], SIGUE)
    worker.procesar_todo()
    _, texto = modelo.contextos[-1]
    assert f"Persona: {NO_ENCONTRE}\nBot: {' '.join(no_encontre.split())}" in texto    # en un renglón
    assert canal.ultimo().texto == "No hay gastos cargados en el Lote molino (Campo Casa)."
    assert modelo.contextos[-1][0] == "elegir_consulta"


def test_la_charla_es_solo_de_esa_persona_y_de_la_ultima_media_hora(worker, admin, enviar, est, modelo, pool):
    enviar(est["tel_enc"], "mensaje del encargado")
    viejo = enviar(est["tel"], "mensaje viejo")
    worker.procesar_todo()
    admin.execute("update mensaje_bot set creado_en = creado_en - interval '31 minutes' where id = %s", (viejo,))
    enviar(est["tel"], "mensaje nuevo")
    worker.procesar_todo()
    _, texto = modelo.contextos[-1]
    assert "encargado" not in texto and "mensaje viejo" not in texto


def test_la_charla_trae_como_mucho_los_ultimos_mensajes(worker, enviar, est, modelo, pool):
    for n in range(ctx.MAX_MENSAJES + 2):
        enviar(est["tel"], f"mensaje {n}")
        worker.procesar_todo()
    _, texto = modelo.contextos[-1]
    assert texto.count("Persona: ") == ctx.MAX_MENSAJES
    assert "Persona: mensaje 0" not in texto and f"Persona: mensaje {ctx.MAX_MENSAJES}" in texto


def test_la_extraccion_de_una_carga_tambien_recibe_el_contexto(worker, enviar, est, modelo):
    enviar(est["tel"], "hoy pulverizamos el lote del molino de la casa")
    worker.procesar_todo()
    llamada, texto = next(x for x in modelo.contextos if x[0] == "extraer")
    assert "Lote molino" in texto


def test_la_respuesta_corta_con_el_nombre_elige_de_la_lista_sin_llamar_al_modelo(worker, canal, enviar, est, modelo):
    """Logs del 15/12/2026: después de «no encontré», la persona dijo «El Lote molino del Campo Casa.»."""
    modelo.clasificaciones[NO_ENCONTRE] = Clasificacion("consulta")
    modelo.consultas[NO_ENCONTRE] = {"consulta": "gasto", "lote": "del molino de la Loma"}
    enviar(est["tel"], NO_ENCONTRE)
    worker.procesar_todo()
    llamadas = len(modelo.contextos)
    enviar(est["tel"], "El Lote molino del Campo Casa.")
    worker.procesar_todo()
    assert canal.ultimo().texto == "No hay gastos cargados en el Lote molino (Campo Casa)."
    assert len(modelo.contextos) == llamadas
