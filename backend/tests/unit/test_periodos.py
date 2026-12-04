"""Períodos de las consultas, resueltos con reglas fijas (RB-17)."""
from datetime import date

import pytest
from micampo.bot.consultas import resolver_periodo

REF = date(2026, 12, 3)   # jueves


def e(periodo, **kw):
    return {"consulta": "lluvia", "periodo": periodo, "mes": None, "anio": None, "dias": None, **kw}


@pytest.mark.parametrize("eleccion, desde, hasta, nombre", [
    (e("hoy"), REF, REF, "hoy"),
    (e("ayer"), date(2026, 12, 2), date(2026, 12, 2), "ayer"),
    (e("esta_semana"), date(2026, 11, 30), REF, "esta semana"),
    (e("semana_pasada"), date(2026, 11, 23), date(2026, 11, 29), "la semana pasada"),
    (e("ultimos_dias", dias=10), date(2026, 11, 24), REF, "los últimos 10 días"),
    (e("este_mes"), date(2026, 12, 1), REF, "este mes"),             # nunca pasa del día del mensaje
    (e("mes_pasado"), date(2026, 11, 1), date(2026, 11, 30), "en noviembre"),
    (e("mes", mes=10), date(2026, 10, 1), date(2026, 10, 31), "en octubre de 2026"),
    (e("mes", mes=12), date(2026, 12, 1), REF, "en diciembre de 2026"),
    (e("mes", mes=2), date(2026, 2, 1), date(2026, 2, 28), "en febrero de 2026"),
    (e("este_anio"), date(2026, 1, 1), REF, "en lo que va de 2026"),
    (e("anio", anio=2025), date(2025, 1, 1), date(2025, 12, 31), "en 2025"),
])
def test_resuelve_el_periodo(eleccion, desde, hasta, nombre):
    p = resolver_periodo(eleccion, REF)
    assert (p.desde, p.hasta, p.nombre) == (desde, hasta, nombre)


def test_el_mes_pasado_en_enero_es_diciembre_del_anio_anterior():
    p = resolver_periodo(e("mes_pasado"), date(2027, 1, 10))
    assert (p.desde, p.hasta) == (date(2026, 12, 1), date(2026, 12, 31))


def test_un_mes_sin_anio_que_todavia_no_llego_es_el_del_anio_pasado():
    p = resolver_periodo(e("mes", mes=3), date(2027, 1, 10))
    assert (p.desde, p.hasta) == (date(2026, 3, 1), date(2026, 3, 31))


@pytest.mark.parametrize("eleccion", [
    e("mes", mes=13), e("mes"), e("mes", mes=1, anio=2027), e("anio", anio=2030), e("anio"),
    e("ultimos_dias"), e("ultimos_dias", dias=0), e("ultimos_dias", dias=1000), e(None), e("inventado"),
])
def test_lo_que_no_tiene_sentido_no_se_adivina(eleccion):
    assert resolver_periodo(eleccion, REF) is None
