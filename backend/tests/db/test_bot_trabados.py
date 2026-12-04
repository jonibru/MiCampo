"""Mensajes trabados en 'procesando' vuelven a la cola (RNF-08, RB-22)."""
import uuid

import psycopg
from helpers import crear_establecimiento, ctx, falla, filas, uno


def encolar(admin, tel):
    return filas(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'llovieron 20', null, now())",
                 f"wamid.{uuid.uuid4().hex}", tel)[0][0]


def test_un_mensaje_trabado_vuelve_a_la_cola_y_deja_el_paso_anotado(app, admin):
    m = crear_establecimiento(admin, "Trabados")
    tel = uno(admin, "select telefono_whatsapp from usuario where id = %s", m["dueno"])
    viejo = encolar(admin, tel)
    admin.execute("update mensaje_bot set estado = 'procesando', actualizado_en = now() - interval '11 minutes' where id = %s",
                  (viejo,))
    otro = crear_establecimiento(admin, "Trabados reciente")
    reciente = encolar(admin, uno(admin, "select telefono_whatsapp from usuario where id = %s", otro["dueno"]))
    admin.execute("update mensaje_bot set estado = 'procesando', actualizado_en = now() - interval '2 minutes' where id = %s",
                  (reciente,))
    try:
        assert uno(app, "select app.liberar_mensajes_trabados(10)") >= 1
        app.commit()  # como el worker: si no, las filas quedan bloqueadas por esta transacción
        assert uno(admin, "select estado from mensaje_bot where id = %s", viejo) == "recibido"
        assert uno(admin, "select estado from mensaje_bot where id = %s", reciente) == "procesando"
        assert uno(admin, "select count(*) from evento_bot where mensaje_id = %s and paso = 'error'", viejo) == 1
    finally:
        admin.execute("update mensaje_bot set estado = 'ejecutado' where id in (%s, %s)", (viejo, reciente))


def test_solo_lo_usa_el_worker_sin_contexto(app, admin):
    m = crear_establecimiento(admin, "Trabados con contexto")
    ctx(app, m["dueno"], m["est"], origen="bot")
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.liberar_mensajes_trabados(10)")


def test_los_minutos_tienen_que_ser_positivos(app):
    falla(app, psycopg.errors.InvalidParameterValue, "select app.liberar_mensajes_trabados(0)")
    falla(app, psycopg.errors.InvalidParameterValue, "select app.liberar_mensajes_trabados(null)")
