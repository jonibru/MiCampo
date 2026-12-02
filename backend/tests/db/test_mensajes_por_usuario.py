"""Mensajes del bot por usuario (RB-18, RF-38, decisión del equipo del 3/12/2026).

Cada usuario ve solo sus mensajes del bot y su línea de tiempo; el dueño ve todos los del establecimiento; el
encargado, aunque tenga los costos habilitados, solo los suyos. La cola del bot sigue andando.
"""
import uuid

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, filas, nuevo_telefono, uno


@pytest.fixture
def m(admin):
    """Establecimiento con dueño y dos encargados, cada uno con un mensaje en la cola."""
    e = crear_establecimiento(admin, "Mensajes")
    e["encargado2"] = uno(admin, "insert into usuario (nombre, telefono_whatsapp) values ('Encargado 2', %s) returning id",
                          nuevo_telefono())
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (e["encargado2"], e["est"]))
    admin.execute("update mensaje_bot set estado = 'ejecutado' where estado in ('recibido', 'procesando', 'esperando_confirmacion')")
    for quien in ("dueno", "encargado", "encargado2"):
        tel = uno(admin, "select telefono_whatsapp from usuario where id = %s", e[quien])
        e[f"msg_{quien}"] = uno(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', %s, null, now())",
                                f"wamid.{uuid.uuid4().hex}", tel, f"Sueldo de {quien}: 1.500.000 pesos")
    return e


def mensajes(app):
    return {r[0] for r in filas(app, "select id from mensaje_bot")}


def eventos(app):
    return {r[0] for r in filas(app, "select mensaje_id from evento_bot")}


def test_el_dueno_ve_todos_los_mensajes_del_establecimiento(app, m):
    ctx(app, m["dueno"], m["est"])
    todos = {m["msg_dueno"], m["msg_encargado"], m["msg_encargado2"]}
    assert mensajes(app) == todos and eventos(app) == todos


@pytest.mark.parametrize("visibilidad", ["sin_costos", "costos", "todo"])
def test_el_encargado_ve_solo_sus_mensajes_aunque_tenga_costos(app, m, visibilidad):
    ctx(app, m["dueno"], m["est"])
    app.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, m["est"]))
    for quien in ("encargado", "encargado2"):
        ctx(app, m[quien], m["est"])
        assert mensajes(app) == {m[f"msg_{quien}"]}, quien
        assert eventos(app) == {m[f"msg_{quien}"]}, quien
        assert uno(app, "select count(*) from mensaje_bot where texto like 'Sueldo de dueno%%'") == 0


def test_el_encargado_no_lee_el_mensaje_de_otro_por_las_funciones_del_bot(app, m):
    """app.actualizar_mensaje devuelve el mensaje entero: no puede servir para leer el de otro."""
    ctx(app, m["encargado"], m["est"], origen="bot")
    for funcion in ("select app.actualizar_mensaje(%s, p_transcripcion => 'x')",
                    "select app.registrar_evento(%s, 'validacion')"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="otra persona"):
            with app.transaction():
                app.execute(funcion, (m["msg_dueno"],))


def test_la_cola_sigue_andando_con_el_contexto_de_quien_manda(app, m):
    """El worker toma sin contexto y procesa cada mensaje con el contexto de su autor (y el dueño, cualquiera)."""
    tomado = filas(app, "select id, usuario_id, establecimiento_id from app.tomar_mensaje()")
    assert len(tomado) == 1
    id_, usuario, est = tomado[0]
    ctx(app, usuario, est, origen="bot")
    app.execute("select app.registrar_evento(%s, 'transcripto')", (id_,))
    estado = uno(app, "select (app.actualizar_mensaje(%s, p_estado => 'esperando_confirmacion', "
                      "p_borrador => '{\"tipo\": \"costo_general\"}')).estado", id_)
    assert estado == "esperando_confirmacion"
    ctx(app, m["dueno"], m["est"], origen="bot")
    app.execute("select app.actualizar_mensaje(%s, 'ejecutado')", (m["msg_encargado2"],))


def test_la_auditoria_de_los_mensajes_no_la_ve_el_encargado(app, m):
    ctx(app, m["encargado"], m["est"])
    assert uno(app, "select count(*) from auditoria where tabla in ('mensaje_bot', 'evento_bot')") == 0
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from auditoria where tabla = 'mensaje_bot'") >= 3


def test_otro_establecimiento_no_ve_nada(app, m, admin):
    otro = crear_establecimiento(admin, "Mensajes otro")
    ctx(app, otro["dueno"], otro["est"])
    assert mensajes(app) & {m["msg_dueno"], m["msg_encargado"], m["msg_encargado2"]} == set()
