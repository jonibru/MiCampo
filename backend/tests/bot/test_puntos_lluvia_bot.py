"""Lluvias por punto en el bot (RF-35, RB-05, RB-07, RB-09, RB-17; pedido del 22/12/2026)."""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot.formato import formatear
from micampo.db import transaccion
from micampo.operaciones.puntos_lluvia import archivar_punto, crear_punto

HOY = date(2026, 12, 3)
AUDIO = "llovió en la casa 15, en Rivas 20, en estancia 40 y en lo de Gustavo 15"
CUATRO = [{"punto": "casa", "mm": 15}, {"punto": "Rivas", "mm": 20}, {"punto": "estancia", "mm": 40},
          {"punto": "Gustavo", "mm": 15}]


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "La Victoria")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    return datos


@pytest.fixture
def decir(worker, canal, enviar, modelo, est):
    """Manda un mensaje, con lo que extrae el modelo si hace falta, y devuelve la última respuesta."""
    def _decir(texto, consulta=None, **extraido):
        if extraido:
            modelo.extracciones[texto] = {"mm": None, "fecha_dicha": None, "punto": None, "puntos": None, **extraido}
        if consulta:
            modelo.consultas[texto] = {"consulta": "lluvia", **consulta}
        enviar(est["tel"], texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _decir


@pytest.fixture
def puntos(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        return {n: crear_punto(conn, n) for n in ("Casa", "Rivas", "Estancia", "Gustavo")}


def lluvias(admin, est):
    return admin.execute("select p.nombre, l.mm, l.fecha from lluvia l left join punto_lluvia p on p.id = l.punto_id "
                         "where l.establecimiento_id = %s and l.anulada_en is null order by p.nombre", (est["est"],)).fetchall()


def nombres(admin, est):
    return [f[0] for f in admin.execute("select nombre from punto_lluvia where establecimiento_id = %s order by nombre",
                                        (est["est"],))]


def test_varios_puntos_en_un_audio_van_en_un_bloque_con_el_promedio(decir, admin, est, puntos, modelo):
    texto = decir(AUDIO, puntos=CUATRO)
    assert ("Lluvia: promedio 22,5 mm en 4 puntos el jueves 3/12/2026.\n1. Casa: 15 mm.\n2. Rivas: 20 mm.\n"
            "3. Estancia: 40 mm.\n4. Gustavo: 15 mm.") in texto
    assert "nuevo" not in texto
    assert sum(x[0] == "extraer" for x in modelo.llamadas) == 1            # una sola lectura, no una por punto
    assert lluvias(admin, est) == []
    assert "cargué las 4" in decir("sí")
    assert [(n, mm) for n, mm, _ in lluvias(admin, est)] == [
        ("Casa", Decimal(15)), ("Estancia", Decimal(40)), ("Gustavo", Decimal(15)), ("Rivas", Decimal(20))]


def test_los_puntos_que_no_existen_se_crean_solo_con_el_si(decir, admin, est):
    texto = decir(AUDIO, puntos=CUATRO)
    assert "Casa, Rivas, Estancia y Gustavo son puntos de lluvia nuevos: los agrego." in texto
    assert nombres(admin, est) == []
    decir("sí")
    assert nombres(admin, est) == ["Casa", "Estancia", "Gustavo", "Rivas"]


def test_cancelar_no_crea_puntos(decir, admin, est):
    decir(AUDIO, puntos=CUATRO)
    decir("cancelar")
    assert (nombres(admin, est), lluvias(admin, est)) == ([], [])


def test_corregir_un_punto_recalcula_el_promedio(decir, admin, est, puntos):
    decir(AUDIO, puntos=CUATRO)
    texto = decir("la 2 fueron 25", mm=25)
    assert "promedio 23,8 mm" in texto and "2. Rivas: 25 mm." in texto and "1. Casa: 15 mm." in texto


def test_corregir_la_fecha_vale_para_todos(decir, admin, est, puntos, modelo):
    decir(AUDIO, puntos=CUATRO)
    modelo.elecciones["fue ayer"] = {"accion": "corregir", "cargas": []}
    assert "el miércoles 2/12/2026" in decir("fue ayer", fecha_dicha="ayer")
    decir("sí")
    assert {f for _, _, f in lluvias(admin, est)} == {date(2026, 12, 2)}


def test_corregir_dos_puntos_de_una_vez(decir, puntos, modelo):
    decir(AUDIO, puntos=CUATRO)
    modelo.elecciones["en rivas 25 y en casa 18"] = {"accion": "corregir", "cargas": [1, 2]}
    texto = decir("en rivas 25 y en casa 18", puntos=[{"punto": "Rivas", "mm": 25}, {"punto": "casa", "mm": 18}])
    assert "1. Casa: 18 mm." in texto and "2. Rivas: 25 mm." in texto


def test_sacar_un_punto(decir, admin, est, puntos):
    decir(AUDIO, puntos=CUATRO)
    texto = decir("la 3 no")
    assert "Estancia: 40" not in texto and "promedio 12,5 mm en 4 puntos" in texto and "Estancia queda en 0." in texto


def test_falta_la_fecha_se_pregunta_una_sola_vez(decir, puntos):
    assert decir(AUDIO, puntos=CUATRO, fecha_dicha="la semana que viene").startswith("No entendí la fecha")
    assert "promedio 22,5 mm en 4 puntos el miércoles 2/12/2026" in decir("ayer")


def test_faltan_los_mm_de_un_punto(decir, puntos):
    texto = decir("casa 15 y rivas no sé, llovió", puntos=[{"punto": "casa", "mm": 15}, {"punto": "Rivas", "mm": None}])
    assert texto.endswith("¿Cuántos mm llovieron en Rivas el jueves 3/12/2026?")
    texto = decir("20")
    assert "promedio 8,8 mm en 4 puntos" in texto and "Estancia y Gustavo quedan en 0." in texto


def test_un_solo_punto(decir, admin, est, puntos):
    assert decir("en rivas llovieron 20 mm", mm=20, punto="rivas") == (
        "Lluvia: 20 mm en Rivas el jueves 3/12/2026.\nCasa, Estancia y Gustavo quedan en 0.\nPromedio del día: 5 mm.\n"
        "¿La cargo? Si algo está mal, decime qué cambia.")
    assert decir("sí") == "Listo, cargué la lluvia: 20 mm en Rivas el jueves 3/12/2026."


def test_un_segundo_mensaje_del_mismo_dia_suma_al_primero(decir, puntos):
    decir("en rivas llovieron 20 mm", mm=20, punto="rivas")
    decir("sí")
    texto = decir("en la casa llovieron 10", mm=10, punto="casa")
    assert "Rivas ya tenía 20 mm ese día.\nEstancia y Gustavo quedan en 0.\nPromedio del día: 7,5 mm." in texto
    decir("sí")
    assert "llovieron 7,5 mm de promedio" in decir("¿cuánto llovió hoy?", {"periodo": "hoy"})


def test_la_general_vale_para_todos_los_puntos(decir, puntos):
    assert decir("llovieron 12 mm", mm=12) == (
        "Lluvia: 12 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia.")
    decir("sí")
    assert "llovieron 12 mm en Rivas" in decir("¿cuánto llovió en rivas?", {"periodo": "este_mes", "punto": "rivas"})
    assert "12 mm de lluvia general, que se suman a todos los puntos" in decir("en rivas llovieron 5", mm=5, punto="rivas")


def test_un_nombre_mal_transcripto_se_avisa(decir, admin, est, puntos):
    assert "Tomé «Ribas» como Rivas." in decir("en ribas llovieron 20 mm", mm=20, punto="Ribas")
    decir("sí")
    assert lluvias(admin, est)[0][0] == "Rivas" and len(nombres(admin, est)) == 4


@pytest.mark.parametrize("lugar", ["el campo", "todos lados", "La Victoria"])
def test_en_general_no_crea_un_punto(decir, admin, est, lugar):
    assert decir("llovieron 20 mm acá", mm=20, punto=lugar).startswith("Lluvia: 20 mm el jueves 3/12/2026.")
    decir("sí")
    assert lluvias(admin, est)[0][0] is None and nombres(admin, est) == []


def test_cambiar_el_lugar_antes_del_si(decir, admin, est, puntos):
    decir("en rivas llovieron 20 mm", mm=20, punto="Rivas")
    assert "20 mm en Casa" in decir("no, fue en la casa", punto="casa")
    decir("sí")
    assert [x[0] for x in lluvias(admin, est)] == ["Casa"]


def test_un_punto_archivado_se_pregunta(decir, admin, est, pool, puntos):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        archivar_punto(conn, puntos["Rivas"])
    assert "está archivado" in decir("en rivas llovieron 20 mm", mm=20, punto="Rivas")
    assert "20 mm en Casa" in decir("en la casa")


def test_el_encargado_tambien_agrega_un_punto(worker, canal, admin, enviar, modelo, est):
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (est["encargado"],)).fetchone()[0]
    modelo.extracciones["en el molino llovieron 9 mm"] = {"mm": 9, "punto": "molino"}
    for t in ("en el molino llovieron 9 mm", "sí"):
        enviar(tel, t)
        worker.procesar_todo()
    assert nombres(admin, est) == ["Molino"]


def test_consultas_por_promedio_y_por_punto(decir, puntos):
    decir(AUDIO, puntos=CUATRO)
    decir("sí")
    assert decir("¿cuánto llovió hoy?", {"periodo": "hoy"}) == (
        "Hoy (el 3/12) llovieron 22,5 mm de promedio en 1 día:\n- Casa: 15 mm\n- Estancia: 40 mm\n- Gustavo: 15 mm\n- Rivas: 20 mm")
    assert "llovieron 20 mm en Rivas" in decir("¿cuánto llovió en rivas?", {"periodo": "este_mes", "punto": "rivas"})
    assert decir("¿cuánto llovió en el molino?", {"periodo": "este_mes", "punto": "molino"}) == (
        "No tengo un punto de lluvia «molino». Los que hay: Casa, Estancia, Gustavo, Rivas.")


def test_el_historial_de_un_lote_muestra_el_promedio_del_dia(decir, puntos):
    decir(AUDIO, puntos=CUATRO)
    decir("sí")
    texto = decir("¿qué se hizo cuánto en el lote 1?", {"consulta": "historial", "lote": "lote 1", "pregunta": "que_se_hizo"})
    assert texto.count("llovieron") == 1 and "llovieron 22,5 mm (promedio de 4 puntos)" in texto


def test_el_modelo_recibe_los_puntos(decir, modelo, puntos):
    decir("llovieron 5 mm")
    assert "Puntos de lluvia: Casa, Estancia, Gustavo, Rivas." in modelo.contextos[-1][1]


def test_formato_de_whatsapp(decir, puntos):
    texto = formatear(decir(AUDIO, puntos=CUATRO))
    assert "🌧️ *Lluvia:* promedio 22,5 mm" in texto and "\n2. Rivas: 20 mm." in texto
