"""app.tomar_recordatorio: qué pregunta sin responder toca recordar (RB-22, RNF-16)."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

AHORA = datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc)
SQL = "select id from app.tomar_recordatorio(%s)"


@pytest.fixture
def m(admin):
    datos = crear_establecimiento(admin, "Recordatorio")
    datos["tel"] = uno(admin, "select telefono_whatsapp from usuario where id = %s", datos["dueno"])
    yield datos
    admin.execute("update mensaje_bot set estado = 'ejecutado' where establecimiento_id = %s", (datos["est"],))


def encolar(admin, tel, estado, enviado_en=AHORA - timedelta(minutes=30), **borrador):
    mensaje = uno(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'llovieron 20', null, %s)",
                  f"wamid.{uuid.uuid4().hex}", tel, enviado_en)
    admin.execute("update mensaje_bot set estado = %s, borrador = %s where id = %s",
                  (estado, json.dumps({k: v.isoformat() for k, v in borrador.items()}), mensaje))
    return mensaje


def preguntar(admin, tel, recordar=0, vence=150, **kw):
    """Una pregunta que toca recordar dentro de `recordar` minutos y vence dentro de `vence`."""
    return encolar(admin, tel, "esperando_confirmacion", recordar_en=AHORA + timedelta(minutes=recordar),
                   vence_en=AHORA + timedelta(minutes=vence), **kw)


def test_devuelve_la_que_toca(app, admin, m):
    mensaje = preguntar(admin, m["tel"])
    assert filas(app, SQL, AHORA) == [(mensaje,)]


@pytest.mark.parametrize("plazos", [{"recordar": 1}, {"vence": 0}, {"vence": -5}])
def test_antes_de_tiempo_o_vencida_no(app, admin, m, plazos):
    preguntar(admin, m["tel"], **plazos)
    assert filas(app, SQL, AHORA) == []


def test_sin_hora_de_recordar_no(app, admin, m):
    """Ya se recordó, o la pregunta es de antes de este cambio."""
    encolar(admin, m["tel"], "esperando_confirmacion", vence_en=AHORA + timedelta(hours=1))
    assert filas(app, SQL, AHORA) == []


@pytest.mark.parametrize("estado,cuantas", [("recibido", 0), ("procesando", 0), ("en_espera", 1), ("ejecutado", 1)])
def test_con_un_mensaje_de_la_persona_sin_atender_no(app, admin, m, estado, cuantas):
    preguntar(admin, m["tel"])
    encolar(admin, m["tel"], estado)
    assert len(filas(app, SQL, AHORA)) == cuantas


def test_fuera_de_las_24_horas_de_whatsapp_no(app, admin, m):
    preguntar(admin, m["tel"], enviado_en=AHORA - timedelta(hours=24))
    assert filas(app, SQL, AHORA) == []


def test_mientras_uno_la_tiene_la_persona_queda_tomada(app_url, admin, m):
    """El candado es el mismo de app.tomar_mensaje: ni otro worker la recuerda ni se toma un «Sí» hasta que termine."""
    mensaje = preguntar(admin, m["tel"])
    with psycopg.connect(app_url) as uno_, psycopg.connect(app_url) as otro:
        assert filas(uno_, SQL, AHORA) == [(mensaje,)]
        assert filas(otro, SQL, AHORA) == []
        otro.rollback()
        si = encolar(admin, m["tel"], "recibido")
        assert filas(otro, "select id from app.tomar_mensaje()") == []
        otro.rollback()
        uno_.rollback()
        assert filas(otro, "select id from app.tomar_mensaje()") == [(si,)]
        otro.rollback()


def test_solo_la_usa_el_worker_sin_contexto(app, admin, m):
    """RNF-16: devuelve el mensaje de cualquier persona; con un usuario en el contexto se rechaza."""
    preguntar(admin, m["tel"])
    ctx(app, m["dueno"], m["est"], origen="bot")
    falla(app, psycopg.errors.InsufficientPrivilege, SQL, AHORA)


def test_la_hora_es_obligatoria(app):
    falla(app, psycopg.errors.InvalidParameterValue, SQL, None)
