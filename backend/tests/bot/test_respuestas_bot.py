"""Respuestas a una carga pendiente dichas de muchas formas (RB-07, RB-09, RB-22; decisiones del 15/12/2026).

- «sisi cargalo», «eh, sí, sí», «dale mandala»: es el Sí, con reglas fijas.
- «Eh, sí, sí, Carlos.»: las reglas no alcanzan; el modelo dice que confirma, y el sistema solo lo acepta si el
  mensaje tiene una palabra de sí y ninguna de no. El modelo nunca confirma solo.
- Otra carga que llega mientras se confirma una (como en los logs del 15/12, un audio de siembra con el gasoil
  pendiente): queda en espera y se carga después, en vez de «No te entendí».
- Una consulta en el medio se responde, y se vuelve a la carga pendiente.
"""
import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.modelo import Clasificacion, FragmentoCarga


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot respuestas")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    return datos


def lluvias(admin, est):
    return [r[0] for r in admin.execute("select mm from lluvia where establecimiento_id = %s and anulada_en is null "
                                        "order by creado_en", (est["est"],)).fetchall()]


def estado(admin, mensaje):
    return admin.execute("select estado from mensaje_bot where id = %s", (mensaje,)).fetchone()[0]


@pytest.mark.parametrize("texto", ["sisi cargalo", "Sí, sí.", "Eh, sí, sí", "si si dale cargala", "dale mandala",
                                   "bueno, sí", "Sí, está bien, cargala", "sí, confirmo", "ok dale",
                                   "Sí, sí, sí.", "si cargala nomas", "de una, cargalo"])
def test_el_si_dicho_de_muchas_formas(texto):
    assert textos.interpretar_respuesta(texto) == "si"


@pytest.mark.parametrize("texto", ["sí, pero fueron 40 mm", "si no", "no sé", "sí, el lote 3", "sí, 20 mm",
                                   "sisi pero ayer"])
def test_lo_que_no_es_solo_un_si_no_se_toma_como_si(texto):
    assert textos.interpretar_respuesta(texto) is None


@pytest.mark.parametrize("texto", ["Eh, no, cancelala", "no no, dejalo", "cancelar cancelar"])
def test_cancelar_con_relleno(texto):
    assert textos.interpretar_respuesta(texto) == "cancelar"


def test_sisi_cargalo_carga(worker, canal, admin, enviar, est, modelo):
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    enviar(est["tel"], "sisi cargalo")
    worker.procesar_todo()
    assert lluvias(admin, est) == [12]
    assert canal.ultimo().texto.startswith("Listo, cargué la lluvia")
    # Las reglas alcanzan: no se le pregunta al modelo.
    assert not any(x[0] == "extraer" and x[2] == "sisi cargalo" for x in modelo.llamadas)


def test_un_si_que_solo_entiende_el_modelo_carga(worker, canal, admin, enviar, est, modelo):
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    modelo.interpretaciones["Eh, sí, sí, Carlos."] = {"accion": "confirmar"}
    m = enviar(est["tel"], "Eh, sí, sí, Carlos.")
    worker.procesar_todo()
    assert lluvias(admin, est) == [12]
    assert canal.ultimo().texto.startswith("Listo, cargué la lluvia")
    assert estado(admin, m) == "ejecutado"


@pytest.mark.parametrize("texto", ["Carlos, mandame el resumen", "no, Carlos", "sí, no, esperá"])
def test_el_modelo_no_confirma_sin_un_si_dicho(worker, canal, admin, enviar, est, modelo, texto):
    """Si el modelo se equivoca y dice que confirma, la regla fija lo frena: no hay Sí en el mensaje."""
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    modelo.interpretaciones[texto] = {"accion": "confirmar"}
    enviar(est["tel"], texto)
    worker.procesar_todo()
    assert lluvias(admin, est) == []
    assert canal.ultimo().texto == textos.no_entendi(texto, "Lluvia: 12 mm el jueves 3/12/2026")


def test_otra_carga_en_el_medio_queda_en_espera_y_se_hace_despues(worker, canal, admin, enviar, est, modelo):
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    otra = "Escuchá, ayer llovieron 30 mm en el otro campo"
    modelo.interpretaciones[otra] = {"accion": "otra_cosa", "mm": None, "fecha_dicha": None}
    modelo.clasificaciones[otra] = Clasificacion("carga", [FragmentoCarga("lluvia", otra)])
    m = enviar(est["tel"], otra)
    worker.procesar_todo()
    assert estado(admin, m) == "en_espera"
    respuesta = canal.enviados[-2:]
    assert respuesta[0].texto == textos.OTRA_CARGA_EN_ESPERA
    assert respuesta[1].texto == "Lluvia: 12 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    assert respuesta[1].opciones == ["Sí", "Corregir", "Cancelar"]
    enviar(est["tel"], "Sí")
    worker.procesar_todo()
    assert lluvias(admin, est) == [12]
    # La que quedó en espera sigue sola: se pide su confirmación.
    assert canal.ultimo().texto == "Lluvia: 30 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    enviar(est["tel"], "dale")
    worker.procesar_todo()
    assert lluvias(admin, est) == [12, 30]


def test_una_consulta_en_el_medio_se_responde_y_se_vuelve_a_la_carga(worker, canal, admin, enviar, est, modelo):
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    consulta = "¿cuánto llovió este mes?"
    modelo.interpretaciones[consulta] = {"accion": "otra_cosa"}
    m = enviar(est["tel"], consulta)
    worker.procesar_todo()
    assert estado(admin, m) == "consulta_respondida"
    respuesta = canal.enviados[-2:]
    assert respuesta[0].texto.startswith("No hay lluvias cargadas este mes")
    assert respuesta[1].texto == "Sigo esperando tu respuesta. Lluvia: 12 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    assert respuesta[1].opciones == ["Sí", "Corregir", "Cancelar"]
    enviar(est["tel"], "Sí")
    worker.procesar_todo()
    assert lluvias(admin, est) == [12]


def test_un_si_mandado_mientras_el_bot_repite_la_misma_pregunta_vale(worker, canal, admin, enviar, est, modelo):
    """Caso 06: con «Te quedó otra pendiente» y «Sí» juntos, el Sí quedaba esperando sin respuesta (17/12/2026)."""
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    otro = "Te quedó otra consulta pendiente"
    modelo.interpretaciones[otro] = {"accion": "responde", "mm": None, "fecha_dicha": None}
    enviar(est["tel"], otro)
    m = enviar(est["tel"], "Sí")
    worker.procesar_todo()
    assert estado(admin, m) == "ejecutado" and lluvias(admin, est) == [12]


def test_un_si_mandado_antes_de_ver_el_cambio_no_vale(worker, canal, admin, enviar, est, modelo):
    """RB-07: el Sí era para los 12 mm. Lo corregido se confirma aparte."""
    enviar(est["tel"], "llovieron 12 mm")
    worker.procesar_todo()
    cambio = "fueron 15"
    modelo.interpretaciones[cambio] = {"accion": "responde", "mm": 15, "fecha_dicha": None}
    enviar(est["tel"], cambio)
    m = enviar(est["tel"], "Sí")
    worker.procesar_todo()
    assert estado(admin, m) == "en_espera" and lluvias(admin, est) == []
    assert canal.ultimo().texto.startswith("Lluvia: 15 mm")
