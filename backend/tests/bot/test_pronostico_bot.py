"""«¿Va a llover mañana?», sola o con «quiero fumigar» (RF-35, RF-46, RB-17; pedido del 30/12/2026)."""
from dataclasses import replace
from datetime import date

import pytest
from clima import tiempo
from micampo.bot import consulta_pronostico, consulta_ventana
from micampo.bot.formato import formatear
from micampo.pronostico import Dia, leer
from test_ventana_bot import decir, est, otro_campo, pronostico, ubicar, worker, zona  # noqa: F401
from weatherapi import respuesta

LLUEVE, LLUEVE_FUMIGAR = "va a llover mañana", "quiero fumigar, va a llover mañana"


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
            "Pronóstico para Las 80:\n"
            "- Hoy, jueves 3/12: no se espera lluvia (10 % de probabilidad). Viento de hasta 25 km/h, de 18 a 31 °C.\n"
            "- Mañana, viernes 4/12: 12,4 mm de lluvia, 80 % de probabilidad. Viento de hasta 25 km/h, de 18 a 31 °C.\n"
            "- Pasado mañana, sábado 5/12: puede llover muy poco, 55 % de probabilidad. Viento de hasta 25 km/h, de 18 a 31 °C.",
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
    assert "- Hoy, jueves 3/12: 90 % de probabilidad de lluvia, sin dato de cuántos mm." in r
    assert "- Mañana, viernes 4/12: 25 mm de lluvia, 90 % de probabilidad." in r


def test_cerca_de_bolivia_nunca_dice_que_no_llueve_de_menos(preguntar, est, pronostico):  # noqa: F811
    ubicar(est)
    datos = respuesta(zona="America/La_Paz", chance_of_rain=25)                  # 80 % en el día
    pronostico.dado = leer(datos)
    r = preguntar(lote="Las 80")
    assert "no se espera lluvia" not in r and "viernes 4/12: puede llover muy poco, 80 % de probabilidad." in r
    datos = respuesta(zona="America/La_Paz")
    jueves = datos["forecast"]["forecastday"][0]
    jueves["hour"], jueves["day"]["daily_chance_of_rain"] = jueves["hour"][9:], 0
    pronostico.dado = leer(datos)
    assert "- Hoy, jueves 3/12: sin datos de lluvia." in preguntar(lote="Las 80")


def test_si_quiere_fumigar_va_tambien_la_ventana(preguntar, est):  # noqa: F811
    ubicar(est)
    r = preguntar(LLUEVE_FUMIGAR, lote="Las 80")
    assert r.startswith("Pronóstico para Las 80") and "12,4 mm" in r
    assert r.index("12,4 mm") < r.index("Para pulverizar en Las 80") < r.index("Jueves 3/12:\n- De 10 a 16 h.")
    assert "medí el viento" not in r and r.count(consulta_ventana.PIE) == 1
    assert "Para pulverizar" not in preguntar(lote="Las 80")


@pytest.mark.parametrize("texto", [LLUEVE, LLUEVE_FUMIGAR])
def test_un_campo_sin_ubicacion_propia_usa_la_de_su_zona(preguntar, est, pronostico, texto):  # noqa: F811
    zona(est, "Rivas", est["campo"], punto=("-33.1", "-61.5"))
    r = preguntar(texto, lote="Las 80")
    assert "Mañana, viernes 4/12: 12,4 mm" in r and "Sin ubicación" not in r and r.endswith(consulta_ventana.PIE)
    assert ("Jueves 3/12:\n- De 10 a 16 h." in r) == (texto == LLUEVE_FUMIGAR)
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
    assert "- Hoy, jueves 3/12: sin datos de lluvia.\n" in r and "- Mañana, viernes 4/12: sin datos de lluvia. Viento" in r
    assert "2/12" not in r.replace("Las 80", "") and "30 mm" not in r


def test_un_lote_que_esta_en_dos_campos_se_elige(preguntar, decir, est):  # noqa: F811
    ubicar(est, otro_campo(est), ("-34", "-62"))
    otro_campo(est, "El Bajo")
    lista = preguntar(lote="Norte")
    numero = next(l[0] for l in lista.splitlines() if "La Loma" in l)
    assert "Mañana, viernes 4/12: 12,4 mm" in decir(numero)[0].texto


def test_en_whatsapp_lleva_titulo_y_emoji(preguntar, est):  # noqa: F811
    ubicar(est)
    assert formatear(preguntar(lote="Las 80")).startswith("🌦️ *Pronóstico para Las 80:*\n")
