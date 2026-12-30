"""«¿Cuándo puedo fumigar Las 80?» y la ubicación de una zona por WhatsApp (RF-35, RF-46, RB-07, RB-17, RB-22; 29/12/2026)."""
from dataclasses import replace
from datetime import date

import pytest
from clima import PronosticoFalso, a_las, tiempo
from db.helpers import crear_establecimiento
from bot.test_transcripcion_bot import armar, bajados  # noqa: F401
from micampo.bot import consulta_ventana, textos
from micampo.bot.worker import Worker
from micampo.bot.whatsapp import MARCA_UBICACION, CanalWhatsApp, parsear_webhook
from micampo.bot.formato import formatear
from micampo.db import transaccion
from micampo.operaciones.campos import crear_campo, crear_lote, listar_campos, ubicar_campo
from micampo.operaciones.puntos_lluvia import crear_punto, fijar_campos, listar_puntos, ubicar_punto
from micampo.operaciones.ubicacion import preparar_ubicacion
from micampo.pronostico import Dia

PREGUNTA = "¿cuándo puedo fumigar?"
PUNTO = MARCA_UBICACION + "-33.12345 -61.54321"


@pytest.fixture
def pronostico():
    return PronosticoFalso(tiempo())


@pytest.fixture
def worker(pool, canal, modelo, reloj, pronostico):
    return Worker(pool, canal, modelo, reloj, pronostico=pronostico)


@pytest.fixture
def est(admin, pool):
    e = crear_establecimiento(admin, "Ventana bot")             # con el campo «Campo» y un lote
    admin.execute("update lote set nombre = 'Las 80' where id = %s", (e["lote"],))
    e["tel"], e["tel_encargado"] = (admin.execute("select telefono_whatsapp from usuario where id = %s", (e[q],)).fetchone()[0]
                                    for q in ("dueno", "encargado"))

    def paso(hacer):
        with transaccion(pool, e["dueno"], e["est"], "panel") as c:
            return hacer(c)
    return e | {"paso": paso}


@pytest.fixture
def decir(worker, canal, enviar, est, modelo):
    def _decir(texto, tel="tel", **eleccion):
        if texto == PREGUNTA:
            from micampo.bot.modelo import Clasificacion
            modelo.clasificaciones[texto] = Clasificacion("consulta")
            modelo.consultas[texto] = {"consulta": "ventana", **eleccion}
        antes = len(canal.enviados)
        enviar(est[tel], texto)
        worker.procesar_todo()
        return canal.enviados[antes:]
    return _decir


def ubicar(est, campo_id=None, punto=("-33.1", "-61.5")):
    est["paso"](lambda c: ubicar_campo(c, campo_id or est["campo"], preparar_ubicacion(*punto)))


def guardadas(est):
    return {c.nombre: c.ubicacion and (str(c.ubicacion.latitud), str(c.ubicacion.longitud)) for c in est["paso"](listar_campos)}


def otro_campo(est, nombre="La Loma"):
    campo = est["paso"](lambda c: crear_campo(c, nombre))
    est["paso"](lambda c: crear_lote(c, campo, "Norte", "10"))
    return campo


def test_la_ventana_de_un_lote_para_el_dueno_y_el_encargado(decir, est, pronostico):
    ubicar(est)
    for quien in ("tel", "tel_encargado"):
        [r] = decir(PREGUNTA, quien, lote="Las 80")
        # El reloj del bot marca las 10: del sábado entran 2 horas.
        datos = "- Temperatura: 25 °C\n- Viento: 10 km/h\n- Ráfagas: hasta 15 km/h\n- Delta T: 5\n- Humedad: 60 %"
        assert r.texto.split("\n\n")[-5:-1] == [
            f"Jueves 3/12, de 10 a 16 h:\n{datos}", f"Viernes 4/12, de 8 a 14 h:\n{datos}", f"Sábado 5/12, de 8 a 10 h:\n{datos}",
            "Sin lluvia probable en esas horas ni en las 6 siguientes."]
        assert "Para pulverizar en Las 80 con mosquito, en las próximas 48 horas:" in r.texto
        assert r.texto.endswith("\n\nWeatherAPI.com es un pronóstico general y puede fallar en tu campo.")
        assert "medí el viento" not in r.texto and "Servicio Meteorológico Nacional" not in r.texto
    assert pronostico.pedidos == [("-33.10000", "-61.50000")] * 2


def test_lo_que_pide_cuidado_se_dice(decir, est, pronostico):
    ubicar(est)
    pronostico.dado = tiempo(viento=17.0, rafaga=26.0)
    [r] = decir(PREGUNTA, lote="Las 80")
    assert "Jueves 3/12, de 10 a 16 h, con cuidado:\n" in r.texto and "- Ráfagas: hasta 26 km/h\n" in r.texto
    assert all(r.texto.count(aviso) == 1 for aviso in ("antideriva", "más de 25 km/h", "inversión térmica"))     # una sola vez


def test_cada_dato_del_tramo_va_de_la_hora_mas_baja_a_la_mas_alta(decir, est, pronostico):
    """Un renglón por dato (pedido del 30/12/2026). Lo de fuera del tramo no cuenta."""
    ubicar(est)
    pronostico.dado = tiempo({a_las(11): {"temperatura": 22.0, "humedad": 70.0, "viento": 8.0},
                              a_las(14): {"temperatura": 28.0, "humedad": 55.0, "viento": 14.0, "rafaga": 21.0},
                              a_las(17): {"temperatura": 40.0, "viento": 30.0, "rafaga": 50.0}})
    [r] = decir(PREGUNTA, lote="Las 80")
    datos = ("- Temperatura: de 22 a 28 °C\n- Viento: de 8 a 14 km/h\n- Ráfagas: hasta 21 km/h\n- Delta T: de 4 a 7\n"
             "- Humedad: de 55 a 70 %")
    assert f"Jueves 3/12, de 10 a 16 h:\n{datos}\n\n" in r.texto
    assert f"*Jueves 3/12, de 10 a 16 h:*\n{datos}\n\n" in formatear(r.texto)


def test_dice_que_tramo_es_de_noche_o_se_queda_sin_sol(decir, est, pronostico):
    """Hay productos que necesitan sol: con «con cuidado» no se sabía en cuál."""
    ubicar(est)
    pronostico.dado = tiempo({a_las(h): {"viento": 30.0} for h in (13, 14)}, viento=12.0)
    [r] = decir(PREGUNTA, lote="Las 80")
    assert ", de 15 a 21 h, con poco sol desde las 18 h, con cuidado:\n" in r.texto
    assert ", de 18 a 24 h, de noche o con poco sol, con cuidado:\n" in r.texto and ", de 8 a 14 h:\n" in r.texto
    assert r.texto.count("inversión térmica") == 1 and f"- {consulta_ventana.INVERSION_BOT}" in r.texto


def test_con_cuatro_campos_llega_entero_a_whatsapp(decir, est, pronostico, monkeypatch):
    """Pasaba los 4096 caracteres: el último campo quedaba en el título y se perdía el cierre."""
    ubicar(est)
    for n, nombre in enumerate(("La Loma", "El Bajo", "Rivas")):
        ubicar(est, otro_campo(est, nombre), (f"-3{n + 4}", "-62"))
    malo = {a_las(h, d): {"viento": 30.0} for d in (3, 4, 5) for h in (13, 14)}
    pronostico.dado = replace(tiempo(malo, viento=17.0, rafaga=30.0, humedad=45.0), dias=tuple(
        Dia(date(2026, 12, d), 12.4, 80.0, 30.0, 38.0, "SO", 18.0, 31.0) for d in (3, 4, 5)))
    [r] = decir(PREGUNTA, consulta="pronostico_ventana")
    cuerpos = []
    monkeypatch.setattr(CanalWhatsApp, "_post", lambda self, cuerpo: cuerpos.append(cuerpo["text"]["body"]))
    CanalWhatsApp("T", "1").enviar_texto("+5493735533546", r.texto)
    assert len(formatear(r.texto)) > 4096 and len(cuerpos) > 1 and all(len(c) <= 4096 for c in cuerpos)
    assert "\n\n".join(cuerpos) == formatear(r.texto) and cuerpos[-1].endswith(consulta_ventana.PIE)
    for nombre in ("Campo", "La Loma", "El Bajo", "Rivas"):
        assert f"\n{nombre}, viernes 4/12, de 8 a 12 h, con cuidado:\n" in r.texto      # cada tramo dice de qué campo es
    assert not any(c.rstrip("*").endswith(":") for c in cuerpos)


def test_si_el_pronostico_se_termina_antes_dice_hasta_cuando(decir, est, pronostico):
    ubicar(est)
    t = tiempo()
    pronostico.dado = replace(t, momentos=t.momentos[:60])
    assert "Por ahora el pronóstico alcanza para mirar hasta las 5 h del sábado 5/12." in decir(PREGUNTA, lote="Las 80")[0].texto


def test_si_no_hay_un_buen_momento_dice_por_que_cada_dia(decir, est, pronostico):
    ubicar(est)
    pronostico.dado = tiempo(viento=30.0)
    [r] = decir(PREGUNTA, lote="Las 80")
    assert r.texto.count("/12: de día no hay un buen momento, el viento pasa los 20 km/h.") == 2 and "Sin lluvia" not in r.texto


def test_el_bot_usa_el_punto_medio_sin_mandar_coordenadas_al_modelo(decir, est, pronostico, modelo):
    def zonas(conn):
        for nombre, lat, lon in (("Casa", "-27.56853", "-61.13742"), ("Rivas", "-27.16853", "-61.53742")):
            zona = crear_punto(conn, nombre, preparar_ubicacion(lat, lon))
            fijar_campos(conn, zona, [est["campo"]])

    est["paso"](zonas)
    [r] = decir(PREGUNTA, "tel_encargado", lote="Las 80")
    assert "Jueves 3/12, de 10 a 16 h:\n- " in r.texto
    assert pronostico.pedidos == [("-27.36853", "-61.33742")]
    assert guardadas(est) == {"Campo": None}
    vistos = repr((modelo.llamadas, modelo.contextos, r.texto))
    assert all(p not in vistos for p in ("-27.56853", "-61.13742", "-27.16853", "-61.53742", "-27.36853", "-61.33742"))


def test_sin_ubicacion_o_sin_pronostico(decir, est, pronostico):
    [r] = decir(PREGUNTA, lote="Las 80")
    assert r.texto == consulta_ventana.SIN_UBICACION.format(campo="Campo") and pronostico.pedidos == []
    ubicar(est)
    pronostico.dado = None
    assert decir(PREGUNTA, lote="Las 80")[0].texto == consulta_ventana.SIN_PRONOSTICO


def test_sin_decir_el_lugar_van_todos_los_campos_con_ubicacion(decir, est):
    ubicar(est)
    ubicar(est, otro_campo(est), ("-34", "-62"))
    otro_campo(est, "El Bajo")
    [r] = decir(PREGUNTA)
    assert "pulverizar en Campo" in r.texto and "pulverizar en La Loma" in r.texto
    assert "Sin ubicación cargada: El Bajo." in r.texto


def test_un_lote_que_esta_en_dos_campos_se_elige(decir, est, pronostico):
    ubicar(est, otro_campo(est), ("-34", "-62"))
    otro_campo(est, "El Bajo")
    [r] = decir(PREGUNTA, lote="Norte")
    assert "1. " in r.texto and pronostico.pedidos == []
    numero = next(l[0] for l in r.texto.splitlines() if "La Loma" in l)
    assert "Jueves 3/12, de 10 a 16 h:\n- " in decir(numero)[0].texto and pronostico.pedidos == [("-34.00000", "-62.00000")]


def zona(est, nombre, *campos, punto=None):
    def crear(c):
        z = crear_punto(c, nombre, preparar_ubicacion(*punto) if punto else None)
        fijar_campos(c, z, list(campos))
        return z
    return est["paso"](crear)


def de_zonas(est):
    return {z.nombre: z.ubicacion and (str(z.ubicacion.latitud), str(z.ubicacion.longitud)) for z in est["paso"](listar_puntos)}


GUARDADO = ("-33.12345", "-61.54321")


@pytest.fixture(autouse=True)
def nada_sin_el_si(admin):
    """En todos los tests: cada ubicación guardada por el bot salió de un «Sí» a la propuesta de esa misma zona."""
    yield
    for texto, zona_id, previo in admin.execute(
            "select coalesce(m.transcripcion, m.texto), e.detalle ->> 'registro_id', (select a.borrador -> 'ubicacion' ->> 'propuesta' "
            " from mensaje_bot a where a.usuario_id = m.usuario_id and a.creado_en < m.creado_en "
            " and a.estado = 'consulta_respondida' order by a.creado_en desc limit 1) "
            "from evento_bot e join mensaje_bot m on m.id = e.mensaje_id "
            "where e.paso = 'ejecutado' and e.detalle ->> 'tipo' = 'ubicacion_zona'").fetchall():
        assert textos.interpretar_respuesta(texto) == "si" and previo == zona_id, texto


@pytest.fixture
def zonas(est):
    """Como en la charla del 30/12/2026: Gustavo Lasarzuk es una zona y también un campo, que está en la zona Rivas."""
    gustavo = otro_campo(est, "Gustavo Lasarzuk")
    zona(est, "Casa", est["campo"])
    zona(est, "Gustavo Lasarzuk")
    zona(est, "Rivas", gustavo)
    return gustavo


@pytest.fixture
def hablar(pool, canal, modelo, reloj, enviar, est, bajados):
    """Lo mismo que `decir`, pero por audio: llega la transcripción."""
    def _hablar(texto):
        trabajador = armar(pool, canal, modelo, reloj, {"m": texto})[0]
        antes = len(canal.enviados)
        enviar(est["tel"], tipo="audio", media_id="m")
        trabajador.procesar_todo()
        return canal.enviados[antes:]
    return _hablar


def test_mandar_la_ubicacion_con_una_sola_zona(decir, est):
    assert decir(PUNTO)[0].texto == textos.UBICACION_SIN_ZONAS
    zona(est, "Casa", est["campo"])
    [r] = decir(PUNTO)
    assert (r.texto, r.opciones) == (textos.UBICACION_DE_UNA.format(zona="Casa"), ["Sí", "No"])
    assert de_zonas(est) == {"Casa": None}                      # nada sin el Sí
    r = decir("Sí")[0].texto
    assert "guardé la ubicación de la zona Casa. La usa Campo." in r
    assert de_zonas(est) == {"Casa": GUARDADO} and guardadas(est) == {"Campo": None}
    assert est["paso"](listar_campos)[0].ubicacion_efectiva == preparar_ubicacion(*GUARDADO)       # el campo la hereda


@pytest.mark.parametrize("respuesta", [
    "3", "El 3", "Es la tres.", "la zona 3", "Rivas", "Esta es la ubicación de la zona de Rivas.", "no, es la de Rivas"])
def test_se_pregunta_la_zona_y_se_elige_escribiendo_o_por_audio(decir, hablar, est, zonas, modelo, respuesta):
    for contestar in (decir, hablar):
        [r] = decir(PUNTO)
        assert r.texto.startswith(textos.UBICACION_DE_CUAL) and "1. Casa\n2. Gustavo Lasarzuk\n3. Rivas" in r.texto
        [r] = contestar(respuesta)
        assert (r.texto, r.opciones) == (textos.UBICACION_DE_UNA.format(zona="Rivas"), ["Sí", "No"])
        assert set(de_zonas(est).values()) == {None}
        assert "la ubicación de la zona Rivas" in contestar("Sí")[0].texto
        assert de_zonas(est) == {"Casa": None, "Gustavo Lasarzuk": None, "Rivas": GUARDADO}
        est["paso"](lambda c: ubicar_punto(c, next(z.id for z in listar_puntos(c) if z.nombre == "Rivas"), None))
    assert guardadas(est) == {"Campo": None, "Gustavo Lasarzuk": None}
    assert modelo.llamadas == []


@pytest.mark.parametrize("dicho", ["Esta es la ubicación del campo de Gustavo Lasarzuk.", "este es el campo de Gustavo Lasar-Lazarsuk"])
def test_si_nombra_un_campo_se_propone_su_zona_y_espera_el_si(decir, hablar, est, zonas, dicho):
    """El audio de la charla del 30/12/2026: tiene ocho palabras y el bot contestaba que no podía responder eso."""
    decir(PUNTO)
    [r] = hablar(dicho)
    assert r.texto == textos.UBICACION_DEL_CAMPO.format(campo="Gustavo Lasarzuk", estan="está", zona="Rivas") and r.opciones == ["Sí", "No"]
    assert set(de_zonas(est).values()) == {None}
    assert "La usa Gustavo Lasarzuk." in hablar("Sí, dale")[0].texto
    assert de_zonas(est)["Rivas"] == GUARDADO and guardadas(est)["Gustavo Lasarzuk"] is None


def test_un_campo_con_numero_no_es_la_opcion_de_la_lista(decir, hablar, est, zonas):
    zona(est, "Zona 1", otro_campo(est, "Campo 2"))
    for dicho in ("Es del campo 2", "es del campo dos"):
        assert "4. Zona 1" in decir(PUNTO)[0].texto
        [r] = hablar(dicho)
        assert r.texto == textos.UBICACION_DEL_CAMPO.format(campo="Campo 2", estan="está", zona="Zona 1") and r.opciones == ["Sí", "No"]
        assert set(de_zonas(est).values()) == {None}
    decir(PUNTO)
    assert decir("el campo 3")[0].texto == textos.UBICACION_DE_UNA.format(zona="Rivas")      # no hay: se confirma la opción
    decir(PUNTO)
    assert set(de_zonas(est).values()) == {None}
    [r] = decir("Es de la zona uno")                             # la que se llama así o la primera de la lista
    assert r.texto.startswith(textos.UBICACION_AMBIGUA) and "1. Zona 1\n2. Casa\n" in r.texto


def test_el_numero_y_el_nombre_de_dos_zonas_distintas_se_pregunta(decir, hablar, est):
    for nombre in ("Casa", "Zona 3", "Zorzal"):
        zona(est, nombre)
    for contestar, dicho in ((decir, "la zona 3"), (hablar, "Es la zona tres.")):
        assert "1. Casa\n2. Zona 3\n3. Zorzal" in decir(PUNTO)[0].texto
        [r] = contestar(dicho)
        assert r.texto.startswith(textos.UBICACION_AMBIGUA) and "1. Zona 3\n2. Zorzal\n" in r.texto and not r.opciones
        assert decir("2")[0].texto == textos.UBICACION_DE_UNA.format(zona="Zorzal")
    decir(PUNTO)
    assert decir("3")[0].texto == textos.UBICACION_DE_UNA.format(zona="Zorzal")
    assert set(de_zonas(est).values()) == {None}


def test_el_nombre_se_lee_entero(decir, hablar, est):
    for nombre in ("Don", "Don Che", "Rivas"):
        zona(est, nombre)
    for contestar in (decir, hablar):
        for dicho, es in (("Don Che", "Don Che"), ("Es la zona Don Che, gracias", "Don Che"), ("Don", "Don"), ("Don, gracias", "Don"),
                          ("Rivas, por favor", "Rivas")):
            decir(PUNTO)
            assert contestar(dicho)[0].texto == textos.UBICACION_DE_UNA.format(zona=es)
    assert set(de_zonas(est).values()) == {None}


@pytest.mark.parametrize("propuesta", [None, "Rivas"])
def test_ninguna_respuesta_guarda_sin_el_si(decir, hablar, est, zonas, propuesta):
    """Con la lista o con una zona ya propuesta: ni el número, ni el nombre exacto, ni un «Sí» con algo más."""
    for contestar in (decir, hablar):
        for dicho in ("3", "la 3", "la zona 3", "Rivas", "la zona Rivas", "Sí, Rivas", "Sí, la 1", "Sí, la zona Casa", "Ribas", "guardala en Rivas",
                      "Gustavo Lasarzuk", "el campo Gustavo Lasarzuk", "sí pero no", "no", "gracias", "hola", "qué sé yo", "cancelar"):
            decir(PUNTO)
            if propuesta:
                assert decir(propuesta)[0].texto == textos.UBICACION_DE_UNA.format(zona=propuesta)
            contestar(dicho)
            assert set(de_zonas(est).values()) == {None}, dicho
    decir(PUNTO)
    decir("Sí")                                                  # a la lista: no hay ninguna propuesta
    assert set(de_zonas(est).values()) == {None}


def test_un_nombre_que_es_zona_y_campo_de_otra_se_pregunta(decir, hablar, est, zonas):
    for contestar in (decir, hablar):
        decir(PUNTO)
        [r] = contestar("Gustavo Lasarzuk")
        assert r.texto.startswith(textos.UBICACION_AMBIGUA)
        assert "1. Gustavo Lasarzuk\n2. Rivas\n" in r.texto and set(de_zonas(est).values()) == {None}
    [r] = decir("la zona de Gustavo Lasarzuk")
    assert r.texto == textos.UBICACION_DE_UNA.format(zona="Gustavo Lasarzuk") and set(de_zonas(est).values()) == {None}
    decir("Sí")
    assert {n for n, u in de_zonas(est).items() if u} == {"Gustavo Lasarzuk"}


def test_un_nombre_parecido_nunca_guarda_sin_el_si(decir, hablar, est, zonas):
    antes = ("-34.00000", "-62.00000")
    zona(est, "La Loma Oeste", otro_campo(est, "El Bajo"), punto=antes)
    decir(PUNTO)
    assert "La Loma Oeste" in decir("El Bajo")[0].texto
    for dicho in ("La Loma Este", "Sí, La Loma Este", "No, La Loma Este", "Loma"):
        for contestar in (decir, hablar):
            [r] = contestar(dicho)
            assert textos.UBICACION_FALTA_EL_SI in r.texto and r.opciones == ["Sí", "No"]
            assert de_zonas(est)["La Loma Oeste"] == antes
    decir(PUNTO)
    assert decir("Ribas")[0].texto == textos.UBICACION_DE_UNA.format(zona="Rivas")
    assert de_zonas(est)["Rivas"] is None
    decir("Sí")
    assert de_zonas(est)["Rivas"] == GUARDADO and de_zonas(est)["La Loma Oeste"] == antes


def test_no_a_la_zona_propuesta_deja_elegir_otra(decir, est, zonas):
    decir(PUNTO)
    decir("el campo Gustavo Lasarzuk")
    assert "1. Casa\n2. Gustavo Lasarzuk\n3. Rivas" in decir("No")[0].texto
    decir("1")
    decir("Sí")
    assert de_zonas(est) == {"Casa": GUARDADO, "Gustavo Lasarzuk": None, "Rivas": None}


def test_un_campo_con_dos_zonas_o_sin_ninguna(decir, est, zonas):
    otro_campo(est, "El Bajo")
    zona(est, "Sánchez", est["campo"])
    decir(PUNTO)
    assert "1. Casa\n2. Sánchez\n" in decir("Campo")[0].texto
    [r] = decir("El Bajo")
    assert r.texto.startswith(textos.UBICACION_CAMPO_SIN_ZONA.format(campo="El Bajo")) and "4. Sánchez" in r.texto
    assert set(de_zonas(est).values()) == {None}
    decir("4")
    decir("Sí")
    assert de_zonas(est)["Sánchez"] == GUARDADO


def test_una_respuesta_que_no_se_entiende_no_traba_la_charla(decir, hablar, est, zonas):
    """El 30/12/2026, después del primer audio, «El 9», el nombre y «Cancelar» tampoco servían."""
    decir(PUNTO)
    for contestar, malo in ((hablar, "Esta es la ubicación de lo de Pérez"), (decir, "9"), (decir, "gracias"), (decir, "dale"), (decir, "hola")):
        r = contestar(malo)[0].texto
        assert textos.UBICACION_NO_ENTENDI in r and "3. Rivas" in r
    assert hablar("")[0].texto == textos.AUDIO_SIN_TEXTO
    assert set(de_zonas(est).values()) == {None}
    assert "zona Rivas" in hablar("El tres.")[0].texto
    decir(PUNTO)
    decir("qué sé yo")
    assert decir("Cancelar")[0].texto == textos.UBICACION_NO_GUARDADA
    assert decir("3")[0].texto == textos.FUERA_DE_TEMA           # ya está cerrada


def test_otra_carga_en_el_medio_no_se_toma_como_la_zona(decir, est, zonas):
    for texto in ("llovieron 20 mm en Rivas", "no es la de Rivas"):
        decir(PUNTO)
        decir(texto)
        assert set(de_zonas(est).values()) == {None}
        decir("Cancelar")


def test_cambiar_la_ubicacion_de_una_zona_se_dice_y_queda_en_auditoria(decir, est, admin):
    z = zona(est, "Casa", est["campo"], punto=("-34", "-62"))
    ubicar(est)
    decir(PUNTO)
    r = decir("Sí")[0].texto
    assert "cambié la ubicación de la zona Casa" in r and "Campo sigue con su ubicación propia." in r
    [(antes, usuario)] = admin.execute("select antes ->> 'latitud', usuario_id from auditoria where registro_id = %s "
                                       "and despues ->> 'latitud' = '-33.12345'", (z,)).fetchall()
    assert antes == "-34.00000" and usuario == est["dueno"]


def test_si_deja_de_ser_el_dueno_no_se_guarda(decir, est, zonas, admin):
    decir(PUNTO)
    admin.execute("update membresia set rol = 'encargado' where usuario_id = %s", (est["dueno"],))
    assert decir("3")[0].texto == textos.UBICACION_SOLO_DUENO and set(de_zonas(est).values()) == {None}


def test_con_no_o_despues_de_media_hora_no_se_guarda(decir, est, reloj):
    zona(est, "Casa", est["campo"])
    decir(PUNTO)
    assert decir("No")[0].texto == textos.UBICACION_NO_GUARDADA
    decir(PUNTO)
    reloj.avanzar(minutes=31)
    assert decir("Sí")[0].texto == textos.NADA_PENDIENTE
    assert de_zonas(est) == {"Casa": None}


def test_lo_que_no_se_guarda(decir, est):
    assert decir(PUNTO, "tel_encargado")[0].texto == textos.UBICACION_SOLO_DUENO
    for malo in ("40.4 -3.7", "x", "1 2 3"):
        assert decir(MARCA_UBICACION + malo)[0].texto == textos.UBICACION_NO_SIRVE
    assert guardadas(est) == {"Campo": None}


def test_con_una_carga_esperando_el_si_no_la_pisa(decir, est, admin):
    decir("llovieron 20 mm")
    r = decir(PUNTO)
    assert r[0].texto == textos.UBICACION_DESPUES and r[-1].texto.startswith(textos.SIGO_ESPERANDO) and r[-1].opciones
    decir("Sí")
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1
    assert guardadas(est) == {"Campo": None}


@pytest.mark.parametrize("quien", ["tel", "tel_encargado"])
def test_el_modelo_sabe_que_mando_una_ubicacion_pero_no_cual(decir, est, modelo, monkeypatch, quien):
    """RNF-16: la guarda el sistema, y la que manda un encargado, aunque no se guarde, dice dónde está esa persona."""
    vistos, clasificar = [], modelo.clasificar
    monkeypatch.setattr(modelo, "clasificar", lambda texto, contexto=None, **kw: vistos.append(contexto) or clasificar(texto, contexto=contexto, **kw))
    decir(PUNTO, quien)
    decir("cuánto llovió este mes en el campo", quien)
    assert "Persona: [ubicación compartida]" in vistos[-1]
    assert not any(n in vistos[-1] for n in ("33.12", "61.54"))


def test_el_webhook_de_una_ubicacion():
    def leer(**lugar):
        m = {"id": "w", "from": "549", "timestamp": "1796300000", "type": "location", "location": lugar}
        return parsear_webhook({"entry": [{"changes": [{"value": {"messages": [m]}}]}]})[0].texto
    assert leer(latitude=-33.12345, longitude=-61.54321, name="La Loma") == PUNTO
    assert leer(name="x").startswith("[no soportado]")
