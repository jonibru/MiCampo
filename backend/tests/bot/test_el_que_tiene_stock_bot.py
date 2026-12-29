"""Varios productos que solo cambian en la concentración y uno solo con stock: el bot usa ese sin preguntar (RB-26, decisión del
29/12/2026). La confirmación lo dice, y se puede cambiar."""
from decimal import Decimal

import pytest
from bot.test_compra_bot import extraccion as extraccion_compra
from bot.test_compra_bot import item
from bot.test_consulta_stock import ajustar
from bot.test_labor_bot import conversar, est  # noqa: F401
from bot.test_varias_concentraciones_bot import fumigada
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import ordenes as op
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

FUMIGADA = "ayer fumigué el lote 1, 50 ha, con 2 litros de glifosato"
ES_EL_QUE_HAY = "- Glifosato 66%: 2 l/ha. Es el que tiene stock."


@pytest.fixture
def ids(pool, est):  # noqa: F811
    """Glifosato 66% y 69% en litros y 79% en kilos; el 48% está solo en el catálogo."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        return {pct: prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad=unidad, precio_usd="6",
                                         concentracion_pct=pct) for pct, unidad in (("66", "l"), ("69", "l"), ("79", "kg"))}


@pytest.fixture
def stock(admin, est, ids):  # noqa: F811
    return lambda **cuanto: [ajustar(admin, est, ids[k[1:]], Decimal(v)) for k, v in cuanto.items()]


@pytest.fixture
def decir(worker, canal, enviar, est, modelo, ids):  # noqa: F811
    def _decir(texto, *insumos, quien="dueno"):
        if insumos:
            modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", texto)])
            modelo.extracciones[texto] = fumigada(*insumos)
        return conversar(worker, canal, enviar, est["tel_" + quien], texto).texto
    return _decir


def glifo(**datos):
    return {"producto": "glifosato", "dosis_ha": 2, "unidad": "l", **datos}


@pytest.mark.parametrize("quien", ["dueno", "encargado"])
def test_usa_el_unico_que_tiene_stock(decir, stock, quien):
    stock(p66=200)
    assert ES_EL_QUE_HAY in decir(FUMIGADA, glifo(), quien=quien)


def test_se_carga_con_ese_y_baja_su_stock(decir, stock, ids, pool, est):  # noqa: F811
    stock(p66=200)
    decir(FUMIGADA, glifo())
    decir("sí")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        quedan = {e.producto_id: s for e, s in prod.listar_productos(conn)}
    assert [quedan[ids[p]] for p in ("66", "69", "79")] == [100, 0, 0]


@pytest.mark.parametrize("hay", [{}, {"p66": 200, "p69": 5}, {"p66": -20}])
def test_sin_stock_o_con_mas_de_uno_pregunta(decir, stock, hay):
    stock(**hay)
    assert decir(FUMIGADA, glifo()).startswith("«glifosato»: ¿cuál?\n1. ")


def test_el_negativo_no_cuenta(decir, stock):
    stock(p66=200, p69=-20)
    assert ES_EL_QUE_HAY in decir(FUMIGADA, glifo())


def test_la_concentracion_dicha_manda(decir, stock):
    """La que se dijo, aunque no tenga stock; y una que no está se pregunta."""
    stock(p66=200)
    r = decir(FUMIGADA, glifo(producto="glifosato 69"))
    assert "- Glifosato 69%: 2 l/ha." in r and "tiene stock" not in r
    decir("cancelar")
    assert decir(FUMIGADA + " al 80", glifo(producto="glifosato 80%")).startswith("«glifosato 80%»: ¿cuál?")


def test_si_no_va_en_la_unidad_dicha_pregunta(decir, stock):
    """«2 litros» no puede ser el 79%, que va en kilos."""
    stock(p79=200)
    assert decir(FUMIGADA, glifo()).startswith("«glifosato»: ¿cuál?")


def test_productos_distintos_se_preguntan(decir, stock, admin, est, pool):  # noqa: F811
    """Dos aceites no son el mismo producto con otra concentración."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        aceites = [prod.crear_producto(conn, nombre=n, categoria="coadyuvante", unidad="l", precio_usd="4")
                   for n in ("Aceite metilado", "Aceite mineral")]
    ajustar(admin, est, aceites[0], 100)
    assert decir("con aceite", glifo(producto="aceite")).startswith("«aceite»: ¿cuál?")


def test_se_puede_cambiar_despues(decir, stock, modelo):
    stock(p66=200)
    decir(FUMIGADA, glifo())
    modelo.extracciones["era glifosato al 69%"] = {**fumigada({"producto": "glifosato 69%"}), "accion": "corregir"}
    r = decir("era glifosato al 69%")
    assert "- Glifosato 69%: 2 l/ha." in r and "tiene stock" not in r


def test_no_se_pregunta_junto_con_otro(decir, stock, pool, est):  # noqa: F811
    """El glifosato ya está resuelto: solo se pregunta el cletodim."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for pct in ("24", "36"):
            prod.crear_producto(conn, nombre="Cletodim", categoria="herbicida", unidad="l", precio_usd="6", concentracion_pct=pct)
    stock(p66=200)
    assert decir("con los dos", glifo(), glifo(producto="cletodim", dosis_ha=0.5)).startswith("«cletodim»: ¿cuál?")
    r = decir("1")
    assert ES_EL_QUE_HAY in r and "- Cletodim 24%: 0,5 l/ha.\n" in r


def test_en_una_compra_se_sigue_preguntando(decir, stock, modelo):
    """Se compra también lo que no hay."""
    stock(p66=200)
    texto = "compré 200 litros de glifosato"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("compra", texto)])
    modelo.extracciones[texto] = extraccion_compra(item("glifosato", cantidad=200, unidad="l"))
    assert decir(texto).startswith("«glifosato»: ¿cuál?")


def test_en_una_orden_tambien(decir, stock, modelo, pool, est):  # noqa: F811
    stock(p66=200)
    texto = "armame la orden para el lote 1 con el mosquito: glifosato 2"
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        op.guardar_equipo(conn, "mosquito", "3000", "100")
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("orden", texto)])
    modelo.extracciones[texto] = {"lote": "lote 1", "equipo": "mosquito", "ha": 50,
                                  "insumos": [{"producto": "glifosato", "dosis_ha": 2}]}
    assert "Puse Glifosato 66%, que es el que tiene stock. Si es otro, decime cuál." in decir(texto)
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        orden, = op.listar_ordenes(conn, True)
        assert [i.producto for i in orden.insumos] == ["Glifosato 66%"]


@pytest.fixture
def corregir(decir, modelo):
    """Corrige la última carga ya hecha."""
    def _corregir(texto, *insumos):
        modelo.clasificaciones[texto] = Clasificacion("modificar", [])
        modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
        modelo.extracciones[texto] = {"insumos": list(insumos), "accion": "corregir"}
        return decir(texto)
    return _corregir


@pytest.fixture
def atrazina(pool, est):  # noqa: F811
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        op.guardar_equipo(conn, "mosquito", "3000", "100")
        prod.crear_producto(conn, nombre="Atrazina", categoria="herbicida", unidad="l", precio_usd="5")
    return {"producto": "atrazina", "dosis_ha": 2, "unidad": "l"}


def test_al_corregir_una_orden_se_dice_una_sola_vez(decir, corregir, stock, modelo, atrazina, pool, est):  # noqa: F811
    """La orden corregida sale sin pedir el Sí: si se le agrega uno elegido por stock, se dice. En la corrección siguiente, ya no."""
    stock(p66=200)
    texto = "armame la orden para el lote 1 con el mosquito: atrazina 2"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("orden", texto)])
    modelo.extracciones[texto] = {"lote": "lote 1", "equipo": "mosquito", "ha": 50, "insumos": [atrazina]}
    assert "tiene stock" not in decir(texto)
    r = corregir("agregale glifosato, 2 litros", glifo())
    assert "Reemplaza a la Orden 001" in r and "Puse Glifosato 66%, que es el que tiene stock." in r
    r = corregir("la atrazina era 3", {**atrazina, "dosis_ha": 3})
    assert "Reemplaza a la Orden 002" in r and "tiene stock" not in r
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        orden = next(o for o in op.listar_ordenes(conn, True) if o.nombre == "Orden 003")
        assert {i.producto: i.dosis_ha for i in orden.insumos} == {"Atrazina": 3, "Glifosato 66%": 2}


def test_al_corregir_una_labor_se_dice_en_el_que_se_agrega(decir, corregir, stock, atrazina):
    stock(p66=200)
    decir("con atrazina", atrazina)
    decir("sí")
    assert "- Glifosato 66%: nada → 2 l/ha. Es el que tiene stock.\n" in corregir("me faltó el glifosato, 2 litros", glifo())
    decir("sí")
    r = corregir("el glifosato era 3", glifo(dosis_ha=3))
    assert "- Glifosato 66%: 2 l/ha → 3 l/ha\n" in r and "tiene stock" not in r
