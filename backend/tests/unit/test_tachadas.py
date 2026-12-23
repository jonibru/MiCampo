"""Las cuentas de la orden del plaguero (mejoras de diciembre, punto B). Los casos están en casos_tachadas.json y los
usan también los tests del panel (frontend/tests/tachadas.test.ts): el formulario tiene que mostrar lo mismo que la orden
guardada, el texto de WhatsApp y el PDF."""
import json
from decimal import Decimal as D
from pathlib import Path

import pytest
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.tachadas import calcular, resumen, titulos

CASOS = json.loads((Path(__file__).parent / "casos_tachadas.json").read_text(encoding="utf-8"))


def d(texto):
    return None if texto is None else D(texto)


@pytest.mark.parametrize("caso", CASOS, ids=[c["nombre"] for c in CASOS])
def test_tachadas(caso):
    t = calcular(D(caso["ha"]), D(caso["tanque"]), D(caso["caldo"]), [(u, D(x)) for u, x in caso["productos"]])
    assert (t.llenas, t.ha_llena, t.ha_ultima) == (caso["llenas"], d(caso["ha_llena"]), d(caso["ha_ultima"]))
    assert [(f.llena, f.ultima, f.total) for f in t.productos] == [tuple(map(d, f)) for f in caso["filas"]]
    assert (t.agua.llena, t.agua.ultima, t.agua.total) == tuple(map(d, caso["agua"]))
    assert t.agua_ha == D(caso["agua_ha"])
    assert resumen(t) == caso["resumen"]


def test_si_los_productos_superan_el_caldo_se_rechaza():
    with pytest.raises(ErrorValidacion, match="Los productos suman 12,5 litros por ha y el caldo es de 10") as e:
        calcular(D(80), D(40), D(10), [("l", D("12.5"))])
    assert (e.value.campo, e.value.codigo) == ("caldo", "caldo_chico")
    calcular(D(80), D(40), D(10), [("kg", D("12.5"))])               # los kilos no cuentan


@pytest.mark.parametrize("ha, esperado", [
    ("80", ("Tachadas 1 y 2 (cada una)", "Tachada 3")),
    ("60", ("Tachadas 1 y 2 (cada una)", None)),
    ("30", ("Tachada 1", None)),
    ("20", (None, "Tachada 1")),
    ("50", ("Tachada 1", "Tachada 2")),
    ("100", ("Tachadas 1 a 3 (cada una)", "Tachada 4")),
])
def test_titulos_de_las_columnas(ha, esperado):
    assert titulos(calcular(D(ha), D(3000), D(100), [("l", D(1))])) == esperado
