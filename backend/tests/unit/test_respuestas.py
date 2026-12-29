"""Respuestas a una confirmación, reconocidas con reglas fijas, sin el modelo (RB-07)."""
import pytest
from micampo.bot import textos
from micampo.bot.textos import interpretar_respuesta


@pytest.mark.parametrize("texto, esperada", [
    ("Sí", "si"), ("si", "si"), ("SI!", "si"), ("dale", "si"), ("Ok", "si"), ("sí, cargala", "si"),
    ("Cancelar", "cancelar"), ("cancelá", "cancelar"), ("no la cargues", "cancelar"),
    ("Corregir", "corregir"), ("está mal", "corregir"),
    ("no", "no"), ("No.", "no"),
    ("no, fueron 25", None), ("llovieron 20", None), ("", None), (None, None),
])
def test_interpretar_respuesta(texto, esperada):
    assert interpretar_respuesta(texto) == esperada


# Respuestas con dudas (informe del 28/12/2026) --------------------------------------------------------------------------

@pytest.mark.parametrize("texto", [
    "mm no sé, revisar, 1", "Mm no se, revisar", "no sé cuál, poné la 2", "no lo sé, 1", "creo que 200", "la primera, creo",
    "me parece que la 2", "capaz que el 48", "no estoy muy seguro, 2", "puede ser la 1", "ni idea, poné 1", "tal vez cebada",
    "quizás 2", "supongo que sí, 1", "1, después lo chequeo"])
def test_reconoce_una_duda(texto):
    assert textos.duda(texto)


@pytest.mark.parametrize("texto", [
    "1", "la primera", "cebada", "no se usó nada", "no se hizo ayer", "no puede ser, fueron 30", "sí, seguro",
    "me parece bien", "ninguno, crearlo nuevo", "lo creo como nuevo", "fue en La Revisada", "sin duda la 1", "", None])
def test_no_toma_por_duda_lo_que_no_lo_es(texto):
    assert not textos.duda(texto)
