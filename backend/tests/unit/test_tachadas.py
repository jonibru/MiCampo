"""Las cuentas de la orden del plaguero (mejoras de diciembre, punto B). Los casos están en casos_tachadas.json y los
usan también los tests del panel (frontend/tests/tachadas.test.ts): el formulario tiene que mostrar lo mismo que la orden
guardada, el texto de WhatsApp y el PDF."""
import json
from decimal import Decimal as D
from pathlib import Path

import pytest
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.tachadas import MAX_TACHADAS, calcular, partes, repartir, resumen, titulos

CASOS = json.loads((Path(__file__).parent / "casos_tachadas.json").read_text(encoding="utf-8"))


def d(texto):
    return None if texto is None else D(texto)


@pytest.mark.parametrize("caso", CASOS, ids=[c["nombre"] for c in CASOS])
def test_tachadas(caso):
    t = calcular(D(caso["ha"]), d(caso["tanque"]), d(caso["caldo"]), [(p[0], *map(d, p[1:])) for p in caso["productos"]],
                 [D(x) for x in caso["tachadas"]] if "tachadas" in caso else None)
    assert (t.llenas, t.ha_llena, t.ha_ultima) == (caso["llenas"], d(caso["ha_llena"]), d(caso["ha_ultima"]))
    assert [(f.llena, f.ultima, f.total) for f in t.productos] == [tuple(map(d, f)) for f in caso["filas"]]
    assert (t.agua and (t.agua.llena, t.agua.ultima, t.agua.total)) == (caso["agua"] and tuple(map(d, caso["agua"])))
    assert t.agua_ha == d(caso["agua_ha"])
    assert t.caldo_ha == d(caso.get("caldo_ha", caso["caldo"]))
    assert resumen(t) == caso["resumen"]


def test_si_los_productos_superan_el_caldo_se_rechaza():
    with pytest.raises(ErrorValidacion, match="Los productos suman 12,5 litros por ha y el caldo es de 10") as e:
        calcular(D(80), D(40), D(10), [("l", D("12.5"))])
    assert (e.value.campo, e.value.codigo) == ("caldo", "caldo_chico")
    calcular(D(80), D(40), D(10), [("kg", D("12.5"))])               # los kilos no cuentan


@pytest.mark.parametrize("ha, esperado", [
    ("80", ["Tachadas 1 y 2 (cada una)", "Tachada 3"]),
    ("60", ["Tachadas 1 y 2 (cada una)"]),
    ("30", ["Tachada 1"]),
    ("20", ["Tachada 1"]),
    ("50", ["Tachada 1", "Tachada 2"]),
    ("100", ["Tachadas 1 a 3 (cada una)", "Tachada 4"]),
])
def test_titulos_de_las_columnas(ha, esperado):
    assert titulos(calcular(D(ha), D(3000), D(100), [("l", D(1))])) == esperado


# Las que se dicen por sus ha (31/12/2026) ------------------------------------------------------------------------------

@pytest.mark.parametrize("ha, pedidas, esperadas", [
    (110, [(2, 55)], [55, 55]),
    (100, [(2, 30), (1, 40)], [30, 30, 40]),
    (110, [(None, 50)], [50, 50, 10]),                   # «tachadas de 50»: las que entren y el resto
    (110, [(None, 55)], [55, 55]),
    (40, [(None, 55)], [40]),
    (110, [(2, None)], [55, 55]),                        # «en 2 iguales»
    (110, [(2, 50), (1, None)], [50, 50, 10]),           # «2 de 50 y el resto»
    (110, [(3, None)], [D("36.6667")] * 3),
    (110, [(3, D("36.67"))], [D("36.67")] * 3),          # lo que se redondeó al decirlo no frena
])
def test_repartir(ha, pedidas, esperadas):
    assert repartir(D(ha), [(n, None if h is None else D(h)) for n, h in pedidas]) == esperadas


@pytest.mark.parametrize("pedidas, mensaje", [
    ([(2, 50)], "Las tachadas suman 100 ha y la orden es de 110"),
    ([(3, 50)], "Las tachadas suman 150 ha y la orden es de 110"),
    ([(2, 55), (1, None)], "Las tachadas suman 110 ha y la orden es de 110"),
    ([(None, 50), (2, None)], "No queda claro"),
    ([], "No queda claro"),
    ([(0, 50)], "más que cero"),
    ([(2, 0)], "más que cero"),
    ([(None, D("0.1"))], f"hasta {MAX_TACHADAS} tachadas"),
    ([(1, 10), (1, 20), (1, 30), (1, 15), (1, 35)], "hasta 4 medidas"),
])
def test_un_reparto_que_no_cierra_se_rechaza(pedidas, mensaje):
    with pytest.raises(ErrorValidacion, match=mensaje) as e:
        repartir(D(110), [(n, None if h is None else D(h)) for n, h in pedidas])
    assert e.value.campo == "tachadas"


def test_lo_que_va_por_tachada_tiene_que_entrar_en_cada_una():
    with pytest.raises(ErrorValidacion, match="En una tachada de 1 ha los productos suman 15 litros y no entran: lleva 10") as e:
        calcular(D(41), D(100), D(10), [("l", None, D(15))])
    assert e.value.codigo == "caldo_chico"


def test_titulos_y_resumen_con_varias_medidas():
    t = calcular(D(130), None, None, [("l", D(1))], [D(50), D(20), D(50), D(10)])
    assert resumen(t) == "2 tachadas de 50 ha, 1 de 20 ha y 1 de 10 ha"
    assert titulos(t) == ["Tachadas 1 y 2 (cada una): 50 ha", "Tachada 3: 20 ha", "Tachada 4: 10 ha"]
    assert partes(t) == ["En cada tachada de 50 ha", "Tachada de 20 ha", "Tachada de 10 ha"]
    assert t.productos[0].partes == (50, 20, 10) and t.cantidad == 4


def test_productos_que_no_entran_en_el_tanque_con_esas_ha():
    with pytest.raises(ErrorValidacion, match="en una tachada de 55 ha no entran en el tanque de 100 litros") as e:
        calcular(D(110), D(100), None, [("l", D("2.5"))], [D(55), D(55)])
    assert e.value.campo == "tachadas"
