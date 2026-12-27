"""Comprar silobolsas, repuestos y otros por WhatsApp (pedido del 26/12/2026; RF-04, RF-19, RN-14, RB-08, RB-26,
RB-28, RNF-16)."""
from decimal import Decimal

import pytest
from bot.test_compra_bot import como, conversar, extraccion, item
from db.helpers import crear_establecimiento
from micampo.bot.modelo import Clasificacion
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture
def est(admin, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Bot insumos por unidad")
    datos["tel_dueno"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                       (datos["dueno"],)).fetchone()[0]
    return datos


@pytest.fixture
def decir(worker, canal, enviar, modelo, est):
    """Manda un mensaje (con lo que el modelo extraería de él, si es una carga) y devuelve la respuesta."""
    def _decir(texto, *items, tel=None, **kw):
        if items:
            modelo.extracciones[texto] = extraccion(*items, **kw)
        return conversar(worker, canal, enviar, tel or est["tel_dueno"], texto).texto
    return _decir


def productos(admin, est):
    return {f[0]: f[1:] for f in admin.execute(
        "select p.nombre, p.categoria, p.unidad, p.tipo_repuesto, p.modelo, p.rodado, coalesce(s.stock, 0) "
        "from producto p left join stock_producto s on s.producto_id = p.id where p.establecimiento_id = %s",
        (est["est"],)).fetchall()}


def test_silobolsas_van_por_unidad_sin_preguntar(decir, admin, est):
    texto = decir("compré 20 silobolsas a 150 dólares cada una",
                  item("silobolsas", cantidad=20, unidad="unidad", precio=150, precio_por="unidad",
                       categoria="silobolsa"), moneda="USD")
    assert "- Silobolsas: a US$ 150 la unidad; producto nuevo: silobolsa, por unidad" in texto
    assert "Total: US$ 3.000." in texto
    decir("sí")
    assert productos(admin, est)["Silobolsas"] == ("silobolsa", "unidad", None, None, None, Decimal("20.000"))


def test_la_categoria_silobolsa_sale_del_nombre_y_la_compra_siguiente_suma_al_mismo(decir, admin, est):
    decir("compré 5 silo bolsas", item("silo bolsas", cantidad=5))
    decir("sí")
    decir("compré 3 silo bolsas más", item("silo bolsas", cantidad=3, unidad="unidad"))
    decir("sí")
    assert [(v[0], v[-1]) for v in productos(admin, est).values()] == [("silobolsa", Decimal("8.000"))]


def test_un_repuesto_nuevo_pide_el_modelo(decir, admin, est):
    pregunta = decir("compré 2 filtros de aceite", item("filtro de aceite", cantidad=2, categoria="repuesto"))
    assert pregunta == ("¿De qué modelo o para qué máquina es «Filtro de aceite»? Por ejemplo: «John Deere 5075».")
    texto = decir("para el John Deere 5075")
    assert "producto nuevo: repuesto (filtro), modelo John Deere 5075, por unidad" in texto
    decir("sí")
    assert productos(admin, est)["Filtro de aceite"] == (
        "repuesto", "unidad", "filtro", "John Deere 5075", None, Decimal("2.000"))


def test_una_cubierta_pide_tambien_el_rodado(decir, admin, est):
    decir("compré 2 cubiertas traseras", item("cubierta trasera", cantidad=2, categoria="repuesto"))
    assert decir("John Deere 5075") == "¿Qué rodado es «Cubierta trasera»? Por ejemplo: «18.4-34»."
    decir("18.4-34")
    decir("sí")
    assert productos(admin, est)["Cubierta trasera"] == (
        "repuesto", "unidad", "cubierta", "John Deere 5075", "18.4-34", Decimal("2.000"))


def test_otro_sin_unidad_dicha_pregunta_en_que_se_mide(decir, admin, est):
    texto = decir("compré 1 paragolpes Hilux", item("paragolpes Hilux", cantidad=1, categoria="otro"))
    assert texto.startswith("¿«Paragolpes Hilux» se mide en litros, en kilos, por unidad o en metros?")
    assert "3. Unidades" in texto and "4. Metros" in texto
    assert "producto nuevo: otro, por unidad" in decir("3")
    decir("sí")
    assert productos(admin, est)["Paragolpes Hilux"][:2] == ("otro", "unidad")


@pytest.mark.parametrize("respuesta", ["4", "en metros"])
def test_otro_en_metros(decir, admin, est, respuesta):
    decir("compré 30 de caño", item("caño de riego", cantidad=30, categoria="otro"))
    texto = decir(respuesta)
    assert texto.startswith("Compra: 30 m de Caño de riego")
    assert "producto nuevo: otro, en metros" in texto
    decir("sí")
    assert productos(admin, est)["Caño de riego"][:2] == ("otro", "m")


def test_metros_dichos_no_preguntan(decir, admin, est):
    texto = decir("compré 100 metros de alambre", item("alambre", cantidad=100, unidad="m", categoria="otro"))
    assert texto.startswith("Compra: 100 m de Alambre")
    decir("sí")
    assert productos(admin, est)["Alambre"] == ("otro", "m", None, None, None, Decimal("100.000"))


def test_al_repetir_se_dice_que_se_suma(decir, admin, est):
    decir("compré 2 espejos", item("espejo isuzu", cantidad=2, unidad="unidad", categoria="otro"))
    decir("sí")
    texto = decir("compré 1 espejo", item("Espejos Isuzu", cantidad=1, unidad="unidad", categoria="otro"))
    assert texto.startswith("Compra: 1 unidad de Espejo isuzu el")
    assert "producto nuevo" not in texto
    decir("sí")
    assert productos(admin, est)["Espejo isuzu"][-1] == Decimal("3.000")


def test_otro_en_kilos_no_pregunta(decir, admin, est):
    texto = decir("compré 500 kilos de arena", item("arena", cantidad=500, unidad="kg", categoria="otro"))
    assert "producto nuevo: otro, en kilos" in texto
    decir("sí")
    assert productos(admin, est)["Arena"] == ("otro", "kg", None, None, None, Decimal("500.000"))


def test_al_elegir_la_categoria_estan_silobolsas_repuestos_y_otros(decir):
    texto = decir("compré 3 zqcosa", item("zqcosa", cantidad=3))
    assert "Silobolsas" in texto and "Repuestos" in texto and "Otros" in texto
    assert decir("silobolsas").startswith("Compra: 3 unidades de Zqcosa")


def test_un_repuesto_de_otra_maquina_no_se_toma_solo(decir, pool, admin, est):
    """RB-26: hay un filtro del John Deere; el del Massey puede ser otro."""
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Filtro de aceite", categoria="repuesto", unidad="unidad",
                            tipo_repuesto="filtro", modelo="John Deere 5075")
    texto = decir("compré un filtro de aceite para el Massey",
                  item("filtro de aceite Massey", cantidad=1, categoria="repuesto"))
    assert "1. Filtro de aceite (John Deere 5075)" in texto and "Ninguno, crearlo nuevo" in texto
    texto = decir("1")
    assert texto.startswith("Compra: 1 unidad de Filtro de aceite")
    decir("sí")
    assert productos(admin, est)["Filtro de aceite"][-1] == Decimal("1.000")


def test_cuantas_silobolsas_tengo_dice_las_vacias(decir, worker, canal, enviar, modelo, est):
    decir("compré 20 silobolsas", item("silobolsas", cantidad=20, unidad="unidad", categoria="silobolsa"))
    decir("sí")

    def consultar(texto, eleccion):
        modelo.consultas[texto] = eleccion
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        return conversar(worker, canal, enviar, est["tel_dueno"], texto).texto

    assert consultar("¿qué silobolsas tengo?", {"consulta": "silobolsas"}) == (
        "No tenés silobolsas cargadas.\nSin usar, en el stock de insumos:\n- Silobolsas: 20 unidades")
    assert "20 unidades" in consultar("¿cuántas silobolsas vacías me quedan?",
                                      {"consulta": "stock", "producto": "silobolsas"})


def test_no_usa_las_silobolsas_de_otro_establecimiento(decir, pool, admin, est):
    """RNF-16."""
    otro = crear_establecimiento(admin, "Otro bot insumos")
    with como(pool, otro) as conn:
        prod.crear_producto(conn, nombre="Silobolsas", categoria="silobolsa", unidad="unidad")
    texto = decir("compré 2 silobolsas", item("silobolsas", cantidad=2, unidad="unidad", categoria="silobolsa"))
    assert "producto nuevo: silobolsa, por unidad" in texto
    decir("sí")
    assert productos(admin, est)["Silobolsas"][-1] == Decimal("2.000")
    assert productos(admin, otro)["Silobolsas"][-1] == 0


# Revisión cruzada (26/12/2026): medidas, modelo o vehículo distintos son otro producto ----------------------------

@pytest.mark.parametrize("que_hay,categoria,dicho", [
    ("Silobolsa 9x60", "silobolsa", "silobolsa 9x75"),
    ("Paragolpes Hilux", "otro", "paragolpes Ranger"),
])
def test_algo_parecido_no_se_toma_solo(decir, pool, admin, est, que_hay, categoria, dicho):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre=que_hay, categoria=categoria, unidad="unidad")
    texto = decir(f"compré 1 {dicho}", item(dicho, cantidad=1, unidad="unidad", categoria=categoria))
    assert f"1. {que_hay}" in texto and "Ninguno, crearlo nuevo" in texto
    assert "producto nuevo" in decir("2")
    decir("sí")
    assert {n: v[-1] for n, v in productos(admin, est).items()} == {que_hay: 0, dicho[0].upper() + dicho[1:]: 1}


@pytest.mark.parametrize("que_hay,dicho", [("Espejo Isuzu", "espejos isuzu"), ("Espejos Isuzu", "espejo ISUZU"),
                                           ("Bulón cónico", "bulones conicos")])
def test_el_mismo_en_plural_o_sin_tildes_se_suma_a_su_fila(decir, pool, admin, est, que_hay, dicho):
    """Decisión 4 del dueño (26/12/2026)."""
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre=que_hay, categoria="otro", unidad="unidad")
    texto = decir(f"compré 2 {dicho}", item(dicho, cantidad=2, unidad="unidad", categoria="otro"))
    assert texto.startswith(f"Compra: 2 unidades de {que_hay}")
    decir("sí")
    assert [(n, v[-1]) for n, v in productos(admin, est).items()] == [(que_hay, 2)]
