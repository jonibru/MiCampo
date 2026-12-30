"""«¿Cuándo puedo fumigar Las 80?» y la ubicación de un campo por WhatsApp (RF-46, RB-07, RB-17, RB-22; 29/12/2026)."""
import pytest
from clima import PronosticoFalso, tiempo
from db.helpers import crear_establecimiento
from micampo.bot import consulta_ventana, textos
from micampo.bot.worker import Worker
from micampo.bot.whatsapp import MARCA_UBICACION, parsear_webhook
from micampo.db import transaccion
from micampo.operaciones.campos import crear_campo, crear_lote, listar_campos, ubicar_campo
from micampo.operaciones.puntos_lluvia import crear_punto, fijar_campos
from micampo.operaciones.ubicacion import preparar_ubicacion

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
        # El reloj del bot marca las 10: quedan 8 horas de hoy, y de mañana entran 2 (hasta las 10).
        assert "Las 80" in r.texto and "De día: jueves 3/12 de 10 a 18 h." in r.texto and "en las próximas 24 horas" in r.texto
        assert "De noche o cerca del amanecer y el atardecer: no encontré una buena, hay muy poco viento." in r.texto
        assert r.texto.endswith(consulta_ventana.PIE) and "medí el viento" in r.texto
        assert "WeatherAPI.com" in r.texto and "Servicio Meteorológico Nacional" in r.texto
    assert pronostico.pedidos == [("-33.10000", "-61.50000")] * 2


def test_lo_que_pide_cuidado_se_dice(decir, est, pronostico):
    ubicar(est)
    pronostico.dado = tiempo(viento=17.0, rafaga=26.0)
    [r] = decir(PREGUNTA, lote="Las 80")
    assert "h, con cuidado." in r.texto and "antideriva" in r.texto and "26 km/h" in r.texto and "inversión térmica" in r.texto


def test_el_bot_usa_el_punto_medio_sin_mandar_coordenadas_al_modelo(decir, est, pronostico, modelo):
    def zonas(conn):
        for nombre, lat, lon in (("Casa", "-27.56853", "-61.13742"), ("Rivas", "-27.16853", "-61.53742")):
            zona = crear_punto(conn, nombre, preparar_ubicacion(lat, lon))
            fijar_campos(conn, zona, [est["campo"]])

    est["paso"](zonas)
    [r] = decir(PREGUNTA, "tel_encargado", lote="Las 80")
    assert "De día: " in r.texto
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
    assert "De día: " in decir(numero)[0].texto and pronostico.pedidos == [("-34.00000", "-62.00000")]


def test_mandar_la_ubicacion_con_un_solo_campo(decir, est):
    [r] = decir(PUNTO)
    assert (r.texto, r.opciones) == (textos.UBICACION_DE_UNO.format(campo="Campo"), ["Sí", "No"])
    assert guardadas(est) == {"Campo": None}                    # nada sin el Sí
    assert decir("Sí")[0].texto == textos.UBICACION_GUARDADA.format(campo="Campo")
    assert guardadas(est) == {"Campo": ("-33.12345", "-61.54321")}


def test_mandar_la_ubicacion_con_varios_campos(decir, est):
    otro_campo(est)
    for respuesta in ("2", "la loma"):
        assert "1. Campo\n2. La Loma" in decir(PUNTO)[0].texto
        assert decir(respuesta)[0].texto == textos.UBICACION_GUARDADA.format(campo="La Loma")
        assert guardadas(est) == {"Campo": None, "La Loma": ("-33.12345", "-61.54321")}
        est["paso"](lambda c: ubicar_campo(c, next(x.id for x in listar_campos(c) if x.nombre == "La Loma"), None))


def test_con_no_o_despues_de_media_hora_no_se_guarda(decir, est, reloj):
    decir(PUNTO)
    assert decir("No")[0].texto == textos.UBICACION_NO_GUARDADA
    decir(PUNTO)
    reloj.avanzar(minutes=31)
    assert decir("Sí")[0].texto == textos.NADA_PENDIENTE
    assert guardadas(est) == {"Campo": None}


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
