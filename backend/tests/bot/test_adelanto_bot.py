"""Las llamadas al modelo que se hacen a la vez para responder antes (pedido del 23/12/2026; RB-05, RB-17, RNF-12).

El worker pide la lectura de los datos junto con la clasificación. Solo la usa si es la misma llamada que iba a hacer:
el resultado no cambia, cambia la espera.
"""
import threading

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.modelo import Clasificacion, ErrorModelo, FragmentoCarga

LLUVIA = "Lluvia: {mm} mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


@pytest.fixture
def tel(admin):
    e = crear_establecimiento(admin, "Bot adelanto")
    return admin.execute("select telefono_whatsapp from usuario where id = %s", (e["dueno"],)).fetchone()[0]


def antes(modelo, llamada, hacer):
    """Corre `hacer(texto)` al empezar cada `llamada` del modelo falso."""
    original = getattr(modelo, llamada)

    def nueva(*args, **kwargs):
        hacer(args[-1])                     # el texto es el último argumento posicional de las tres llamadas
        return original(*args, **kwargs)
    setattr(modelo, llamada, nueva)


def llamadas(modelo):
    return sorted(x[0] for x in modelo.llamadas)


def tokens(admin, m):
    return admin.execute("select tokens_entrada from mensaje_bot where id = %s", (m,)).fetchone()[0]


def errores(admin, m):
    return admin.execute("select count(*) from evento_bot where mensaje_id = %s and paso = 'error'", (m,)).fetchone()[0]


def test_una_carga_se_lee_mientras_se_clasifica(worker, canal, modelo, admin, enviar, tel):
    juntas = threading.Barrier(2)           # si fueran una atrás de la otra, la primera esperaría en vano
    for llamada in ("clasificar", "extraer"):
        antes(modelo, llamada, lambda _: juntas.wait(timeout=5))
    m = enviar(tel, "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert canal.textos() == [LLUVIA.format(mm=23)]
    assert llamadas(modelo) == ["clasificar", "extraer"] and tokens(admin, m) == 200      # las mismas de siempre


def test_una_consulta_se_elige_mientras_se_clasifica(worker, canal, modelo, admin, enviar, tel):
    juntas = threading.Barrier(2)
    for llamada in ("clasificar", "elegir_consulta"):
        antes(modelo, llamada, lambda _: juntas.wait(timeout=5))
    m = enviar(tel, "¿Cuánto llovió este mes?")
    worker.procesar_todo()
    assert errores(admin, m) == 0 and len(canal.enviados) == 1
    assert llamadas(modelo) == ["clasificar", "elegir_consulta"] and tokens(admin, m) == 200


def test_si_la_clasificacion_recorta_el_mensaje_se_lee_el_recorte(worker, canal, modelo, admin, enviar, tel):
    """Lo adelantado leyó el mensaje entero: no es la llamada que correspondía, así que no se usa."""
    texto = "ayer llovieron 23 mm, y el mes pasado 90 mm"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("lluvia", "ayer llovieron 23 mm")])
    modelo.extracciones[texto] = {"mm": 90, "fecha_dicha": "ayer"}
    m = enviar(tel, texto)
    worker.procesar_todo()
    assert canal.textos() == [LLUVIA.format(mm=23)]
    assert tokens(admin, m) == 300                          # la descartada también se paga: se cuenta (RNF-12)


def test_si_era_otro_tipo_de_carga_se_lee_con_el_que_dice_el_modelo(worker, canal, modelo, enviar, tel):
    texto = "ayer cayeron 23 mm en lo que sembramos"        # por las palabras parece una labor
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("lluvia", texto)])
    enviar(tel, texto)
    worker.procesar_todo()
    assert canal.textos() == [LLUVIA.format(mm=23)]
    assert sorted(x[1] for x in modelo.llamadas if x[0] == "extraer") == ["labor", "lluvia"]


def test_sin_una_pista_clara_no_se_paga_ninguna_llamada_de_mas(worker, modelo, admin, enviar, tel):
    m = enviar(tel, "contame un chiste")
    worker.procesar_todo()
    assert llamadas(modelo) == ["clasificar"] and tokens(admin, m) == 100


def test_lo_descartado_no_demora_la_respuesta(worker, canal, modelo, admin, enviar, tel):
    respondido, respondio_antes = threading.Event(), []
    mandar = canal.enviar_texto

    def enviar_texto(*args):
        mandar(*args)
        respondido.set()
    canal.enviar_texto = enviar_texto
    antes(modelo, "extraer", lambda _: respondio_antes.append(respondido.wait(timeout=5)))
    texto = "vieron cómo sembramos en la tele"
    modelo.clasificaciones[texto] = Clasificacion("otro")
    m = enviar(tel, texto)
    worker.procesar_todo()
    assert canal.textos() == [textos.FUERA_DE_TEMA] and respondio_antes == [True]
    assert tokens(admin, m) == 200                          # y su costo se suma después de responder


def test_si_falla_lo_descartado_la_persona_no_se_entera(worker, canal, modelo, admin, enviar, tel):
    def falla(_):
        raise ErrorModelo("APIStatusError (overloaded_error)", 529)
    antes(modelo, "extraer", falla)
    texto = "vieron cómo sembramos en la tele"
    modelo.clasificaciones[texto] = Clasificacion("otro")
    m = enviar(tel, texto)
    worker.procesar_todo()
    assert canal.textos() == [textos.FUERA_DE_TEMA] and errores(admin, m) == 0
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "fuera_de_tema"


def test_si_no_se_puede_anotar_el_costo_de_lo_descartado_la_persona_no_recibe_un_error(worker, canal, modelo, enviar,
                                                                                       tel):
    mandar = canal.enviar_texto

    def sin_base(*args):
        raise RuntimeError("base caída")

    def enviar_texto(*args):
        mandar(*args)
        worker._tx = sin_base
    canal.enviar_texto = enviar_texto
    texto = "vieron cómo sembramos en la tele"
    modelo.clasificaciones[texto] = Clasificacion("otro")
    enviar(tel, texto)
    worker.procesar_todo()
    assert canal.textos() == [textos.FUERA_DE_TEMA]


def test_si_falla_la_clasificacion_el_error_no_espera_a_lo_adelantado(worker, canal, modelo, enviar, tel):
    avisado, aviso_antes = threading.Event(), []
    mandar = canal.enviar_texto

    def enviar_texto(*args):
        mandar(*args)
        avisado.set()

    def falla(_):
        raise ErrorModelo("APIStatusError (overloaded_error)", 529)
    canal.enviar_texto = enviar_texto
    antes(modelo, "extraer", lambda _: aviso_antes.append(avisado.wait(timeout=5)))
    antes(modelo, "clasificar", falla)
    enviar(tel, "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert canal.textos() == [textos.ERROR]
    for hilo in threading.enumerate():
        if hilo.name == "adelanto":
            hilo.join(timeout=6)
    assert aviso_antes == [True]


def test_si_falla_la_lectura_adelantada_que_hacia_falta_el_mensaje_queda_en_error(worker, canal, modelo, admin, enviar,
                                                                                  tel):
    def falla(_):
        raise ErrorModelo("APIStatusError (overloaded_error)", 529)
    antes(modelo, "extraer", falla)
    m = enviar(tel, "ayer llovieron 23 mm")
    worker.procesar_todo()
    assert canal.textos() == [textos.ERROR] and errores(admin, m) == 1
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "error"


def test_varias_cargas_de_un_mensaje_se_leen_a_la_vez_y_quedan_en_orden(worker, canal, modelo, admin, enviar, tel):
    texto = "te paso las lluvias: hoy 11, ayer 22 y anteayer 33"
    partes = ["hoy 11", "ayer 22", "anteayer 33"]
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("lluvia", p) for p in partes])
    juntas = threading.Barrier(len(partes))

    def leer(t):
        if t in partes:                     # la adelantada leyó el mensaje entero y no cuenta
            juntas.wait(timeout=5)
            threading.Event().wait(0.2 if t == partes[0] else 0)      # la primera termina última
    antes(modelo, "extraer", leer)
    m = enviar(tel, texto)
    worker.procesar_todo()
    borrador = admin.execute("select borrador from mensaje_bot where id = %s", (m,)).fetchone()[0]
    assert [c["datos"]["mm"] for c in borrador["cargas"]] == ["11.0", "22.0", "33.0"]
    assert len(canal.enviados) == 1
