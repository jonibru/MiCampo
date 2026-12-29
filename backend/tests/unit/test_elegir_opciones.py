"""Respuestas a una lista numerada del bot (RB-26, RB-28): el número dicho en palabras, como sale de un audio, o el
nombre de la opción. Y el lote dicho con artículo («el lote del molino»)."""
from types import SimpleNamespace

import pytest
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import elegido, elegido_por_nombre
from micampo.bot.cargas.labor import Labor

GLIFOSATOS = ["Glifosato 66%", "Glifosato 69%", "Glifosato 79%", "Glufosinato"]


@pytest.mark.parametrize("texto, k", [
    ("1", 0), ("Uno.", 0), ("uno", 0), ("la uno", 0), ("el primero", 0), ("la primera", 0), ("dos", 1),
    ("El número 2.", 1), ("opción tres", 2), ("cuatro", 3), ("la 4", 3), ("1.", 0)])
def test_numero_en_cifras_o_en_palabras(texto, k):
    assert elegido(texto, 4) == k


@pytest.mark.parametrize("texto", ["cinco", "0", "glifosato", "uno o dos", "una dosis de dos litros"])
def test_lo_que_no_es_una_opcion(texto):
    assert elegido(texto, 4) is None


@pytest.mark.parametrize("texto, k", [
    ("Glifosato 66%", 0), ("Glifosato 66.", 0), ("Glifosato, 66 por ciento.", 0), ("el 66", 0), ("69", 1),
    ("El Glifosato 66%, pero cambiar el precio. Yo lo compré a, eh, 4 dólares el litro.", 0),
    ("glufosinato", 3), ("el de 79", 2)])
def test_por_el_nombre_de_la_opcion(texto, k):
    assert elegido_por_nombre(texto, GLIFOSATOS) == k


@pytest.mark.parametrize("texto", ["glifosato", "Glifosato 66 o 69", "atrazina", "el de siempre"])
def test_un_nombre_que_no_elige_una_sola(texto):
    assert elegido_por_nombre(texto, GLIFOSATOS) is None


def _item():
    opciones = [{"producto_id": f"p{k}", "catalogo_id": None, "nombre": n, "unidad": "l", "cultivo_id": None,
                 "precio_usd": "5"} for k, n in enumerate(GLIFOSATOS)]
    return {"producto_dicho": "glifo", "opciones": opciones, "ofrecer_nuevo": True, "nuevo": None,
            "producto_id": None, "catalogo_id": None, "nombre": None}


@pytest.mark.parametrize("texto, nombre", [("Uno.", "Glifosato 66%"), ("Glifosato 66%", "Glifosato 66%"),
                                           ("el 69", "Glifosato 69%")])
def test_responder_a_la_lista_de_productos(texto, nombre):
    item = _item()
    assert prod_bot.responder(item, None, texto, lambda i: None)
    assert item["nombre"] == nombre and item["opciones"] is None


def test_ninguno_en_palabras_crea_el_nuevo():
    item = _item()
    assert prod_bot.responder(item, None, "ninguno, crealo nuevo", lambda i: {"nombre": "Glifo"})
    assert item["nuevo"] == {"nombre": "Glifo"} and item["opciones"] is None


def test_el_lote_dicho_con_articulo():
    lotes = [(SimpleNamespace(nombre=n), "Campo Casa") for n in ("Lote frente", "Lote molino", "Lote 1")]
    for dicho in ("del molino", "el lote del molino", "molino", "lote de el molino"):
        assert [l.nombre for l in Labor._buscar_lote(lotes, dicho, None)] == ["Lote molino"], dicho


@pytest.mark.parametrize("dicho,nombre", [("lote norte", "Norte"), ("el lote norte", "Norte"), ("lote nuevo", "Nuevo"), ("lote n 3", "Lote 3"),
                                          ("lote nro 3", "Lote 3"), ("lote n3", "Lote 3"), ("lote numero 3", "Lote 3"), ("norte", "Norte")])
def test_lote_norte_no_es_lote_numero(dicho, nombre):
    """La «n» de norte se leía como la de «lote n° 3» y el lote no aparecía (29/12/2026)."""
    lotes = [(SimpleNamespace(nombre=n), "Belgrano") for n in ("Norte", "Nuevo", "Lote 3")]
    assert [l.nombre for l in Labor._buscar_lote(lotes, dicho, "Belgrano")] == [nombre]
