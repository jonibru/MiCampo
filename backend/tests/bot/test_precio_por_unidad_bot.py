"""La cantidad y el precio de una compra, cada uno en su unidad: «5000 kilos a 30 la tonelada» son US$ 150, no
US$ 150.000 (RF-04, RN-01, RB-08). Ante la duda se pregunta: nunca se adivina una unidad."""
from decimal import Decimal

import pytest
from bot.test_compra_bot import como, conversar, extraccion, item
from db.helpers import crear_establecimiento
from micampo.bot.cargas.variedades import _mismo_precio
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture
def est(admin, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Bot precio por unidad")
    datos["tel_dueno"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                       (datos["dueno"],)).fetchone()[0]
    return datos


@pytest.fixture
def decir(worker, canal, enviar, modelo, est):
    def _decir(texto, *items, **kw):
        if items:
            modelo.extracciones[texto] = extraccion(*items, **{"moneda": "USD", **kw})
        return conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    return _decir


@pytest.fixture
def gasoil(worker, canal, enviar, modelo, est):
    def _decir(texto, **extraido):
        if extraido:
            modelo.extracciones[texto] = extraido
        return conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    return _decir


def otro(nombre, **kw):
    return item(nombre, categoria="otro", **kw)


def guardado(admin, est):
    return admin.execute("select i.cantidad, i.precio_unitario from compra_item i where i.establecimiento_id = %s",
                         (est["est"],)).fetchall()


@pytest.mark.parametrize("cantidad,unidad,precio,por,muestra,total", [
    (5000, "kg", 30, "t", "a US$ 0,03 el kilo (US$ 30 la tonelada)", "150"),
    (5, "t", 0.03, "kg", "a US$ 0,03 el kilo", "150"),
    (5, "t", 30, "t", "a US$ 0,03 el kilo (US$ 30 la tonelada)", "150"),
    (5000, "kg", 325.5, "t", "a US$ 0,33 el kilo (US$ 325,5 la tonelada)", "1.627,5"),
    (500, "g", 20, "kg", "a US$ 20 el kilo", "10"),
    (800, "cc", 10, "l", "a US$ 10 el litro", "8"),
    (2, "l", 0.01, "cc", "a US$ 10 el litro (US$ 0,01 el cc)", "20"),
    (200, "l", 4.5, "l", "a US$ 4,5 el litro", "900"),
    (200, "l", 4.5, "unidad", "a US$ 4,5 el litro", "900"),
    (5, "t", 30, "unidad", "a US$ 0,03 el kilo", "150"),
    (5000, "kg", 150, "total", "US$ 150 en total", "150"),
    (100, "m", 3, "m", "a US$ 3 el metro", "300"),
    (4, "unidad", 25, "unidad", "a US$ 25 la unidad", "100"),
])
def test_cantidad_y_precio_cada_uno_en_su_unidad(decir, cantidad, unidad, precio, por, muestra, total):
    texto = decir("compré arena", otro("arena", cantidad=cantidad, unidad=unidad, precio=precio, precio_por=por))
    assert muestra in texto and f"Total: US$ {total}.\n" in texto


def test_se_guarda_en_la_unidad_del_producto(decir, admin, est):
    decir("compré arena", otro("arena", cantidad=5000, unidad="kg", precio=30, precio_por="t"))
    decir("sí")
    assert guardado(admin, est) == [(Decimal("5000.000"), Decimal("0.0300"))]


def test_silobolsas_a_tanto_la_bolsa(decir):
    texto = decir("compré silobolsas", item("silobolsas", cantidad=20, unidad="unidad", precio=150, precio_por="bolsa",
                                            categoria="silobolsa"))
    assert "a US$ 150 la unidad" in texto and "Total: US$ 3.000.\n" in texto


@pytest.fixture
def urea(pool, est):
    with como(pool, est) as conn:
        return prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg")


@pytest.mark.parametrize("por,error", [
    ("bolsa", "El precio de Urea lo dijiste por bolsa y se cuenta en kilos. Decime el precio por kilo."),
    ("l", "El precio de Urea lo dijiste por litro y se cuenta en kilos. Decime el precio por kilo."),
    ("otra", "No me quedó claro por qué unidad es el precio de Urea. Decime el precio por kilo."),
])
def test_un_precio_que_no_se_puede_pasar_se_pregunta_y_el_numero_solo_es_por_kilo(decir, urea, por, error):
    assert error in decir("compré urea", item("urea", cantidad=5000, unidad="kg", precio=25, precio_por=por))
    texto = decir("0,5", item("urea", precio=0.5, precio_por="unidad"))
    assert "a US$ 0,5 el kilo" in texto and "Total: US$ 2.500.\n" in texto


def test_gramos_con_un_precio_sin_decir_por_que_se_pregunta(decir, urea):
    """Nadie pone el precio por gramo o por cc: «500 gramos a 20» puede ser el kilo o todo."""
    texto = decir("compré urea", item("urea", cantidad=500, unidad="g", precio=20, precio_por="unidad"))
    assert "No me quedó claro por qué unidad es el precio de Urea. Decime el precio por kilo." in texto
    assert "Total: US$ 10.\n" in decir("20 el kilo", item("urea", precio=20, precio_por="kg"))


def test_un_precio_sin_unidad_y_despues_toneladas_se_pregunta(decir, urea):
    decir("compré urea a 30", item("urea", precio=30, precio_por="unidad"))
    assert "No me quedó claro por qué unidad es el precio de Urea." in decir("5 toneladas")
    assert "Total: US$ 150.\n" in decir("30 la tonelada", item("urea", precio=30, precio_por="t"))


@pytest.mark.parametrize("respuesta,kilos", [("5 toneladas", "5.000"), ("5000", "5.000"), ("5000 kilos", "5.000")])
def test_una_cantidad_sin_unidad_con_precio_por_tonelada_se_pregunta(decir, urea, respuesta, kilos):
    """«Compré 5 de urea a 30 la tonelada»: ¿5 kilos o 5 toneladas?"""
    texto = decir("compré urea", item("urea", cantidad=5, precio=30, precio_por="t"))
    assert texto.startswith("No me quedó claro en qué unidad es la cantidad.") and "en kilos" in texto
    texto = decir(respuesta)
    assert texto.startswith(f"Compra: {kilos} kg de Urea") and "Total: US$ 150.\n" in texto


def test_la_cantidad_en_palabras_contestada_por_el_modelo_no_se_vuelve_a_preguntar(decir, urea):
    decir("compré urea", item("urea", cantidad=5, precio=30, precio_por="t"))
    assert "Total: US$ 150.\n" in decir("eh, cinco mil", item("urea", cantidad=5000))


def test_un_producto_nuevo_toma_la_unidad_del_precio(decir):
    texto = decir("compré 200 de pintura a 5 el litro", otro("pintura", cantidad=200, precio=5, precio_por="l"))
    assert texto.startswith("Compra: 200 l de Pintura") and "Total: US$ 1.000.\n" in texto
    decir("cancelar")
    assert decir("compré arena a 30 la tonelada", otro("arena", precio=30, precio_por="t")).endswith("en kilos.")
    assert "Total: US$ 150.\n" in decir("5000")


def test_corregir_solo_el_precio_no_cambia_la_cantidad(decir, urea):
    decir("compré 5000 kilos de urea", item("urea", cantidad=5000, unidad="kg"))
    texto = decir("a 30 la tonelada", item("urea", precio=30, precio_por="t"))
    assert texto.startswith("Compra: 5.000 kg de Urea") and "Total: US$ 150.\n" in texto
    assert "Total: US$ 175.\n" in decir("no, a 35", item("urea", precio=35, precio_por="unidad"))


def test_dos_precios_iguales_en_distinta_unidad_no_son_el_mismo():
    a = {"precio": "30", "precio_por": "unidad", "precio_unidad": "bolsa"}
    assert not _mismo_precio(a, {**a, "precio_unidad": "t"})
    assert _mismo_precio(a, {**a, "precio_unidad": None})


# Gasoil --------------------------------------------------------------------------------------------------------------

GASOIL = {"movimiento": "compra", "litros": 5000, "moneda": "USD"}


def test_gasoil_por_litro_sigue_igual(gasoil):
    texto = gasoil("compré gasoil", **GASOIL, precio_litro=1.2, precio_por="litro")
    assert "Precio: US$ 1,2 el litro." in texto and "Total: US$ 6.000.\n" in texto


def test_gasoil_a_tanto_los_mil_litros(gasoil):
    texto = gasoil("compré gasoil", **GASOIL, precio_litro=1200, precio_por="mil_litros")
    assert "Precio: US$ 1,2 el litro (US$ 1.200 los mil litros)." in texto and "Total: US$ 6.000.\n" in texto


def test_gasoil_a_tanto_el_tambor_se_pregunta(gasoil):
    texto = gasoil("compré gasoil", **GASOIL, precio_litro=240, precio_por="otra")
    assert texto.startswith("No me quedó claro si el precio es por litro. ¿A cuánto el litro?")
    texto = gasoil("1,2")
    assert "Precio: US$ 1,2 el litro." in texto and "Total: US$ 6.000.\n" in texto


def test_gasoil_dudoso_se_puede_dejar_sin_precio(gasoil):
    gasoil("compré gasoil", **GASOIL, precio_litro=240, precio_por="otra")
    assert "Precio" not in gasoil("sin precio")


def test_gasoil_corregido_a_los_mil_litros_y_despues_por_litro(gasoil):
    gasoil("compré gasoil", **GASOIL)
    assert "Total: US$ 6.000.\n" in gasoil("a 1200 los mil litros", precio_litro=1200, precio_por="mil_litros")
    texto = gasoil("no, a 1,5 el litro", precio_litro=1.5, precio_por="litro")
    assert "Precio: US$ 1,5 el litro." in texto and "Total: US$ 7.500.\n" in texto


def test_gasoil_que_trajeron_con_un_precio_dudoso_no_lo_pregunta(gasoil):
    texto = gasoil("trajeron gasoil", movimiento="entrega", litros=2000, precio_litro=240, precio_por="otra")
    assert texto.startswith("Me dijiste un precio, y el precio va con la compra.")
    assert "Gasoil que trajeron: 2.000 litros" in gasoil("me los trajeron")
