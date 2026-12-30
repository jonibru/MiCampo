"""La ventana para pulverizar: las reglas, en los bordes (RF-46, pedido del 29/12/2026)."""
from dataclasses import replace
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


def tramos(t, ahora=AHORA):
    """{día del mes: [(desde, hasta)]}"""
    return {d.fecha.day: [(x.desde, x.hasta) for x in d.tramos] for d in v.calcular(t, ahora)}


def de_dia(t, ahora=AHORA):
    """El primero de día de hoy, o None."""
    return next((x for d in v.calcular(t, ahora) if d.fecha.day == 3 for x in d.tramos if not x.de_noche), None)


def cambiar(horas, dias=(3, 4, 5), **datos):
    return {a_las(h, d): datos for d in dias for h in horas}


def test_de_un_dia_todo_bueno_salen_las_primeras_seis_horas_y_no_dos_tramos_pegados():
    """El sol va de 6 a 20: de día es de 8 a 18. Nunca «de 8 a 12 y de 13 a 17»."""
    assert tramos(tiempo()) == {3: [(a_las(8), a_las(14))], 4: [(a_las(8, 4), a_las(14, 4))]}
    d, _ = v.calcular(tiempo(), AHORA)
    assert (d.nombre, d.motivo, d.tramos[0].horario, d.tramos[0].avisos) == ("jueves 3/12", None, "de 8 a 14 h", ())
    assert d.tramos[0].resumen == "Delta T de 5, viento de 10 km/h, ráfagas de hasta 15."


def test_dos_tramos_en_el_dia_si_el_mediodia_no_sirve():
    """El ejemplo del pedido: de 8 a 12 y de 15 a la tardecita."""
    malo = cambiar((13, 14), viento=30.0)
    assert tramos(tiempo(malo))[3] == [(a_las(8), a_las(12)), (a_las(15), a_las(18))]
    d = v.calcular(tiempo(malo | cambiar(range(20, 24), viento=9.0), viento=12.0), AHORA)[0]
    assert [t.horario for t in d.tramos] == ["de 8 a 12 h", "de 15 a 19 h"]
    assert d.tramos[1].avisos == (v.INVERSION_DESDE.format(hora=18),) and not d.tramos[1].de_noche


def test_con_menos_de_tres_horas_en_el_medio_va_solo_el_mas_largo():
    assert tramos(tiempo(cambiar((12,), viento=30.0)))[3] == [(a_las(13), a_las(18))]        # de 8 a 11 y de 13 a 18
    assert tramos(tiempo(cambiar((13,), viento=30.0)))[3] == [(a_las(8), a_las(12))]         # de 8 a 12 y de 14 a 18: el primero


def test_un_mediodia_con_cuidado_tambien_separa():
    r = v.calcular(tiempo(cambiar((13, 14), viento=17.0)), AHORA)[0]
    assert [(t.horario, t.avisos) for t in r.tramos] == [("de 8 a 12 h", ()), ("de 15 a 18 h", ())]


def test_de_noche_pide_mas_viento_y_siempre_avisa_la_inversion():
    assert not any(t.de_noche for d in v.calcular(tiempo(), AHORA) for t in d.tramos)           # con 10 km/h alcanza solo de día
    hoy, manana = v.calcular(tiempo(viento=11.0), AHORA)
    for d in (hoy, manana):
        assert [(t.horario, t.de_noche, t.avisos) for t in d.tramos] == [
            ("de 8 a 14 h", False, ()), ("de 18 a 24 h", True, (v.INVERSION,))]


def test_el_de_noche_tambien_va_a_tres_horas_del_de_dia():
    [hoy, *_] = v.calcular(tiempo(viento=11.0), a_las(10))
    assert [t.horario for t in hoy.tramos] == ["de 10 a 16 h", "de 19 a 1 h del viernes 4/12"]


@pytest.mark.parametrize("cada", range(0, 24))
def test_los_tramos_siempre_duran_de_2_a_6_horas_y_estan_separados(cada):
    """A cualquier hora, con viento distinto en cada una."""
    for semilla in range(12):
        t = tiempo({a_las(n): {"viento": 4.0 + (n * 7 + semilla * n * n) % 19} for n in range(96)})
        ahora = a_las(cada + 0.4)
        todos = [x for d in v.calcular(t, ahora) for x in d.tramos]
        assert all(timedelta(hours=2) <= x.hasta - x.desde <= timedelta(hours=6) for x in todos)
        assert all(b.desde - a.hasta >= timedelta(hours=3) for a, b in zip(todos, todos[1:]))
        noches = [x.desde.date() for x in todos if x.de_noche]
        assert len(noches) == len(set(noches))
        assert all(ahora <= x.desde and x.hasta <= ahora + timedelta(hours=48) for x in todos)


@pytest.mark.parametrize("viento, sirve, avisos", [
    (4.9, False, ()), (5.0, True, ()), (15.0, True, ()), (15.1, True, (v.ANTIDERIVA,)), (20.0, True, (v.ANTIDERIVA,)), (20.1, False, ())])
def test_limites_del_viento_de_dia(viento, sirve, avisos):
    r = de_dia(tiempo(viento=viento))
    assert (r is not None) is sirve
    assert not sirve or r.avisos == avisos


@pytest.mark.parametrize("delta, sirve, avisos", [
    (1.9, False, ()), (2.0, True, ()), (8.0, True, ()), (8.1, True, (v.DELTA_ALTO,)), (10.0, True, (v.DELTA_ALTO,)), (10.1, False, ())])
def test_limites_del_delta_t(monkeypatch, delta, sirve, avisos):
    monkeypatch.setattr(v, "delta_t", lambda *_: delta)
    r = de_dia(tiempo())
    assert (r is not None) is sirve
    assert not sirve or r.avisos == avisos


def test_las_rafagas_fuertes_se_avisan():
    assert de_dia(tiempo(rafaga=25.0)).avisos == ()
    r = de_dia(tiempo(rafaga=25.6))
    assert r.avisos == (v.RAFAGAS,) and r.resumen.endswith("ráfagas de hasta 26.")


@pytest.mark.parametrize("dato", [{"lluvia": 0.1}, {"prob_lluvia": 40.0}])
def test_sin_lluvia_en_la_hora_ni_en_las_seis_siguientes(dato):
    """La lluvia anotada a las 17 puede haber caído de 16 a 17: terminar a las 10 deja seis horas secas."""
    assert tramos(tiempo({a_las(17): dato}))[3] == [(a_las(8), a_las(10))]
    assert tramos(tiempo({a_las(17): {"lluvia": 0.0, "prob_lluvia": 39.0}}))[3] == [(a_las(8), a_las(14))]


def test_si_un_dia_no_hay_dice_por_que_y_sigue_con_el_otro():
    hoy, manana = v.calcular(tiempo({a_las(h): {"viento": 30.0} for h in range(24)}), AHORA)
    assert (hoy.tramos, hoy.motivo) == ((), "el viento pasa los 20 km/h")
    assert manana.tramos[0].desde == a_las(8, 4) and manana.motivo is None
    assert ["lluvia" in d.motivo for d in v.calcular(tiempo(lluvia=2.0), AHORA)] == [True, True]


def test_una_buena_le_gana_a_una_mas_larga_con_cuidado():
    r = v.calcular(tiempo(cambiar(range(11, 24), viento=17.0)), AHORA)[0].tramos[0]
    assert (r.desde, r.hasta, r.avisos) == (a_las(8), a_las(10), ())


def test_una_hora_suelta_no_alcanza():
    mal = {a_las(h, d): {"viento": 30.0} for d in (3, 4, 5) for h in range(24) if (d, h) not in ((3, 10), (3, 11))}
    d = v.calcular(tiempo(mal), AHORA)[0]
    assert (d.tramos, d.motivo) == ((), "no hay 2 horas seguidas que sirvan")


@pytest.mark.parametrize("dato", ["temperatura", "humedad", "viento", "rafaga", "lluvia", "prob_lluvia"])
def test_sin_un_dato_no_se_adivina(dato):
    d = v.calcular(tiempo(**{dato: None}), AHORA)[0]
    assert (d.tramos, d.motivo) == ((), "faltan datos del pronóstico")


def test_mira_las_proximas_48_horas_y_nunca_lo_que_paso():
    assert tramos(tiempo(), a_las(14.5)) == {3: [(a_las(15), a_las(18))], 4: [(a_las(8, 4), a_las(14, 4))], 5: [(a_las(8, 5), a_las(14, 5))]}
    assert tramos(tiempo(), a_las(10))[5] == [(a_las(8, 5), a_las(10, 5))]             # del tercer día, solo lo que entra
    assert 5 not in tramos(tiempo(), a_las(9))                                       # una hora sola: ni se nombra
    assert tramos(tiempo(), a_las(14.5)) == tramos(tiempo(), a_las(14.5) + timedelta(minutes=20))


def test_el_plazo_corre_desde_ahora_y_no_desde_la_hora_en_punto():
    """A las 10:12, del sábado entra hasta las 10: a las 11 ya pasaron más de 48 horas."""
    assert tramos(tiempo(), a_las(10.2))[5] == [(a_las(8, 5), a_las(10, 5))]
    assert 5 not in tramos(tiempo(), a_las(9.99))


def test_de_noche_va_uno_solo_por_dia():
    """Desde la medianoche recomendaba, el mismo jueves, de 0 a 5 y de 18 a 24."""
    dias = v.calcular(tiempo(viento=12.0), a_las(0))
    assert [[t.horario for t in d.tramos if t.de_noche] for d in dias] == [["de 18 a 24 h"], ["de 18 a 24 h"]]


def test_una_hora_de_viento_flojo_no_parte_la_noche_en_dos():
    """Recomendaba de 18 a 21 y de 23 a 5, casi lo mismo dos veces. Queda el más largo."""
    dias = v.calcular(tiempo({a_las(22): {"viento": 9.0}}, viento=12.0), AHORA)
    assert [t.horario for t in dias[0].tramos] == ["de 8 a 14 h", "de 23 a 5 h del viernes 4/12"]
    # Tampoco si vuelve a servir después de la medianoche: daba de 18 a 21, de 1 a 5 y de 18 a 24.
    dias = v.calcular(tiempo({a_las(h): {"viento": 9.0} for h in (22, 23, 24)}, viento=12.0), AHORA)
    assert [[t.horario for t in d.tramos if t.de_noche] for d in dias] == [["de 18 a 21 h"], ["de 18 a 24 h"]]


def test_si_el_pronostico_no_llega_a_las_48_horas_dice_hasta_cuando():
    t = tiempo()
    tres = replace(t, momentos=t.momentos[:72])
    assert v.alcance(tres, a_las(22)) == "Por ahora el pronóstico alcanza para mirar hasta las 17 h del sábado 5/12."
    assert v.alcance(tres, a_las(17.5)) is None and v.alcance(tres, a_las(18)) is not None and v.alcance(t, a_las(22)) is None


def test_el_tramo_dice_desde_cuando_hay_poco_sol():
    [hoy, *_] = v.calcular(tiempo(cambiar((13, 14), viento=30.0), viento=12.0), AHORA)
    assert [(t.horario, t.poco_sol_desde) for t in hoy.tramos] == [("de 8 a 12 h", None), ("de 15 a 21 h", a_las(18))]


def test_donde_se_termina_el_pronostico_se_corta_sin_decir_que_faltan_datos():
    """Son tres días y hay que ver las 6 horas de después: a las 22, del tercer día se llega a las 17."""
    t = tiempo(viento=11.0)
    tres = replace(t, momentos=t.momentos[:72])
    dias = v.calcular(tres, a_las(22))
    assert [[x.horario for x in d.tramos] for d in dias] == [
        ["de 22 a 4 h del viernes 4/12"], ["de 8 a 14 h", "de 18 a 24 h"], ["de 8 a 14 h"]]
    assert [d.motivo for d in dias] == [None] * 3


def test_la_lluvia_y_la_rafaga_de_la_hora_en_que_arranca_tambien_cuentan():
    """No se sabe si lo anotado a las 8 pasó antes o después de las 8."""
    assert de_dia(tiempo({a_las(8): {"lluvia": 1.0}})).desde == a_las(9)
    assert de_dia(tiempo({a_las(8): {"rafaga": 30.0}})).desde == a_las(9)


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
