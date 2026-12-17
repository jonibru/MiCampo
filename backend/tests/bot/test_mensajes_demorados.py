"""Un mensaje que llega más de 30 minutos después de enviado se ignora (Meta reintenta hasta 7 días). RB-02, RB-05."""
from datetime import timedelta

import pytest
from db.helpers import crear_establecimiento


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot demorados")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    return datos


def fila(admin, mensaje):
    return admin.execute("select estado, error from mensaje_bot where id = %s", (mensaje,)).fetchone()


def cantidad(admin, est, tabla):
    return admin.execute(f"select count(*) from {tabla} where establecimiento_id = %s", (est["est"],)).fetchone()[0]


def test_un_mensaje_de_hace_mas_de_30_minutos_se_ignora_sin_responder(worker, canal, modelo, admin, enviar, est, reloj):
    m = enviar(est["tel"], "llovieron 30 mm hoy", enviado_en=reloj() - timedelta(minutes=31))
    worker.procesar_todo()
    estado, error = fila(admin, m)
    assert estado == "rechazado" and error.startswith("mensaje demorado: llegó 31 minutos")
    assert canal.enviados == [] and modelo.llamadas == []          # sin respuesta y sin gastar el modelo
    assert cantidad(admin, est, "lluvia") == 0


def test_justo_dentro_de_los_30_minutos_se_procesa_normal(worker, canal, admin, enviar, est, reloj):
    m = enviar(est["tel"], "llovieron 30 mm hoy", enviado_en=reloj() - timedelta(minutes=29))
    worker.procesar_todo()
    assert fila(admin, m)[0] == "esperando_confirmacion"
    assert "¿La cargo? Si algo está mal, decime qué cambia." in canal.ultimo().texto


def test_un_si_demorado_no_confirma_la_carga(worker, canal, admin, enviar, est, reloj):
    """Si el Sí llega tarde, la carga no se guarda: nada se confirma sin una respuesta a tiempo."""
    enviar(est["tel"], "llovieron 30 mm hoy")
    worker.procesar_todo()
    enviar(est["tel"], "si", enviado_en=reloj() - timedelta(minutes=40))
    worker.procesar_todo()
    assert cantidad(admin, est, "lluvia") == 0
    assert len(canal.enviados) == 1                                 # solo la pregunta original


def test_el_mismo_mensaje_demorado_dos_veces_queda_registrado_una_vez(worker, canal, admin, enviar, est, reloj):
    for _ in range(2):
        enviar(est["tel"], "hola", id_canal="wamid.repetido-demorado", enviado_en=reloj() - timedelta(hours=2))
    worker.procesar_todo()
    assert admin.execute("select count(*) from mensaje_bot where id_canal = 'wamid.repetido-demorado'").fetchone()[0] == 1
    assert canal.enviados == []


def test_un_numero_desconocido_demorado_tampoco_recibe_respuesta(worker, canal, admin, enviar):
    enviar("+5491100000099", "hola", enviado_en=worker.reloj() - timedelta(hours=3))
    worker.procesar_todo()
    assert canal.enviados == []
