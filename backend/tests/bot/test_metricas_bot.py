"""Métricas del bot (pedido del 17/12/2026; RNF-12, HU-09): las vistas metrica_bot_* y el reporte.

Cada escenario es una conversación de verdad con el worker (lluvias, con el modelo falso) y después se mira qué dicen
las vistas de ese establecimiento.
"""
import uuid
from datetime import date, timedelta

import pytest
from db.helpers import crear_establecimiento
from herramientas import metricas_bot
from psycopg.rows import dict_row


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, f"Bot métricas {uuid.uuid4().hex[:6]}")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    return datos


def conversar(worker, enviar, tel, *mensajes):
    ids = []
    for m in mensajes:
        ids.append(enviar(tel, m))
        worker.procesar_todo()
    return ids


def carga(admin, mensaje_id) -> dict:
    return admin.cursor(row_factory=dict_row).execute(
        "select * from metrica_bot_carga where mensaje_id = %s", (mensaje_id,)).fetchone()


def mensaje(admin, mensaje_id) -> dict:
    return admin.cursor(row_factory=dict_row).execute(
        "select * from metrica_bot_mensaje where mensaje_id = %s", (mensaje_id,)).fetchone()


def semana(admin, est) -> dict:
    return admin.cursor(row_factory=dict_row).execute(
        "select * from metrica_bot_semana where establecimiento_id = %s", (est["est"],)).fetchone()


def test_carga_al_primer_si(worker, admin, enviar, est):
    m, si = conversar(worker, enviar, est["tel"], "ayer llovieron 20 mm", "Sí")
    c = carga(admin, m)
    assert (c["tipos"], c["cargas"], c["ejecutadas"], c["vueltas"], c["primer_si"], c["trabada"]) == (
        ["lluvia"], 1, 1, 1, True, False)
    assert c["costo_usd"] > 0 and c["texto"] == "ayer llovieron 20 mm"
    assert mensaje(admin, si)["es_respuesta"] is True


def test_una_correccion_cuenta_la_vuelta_y_el_campo(worker, admin, enviar, est):
    m, *_ = conversar(worker, enviar, est["tel"], "llovieron 20 mm", "fueron 25 mm", "Sí")
    c = carga(admin, m)
    assert (c["vueltas"], c["correcciones"], c["campos_corregidos"], c["primer_si"], c["trabada"]) == (
        2, 1, ["mm"], False, False)


def test_dos_respuestas_sin_avance_es_una_conversacion_trabada(worker, admin, enviar, est):
    m, *_ = conversar(worker, enviar, est["tel"], "llovieron 20 mm", "bla bla", "ehh qué sé yo")
    c = carga(admin, m)
    assert (c["sin_avance"], c["ejecutadas"], c["trabada"]) == (2, 0, True)


def test_una_carga_vencida_es_trabada(worker, admin, enviar, est, reloj):
    m, = conversar(worker, enviar, est["tel"], "llovieron 9 mm")
    reloj.avanzar(minutes=181)
    conversar(worker, enviar, est["tel"], "llovieron 4 mm")
    c = carga(admin, m)
    assert (c["estado"], c["trabada"], c["primer_si"]) == ("vencido", True, False)


def test_el_error_que_pasa_el_si_anulada_y_corregida_en_el_panel(worker, admin, enviar, est, reloj):
    anulada, _ = conversar(worker, enviar, est["tel"], "llovieron 11 mm", "Sí")
    conversar(worker, enviar, est["tel"], "deshacer", "Sí")
    reloj.avanzar(minutes=1)
    corregida, _ = conversar(worker, enviar, est["tel"], "llovieron 12 mm", "Sí")
    lluvia = admin.execute("select id from lluvia where mensaje_id = %s", (corregida,)).fetchone()[0]
    with admin.transaction():               # alguien la corrige desde el panel
        admin.execute("select set_config('app.usuario_id', %s, true), set_config('app.establecimiento_id', %s, true),"
                      " set_config('app.origen', 'panel', true)", (str(est["dueno"]), str(est["est"])))
        admin.execute("update lluvia set mm = 13 where id = %s", (lluvia,))
    assert (carga(admin, anulada)["anuladas"], carga(admin, anulada)["corregidas_panel"]) == (1, 0)
    assert (carga(admin, corregida)["anuladas"], carga(admin, corregida)["corregidas_panel"]) == (0, 1)
    s = semana(admin, est)
    assert (s["con_carga"], s["anuladas"], s["corregidas_panel"]) == (2, 1, 1)


def test_un_mensaje_que_queda_en_espera_deja_su_paso(worker, admin, enviar, est, reloj):
    """Antes no dejaba rastro: el "Sí" del 17/12 esperó 18 minutos sin que se viera en ningún lado."""
    base = reloj() - timedelta(minutes=20)
    segundo = enviar(est["tel"], "llovieron 7 mm", enviado_en=base + timedelta(minutes=10))
    primero = enviar(est["tel"], "anoche llovieron 30 mm", enviado_en=base)
    worker.procesar_todo()
    paso = admin.execute("select detalle from evento_bot where mensaje_id = %s and paso = 'en_espera'",
                         (segundo,)).fetchone()[0]
    assert paso == {"motivo": "llego_antes_de_la_pregunta", "pendiente": str(primero)}
    assert mensaje(admin, segundo)["estuvo_en_espera"] is True
    assert mensaje(admin, primero)["estuvo_en_espera"] is False


def test_consultas_no_disponibles_fuera_de_tema_y_demora(worker, admin, enviar, est):
    vendi, lindo, lluvia = conversar(worker, enviar, est["tel"], "¿cuánto vendí este mes?", "qué lindo día",
                                     "¿cuánto llovió este mes?")
    assert (mensaje(admin, vendi)["intencion"], mensaje(admin, vendi)["consulta"]) == ("consulta", "no_disponible")
    assert mensaje(admin, lindo)["estado"] == "fuera_de_tema"
    for m in (vendi, lindo, lluvia):
        fila = mensaje(admin, m)
        assert fila["sin_respuesta"] is False and fila["demora_s"] >= 0
    s = semana(admin, est)
    assert (s["mensajes"], s["consultas"], s["no_disponibles"], s["fuera_de_tema"], s["conversaciones_carga"]) == (
        3, 2, 1, 1, 0)
    assert s["semana"] == date(2026, 11, 30)          # lunes de la semana del jueves 3/12/2026 (reloj de los tests)


def test_un_mensaje_que_el_bot_no_contesto_cuenta_como_sin_respuesta(admin, enviar, est):
    m = enviar(est["tel"], "llovieron 3 mm")
    admin.execute("update mensaje_bot set estado = 'ejecutado' where id = %s", (m,))   # terminó y no respondió nada
    assert mensaje(admin, m)["sin_respuesta"] is True
    assert semana(admin, est)["sin_respuesta"] == 1


def test_cada_establecimiento_por_separado(worker, admin, enviar, est):
    otro = crear_establecimiento(admin, f"Bot métricas otro {uuid.uuid4().hex[:6]}")
    tel_otro = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    conversar(worker, enviar, est["tel"], "llovieron 20 mm", "Sí")
    conversar(worker, enviar, tel_otro, "llovieron 5 mm", "bla bla", "ehh qué sé yo")
    mio, suyo = semana(admin, est), semana(admin, otro)
    assert (mio["con_carga"], mio["primer_si"], mio["pct_primer_si"], mio["trabadas"]) == (1, 1, 100, 0)
    assert (suyo["con_carga"], suyo["trabadas"], suyo["pct_trabadas"]) == (0, 1, 100)


def test_el_backend_no_lee_las_metricas(admin):
    for vista in ("metrica_bot_mensaje", "metrica_bot_carga", "metrica_bot_semana"):
        for rol in ("micampo_app", "anon", "authenticated"):
            assert not admin.execute("select has_table_privilege(%s, %s, 'select')",
                                     (rol, f"public.{vista}")).fetchone()[0], (rol, vista)


def test_el_reporte_muestra_las_semanas_y_las_trabadas_de_cada_establecimiento(worker, admin, enviar, est):
    conversar(worker, enviar, est["tel"], "llovieron 20 mm", "Sí")
    trabada, *_ = conversar(worker, enviar, est["tel"], "llovieron 5 mm", "bla bla", "ehh qué sé yo")
    nombre = admin.execute("select nombre from establecimiento where id = %s", (est["est"],)).fetchone()[0]
    semanas, trabadas = metricas_bot.leer(admin, date(2026, 11, 30), nombre)
    assert [s["establecimiento"] for s in semanas] == [nombre]
    texto = metricas_bot.reporte(semanas, trabadas)
    assert texto.startswith(f"== {nombre} ==")
    assert "% 1er Sí" in texto and "30/11" in texto
    assert f"«llovieron 5 mm» {trabada}" in texto
    assert metricas_bot.reporte([], []) == "No hay mensajes del bot en el período."
