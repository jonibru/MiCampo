"""La ventana para pulverizar: las reglas, en los bordes (RF-46, pedido del 29/12/2026)."""
from datetime import timedelta

import pytest
from clima import a_las, tiempo
from micampo.operaciones import ventana as v

AHORA = a_las(7.2)                                   # jueves 7:12


@pytest.mark.parametrize("temperatura, humedad, esperado", [
    # Tabla psicrométrica: bulbo húmedo de 22,0 a 30 °C y 50 %; 13,7 a 20 °C y 50 %; 24,2 a 35 °C y 40 %.
    (30, 50, 8.0), (20, 50, 6.3), (35, 40, 10.8), (25, 100, 0.0), (0, 100, 0.0)])
def test_delta_t(temperatura, humedad, esperado):
    assert v.delta_t(temperatura, humedad) == pytest.approx(esperado, abs=0.25)


def test_un_dia_bueno_va_de_dos_horas_despues_del_amanecer_a_dos_antes_del_atardecer():
    r = v.calcular(tiempo(), AHORA)
    assert (r.dia.desde, r.dia.hasta, r.dia.avisos) == (a_las(8), a_las(18), ())
    assert r.dia.cuando == "jueves 3/12 de 8 a 18 h"
    assert r.dia.resumen.endswith("viento de 10 km/h, ráfagas de hasta 15. Sin lluvia probable hasta 6 horas después.")


def test_de_noche_pide_mas_viento_y_siempre_avisa_la_inversion():
    r = v.calcular(tiempo(), AHORA)                   # con 10 km/h alcanza de día, no de noche
    assert (r.noche, r.motivo_noche) == (None, "hay muy poco viento")
    r = v.calcular(tiempo(viento=11.0), AHORA)
    assert (r.noche.desde, r.noche.hasta, r.noche.avisos) == (a_las(18), a_las(32), (v.INVERSION,))
    assert r.noche.cuando == "jueves 3/12 a las 18 h hasta el viernes 4/12 a las 8 h"


@pytest.mark.parametrize("viento, sirve, avisos", [
    (4.9, False, ()), (5.0, True, ()), (15.0, True, ()), (15.1, True, (v.ANTIDERIVA,)), (20.0, True, (v.ANTIDERIVA,)), (20.1, False, ())])
def test_limites_del_viento_de_dia(viento, sirve, avisos):
    r = v.calcular(tiempo(viento=viento), AHORA)
    assert (r.dia is not None) is sirve
    assert not sirve or r.dia.avisos == avisos


@pytest.mark.parametrize("delta, sirve, avisos", [
    (1.9, False, ()), (2.0, True, ()), (8.0, True, ()), (8.1, True, (v.DELTA_ALTO,)), (10.0, True, (v.DELTA_ALTO,)), (10.1, False, ())])
def test_limites_del_delta_t(monkeypatch, delta, sirve, avisos):
    monkeypatch.setattr(v, "delta_t", lambda *_: delta)
    r = v.calcular(tiempo(), AHORA)
    assert (r.dia is not None) is sirve
    assert not sirve or r.dia.avisos == avisos


def test_las_rafagas_fuertes_se_avisan_con_el_numero():
    assert v.calcular(tiempo(rafaga=25.0), AHORA).dia.avisos == ()
    assert v.calcular(tiempo(rafaga=25.6), AHORA).dia.avisos == ("Ráfagas de hasta 26 km/h.",)


@pytest.mark.parametrize("dato", [{"lluvia": 0.1}, {"prob_lluvia": 40.0}])
def test_sin_lluvia_en_la_hora_ni_en_las_seis_siguientes(dato):
    """La lluvia anotada a las 17 puede haber caído de 16 a 17: terminar a las 10 deja seis horas secas."""
    r = v.calcular(tiempo({a_las(17): dato, a_las(17, 4): dato}), AHORA)
    assert (r.dia.desde, r.dia.hasta) == (a_las(8), a_las(10))
    assert v.calcular(tiempo({a_las(17): {"lluvia": 0.0, "prob_lluvia": 39.0}}), AHORA).dia.hasta == a_las(18)


def test_si_llueve_siempre_dice_por_que():
    r = v.calcular(tiempo(lluvia=2.0), AHORA)
    assert (r.dia, r.noche) == (None, None)
    assert "lluvia" in r.motivo_dia


def test_una_buena_le_gana_a_una_mas_larga_con_cuidado():
    con_viento = {a_las(h): {"viento": 17.0} for h in range(11, 24)} | {a_las(h, 4): {"viento": 17.0} for h in range(24)}
    r = v.calcular(tiempo(con_viento), AHORA)
    assert (r.dia.desde, r.dia.hasta, r.dia.avisos) == (a_las(8), a_las(10), ())


def test_una_hora_suelta_no_alcanza():
    mal = {a_las(h, d): {"viento": 30.0} for d in (3, 4, 5) for h in range(24) if (d, h) not in ((3, 10), (3, 11))}
    r = v.calcular(tiempo(mal), AHORA)
    assert (r.dia, r.motivo_dia) == (None, "no hay 2 horas seguidas que sirvan")


@pytest.mark.parametrize("dato", ["temperatura", "humedad", "viento", "rafaga", "lluvia", "prob_lluvia"])
def test_sin_un_dato_no_se_adivina(dato):
    r = v.calcular(tiempo(**{dato: None}), AHORA)
    assert (r.dia, r.motivo_dia) == (None, "faltan datos del pronóstico")


def test_solo_mira_las_proximas_24_horas_y_nunca_lo_que_paso():
    hoy_malo = {a_las(h): {"viento": 30.0} for h in range(24)}
    assert v.calcular(tiempo(hoy_malo), a_las(9)).dia is None                # de mañana entra una sola hora
    assert v.calcular(tiempo(hoy_malo), a_las(10)).dia.desde == a_las(8, 4)
    r = v.calcular(tiempo(), a_las(14.5))
    assert (r.dia.desde, r.dia.hasta) == (a_las(8, 4), a_las(15, 4))         # hoy quedan 3 horas; mañana, 7
    assert v.calcular(tiempo(), a_las(14.5)) == v.calcular(tiempo(), a_las(14.5) + timedelta(minutes=20))


def test_la_lluvia_y_la_rafaga_de_la_hora_en_que_arranca_tambien_cuentan():
    """No se sabe si lo anotado a las 8 pasó antes o después de las 8."""
    assert v.calcular(tiempo({a_las(8): {"lluvia": 1.0}}), AHORA).dia.desde == a_las(9)
    assert v.calcular(tiempo({a_las(8): {"rafaga": 30.0}}), AHORA).dia.desde == a_las(9)


@pytest.mark.parametrize("deltas, estado", [
    ((2.0, 5.0, 8.0), "bueno"), ((5.0, 8.1, 5.0), "cuidado"), ((9.0, 10.0, 9.0), "cuidado"), ((5.0, 10.1, 5.0), "alto"), ((9.0, 1.9, 5.0), "bajo"),
    ((1.0, 11.0, 5.0), "alto")])
def test_en_varias_horas_manda_el_peor_delta_t_con_los_limites_de_la_ventana(monkeypatch, deltas, estado):
    monkeypatch.setattr(v, "delta_t", lambda temperatura, _humedad: temperatura)
    horas = [tiempo(temperatura=d).momentos[0] for d in deltas]
    assert v.delta_t_de(horas) == (min(deltas), max(deltas), estado)


@pytest.mark.parametrize("dato", ["temperatura", "humedad"])
def test_sin_una_hora_no_hay_delta_t(dato):
    horas = tiempo({a_las(1): {dato: None}}).momentos
    assert v.delta_t_de(horas[:3]) == v.delta_t_de(()) == (None, None, None)
    assert v.delta_t_de(horas[2:5])[2] == "bueno"
