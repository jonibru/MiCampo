"""Consulta "¿cuánto llovió este mes?" por el bot (RB-17, RB-18, RF-35, RNF-16)."""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import consultas
from micampo.db import transaccion
from micampo.operaciones.lluvias import cargar_lluvia


@pytest.fixture
def est(admin, pool):
    datos = crear_establecimiento(admin, "Consulta lluvias")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos[rol],)).fetchone()[0]
    hoy = date(2026, 12, 3)
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        for fecha, mm in [(date(2026, 12, 1), 10), (date(2026, 12, 1), 2.5), (date(2026, 12, 2), 20),
                          (date(2026, 11, 15), 40), (date(2026, 10, 3), 8)]:
            cargar_lluvia(conn, fecha, mm, hoy)
    return datos


def estado(admin, mensaje):
    return admin.execute("select estado from mensaje_bot where id = %s", (mensaje,)).fetchone()[0]


def test_cuanto_llovio_este_mes(worker, canal, admin, enviar, est, modelo):
    m = enviar(est["tel_dueno"], "¿cuánto llovió este mes?")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Este mes (del 1/12 al 3/12) llovieron 32,5 mm en 2 días:\n- 1/12: 12,5 mm\n- 2/12: 20 mm"
    assert estado(admin, m) == "consulta_respondida"
    # El modelo solo eligió la consulta; no hubo extracción ni carga.
    assert [llamada[0] for llamada in modelo.llamadas] == ["clasificar", "elegir_consulta"]
    pasos = [r[0] for r in admin.execute("select paso from evento_bot where mensaje_id = %s order by creado_en", (m,))]
    assert pasos == ["recibido", "borrador", "ejecutado", "respuesta"]   # lo que se respondió


def test_el_encargado_tambien_consulta_lluvias(worker, canal, enviar, est):
    """RB-18: las lluvias son cargas; el encargado las consulta aunque no tenga costos habilitados."""
    enviar(est["tel_encargado"], "¿cuánto llovió el mes pasado?")
    worker.procesar_todo()
    assert canal.ultimo().texto == "En noviembre (del 1/11 al 30/11) llovieron 40 mm en 1 día."


def test_un_mes_nombrado(worker, canal, enviar, est):
    enviar(est["tel_dueno"], "cuánto llovió en octubre")
    worker.procesar_todo()
    assert canal.ultimo().texto == "En octubre de 2026 (del 1/10 al 31/10) llovieron 8 mm en 1 día."


def test_sin_lluvias_en_el_periodo(worker, canal, enviar, est, admin, pool):
    otro = crear_establecimiento(admin, "Consulta seca")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    enviar(tel, "¿cuánto llovió esta semana?")
    worker.procesar_todo()
    assert canal.ultimo().texto == "No hay lluvias cargadas esta semana (del 30/11 al 3/12)."


def test_aislamiento_cada_uno_suma_solo_sus_lluvias(worker, canal, enviar, est, admin):
    """RNF-16: el vecino con 32,5 mm cargados no aparece en la consulta de otro establecimiento."""
    otro = crear_establecimiento(admin, "Consulta vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    enviar(tel, "¿cuánto llovió este mes?")
    worker.procesar_todo()
    assert canal.ultimo().texto == "No hay lluvias cargadas este mes (del 1/12 al 3/12)."


def test_las_lluvias_anuladas_no_cuentan(worker, canal, enviar, est, admin):
    admin.execute("update lluvia set anulada_en = now(), anulada_por = creado_por "
                  "where establecimiento_id = %s and fecha = '2026-12-02'", (est["est"],))
    enviar(est["tel_dueno"], "¿cuánto llovió este mes?")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Este mes (del 1/12 al 3/12) llovieron 12,5 mm en 1 día."


def test_una_consulta_que_todavia_no_existe(worker, canal, admin, enviar, est):
    m = enviar(est["tel_dueno"], "¿cuánto vendí este año?")              # ventas: piloto 2
    worker.procesar_todo()
    assert canal.ultimo().texto == consultas.NO_DISPONIBLE
    assert estado(admin, m) == "consulta_respondida"


def test_un_periodo_sin_sentido_no_se_adivina(worker, canal, enviar, est):
    enviar(est["tel_dueno"], "¿cuánto llovió en 2030?")
    worker.procesar_todo()
    assert canal.ultimo().texto == consultas.NO_ENTENDI_PERIODO


def test_la_consulta_cuenta_hasta_el_dia_en_que_se_mando(worker, canal, enviar, est, pool, reloj):
    """Una lluvia cargada después (con fecha posterior al mensaje) no entra en "este mes" de ese mensaje.

    Mandado el 1/12 a las 23:50 y procesado el 2/12 (dentro de los 30 minutos de la regla de mensajes demorados)."""
    from datetime import datetime
    from micampo.fechas import ZONA
    reloj.momento = datetime(2026, 12, 2, 0, 10, tzinfo=ZONA)
    enviar(est["tel_dueno"], "¿cuánto llovió este mes?", enviado_en=datetime(2026, 12, 1, 23, 50, tzinfo=ZONA))
    worker.procesar_todo()
    assert canal.ultimo().texto == "Este mes (el 1/12) llovieron 12,5 mm en 1 día."
