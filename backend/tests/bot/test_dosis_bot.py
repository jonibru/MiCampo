"""La dosis, la concentración y la semilla que se perdían en una labor (logs del 24/12/2026): «100 cc de Curanto» quedaba en
0,0013 l/ha, «Glufosinato 80%» terminaba en 20% y «25 kilos de semilla por hectárea» no entraba. RN-13, RB-07, RB-08,
RB-18, RB-26, RB-28, RB-29."""
import pytest
from bot.test_compra_bot import extraccion as extraccion_compra
from bot.test_compra_bot import item
from bot.test_labor_bot import codigo_libre, como, cultivo, conversar, est, extraccion, labores  # noqa: F401
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

FORMA = "¿por ha o en total?\n1. Por ha\n2. En total"


def usado(producto=None, **kw):
    return {"producto": producto, **kw}


@pytest.fixture(autouse=True)
def campo(pool, est, admin):  # noqa: F811
    if not admin.execute("select 1 from catalogo_producto where nombre = 'Glufosinato'").fetchone():
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, concentracion_pct, "
                      "precio_referencia_usd, alias) values (%s, 'Glufosinato', 'herbicida', 'l', 20, 4.4, "
                      "'{Liberty,Lifeline,glufo}')", (codigo_libre(admin, "herbicida"),))
    with como(pool, est) as conn:
        est["curanto"] = prod.crear_producto(conn, nombre="Curanto", categoria="insecticida", unidad="l", precio_usd="30")


@pytest.fixture
def decir(worker, canal, enviar, est):  # noqa: F811
    return lambda *mensajes, quien="dueno": conversar(worker, canal, enviar, est["tel_" + quien], *mensajes).texto


@pytest.fixture
def fumigar(decir, modelo):
    """Una pulverización de 80 ha dicha con ese texto y lo que el modelo entendió de los productos."""
    def _fumigar(texto, *insumos, quien="dueno"):
        texto = "ayer fumigué el lote 1, " + texto
        modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer", ha=80,
                                                insumos=list(insumos))
        return decir(texto, quien=quien)
    return _fumigar


# ¿Por ha o en total? (RN-13, RB-08) -------------------------------------------------------------------------------

def test_un_total_que_nadie_dijo_se_pregunta(fumigar, decir, modelo):
    assert fumigar("con 100 cc de Curanto", usado("Curanto", cantidad=100, unidad="cc")) == f"100 cc de Curanto: {FORMA}"
    llamadas = len(modelo.llamadas)
    assert "- Curanto: 0,1 l/ha." in decir("1")
    assert len(modelo.llamadas) == llamadas


@pytest.mark.parametrize("respuesta, dosis", [("Por hectárea.", "0,1"), ("por ha", "0,1"), ("la primera", "0,1"),
                                              ("en total", "0,0013"), ("Total", "0,0013"), ("2", "0,0013"),
                                              ("200 cc por ha", "0,2")])
def test_se_contesta_con_el_numero_o_con_palabras(fumigar, decir, modelo, respuesta, dosis):
    fumigar("con 100 cc de Curanto", usado("Curanto", cantidad=100, unidad="cc"))
    llamadas = len(modelo.llamadas)
    assert f"- Curanto: {dosis} l/ha." in decir(respuesta)
    assert len(modelo.llamadas) == llamadas


def test_si_la_respuesta_la_lee_el_modelo_no_se_vuelve_a_preguntar(fumigar, decir, modelo):
    fumigar("con 100 cc de Curanto", usado("Curanto", cantidad=100, unidad="cc"))
    texto = "fueron cien en cada hectárea, che"
    modelo.extracciones[texto] = extraccion(insumos=[usado(dosis_ha=100, unidad="cc")])
    assert "- Curanto: 0,1 l/ha." in decir(texto)


@pytest.mark.parametrize("texto, insumo", [
    ("con 100 cc de Curanto en total", usado("Curanto", cantidad=100, unidad="cc")),
    ("con 100 cc de Curanto por ha", usado("Curanto", dosis_ha=100, unidad="cc")),
    ("con 200 litros de glifosato", usado("glifosato", cantidad=200, unidad="l")),     # por ha no puede ser
    ("con 2 litros de glifosato", usado("glifosato", dosis_ha=2, unidad="l")),         # lo normal es decirla por ha
])
def test_lo_que_se_dijo_o_es_claro_no_se_pregunta(fumigar, texto, insumo):
    assert fumigar(texto, insumo).startswith("Labor: Pulverización")


def test_una_dosis_por_ha_imposible_que_nadie_dijo_se_pregunta(fumigar, decir):
    assert fumigar("con 200 litros de glifosato", usado("glifosato", dosis_ha=200, unidad="l")) \
        == f"200 l de Glifosato 48%: {FORMA}"
    assert "- Glifosato 48%: 2,5 l/ha." in decir("en total")


def test_la_cantidad_sola_como_respuesta_no_se_toma_como_total(fumigar, decir, modelo):
    """«¿Cuánto se usó?» — «1,4kg»: antes quedaba en 0,0175 kg/ha."""
    assert fumigar("con Curanto", usado("Curanto")).startswith("¿Cuánto Curanto se usó?")
    llamadas = len(modelo.llamadas)
    assert decir("1,4 litros") == f"1,4 l de Curanto: {FORMA}"
    assert "- Curanto: 1,4 l/ha." in decir("por ha")
    assert len(modelo.llamadas) == llamadas


# Dosis absurda (RB-29) --------------------------------------------------------------------------------------------

def test_una_dosis_minima_sin_usos_anteriores_se_avisa_antes_del_si(fumigar):
    r = fumigar("con 100 cc de Curanto en total", usado("Curanto", cantidad=100, unidad="cc"))
    assert "¿0,0013 l/ha de Curanto? Es muy poco: fijate si era por ha o en total." in r


def test_una_dosis_enorme_sin_usos_anteriores_se_avisa_antes_del_si(fumigar):
    r = fumigar("con 200 litros por ha de glifosato", usado("glifosato", dosis_ha=200, unidad="l"))
    assert "¿200 l/ha de Glifosato 48%? Es muchísimo: fijate si era por ha o en total." in r


def test_el_encargado_ve_el_aviso_sin_importes(fumigar):
    r = fumigar("con 100 cc de Curanto en total", usado("Curanto", cantidad=100, unidad="cc"), quien="encargado")
    assert "Es muy poco" in r and "US$" not in r


def test_una_dosis_normal_no_se_avisa(fumigar):
    assert "fijate si era" not in fumigar("con 2 litros por ha de glifosato", usado("glifosato", dosis_ha=2, unidad="l"))


def test_con_usos_anteriores_manda_el_promedio(fumigar, decir):
    """El aviso de siempre, con la dosis chica escrita entera: antes decía «¿0 l/ha…?»."""
    fumigar("con 100 cc de Curanto por ha", usado("Curanto", dosis_ha=100, unidad="cc"))
    decir("Sí")
    r = fumigar("con 100 cc de Curanto en total", usado("Curanto", cantidad=100, unidad="cc"))
    assert "¿0,0013 l/ha de Curanto? Lo usado hasta ahora es 0,1 l/ha en promedio." in r
    assert "Es muy poco" not in r


# La concentración dicha (RB-26, RB-28) ----------------------------------------------------------------------------

GLUFO = usado("Glufosinato", dosis_ha=1.4, unidad="kg")


def test_corregir_la_concentracion_no_vuelve_a_la_otra_ni_pierde_la_dosis(fumigar, decir, modelo):
    """La conversación del 24/12/2026, que llevó seis mensajes."""
    r = fumigar("con 1 kilo 400 de Glufosinato", GLUFO)
    assert r.startswith("Glufosinato 20% se carga en litros.") and "decime la concentración" in r
    modelo.extracciones["Es el Glufosinato al 80%."] = extraccion(insumos=[usado("Glufosinato 80%")])
    r = decir("Es el Glufosinato al 80%.")
    assert "- Glufosinato 80%: 1,4 kg/ha. Producto nuevo: herbicida, en kilos" in r
    assert "20%" not in r


def test_si_el_modelo_lo_da_como_quitar_y_poner_tampoco(fumigar, decir, modelo):
    fumigar("con 1 kilo 400 de Glufosinato", GLUFO)
    texto = "Es Glufosinato al 80%, no al 20."
    modelo.extracciones[texto] = extraccion(insumos=[usado("Glufosinato 80%")], insumos_quitar=["Glufosinato 20%"])
    r = decir(texto)
    assert "- Glufosinato 80%: 1,4 kg/ha." in r and "20%" not in r


def test_una_concentracion_que_no_esta_se_pregunta(fumigar, decir, modelo):
    r = fumigar("con 1,4 kilos por ha de Glufosinato 80%", usado("Glufosinato 80%", dosis_ha=1.4, unidad="kg",
                                                                categoria="herbicida"))
    assert r.startswith("«Glufosinato 80%»: ¿cuál?\n1. Glufosinato 20%") and r.endswith("2. Ninguno, crearlo nuevo")
    llamadas = len(modelo.llamadas)
    assert "- Glufosinato 80%: 1,4 kg/ha. Producto nuevo" in decir("Es glufosinato al 80%")
    assert len(modelo.llamadas) == llamadas


@pytest.mark.parametrize("dicho", ["Glufosinato 20%", "glufosinato al 20 por ciento", "Glufosinato 20", "Glufosinato"])
def test_la_concentracion_que_esta_o_no_se_dijo_va_directo(fumigar, dicho):
    assert "Glufosinato 20%: 2 l/ha." in fumigar("con 2 litros por ha", usado(dicho, dosis_ha=2, unidad="l"))


def test_en_una_compra_tampoco_se_cambia_la_concentracion(decir, modelo):
    texto = "compré 1000 litros de Glufosinato 80% a 16,8 dólares"
    modelo.extracciones[texto] = extraccion_compra(moneda="USD", items=[
        item("Glufosinato 80%", cantidad=1000, unidad="l", precio=16.8, precio_por="unidad", categoria="herbicida")])
    r = decir(texto)
    assert r.startswith("«Glufosinato 80%»: ¿cuál?\n1. Glufosinato 20%") and r.endswith("2. Ninguno, crearlo nuevo")


# La semilla (RN-13, RB-08) ----------------------------------------------------------------------------------------

SIEMBRA = "ayer se sembró algodón en todo el lote 1"
BOLSA = "la bolsa trae 20 kilos"
SIN_PESO = "El catálogo no tiene el peso típico de la bolsa de Algodón."      # decisión del 6/12/2026: se avisa
SIN_SEMILLA = "Ojo: va sin semilla. Decime cuál y cuántos kilos o bolsas por ha."


@pytest.fixture
def siembra(modelo):
    modelo.extracciones[BOLSA] = extraccion(insumos=[usado(kg_por_bolsa=20)])
    modelo.extracciones[SIEMBRA] = extraccion(lote="lote 1", tipo="siembra", fecha_dicha="ayer", ha=80, cultivo="algodón")


def test_una_siembra_sin_semilla_lo_avisa(decir, siembra):
    assert SIN_SEMILLA in decir(SIEMBRA)


def test_los_kilos_de_semilla_dichos_despues_entran(decir, modelo, siembra):
    decir(SIEMBRA)
    texto = "Con 25 kilos de semilla por hectárea."
    modelo.extracciones[texto] = extraccion(insumos=[usado(dosis_ha=25, unidad="kg", categoria="semilla")])
    assert decir(texto).startswith(SIN_PESO)
    r = decir(BOLSA)
    assert "- Semilla de algodón: 25 kg/ha." in r and SIN_SEMILLA not in r


def test_los_kilos_de_semilla_dichos_de_entrada_no_se_pierden(decir, modelo, siembra):
    texto = "ayer se sembró algodón en el lote 1 con 25 kilos de semilla por ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", fecha_dicha="ayer", ha=80, cultivo="algodón",
                                            insumos=[usado(dosis_ha=25, unidad="kg", categoria="semilla")])
    assert decir(texto).startswith(SIN_PESO)
    r = decir(BOLSA)
    assert "- Semilla de algodón: 25 kg/ha." in r and SIN_SEMILLA not in r


def test_con_semilla_del_cultivo_en_el_establecimiento_se_elige_esa(decir, modelo, siembra, pool, est, admin):  # noqa: F811
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Semilla de algodón", categoria="semilla", unidad="bolsa", precio_usd="60",
                            cultivo_id=cultivo(admin, "Algodón"), kg_por_bolsa="20")
    decir(SIEMBRA)
    modelo.extracciones["25 kilos por ha"] = extraccion(insumos=[usado(dosis_ha=25, unidad="kg")])
    assert "- Semilla de algodón: 25 kg/ha." in decir("25 kilos por ha")


def test_otra_concentracion_del_mismo_producto_se_puede_sumar(fumigar, decir, modelo):
    fumigar("con 2 litros por ha de Glifosato", usado("glifosato", dosis_ha=2, unidad="l"))
    texto = "también le puse 1 litro por ha de glifosato 66%"
    modelo.extracciones[texto] = extraccion(insumos=[usado("glifosato 66%", dosis_ha=1, unidad="l", categoria="herbicida")])
    r = decir(texto)
    r = decir("Ninguno") if "¿cuál?" in r else r
    assert "- Glifosato 48%: 2 l/ha." in r and "- Glifosato 66%: 1 l/ha." in r


def test_en_una_compra_se_corrige_la_concentracion_sin_perder_la_cantidad(decir, modelo):
    """La compra del 21/12/2026: 1.000 litros que quedaron cargados como 20%."""
    texto = "compré 1000 litros de Glufosinato a 16,8 dólares"
    modelo.extracciones[texto] = extraccion_compra(moneda="USD", items=[
        item("Glufosinato", cantidad=1000, unidad="l", precio=16.8, precio_por="unidad")])
    assert "Glufosinato 20%" in decir(texto)
    modelo.extracciones["era al 80%"] = extraccion_compra(items=[item("Glufosinato al 80%")])
    r = decir("era al 80%")
    assert "1.000 l de Glufosinato 80%" in r and "US$ 16,8 el litro" in r and "20%" not in r
