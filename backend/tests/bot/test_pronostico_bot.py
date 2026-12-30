"""«¿Va a llover mañana?», sola o con «quiero fumigar» (RF-35, RF-46, RB-17; pedido del 30/12/2026)."""
from dataclasses import replace
from datetime import date

import pytest
from clima import a_las, tiempo
from micampo.bot import consulta_pronostico, consulta_ventana
from micampo.bot.formato import formatear
from micampo.pronostico import Dia, leer
from test_ventana_bot import decir, est, otro_campo, pronostico, ubicar, worker, zona  # noqa: F401
from weatherapi import respuesta

LLUEVE, LLUEVE_FUMIGAR = "va a llover mañana", "quiero fumigar, va a llover mañana"
DATOS = "- Temperatura: de 18 a 31 °C\n- Viento: hasta 25 km/h\n- Ráfagas: hasta 40 km/h\n- Delta T: 5\n- Humedad: 60 %"


def dia(numero, lluvia=0.0, prob=10.0, viento=25.0, minima=18.0, maxima=31.0):
    return Dia(date(2026, 12, numero), lluvia, prob, viento, 40.0, "SO", minima, maxima)


@pytest.fixture
def preguntar(decir, modelo, pronostico):  # noqa: F811
    """El reloj del bot marca el jueves 3/12 a las 10."""
    from micampo.bot.modelo import Clasificacion
    pronostico.dado = replace(tiempo(), dias=(dia(3), dia(4, 12.4, 80.0), dia(5, 0.0, 55.0)))

    def _preguntar(texto=LLUEVE, tel="tel", **eleccion):
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        modelo.consultas[texto] = {"consulta": "pronostico_ventana" if texto == LLUEVE_FUMIGAR else "pronostico", **eleccion}
        return decir(texto, tel, **eleccion)[0].texto
    return _preguntar


def test_los_tres_dias_para_el_dueno_y_el_encargado(preguntar, est, pronostico):  # noqa: F811
    ubicar(est)
    for quien in ("tel", "tel_encargado"):
        assert preguntar(tel=quien, lote="Las 80") == "\n\n".join([
            "Pronóstico para Las 80:",
            f"Hoy, jueves 3/12:\n- Lluvia: no se espera lluvia (10 % de probabilidad)\n{DATOS}",
            f"Mañana, viernes 4/12:\n- Lluvia: 12,4 mm, 80 % de probabilidad\n{DATOS}",
            f"Pasado mañana, sábado 5/12:\n- Lluvia: puede llover muy poco, 55 % de probabilidad\n{DATOS}",
            "Por ahora veo hasta el sábado 5/12.", consulta_ventana.PIE])
    assert len(pronostico.pedidos) == 2


def test_cerca_de_bolivia_dice_la_lluvia_en_el_dia_de_la_argentina(preguntar, est, pronostico):  # noqa: F811
    ubicar(est)
    datos = respuesta(zona="America/La_Paz")
    jueves, viernes, _ = datos["forecast"]["forecastday"]
    jueves["hour"][23] |= {"precip_mm": 25.0, "chance_of_rain": 90}
    jueves["day"] |= {"totalprecip_mm": 25.0, "daily_chance_of_rain": 90}
    viernes["day"] |= {"totalprecip_mm": 0.0, "daily_chance_of_rain": 0}
    pronostico.dado = leer(datos)
    r = preguntar(lote="Las 80")
    assert "Hoy, jueves 3/12:\n- Lluvia: 90 % de probabilidad, sin dato de cuántos mm\n" in r
    assert "Mañana, viernes 4/12:\n- Lluvia: 25 mm, 90 % de probabilidad\n" in r


def test_cerca_de_bolivia_nunca_dice_que_no_llueve_de_menos(preguntar, est, pronostico):  # noqa: F811
    ubicar(est)
    datos = respuesta(zona="America/La_Paz", chance_of_rain=25)                  # 80 % en el día
    pronostico.dado = leer(datos)
    r = preguntar(lote="Las 80")
    assert "no se espera lluvia" not in r and "viernes 4/12:\n- Lluvia: puede llover muy poco, 80 % de probabilidad\n" in r
    datos = respuesta(zona="America/La_Paz")
    jueves = datos["forecast"]["forecastday"][0]
    jueves["hour"], jueves["day"]["daily_chance_of_rain"] = jueves["hour"][9:], 0
    pronostico.dado = leer(datos)
    assert "Hoy, jueves 3/12:\n- Lluvia: sin datos\n\n" in preguntar(lote="Las 80")      # tampoco la humedad de medio día


def test_si_quiere_fumigar_va_tambien_la_ventana(preguntar, est):  # noqa: F811
    ubicar(est)
    r = preguntar(LLUEVE_FUMIGAR, lote="Las 80")
    assert r.startswith("Pronóstico para Las 80") and "12,4 mm" in r
    assert r.index("12,4 mm") < r.index("Para pulverizar en Las 80") < r.index("Jueves 3/12, de 10 a 16 h:\n")
    assert "medí el viento" not in r and r.count(consulta_ventana.PIE) == 1
    assert "Para pulverizar" not in preguntar(lote="Las 80")


@pytest.mark.parametrize("texto", [LLUEVE, LLUEVE_FUMIGAR])
def test_un_campo_sin_ubicacion_propia_usa_la_de_su_zona(preguntar, est, pronostico, texto):  # noqa: F811
    zona(est, "Rivas", est["campo"], punto=("-33.1", "-61.5"))
    r = preguntar(texto, lote="Las 80")
    assert "Mañana, viernes 4/12:\n- Lluvia: 12,4 mm" in r and "Sin ubicación" not in r and r.endswith(consulta_ventana.PIE)
    assert ("Jueves 3/12, de 10 a 16 h:\n" in r) == (texto == LLUEVE_FUMIGAR)
    assert set(pronostico.pedidos) == {("-33.10000", "-61.50000")}


def test_los_campos_cercanos_van_juntos_y_se_dice_cual_no_tiene_ubicacion(preguntar, est, pronostico):  # noqa: F811
    ubicar(est, punto=("-33.12", "-61.51"))
    ubicar(est, otro_campo(est), ("-33.08", "-61.49"))
    ubicar(est, otro_campo(est, "Lejano"), ("-34", "-62"))
    otro_campo(est, "El Bajo")
    r = preguntar()
    assert "Pronóstico para Campo y La Loma:" in r and "Pronóstico para Lejano:" in r and len(pronostico.pedidos) == 2
    assert "Sin ubicación cargada: El Bajo." in r and r.count(consulta_ventana.PIE) == 1


def test_sin_ubicacion_o_sin_pronostico(preguntar, est, pronostico):  # noqa: F811
    assert preguntar(lote="Las 80") == consulta_pronostico.SIN_UBICACION.format(campo="Campo") and pronostico.pedidos == []
    ubicar(est)
    pronostico.dado = None
    for texto in (LLUEVE, LLUEVE_FUMIGAR):
        assert preguntar(texto, lote="Las 80") == consulta_ventana.SIN_PRONOSTICO


def test_lo_que_no_vino_no_se_inventa_y_lo_que_paso_no_va(preguntar, est, pronostico):  # noqa: F811
    ubicar(est)
    pronostico.dado = replace(tiempo(), dias=(dia(2, 30.0, 99.0), dia(3, None, None, None, None), dia(4, 5.0, None)))
    r = preguntar(lote="Las 80")
    assert "Hoy, jueves 3/12:\n- Lluvia: sin datos\n- Ráfagas: hasta 40 km/h\n- Delta T: 5\n" in r
    assert f"Mañana, viernes 4/12:\n- Lluvia: sin datos\n{DATOS}\n\n" in r
    assert "2/12" not in r.replace("Las 80", "") and "30 mm" not in r


def test_un_lote_que_esta_en_dos_campos_se_elige(preguntar, decir, est):  # noqa: F811
    ubicar(est, otro_campo(est), ("-34", "-62"))
    otro_campo(est, "El Bajo")
    lista = preguntar(lote="Norte")
    numero = next(l[0] for l in lista.splitlines() if "La Loma" in l)
    assert "Mañana, viernes 4/12:\n- Lluvia: 12,4 mm" in decir(numero)[0].texto


def test_en_whatsapp_lleva_titulo_y_emoji(preguntar, est):  # noqa: F811
    ubicar(est)
    r = formatear(preguntar(lote="Las 80"))
    assert r.startswith("🌦️ *Pronóstico para Las 80:*\n\n*Hoy, jueves 3/12:*\n- Lluvia: ")        # cada día, pegado a sus datos
    assert "\n- Humedad: 60 %\n\n*Mañana, viernes 4/12:*\n- Lluvia: 12,4 mm" in r


def test_la_humedad_y_el_delta_t_salen_del_dia_entero(preguntar, est, pronostico):  # noqa: F811
    """El renglón va de la hora más baja a la más alta; si a una hora le falta el dato, no va."""
    ubicar(est)
    dias = (dia(3), dia(4))
    pronostico.dado = replace(tiempo({a_las(5): {"humedad": 95.0, "temperatura": 15.0}, a_las(15): {"humedad": 30.0}}), dias=dias)
    assert "- Delta T: de 0 a 10\n- Humedad: de 30 a 95 %\n\nMañana" in preguntar(lote="Las 80")
    pronostico.dado = replace(tiempo({a_las(5): {"humedad": None}}), dias=dias)
    hoy, manana = preguntar(lote="Las 80").split("\n\n")[1:3]
    assert hoy.endswith("- Ráfagas: hasta 40 km/h") and manana.endswith(DATOS)


def test_cerca_de_bolivia_hoy_tambien_lleva_humedad_y_delta_t(preguntar, est, pronostico):  # noqa: F811
    """Ahí el pronóstico arranca a la 1 de acá: falta una sola hora, que ya pasó."""
    ubicar(est)
    pronostico.dado = leer(respuesta(zona="America/La_Paz"))
    hoy = preguntar(lote="Las 80").split("\n\n")[1]
    assert hoy.startswith("Hoy, jueves 3/12:") and "\n- Delta T: " in hoy and "\n- Humedad: " in hoy
