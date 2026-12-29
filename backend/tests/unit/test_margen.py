"""Las cuentas de la calculadora de margen (mejoras de diciembre, punto 2). Los casos están en casos_margen.json y los usan
también los tests del panel (frontend/tests/margen.test.ts): mientras se escribe se ve lo mismo que contesta el bot."""
import json
from decimal import Decimal as D
from pathlib import Path

import pytest
from micampo.operaciones.margen import Cuenta, kilos_para_pagar

CASOS = json.loads((Path(__file__).parent / "casos_margen.json").read_text(encoding="utf-8"))


def d(texto):
    return None if texto is None else D(texto)


def nombres(casos):
    return [c["nombre"] for c in casos]


def cuenta(caso):
    return Cuenta(precio_t=D(caso["precio"]), flete_t=D(caso["flete"]), gastos_ha=D(caso["gastos"]),
                  cosecha_ha=D(caso["cosecha"]), campo=caso["campo"], alquiler=d(caso["alquiler"]))


@pytest.mark.parametrize("caso", CASOS["margenes"], ids=nombres(CASOS["margenes"]))
def test_margen(caso):
    c = cuenta(caso)
    assert [c.por_ha(D(r)) for r in caso["rindes"]] == [D(x) for x in caso["por_ha"]]
    assert [c.del_lote(D(r), D(caso["ha"])) for r in caso["rindes"]] == [D(x) for x in caso["lote"]]
    assert c.para_no_perder() == d(caso["para_no_perder"])


@pytest.mark.parametrize("caso", CASOS["margenes"], ids=nombres(CASOS["margenes"]))
def test_las_partes_llegan_al_mismo_margen(caso):
    """Lo que entra menos cada costo es lo que queda, con los tres tipos de alquiler."""
    c, ha = cuenta(caso), D(caso["ha"])
    for r in map(D, caso["rindes"]):
        p = c.partes(r, ha)
        assert p.queda == c.del_lote(r, ha)
        assert abs(p.entra - p.flete - p.alquiler - p.gastos - p.cosecha - p.queda) <= D("0.03")      # los redondeos


@pytest.mark.parametrize("caso", CASOS["para_pagar"], ids=nombres(CASOS["para_pagar"]))
def test_kilos_para_pagar_una_labor(caso):
    assert kilos_para_pagar(D(caso["costo"]), D(caso["precio"]), D(caso["flete"]), d(caso["alquiler_pct"])) == d(caso["kg"])


def test_los_kilos_que_paga_una_labor_son_los_que_sube_el_equilibrio():
    """Las dos cuentas dicen lo mismo: sumar una labor de US$ 98 sube el rinde para no perder en 400 kg."""
    antes = Cuenta(D(300), D(55), D(196), D(49), "alquilado_kg", D(400))
    despues = Cuenta(D(300), D(55), D(196) + D(98), D(49), "alquilado_kg", D(400))
    assert despues.para_no_perder() - antes.para_no_perder() == kilos_para_pagar(D(98), D(300), D(55)) == 400
