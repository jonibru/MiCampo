"""El mismo producto dos veces en una labor: se pregunta, en vez de sumarlo (RB-08; audios del 21/12/2026).

Con varios lotes sigue como estaba: no se sabe cuánto va en cada uno (test_varios_lotes_bot.py).
"""
from decimal import Decimal

import pytest
from test_labor_bot import conversar, est, extraccion, stock  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

FRASE = "fumigué el lote 1, 50 ha, con dos litros de glifosato y tres de glifosato"
DISTINTAS = "Glifosato 48% quedó dos veces: 2 l/ha y 3 l/ha. ¿Cuánto va por ha? Si van las dos, son 5 l/ha."
IGUALES = "Glifosato 48% quedó dos veces, con 2 l/ha cada una. ¿Va una sola o las dos (4 l/ha)?"
CUANTO = "¿Cuánto Glifosato 48% se usó? Decime la dosis por ha o el total, en litros."


def glifo(dosis=None, unidad="l", producto="glifosato", **kw):
    return {"producto": producto, "dosis_ha": dosis, "unidad": unidad, "categoria": "herbicida", **kw}


@pytest.fixture
def decir(worker, canal, enviar, est):  # noqa: F811
    return lambda *mensajes: conversar(worker, canal, enviar, est["tel_dueno"], *mensajes).texto


@pytest.fixture
def fumigar(decir, modelo):
    """Manda una pulverización con esos insumos y devuelve lo que contesta el bot."""
    def _fumigar(*insumos):
        modelo.extracciones[FRASE] = extraccion(lote="lote 1", tipo="pulverizacion", ha=50, insumos=list(insumos))
        return decir(FRASE)
    return _fumigar


def queda(texto: str, dosis) -> bool:
    """La confirmación, con ese único producto y esa dosis."""
    return texto.startswith("Labor: ") and f"- Glifosato 48%: {dosis} l/ha." in texto and texto.count("\n- ") == 1


def cargados(admin, est):  # noqa: F811
    return [f[0] for f in admin.execute(
        "select i.dosis_ha from labor_insumo i join labor l on l.id = i.labor_id where l.establecimiento_id = %s",
        (est["est"],)).fetchall()]


# Lo que se contesta con pocas palabras se toma sin el modelo ---------------------------------------------------------

@pytest.mark.parametrize("respuesta, dosis", [
    ("las dos", "5"), ("Van las dos.", "5"), ("sí, las dos juntas", "5"), ("sumalas", "5"),
    ("3 litros", "3"), ("3", "3"), ("2 litros por hectárea", "2"), ("1,5 litros", "1,5"),
    ("No, fueron 3 litros nada más.", "3"), ("Son 4 litros en total por hectárea", "4")])
def test_con_cantidades_distintas_se_pregunta_cuanto_va(fumigar, decir, admin, est, modelo, respuesta, dosis):  # noqa: F811
    assert fumigar(glifo(2), glifo(3)) == DISTINTAS
    llamadas = len(modelo.llamadas)
    assert queda(decir(respuesta), dosis) and len(modelo.llamadas) == llamadas
    assert cargados(admin, est) == []
    decir("Sí")
    dosis = Decimal(dosis.replace(",", "."))
    assert cargados(admin, est) == [dosis] and stock(admin, est["glifo"]) == -50 * dosis


@pytest.mark.parametrize("respuesta, dosis", [
    ("una sola", 2), ("una", 2), ("No, una sola vez.", 2), ("solo una", 2), ("Sacá una.", 2), ("borrame una", 2),
    ("2 litros", 2), ("No, son 2 litros nomás.", 2), ("las dos", 4), ("dos", 4), ("4 litros", 4),
    ("3 litros por hectárea", 3)])
def test_con_la_misma_cantidad_se_pregunta_si_va_una_o_las_dos(fumigar, decir, modelo, respuesta, dosis):
    """El caso de los audios: el modelo la repite."""
    assert fumigar(glifo(2), glifo(2)) == IGUALES
    llamadas = len(modelo.llamadas)
    assert queda(decir(respuesta), dosis) and len(modelo.llamadas) == llamadas


def test_una_sola_sin_decir_cual_pregunta_cuanto_fue(fumigar, decir):
    fumigar(glifo(2), glifo(3))
    assert decir("una sola") == CUANTO
    assert queda(decir("3 litros por hectárea"), 3)


@pytest.mark.parametrize("respuesta", ["sí", "no", "no, las dos no", "mañana te digo"])
@pytest.mark.parametrize("otra, pregunta", [(2, IGUALES), (3, DISTINTAS)])
def test_lo_que_no_se_entiende_se_vuelve_a_preguntar(fumigar, decir, otra, pregunta, respuesta):
    fumigar(glifo(2), glifo(otra))
    assert decir(respuesta).endswith(pregunta)


def test_un_2_puede_ser_las_dos_o_dos_litros(fumigar, decir):
    fumigar(glifo(2), glifo(2))
    assert decir("2").endswith(IGUALES)


def test_la_cantidad_sin_unidad_es_en_la_que_venian_diciendo(fumigar, decir):
    assert "500 cc/ha y 300 cc/ha. ¿Cuánto va por ha? Si van las dos, son 800 cc/ha." in fumigar(glifo(500, "cc"),
                                                                                                   glifo(300, "cc"))
    assert queda(decir("800"), "0,8")


# Qué se considera el mismo producto y cómo se suman ------------------------------------------------------------------

def test_dos_nombres_del_mismo_producto(fumigar, admin, est):  # noqa: F811
    """La persona no lo dijo dos veces: el bot le cuenta que son lo mismo."""
    admin.execute("update producto set alias = array['Zqround'] where id = %s", (est["glifo"],))
    assert fumigar(glifo(2, producto="zqround"), glifo(1)) == (
        "«zqround» y «glifosato» son lo mismo (Glifosato 48%): 2 l/ha y 1 l/ha. ¿Cuánto va por ha? Si van las dos, son "
        "3 l/ha.")


def test_se_suman_litros_con_cc(fumigar, decir):
    assert "1 l/ha y 500 cc/ha. ¿Cuánto va por ha? Si van las dos, son 1,5 l/ha." in fumigar(glifo(1), glifo(500, "cc"))
    assert queda(decir("las dos"), "1,5")


def test_dos_totales(fumigar, decir):
    assert fumigar(glifo(cantidad=100), glifo(cantidad=50)) == (
        "Glifosato 48% quedó dos veces: 100 l en total y 50 l en total. ¿Cuánto va en total? Si van las dos, son "
        "150 l en total.")
    assert queda(decir("150 litros"), 3)                                 # 150 l en 50 ha


def test_una_por_ha_y_otra_en_total_no_se_suman(fumigar, decir, admin, est):  # noqa: F811
    assert fumigar(glifo(2), glifo(cantidad=100)) == (
        "Glifosato 48% quedó dos veces: 2 l/ha y 100 l en total. ¿Cuánto va? Decime la dosis por ha o el total.")
    r = decir("las dos")
    assert r.startswith("Labor: ") and r.count("\n- Glifosato 48%: 2 l/ha.") == 2        # y no vuelve a preguntar
    decir("sí")
    assert stock(admin, est["glifo"]) == -200


def test_un_producto_nuevo_dicho_dos_veces(fumigar, decir):
    assert fumigar(glifo(1, producto="zqnunca"), glifo(1, producto="Zqnunca")) == (
        "Zqnunca quedó dos veces, con 1 l/ha cada una. ¿Va una sola o las dos (2 l/ha)?")
    r = decir("una sola")
    assert "- Zqnunca: 1 l/ha. Producto nuevo: herbicida, en litros" in r and r.count("\n- ") == 1


def test_tres_veces_se_pregunta_de_a_dos(fumigar, decir):
    fumigar(glifo(1), glifo(2), glifo(4))
    assert decir("las dos").startswith("Glifosato 48% quedó dos veces: 3 l/ha y 4 l/ha.")
    assert queda(decir("las dos"), 7)


# Lo que hay que interpretar lo lee el modelo ------------------------------------------------------------------------

@pytest.mark.parametrize("insumo", [{"producto": "glifosato", "dosis_ha": 4, "unidad": "l"},
                                    {"dosis_ha": 4, "unidad": "l"}, {"dosis_ha": 4}])
def test_una_cantidad_leida_por_el_modelo_deja_una(fumigar, decir, modelo, insumo):
    modelo.extracciones["es una sola, fueron cuatro nomás"] = extraccion(insumos=[insumo])
    fumigar(glifo(2), glifo(3))
    assert queda(decir("es una sola, fueron cuatro nomás"), 4)


@pytest.mark.parametrize("respuesta, dosis", [("van las dos, le hicimos dos pasadas", 5), ("sí, sumalas nomás, dale", 5)])
def test_las_dos_dicho_en_una_frase(fumigar, decir, respuesta, dosis):
    fumigar(glifo(2), glifo(3))
    assert queda(decir(respuesta), dosis)


def test_si_el_modelo_repite_las_dos_no_se_elige_una(fumigar, decir, modelo):
    modelo.extracciones["y, lo que te dije"] = extraccion(insumos=[glifo(2), glifo(3)])
    fumigar(glifo(2), glifo(3))
    assert decir("y, lo que te dije").endswith(DISTINTAS)


def test_sacar_una_no_saca_las_dos(fumigar, decir, modelo):
    modelo.extracciones["sacá un glifosato"] = extraccion(insumos_quitar=["Glifosato 48%"])
    fumigar(glifo(2), glifo(2))
    assert queda(decir("sacá un glifosato"), 2)
    decir("cancelar")
    fumigar(glifo(2), glifo(3))
    assert decir("sacá un glifosato") == CUANTO


def test_sacar_una_por_su_nombre_deja_la_otra(fumigar, decir, modelo, admin, est):  # noqa: F811
    """«Sacá el glifosato» con «zqround» y «glifosato»: queda la otra, con lo que decía."""
    admin.execute("update producto set alias = array['Zqround'] where id = %s", (est["glifo"],))
    modelo.extracciones["sacá el glifosato"] = extraccion(insumos_quitar=["glifosato"])
    fumigar(glifo(2, producto="zqround"), glifo(1))
    r = decir("sacá el glifosato")
    assert "- Zqround (equivale a Glifosato 48%): 2 l/ha." in r and r.count("\n- ") == 1


def test_corregir_otro_producto_no_contesta_la_pregunta(fumigar, decir, modelo):
    modelo.extracciones["y eran 2 litros de zqotro"] = extraccion(insumos=[glifo(2, producto="zqotro")])
    fumigar(glifo(2), glifo(3), glifo(1, producto="zqotro"))
    assert decir("y eran 2 litros de zqotro") == DISTINTAS
    r = decir("las dos")
    assert "- Glifosato 48%: 5 l/ha." in r and "- Zqotro: 2 l/ha." in r


# Corregir sin repetir -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("como_lo_nombra", ["48", "el 48", "la variedad 48"])
def test_corregir_con_una_parte_del_nombre_es_el_mismo_producto(fumigar, decir, modelo, como_lo_nombra):
    """«Eran 3 litros del 48» corrige el que está; antes agregaba otro y la base los sumaba."""
    modelo.extracciones["eran 3 litros"] = extraccion(insumos=[glifo(3, producto=como_lo_nombra)])
    fumigar(glifo(2, producto="glifosato 48"))
    assert queda(decir("eran 3 litros"), 3)
