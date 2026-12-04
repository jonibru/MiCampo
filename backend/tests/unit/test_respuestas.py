"""Respuestas a una confirmación, reconocidas con reglas fijas, sin el modelo (RB-07)."""
import pytest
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
