"""Resolución de fechas dichas (RB-25)."""
from datetime import date, datetime, timezone

import pytest
from micampo.fechas import es_relativa, fecha_local, formatear_fecha, nota_fecha, resolver_fecha

# Jueves 3 de diciembre de 2026.
REF = date(2026, 12, 3)


@pytest.mark.parametrize("dicho, esperada", [
    (None, REF),                       # sin fecha dicha: el día del mensaje (decisión del 3/12/2026)
    ("", REF),
    ("hoy", REF),
    ("Hoy a la mañana", REF),
    ("ayer", date(2026, 12, 2)),
    ("anoche", date(2026, 12, 2)),
    ("anteayer", date(2026, 12, 1)),
    ("antes de ayer", date(2026, 12, 1)),
    ("el miércoles", date(2026, 12, 2)),
    ("el martes", date(2026, 12, 1)),
    ("el lunes", date(2026, 11, 30)),
    ("el domingo", date(2026, 11, 29)),
    ("el jueves", date(2026, 11, 26)),      # el mismo día de la semana es el de la semana pasada
    ("el jueves pasado", date(2026, 11, 26)),
    ("el 3", REF),
    ("el 1", date(2026, 12, 1)),
    ("el 15", date(2026, 11, 15)),          # el 15 todavía no llegó este mes: es el de noviembre
    ("el día 2", date(2026, 12, 2)),
    ("miércoles 2", date(2026, 12, 2)),
    ("2/12", date(2026, 12, 2)),
    ("28-11", date(2026, 11, 28)),
    ("2/12/26", date(2026, 12, 2)),
    ("2/12/2026", date(2026, 12, 2)),
    ("20/12", date(2025, 12, 20)),          # día y mes futuros este año: el del año pasado
    ("1 de diciembre", date(2026, 12, 1)),
    ("miércoles 2 de diciembre", date(2026, 12, 2)),
    ("30 de noviembre de 2026", date(2026, 11, 30)),
    ("el día de ayer", date(2026, 12, 2)),               # conversaciones del 20 y 21/12/2026
    ("en el día de ayer", date(2026, 12, 2)),
    ("el día de hoy", REF),
    ("el día martes", date(2026, 12, 1)),
    ("ayer, ayer", date(2026, 12, 2)),
    ("20 del 11 del 2026", date(2026, 11, 20)),
    ("20 del 11", date(2026, 11, 20)),
    ("el 2 del 12 de 2026", date(2026, 12, 2)),
    ("El día 19 de noviembre", date(2026, 11, 19)),      # logs del 24/12/2026
    ("el día 19 del 11", date(2026, 11, 19)),
    ("día 19/11", date(2026, 11, 19)),
    ("el día martes 1 de diciembre", date(2026, 12, 1)),
    ("el día 2", date(2026, 12, 2)),
])
def test_resuelve_lo_que_dice_la_persona(dicho, esperada):
    assert resolver_fecha(dicho, REF) == esperada


@pytest.mark.parametrize("dicho", ["la semana que viene", "31/2", "el 32", "cuando llovió fuerte", "45/13"])
def test_lo_que_no_se_entiende_devuelve_nada_para_preguntar(dicho):
    assert resolver_fecha(dicho, REF) is None


def test_un_dia_que_no_existe_en_el_mes_anterior_no_se_adivina():
    # El 31 de diciembre no pasó y noviembre no tiene 31: se pregunta, no se salta a octubre.
    assert resolver_fecha("el 31", date(2026, 12, 3)) is None
    assert resolver_fecha("el 31", date(2026, 12, 31)) == date(2026, 12, 31)


def test_ayer_a_principio_de_mes_y_de_anio():
    assert resolver_fecha("ayer", date(2027, 1, 1)) == date(2026, 12, 31)
    assert resolver_fecha("el 30", date(2027, 1, 2)) == date(2026, 12, 30)


def test_el_dia_del_mensaje_es_el_de_argentina():
    # 02:30 UTC del 4/12 son las 23:30 del 3/12 en Argentina.
    assert fecha_local(datetime(2026, 12, 4, 2, 30, tzinfo=timezone.utc)) == date(2026, 12, 3)
    with pytest.raises(ValueError):
        fecha_local(datetime(2026, 12, 4, 2, 30))


def test_formato_de_la_confirmacion():
    assert formatear_fecha(REF) == "jueves 3/12/2026"


# Fechas relativas y aproximadas (pedido del 17/12/2026: «hace 4 días» no se entendía) -------------------------------

@pytest.mark.parametrize("dicho, esperada", [
    ("hace 4 días", date(2026, 11, 29)),
    ("Hace 4 dias", date(2026, 11, 29)),
    ("4 días atrás", date(2026, 11, 29)),
    ("hace una semana", date(2026, 11, 26)),
    ("hace más o menos 2 semanas", date(2026, 11, 19)),
    ("hace un par de semanas", date(2026, 11, 19)),
    ("hace una semana y media", date(2026, 11, 23)),
    ("hace un mes", date(2026, 11, 3)),
    ("hace más o menos un mes y medio", date(2026, 10, 19)),
    ("hace como 3 meses", date(2026, 9, 3)),
    ("hace quince días", date(2026, 11, 18)),
    ("más o menos el 15 de septiembre", date(2026, 9, 15)),
    ("jueves 3/12/2026", REF),                  # como lo escribe el bot en la confirmación
])
def test_fechas_relativas(dicho, esperada):
    assert resolver_fecha(dicho, REF) == esperada


@pytest.mark.parametrize("dicho", ["hace unos días", "hace un tiempo", "esta semana", "hace medio día"])
def test_lo_relativo_sin_numero_se_pregunta(dicho):
    assert resolver_fecha(dicho, REF) is None


def test_un_mes_atras_desde_un_dia_que_no_existe_va_al_ultimo_del_mes():
    assert resolver_fecha("hace un mes", date(2027, 3, 31)) == date(2027, 2, 28)


def test_la_confirmacion_aclara_una_fecha_calculada():
    assert es_relativa("hace 4 días") and es_relativa("más o menos el 15") and not es_relativa("ayer")
    assert nota_fecha({"fecha": "2026-11-29", "fecha_dicha": "hace  4 días"}) == [
        "La fecha la calculé de «hace 4 días»: si no es esa, decime qué día fue."]
    assert nota_fecha({"fecha": "2026-12-02", "fecha_dicha": "ayer"}) == []
    assert nota_fecha({"fecha": None, "fecha_dicha": "hace unos días"}) == []
