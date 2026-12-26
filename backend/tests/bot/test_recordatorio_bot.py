"""Recordatorio de lo que quedó sin confirmar y vencimiento (RB-22, decisiones del 25/12/2026).

- Una carga: un recordatorio a los 30 minutos de la pregunta y vence a las 3 horas. Anular o corregir algo ya cargado: a
  los 10 minutos y vence a los 30.
- Dice hasta qué hora se espera y lleva los botones de la pregunta. Sale uno solo; se renueva únicamente si la persona
  contestó y quedó otra pregunta sin responder.
- No pisa un "Sí" que llega en ese momento, ni se repite o se pierde si el servicio se reinicia.
"""
import threading
import time
from datetime import timedelta
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.bot.worker import Worker

LLUVIA = "ayer llovieron 23 mm"
DOS_LLUVIAS = "ayer llovieron 10, hoy 5 más"
CONFIRMACION = ["Sí", "Corregir", "Cancelar"]


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot recordatorio")
    for rol in ("dueno", "encargado"):
        datos[f"tel_{rol}"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    datos["tel"] = datos["tel_dueno"]
    return datos


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.clasificaciones[DOS_LLUVIAS] = Clasificacion("carga", [
        FragmentoCarga("lluvia", "ayer llovieron 10"), FragmentoCarga("lluvia", "hoy 5 más")])


@pytest.fixture
def decir(worker, canal, enviar, est):
    """Manda mensajes de a uno y devuelve lo último que contestó el bot."""
    def _decir(*mensajes, tel=None):
        for m in mensajes:
            enviar(tel or est["tel"], m)
            worker.procesar_todo()
        return canal.ultimo()
    return _decir


@pytest.fixture
def recordar(worker, canal):
    """Lo que hace el worker cada minuto. Devuelve los recordatorios que salieron."""
    def _recordar(otro=None):
        antes = len(canal.enviados)
        while (otro or worker).recordar_siguiente():
            pass
        return canal.enviados[antes:]
    return _recordar


def lluvias(admin, est):
    return [mm for mm, in admin.execute("select mm from lluvia where establecimiento_id = %s and anulada_en is null "
                                        "order by creado_en, mm", (est["est"],))]


def pendiente(admin, est):
    return admin.execute("select id, estado, borrador from mensaje_bot where establecimiento_id = %s "
                         "and estado = 'esperando_confirmacion'", (est["est"],)).fetchone()


def eventos(admin, est, paso):
    return admin.execute("select detalle from evento_bot where establecimiento_id = %s and paso = %s "
                         "order by creado_en", (est["est"], paso)).fetchall()


# Los plazos ----------------------------------------------------------------------------------------------------------

def test_una_carga_se_recuerda_a_los_30_minutos(decir, recordar, admin, reloj, est):
    decir(LLUVIA)                                    # 10:00
    reloj.avanzar(minutes=29)
    assert recordar() == []
    reloj.avanzar(minutes=1)
    [r] = recordar()
    assert r.telefono == est["tel"] and r.opciones == CONFIRMACION
    assert r.texto == ("⏰ Te quedó una carga sin confirmar:\n\nLluvia: 23 mm el miércoles 2/12/2026.\n\n"
                       "¿La cargo? Si no me contestás antes de las 13:00, no la guardo.")
    assert len(eventos(admin, est, "recordatorio")) == 1          # queda en la línea de tiempo (HU-09)


def test_una_carga_vence_a_las_3_horas(decir, admin, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(hours=3, seconds=1)
    assert decir("Sí").texto == textos.VENCIDO.format(resumen="lluvia: 23 mm el miércoles 2/12/2026")
    assert lluvias(admin, est) == []


def test_hasta_las_3_horas_el_si_la_carga(decir, recordar, admin, reloj, est):
    """El plazo cuenta desde la pregunta: el recordatorio no lo corre."""
    decir(LLUVIA)
    reloj.avanzar(minutes=40)
    recordar()
    reloj.avanzar(hours=2, minutes=19)
    decir("Sí")
    assert lluvias(admin, est) == [Decimal("23.0")]


def test_el_recordatorio_no_corre_el_plazo(decir, recordar, admin, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(minutes=40)
    recordar()
    reloj.avanzar(hours=2, minutes=21)
    assert "se venció sin confirmar" in decir("Sí").texto
    assert lluvias(admin, est) == []


def test_anular_se_recuerda_a_los_10_y_vence_a_los_30(decir, recordar, admin, reloj, est):
    decir(LLUVIA, "Sí", "deshacer")
    reloj.avanzar(minutes=9)
    assert recordar() == []
    reloj.avanzar(minutes=1)
    [r] = recordar()
    assert r.opciones == ["Sí", "Cancelar"]
    assert r.texto == ("⏰ Me pediste anular esta carga y falta tu Sí:\n\nLluvia: 23 mm el miércoles 2/12/2026.\n\n"
                       "¿La anulo? Si no me contestás antes de las 10:30, queda como está.")
    reloj.avanzar(minutes=21)
    assert decir("Sí").texto.startswith("Se venció el pedido para deshacer")
    assert lluvias(admin, est) == [Decimal("23.0")]


def test_corregir_algo_cargado_se_recuerda_a_los_10_y_vence_a_los_30(decir, recordar, modelo, admin, reloj, est):
    """La confirmación de una corrección es un borrador con cargas que reemplazan a otra: también es el plazo corto."""
    modelo.elecciones["me equivoqué, fueron 30 mm"] = {"accion": "corregir", "cargas": [1]}
    decir(LLUVIA, "Sí", "me equivoqué, fueron 30 mm")
    reloj.avanzar(minutes=10)
    [r] = recordar()
    assert r.opciones == CONFIRMACION
    assert r.texto == ("⏰ Te quedó una corrección sin confirmar. Así queda:\n\nLluvia: 30 mm el miércoles 2/12/2026.\n\n"
                       "¿La corrijo? Si no me contestás antes de las 10:30, queda como estaba.")
    reloj.avanzar(minutes=21)
    decir("Sí")
    assert lluvias(admin, est) == [Decimal("23.0")]


def test_la_lista_de_cual_corregir_tambien_se_recuerda(decir, recordar, reloj, est):
    pregunta = decir(LLUVIA, "Sí", "me equivoqué").texto
    assert pregunta.startswith("¿Cuál de tus últimas cargas")
    reloj.avanzar(minutes=10)
    [r] = recordar()
    assert r.opciones is None
    assert r.texto == f"⏰ Me falta tu respuesta:\n\n{pregunta}\n\nSi no me contestás antes de las 10:30, no cambio nada."
    reloj.avanzar(minutes=21)
    assert decir("Sí").texto == textos.MODIFICAR_VENCIDO


def test_pasado_el_vencimiento_no_se_recuerda(decir, recordar, admin, reloj, est):
    """El servicio estuvo caído tres horas: recordar algo que ya venció confunde. El vencimiento se avisa al escribir."""
    decir(LLUVIA)
    reloj.avanzar(hours=3)
    assert recordar() == []
    assert pendiente(admin, est)[1] == "esperando_confirmacion"


# Qué dice ------------------------------------------------------------------------------------------------------------

def test_varias_juntas_llevan_un_solo_recordatorio(decir, recordar, admin, reloj, est):
    decir(DOS_LLUVIAS)
    reloj.avanzar(minutes=30)
    [r] = recordar()
    assert r.opciones == ["Sí, cargar todas", "Corregir", "Cancelar todas"]
    assert r.texto == ("⏰ Te quedaron 2 cargas sin confirmar:\n\n1. Lluvia: 10 mm el miércoles 2/12/2026.\n"
                       "2. Lluvia: 5 mm el jueves 3/12/2026.\n\n"
                       "¿Las cargo? Si no me contestás antes de las 13:00, no guardo ninguna.")
    decir("Sí")
    assert sorted(lluvias(admin, est)) == [Decimal("5.0"), Decimal("10.0")]


def test_en_un_grupo_se_conserva_el_numero_de_cada_carga(decir, recordar, modelo, admin, reloj, est):
    """Si se sacó la 1, las otras siguen siendo la 2 y la 3: «la 3 no» tiene que sacar la que la persona ve como 3."""
    tres = "ayer llovieron 10, hoy 5 y anteayer 8"
    modelo.clasificaciones[tres] = Clasificacion("carga", [
        FragmentoCarga("lluvia", t) for t in ("ayer llovieron 10", "hoy 5 más", "anteayer llovieron 8")])
    decir(tres, "la 1 no")
    reloj.avanzar(minutes=30)
    [r] = recordar()
    assert "Te quedaron 2 cargas" in r.texto and "\n2. Lluvia: 5 mm" in r.texto and "\n3. Lluvia: 8 mm" in r.texto
    decir("la 3 no", "Sí")
    assert lluvias(admin, est) == [Decimal("5.0")]


def test_si_falta_un_dato_se_repite_la_pregunta(decir, recordar, admin, reloj, est):
    pregunta = decir("ayer llovió").texto
    reloj.avanzar(minutes=30)
    [r] = recordar()
    assert r.opciones is None
    assert r.texto.startswith("⏰ Te quedó una carga sin terminar:\n\nLluvia")
    assert r.texto.endswith(f"Me falta: {pregunta}\n\nSi no me contestás antes de las 13:00, no la guardo.")
    decir("12", "Sí")
    assert lluvias(admin, est) == [Decimal("12.0")]


def test_despues_de_tocar_corregir_se_pide_que_cambia(decir, recordar, reloj, est):
    """Dijo que algo estaba mal: no se le ofrece cargarla así."""
    pedido = decir(LLUVIA, "Corregir").texto
    reloj.avanzar(minutes=30)
    [r] = recordar()
    assert r.opciones is None
    assert r.texto == ("⏰ Te quedó una carga sin confirmar:\n\nLluvia: 23 mm el miércoles 2/12/2026.\n\n"
                       f"Querías corregir algo. {pedido}\n\nSi no me contestás antes de las 13:00, no la guardo.")


def test_la_una_va_en_singular(decir, recordar, reloj, est):
    reloj.avanzar(hours=12, minutes=5)               # 22:05: vence a la 01:05
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    assert "antes de la 01:05," in recordar()[0].texto


# Una sola vez --------------------------------------------------------------------------------------------------------

def test_se_recuerda_una_sola_vez(decir, recordar, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    assert len(recordar()) == 1
    for _ in range(5):
        reloj.avanzar(minutes=25)
        assert recordar() == []


OTRA = "hoy llovieron 4 mm"


@pytest.fixture
def con_otra(modelo):
    modelo.interpretaciones[OTRA] = {"accion": "otra_cosa", "mm": None, "fecha_dicha": None}


def test_otra_carga_que_llega_despues_no_repite_el_recordatorio(decir, recordar, canal, admin, reloj, est, con_otra):
    """El plazo vuelve a empezar, pero de esta carga ya se avisó (decisión del 25/12/2026)."""
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    recordar()
    reloj.avanzar(minutes=30)
    decir(OTRA)
    assert textos.OTRA_CARGA_EN_ESPERA in canal.textos()
    reloj.avanzar(hours=2, minutes=50)
    assert recordar() == []
    decir("Sí")
    assert lluvias(admin, est) == [Decimal("23.0")]


def test_si_todavia_no_se_recordo_cuenta_desde_que_volvio_a_empezar(decir, recordar, reloj, est, con_otra):
    decir(LLUVIA)
    reloj.avanzar(minutes=20)
    decir(OTRA)                                      # 10:20
    reloj.avanzar(minutes=29)
    assert recordar() == []
    reloj.avanzar(minutes=1)
    [r] = recordar()
    assert "23 mm" in r.texto and "antes de las 13:20" in r.texto


def test_si_contesto_la_pregunta_nueva_tiene_su_recordatorio(decir, recordar, reloj, est):
    """Completó el dato y se fue sin dar el Sí: sin esto, la carga se perdería sin que nadie se entere."""
    decir("ayer llovió")
    reloj.avanzar(minutes=30)
    recordar()
    decir("12")                                      # 10:30
    reloj.avanzar(minutes=29)
    assert recordar() == []
    reloj.avanzar(minutes=1)
    [r] = recordar()
    assert "12 mm" in r.texto and "antes de las 13:30" in r.texto and r.opciones == CONFIRMACION
    reloj.avanzar(minutes=60)
    assert recordar() == []


def test_lo_resuelto_no_se_recuerda(decir, recordar, reloj, est):
    decir(LLUVIA, "Sí", OTRA, "Cancelar")
    reloj.avanzar(minutes=30)
    assert recordar() == []


# Varias cargas en espera ---------------------------------------------------------------------------------------------

def test_solo_se_recuerda_la_que_se_pregunto(worker, canal, enviar, decir, recordar, admin, reloj, est):
    enviar(est["tel"], LLUVIA, enviado_en=reloj() - timedelta(minutes=2))
    enviar(est["tel"], OTRA, enviado_en=reloj() - timedelta(minutes=1))
    worker.procesar_todo()
    reloj.avanzar(minutes=30)
    [r] = recordar()
    assert "23 mm" in r.texto and "4 mm" not in r.texto
    assert "4 mm" in decir("Sí").texto               # la segunda pregunta tiene su propio plazo
    reloj.avanzar(minutes=30)
    [r] = recordar()
    assert "4 mm" in r.texto


def test_la_que_esperaba_no_se_pierde_si_la_primera_se_contesta_tarde(worker, enviar, decir, admin, reloj, est):
    """Con 3 horas de plazo, la que quedó en espera puede tener más de 30 minutos cuando le toca: no es un mensaje
    demorado, el bot lo recibió a tiempo."""
    enviar(est["tel"], LLUVIA, enviado_en=reloj() - timedelta(minutes=2))
    segunda = enviar(est["tel"], OTRA, enviado_en=reloj() - timedelta(minutes=1))
    worker.procesar_todo()
    reloj.avanzar(hours=2)
    assert "4 mm" in decir("Sí").texto
    assert pendiente(admin, est)[0] == segunda
    decir("Sí")
    assert sorted(lluvias(admin, est)) == [Decimal("4.0"), Decimal("23.0")]


# Un "Sí" que llega en ese momento ------------------------------------------------------------------------------------

def test_con_un_si_en_la_cola_no_se_recuerda(worker, enviar, decir, recordar, admin, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    enviar(est["tel"], "Sí")
    assert recordar() == []
    worker.procesar_todo()
    assert lluvias(admin, est) == [Decimal("23.0")]


def test_con_un_si_procesandose_no_se_recuerda(enviar, decir, recordar, admin, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    si = enviar(est["tel"], "Sí")
    admin.execute("update mensaje_bot set estado = 'procesando' where id = %s", (si,))
    assert recordar() == []


def test_un_si_que_llega_mientras_sale_el_recordatorio_espera_y_carga_una_vez(worker, canal, enviar, decir, recordar,
                                                                              admin, reloj, est, monkeypatch):
    """El recordatorio nunca llega después del «Listo, cargué»: mientras sale, los mensajes de esa persona esperan."""
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    tomado, original = [], canal.enviar_opciones

    def enviar_opciones(*args):
        enviar(est["tel"], "Sí")
        tomado.append(worker.procesar_siguiente())
        original(*args)
    monkeypatch.setattr(canal, "enviar_opciones", enviar_opciones)
    assert len(recordar()) == 1 and tomado == [False]
    monkeypatch.undo()
    worker.procesar_todo()
    assert canal.textos()[-2].startswith("⏰") and canal.textos()[-1].startswith("Listo, cargué")
    assert lluvias(admin, est) == [Decimal("23.0")]


def test_dos_servicios_a_la_vez_mandan_uno_solo(worker, canal, modelo, pool, decir, reloj, est):
    """Al publicar conviven un rato el servicio viejo y el nuevo."""
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    juntos, original = threading.Barrier(2), canal.enviar_opciones

    def enviar_opciones(*args):
        time.sleep(0.3)
        original(*args)
    canal.enviar_opciones = enviar_opciones

    def correr(w):
        juntos.wait(timeout=10)
        while w.recordar_siguiente():
            pass
    hilos = [threading.Thread(target=correr, args=(w,)) for w in (worker, Worker(pool, canal, modelo, reloj))]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=15)
    assert sum(t.startswith("⏰") for t in canal.textos()) == 1


# Reinicio y fallas ---------------------------------------------------------------------------------------------------

def test_un_reinicio_no_pierde_ni_repite_el_recordatorio(canal, modelo, pool, decir, recordar, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(minutes=50)                        # el servicio estuvo apagado a los 30 minutos
    assert len(recordar(Worker(pool, canal, modelo, reloj))) == 1
    assert recordar(Worker(pool, canal, modelo, reloj)) == []


def test_si_el_servicio_se_corta_mientras_lo_manda_no_se_repite(worker, canal, modelo, pool, decir, recordar, reloj, est,
                                                                 monkeypatch):
    class Corte(BaseException):
        pass

    def cortar(*_):
        raise Corte
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    monkeypatch.setattr(canal, "enviar_opciones", cortar)
    with pytest.raises(Corte):
        worker.recordar_siguiente()
    monkeypatch.undo()
    assert recordar(Worker(pool, canal, modelo, reloj)) == []
    assert decir("Sí").texto.startswith("Listo, cargué")          # y la persona no quedó trabada


def test_si_whatsapp_falla_queda_anotado_y_la_carga_sigue(worker, canal, decir, recordar, admin, reloj, est, monkeypatch):
    def fallar(*_):
        raise OSError("sin red")
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    monkeypatch.setattr(canal, "enviar_opciones", fallar)
    assert recordar() == []
    monkeypatch.undo()
    assert eventos(admin, est, "error")[-1][0]["servicio"] == "whatsapp"
    assert decir("Sí").texto.startswith("Listo, cargué")


def test_un_borrador_que_no_se_puede_mostrar_no_frena_a_los_demas(decir, recordar, admin, reloj, est):
    decir(LLUVIA)
    decir("ayer llovieron 8 mm", tel=est["tel_encargado"])
    admin.execute("update mensaje_bot set borrador = jsonb_set(borrador, '{cargas,0,tipo}', '\"nada\"') "
                  "where establecimiento_id = %s and usuario_id = %s and estado = 'esperando_confirmacion'",
                  (est["est"], est["dueno"]))
    reloj.avanzar(minutes=30)
    assert [r.telefono for r in recordar()] == [est["tel_encargado"]]
    assert recordar() == []


def test_con_el_bot_en_pausa_no_se_recuerda(decir, recordar, admin, reloj, est):
    """RB-12: apagado no manda nada, y el Sí tampoco se procesaría. Al prenderlo sale, si no venció."""
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    admin.execute("insert into interruptor_bot (encendido) values (false)")
    try:
        assert recordar() == []
    finally:
        admin.execute("insert into interruptor_bot (encendido) values (true)")
    assert len(recordar()) == 1


# Quién lo recibe -----------------------------------------------------------------------------------------------------

def test_a_cada_uno_lo_suyo(decir, recordar, admin, reloj, est):
    """RNF-16: el worker busca en todos los establecimientos, pero cada recordatorio sale con el contexto de quien mandó
    la carga y queda anotado en su establecimiento."""
    otro = crear_establecimiento(admin, "Bot recordatorio vecino")
    otro["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    decir(LLUVIA)
    decir("ayer llovieron 8 mm", tel=est["tel_encargado"])
    decir("ayer llovieron 41 mm", tel=otro["tel"])
    reloj.avanzar(minutes=30)
    salieron = {r.telefono: r.texto for r in recordar()}
    assert set(salieron) == {est["tel"], est["tel_encargado"], otro["tel"]}
    assert "23 mm" in salieron[est["tel"]] and "8 mm" in salieron[est["tel_encargado"]]
    assert "41 mm" in salieron[otro["tel"]]
    assert len(eventos(admin, est, "recordatorio")) == 2
    [(detalle,)] = eventos(admin, otro, "recordatorio")
    assert "41 mm" in detalle["texto"]


def test_a_quien_ya_no_es_del_establecimiento_no_se_le_recuerda(decir, recordar, admin, reloj, est):
    decir("ayer llovieron 8 mm", tel=est["tel_encargado"])
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["encargado"],))
    reloj.avanzar(minutes=30)
    assert recordar() == []


# El bucle del worker -------------------------------------------------------------------------------------------------

def test_el_worker_lo_manda_solo_sin_un_mensaje_nuevo(worker, canal, decir, reloj, est):
    decir(LLUVIA)
    reloj.avanzar(minutes=30)
    aviso, parar = threading.Event(), threading.Event()
    hilos = worker.arrancar(aviso, parar)
    try:
        limite = time.monotonic() + 10
        while len(canal.enviados) < 2 and time.monotonic() < limite:
            time.sleep(0.05)
        time.sleep(0.3)
        assert [t.startswith("⏰") for t in canal.textos()] == [False, True]
    finally:
        parar.set()
        aviso.set()
        for h in hilos:
            h.join(timeout=10)


def test_si_falla_la_busqueda_el_worker_sigue_atendiendo(worker, canal, enviar, est, monkeypatch):
    """Por ejemplo, el servicio nuevo publicado antes que la migración."""
    monkeypatch.setattr(worker, "recordar_siguiente", lambda: 1 / 0)
    aviso, parar = threading.Event(), threading.Event()
    parar_despues = threading.Timer(3, lambda: (parar.set(), aviso.set()))
    enviar(est["tel"], LLUVIA)
    parar_despues.start()
    worker.correr(aviso, parar, espera=0.1)
    assert canal.ultimo().texto.startswith("Lluvia: 23 mm")
