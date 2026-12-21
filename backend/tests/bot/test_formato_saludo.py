"""Formato de la ayuda (títulos en negrita, emojis, renglones en blanco, link al panel) y saludo "Hola {nombre}" en el
primer mensaje del día. RB-26, RB-27, RNF-11."""
from datetime import timedelta

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.worker import Worker

PANEL = "https://micampo-panel.pages.dev/inicio"


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "La Esperanza")
    admin.execute("update usuario set nombre = 'María José Pérez' where id = %s", (datos["dueno"],))
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    return datos


@pytest.fixture
def worker_saluda(pool, canal, modelo, reloj):
    return Worker(pool, canal, modelo, reloj, panel_url=PANEL, saludar=True)


def test_la_ayuda_tiene_titulos_en_negrita_emojis_y_renglones_en_blanco():
    t = textos.ayuda("La Esperanza", PANEL)
    assert t.index("*CARGAR DATOS*") < t.index("*CONSULTAR INFORMACIÓN*")
    for titulo in ("*Lluvias*", "*Labores*", "*Compras de productos*", "*Gasoil*", "*Deshacer lo último*"):
        assert titulo in t
    assert t.startswith("*CARGAR DATOS* ✍️\n\n")
    assert "🌧️ *Lluvias*\n«llovieron 20 mm ayer»\n\n" in t           # el título, el ejemplo abajo y un renglón vacío
    assert t.endswith(f"Para revisar en detalle tenés el panel de La Esperanza en {PANEL}")
    assert "\n\n\n" not in t


def test_la_ayuda_sin_panel_no_nombra_ningun_link():
    assert "http" not in textos.ayuda("La Esperanza", None) and "panel" not in textos.ayuda("La Esperanza", None)


def test_la_ayuda_del_bot_nombra_el_establecimiento_y_el_panel(worker_saluda, canal, enviar, est):
    enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    worker_saluda.procesar_todo()
    assert canal.textos() == [textos.saludar("María", textos.ayuda("La Esperanza", PANEL))]
    assert "panel de La Esperanza en " + PANEL in canal.ultimo().texto


def test_el_primer_mensaje_del_dia_saluda_con_el_primer_nombre(worker_saluda, canal, enviar, est):
    enviar(est["tel_dueno"], "llovieron 20 mm ayer")
    worker_saluda.procesar_todo()
    assert canal.ultimo().texto.startswith("Hola María 👋\n\nLluvia: ")
    assert canal.ultimo().opciones == ["Sí", "Corregir", "Cancelar"]       # el saludo no le saca los botones


def test_el_segundo_mensaje_del_dia_no_saluda(worker_saluda, canal, enviar, est):
    enviar(est["tel_dueno"], "llovieron 20 mm ayer")
    worker_saluda.procesar_todo()
    enviar(est["tel_dueno"], "Sí")
    worker_saluda.procesar_todo()
    assert canal.ultimo().texto.startswith("Listo, cargué")
    assert [t for t in canal.textos() if "Hola" in t] == [canal.textos()[0]]


def test_al_dia_siguiente_vuelve_a_saludar(worker_saluda, canal, enviar, est, reloj):
    enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    worker_saluda.procesar_todo()
    reloj.avanzar(days=1)
    enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    worker_saluda.procesar_todo()
    assert [t.startswith("Hola María") for t in canal.textos()] == [True, True]


def test_cada_persona_se_saluda_por_su_nombre(worker_saluda, canal, enviar, est):
    enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    enviar(est["tel_encargado"], "¿Qué puedo cargar?")
    worker_saluda.procesar_todo()
    assert canal.textos(est["tel_dueno"])[0].startswith("Hola María 👋")
    assert canal.textos(est["tel_encargado"])[0].startswith("Hola Encargado 👋")


def test_un_mensaje_demorado_no_gasta_el_saludo(worker_saluda, canal, enviar, est, reloj):
    enviar(est["tel_dueno"], "hola", enviado_en=reloj() - timedelta(minutes=45))
    worker_saluda.procesar_todo()
    assert canal.enviados == []
    enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    worker_saluda.procesar_todo()
    assert canal.ultimo().texto.startswith("Hola María 👋")


def test_sin_saludar_activado_el_bot_no_saluda(worker, canal, enviar, est):
    enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    worker.procesar_todo()
    assert not canal.ultimo().texto.startswith("Hola")


def test_el_saludo_no_le_saca_el_formato_a_la_respuesta():
    from micampo.bot.formato import formatear
    assert formatear("Hola María 👋\n\nListo, cargué la lluvia: 20 mm.") == "Hola María 👋\n\n✅ Listo, cargué la lluvia: 20 mm. 🌧️"
    assert formatear("Hola María 👋\n\nLluvia: 20 mm.\n¿La cargo? Si algo está mal, decime qué cambia.").startswith("Hola María 👋\n\n🌧️ *Lluvia:* 20 mm.")


@pytest.mark.parametrize("texto", ["hola", "Hola amigo", "buenas tardes", "Buen día!", "hola, todo bien?", "holaaa"])
def test_un_saludo_se_contesta_con_una_bienvenida_sin_llamar_al_modelo(worker, canal, modelo, enviar, est, texto):
    enviar(est["tel_dueno"], texto)
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.BIENVENIDA
    assert modelo.llamadas == []


@pytest.mark.parametrize("texto", ["hola, llovieron 20 mm", "hola cuanto llovió", "buenas, ayer fumigamos", "dale", "ok"])
def test_un_saludo_con_algo_mas_no_es_solo_un_saludo(texto):
    assert not textos.es_saludo(texto)


def test_la_bienvenida_del_primer_mensaje_del_dia_va_con_el_nombre(worker_saluda, canal, enviar, est):
    enviar(est["tel_dueno"], "hola")
    worker_saluda.procesar_todo()
    assert canal.ultimo().texto == "Hola María 👋\n\n" + textos.BIENVENIDA
