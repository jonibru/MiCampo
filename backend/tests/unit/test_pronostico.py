"""El cliente de WeatherAPI, sin salir a la red: trece provincias, fallas, reintento y caché (RF-46, 30/12/2026)."""
import http.client
import http.server
import io
import json
import logging
import threading
import urllib.error
import urllib.parse
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from micampo import pronostico
from micampo.config import _minutos
from micampo.fechas import ZONA
from micampo.operaciones.ventana import calcular, delta_t_de
from micampo.pronostico import MAXIMO_POR_DIA, Dia, PronosticoNoDisponible, WeatherApi, franjas, leer
from weatherapi import LUGARES, Red, respuesta

CLAVE = "secreta123"
SALTA = tuple(map(Decimal, LUGARES["Salta"][0]))


class Reloj:
    def __init__(self):
        self.hora = datetime(2026, 12, 3, 9, 0, tzinfo=ZONA)

    def __call__(self):
        return self.hora

    def avanzar(self, **cuanto):
        self.hora += timedelta(**cuanto)


@pytest.fixture
def reloj():
    return Reloj()


def cliente(red, reloj, **kw):
    dormidas = []
    p = WeatherApi(CLAVE, reloj=reloj, abrir=red, dormir=dormidas.append, **kw)
    p.dormidas = dormidas
    return p


def http_error(estado, codigo=None, **cabeceras):
    cuerpo = io.BytesIO(json.dumps({"error": {"code": codigo, "message": "x"}}).encode() if codigo else b"<html>")
    return urllib.error.HTTPError(f"https://api.weatherapi.com/v1/forecast.json?key={CLAVE}", estado, "x",
                                  {k.replace("_", "-"): v for k, v in cabeceras.items()}, cuerpo)


def falla(p, punto=SALTA, **kw):
    with pytest.raises(PronosticoNoDisponible):
        p.tiempo(*punto, **kw)


@pytest.mark.parametrize("lugar", LUGARES)
def test_tres_dias_en_cada_provincia(lugar, reloj):
    punto, enviado, zona = LUGARES[lugar]
    red = Red(respuesta(zona))
    t = cliente(red, reloj).tiempo(*map(Decimal, punto))
    assert t.dias == tuple(Dia(date(2026, 12, d), 12.44, 80.0, 22.3, pytest.approx(37.7), "SO", 20.6, 34.4, "lluvia", "luna", 11) for d in (3, 4, 5))
    assert len(t.momentos) == 72 and t.momentos[0].hora == datetime(2026, 12, 3, tzinfo=ZONA)
    assert t.sol[0][0].isoformat() == "2026-12-03T05:40:00-03:00"
    assert (t.actualizado_en, t.desactualizado) == (reloj.hora, False)
    partes = urllib.parse.urlsplit(red.urls[0])
    assert (partes.scheme, partes.hostname, partes.path) == ("https", "api.weatherapi.com", "/v1/forecast.json")
    assert dict(urllib.parse.parse_qsl(partes.query)) == {"key": CLAVE, "q": enviado, "days": "3", "aqi": "no", "alerts": "no"}
    assert red.esperas == [5.0]


def test_con_la_hora_de_bolivia_las_horas_salen_en_la_de_argentina(reloj):
    t = cliente(Red(respuesta("America/La_Paz")), reloj).tiempo(*SALTA)
    assert t.momentos[0].hora == datetime(2026, 12, 3, 1, tzinfo=ZONA)
    assert t.sol[0][0].isoformat() == "2026-12-03T06:40:00-03:00"


def test_los_campos_cercanos_comparten_el_pedido_y_uno_lejano_no(reloj):
    red = Red(respuesta(), respuesta())
    p = cliente(red, reloj)
    p.tiempo(*SALTA)
    p.tiempo(SALTA[0] + Decimal("0.03"), SALTA[1] - Decimal("0.03"))
    assert len(red.urls) == 1
    p.tiempo(*map(Decimal, LUGARES["Formosa"][0]))
    assert len(red.urls) == 2


@pytest.mark.parametrize("minutos", [30, 60])
def test_se_recuerda_lo_configurado(reloj, minutos):
    red = Red(respuesta(), respuesta())
    p = cliente(red, reloj, validez=timedelta(minutes=minutos))
    p.tiempo(*SALTA)
    reloj.avanzar(minutes=minutos, seconds=-1)
    p.tiempo(*SALTA)
    assert len(red.urls) == 1
    reloj.avanzar(seconds=1)
    assert p.tiempo(*SALTA).actualizado_en == reloj.hora and len(red.urls) == 2


@pytest.mark.parametrize("texto, minutos", [("", 60), ("45", 45), (" 30 ", 30), ("5", 30), ("600", 60), ("una hora", 60)])
def test_los_minutos_van_de_30_a_60(texto, minutos):
    assert _minutos(texto) == minutos


@pytest.mark.parametrize("error, espera", [
    (http_error(429, 2012), 1.0), (http_error(429, 2012, Retry_After="3"), 3.0), (http_error(500), 1.0), (http_error(503), 1.0),
    (http_error(503, Retry_After="Wed, 21 Oct 2026 07:28:00 GMT"), 1.0)])
def test_429_y_5xx_se_reintentan_una_vez(reloj, error, espera):
    red = Red(error, respuesta())
    p = cliente(red, reloj)
    assert p.tiempo(*SALTA).dias and len(red.urls) == 2 and p.dormidas == [espera]


@pytest.mark.parametrize("estado", [429, 503])
def test_si_el_reintento_falla_no_hay_otro_y_se_espera_un_minuto(reloj, estado):
    red = Red(http_error(estado), http_error(estado), respuesta())
    p = cliente(red, reloj)
    falla(p)
    reloj.avanzar(seconds=59)
    falla(p)
    assert len(red.urls) == 2
    reloj.avanzar(seconds=1)
    assert p.tiempo(*SALTA).dias


def test_si_pide_esperar_mucho_no_se_reintenta(reloj):
    red = Red(http_error(429, Retry_After="60"))
    p = cliente(red, reloj)
    falla(p)
    assert len(red.urls) == 1 and p.dormidas == []


@pytest.mark.parametrize("error", [
    http_error(400, 1006), http_error(404), TimeoutError(), urllib.error.URLError("sin red"), http.client.IncompleteRead(b"")])
def test_otros_4xx_la_espera_agotada_y_la_red_caida_no_se_reintentan(reloj, error):
    red = Red(error)
    p = cliente(red, reloj)
    falla(p)
    assert len(red.urls) == 1 and p.dormidas == []


@pytest.mark.parametrize("estado, codigo", [(401, 2006), (403, 2007), (403, 2008)])
def test_sin_cupo_o_con_la_clave_mal_se_deja_de_pedir_un_rato_para_todos(reloj, estado, codigo, caplog):
    red = Red(http_error(estado, codigo), respuesta())
    p = cliente(red, reloj)
    falla(p)
    reloj.avanzar(minutes=14)
    falla(p, tuple(map(Decimal, LUGARES["Formosa"][0])))
    assert len(red.urls) == 1 and str(codigo) in caplog.text
    reloj.avanzar(minutes=1)
    assert p.tiempo(*SALTA).dias


def test_el_dato_viejo_sirve_hasta_las_24_horas_y_solo_a_quien_lo_acepta(reloj):
    red = Red(respuesta(), *[TimeoutError() for _ in range(4)])
    p = cliente(red, reloj)
    bueno = p.tiempo(*SALTA)
    reloj.avanzar(hours=2)
    falla(p)                                                          # la ventana para pulverizar no usa datos viejos
    t = p.tiempo(*SALTA, viejo=True)
    assert (t.desactualizado, t.actualizado_en, t.dias) == (True, bueno.actualizado_en, bueno.dias)
    assert len(red.urls) == 2                                         # la falla se recordó
    reloj.avanzar(hours=21, minutes=59)
    assert p.tiempo(*SALTA, viejo=True).desactualizado
    reloj.avanzar(minutes=1)
    falla(p, viejo=True)


def test_despues_de_un_dato_viejo_vuelve_el_nuevo(reloj):
    red = Red(respuesta(), TimeoutError(), respuesta())
    p = cliente(red, reloj)
    p.tiempo(*SALTA)
    reloj.avanzar(hours=2)
    p.tiempo(*SALTA, viejo=True)
    reloj.avanzar(minutes=1)
    assert not p.tiempo(*SALTA, viejo=True).desactualizado


def test_el_tope_del_dia_es_de_todos_y_entra_en_el_cupo_gratis():
    assert MAXIMO_POR_DIA * 31 <= 100_000


def test_al_llegar_al_tope_del_dia_no_se_pide_mas_hasta_manana(reloj, caplog):
    """Cuentan los reintentos. Lo recordado sigue sirviendo, y el aviso va al registro una sola vez."""
    red = Red(respuesta(), http_error(503), respuesta(), respuesta())
    p = cliente(red, reloj, maximo=3)
    formosa, chaco = (tuple(map(Decimal, LUGARES[x][0])) for x in ("Formosa", "Chaco"))
    p.tiempo(*SALTA)
    p.tiempo(*formosa)                                                # el 503 y su reintento
    falla(p, chaco)
    assert not p.tiempo(*SALTA).desactualizado                        # de la caché
    reloj.avanzar(hours=14, minutes=59)                               # las 23:59
    falla(p)
    assert p.tiempo(*SALTA, viejo=True).desactualizado
    assert len(red.urls) == 3 and caplog.text.count("tope del día") == 1
    reloj.avanzar(minutes=1)
    assert p.tiempo(*chaco).dias and len(red.urls) == 4


def test_si_el_tope_llega_con_el_primer_intento_no_hay_reintento(reloj):
    red = Red(http_error(503))
    p = cliente(red, reloj, maximo=1)
    falla(p)
    assert len(red.urls) == 1 and p.dormidas == []


def test_varios_a_la_vez_hacen_un_solo_pedido(reloj):
    seguir, red = threading.Event(), Red(respuesta())

    def lenta(url, timeout):
        seguir.wait(5)
        return red(url, timeout)
    p, salieron = cliente(lenta, reloj), []
    hilos = [threading.Thread(target=lambda: salieron.append(p.tiempo(*SALTA))) for _ in range(5)]
    for h in hilos:
        h.start()
    seguir.set()
    for h in hilos:
        h.join(5)
    assert len(salieron) == 5 and len(red.urls) == 1


@pytest.mark.parametrize("dato, del_dia", [("gust_kph", "rafaga_max"), ("wind_kph", "viento_direccion"), ("wind_dir", "viento_direccion")])
@pytest.mark.parametrize("valor", [None, "imposible"])
def test_lo_que_falta_queda_vacio_y_nunca_en_cero(reloj, dato, del_dia, valor):
    if valor == "imposible":
        valor = "XX" if dato == "wind_dir" else -9999
    t = cliente(Red(respuesta(**{dato: valor})), reloj).tiempo(*SALTA)
    assert [getattr(d, del_dia) for d in t.dias] == [None] * 3


def test_sin_los_datos_del_dia_o_de_una_hora(reloj):
    datos = respuesta()
    datos["forecast"]["forecastday"][0]["day"] = {}
    del datos["forecast"]["forecastday"][1]["hour"][4]["gust_kph"]     # la máxima podría ser justo esa
    t = cliente(Red(datos), reloj).tiempo(*SALTA)
    assert (t.dias[0].lluvia, t.dias[0].prob_lluvia, t.dias[0].viento_max, t.dias[0].temp_min, t.dias[0].temp_max) == (None,) * 5
    assert (t.dias[1].rafaga_max, t.dias[1].lluvia) == (None, 12.44)


@pytest.mark.parametrize("dato", ["temp_c", "humidity", "wind_kph", "gust_kph", "precip_mm", "chance_of_rain"])
def test_la_ventana_no_adivina_lo_que_falta(reloj, dato):
    dias = calcular(cliente(Red(respuesta(**{dato: None})), reloj).tiempo(*SALTA), reloj.hora)
    assert {(d.tramos, d.motivo) for d in dias} == {((), "faltan datos del pronóstico")}


@pytest.mark.parametrize("hora", range(24))
def test_los_tres_dias_alcanzan_para_la_ventana_a_cualquier_hora(reloj, hora):
    t = cliente(Red(respuesta()), reloj).tiempo(*SALTA)
    dias = calcular(t, datetime(2026, 12, 3, hora, 30, tzinfo=ZONA))
    assert all(d.motivo != "faltan datos del pronóstico" for d in dias) and any(not x.de_noche for d in dias for x in d.tramos)


@pytest.mark.parametrize("cuerpo", [
    b"<html>", b"", [], {}, {"error": {"code": 1006}}, respuesta(dias=0), respuesta(temp_c="25"), respuesta(temp_c=float("nan")),
    respuesta(temp_c=10 ** 400), respuesta(time_epoch=10 ** 30), respuesta(time_epoch=None), respuesta() | {"location": {"tz_id": "Marte/Base"}},
    respuesta() | {"forecast": {"forecastday": ["x"]}}, respuesta() | {"forecast": None}], ids=range(14))
def test_una_respuesta_que_no_se_entiende_no_rompe(reloj, cuerpo):
    red = Red(cuerpo)
    falla(cliente(red, reloj))
    assert len(red.urls) == 1


@pytest.mark.parametrize("error", [
    http_error(401, 2006), http_error(400, 1006), http_error(503), TimeoutError(), http.client.InvalidURL(f"key={CLAVE}"),
    urllib.error.URLError(f"key={CLAVE}")])
def test_la_clave_y_el_punto_no_salen_en_el_registro_ni_en_el_error(reloj, error, caplog):
    p = cliente(Red(error, http_error(503)), reloj)
    with caplog.at_level(logging.DEBUG), pytest.raises(PronosticoNoDisponible) as e:
        p.tiempo(*SALTA)
    assert caplog.text and not any(x in caplog.text + repr(p) for x in (CLAVE, "24.8", "24.7"))
    assert (str(e.value), e.value.__cause__, e.value.__context__) == ("", None, None)


@pytest.mark.parametrize("lugar", LUGARES)
def test_un_dia_entero_de_fallas_en_cada_provincia(lugar, reloj):
    """Éxito, caché, 429 y 5xx con un reintento, 4xx y espera agotada sin reintento, y el dato viejo hasta las 24 horas."""
    punto, enviado, zona = LUGARES[lugar]
    punto, buena = tuple(map(Decimal, punto)), respuesta(zona)
    red = Red(buena, http_error(429, 2012, Retry_After="2"), buena, http_error(503), buena, http_error(503), http_error(503),
              http_error(400, 1006), TimeoutError(), TimeoutError(), TimeoutError(), buena)
    p = cliente(red, reloj)

    def pide(pedidos, **kw):
        """Cuántos pedidos salieron de más; y el resultado, None si no hay."""
        antes = len(red.urls)
        try:
            t = p.tiempo(*punto, **kw)
        except PronosticoNoDisponible:
            t = None
        assert len(red.urls) - antes == pedidos
        return t

    assert len(pide(1).dias) == 3
    reloj.avanzar(minutes=59)
    assert not pide(0).desactualizado                                 # de la caché
    reloj.avanzar(minutes=1)
    assert pide(2) and p.dormidas == [2.0]                            # 429 y anda el segundo
    reloj.avanzar(hours=1)
    ultimo = pide(2)                                                  # 503 y anda el segundo
    assert ultimo.actualizado_en == reloj.hora and p.dormidas == [2.0, 1.0]
    reloj.avanzar(hours=1)
    assert pide(2, viejo=True).desactualizado                         # 503 dos veces: no hay un tercero
    for _ in ("400", "espera agotada"):
        reloj.avanzar(minutes=1)
        assert pide(1, viejo=True).actualizado_en == ultimo.actualizado_en
        assert pide(0) is None                                        # la ventana no usa el viejo
    assert len(p.dormidas) == 3
    reloj.hora = ultimo.actualizado_en + timedelta(hours=23, minutes=59)
    assert pide(1, viejo=True).desactualizado
    reloj.avanzar(minutes=1)
    assert pide(1, viejo=True) is None
    reloj.avanzar(minutes=1)
    assert not pide(1, viejo=True).desactualizado and red.respuestas == []
    assert {urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["q"][0] for u in red.urls} == {enviado}


@pytest.mark.parametrize("lugar", LUGARES)
@pytest.mark.parametrize("hora, esperado", [
    (7, [["de 8 a 14 h", "de 17 a 23 h"]] * 2),
    (22, [["de 22 a 4 h del viernes 4/12"], ["de 8 a 14 h", "de 17 a 23 h"], ["de 8 a 14 h"]])])
def test_la_ventana_de_dia_y_de_noche_en_cada_provincia(lugar, reloj, hora, esperado):
    """Con 12 km/h todo el día y el sol de 5:40 a 19:58: de día es de 8 a 17."""
    punto, _, zona = LUGARES[lugar]
    datos = respuesta(zona, wind_kph=12.0, gust_kph=16.0)
    dias = calcular(cliente(Red(datos), reloj).tiempo(*map(Decimal, punto)), datetime(2026, 12, 3, hora, tzinfo=ZONA))
    assert [[t.horario for t in d.tramos] for d in dias] == esperado
    assert all(len(t.avisos) == t.de_noche and (not t.avisos or "inversión térmica" in t.avisos[0]) for d in dias for t in d.tramos)


@pytest.mark.parametrize("lugar", LUGARES)
def test_si_faltan_datos_en_una_provincia_no_se_inventan(lugar, reloj):
    punto, _, zona = LUGARES[lugar]
    datos = respuesta(zona, gust_kph=None)
    datos["forecast"]["forecastday"][0]["day"] = {}
    t = cliente(Red(datos), reloj).tiempo(*map(Decimal, punto))
    assert (t.dias[0].lluvia, t.dias[0].rafaga_max, t.dias[1].lluvia, t.dias[1].rafaga_max) == (None, None, 12.44, None)
    dias = calcular(t, reloj.hora)
    assert dias and {(d.tramos, d.motivo) for d in dias} == {((), "faltan datos del pronóstico")}


def del_3(**horas):
    """Los 3 días de siempre, con lo que se cambie en las horas del jueves 3: h15={"precip_mm": 2.5}."""
    datos = respuesta()
    for hora, cambios in horas.items():
        datos["forecast"]["forecastday"][0]["hour"][int(hora[1:])].update(cambios)
    return leer(datos)


@pytest.mark.parametrize("hora, minuto, primera, cuantas", [
    (0, 0, 0, 24), (2, 59, 0, 24), (3, 0, 3, 23), (9, 40, 9, 21), (20, 59, 18, 18), (23, 59, 21, 17)])
def test_las_franjas_van_de_la_que_esta_en_curso_al_fin_del_tercer_dia(hora, minuto, primera, cuantas):
    f = franjas(leer(respuesta()), datetime(2026, 12, 3, hora, minuto, tzinfo=ZONA))
    assert (len(f), f[0].desde, f[0].hasta) == (cuantas, datetime(2026, 12, 3, primera, tzinfo=ZONA),
                                                datetime(2026, 12, 3, primera, tzinfo=ZONA) + timedelta(hours=3))
    assert f[-1].hasta == datetime(2026, 12, 6, tzinfo=ZONA)
    assert all(a.hasta == b.desde for a, b in zip(f, f[1:]))


def test_una_franja_suma_la_lluvia_y_toma_los_maximos_de_sus_3_horas():
    """La hora 14 y la 18 son de otras franjas: no cuentan."""
    ajena = {"precip_mm": 90.0, "chance_of_rain": 99, "wind_kph": 80.0, "gust_kph": 99.0, "temp_c": 45.0}
    t = del_3(h14=ajena, h18=ajena, h15={"precip_mm": 0.1, "chance_of_rain": 20, "wind_kph": 12.0, "gust_kph": 40.0, "temp_c": 30.5},
              h16={"precip_mm": 0.2, "chance_of_rain": 70, "wind_kph": 25.0, "gust_kph": 31.0, "wind_dir": "NW", "temp_c": 27.0},
              h17={"precip_mm": 2.5, "chance_of_rain": 60, "wind_kph": 18.0, "gust_kph": 30.0, "temp_c": 24.0})
    f = franjas(t, datetime(2026, 12, 3, 15, tzinfo=ZONA))[0]
    assert (f.lluvia, f.prob_lluvia, f.viento_max, f.rafaga_max, f.viento_direccion, f.temp_min, f.temp_max) == (
        pytest.approx(2.8), 70.0, 25.0, 40.0, "NO", 24.0, 30.5)


@pytest.mark.parametrize("dato, vacios", [
    ("precip_mm", ["lluvia"]), ("chance_of_rain", ["prob_lluvia"]), ("wind_kph", ["viento_max", "viento_direccion"]),
    ("gust_kph", ["rafaga_max"]), ("temp_c", ["temp_min", "temp_max"]), ("humidity", ["humedad_min", "humedad_max"]), ("condition", ["cielo"]),
    ("is_day", ["cielo"])])
def test_si_a_una_hora_le_falta_un_dato_la_franja_no_lo_da(dato, vacios):
    f = franjas(del_3(h16={dato: None}), datetime(2026, 12, 3, 15, tzinfo=ZONA))
    datos = ("lluvia", "prob_lluvia", "viento_max", "rafaga_max", "viento_direccion", "temp_min", "temp_max", "humedad_min", "humedad_max", "cielo")
    assert [d for d in datos if getattr(f[0], d) is None] == vacios
    assert None not in [getattr(f[1], d) for d in datos]                  # la que sigue no se entera


def test_una_hora_que_no_vino_deja_su_franja_sin_datos_y_la_de_bolivia_se_corre():
    """Con la hora de Bolivia, el día del lugar empieza a la 1 de la Argentina."""
    t = leer(respuesta("America/La_Paz"))
    f = franjas(t, datetime(2026, 12, 3, 0, 30, tzinfo=ZONA))
    assert (f[0].lluvia, f[0].viento_max, f[0].temp_min) == (None, None, None)
    assert (f[1].lluvia, f[-1].hasta, len(f)) == (0.0, datetime(2026, 12, 6, tzinfo=ZONA), 24)


def cond(codigo, **mas):
    return {"condition": {"code": codigo}} | mas


# Los 60 de https://www.weatherapi.com/docs/weather_conditions.json, mirados el 30/12/2026.
CODIGOS = {("sol", "luna"): [1000], ("solnube", "nubenoche"): [1003], ("nube", "nubenoche"): [1006, 1009, 1030, 1135, 1147],
           ("lluvia", "lluvia"): [1063, 1069, 1072, 1150, 1153, 1168, 1171, 1180, 1183, 1186, 1189, 1192, 1195, 1198, 1201, 1204, 1207,
                                  1237, 1240, 1243, 1246, 1249, 1252, 1261, 1264],
           ("tormenta", "tormenta"): [1087, 1273, 1276, 1279, 1282],
           (None, None): [1012, 1015, 1018, 1021, 1024, 1027, 1033, 1036, 1039, 1042, 1045, 1048, 1066, 1114, 1117, 1210, 1213, 1216, 1219,
                          1222, 1225, 1255, 1258]}


@pytest.mark.parametrize("dibujos, codigo", [(d, c) for d, codigos in CODIGOS.items() for c in codigos])
def test_el_dibujo_de_cada_codigo_de_weatherapi(dibujos, codigo):
    horas = leer(respuesta(**cond(codigo))).momentos
    assert (horas[12].cielo, horas[23].cielo) == dibujos


def test_los_codigos_son_todos_los_documentados():
    assert len({c for codigos in CODIGOS.values() for c in codigos}) == 60


@pytest.mark.parametrize("raro", [cond(9999), cond(None), cond("1000"), cond([1000]), {"condition": None}, {"condition": "Sunny"}, cond(1000, is_day=None),
                                  cond(1000, is_day=7)])
def test_un_codigo_desconocido_no_se_dibuja_ni_rompe_el_pronostico(raro):
    t = leer(respuesta(**raro))
    assert {m.cielo for m in t.momentos} == {None} and t.dias[0].cielo_noche is None
    assert calcular(t, datetime(2026, 12, 3, 9, tzinfo=ZONA))[0].tramos


@pytest.mark.parametrize("codigos, dibujo", [
    ((1000, 1003, 1000), "solnube"), ((1006, 1003, 1000), "nube"), ((1009, 1183, 1009), "lluvia"), ((1183, 1195, 1087), "tormenta"),
    ((1000, 9999, 1183), None)])
def test_en_una_franja_manda_el_cielo_mas_severo(codigos, dibujo):
    t = del_3(**{f"h{15 + n}": cond(c) for n, c in enumerate(codigos)})
    assert franjas(t, datetime(2026, 12, 3, 15, tzinfo=ZONA))[0].cielo == dibujo


def test_cerca_de_bolivia_el_dia_es_el_de_la_argentina():
    """Las 23 del jueves en La Paz son las 0 del viernes acá: el jueves salía con la lluvia y el viernes, seco."""
    datos = respuesta(zona="America/La_Paz")
    jueves, viernes, sabado = datos["forecast"]["forecastday"]
    jueves["hour"][23] |= {"precip_mm": 25.0, "chance_of_rain": 90, "temp_c": 12.0} | cond(1195)
    jueves["day"] |= {"totalprecip_mm": 25.0, "daily_chance_of_rain": 90}
    viernes["day"] |= {"totalprecip_mm": 0.0, "daily_chance_of_rain": 0}
    sabado["day"] |= {"daily_chance_of_rain": 0}
    t = leer(datos)
    assert [(d.fecha.day, d.lluvia, d.prob_lluvia, d.cielo) for d in t.dias] == [
        (3, None, 90, None), (4, 25, 90, "lluvia"), (5, 0, 0, "sol")]           # del jueves falta la hora de 0 a 1
    assert [(d.temp_min, d.temp_max, d.viento_max, d.viento_direccion) for d in t.dias] == [
        (None, None, None, None), (12, 25, 22.3, "SO"), (25, 25, 22.3, "SO")]
    assert [d.prob_lluvia_parcial for d in t.dias] == [True, False, False]
    # El detalle cada 3 horas dice lo mismo que el resumen de su día.
    detalle = franjas(t, datetime(2026, 12, 3, 9, tzinfo=ZONA))
    assert [(f.desde.day, f.desde.hour, f.lluvia, f.prob_lluvia) for f in detalle if f.lluvia] == [(4, 0, 25, 90)]


def test_cerca_de_bolivia_una_hora_que_falta_no_se_adivina():
    datos = respuesta(zona="America/La_Paz")
    del datos["forecast"]["forecastday"][1]["hour"][10]
    datos["forecast"]["forecastday"][2]["hour"][10]["precip_mm"] = None
    jueves, viernes, sabado = leer(datos).dias
    assert [(d.lluvia, d.temp_min, d.temp_max, d.viento_max, d.rafaga_max) for d in (jueves, viernes)] == [(None,) * 5] * 2
    assert sabado.lluvia is None and sabado.temp_max == 25


def test_cerca_de_bolivia_la_probabilidad_no_baja_de_la_del_servicio():
    """Con 25 % en cada hora y 80 % en el día, publicaba 25 %."""
    datos = respuesta(zona="America/La_Paz", chance_of_rain=25)
    assert [d.prob_lluvia for d in leer(datos).dias] == [80, 80, 80]
    for d in datos["forecast"]["forecastday"]:
        d["day"]["daily_chance_of_rain"] = 10
    assert [d.prob_lluvia for d in leer(datos).dias] == [25, 25, 25]                   # ni de la de la peor hora


@pytest.mark.parametrize("prob, sale", [(0, None), (None, None), (80, 80)])
def test_cerca_de_bolivia_si_faltan_horas_no_dice_que_no_llueve(prob, sale):
    """Con datos desde las 10, a las 8 decía 0 % y 0 mm."""
    datos = respuesta(zona="America/La_Paz")
    jueves = datos["forecast"]["forecastday"][0]
    jueves["hour"] = jueves["hour"][9:]
    jueves["day"]["daily_chance_of_rain"] = prob
    d = leer(datos).dias[0]
    assert (d.lluvia, d.prob_lluvia, d.cielo, d.temp_max, d.viento_max) == (None, sale, None, None, None)


def test_cerca_de_bolivia_una_hora_sin_probabilidad_no_es_un_0():
    datos = respuesta(zona="America/La_Paz")
    viernes = datos["forecast"]["forecastday"][1]
    viernes["hour"][10]["chance_of_rain"], viernes["day"]["daily_chance_of_rain"] = None, 0
    assert leer(datos).dias[1].prob_lluvia is None


def test_la_noche_es_la_que_empieza_ese_dia_hasta_que_sale_el_sol():
    """El sol se pone a las 19:58 y sale a las 5:40: la tormenta de la madrugada del viernes es de la noche del jueves."""
    datos = respuesta()
    jueves, viernes, sabado = (d["hour"] for d in datos["forecast"]["forecastday"])
    jueves[2] |= cond(1183)                                              # la madrugada del jueves ya no es de su noche
    viernes[5] |= cond(1087)
    viernes[6] |= cond(1183)                                             # ya es de día
    sabado[23] |= cond(1003)                                             # del último día hay hasta las 23
    assert [d.cielo_noche for d in leer(datos).dias] == ["tormenta", "luna", "nubenoche"]


@pytest.mark.parametrize("nubes, horas", [(0, 14), (25, 11), (50, 7), (100, 0)])
def test_las_horas_de_sol_descuentan_las_nubes(nubes, horas):
    """De 5:40 a 19:58 son 14,3 horas."""
    assert [d.horas_sol for d in leer(respuesta(cloud=nubes)).dias] == [horas] * 3


@pytest.mark.parametrize("sale, pone, horas", [("05:30 AM", "06:15 AM", 1), ("05:40 AM", "06:06 AM", 0), ("06:00 AM", "08:00 AM", 2)])
def test_de_las_horas_de_los_bordes_cuenta_solo_su_parte(sale, pone, horas):
    datos = respuesta(cloud=0)
    datos["forecast"]["forecastday"][0]["astro"] = {"sunrise": sale, "sunset": pone}
    assert leer(datos).dias[0].horas_sol == horas


@pytest.mark.parametrize("hora, horas", [(5, None), (12, None), (19, None), (4, 11), (20, 11)])
def test_sin_la_nubosidad_de_una_hora_de_sol_no_hay_horas_de_sol(hora, horas):
    assert [d.horas_sol for d in del_3(**{f"h{hora}": {"cloud": None}}).dias] == [horas, 11, 11]


def test_con_la_hora_de_bolivia_las_horas_de_sol_dan_lo_mismo():
    assert [d.horas_sol for d in leer(respuesta("America/La_Paz")).dias] == [11, 11, 11]


def test_la_humedad_y_el_delta_t_de_una_franja_salen_de_sus_3_horas():
    f = franjas(del_3(h15={"humidity": 40}, h16={"humidity": 70}, h17={"humidity": 55}), datetime(2026, 12, 3, 15, tzinfo=ZONA))[0]
    assert (f.humedad_min, f.humedad_max) == (40.0, 70.0)
    menor, mayor, estado = delta_t_de(f.horas)
    assert 3 < menor < 5 and 8 < mayor < 10 and estado == "cuidado"


@pytest.fixture
def servicio(monkeypatch):
    """Un WeatherAPI de mentira que escucha de verdad, para probar urllib tal cual: contesta (estado, cuerpo) en orden, o
    se queda callado si es None."""
    respuestas, pedidos, soltar = [], [], threading.Event()

    class Contesta(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            pedidos.append(self.path)
            r = respuestas.pop(0)
            if r is None:
                soltar.wait(10)
                return
            self.send_response(r[0])
            self.end_headers()
            self.wfile.write(json.dumps(r[1]).encode())

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Contesta)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(pronostico, "DIRECCION", f"http://127.0.0.1:{s.server_port}/v1/forecast.json")
    yield respuestas, pedidos
    soltar.set()
    s.shutdown()
    s.server_close()


def test_por_la_red_de_verdad_la_clave_va_solo_en_el_pedido(servicio, reloj, caplog, capfd):
    respuestas, pedidos = servicio
    error = {"error": {"code": 2012, "message": f"key={CLAVE}"}}
    p = WeatherApi(CLAVE, reloj=reloj, espera=0.3, dormir=lambda _s: None)
    with caplog.at_level(logging.DEBUG):
        respuestas += [(429, error), (200, respuesta())]
        assert len(p.tiempo(*SALTA).dias) == 3
        for falla_, cuantos in (((503, error), 2), ((400, error), 1), (None, 1), ((200, "x"), 1), ((403, error), 1)):
            reloj.avanzar(hours=1)
            respuestas += [falla_] * cuantos
            falla(p)
            assert respuestas == []
    assert len(pedidos) == 8 and all(f"key={CLAVE}" in x and "q=-24.8%2C-65.4" in x for x in pedidos)
    salida = capfd.readouterr()
    assert "HTTP 429, código 2012" in caplog.text
    assert CLAVE not in caplog.text + salida.out + salida.err
