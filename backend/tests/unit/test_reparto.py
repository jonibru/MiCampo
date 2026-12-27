"""El reparto de un total en bolsas según las ha de cada lote (RF-08, RN-14): no pierde ni inventa ninguna."""
import random
from decimal import ROUND_CEILING, Decimal

from micampo.operaciones.reparto import repartir_bolsas, repartir_enteros

D = Decimal


def test_partes_enteras_segun_las_ha():
    assert repartir_enteros(270, [D(120), D(103)]) == [145, 125]
    assert repartir_enteros(10, [D(1), D(1), D(1)]) == [4, 3, 3]
    assert repartir_enteros(7, [D("33.33"), D("33.33")]) == [4, 3]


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
