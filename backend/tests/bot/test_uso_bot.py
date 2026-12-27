"""Cargar por WhatsApp lo que se usó del stock: silobolsas, repuestos y otros (pedido del dueño del 26/12/2026; RF-19,
RN-15, RN-32, RB-05, RB-07, RB-08, RB-10, RNF-16)."""
from datetime import date
from decimal import Decimal

import pytest
from bot.test_compra_bot import como, conversar
from db.helpers import crear_establecimiento
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.operaciones import compras, productos
from micampo.operaciones import usos as usos_op

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


def _stockear(conn, nombre, categoria, unidad, cantidad, **kw):
    p = productos.crear_producto(conn, nombre=nombre, categoria=categoria, unidad=unidad, **kw)
    compras.cargar_compra(conn, compras.preparar_compra(
        hoy=date(2026, 12, 3), fecha=date(2026, 12, 1), moneda="USD",
        items=[compras.preparar_item(0, p, None, cantidad, "10")]))
    return p


def _establecimiento(admin, pool, nombre):
    datos = crear_establecimiento(admin, nombre)
    datos["tel_dueno"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                       (datos["dueno"],)).fetchone()[0]
    return datos


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    datos = _establecimiento(admin, pool, "Bot usos")
    with como(pool, datos) as conn:
        datos["silo"] = _stockear(conn, "Silobolsa 9x75", "silobolsa", "unidad", "10")
        datos["aceite"] = _stockear(conn, "Filtro de aceite", "repuesto", "unidad", "4", tipo_repuesto="filtro",
                                    modelo="John Deere")
        datos["aire"] = _stockear(conn, "Filtro de aire", "repuesto", "unidad", "2", tipo_repuesto="filtro",
                                  modelo="John Deere")
        datos["cano"] = _stockear(conn, "Caño de riego", "otro", "m", "100")
        datos["glifo"] = _stockear(conn, "Glifosato", "herbicida", "l", "50")
    return datos


def usado(producto, cantidad=None, unidad=None):
    return {"producto": producto, "cantidad": cantidad, "unidad": unidad}


@pytest.fixture
def decir(worker, canal, enviar, modelo, est):
    def _decir(texto, *items, **kw):
        if items:
            modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("uso", texto)])
            modelo.extracciones[texto] = {"items": list(items), "fecha_dicha": None, "items_quitar": [], **kw}
        return conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    return _decir


def stock(admin, producto):
    return admin.execute("select stock from stock_producto where producto_id = %s", (producto,)).fetchone()[0]


def usos(admin, est):
    return admin.execute(
        "select producto_id, cantidad, tipo, origen, revisar, anulada_en is not null from movimiento_stock "
        "where establecimiento_id = %s and tipo in ('uso', 'uso_repuesto') order by orden", (est["est"],)).fetchall()


def test_se_uso_una_silobolsa_se_confirma_y_descuenta(decir, admin, est):
    texto = decir("se usó 1 silobolsa", usado("silobolsa", 1))
    assert texto.startswith("Uso: 1 unidad de Silobolsa 9x75 el jueves 3/12/2026.")
    assert "Quedan 9 unidades de Silobolsa 9x75." in texto and "¿La cargo?" in texto
    assert stock(admin, est["silo"]) == Decimal("10")                     # nada antes del Sí (RB-07)
    assert "Listo, cargué el uso" in decir("sí")
    assert stock(admin, est["silo"]) == Decimal("9")
    assert usos(admin, est) == [(est["silo"], Decimal("-1.000"), "uso", "bot", False, False)]


def test_si_queda_negativo_se_avisa_y_se_marca(decir, admin, est):
    texto = decir("se usaron 12 silobolsas 9x75", usado("silobolsa 9x75", 12))
    assert "Ojo: el stock de Silobolsa 9x75 queda en -2 unidades. Revisalo." in texto
    decir("sí")
    assert stock(admin, est["silo"]) == Decimal("-2")
    assert usos(admin, est)[0][4] is True


def test_el_repuesto_por_su_nombre_va_directo(decir, admin, est):
    texto = decir("cambié un filtro de aceite", usado("filtro de aceite", 1))
    assert texto.startswith("Uso: 1 unidad de Filtro de aceite (John Deere)")
    decir("sí")
    assert (stock(admin, est["aceite"]), stock(admin, est["aire"])) == (Decimal("3"), Decimal("2"))
    assert usos(admin, est)[0][2] == "uso_repuesto"


def test_con_duda_pregunta_cual(decir, admin, est):
    pregunta = decir("cambié 2 filtros", usado("filtros", 2))
    assert pregunta.startswith("«filtros»: ¿cuál se usó?\n1. Filtro de aceite (John Deere)\n2. Filtro de aire")
    assert "3. Ninguno de estos" in pregunta
    assert decir("2").startswith("Uso: 2 unidades de Filtro de aire (John Deere)")
    decir("sí")
    assert (stock(admin, est["aceite"]), stock(admin, est["aire"])) == (Decimal("4"), Decimal("0"))


def test_otra_medida_no_se_toma_sola(decir, admin, est):
    pregunta = decir("se usó 1 silobolsa 9x60", usado("silobolsa 9x60", 1))
    assert "¿cuál se usó?" in pregunta and "1. Silobolsa 9x75" in pregunta
    assert "No tenés «silobolsa 9x60»" in decir("ninguno")
    assert usos(admin, est) == []


@pytest.mark.parametrize("dicho,mensaje", [
    ("paragolpes", "No tenés «paragolpes» entre las silobolsas, repuestos y otros."),
    ("glifosato", "Ese producto se usa en una labor"),
])
def test_lo_que_no_va_no_se_crea_ni_se_descuenta(decir, admin, est, dicho, mensaje):
    antes = admin.execute("select count(*) from producto where establecimiento_id = %s", (est["est"],)).fetchone()
    assert mensaje in decir(f"usamos 1 {dicho}", usado(dicho, 1))
    assert usos(admin, est) == []
    assert admin.execute("select count(*) from producto where establecimiento_id = %s",
                         (est["est"],)).fetchone() == antes


def test_falta_la_cantidad_y_otra_unidad_se_preguntan(decir, admin, est):
    assert decir("usamos caño de riego", usado("caño de riego")) == "¿Cuántos metros de Caño de riego se usaron?"
    assert decir("30").startswith("Uso: 30 metros de Caño de riego")
    decir("cancelar")
    pregunta = decir("usamos 5 litros de caño", usado("caño de riego", 5, "l"))
    assert pregunta.startswith("Caño de riego se cuenta en metros.")
    decir("cancelar")
    assert stock(admin, est["cano"]) == Decimal("100")


def test_varios_en_un_mensaje_son_un_uso_por_producto(decir, admin, est):
    texto = decir("usé 1 silobolsa y 20 metros de caño de riego",
                  usado("silobolsa", 1), usado("caño de riego", 20, "m"))
    assert "1. Uso: 1 unidad de Silobolsa 9x75" in texto and "2. Uso: 20 metros de Caño de riego" in texto
    decir("sí")
    assert (stock(admin, est["silo"]), stock(admin, est["cano"])) == (Decimal("9"), Decimal("80"))
    assert len(usos(admin, est)) == 2


def test_el_mismo_producto_dos_veces_avisa_con_el_total(decir, est):
    texto = decir("usé 6 silobolsas y otras 6 silobolsas", usado("silobolsas", 6), usado("silobolsas", 6))
    assert texto.startswith("Uso: 12 unidades de Silobolsa 9x75")
    assert "queda en -2 unidades" in texto


def test_se_corrige_antes_del_si(decir, admin, est, modelo):
    decir("se usó 1 silobolsa", usado("silobolsa", 1))
    modelo.extracciones["fueron 3"] = {"items": [usado("", 3)], "fecha_dicha": None, "items_quitar": []}
    assert decir("fueron 3").count("3 unidades de Silobolsa 9x75") == 1
    decir("sí")
    assert stock(admin, est["silo"]) == Decimal("7")


def test_deshacer_devuelve_el_stock(decir, admin, est):
    decir("se usó 1 silobolsa", usado("silobolsa", 1))
    decir("sí")
    assert "uso" in decir("deshacer").lower()
    decir("sí")
    assert stock(admin, est["silo"]) == Decimal("10")
    assert usos(admin, est)[0][5] is True


def test_no_se_usa_el_stock_de_otro_establecimiento(worker, canal, enviar, modelo, admin, pool, est):
    otro = _establecimiento(admin, pool, "Bot usos ajeno")
    texto = "se usó 1 silobolsa"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("uso", texto)])
    modelo.extracciones[texto] = {"items": [usado("silobolsa", 1)], "fecha_dicha": None, "items_quitar": []}
    respuesta = conversar(worker, canal, enviar, otro["tel_dueno"], texto).texto
    assert "No tenés «silobolsa»" in respuesta and "9x75" not in respuesta
    assert stock(admin, est["silo"]) == Decimal("10")


# Segunda revisión (26/12/2026) ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("respuesta", ["5 kilos", "5 kg", "son 5 litros", "5 unidades"])
def test_la_respuesta_en_otra_unidad_no_se_toma_como_metros(decir, admin, est, respuesta):
    decir("usamos caño de riego", usado("caño de riego"))
    assert decir(respuesta) == ("Caño de riego se cuenta en metros. ¿Cuántos metros de Caño de riego se usaron?")
    assert decir("5 metros").startswith("Uso: 5 metros de Caño de riego")


def test_xl_y_xls_son_dos_modelos(decir, pool, est):
    with como(pool, est) as conn:
        _stockear(conn, "Paragolpes", "repuesto", "unidad", "1", tipo_repuesto="otro", modelo="Ranger XLS")
    assert "¿cuál se usó?" in decir("usé 1 paragolpes Ranger XL", usado("paragolpes Ranger XL", 1))


def test_dos_iguales_de_distinto_tipo_se_preguntan_y_se_distinguen(decir, pool, admin, est):
    with como(pool, est) as conn:
        uno, dos = (conn.execute(
            "insert into producto (establecimiento_id, nombre, categoria, unidad, tipo_repuesto, modelo) values "
            "(app.establecimiento_id(), 'Kit', 'repuesto', 'unidad', %s, 'Hilux') returning id", (t,)).fetchone()[0]
            for t in ("filtro", "correa"))
    pregunta = decir("usé 1 kit Hilux", usado("kit Hilux", 1))
    assert "Kit (Hilux), filtro" in pregunta and "Kit (Hilux), correa" in pregunta
    decir("la correa")
    decir("sí")
    assert stock(admin, dos) == -1


def test_si_el_stock_cambio_antes_del_si_se_avisa_el_negativo(decir, pool, admin, est):
    """RN-32: el aviso sale del stock que quedó, no del que había al preguntar."""
    assert "Ojo" not in decir("se usaron 8 silobolsas 9x75", usado("silobolsa 9x75", 8))
    with como(pool, est) as conn:
        usos_op.cargar_uso(conn, usos_op.preparar_uso(hoy=date(2026, 12, 3), fecha=date(2026, 12, 3),
                                                     producto_id=est["silo"], cantidad="5"))
    assert "Ojo: el stock de Silobolsa 9x75 queda en -3 unidades. Revisalo." in decir("sí")


def test_en_grupo_tambien_se_avisa_el_negativo_al_cargar(decir, pool, admin, est):
    decir("usé 8 silobolsas y 1 filtro de aire", usado("silobolsa 9x75", 8), usado("filtro de aire", 1))
    with como(pool, est) as conn:
        usos_op.cargar_uso(conn, usos_op.preparar_uso(hoy=date(2026, 12, 3), fecha=date(2026, 12, 3),
                                                     producto_id=est["silo"], cantidad="5"))
    texto = decir("sí")
    assert "Ojo: el stock de Silobolsa 9x75 queda en -3 unidades. Revisalo." in texto
    assert texto.count("Ojo") == 1
