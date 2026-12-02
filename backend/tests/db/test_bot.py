"""Mensajes y eventos del bot (RB-01, RB-02, RB-15, RB-22, RF-38, RNF-05, HU-04, HU-09)."""
import uuid

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Bot")


def telefono(admin, usuario):
    return uno(admin, "select telefono_whatsapp from usuario where id = %s", usuario)


def encolar(app, tel, texto="Llovieron 20 mm", enviado="2026-12-01 10:00-03", id_canal=None, tipo="texto", media=None):
    return filas(app, "select * from app.encolar_mensaje('whatsapp', %s, %s, %s, %s, %s, %s)",
                 id_canal or f"wamid.{uuid.uuid4().hex}", tel, tipo, texto if tipo == "texto" else None, media, enviado)[0]


def limpiar_cola(admin):
    """Los mensajes de otros tests no deben interferir con el orden de la cola."""
    admin.execute("update mensaje_bot set estado = 'ejecutado' where estado in ('recibido', 'procesando', 'esperando_confirmacion')")


def test_el_mismo_mensaje_dos_veces_genera_un_solo_registro(app, admin, m):
    tel = telefono(admin, m["dueno"])
    primero = encolar(app, tel, id_canal="wamid.repetido-" + str(m["est"]))
    segundo = encolar(app, tel, id_canal="wamid.repetido-" + str(m["est"]))
    assert primero[1] is True and segundo[1] is False
    assert primero[0] == segundo[0]
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from mensaje_bot where id = %s", primero[0]) == 1
    assert uno(app, "select count(*) from evento_bot where mensaje_id = %s", primero[0]) == 1


def test_identifica_a_la_persona_y_su_establecimiento(app, admin, m):
    mensaje, nuevo, usuario, est = encolar(app, telefono(admin, m["encargado"]))
    assert (usuario, est) == (m["encargado"], m["est"])


def test_un_numero_desconocido_queda_en_la_cola_sin_persona_ni_establecimiento(app, admin):
    limpiar_cola(admin)
    mensaje, nuevo, usuario, est = encolar(app, "+5491100000000", enviado="2026-01-01 08:00-03")
    assert nuevo and usuario is None and est is None
    # El bot lo toma igual, para responder que el número no está registrado (RB-15).
    assert filas(app, "select id, usuario_id from app.tomar_mensaje()") == [(mensaje, None)]


def test_un_usuario_dado_de_baja_no_se_identifica(app, admin, m):
    otro = crear_establecimiento(admin, "Baja")
    admin.execute("update usuario set activo = false where id = %s", (otro["encargado"],))
    _, _, usuario, est = encolar(app, telefono(admin, otro["encargado"]))
    assert usuario is None and est is None


def test_usa_el_ultimo_establecimiento_si_la_membresia_sigue_activa(app, admin):
    a = crear_establecimiento(admin, "Último A")
    b = crear_establecimiento(admin, "Último B")
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')", (a["dueno"], b["est"]))
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (b["est"], a["dueno"]))
    assert encolar(app, telefono(admin, a["dueno"]))[3] == b["est"]
    admin.execute("update membresia set activa = false where usuario_id = %s and establecimiento_id = %s", (a["dueno"], b["est"]))
    assert encolar(app, telefono(admin, a["dueno"]))[3] == a["est"]


def test_un_borrador_por_vez_por_persona_y_en_el_orden_en_que_se_enviaron(app, admin, m):
    limpiar_cola(admin)
    tel = telefono(admin, m["dueno"])
    segundo = encolar(app, tel, "segundo", enviado="2026-12-01 10:05-03")[0]
    primero = encolar(app, tel, "primero", enviado="2026-12-01 10:00-03")[0]
    otro = encolar(app, telefono(admin, m["encargado"]), "del encargado", enviado="2026-12-01 10:10-03")[0]
    assert filas(app, "select id from app.tomar_mensaje()") == [(primero,)]
    # Mientras el primero se procesa, no se toma otro mensaje del dueño: el siguiente es el del encargado.
    assert filas(app, "select id from app.tomar_mensaje()") == [(otro,)]
    assert filas(app, "select id from app.tomar_mensaje()") == []


def test_la_respuesta_a_una_confirmacion_no_queda_trabada_en_la_cola(app, admin, m):
    """RB-22: con un borrador esperando, el próximo mensaje de la persona se toma (puede ser el "Sí")."""
    limpiar_cola(admin)
    tel = telefono(admin, m["dueno"])
    audio1 = encolar(app, tel, "pulvericé el 3", enviado="2026-12-01 10:00-03")[0]
    audio2 = encolar(app, tel, "llovieron 20", enviado="2026-12-01 10:01-03")[0]
    assert filas(app, "select id from app.tomar_mensaje()") == [(audio1,)]
    ctx(app, m["dueno"], m["est"], origen="bot")
    app.execute("select app.actualizar_mensaje(%s, 'esperando_confirmacion')", (audio1,))
    app.execute("select app.fijar_contexto(null, null, 'sistema')")
    # El segundo audio llegó antes que la respuesta: se toma, no es una respuesta y queda en espera.
    assert filas(app, "select id from app.tomar_mensaje()") == [(audio2,)]
    ctx(app, m["dueno"], m["est"], origen="bot")
    app.execute("select app.actualizar_mensaje(%s, 'en_espera')", (audio2,))
    app.execute("select app.fijar_contexto(null, null, 'sistema')")
    si = encolar(app, tel, "Sí", enviado="2026-12-01 10:02-03")[0]
    assert filas(app, "select id from app.tomar_mensaje()") == [(si,)]       # la respuesta pasa
    ctx(app, m["dueno"], m["est"], origen="bot")
    app.execute("select app.actualizar_mensaje(%s, 'ejecutado')", (audio1,))
    app.execute("select app.actualizar_mensaje(%s, 'ejecutado')", (si,))
    app.execute("select app.fijar_contexto(null, null, 'sistema')")
    # Resuelta la confirmación, vuelve el que estaba en espera.
    assert filas(app, "select id from app.tomar_mensaje()") == [(audio2,)]


def test_dos_mensajes_de_la_misma_persona_no_quedan_en_proceso_a_la_vez(admin, m):
    """La base lo garantiza aunque haya dos workers (índice único parcial)."""
    tel = telefono(admin, m["dueno"])
    with admin.transaction():
        uno_ = filas(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'a', null, now())",
                     f"wamid.{uuid.uuid4().hex}", tel)[0][0]
        dos = filas(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'b', null, now())",
                    f"wamid.{uuid.uuid4().hex}", tel)[0][0]
        admin.execute("update mensaje_bot set estado = 'procesando' where id = %s", (uno_,))
        falla(admin, psycopg.errors.UniqueViolation, "update mensaje_bot set estado = 'procesando' where id = %s", dos)
        raise psycopg.Rollback()


def test_actualizar_no_pisa_lo_que_no_se_manda_y_guarda_las_metricas(app, admin, m):
    mensaje = encolar(app, telefono(admin, m["dueno"]))[0]
    ctx(app, m["dueno"], m["est"], origen="bot")
    app.execute("select app.actualizar_mensaje(%s, p_transcripcion => 'hola', p_borrador => '{\"tipo\": \"lluvia\"}')", (mensaje,))
    app.execute("select app.actualizar_mensaje(%s, p_estado => 'esperando_confirmacion', "
                "p_metricas => '{\"version_prompt\": \"v1\", \"tokens_entrada\": 120, \"costo_usd\": 0.0003}')", (mensaje,))
    assert filas(app, "select transcripcion, borrador ->> 'tipo', estado, version_prompt, tokens_entrada "
                      "from mensaje_bot where id = %s", mensaje) == [
        ("hola", "lluvia", "esperando_confirmacion", "v1", 120)]
    falla(app, psycopg.errors.CheckViolation, "select app.actualizar_mensaje(%s, 'inventado')", mensaje)


def test_los_eventos_arman_la_linea_de_tiempo(app, admin, m):
    mensaje = encolar(app, telefono(admin, m["dueno"]))[0]
    ctx(app, m["dueno"], m["est"], origen="bot")
    app.execute("select app.registrar_evento(%s, 'transcripto', '{\"segundos\": 3}', 2100)", (mensaje,))
    app.execute("select app.registrar_evento(%s, 'borrador')", (mensaje,))
    assert [r[0] for r in filas(app, "select paso from evento_bot where mensaje_id = %s order by creado_en", mensaje)] == [
        "recibido", "transcripto", "borrador"]
    falla(app, psycopg.errors.CheckViolation, "select app.registrar_evento(%s, 'paso_inventado')", mensaje)


def test_el_backend_no_escribe_las_tablas_directamente(app, m):
    ctx(app, m["dueno"], m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into mensaje_bot (id_canal, telefono, tipo, texto, enviado_en) values ('x', '+5491100000001', 'texto', 'x', now())")
    falla(app, psycopg.errors.InsufficientPrivilege, "update mensaje_bot set estado = 'ejecutado'")
    falla(app, psycopg.errors.InsufficientPrivilege, "update evento_bot set paso = 'error'")


def test_cada_establecimiento_ve_solo_sus_mensajes(app, admin, m):
    otro = crear_establecimiento(admin, "Bot ajeno")
    mio = encolar(app, telefono(admin, m["dueno"]))[0]
    ajeno = encolar(app, telefono(admin, otro["dueno"]))[0]
    desconocido = encolar(app, "+5491100000002")[0]
    # El dueño ve todos los mensajes de su establecimiento; el encargado, solo los suyos (test_mensajes_por_usuario.py).
    ctx(app, m["dueno"], m["est"])
    visibles = {r[0] for r in filas(app, "select id from mensaje_bot")}
    assert mio in visibles and ajeno not in visibles and desconocido not in visibles
    assert uno(app, "select count(*) from evento_bot where mensaje_id = %s", ajeno) == 0
    assert uno(app, "select count(*) from evento_bot where mensaje_id = %s", mio) == 1


def test_sin_contexto_no_se_ve_ningun_mensaje(app, admin, m):
    encolar(app, telefono(admin, m["dueno"]))
    assert uno(app, "select count(*) from mensaje_bot") == 0


def test_no_se_puede_actualizar_ni_anotar_un_mensaje_de_otro_establecimiento(app, admin, m):
    """RNF-16: las funciones del bot exigen que el mensaje sea del establecimiento del contexto."""
    otro = crear_establecimiento(admin, "Bot vecino")
    ajeno = encolar(app, telefono(admin, otro["dueno"]))[0]
    ctx(app, m["dueno"], m["est"], origen="bot")
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.actualizar_mensaje(%s, 'cancelado')", ajeno)
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.registrar_evento(%s, 'error')", ajeno)
    # Sin contexto tampoco: el mensaje tiene establecimiento.
    app.execute("select app.fijar_contexto(null, null, 'sistema')")
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.actualizar_mensaje(%s, 'cancelado')", ajeno)


def test_un_mensaje_de_numero_desconocido_se_actualiza_sin_contexto(app):
    mensaje = encolar(app, "+5491100000003")[0]
    app.execute("select app.actualizar_mensaje(%s, 'rechazado')", (mensaje,))
    app.execute("select app.registrar_evento(%s, 'respuesta_usuario')", (mensaje,))
