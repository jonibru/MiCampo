"""Varios productos de una carga que solo cambian en la concentración: una sola pregunta y su respuesta («69 y 24»).
Decisión del 24/12/2026 sobre RB-26."""
import pytest
from micampo.bot.cargas import concentraciones as conc


def item(dicho, *nombres, **kw):
    """Un producto del borrador que espera que la persona elija entre `nombres`."""
    return {"producto_dicho": dicho, "ofrecer_nuevo": False, "opciones": [
        {"producto_id": None, "catalogo_id": f"id de {n}", "nombre": n, "unidad": "l", "cultivo_id": None,
         "precio_usd": "5"} for n in nombres], **kw}


def glifosato():
    return item("glifosato", "Glifosato 69%", "Glifosato 66%", "Glifosato 79%")


def cletodim():
    return item("cletodim", "Cletodim 24%", "Cletodim 48%", "Cletodim 36%")


def flumioxazin():
    return item("flumioxazin", "Flumioxazin 30%", "Flumioxazin 48%")


def elegir(items, texto):
    """El nombre elegido de cada producto (None si sigue sin elegir), o None si la respuesta no se tomó."""
    if not conc.responder(items, conc.juntos(items, 0), texto):
        assert all(i["opciones"] and "nombre" not in i for i in items)      # no se tocó ninguno
        return None
    return [i.get("nombre") for i in items]


# Cuándo se juntan ---------------------------------------------------------------------------------------------------

def test_la_pregunta_junta():
    assert conc.pregunta(conc.juntos([glifosato(), cletodim()], 0)) == (
        "¿Cuál es cada uno? Por ejemplo: «69 y 24»\n\n"
        "Glifosato: 69%, 66% o 79%\n"
        "Cletodim: 24%, 48% o 36%")


def test_la_pregunta_con_tres_productos():
    assert conc.pregunta(conc.juntos([glifosato(), cletodim(), flumioxazin()], 0)) == (
        "¿Cuál es cada uno? Por ejemplo: «69, 24 y 30»\n\n"
        "Glifosato: 69%, 66% o 79%\n"
        "Cletodim: 24%, 48% o 36%\n"
        "Flumioxazin: 30% o 48%")


@pytest.mark.parametrize("otro", [
    item("imazetapir", "Imazetapir 10,6%", "Imazetapir"),                                 # una sin porcentaje
    item("soja", "Soja DM 60i62", "Soja DM 67i70"),                                       # una semilla
    item("glifo", "Glifosato 66%", "Glifosato 69%", ofrecer_nuevo=True),                  # «Ninguno, crearlo nuevo»
    item("randap", "Glifosato 66%", "Glifosato 79%", ofrecer_nuevo=True, por_consonantes=True),
    item("glifosato", "Glifosato 66%", "Glifosato Premium 69%"),                          # dos nombres distintos
    item("glifosato", "Glifosato 66% líquido", "Glifosato 66% sólido"),                   # líquido o sólido
    item("glifosato", "Glifosato 66%", "Glifosato 66%"),                                  # el mismo porcentaje
    {"producto_dicho": "aceite", "nombre": "Aceite metilado", "producto_id": "x", "opciones": None},
], ids=["sin porcentaje", "semilla", "ofrece crearlo", "suena igual", "dos nombres", "líquido o sólido", "mismo porcentaje",
        "ya elegido"])
def test_con_uno_solo_que_sirva_queda_la_lista_numerada(otro):
    assert not conc.juntos([cletodim(), otro], 0)
    assert not conc.juntos([cletodim(), otro], 1)


def test_dos_veces_el_mismo_producto_no_se_juntan():
    """«Glifosato: 69% o 66%» dos veces no dice cuál es cuál."""
    assert not conc.juntos([glifosato(), glifosato()], 0)


def test_uno_que_no_sirve_no_impide_juntar_los_otros():
    items = [glifosato(), item("soja", "Soja DM 60i62", "Soja DM 67i70"), cletodim()]
    assert list(conc.juntos(items, 0)) == [0, 2]
    assert not conc.juntos(items, 1)                      # por la semilla se pregunta aparte


# La respuesta -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("texto", [
    "69 y 24", "69 y 24.", "69% y 24%", "69, 24", "69,24", "El 69 y el 24.", "69 por ciento y 24 por ciento",
    "el de 69 y el de 24", "Bueno, eh, 69 y 24", "Glifosato 69 y cletodim 24", "Glifosato 69%, Cletodim 24%.", "glifo 69 y cleto 24",
    "cletodim 24 y glifosato 69", "24 y 69", "el 69 de glifosato y el 24 de cletodim", "69 y cletodim 24",
    "69 para el glifosato y 24 para el cletodim", "glifosato: 69\ncletodim: 24"])
def test_se_eligen_los_dos(texto):
    assert elegir([glifosato(), cletodim()], texto) == ["Glifosato 69%", "Cletodim 24%"]


@pytest.mark.parametrize("texto, elegidos", [
    ("69", ["Glifosato 69%", None]), ("el 48", [None, "Cletodim 48%"]), ("cletodim 36", [None, "Cletodim 36%"]),
    ("Glifosato, 66 por ciento.", ["Glifosato 66%", None])])
def test_si_dice_uno_solo_se_toma_ese(texto, elegidos):
    assert elegir([glifosato(), cletodim()], texto) == elegidos


@pytest.mark.parametrize("texto", [
    "", "no sé", "1 y 2", "la primera", "69 y 25", "69, 66 y 24", "69 y 24 y 48",
    "glifosato 24 y cletodim 69",                         # los dio vuelta: no se adivina
    "glifosato y cletodim", "glifosato 69 y el cletodim no sé",
    "69 y 24, y agregale 2 litros de aceite", "69 y 24 en el lote Molino", "no, 69 y 24"])
def test_lo_que_no_se_entiende_seguro_no_se_toma(texto):
    """Pasa al modelo, que ve la pregunta y el mensaje enteros."""
    assert elegir([glifosato(), cletodim()], texto) is None


@pytest.mark.parametrize("texto, elegidos", [
    ("30 y 48", ["Flumioxazin 30%", "Cletodim 48%"]), ("48 y 48", ["Flumioxazin 48%", "Cletodim 48%"]),
    ("48 y 36", ["Flumioxazin 48%", "Cletodim 36%"]), ("36 y 48", ["Flumioxazin 48%", "Cletodim 36%"]),
    ("cletodim 48", [None, "Cletodim 48%"]), ("el 48 de cletodim", [None, "Cletodim 48%"]),
    ("cletodim 48 y flumioxazin 48", ["Flumioxazin 48%", "Cletodim 48%"]),
    ("48", None)])                                        # puede ser cualquiera de los dos
def test_un_porcentaje_que_tienen_los_dos(texto, elegidos):
    assert elegir([flumioxazin(), cletodim()], texto) == elegidos


@pytest.mark.parametrize("texto, elegidos", [
    ("48 y 66", ["Alfa 48%", "Beta 66%"]), ("66 y 48", ["Alfa 66%", "Beta 48%"]),
    ("beta 48 y alfa 66", ["Alfa 66%", "Beta 48%"]), ("48 el beta y 66 el alfa", ["Alfa 66%", "Beta 48%"]),
    ("48 alfa 66", None)])                                # ¿alfa es el 48 o el 66?
def test_sin_nombres_vale_el_orden_de_la_pregunta(texto, elegidos):
    assert elegir([item("alfa", "Alfa 48%", "Alfa 66%"), item("beta", "Beta 48%", "Beta 66%")], texto) == elegidos


@pytest.mark.parametrize("texto", ["3,6 y 69", "3.6 y 69", "abamectina 3,6 y glifosato 69"])
def test_con_decimales(texto):
    items = [item("abamectina", "Abamectina 1,8%", "Abamectina 3,6%"), glifosato()]
    assert elegir(items, texto) == ["Abamectina 3,6%", "Glifosato 69%"]


@pytest.mark.parametrize("texto", ["97 y 69", "2,4-D 97 y glifosato 69", "24D 97 y glifosato 69"])
def test_un_nombre_con_numeros(texto):
    items = [item("2,4-D", "2,4-D 89%", "2,4-D 97%"), glifosato()]
    assert elegir(items, texto) == ["2,4-D 97%", "Glifosato 69%"]


@pytest.mark.parametrize("texto, elegidos", [
    ("69, 24 y 30", ["Glifosato 69%", "Cletodim 24%", "Flumioxazin 30%"]),
    ("69 y 30", ["Glifosato 69%", None, "Flumioxazin 30%"]),
    ("69, 48 y 48", ["Glifosato 69%", "Cletodim 48%", "Flumioxazin 48%"]),
    ("69 y 48", None)])                                   # el 48 puede ser de dos
def test_con_tres_productos(texto, elegidos):
    assert elegir([glifosato(), cletodim(), flumioxazin()], texto) == elegidos


def test_lo_elegido_queda_como_si_se_hubiera_elegido_de_la_lista():
    items = [glifosato(), cletodim()]
    assert conc.responder(items, conc.juntos(items, 0), "69 y 24")
    assert items[0]["catalogo_id"] == "id de Glifosato 69%" and items[0]["unidad_producto"] == "l"
    assert items[0]["opciones"] is None and not conc.juntos(items, 0)
