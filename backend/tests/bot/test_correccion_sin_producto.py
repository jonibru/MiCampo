"""Una cantidad o dosis sin producto, como corrección de una labor («150 litros en total»; logs del 15/12/2026, cadena
de Randap). Nunca agrega un insumo: con uno solo va a ese; con varios, se pregunta de cuál es (RB-08, RB-26).
"""
from datetime import date

import pytest
from micampo.bot.cargas import Revision
from micampo.bot.cargas.labor import Labor
from micampo.operaciones import productos as prod
from test_labor_bot import PULVERIZACION, _frases, como, conversar, est, extraccion  # noqa: F401  (fixtures)

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

DOS = "ayer pulvericé el lote 1, 50 ha, con 2 litros de glifosato y 1 litro de aceite"
TOTAL = "150 litros en total"


def insumo(producto=None, **kw):
    return {"producto": producto, "dosis_ha": None, "cantidad": None, "unidad": None, "categoria": None,
            "kg_por_bolsa": None, **kw}


@pytest.fixture(autouse=True)
def _dos_insumos(modelo, pool, est):  # noqa: F811
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Aceite metilado", categoria="coadyuvante", unidad="l", precio_usd="2")
    modelo.extracciones[DOS] = extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer", ha=50, insumos=[
        insumo("glifosato", dosis_ha=2, unidad="l"), insumo("aceite", dosis_ha=1, unidad="l")])


# Lo que puede devolver el modelo: la cantidad sin producto, un producto que nadie nombró, uno del borrador, o nada.
RESPUESTAS = {"sin producto": [insumo(cantidad=150, unidad="l")],
              "producto inventado": [insumo("Glifosato 79%", cantidad=150, unidad="l")],
              "uno del borrador": [insumo("aceite", cantidad=150, unidad="l")],
              "nada": []}


@pytest.mark.parametrize("devuelve", RESPUESTAS.values(), ids=RESPUESTAS)
def test_con_un_solo_insumo_la_cantidad_va_a_ese(worker, canal, enviar, est, modelo, devuelve):  # noqa: F811
    modelo.extracciones[TOTAL] = extraccion(insumos=devuelve)
    r = conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION, TOTAL)
    assert "- Glifosato 48%: 3 l/ha (150 l en total)." in r.texto
    assert r.texto.count("\n- ") == 1 and r.opciones == ["Sí", "Corregir", "Cancelar"]


def test_con_un_solo_insumo_la_dosis_va_a_ese(worker, canal, enviar, est, modelo):  # noqa: F811
    modelo.extracciones["eran tres litros"] = extraccion(insumos=[insumo(dosis_ha=3, unidad="l")])
    r = conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION, "eran tres litros")
    assert "- Glifosato 48%: 3 l/ha (150 l en total)." in r.texto and r.texto.count("\n- ") == 1


@pytest.mark.parametrize("devuelve", RESPUESTAS.values(), ids=RESPUESTAS)
def test_con_dos_insumos_pregunta_de_que_producto(worker, canal, enviar, est, modelo, devuelve):  # noqa: F811
    modelo.extracciones[TOTAL] = extraccion(insumos=devuelve)
    r = conversar(worker, canal, enviar, est["tel_dueno"], DOS, TOTAL)
    assert r.texto == ("150 l en total: ¿de qué producto?\n1. Glifosato 48%\n2. Aceite metilado")
    assert r.opciones is None


@pytest.mark.parametrize("respuesta", ["2", "la segunda", "el aceite", "Aceite metilado"])
def test_con_dos_insumos_se_elige_y_el_otro_no_cambia(worker, canal, enviar, est, modelo, respuesta):  # noqa: F811
    modelo.extracciones[TOTAL] = extraccion(insumos=[insumo(cantidad=150, unidad="l")])
    r = conversar(worker, canal, enviar, est["tel_dueno"], DOS, TOTAL, respuesta)
    assert "- Glifosato 48%: 2 l/ha (100 l en total)." in r.texto
    assert "- Aceite metilado: 3 l/ha (150 l en total)." in r.texto
    assert r.texto.count("\n- ") == 2


def test_la_dosis_suelta_se_pregunta_como_dosis(worker, canal, enviar, est, modelo):  # noqa: F811
    modelo.extracciones["2,5 litros por ha"] = extraccion()
    r = conversar(worker, canal, enviar, est["tel_dueno"], DOS, "2,5 litros por ha")
    assert r.texto.startswith("2,5 l/ha: ¿de qué producto?\n1. ")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "1")
    assert "- Glifosato 48%: 2,5 l/ha (125 l en total)." in r.texto


def test_la_respuesta_que_entiende_el_modelo_toma_la_cantidad_pendiente(worker, canal, enviar, est,  # noqa: F811
                                                                        modelo):
    modelo.extracciones[TOTAL] = extraccion()
    frase = "eso fue lo que le pusimos de aceite, sí"
    modelo.extracciones[frase] = extraccion(insumos=[insumo("aceite")])
    r = conversar(worker, canal, enviar, est["tel_dueno"], DOS, TOTAL, frase)
    assert "- Aceite metilado: 3 l/ha (150 l en total)." in r.texto


def test_si_dice_todas_las_cantidades_la_pendiente_no_queda(worker, canal, enviar, est, modelo):  # noqa: F811
    modelo.extracciones[TOTAL] = extraccion()
    frase = "150 de glifosato y 70 de aceite"
    modelo.extracciones[frase] = extraccion(insumos=[insumo("glifosato", cantidad=150, unidad="l"),
                                                     insumo("aceite", cantidad=70, unidad="l")])
    r = conversar(worker, canal, enviar, est["tel_dueno"], DOS, TOTAL, frase)
    assert "(150 l en total)" in r.texto and "(70 l en total)" in r.texto and "¿de qué producto?" not in r.texto


def test_un_producto_nombrado_en_la_correccion_se_sigue_agregando(worker, canal, enviar, est, modelo):  # noqa: F811
    modelo.extracciones["también 1 litro de aceite por ha"] = extraccion(
        insumos=[insumo("aceite", dosis_ha=1, unidad="l")])
    r = conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION, "también 1 litro de aceite por ha")
    assert "Glifosato 48%: 2 l/ha" in r.texto and "Aceite metilado: 1 l/ha" in r.texto


def test_sin_insumos_no_se_agrega_ninguno(worker, canal, enviar, est, modelo):  # noqa: F811
    modelo.extracciones["ayer pasé el disco en el lote 1"] = extraccion(lote="lote 1", tipo="disco", fecha_dicha="ayer")
    modelo.extracciones[TOTAL] = extraccion(insumos=[insumo("Glifosato 79%", cantidad=150, unidad="l")])
    r = conversar(worker, canal, enviar, est["tel_dueno"], "ayer pasé el disco en el lote 1", TOTAL)
    assert r.texto.startswith("No entendí «150 litros en total»")


def test_si_se_pregunto_la_dosis_de_un_producto_la_cantidad_es_de_ese():
    """«¿Cuánto Aceite se usó?» → «le pusimos dos litros»: aunque haya otro insumo, no se pregunta de cuál."""
    labor = Labor()
    datos = labor.desde_extraccion(extraccion(insumos=[insumo("glifosato", dosis_ha=2, unidad="l"),
                                                       insumo("aceite")]), date(2026, 12, 3))
    nuevos, _ = labor.corregir(datos, extraccion(insumos=[insumo(dosis_ha=2, unidad="l")]), date(2026, 12, 3),
                               texto="le pusimos dos litros", campo="insumo.1.dosis")
    assert [i["dosis_ha"] for i in nuevos["insumos"]] == ["2", "2"] and not nuevos.get("cantidad_suelta")


def test_si_se_sacan_todos_la_cantidad_pendiente_no_queda():
    labor = Labor()
    hoy = date(2026, 12, 3)
    datos = labor.desde_extraccion(extraccion(insumos=[insumo("glifosato", dosis_ha=2), insumo("aceite", dosis_ha=1)]),
                                   hoy)
    datos, _ = labor.corregir(datos, extraccion(), hoy, texto=TOTAL)
    datos, _ = labor.corregir(datos, extraccion(insumos_quitar=["aceite", "glifosato"]), hoy, texto="no se usó nada")
    assert datos["insumos"] == [] and not datos.get("cantidad_suelta")


def test_si_se_saca_un_insumo_la_cantidad_pendiente_va_al_que_queda():
    labor = Labor()
    hoy = date(2026, 12, 3)
    datos = labor.desde_extraccion(extraccion(insumos=[insumo("glifosato", dosis_ha=2), insumo("aceite", dosis_ha=1)]),
                                   hoy)
    datos, _ = labor.corregir(datos, extraccion(), hoy, texto=TOTAL)
    assert labor.pregunta(datos, Revision(falta="cantidad_suelta")).startswith("150 l en total: ¿de qué producto?")
    datos, _ = labor.corregir(datos, extraccion(insumos_quitar=["aceite"]), hoy, texto="no, el aceite no se usó")
    assert [(i["producto_dicho"], i["cantidad"], i["dosis_ha"]) for i in datos["insumos"]] == [
        ("glifosato", "150", None)]
    assert not datos.get("cantidad_suelta")
