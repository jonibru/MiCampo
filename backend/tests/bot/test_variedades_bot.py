"""La variedad de una semilla, dicha como se dice en el campo (audios del 21/12/2026).

- «Soja 60i62» no vuelve a preguntar cuál: si una sola opción tiene todo lo dicho, es esa (RB-26). Vale para labores,
  compras y la consulta de stock.
- «60 y 62» es la variedad 60i62: el transcriptor la separa y el modelo arma dos semillas. En una siembra y en
  una compra se unen, solo si esa variedad existe.
"""
import pytest
from db.helpers import codigo_libre
from micampo.operaciones import productos as prod
from test_compra_bot import extraccion as compra
from test_compra_bot import item
from test_labor_bot import como, conversar, cultivo, est, extraccion  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

SEMILLAS = (("Soja DM 60i62", "Soja", 40, ["60i62", "DM60i62"]), ("Soja DM 67i70", "Soja", 40, ["67i70", "DM67i70"]),
            ("Soja uso propio", "Soja", 40, ["soja propia", "semilla propia de soja"]),
            ("Trigo uso propio", "Trigo", 40, ["trigo propio", "semilla propia de trigo"]),
            ("Maíz ACIS", "Maíz", 22, ["ACIS"]))
GLIFOSATOS = ((66, "l", ["Roundup", "glifo 66"]), (69, "l", ["glifo 69"]), (79, "kg", ["Roundup Control Max"]))
FRASE = "ayer sembramos el lote 1, 100 ha, 50 kilos por ha"


@pytest.fixture(scope="module", autouse=True)
def _catalogo(admin, catalogo_limpio):
    """Como en el catálogo base: es global, se carga una vez y `catalogo_limpio` lo saca al terminar."""
    for nombre, de, kg, alias in SEMILLAS:
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, cultivo_id, kg_por_bolsa, "
                      "precio_referencia_usd, alias) values (%s, %s, 'semilla', 'bolsa', %s, %s, 29, %s)",
                      (codigo_libre(admin, "semilla"), nombre, cultivo(admin, de), kg, alias))
    for pct, unidad, alias in GLIFOSATOS:
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, concentracion_pct, "
                      "precio_referencia_usd, alias) values (%s, 'Glifosato', 'herbicida', %s, %s, 6, %s)",
                      (codigo_libre(admin, "herbicida"), unidad, pct, alias))


def semilla(producto, dosis=50, **kw):
    return {"producto": producto, "dosis_ha": dosis, "unidad": "kg", "categoria": "semilla", **kw}


@pytest.fixture
def sembrar(worker, canal, enviar, est, modelo):  # noqa: F811
    """Manda una siembra con esas semillas y devuelve lo que contesta el bot."""
    def _sembrar(*insumos, texto=FRASE, **kw):
        modelo.extracciones[texto] = extraccion(**{"lote": "lote 1", "tipo": "siembra", "ha": 100, "fecha_dicha": "ayer",
                                                   "insumos": list(insumos), **kw})
        return conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    return _sembrar


# «Soja 60i62» ya dice cuál es --------------------------------------------------------------------------------------

@pytest.mark.parametrize("dicho, nombre", [
    ("soja 60i62", "Soja DM 60i62"), ("Soja 67i70", "Soja DM 67i70"), ("semilla de soja 60i62", "Soja DM 60i62"),
    ("soja variedad 67i70", "Soja DM 67i70"), ("la variedad 60i62 de soja", "Soja DM 60i62"),
    ("semillas de soja DM 67i70", "Soja DM 67i70")])
def test_la_variedad_dicha_no_se_vuelve_a_preguntar(sembrar, dicho, nombre):
    r = sembrar(semilla(dicho))
    assert r.startswith("Labor: Siembra de Soja en Lote 1, 100 ha"), r
    assert f"{nombre}): 50 kg/ha. Lo agrego del catálogo" in r


@pytest.mark.parametrize("dicho", [
    "maíz 67i70",                  # la variedad es de soja y dijo maíz: no se sabe cuál de las dos cosas está mal
    "soja 60i63",                  # no está: se parece a otra
    "soja", "semilla de soja"])    # no dijo la variedad
def test_si_no_queda_claro_se_sigue_preguntando(sembrar, dicho):
    assert sembrar(semilla(dicho)).startswith(f"«{dicho}»: ¿cuál?\n1. ")


def test_rb26_si_coinciden_dos_se_pregunta(sembrar, admin, pool, est):  # noqa: F811
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Soja NS 60i62", categoria="semilla", unidad="bolsa", precio_usd="30",
                            cultivo_id=cultivo(admin, "Soja"), kg_por_bolsa="40")
    r = sembrar(semilla("soja 60i62"))
    assert r.startswith("«soja 60i62»: ¿cuál?\n") and "Soja NS 60i62" in r and "Soja DM 60i62" in r
    assert "67i70" not in r                                    # la que no tiene lo dicho no se ofrece


@pytest.mark.parametrize("dicho, unidad, espera", [
    ("roundup 66", "l", "- Roundup 66 (equivale a Glifosato 66%): 2 l/ha."),
    ("roundup 79", "kg", "- Roundup 79 (equivale a Glifosato 79%): 2 kg/ha."),
    ("roundup 69", "l", "«roundup 69»: ¿cuál?\n1. ")])        # el de 69 no es Roundup: no se adivina
def test_una_marca_con_su_concentracion(sembrar, dicho, unidad, espera):
    r = sembrar({"producto": dicho, "dosis_ha": 2, "unidad": unidad, "categoria": "herbicida"}, tipo="pulverizacion",
                texto=f"fumigamos el lote 1 con {dicho}")
    assert espera in r


def test_en_una_compra_tampoco_se_vuelve_a_preguntar(worker, canal, enviar, est, modelo):  # noqa: F811
    texto = "compré 10 bolsas de soja 60i62 a 30 dólares"
    modelo.extracciones[texto] = compra(item("soja 60i62", cantidad=10, unidad="bolsa", precio=30, precio_por="unidad",
                                             categoria="semilla", cultivo="soja"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    assert r.startswith("Compra: 10 bolsas de Soja 60i62 (equivale a Soja DM 60i62)"), r


def test_el_stock_de_una_variedad_dicha_es_el_de_esa(worker, canal, admin, pool, enviar, est, modelo):  # noqa: F811
    with como(pool, est) as conn:
        for nombre in ("Soja DM 60i62", "Soja DM 67i70"):
            prod.crear_producto(conn, nombre=nombre, categoria="semilla", unidad="bolsa", precio_usd="29",
                                cultivo_id=cultivo(admin, "Soja"), kg_por_bolsa="40")
    texto = "¿cuánta soja 60i62 me queda? stock"
    modelo.consultas[texto] = {"consulta": "stock", "producto": "soja 60i62"}
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    assert r == "Stock de Soja 60i62 (equivale a Soja DM 60i62): 0 bolsas."


@pytest.mark.parametrize("dicho, de", [("soja propia", "Soja"), ("trigo propio", "Trigo"), ("ACIS", "Maíz")])
def test_el_cultivo_sale_de_la_semilla_sea_cual_sea(sembrar, dicho, de):
    """Sin decir el cultivo, una semilla que no fuera de soja terminaba en «Tuve un problema y no cargué nada»."""
    assert sembrar(semilla(dicho)).startswith(f"Labor: Siembra de {de} en Lote 1")


# «60 y 62» es 60i62 -------------------------------------------------------------------------------------------------

UNA = "- Soja 60i62 (equivale a Soja DM 60i62): 50 kg/ha."
SOLA = "- Soja DM 60i62: 50 kg/ha."


@pytest.mark.parametrize("insumos, queda", [
    ([semilla("soja 60"), semilla("62")], UNA),
    ([semilla("soja 60"), semilla("soja 62")], UNA),
    ([semilla("soja 60", None), semilla("62")], UNA),            # la cantidad quedó en una sola
    ([semilla("soja 60"), semilla("62", None)], UNA),
    ([semilla("soja 60 y 62")], UNA),
    ([semilla("soja 60 i 62")], UNA),
    ([semilla("soja 60-62")], UNA),
    ([semilla("soja 60.62")], UNA),                                # «sesenta y sesenta y dos», dicho en palabras
    ([semilla("60"), semilla("62")], SOLA),
    ([semilla("60 y 62")], SOLA),
    ([semilla("variedad 60"), semilla("variedad 62")], "- Variedad 60i62 (equivale a Soja DM 60i62): 50 kg/ha."),
    ([semilla("DM 60"), semilla("DM 62")], SOLA),
    ([semilla("semilla de soja 60"), semilla("semilla de soja 62")], "Soja DM 60i62): 50 kg/ha.")])
def test_60_y_62_es_una_sola_semilla(sembrar, insumos, queda):
    r = sembrar(*insumos)
    assert r.startswith("Labor: Siembra de Soja en Lote 1, 100 ha"), r
    assert queda in r and r.count("\n- ") == 1


def test_dos_variedades_partidas_son_dos_semillas(sembrar):
    r = sembrar(*(semilla(f"soja {n}") for n in (60, 62, 67, 70)))
    assert UNA in r and "- Soja 67i70 (equivale a Soja DM 67i70): 50 kg/ha." in r and r.count("\n- ") == 2


def test_vale_tambien_para_una_variedad_propia(sembrar, admin, pool, est):  # noqa: F811
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="NS 46i20", categoria="semilla", unidad="bolsa", precio_usd="30",
                            cultivo_id=cultivo(admin, "Soja"), kg_por_bolsa="40")
    r = sembrar(semilla("soja 46"), semilla("20"))
    assert "NS 46i20" in r and r.count("\n- ") == 1


@pytest.mark.parametrize("insumos, espera", [
    ([semilla("soja 60"), semilla("65")], "«soja 60»: ¿cuál?"),                    # no hay ninguna 60i65
    ([semilla("soja 60"), semilla("62", 70)], "«soja 60»: ¿cuál?"),                # cada una con su cantidad
    ([semilla("trigo 60"), semilla("62")], "- Trigo 60 (equivale a Trigo uso propio)"),    # 60i62 es una soja
    ([semilla("soja 60 y 65")], "«soja 60 y 65»: ¿cuál?")])
def test_lo_que_no_es_esa_variedad_no_se_une(sembrar, insumos, espera):
    r = sembrar(*insumos)
    assert espera in r and "60i62 (equivale" not in r


def test_fuera_de_una_siembra_no_se_une(sembrar):
    r = sembrar({"producto": "60", "dosis_ha": 1, "unidad": "l"}, {"producto": "62", "dosis_ha": 1, "unidad": "l"},
                tipo="pulverizacion", texto="fumigamos el lote 1 con 60 y 62")
    assert "60i62 (equivale" not in r


@pytest.mark.parametrize("respuesta", ["la 60 y 62", "60-62", "60i62"])
def test_se_contesta_a_la_lista_con_la_variedad_partida(sembrar, worker, canal, enviar, est, respuesta):  # noqa: F811
    assert sembrar(semilla("soja")).startswith("«soja»: ¿cuál?")
    assert SOLA in conversar(worker, canal, enviar, est["tel_dueno"], respuesta).texto


def test_si_el_modelo_la_devuelve_como_producto_es_la_eleccion(sembrar, worker, canal, enviar, est, modelo):  # noqa: F811
    """«Le pusimos la 60 y 62» no es otra semilla más: es la respuesta a «¿cuál?»."""
    sembrar(semilla("soja"))
    modelo.extracciones["le pusimos la 60 y 62"] = extraccion(insumos=[{"producto": "60 y 62", "categoria": "semilla"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], "le pusimos la 60 y 62").texto
    assert SOLA in r and r.count("\n- ") == 1


# «60 y 62» en una compra --------------------------------------------------------------------------------------------

def bolsas(producto, cantidad=10, precio=None, **kw):
    return item(producto, **{"cantidad": cantidad, "unidad": "bolsa", "precio": precio, "categoria": "semilla",
                             "precio_por": "unidad" if precio is not None else None, **kw})


@pytest.fixture
def comprar(worker, canal, enviar, est, modelo):  # noqa: F811
    """Manda una compra con esos productos y devuelve lo que contesta el bot."""
    def _comprar(*items, texto="compré semilla"):
        modelo.extracciones[texto] = compra(*items, moneda="USD")
        return conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    return _comprar


@pytest.mark.parametrize("items", [
    [bolsas("soja 60 y 62", precio=30)],
    [bolsas("60 y 62", precio=30, cultivo="soja")],
    [bolsas("soja 60", precio=30), bolsas("62", precio=30)],
    [bolsas("soja 60", precio=30), bolsas("soja 62", None)],
    [bolsas("soja 60", None), bolsas("62", precio=30)],
    [bolsas("soja 60"), bolsas("62", None, precio=30)],              # la cantidad en una y el precio en la otra
    [bolsas("soja 60", None, precio=30), bolsas("62")]])
def test_una_compra_de_60_y_62_es_una_sola_semilla(comprar, items):
    r = comprar(*items)
    assert r.startswith("Compra: 10 bolsas de ") and "Soja DM 60i62" in r.splitlines()[0], r
    assert "a US$ 30 la bolsa" in r and "Total: US$ 300." in r and r.count("\n- ") == 1


@pytest.mark.parametrize("items", [
    [bolsas("soja 60"), bolsas("65")],                               # no hay ninguna 60i65
    [bolsas("soja 60"), bolsas("62", 20)],                           # cada una con su cantidad
    [bolsas("soja 60", precio=30), bolsas("62", precio=35)],         # cada una con su precio
    [bolsas("soja 60", precio=300, precio_por="total"), bolsas("62", precio=300)],
    [bolsas("60 y 62", cultivo="trigo")],                            # 60i62 es una soja
    [bolsas("60", cultivo="soja"), bolsas("62", cultivo="trigo")]])
def test_en_una_compra_lo_que_no_es_esa_variedad_no_se_une(comprar, items):
    r = comprar(*items)
    assert "60i62 (equivale" not in r and not r.startswith("Compra: 10 bolsas de Soja DM 60i62 el"), r


def test_en_una_compra_otros_productos_no_se_unen(comprar):
    r = comprar(item("glifosato 66", cantidad=20, unidad="l", categoria="herbicida"),
                item("glifosato 69", cantidad=20, unidad="l", categoria="herbicida"))
    assert "20 l de Glifosato 66%" in r and "20 l de Glifosato 69%" in r
