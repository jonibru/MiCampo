"""Lluvias por el bot: borrador, validación, confirmación, corrección, cola e idempotencia.

RB-02, RB-05, RB-07, RB-08, RB-09, RB-14, RB-15, RB-22, RB-24, RB-25, HU-02, HU-04, HU-21, HU-22, RNF-16.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.modelo import Clasificacion, ErrorModelo, FragmentoCarga
from micampo.fechas import ZONA


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bot lluvias")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos[rol],)).fetchone()[0]
    return datos


def lluvias(admin, est):
    return admin.execute("select fecha, mm, creado_por, origen, mensaje_id, anulada_en from lluvia "
                         "where establecimiento_id = %s order by creado_en", (est["est"],)).fetchall()


def estado(admin, mensaje):
    return admin.execute("select estado from mensaje_bot where id = %s", (mensaje,)).fetchone()[0]


def pasos(admin, mensaje):
    return [r[0] for r in admin.execute("select paso from evento_bot where mensaje_id = %s order by creado_en",
                                        (mensaje,)).fetchall()]


def test_carga_completa_con_confirmacion(worker, canal, admin, enviar, est):
    """HU-01 aplicado a la lluvia: nada se guarda hasta el Sí; después queda la carga con quién y desde qué mensaje."""
    tel = est["tel_dueno"]
    m = enviar(tel, "ayer llovieron 23 mm")
    assert worker.procesar_todo() == 1
    pregunta = canal.ultimo()
    assert pregunta.texto == "Lluvia: 23 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert estado(admin, m) == "esperando_confirmacion"
    assert lluvias(admin, est) == []                       # nada se guarda antes del Sí

    si = enviar(tel, "Sí")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Listo, cargué la lluvia: 23 mm el miércoles 2/12/2026."
    assert lluvias(admin, est) == [(date(2026, 12, 2), Decimal("23.0"), est["dueno"], "bot", m, None)]
    assert (estado(admin, m), estado(admin, si)) == ("ejecutado", "ejecutado")
    assert pasos(admin, m) == ["recibido", "borrador", "validacion", "pregunta", "respuesta", "respuesta_usuario",
                               "confirmado", "ejecutado"]
    # La auditoría queda unida al mensaje (RNF-05).
    assert admin.execute("select count(*) from auditoria where tabla = 'lluvia' and mensaje_id = %s and origen = 'bot'",
                         (m,)).fetchone()[0] == 1
    # Métricas del mensaje (RNF-12).
    assert admin.execute("select version_prompt, version_modelos, tokens_entrada > 0 from mensaje_bot where id = %s",
                         (m,)).fetchone() == ("prueba", "falso-1", True)


def test_el_mismo_mensaje_dos_veces_genera_una_sola_carga(worker, canal, admin, enviar, est):
    """HU-04 / RB-02: WhatsApp reenvía el mensaje y el "Sí"; queda una sola lluvia."""
    tel = est["tel_encargado"]
    enviar(tel, "hoy cayeron 10 mm", id_canal="wamid.lluvia-repetida-" + str(est["est"]))
    enviar(tel, "hoy cayeron 10 mm", id_canal="wamid.lluvia-repetida-" + str(est["est"]))
    worker.procesar_todo()
    enviar(tel, "si", id_canal="wamid.si-repetido-" + str(est["est"]))
    enviar(tel, "si", id_canal="wamid.si-repetido-" + str(est["est"]))
    worker.procesar_todo()
    assert len(lluvias(admin, est)) == 1
    assert len(canal.textos()) == 2                          # una pregunta y un "Listo"


def test_un_segundo_si_no_carga_dos_veces(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    enviar(tel, "llovieron 5 mm")
    worker.procesar_todo()
    enviar(tel, "Sí")
    worker.procesar_todo()
    enviar(tel, "dale")
    worker.procesar_todo()
    assert len(lluvias(admin, est)) == 1
    assert canal.ultimo().texto == textos.NADA_PENDIENTE


def test_cancelar_no_guarda_nada(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    m = enviar(tel, "llovieron 40")
    worker.procesar_todo()
    enviar(tel, "Cancelar")
    worker.procesar_todo()
    assert lluvias(admin, est) == []
    assert estado(admin, m) == "cancelado"
    assert canal.ultimo().texto == textos.CANCELADO


def test_corregir_pregunta_solo_el_dato_y_vuelve_a_confirmar(worker, canal, admin, enviar, est, modelo):
    """HU-02 / RB-08 / RB-14: Corregir, la persona dice el dato, el bot vuelve a confirmar y guarda la corrección."""
    tel = est["tel_dueno"]
    m = enviar(tel, "ayer llovieron 23 mm")
    worker.procesar_todo()
    enviar(tel, "Corregir")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Decime el dato correcto. Por ejemplo: «fueron 25 mm» o «fue ayer»."
    enviar(tel, "fueron 25")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 25 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    # El extractor recibió el borrador actual para devolver solo lo que cambia.
    assert modelo.llamadas[-1][3] == {"mm": "23.0", "fecha": "2026-12-02", "fecha_dicha": "ayer"}
    enviar(tel, "si")
    worker.procesar_todo()
    assert [(f, mm) for f, mm, *_ in lluvias(admin, est)] == [(date(2026, 12, 2), Decimal("25.0"))]
    correcciones = admin.execute("select correcciones from mensaje_bot where id = %s", (m,)).fetchone()[0]
    assert [(c["campo"], c["antes"], c["despues"], c["texto"]) for c in correcciones] == [("mm", "23.0", "25.0", "fueron 25")]


def test_una_correccion_escrita_directamente_tambien_vale(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    enviar(tel, "llovieron 23 mm")
    worker.procesar_todo()
    enviar(tel, "no, fue ayer")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 23 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


def test_un_no_solo_ofrece_corregir_o_cancelar(worker, canal, enviar, est):
    tel = est["tel_dueno"]
    enviar(tel, "llovieron 23 mm")
    worker.procesar_todo()
    enviar(tel, "No")
    worker.procesar_todo()
    assert (canal.ultimo().texto, canal.ultimo().opciones) == (textos.CORREGIR_O_CANCELAR, ["Corregir", "Cancelar"])


def test_algo_que_no_se_entiende_mientras_espera_vuelve_a_pedir_la_respuesta(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    m = enviar(tel, "llovieron 23 mm")
    worker.procesar_todo()
    enviar(tel, "uh, no sé")
    worker.procesar_todo()
    assert (canal.ultimo().texto, canal.ultimo().opciones) == (textos.no_entendi("uh, no sé", "Lluvia: 23 mm el jueves 3/12/2026"),
                                                                ["Sí", "Corregir", "Cancelar"])
    assert estado(admin, m) == "esperando_confirmacion"


def test_sin_mm_pregunta_solo_eso_y_toma_el_numero_sin_el_modelo(worker, canal, admin, enviar, est, modelo):
    """RB-08: pregunta solo lo que falta. Un número solo se toma directo, sin otra llamada al modelo."""
    tel = est["tel_dueno"]
    enviar(tel, "ayer llovió bastante")
    worker.procesar_todo()
    assert canal.ultimo().texto == "¿Cuántos mm llovieron el miércoles 2/12/2026?"
    assert canal.ultimo().opciones is None
    llamadas = len(modelo.llamadas)
    enviar(tel, "18,5")
    worker.procesar_todo()
    assert len(modelo.llamadas) == llamadas
    assert canal.ultimo().texto == "Lluvia: 18,5 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


def test_una_fecha_que_no_se_entiende_se_pregunta(worker, canal, enviar, est):
    tel = est["tel_dueno"]
    enviar(tel, "la semana que viene llovieron 10 mm")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("No entendí la fecha «la semana que viene». ¿Qué día fue la lluvia?")
    enviar(tel, "anteayer")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 10 mm el martes 1/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


def test_sin_fecha_dicha_vale_el_dia_del_mensaje_no_el_de_llegada(worker, canal, enviar, reloj, est):
    """RB-25 y decisión del 3/12/2026: un mensaje mandado el 2/12 a la noche y procesado el 3/12 es del 2/12.

    Con la regla de mensajes demorados (12/12/2026) la demora tiene que ser de menos de 30 minutos."""
    tel = est["tel_dueno"]
    reloj.momento = datetime(2026, 12, 3, 0, 10, tzinfo=ZONA)
    enviar(tel, "llovieron 12 mm", enviado_en=datetime(2026, 12, 2, 23, 50, tzinfo=ZONA))
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 12 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


def test_ayer_se_cuenta_desde_el_dia_en_que_se_mando(worker, canal, enviar, reloj, est):
    """Mandado el 1/12 a las 23:55 y procesado el 2/12: "ayer" es el 30/11, no el 1/12."""
    tel = est["tel_dueno"]
    reloj.momento = datetime(2026, 12, 2, 0, 10, tzinfo=ZONA)
    enviar(tel, "ayer llovieron 12 mm", enviado_en=datetime(2026, 12, 1, 23, 55, tzinfo=ZONA))
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 12 mm el lunes 30/11/2026.\n¿La cargo? Si algo está mal, decime qué cambia."


@pytest.mark.parametrize("texto, error", [("llovieron 1500 mm", "No puede haber más de 1000 mm en una lluvia."),
                                          ("el 25/12/2026 llovieron 10", "La fecha de la lluvia no puede ser futura.")])
def test_lo_que_no_cumple_las_reglas_se_vuelve_a_preguntar(worker, canal, admin, enviar, est, texto, error):
    tel = est["tel_dueno"]
    enviar(tel, texto)
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith(error)
    assert canal.ultimo().opciones is None
    assert lluvias(admin, est) == []


def test_si_ese_dia_ya_hay_lluvia_avisa_sin_frenar(worker, canal, admin, enviar, est):
    """Decisión del 3/12/2026: la confirmación avisa que ese día ya hay lluvia cargada; la persona decide."""
    tel = est["tel_dueno"]
    enviar(tel, "ayer llovieron 20 mm")
    worker.procesar_todo()
    enviar(tel, "si")
    worker.procesar_todo()
    enviar(tel, "ayer llovieron 20 mm")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Lluvia: 20 mm el miércoles 2/12/2026.\nOjo: ese día ya hay 20 mm cargados.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(tel, "si")
    worker.procesar_todo()
    assert len(lluvias(admin, est)) == 2


def test_un_mensaje_con_dos_lluvias_se_confirma_junto_y_se_puede_sacar_una(worker, canal, admin, enviar, est, modelo):
    """HU-21 con la decisión del 17/12/2026: el bot las separa y las muestra juntas; si saco una, la otra sigue."""
    tel = est["tel_dueno"]
    texto = "ayer llovieron 10 y hoy 5"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("lluvia", "ayer llovieron 10"),
                                                            FragmentoCarga("lluvia", "hoy 5")])
    m = enviar(tel, texto)
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Entendí 2 cargas. Revisalas:\n\n1. Lluvia: 10 mm el miércoles 2/12/2026.\n\n"
                                    "2. Lluvia: 5 mm el jueves 3/12/2026.\n\n" + textos.CONFIRMAR_GRUPO.format(n=2))
    assert canal.ultimo().opciones == ["Sí, cargar todas", "Corregir", "Cancelar todas"]
    enviar(tel, "la 1 no")
    worker.procesar_todo()
    assert canal.textos()[-2:] == [textos.QUITADA.format(k=1), "Lluvia: 5 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."]
    enviar(tel, "Sí")
    worker.procesar_todo()
    assert [(f, mm) for f, mm, *_ in lluvias(admin, est)] == [(date(2026, 12, 3), Decimal("5.0"))]
    assert estado(admin, m) == "ejecutado"


def test_mensajes_que_llegan_juntos_se_confirman_de_a_uno_y_en_orden(worker, canal, admin, enviar, reloj, est):
    """HU-22 / RB-22: audios grabados sin señal llegan juntos; uno por vez, en el orden en que se mandaron."""
    tel = est["tel_dueno"]
    base = reloj() - timedelta(minutes=20)   # dentro de los 30 minutos (regla de mensajes demorados)
    segundo = enviar(tel, "llovieron 7 mm", enviado_en=base + timedelta(minutes=10))
    primero = enviar(tel, "anoche llovieron 30 mm", enviado_en=base)
    worker.procesar_todo()
    assert canal.textos() == ["Tengo 2 cargas tuyas. La primera:",
                              "Lluvia: 30 mm el miércoles 2/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."]
    assert (estado(admin, primero), estado(admin, segundo)) == ("esperando_confirmacion", "en_espera")
    enviar(tel, "Sí")
    worker.procesar_todo()
    # Resuelto el primero, sigue el segundo, con su propia fecha (la del mensaje: hace 10 minutos, mismo día).
    assert canal.textos()[-2:] == ["Listo, cargué la lluvia: 30 mm el miércoles 2/12/2026.",
                                   "Lluvia: 7 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."]
    enviar(tel, "Sí")
    worker.procesar_todo()
    assert [mm for _, mm, *_ in lluvias(admin, est)] == [Decimal("30.0"), Decimal("7.0")]


def test_la_pregunta_vence_a_las_3_horas(worker, canal, admin, enviar, reloj, est):
    """RB-22: el vencimiento cuenta desde la pregunta del bot. El "Sí" que llega tarde no carga nada."""
    tel = est["tel_dueno"]
    m = enviar(tel, "llovieron 9 mm")
    worker.procesar_todo()
    reloj.avanzar(minutes=181)
    enviar(tel, "Sí")
    worker.procesar_todo()
    assert estado(admin, m) == "vencido"
    assert canal.ultimo().texto == textos.VENCIDO.format(resumen="lluvia: 9 mm el jueves 3/12/2026")
    assert lluvias(admin, est) == []


def test_despues_de_vencer_un_mensaje_nuevo_se_procesa_normal(worker, canal, admin, enviar, reloj, est):
    tel = est["tel_dueno"]
    enviar(tel, "llovieron 9 mm")
    worker.procesar_todo()
    reloj.avanzar(minutes=195)
    enviar(tel, "hoy llovieron 4 mm", enviado_en=reloj())
    worker.procesar_todo()
    assert canal.textos()[-2:] == [textos.VENCIDO.format(resumen="lluvia: 9 mm el jueves 3/12/2026"),
                                   "Lluvia: 4 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."]


def test_cada_persona_tiene_su_propio_borrador(worker, canal, admin, enviar, est):
    """RB-22: el Sí del encargado no confirma lo del dueño."""
    enviar(est["tel_dueno"], "llovieron 11 mm")
    worker.procesar_todo()
    enviar(est["tel_encargado"], "si")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.NADA_PENDIENTE
    assert lluvias(admin, est) == []


def test_el_encargado_carga_y_la_lluvia_queda_a_su_nombre(worker, admin, enviar, est):
    enviar(est["tel_encargado"], "llovieron 3 mm")
    worker.procesar_todo()
    enviar(est["tel_encargado"], "sí")
    worker.procesar_todo()
    assert lluvias(admin, est)[0][2] == est["encargado"]


def test_aislamiento_la_lluvia_va_solo_al_establecimiento_de_quien_la_manda(worker, admin, enviar, est):
    """RNF-16: el aviso de lluvia repetida y la carga miran solo el establecimiento propio."""
    otro = crear_establecimiento(admin, "Bot vecino")
    tel_otro = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    enviar(tel_otro, "ayer llovieron 50 mm")
    worker.procesar_todo()
    enviar(tel_otro, "si")
    worker.procesar_todo()
    enviar(est["tel_dueno"], "ayer llovieron 20 mm")
    worker.procesar_todo()
    enviar(est["tel_dueno"], "si")
    worker.procesar_todo()
    assert [mm for _, mm, *_ in lluvias(admin, est)] == [Decimal("20.0")]
    assert [mm for _, mm, *_ in lluvias(admin, otro)] == [Decimal("50.0")]


def test_numero_no_registrado(worker, canal, admin, enviar):
    """RB-15: un número desconocido no carga nada y recibe el texto fijo."""
    m = enviar("+5491100009999", "llovieron 20 mm")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.NO_REGISTRADO
    assert estado(admin, m) == "rechazado"


def test_membresia_dada_de_baja_no_carga(worker, canal, admin, enviar, est):
    """RB-15: si el dueño da de baja al encargado, el acceso se corta en el momento."""
    m = enviar(est["tel_encargado"], "llovieron 20 mm")
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["encargado"],))
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.SIN_ESTABLECIMIENTO
    assert estado(admin, m) == "rechazado"


def test_fuera_de_tema(worker, canal, admin, enviar, est):
    m = enviar(est["tel_dueno"], "¿va a llover mañana?")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.FUERA_DE_TEMA
    assert estado(admin, m) == "fuera_de_tema"


@pytest.mark.parametrize("tipo, respuesta", [("video", textos.ARCHIVO_NO_SE_LEE), ("document", textos.ARCHIVO_NO_SE_LEE),
                                             ("image", textos.ARCHIVO_NO_SE_LEE), ("sticker", textos.FUERA_DE_TEMA),
                                             ("location", textos.FUERA_DE_TEMA)])
def test_un_archivo_que_no_se_lee_no_pasa_por_el_modelo(worker, canal, modelo, enviar, est, tipo, respuesta):
    enviar(est["tel_dueno"], f"[no soportado] {tipo}")
    worker.procesar_todo()
    assert canal.ultimo().texto == respuesta
    assert modelo.llamadas == []


def test_un_video_con_una_carga_pendiente_no_la_toca(worker, canal, modelo, admin, enviar, est):
    enviar(est["tel_dueno"], "llovieron 20 mm")
    worker.procesar_todo()
    pregunta, llamadas = canal.ultimo(), len(modelo.llamadas)
    enviar(est["tel_dueno"], "[no soportado] video")
    worker.procesar_todo()
    assert canal.textos()[-2:] == [textos.ARCHIVO_NO_SE_LEE, pregunta.texto]
    assert canal.ultimo().opciones == pregunta.opciones and len(modelo.llamadas) == llamadas
    enviar(est["tel_dueno"], "sí")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Listo, cargué la lluvia")


def test_otra_carga_todavia_no_se_carga_por_el_bot(worker, canal, modelo, admin, enviar, est):
    modelo.clasificaciones["vendí la sembradora vieja"] = Clasificacion(
        "carga", [FragmentoCarga("otra_carga", "vendí la sembradora vieja")])
    m = enviar(est["tel_dueno"], "vendí la sembradora vieja")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.NO_DISPONIBLE.format(que="eso")
    assert estado(admin, m) == "rechazado"


def test_si_sin_nada_pendiente(worker, canal, enviar, est):
    enviar(est["tel_dueno"], "Sí")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.NADA_PENDIENTE


def test_si_falla_el_modelo_no_se_carga_nada_y_se_avisa(worker, canal, admin, enviar, est, modelo):
    modelo.falla = ErrorModelo("caído")
    m = enviar(est["tel_dueno"], "llovieron 20 mm")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.ERROR
    assert estado(admin, m) == "error"
    assert "error" in pasos(admin, m)
    assert lluvias(admin, est) == []


def test_si_falla_el_envio_la_carga_igual_queda_y_se_anota(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    m = enviar(tel, "llovieron 6 mm")
    worker.procesar_todo()
    si = enviar(tel, "si")

    def caido(*args):
        raise OSError("sin red")
    canal.enviar_texto = caido
    worker.procesar_todo()
    assert len(lluvias(admin, est)) == 1
    assert estado(admin, m) == "ejecutado"
    # El error de envío queda en la línea de tiempo del mensaje que no recibió respuesta.
    # La respuesta queda anotada aunque no haya llegado: así se ve qué se le quiso decir.
    assert pasos(admin, si) == ["recibido", "respuesta", "error"]


def test_audio_todavia_no(worker, canal, admin, enviar, est):
    m = enviar(est["tel_dueno"], tipo="audio", media_id="media-1")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.AUDIO_NO_DISPONIBLE
    assert estado(admin, m) == "rechazado"


def test_un_mensaje_trabado_vuelve_a_la_cola_y_se_procesa(worker, canal, admin, enviar, est):
    m = enviar(est["tel_dueno"], "llovieron 2 mm")
    admin.execute("update mensaje_bot set estado = 'procesando', actualizado_en = now() - interval '15 minutes' "
                  "where id = %s", (m,))
    assert worker.procesar_todo() == 0          # trabado: la persona no tiene nada para tomar
    assert worker.liberar_trabados() == 1
    worker.procesar_todo()
    assert canal.ultimo().texto == "Lluvia: 2 mm el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
