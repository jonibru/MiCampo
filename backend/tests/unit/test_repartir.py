"""El reparto de un total según las ha de cada lote (RF-08): proporcional y sin perder ni inventar nada."""
import random
from decimal import Decimal

from micampo.operaciones.labores import repartir

D = Decimal


def test_partes_proporcionales():
    assert repartir(D(100), [D(100), D(50), D(50)], D("0.001")) == [D(50), D(25), D(25)]
    assert repartir(D(10), [D(1), D(1), D(1)], D(1)) == [D(4), D(3), D(3)]
    assert repartir(D("0.01"), [D(1), D(1)], D("0.01")) == [D("0.01"), D(0)]
    assert repartir(D(1000), [D("100"), D("50"), D("33.33")], D("0.01")) == [D("545.47"), D("272.73"), D("181.80")]


def test_siempre_suman_el_total_y_no_se_apartan_un_paso_de_lo_exacto():
    azar = random.Random(8)
    for _ in range(2000):
        paso = azar.choice([D(1), D("0.01"), D("0.001")])
        total = D(azar.randrange(0, 10**9)) * paso
        ha = [D(azar.randrange(1, 10**6)) / 100 for _ in range(azar.randrange(1, 12))]
        partes = repartir(total, ha, paso)
        assert sum(partes) == total
        for parte, h in zip(partes, ha):
            assert abs(parte - total * h / sum(ha)) < paso and parte % paso == 0 and parte >= 0
