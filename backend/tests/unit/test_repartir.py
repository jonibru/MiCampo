"""El reparto de un total según las ha de cada lote (RF-08): proporcional y sin perder ni inventar nada."""
import random
from decimal import ROUND_CEILING, Decimal

from micampo.operaciones.reparto import cuanto_por_bolsa, repartir, repartir_bolsas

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


def test_270_bolsas_en_120_y_103_ha():
    assert repartir(D(270), [D(120), D(103)], D(1)) == [D(145), D(125)]


def test_el_peso_por_bolsa_va_con_los_decimales_de_la_base():
    assert cuanto_por_bolsa("kg", D("40.004"), None) == D(40) and cuanto_por_bolsa("kg", D("40.005"), None) == D("40.01")
    assert cuanto_por_bolsa("kg", D("0.004"), None) is None and cuanto_por_bolsa("semilla", D(40), None) is None
    assert cuanto_por_bolsa("semilla", D(40), 80000) == 80000 and cuanto_por_bolsa("bolsa", None, None) == 1


def test_en_kilos_la_bolsa_que_no_se_completa_es_de_un_solo_lote():
    assert repartir_bolsas(D(10790), D(40), [D(120), D(103)]) == [D(5790), D(5000)]


def test_si_no_alcanza_para_una_bolsa_por_lote():
    assert repartir_bolsas(D(1), D(1), [D(120), D(103)]) is None
    assert repartir_bolsas(D(2), D(1), [D(1000), D(1)]) is None


def test_siempre_suma_lo_dicho_y_descuenta_las_bolsas_de_un_solo_lote():
    azar = random.Random(8)
    repartidos = 0
    for _ in range(3000):
        por_bolsa = azar.choice([D(1), D(40), D("22.5"), D(80000), D(30)])
        cantidad = D(azar.randrange(1, 10**6)) / 10 * (1000 if por_bolsa == 80000 else 1)
        ha = [D(azar.randrange(100, 10**5)) / 100 for _ in range(azar.randrange(1, 9))]
        partes = repartir_bolsas(cantidad, por_bolsa, ha)
        if partes is None:
            continue
        repartidos += 1
        # Lo que hace la base con cada labor: a bolsas, con 3 decimales, y para arriba.
        def en_bolsas(x):
            return round(x / por_bolsa, 3).to_integral_value(ROUND_CEILING)
        assert sum(partes) == cantidad and sum(map(en_bolsas, partes)) == en_bolsas(cantidad)
    assert repartidos > 2000
