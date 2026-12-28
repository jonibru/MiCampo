"""La comparación de herramientas/probar_facturas.py, sin llamar al modelo."""
from datetime import date
from decimal import Decimal

from herramientas.probar_facturas import a_json, comparar

LEIDO = {"fecha": date(2026, 12, 1), "total": Decimal("1210000.00"), "legible": True, "emisor": "Agro",
         "renglones": [{"producto": "Urea", "cantidad": Decimal("10"), "categoria": "fertilizante"}]}


def test_iguales():
    assert a_json(LEIDO)["total"] == "1210000" and a_json(LEIDO)["fecha"] == "2026-12-01"
    assert comparar(a_json(LEIDO), {**a_json(LEIDO), "emisor": "AGRO", "legible": False}) == (6, [])


def test_dice_que_esta_mal():
    bien = a_json(LEIDO)
    bien["renglones"] = [{"producto": "Urea", "cantidad": "100"}, {"producto": "MAP", "cantidad": "1"}]
    assert comparar(a_json(LEIDO), bien) == (6, ["cantidad de renglones: leyó 1, es 2",
                                                 "renglón 1, cantidad: leyó '10', es '100'"])
