"""Interruptor de apagado y límite diario de mensajes del bot (RB-12, HU-10, RNF-16).

HU-10: "El interruptor detiene las cargas y el bot avisa que está en pausa". Mientras está apagado los mensajes se
guardan pero no se procesan ni se llama al modelo, y cada persona recibe el aviso una sola vez. El límite es de 50
mensajes por persona por día de Argentina: el 51 recibe un aviso, sin modelo, y los siguientes quedan rechazados.
"""
from datetime import datetime, timedelta

import psycopg
import pytest
from db.helpers import crear_establecimiento, ctx
from micampo.bot import textos
from micampo.bot.worker import LIMITE_DIARIO
from micampo.fechas import ZONA

AVISO_LIMITE = textos.LIMITE_DIARIO.format(n=LIMITE_DIARIO)


def telefono(admin, usuario):
    return admin.execute("select telefono_whatsapp from usuario where id = %s", (usuario,)).fetchone()[0]


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot interruptor")
    datos["tel_dueno"] = telefono(admin, datos["dueno"])
    datos["tel_encargado"] = telefono(admin, datos["encargado"])
    return datos


@pytest.fixture
def otro(admin):
    datos = crear_establecimiento(admin, "Bot interruptor, otro")
    datos["tel_dueno"] = telefono(admin, datos["dueno"])
    return datos


@pytest.fixture
def interruptor(admin):
    """Apaga y prende el bot desde la consola de la base. Al terminar el test lo deja prendido (es global)."""
    def cambiar(encendido, motivo=None):
        admin.execute("select app.cambiar_interruptor_bot(%s, %s)", (encendido, motivo))
    yield cambiar
    admin.execute("select app.cambiar_interruptor_bot(true, 'fin del test')")


def mensaje(admin, m):
    return admin.execute("select estado, frenado_por, aviso_enviado, texto, error from mensaje_bot where id = %s",
                         (m,)).fetchone()


def llenar_dia(admin, enviar, tel, cantidad, momento):
    """Mensajes ya procesados ese día (para no pasar 50 veces por el worker en cada test)."""
    ids = [enviar(tel, f"hola {i}", enviado_en=momento) for i in range(cantidad)]
    admin.execute("update mensaje_bot set estado = 'fuera_de_tema' where id = any(%s)", (ids,))


# Interruptor ---------------------------------------------------------------------------------------------------

def test_apagado_no_procesa_ni_llama_al_modelo_y_avisa_una_vez(worker, canal, modelo, admin, enviar, est, interruptor):
    """HU-10: con el bot apagado, el mensaje queda guardado, no se carga nada y el aviso de pausa sale una sola vez."""
    interruptor(False, "falla del modelo")
    tel = est["tel_dueno"]
    m1 = enviar(tel, "ayer llovieron 23 mm")
    m2 = enviar(tel, "hoy cayeron 10 mm")
    m3 = enviar(tel, "Sí")
    assert worker.procesar_todo() == 3
    assert modelo.llamadas == []
    assert canal.textos(tel) == [textos.EN_PAUSA]
    assert mensaje(admin, m1) == ("rechazado", "pausa", True, "ayer llovieron 23 mm", "bot en pausa")
    assert mensaje(admin, m2)[:3] == ("rechazado", "pausa", False)
    assert mensaje(admin, m3)[:3] == ("rechazado", "pausa", False)
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0
    assert admin.execute("select paso, detalle ->> 'motivo' from evento_bot where mensaje_id = %s order by creado_en",
                         (m1,)).fetchall() == [("recibido", None), ("error", "bot en pausa")]


def test_cada_persona_recibe_su_aviso(worker, canal, admin, enviar, est, otro, interruptor):
    interruptor(False)
    for tel in (est["tel_dueno"], est["tel_encargado"], otro["tel_dueno"], est["tel_dueno"]):
        enviar(tel, "hola")
    worker.procesar_todo()
    for tel in (est["tel_dueno"], est["tel_encargado"], otro["tel_dueno"]):
        assert canal.textos(tel) == [textos.EN_PAUSA]


def test_un_numero_desconocido_tambien_queda_en_pausa(worker, canal, modelo, enviar, interruptor):
    interruptor(False)
    enviar("+5491100000077", "hola")
    enviar("+5491100000077", "hola de nuevo")
    worker.procesar_todo()
    assert canal.textos("+5491100000077") == [textos.EN_PAUSA]


def test_al_prender_vuelve_a_procesar_y_otra_apagada_avisa_de_nuevo(worker, canal, modelo, admin, enviar, est,
                                                                     interruptor):
    tel = est["tel_dueno"]
    interruptor(False)
    enviar(tel, "hola")
    worker.procesar_todo()
    interruptor(True)
    m = enviar(tel, "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert mensaje(admin, m)[0] == "esperando_confirmacion"
    assert modelo.llamadas                                     # ahora sí pasa por el modelo
    interruptor(False)
    enviar(tel, "Sí")
    worker.procesar_todo()
    assert canal.textos(tel)[-1] == textos.EN_PAUSA            # nueva apagada, nuevo aviso
    # El "Sí" durante la pausa no carga nada (HU-10: el interruptor detiene las cargas).
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0
    assert mensaje(admin, m)[0] == "esperando_confirmacion"


def test_cada_cambio_del_interruptor_es_una_fila_nueva_y_queda_auditado(admin, interruptor):
    antes = admin.execute("select count(*) from interruptor_bot").fetchone()[0]
    interruptor(False, "prueba")
    interruptor(True)
    assert admin.execute("select count(*) from interruptor_bot").fetchone()[0] == antes + 2
    assert admin.execute("select app.bot_encendido()").fetchone()[0] is True
    assert admin.execute("select count(*) from auditoria where tabla = 'interruptor_bot' and accion = 'insert'"
                         ).fetchone()[0] >= antes + 2


def test_solo_un_administrador_maneja_el_interruptor_desde_el_backend(app, admin, est):
    """El backend no prende ni apaga el bot por un usuario común, ni toca la tabla directo."""
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            app.execute("select app.cambiar_interruptor_bot(false, 'no')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            app.execute("insert into interruptor_bot (encendido) values (false)")
    admin.execute("update usuario set es_administrador = true where id = %s", (est["dueno"],))
    try:
        with app.transaction():
            ctx(app, est["dueno"], None)
            app.execute("select app.cambiar_interruptor_bot(false, 'prueba del administrador')")
            assert app.execute("select app.bot_encendido()").fetchone()[0] is False
            raise psycopg.Rollback()
    finally:
        admin.execute("update usuario set es_administrador = false where id = %s", (est["dueno"],))
    assert admin.execute("select app.bot_encendido()").fetchone()[0] is True


# Límite diario -------------------------------------------------------------------------------------------------

def test_el_mensaje_pasado_el_limite_recibe_el_aviso_sin_modelo_y_los_siguientes_quedan_rechazados(worker, canal, modelo, admin,
                                                                                      enviar, est):
    tel = est["tel_dueno"]
    for i in range(LIMITE_DIARIO):
        enviar(tel, f"hola {i}")
    assert worker.procesar_todo(maximo=LIMITE_DIARIO) == LIMITE_DIARIO
    assert len(canal.textos(tel)) == LIMITE_DIARIO               # los del límite se procesaron (fuera de tema)
    llamadas = len(modelo.llamadas)

    m_extra = enviar(tel, "ayer llovieron 23 mm")
    m_otro = enviar(tel, "hoy cayeron 10 mm")
    worker.procesar_todo()
    assert len(modelo.llamadas) == llamadas                      # no se llamó al modelo
    assert canal.textos(tel)[LIMITE_DIARIO:] == [AVISO_LIMITE]   # un solo aviso
    assert mensaje(admin, m_extra) == ("rechazado", "limite", True, "ayer llovieron 23 mm", "límite diario de mensajes")
    assert mensaje(admin, m_otro)[:3] == ("rechazado", "limite", False)


def test_el_contador_se_reinicia_a_la_medianoche_de_argentina(worker, canal, modelo, admin, enviar, est, reloj):
    tel = est["tel_dueno"]
    noche = datetime(2026, 12, 3, 23, 59, tzinfo=ZONA)
    llenar_dia(admin, enviar, tel, LIMITE_DIARIO, noche)
    reloj.momento = noche + timedelta(seconds=40)
    tarde = enviar(tel, "hola", enviado_en=noche + timedelta(seconds=30))
    worker.procesar_todo()
    assert mensaje(admin, tarde)[:2] == ("rechazado", "limite")

    reloj.momento = datetime(2026, 12, 4, 0, 0, 20, tzinfo=ZONA)
    nuevo_dia = enviar(tel, "ayer llovieron 23 mm", enviado_en=datetime(2026, 12, 4, 0, 0, 10, tzinfo=ZONA))
    worker.procesar_todo()
    assert mensaje(admin, nuevo_dia)[:2] == ("esperando_confirmacion", None)


def test_el_dia_es_el_de_argentina_y_no_el_de_utc(worker, admin, enviar, est, reloj):
    """A las 22 de Argentina ya es el día siguiente en UTC: los mensajes de la tarde y de la noche son del mismo día."""
    tel = est["tel_dueno"]
    llenar_dia(admin, enviar, tel, LIMITE_DIARIO, datetime(2026, 12, 3, 15, 0, tzinfo=ZONA))
    reloj.momento = datetime(2026, 12, 3, 22, 0, 10, tzinfo=ZONA)
    m = enviar(tel, "hola", enviado_en=datetime(2026, 12, 3, 22, 0, tzinfo=ZONA))
    worker.procesar_todo()
    assert mensaje(admin, m)[:2] == ("rechazado", "limite")


def test_el_aviso_del_limite_sale_una_vez_por_dia(worker, canal, admin, enviar, est, reloj):
    tel = est["tel_dueno"]
    dia1 = datetime(2026, 12, 5, 10, 0, tzinfo=ZONA)
    dia2 = datetime(2026, 12, 6, 10, 0, tzinfo=ZONA)
    for dia in (dia1, dia2):
        llenar_dia(admin, enviar, tel, LIMITE_DIARIO, dia)
        reloj.momento = dia + timedelta(minutes=1)
        enviar(tel, "uno más", enviado_en=dia + timedelta(seconds=30))
        enviar(tel, "y otro", enviado_en=dia + timedelta(seconds=40))
        worker.procesar_todo()
    assert canal.textos(tel) == [AVISO_LIMITE, AVISO_LIMITE]


def test_el_limite_es_por_persona(worker, canal, admin, enviar, est, otro):
    """Que el dueño de un establecimiento llegue al límite no frena a su encargado ni a otro establecimiento."""
    momento = datetime(2026, 12, 3, 9, 0, tzinfo=ZONA)
    llenar_dia(admin, enviar, est["tel_dueno"], LIMITE_DIARIO, momento)
    frenado = enviar(est["tel_dueno"], "ayer llovieron 23 mm")
    encargado = enviar(est["tel_encargado"], "ayer llovieron 23 mm")
    ajeno = enviar(otro["tel_dueno"], "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert mensaje(admin, frenado)[:2] == ("rechazado", "limite")
    assert mensaje(admin, encargado)[:2] == ("esperando_confirmacion", None)
    assert mensaje(admin, ajeno)[:2] == ("esperando_confirmacion", None)


def test_el_limite_suma_los_mensajes_de_todos_los_establecimientos_de_la_persona(worker, admin, enviar, est, otro):
    """El límite es por persona: si trabaja en dos establecimientos, cuenta los mensajes de los dos."""
    tel = est["tel_dueno"]
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (est["dueno"], otro["est"]))
    momento = datetime(2026, 12, 3, 9, 0, tzinfo=ZONA)
    llenar_dia(admin, enviar, tel, LIMITE_DIARIO - 1, momento)
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (otro["est"], est["dueno"]))
    llenar_dia(admin, enviar, tel, 1, momento)
    m = enviar(tel, "hola")
    worker.procesar_todo()
    assert admin.execute("select establecimiento_id from mensaje_bot where id = %s", (m,)).fetchone()[0] == otro["est"]
    assert mensaje(admin, m)[:2] == ("rechazado", "limite")


def test_los_mensajes_frenados_por_la_pausa_no_cuentan(worker, admin, enviar, est, interruptor):
    tel = est["tel_dueno"]
    momento = datetime(2026, 12, 3, 9, 0, tzinfo=ZONA)
    llenar_dia(admin, enviar, tel, LIMITE_DIARIO - 1, momento)
    interruptor(False)
    enviar(tel, "en pausa 1")
    enviar(tel, "en pausa 2")
    worker.procesar_todo()
    interruptor(True)
    m = enviar(tel, "ayer llovieron 23 mm")       # el 50 que cuenta
    worker.procesar_todo()
    assert mensaje(admin, m)[:2] == ("esperando_confirmacion", None)


def test_controlar_mensaje_solo_lo_usa_el_worker_sin_contexto(app, admin, enviar, est, otro):
    """Con contexto de un establecimiento no se puede usar para frenar ni para espiar mensajes de otro."""
    m = enviar(otro["tel_dueno"], "hola")
    admin.execute("update mensaje_bot set estado = 'procesando' where id = %s", (m,))
    ctx(app, est["dueno"], est["est"], "bot")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            app.execute("select app.controlar_mensaje(%s)", (m,))
    assert mensaje(admin, m)[:2] == ("procesando", None)
    admin.execute("update mensaje_bot set estado = 'ejecutado' where id = %s", (m,))
