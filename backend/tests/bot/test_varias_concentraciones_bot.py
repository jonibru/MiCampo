"""Dos o más productos con varias concentraciones en una misma carga: el bot los pregunta juntos y se contestan con los
porcentajes (decisión del 24/12/2026 sobre RB-26). RB-07, RB-08, RB-18, RB-19, RB-26, RB-28."""
import pytest
from bot.test_compra_bot import extraccion as extraccion_compra
from bot.test_compra_bot import item
from bot.test_labor_bot import conversar, est, extraccion  # noqa: F401
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import ordenes as op
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

FUMIGADA = "ayer fumigué el lote 1, 50 ha, con 2 litros de glifosato y medio de cletodim"
JUNTAS = ("¿Cuál es cada uno? Por ejemplo: «48 y 24»\n\n"
          "Glifosato: 48% o 66%\n"
          "Cletodim: 24% o 36%")


@pytest.fixture(autouse=True)
def campo(pool, est, modelo):  # noqa: F811
    """El glifosato (48% y 66%) y el cletodim (24% y 36%) del establecimiento, y el pedido que los nombra."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for nombre, pct in (("Glifosato", "66"), ("Cletodim", "24"), ("Cletodim", "36")):
            prod.crear_producto(conn, nombre=nombre, categoria="herbicida", unidad="l", precio_usd="6",
                                concentracion_pct=pct)
    modelo.extracciones[FUMIGADA] = fumigada({"producto": "glifosato", "dosis_ha": 2, "unidad": "l"},
                                             {"producto": "cletodim", "dosis_ha": 0.5, "unidad": "l"})
    modelo.clasificaciones[FUMIGADA] = Clasificacion("carga", [FragmentoCarga("labor", FUMIGADA)])


def fumigada(*insumos):
    return extraccion(lote="lote 1", tipo="pulverizacion", equipo="mosquito", fecha_dicha="ayer", ha=50,
                      insumos=list(insumos))


@pytest.fixture
def decir(worker, canal, enviar, est):  # noqa: F811
    return lambda *mensajes, quien="dueno": conversar(worker, canal, enviar, est["tel_" + quien], *mensajes).texto


def test_una_labor_los_pregunta_juntos_y_se_contesta_con_los_porcentajes(decir, modelo, canal):
    assert decir(FUMIGADA) == JUNTAS
    llamadas = len(modelo.llamadas)
    r = decir("66 y 24.")
    assert len(modelo.llamadas) == llamadas                         # reglas fijas, sin el modelo
    assert "- Glifosato 66%: 2 l/ha." in r and "- Cletodim 24%: 0,5 l/ha." in r
    decir("Sí")
    assert any(e.texto.startswith("Listo, cargué la labor") for e in canal.enviados)


def test_el_encargado_ve_la_misma_pregunta(decir):
    """No lleva precios: no hay nada que esconder (RB-18)."""
    assert decir(FUMIGADA, quien="encargado") == JUNTAS


def test_si_contesta_uno_solo_se_pregunta_el_que_falta(decir):
    assert decir(FUMIGADA) == JUNTAS
    assert decir("66") == "«cletodim»: ¿cuál?\n1. Cletodim 24% (US$ 6 por litro)\n2. Cletodim 36% (US$ 6 por litro)"
    r = decir("2")
    assert "- Glifosato 66%: 2 l/ha." in r and "- Cletodim 36%: 0,5 l/ha." in r


def test_un_numero_de_lista_no_elige_nada(decir, modelo):
    """La pregunta junta no está numerada: «1» no es la primera opción del primero."""
    decir(FUMIGADA)
    modelo.extracciones["1"] = {**extraccion(), "accion": "responde", "opcion": 1}
    assert decir("1") == "No entendí «1». " + JUNTAS


def test_lo_que_entiende_el_modelo_tambien_elige(decir, modelo):
    texto = "sesenta y seis y veinticuatro, y era con dron"
    decir(FUMIGADA)
    modelo.extracciones[texto] = {**extraccion(equipo="dron", insumos=[{"producto": "Glifosato 66%"},
                                                                       {"producto": "Cletodim 24%"}]),
                                  "accion": "responde"}
    r = decir(texto)
    assert modelo.preguntas[-1] == JUNTAS                            # el modelo ve lo que se preguntó
    assert "- Glifosato 66%: 2 l/ha." in r and "- Cletodim 24%: 0,5 l/ha." in r and "dron" in r
    assert r.count("\n- ") == 2                                      # no agregó otros


def test_con_uno_solo_para_elegir_sigue_la_lista_numerada(decir, modelo):
    modelo.extracciones[FUMIGADA] = fumigada({"producto": "glifosato 66", "dosis_ha": 2, "unidad": "l"},
                                             {"producto": "cletodim", "dosis_ha": 0.5, "unidad": "l"})
    assert decir(FUMIGADA).startswith("«cletodim»: ¿cuál?\n1. Cletodim 24%")


def test_un_producto_sin_varias_concentraciones_en_el_medio(decir, modelo, pool, est):  # noqa: F811
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Aceite metilado", categoria="coadyuvante", unidad="l", precio_usd="4")
    modelo.extracciones[FUMIGADA] = fumigada({"producto": "glifosato", "dosis_ha": 2, "unidad": "l"},
                                             {"producto": "aceite metilado", "dosis_ha": 1, "unidad": "l"},
                                             {"producto": "cletodim", "dosis_ha": 0.5, "unidad": "l"})
    assert decir(FUMIGADA) == JUNTAS
    r = decir("glifosato 48 y cletodim 36")
    assert all(x in r for x in ("- Glifosato 48%: 2 l/ha.", "- Aceite metilado: 1 l/ha.", "- Cletodim 36%: 0,5 l/ha."))


def test_la_dosis_que_falta_se_pregunta_despues(decir, modelo):
    modelo.extracciones[FUMIGADA] = fumigada({"producto": "glifosato", "dosis_ha": 2, "unidad": "l"},
                                             {"producto": "cletodim"})
    assert decir(FUMIGADA) == JUNTAS
    assert decir("66 y 24") == "¿Cuánto Cletodim 24% se usó? Decime la dosis por ha o el total, en litros."


def test_una_orden_los_pregunta_juntos_y_se_guarda_con_los_elegidos(decir, modelo, pool, est):  # noqa: F811
    texto = "armame la orden para el lote 1 con el mosquito: glifosato 2 y cletodim medio"
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        op.guardar_equipo(conn, "mosquito", "3000", "100")
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("orden", texto)])
    modelo.extracciones[texto] = {"lote": "lote 1", "equipo": "mosquito", "ha": 50, "insumos": [
        {"producto": "glifosato", "dosis_ha": 2}, {"producto": "cletodim", "dosis_ha": 0.5}]}
    assert decir(texto) == JUNTAS
    decir("66 y 36")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        orden, = op.listar_ordenes(conn, True)
        assert {i.producto for i in orden.insumos} == {"Glifosato 66%", "Cletodim 36%"}


def test_una_compra_los_pregunta_juntos(decir, modelo):
    texto = "compré 200 litros de glifosato y 20 de cletodim"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("compra", texto)])
    modelo.extracciones[texto] = extraccion_compra(item("glifosato", cantidad=200, unidad="l"),
                                                   item("cletodim", cantidad=20, unidad="l"))
    assert decir(texto) == JUNTAS
    assert decir("66 y 24").startswith("Compra: 200 l de Glifosato 66% y 20 l de Cletodim 24%")
