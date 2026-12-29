"""Facturas por foto o PDF: borrador, confirmación, avisos, repetidas y lo que no se puede leer (pedido del 28/12/2026).

RB-02, RB-03, RB-07, RB-18, RB-22; RF-04; RNF-12, RNF-16.
"""
from decimal import Decimal

import facturas
import psycopg
import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.canal import AudioMuyGrande
from micampo.bot.modelo import Clasificacion, ErrorModelo
from micampo.bot.worker import Worker
from micampo.db import transaccion
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


class AlmacenFalso:
    def __init__(self):
        self.guardados = {}

    def guardar(self, ruta, datos, tipo_mime):
        self.guardados[ruta] = (datos, tipo_mime)


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Bot facturas")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48")
    return datos


@pytest.fixture
def almacen():
    return AlmacenFalso()


@pytest.fixture
def worker(pool, canal, modelo, reloj, almacen):
    canal.archivo = facturas.foto(facturas.enlace_qr()), "image/jpeg"
    canal.descargar_media = lambda media_id: canal.archivo
    modelo.documento = facturas.leida()
    return Worker(pool, canal, modelo, reloj, almacen_documentos=almacen)


@pytest.fixture
def mandar(worker, enviar, canal):
    def _mandar(tel, nota=None, media="foto-1"):
        m = enviar(tel, nota, tipo="documento", media_id=media)
        worker.procesar_todo()
        return m
    return _mandar


def decir(worker, enviar, tel, texto):
    enviar(tel, texto)
    worker.procesar_todo()


def compras(admin, est):
    return admin.execute("select comprobante, proveedor_cuit, proveedor, moneda, fecha::text, monto_ars, mensaje_id "
                         "from compra where establecimiento_id = %s and anulada_en is null order by creado_en",
                         (est["est"],)).fetchall()


def originales(admin, est):
    """El original en pesos de cada compra (RN-01), con las anuladas, en orden."""
    return admin.execute("select moneda, total_usd, monto_original_ars, tipo_cambio_original, tipo_cambio_original_fuente, "
                         "anulada_en is not null from compra where establecimiento_id = %s order by creado_en",
                         (est["est"],)).fetchall()


def mensaje(admin, m):
    return admin.execute("select estado, transcripcion, ruta_audio, costo_usd, error from mensaje_bot where id = %s",
                         (m,)).fetchone()


def pasos(admin, m):
    return [r[0] for r in admin.execute("select paso from evento_bot where mensaje_id = %s order by creado_en", (m,))]


def test_la_factura_arma_el_borrador_y_se_carga_con_el_si(worker, canal, admin, enviar, est, mandar, almacen):
    m = mandar(est["tel_dueno"])
    pregunta = canal.ultimo()
    assert pregunta.texto == (
        "Compra: 200 l de Glifosato 48% el martes 1/12/2026.\n"
        "- Glifosato 48%: $ 1.000.000 en total; el precio de referencia pasa de US$ 4 a US$ 5.\n"
        "Proveedor: Agro Prueba SA.\n"
        "Factura A 0003-00012345, CUIT 30-50001091-2. Total del papel, con impuestos: $ 1.210.000.\n"
        "Total: $ 1.000.000 (US$ 1.000).\n"
        "¿La cargo? Si algo está mal, decime qué cambia.")
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert compras(admin, est) == []                                    # RB-07: nada sin el Sí

    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert compras(admin, est) == [("A 0003-00012345", facturas.CUIT, "Agro Prueba SA", "ARS", "2026-12-01",
                                    Decimal("1000000.00"), m)]
    estado, transcripcion, ruta, costo, _ = mensaje(admin, m)
    assert estado == "ejecutado" and transcripcion.startswith("[factura] · A 0003-00012345") and costo > 0
    assert ruta == f"{est['est']}/2026/12/{m}.jpg" and list(almacen.guardados) == [ruta]
    assert {"documento_descargado", "documento_leido", "borrador", "confirmado"} <= set(pasos(admin, m))


def test_en_pesos_que_se_paga_en_dolares(worker, canal, modelo, admin, enviar, est, mandar):
    """Va al cambio de la factura (1624), no al del día (1000). Si la persona la quiere en pesos, vuelven los importes."""
    modelo.documento = facturas.leida(total_en_dolares=Decimal("745.07"), tipo_cambio=1624)
    mandar(est["tel_dueno"])
    texto = canal.ultimo().texto
    assert "US$ 615,76 en total" in texto and "Total: US$ 615,76." in texto
    assert ("Total del papel, con impuestos: $ 1.210.000. Se paga en dólares: la cargo en dólares al cambio de la factura, "
            "$ 1.624 (US$ 745,07 con impuestos).") in texto
    modelo.extracciones["cargala en pesos"] = {"items": [], "moneda": "ARS"}
    decir(worker, enviar, est["tel_dueno"], "cargala en pesos")
    assert "$ 1.000.000 en total" in canal.ultimo().texto and "Se paga en dólares" not in canal.ultimo().texto
    decir(worker, enviar, est["tel_dueno"], "Cancelar")

    mandar(est["tel_dueno"], media="foto-2")
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert originales(admin, est) == [("USD", Decimal("615.76"), 1210000, 1624, "factura", False)]


def test_rn01_en_pesos_no_guarda_un_original_aparte(worker, modelo, admin, enviar, est, mandar):
    """Si la persona la quiere en pesos, la compra es el original: el cambio del papel ya no se usa."""
    modelo.documento = facturas.leida(total_en_dolares=Decimal("745.07"), tipo_cambio=1624)
    modelo.extracciones["cargala en pesos"] = {"items": [], "moneda": "ARS"}
    mandar(est["tel_dueno"])
    decir(worker, enviar, est["tel_dueno"], "cargala en pesos")
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert originales(admin, est) == [("ARS", Decimal("1000"), None, None, None, False)]


EN_PESOS, EN_DOLARES = "cargala en pesos", "mejor en dólares"


@pytest.fixture
def en_pesos_o_en_dolares(worker, canal, modelo, enviar, est):
    """Cambia la moneda de la compra que se está confirmando y devuelve la confirmación nueva."""
    modelo.extracciones[EN_PESOS] = {"items": [], "moneda": "ARS"}
    modelo.extracciones[EN_DOLARES] = {"items": [], "moneda": "USD"}

    def _cambiar(*dichos):
        for texto in dichos:
            decir(worker, enviar, est["tel_dueno"], texto)
        return canal.ultimo().texto
    return _cambiar


def precios(admin, est):
    """El precio guardado de cada renglón de las compras vigentes, sin IVA y como se dijo si lo traía."""
    return admin.execute("select i.precio_unitario, i.precio_con_iva from compra_item i join compra c on c.id = i.compra_id "
                         "where c.establecimiento_id = %s and c.anulada_en is null order by i.creado_en, i.cantidad",
                         (est["est"],)).fetchall()


PAGA_EN_DOLARES = {"total_en_dolares": Decimal("745.07"), "tipo_cambio": 1624}


@pytest.mark.parametrize("vueltas", [1, 4])
@pytest.mark.parametrize("con_iva", [False, True], ids=["sin_iva", "con_iva"])
@pytest.mark.parametrize("muestra_iva", [False, True], ids=["iva_apagado", "iva_prendido"])
def test_rn01_ir_y_volver_de_moneda_no_cambia_los_importes(worker, modelo, admin, enviar, est, mandar, en_pesos_o_en_dolares,
                                                           vueltas, con_iva, muestra_iva):
    """Se recalcula siempre desde los importes del papel: ni se inflan ni se pierden centavos en el camino."""
    admin.execute("update establecimiento set muestra_iva = %s where id = %s", (muestra_iva, est["est"]))
    modelo.documento = facturas.leida(**PAGA_EN_DOLARES) if not con_iva else facturas.leida(
        facturas.renglon(precio_unitario=121000, importe=1210000), letra="B", precios_de_los_renglones="con_iva",
        neto=None, iva=None, **PAGA_EN_DOLARES)
    pesos, dolares = ("$ 1.210.000", "US$ 745,07") if con_iva else ("$ 1.000.000", "US$ 615,76")
    mandar(est["tel_dueno"])
    for _ in range(vueltas):
        texto = en_pesos_o_en_dolares(EN_PESOS)
        assert f": {pesos} en total" in texto and "Se paga en dólares" not in texto
        texto = en_pesos_o_en_dolares(EN_DOLARES)
        assert f": {dolares} en total" in texto
        assert "la cargo en dólares al cambio de la factura, $ 1.624 (US$ 745,07 con impuestos)" in texto

    decir(worker, enviar, est["tel_dueno"], "Sí")
    # Con el IVA apagado el precio se toma como vino; prendido, se guarda sin IVA.
    total = Decimal("745.07") if con_iva and not muestra_iva else Decimal("615.76")
    assert originales(admin, est) == [("USD", total, 1210000, 1624, "factura", False)]
    precio, precio_con_iva = precios(admin, est)[0]
    assert round(precio * 200, 2) == total
    assert precio_con_iva == (Decimal("3.72535") if con_iva and muestra_iva else None)


def test_rn01_volver_a_pesos_guarda_los_del_papel(worker, modelo, admin, enviar, est, mandar, en_pesos_o_en_dolares):
    """Terminar en pesos después de varias vueltas guarda los pesos exactos de la factura, y no un original aparte."""
    modelo.documento = facturas.leida(facturas.renglon(importe=333333.33), facturas.renglon("Atrazina 50%", importe=666666.67),
                                      **PAGA_EN_DOLARES)
    with transaccion(worker.pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Atrazina", categoria="herbicida", unidad="l", concentracion_pct="50")
    mandar(est["tel_dueno"])
    texto = en_pesos_o_en_dolares(EN_PESOS, EN_DOLARES, EN_PESOS, EN_DOLARES, EN_PESOS)
    assert "$ 333.333,33 en total" in texto and "$ 666.666,67 en total" in texto
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert originales(admin, est) == [("ARS", Decimal("1000"), None, None, None, False)]
    assert compras(admin, est)[0][5] == 1000000


@pytest.mark.parametrize("texto, moneda, precio, en_dolares, en_pesos, total", [
    ("a 4 dólares el litro", "USD", 4, "a US$ 4 el litro", "a $ 6.496 el litro", "800"),
    ("a 5000 pesos el litro", "ARS", 5000, "a US$ 3,08 el litro", "a $ 5.000 el litro", "615.76"),
])
def test_rn01_un_precio_corregido_tampoco_se_pierde(worker, modelo, admin, enviar, est, mandar, en_pesos_o_en_dolares,
                                                    texto, moneda, precio, en_dolares, en_pesos, total):
    """Lo que dijo la persona reemplaza lo del papel, y vale en la moneda en que lo dijo."""
    modelo.documento = facturas.leida(**PAGA_EN_DOLARES)
    modelo.extracciones[texto] = {"moneda": moneda, "items": [
        {"producto": "Glifosato 48%", "precio": precio, "precio_por": "l"}]}
    mandar(est["tel_dueno"])
    assert (en_dolares if moneda == "USD" else en_pesos) in en_pesos_o_en_dolares(EN_PESOS, texto)
    if moneda == "ARS":
        assert en_dolares in en_pesos_o_en_dolares(EN_DOLARES)
    for _ in range(2):
        assert en_pesos in en_pesos_o_en_dolares(EN_PESOS)
        assert en_dolares in en_pesos_o_en_dolares(EN_DOLARES)
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert originales(admin, est) == [("USD", Decimal(total), 1210000, 1624, "factura", False)]


def test_rn01_pasar_a_dolares_una_compra_ya_cargada_en_pesos(worker, canal, modelo, admin, enviar, est, mandar,
                                                             en_pesos_o_en_dolares):
    """Corregirla después de cargada usa el mismo cambio del papel."""
    modelo.documento = facturas.leida(**PAGA_EN_DOLARES)
    mandar(est["tel_dueno"])
    en_pesos_o_en_dolares(EN_PESOS, "Sí")
    texto = "la compra estaba mal, era en dólares"
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"items": [], "moneda": "USD"}
    assert ": US$ 615,76 en total" in en_pesos_o_en_dolares(texto)
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert originales(admin, est) == [("ARS", Decimal("1000"), None, None, None, True),
                                      ("USD", Decimal("615.76"), 1210000, 1624, "factura", False)]


def test_rn01_corregir_una_compra_ya_cargada_conserva_el_original(worker, canal, modelo, admin, enviar, est, mandar):
    """Corregir anula la compra y carga otra (RN-09): las dos quedan con los pesos y el cambio de la factura."""
    modelo.documento = facturas.leida(total_en_dolares=Decimal("745.07"), tipo_cambio=1624)
    mandar(est["tel_dueno"])
    decir(worker, enviar, est["tel_dueno"], "Sí")
    texto = "la compra estaba mal, eran 250 litros"
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"items": [{"producto": "Glifosato 48%", "cantidad": 250, "unidad": "l"}]}
    decir(worker, enviar, est["tel_dueno"], texto)
    assert "250 l de Glifosato 48%" in canal.ultimo().texto and "al cambio de la factura, $ 1.624" in canal.ultimo().texto
    decir(worker, enviar, est["tel_dueno"], "Sí")
    original = (Decimal("615.76"), 1210000, 1624, "factura")
    assert originales(admin, est) == [("USD", *original, True), ("USD", *original, False)]
    assert admin.execute("select stock from stock_producto where producto_id = %s", (est["glifo"],)).fetchone()[0] == 250


@pytest.fixture
def borrador_viejo(admin, est, mandar, modelo, en_pesos_o_en_dolares):
    """Una factura que la versión anterior pasó a pesos: le borraba el cambio del papel y rearmaba el neto con la pérdida. Con
    "USD", además se había pedido en dólares: el mismo número, con la otra moneda."""
    def _armar(moneda, precio="999994.24", por="total"):
        modelo.documento = facturas.leida(**PAGA_EN_DOLARES)
        m = mandar(est["tel_dueno"])
        en_pesos_o_en_dolares(EN_PESOS)
        borrador = admin.execute("select borrador from mensaje_bot where id = %s", (m,)).fetchone()[0]
        datos = borrador["cargas"][0]["datos"]
        del datos["factura"]["tipo_cambio"], datos["items"][0]["precio_original"]
        datos["items"][0] |= {"precio": precio, "precio_por": por, "precio_unidad": None if por == "total" else "l"}
        datos["moneda"] = moneda
        admin.execute("update mensaje_bot set borrador = %s where id = %s", (psycopg.types.json.Jsonb(borrador), m))
    return _armar


SIN_EL_CAMBIO = "Me falta el cambio de la factura y no la puedo cargar en dólares ni tomar un precio en dólares."


@pytest.mark.parametrize("moneda, dicho", [("ARS", EN_DOLARES), ("USD", "Sí"), ("USD", "eran 250 litros")])
def test_rn01_un_borrador_viejo_sin_su_cambio_no_se_carga_en_dolares(worker, modelo, admin, enviar, est, mandar, borrador_viejo,
                                                                     en_pesos_o_en_dolares, moneda, dicho):
    """Sin el cambio del papel no hay con qué pasarlo: no se guarda nada y se pide la factura de nuevo."""
    modelo.extracciones["eran 250 litros"] = {"items": [{"producto": "Glifosato 48%", "cantidad": 250, "unidad": "l"}]}
    borrador_viejo(moneda)
    texto = en_pesos_o_en_dolares(dicho)
    assert SIN_EL_CAMBIO in texto and "mandámela de nuevo" in texto and "¿La cargo?" not in texto
    assert SIN_EL_CAMBIO in en_pesos_o_en_dolares("Sí")                        # insistir tampoco la carga
    assert originales(admin, est) == []
    assert admin.execute("select count(*) from movimiento_stock where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0

    en_pesos_o_en_dolares("Cancelar")                                          # el camino que se le indicó
    mandar(est["tel_dueno"], media="foto-2")
    en_pesos_o_en_dolares(EN_PESOS, EN_DOLARES, "Sí")
    assert originales(admin, est) == [("USD", Decimal("615.76"), 1210000, 1624, "factura", False)]


def test_rn01_un_borrador_viejo_se_puede_cargar_en_pesos(admin, est, borrador_viejo, en_pesos_o_en_dolares):
    borrador_viejo("ARS")
    assert SIN_EL_CAMBIO in en_pesos_o_en_dolares(EN_DOLARES)
    assert "$ 999.994,24 en total" in en_pesos_o_en_dolares(EN_PESOS)
    en_pesos_o_en_dolares("Sí")
    assert originales(admin, est) == [("ARS", Decimal("999.99"), None, None, None, False)]


A_4_DOLARES, A_5000_PESOS = "a 4 dólares el litro", "a 5000 pesos el litro"


@pytest.fixture
def precios_dichos(modelo):
    def glifo(precio, **mas):
        return {"items": [{"producto": "Glifosato 48%", "precio": precio, "precio_por": "l"}], **mas}
    modelo.extracciones |= {A_4_DOLARES: glifo(4, moneda="USD"), "a 4 el litro": glifo(4), A_5000_PESOS: glifo(5000, moneda="ARS")}


@pytest.mark.usefixtures("precios_dichos")
@pytest.mark.parametrize("dichos", [[A_4_DOLARES], [A_4_DOLARES, "a 4 el litro"], [EN_DOLARES, A_4_DOLARES], [EN_DOLARES, "a 4 el litro"]])
def test_rn01_un_precio_en_dolares_rechazado_no_queda_en_pesos(admin, est, borrador_viejo, en_pesos_o_en_dolares, dichos):
    """«A 4 dólares el litro» y después «en pesos»: queda el importe en pesos que tenía, no $ 4 el litro."""
    borrador_viejo("ARS")
    assert SIN_EL_CAMBIO in en_pesos_o_en_dolares(*dichos)
    assert "$ 999.994,24 en total" in en_pesos_o_en_dolares(EN_PESOS)
    en_pesos_o_en_dolares("Sí")
    assert originales(admin, est) == [("ARS", Decimal("999.99"), None, None, None, False)]
    assert compras(admin, est)[0][5] == Decimal("999994.24")


@pytest.mark.usefixtures("precios_dichos")
def test_rn01_el_precio_dicho_en_pesos_si_se_toma(admin, est, borrador_viejo, en_pesos_o_en_dolares):
    borrador_viejo("ARS")
    assert "a $ 5.000 el litro" in en_pesos_o_en_dolares(A_4_DOLARES, A_5000_PESOS)
    en_pesos_o_en_dolares("Sí")
    assert compras(admin, est)[0][5] == 1000000 and precios(admin, est) == [(5000, None)]


@pytest.mark.usefixtures("precios_dichos")
@pytest.mark.parametrize("precio, por", [("4", "unidad"), ("999994.24", "total")])
def test_rn01_si_no_se_sabe_en_que_moneda_era_se_pide_en_pesos(admin, est, borrador_viejo, en_pesos_o_en_dolares, precio, por):
    """El borrador que la versión anterior dejó en dólares: el importe puede ser de dólares o de pesos, y no se adivina."""
    borrador_viejo("USD", precio, por)
    pide = "Decime en pesos el precio de Glifosato 48%"
    assert pide in en_pesos_o_en_dolares(EN_PESOS)
    en_pesos_o_en_dolares("Sí")
    assert originales(admin, est) == []
    assert SIN_EL_CAMBIO in en_pesos_o_en_dolares(A_4_DOLARES)
    assert pide in en_pesos_o_en_dolares(EN_PESOS)
    assert "a $ 5.000 el litro" in en_pesos_o_en_dolares(A_5000_PESOS)
    en_pesos_o_en_dolares("Sí")
    assert compras(admin, est)[0][5] == 1000000


def test_rn01_un_producto_agregado_con_precio_en_dolares_lo_pide_en_pesos(worker, modelo, admin, est, borrador_viejo,
                                                                          en_pesos_o_en_dolares):
    """No se valúa callado al precio de referencia: la persona dijo un precio y no se tomó. Y la unidad tampoco cambia."""
    with transaccion(worker.pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="0.6")
    urea = {"producto": "Urea", "precio_por": "t"}
    modelo.extracciones |= {
        "también 5000 kilos de urea a 600 dólares la tonelada": {
            "moneda": "USD", "items": [{**urea, "cantidad": 5000, "unidad": "kg", "precio": 600}]},
        "la urea a 700 dólares la tonelada": {"moneda": "USD", "items": [{**urea, "precio": 700}]},
        "la urea a 900000 pesos la tonelada": {"moneda": "ARS", "items": [{**urea, "precio": 900000}]}}
    borrador_viejo("ARS")
    assert SIN_EL_CAMBIO in en_pesos_o_en_dolares("también 5000 kilos de urea a 600 dólares la tonelada",
                                                  "la urea a 700 dólares la tonelada")
    assert "Decime en pesos el precio de Urea" in en_pesos_o_en_dolares(EN_PESOS)
    texto = en_pesos_o_en_dolares("la urea a 900000 pesos la tonelada")
    assert "5.000 kg de Urea" in texto and "$ 999.994,24 en total" in texto
    en_pesos_o_en_dolares("Sí")
    assert compras(admin, est)[0][5] == Decimal("5499994.24")


def test_rn01_una_compra_cargada_en_pesos_sin_su_cambio_no_pasa_a_dolares(modelo, admin, est, borrador_viejo,
                                                                          en_pesos_o_en_dolares):
    """Lo mismo al corregirla después de cargada: queda la que estaba."""
    borrador_viejo("ARS")
    en_pesos_o_en_dolares("Sí")
    texto = "la compra estaba mal, era en dólares"
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"items": [], "moneda": "USD"}
    assert SIN_EL_CAMBIO in en_pesos_o_en_dolares(texto)
    en_pesos_o_en_dolares("Sí")
    assert originales(admin, est) == [("ARS", Decimal("999.99"), None, None, None, False)]


def test_una_factura_sin_cambio_sigue_como_antes(modelo, admin, est, mandar, en_pesos_o_en_dolares):
    """RN-16: sin un cambio en el papel va en pesos. Pedirla en dólares cambia solo la moneda; qué hacer ahí lo decide el dueño."""
    modelo.documento = facturas.leida()
    mandar(est["tel_dueno"])
    assert "US$ 1.000.000 en total" in en_pesos_o_en_dolares(EN_DOLARES)
    assert "$ 1.000.000 en total" in en_pesos_o_en_dolares(EN_PESOS)


def test_una_marca_desconocida_se_busca_por_su_principio_activo(worker, canal, modelo, admin, enviar, est, mandar):
    """La marca no está, pero el papel aclara qué es: se pregunta si es ese, y nunca se elige solo (RB-26)."""
    modelo.documento = facturas.leida(facturas.renglon("Zafral", descripcion="ZAFRAL (Glifosato 48%) X 20 LTS"))
    mandar(est["tel_dueno"])
    assert canal.ultimo().texto == "«Zafral 48%»: ¿cuál?\n1. Glifosato 48% (US$ 4 por litro)\n2. Ninguno, crearlo nuevo"
    decir(worker, enviar, est["tel_dueno"], "1")
    assert "Zafral 48% (equivale a Glifosato 48%)" in canal.ultimo().texto
    decir(worker, enviar, est["tel_dueno"], "Cancelar")

    mandar(est["tel_dueno"], media="foto-2")
    decir(worker, enviar, est["tel_dueno"], "2")
    assert "Zafral 48%: $ 1.000.000 en total; producto nuevo: herbicida" in canal.ultimo().texto
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert admin.execute("select nombre from producto where establecimiento_id = %s order by creado_en desc limit 1",
                         (est["est"],)).fetchone()[0].startswith("Zafral")


def test_otra_variedad_no_se_suma_a_la_que_se_parece(canal, modelo, est, mandar, pool, admin):
    """«Girasol ADV5505» no es Girasol Aguará 6, y «Aguara6 G2» se pregunta: la variedad está escrita en el papel."""
    girasol = admin.execute("select id from cultivo where nombre = 'Girasol'").fetchone()[0]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Girasol Aguará 6", categoria="semilla", unidad="bolsa", precio_usd="200",
                            cultivo_id=girasol, kg_por_bolsa="10")
    semilla = {"categoria": "semilla", "unidad": "bolsa", "contenido": 14.8, "contenido_unidad": "kg", "cultivo": "girasol"}
    modelo.documento = facturas.leida(facturas.renglon("Girasol Hib. ADV5505 CL G2", **semilla))
    mandar(est["tel_dueno"])
    assert "ADV5505 CL G2: $ 1.000.000 en total; producto nuevo: semilla de Girasol, en bolsas de 14,8 kg" in canal.ultimo().texto


@pytest.mark.parametrize("sin_entregar", [True, False])
def test_avisa_si_falta_entregar_y_la_suma_igual(worker, canal, modelo, admin, enviar, est, mandar, sin_entregar):
    modelo.documento = facturas.leida(sin_entregar=sin_entregar)
    mandar(est["tel_dueno"])
    assert ("la factura dice que falta entregar mercadería. La sumo igual al stock." in canal.ultimo().texto) is sin_entregar
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert admin.execute("select stock from stock_producto where producto_id = %s", (est["glifo"],)).fetchone()[0] == 200


def test_un_proveedor_que_termina_en_punto_no_lleva_dos(canal, modelo, est, mandar):
    modelo.documento = facturas.leida(emisor="Cooperativa Agrícola Ltda.")
    mandar(est["tel_dueno"])
    assert "Proveedor: Cooperativa Agrícola Ltda.\n" in canal.ultimo().texto


def test_un_pdf_tambien(canal, admin, est, mandar, almacen):
    canal.archivo = facturas.pdf(facturas.enlace_qr()), "application/pdf"
    m = mandar(est["tel_dueno"])
    assert "Factura A 0003-00012345" in canal.ultimo().texto
    assert mensaje(admin, m)[2].endswith(".pdf")


def test_se_corrige_como_cualquier_compra_y_conserva_la_factura(worker, canal, modelo, admin, enviar, est, mandar):
    mandar(est["tel_dueno"])
    modelo.extracciones["eran 300 litros"] = {"items": [{"producto": "glifosato", "cantidad": 300, "unidad": "l"}]}
    decir(worker, enviar, est["tel_dueno"], "eran 300 litros")
    assert canal.ultimo().texto.startswith("Compra: 300 l de Glifosato 48%")
    decir(worker, enviar, est["tel_dueno"], "Sí")
    assert compras(admin, est)[0][0] == "A 0003-00012345"


def test_factura_repetida_avisa_y_no_frena(worker, canal, admin, enviar, est, mandar):
    mandar(est["tel_dueno"])
    assert "ya está cargada" not in canal.ultimo().texto
    decir(worker, enviar, est["tel_dueno"], "Sí")
    mandar(est["tel_dueno"], media="foto-2")
    assert "Ojo: esta factura ya está cargada, desde el " in canal.ultimo().texto
    decir(worker, enviar, est["tel_dueno"], "Cancelar")
    assert len(compras(admin, est)) == 1


def test_mismo_numero_de_otro_proveedor_no_es_repetida(worker, canal, modelo, enviar, est, mandar):
    mandar(est["tel_dueno"])
    decir(worker, enviar, est["tel_dueno"], "Sí")
    canal.archivo = facturas.foto(facturas.enlace_qr(cuit=int(facturas.OTRO_CUIT))), "image/jpeg"
    modelo.documento = facturas.leida(cuit_emisor=facturas.OTRO_CUIT)
    mandar(est["tel_dueno"], media="foto-2")
    assert "ya está cargada" not in canal.ultimo().texto


def test_si_no_dice_cuanto_trae_el_bidon_lo_pregunta(worker, canal, modelo, admin, enviar, est, mandar):
    modelo.documento = facturas.leida(facturas.renglon(contenido=None, contenido_unidad=None))
    mandar(est["tel_dueno"])
    assert canal.textos()[-2:] == [
        "Glifosato 48%: la factura dice 10 y no aclara cuánto trae cada envase.",
        "¿Cuánto Glifosato 48% compraste? Decime la cantidad en litros."]
    decir(worker, enviar, est["tel_dueno"], "200")
    assert canal.ultimo().texto.startswith("Compra: 200 l de Glifosato 48%")
    assert "$ 1.000.000 en total" in canal.ultimo().texto


def test_lo_que_no_cierra_se_avisa_en_la_confirmacion(canal, modelo, est, mandar):
    canal.archivo = facturas.foto(), "image/jpeg"
    modelo.documento = facturas.leida(neto=Decimal(1500000), iva=Decimal(315000), total=Decimal(1815000))
    mandar(est["tel_dueno"])
    assert "Los productos suman $ 1.000.000,00 y la factura dice $ 1.500.000,00" in canal.ultimo().texto


@pytest.mark.parametrize("letra, costo, total", [("A", "$ 1.000.000", "$ 1.210.000"), ("B", "$ 826.446,28", "$ 1.000.000")])
def test_con_el_iva_prendido(canal, modelo, admin, est, mandar, letra, costo, total):
    """La A discrimina el IVA; la B lo trae adentro y se le saca."""
    admin.execute("update establecimiento set muestra_iva = true where id = %s", (est["est"],))
    canal.archivo = facturas.foto(), "image/jpeg"
    modelo.documento = facturas.leida(letra=letra, **({} if letra == "A" else {
        "precios_de_los_renglones": "no_se_sabe", "neto": None, "iva": None, "total": 1000000}))
    mandar(est["tel_dueno"])
    texto = canal.ultimo().texto
    assert f"Costo: {costo} (" in texto and f"Costo total con IVA: {total} (" in texto


def test_una_factura_c_aclara_que_no_lleva_iva(canal, modelo, admin, est, mandar):
    admin.execute("update establecimiento set muestra_iva = true where id = %s", (est["est"],))
    canal.archivo = facturas.foto(), "image/jpeg"
    modelo.documento = facturas.leida(letra="C", neto=None, iva=None, total=1000000)
    mandar(est["tel_dueno"])
    assert "Costo: $ 1.000.000 (" in canal.ultimo().texto and "Es una factura C" in canal.ultimo().texto


def test_el_encargado_sin_costos_no_ve_lo_calculado(canal, est, mandar):
    """RB-18: se le repite lo que dice su factura, no el precio de referencia ni el total en dólares."""
    mandar(est["tel_encargado"])
    texto = canal.ultimo().texto
    assert "$ 1.000.000 en total" in texto and "referencia" not in texto and "US$" not in texto


def test_con_otra_carga_pendiente_espera_su_turno(worker, canal, modelo, admin, enviar, est, mandar, almacen):
    """RB-22: no se lee hasta que le toca, así no se paga dos veces; el archivo ya queda guardado."""
    decir(worker, enviar, est["tel_dueno"], "llovieron 20 mm")
    m = mandar(est["tel_dueno"], nota="sí")                             # lo escrito debajo de la foto no confirma nada
    assert mensaje(admin, m)[0] == "en_espera" and len(almacen.guardados) == 1
    assert not any(ll[0] == "leer_documento" for ll in modelo.llamadas)
    decir(worker, enviar, est["tel_dueno"], "Cancelar")
    assert "Factura A 0003-00012345" in canal.ultimo().texto
    assert sum(ll[0] == "leer_documento" for ll in modelo.llamadas) == 1 and len(almacen.guardados) == 1


def test_una_foto_despues_de_una_carga_vencida(worker, canal, enviar, reloj, est, mandar):
    decir(worker, enviar, est["tel_dueno"], "llovieron 20 mm")
    reloj.avanzar(hours=4)
    mandar(est["tel_dueno"])
    assert "Factura A 0003-00012345" in canal.ultimo().texto


@pytest.mark.parametrize("tipo, que", [("remito", "un remito"), ("presupuesto", "un presupuesto"), ("otro", "otra cosa")])
def test_lo_que_no_es_factura_no_se_carga(canal, modelo, admin, est, mandar, tipo, que):
    canal.archivo = facturas.foto(), "image/jpeg"
    modelo.documento = facturas.leida(tipo_documento=tipo)
    m = mandar(est["tel_dueno"])
    assert canal.ultimo().texto == textos.DOCUMENTO_NO_ES_FACTURA.format(que=que)
    assert mensaje(admin, m)[0] == "rechazado"


def test_ilegible_o_sin_productos(canal, modelo, est, mandar):
    modelo.documento = facturas.leida(legible=False)
    mandar(est["tel_dueno"])
    assert canal.ultimo().texto == textos.DOCUMENTO_NO_SE_LEE
    modelo.documento = facturas.leida(facturas.renglon("Flete", categoria="servicio"))
    mandar(est["tel_dueno"], media="foto-2")
    assert canal.textos()[-2:] == ["No cargo lo que no es un producto: Flete.", textos.DOCUMENTO_SIN_PRODUCTOS]


def test_un_archivo_roto_no_llega_al_modelo(canal, modelo, est, mandar):
    canal.archivo = b"nada", "application/pdf"
    mandar(est["tel_dueno"])
    assert canal.ultimo().texto == textos.DOCUMENTO_ROTO and modelo.llamadas == []


def test_muy_grande(canal, est, mandar):
    def grande(media_id):
        raise AudioMuyGrande()
    canal.descargar_media = grande
    mandar(est["tel_dueno"])
    assert canal.ultimo().texto == textos.DOCUMENTO_RECHAZADO["tamano"]


def test_si_falla_el_modelo_queda_el_error_y_el_archivo(canal, modelo, admin, est, mandar, almacen):
    modelo.falla = ErrorModelo("caído", 529)
    m = mandar(est["tel_dueno"])
    assert mensaje(admin, m)[0] == "error" and canal.ultimo().texto == textos.ERROR and len(almacen.guardados) == 1


def test_de_un_numero_desconocido_no_se_baja_nada(canal, modelo, mandar):
    canal.descargar_media = lambda media_id: pytest.fail("no se tenía que bajar")
    mandar("+5491100009999")
    assert modelo.llamadas == []


@pytest.mark.parametrize("tipo, texto, media", [("documento", None, None), ("texto", None, None), ("texto", "hola", "m"),
                                                ("audio", None, None), ("audio", "hola", "m"), ("video", None, "m")])
def test_la_base_no_acepta_un_mensaje_mal_formado(enviar, est, tipo, texto, media):
    with pytest.raises(psycopg.errors.CheckViolation):
        enviar(est["tel_dueno"], texto, tipo=tipo, media_id=media)


# Semillas sin cultivo claro y gasoil (errores 1, 2, 3 y 6 del informe del 28/12/2026) --------------------------------------

SEMILLA = {"categoria": "semilla", "unidad": "bolsa", "contenido": 25, "contenido_unidad": "kg"}


def cultivos(admin):
    return [r[0] for r in admin.execute("select nombre from cultivo order by codigo")]


def lista_de_cultivos(admin):
    return "".join(f"\n{k}. {c}" for k, c in enumerate(cultivos(admin), 1))


def test_un_cultivo_que_no_esta_queda_en_el_nombre_y_se_ofrece_la_lista(worker, canal, modelo, admin, enviar, est, mandar):
    """No se borra del nombre lo que no es un cultivo de la lista, y la pregunta trae los de la lista."""
    modelo.documento = facturas.leida(facturas.renglon("Alpiste Zqmassa", cultivo="alpiste", **SEMILLA))
    mandar(est["tel_dueno"])
    assert canal.ultimo().texto == ("No conozco el cultivo «alpiste». ¿De qué cultivo es la semilla Alpiste Zqmassa?"
                                    + lista_de_cultivos(admin))
    decir(worker, enviar, est["tel_dueno"], str(cultivos(admin).index("Cebada") + 1))
    assert "Alpiste Zqmassa: $ 1.000.000 en total; producto nuevo: semilla de Cebada" in canal.ultimo().texto
    assert not any(ll[0] == "extraer" for ll in modelo.llamadas)             # el número de la lista no pasa por el modelo


@pytest.mark.parametrize("dicho, cultivo", [("De Cebada", "Cebada"), ("Es de cebada.", "Cebada"), ("eh, de maíz", "Maíz"),
                                            ("semilla de soja", "Soja"), ("la segunda", None)])
def test_entiende_el_cultivo_dicho_con_de(worker, canal, modelo, admin, enviar, est, mandar, dicho, cultivo):
    modelo.documento = facturas.leida(facturas.renglon("Zqmassa", **SEMILLA))
    mandar(est["tel_dueno"])
    assert canal.ultimo().texto == "¿De qué cultivo es la semilla Zqmassa?" + lista_de_cultivos(admin)
    decir(worker, enviar, est["tel_dueno"], dicho)
    assert f"producto nuevo: semilla de {cultivo or cultivos(admin)[1]}," in canal.ultimo().texto


def test_el_modelo_puede_elegir_el_cultivo_de_la_lista(worker, canal, modelo, admin, enviar, est, mandar):
    modelo.documento = facturas.leida(facturas.renglon("Zqmassa", **SEMILLA))
    mandar(est["tel_dueno"])
    dicho = "poné la que va para hacer cerveza"
    modelo.interpretaciones[dicho] = {"opcion": cultivos(admin).index("Cebada") + 1}
    decir(worker, enviar, est["tel_dueno"], dicho)
    assert "producto nuevo: semilla de Cebada," in canal.ultimo().texto


GASOIL = {"categoria": "combustible", "unidad": "l", "cantidad": 10000, "contenido": None, "contenido_unidad": None}


@pytest.mark.parametrize("renglon, que", [
    (GASOIL, "10.000 l de Diesel 500"),
    ({"categoria": "combustible", "unidad": "envase", "cantidad": 5, "contenido": 200, "contenido_unidad": "l"},
     "1.000 l de Diesel 500"),
    ({"categoria": "combustible", "unidad": "envase", "cantidad": 5, "contenido": None, "contenido_unidad": None},
     "Diesel 500")])
def test_una_factura_de_gasoil_contesta_un_solo_mensaje(canal, modelo, admin, est, mandar, renglon, que):
    modelo.documento = facturas.leida(facturas.renglon("Diesel 500", **renglon), fecha=None)
    canal.archivo = facturas.foto(), "image/jpeg"
    m = mandar(est["tel_dueno"])
    assert canal.textos() == [f"Leí {que}. El combustible no lo cargo desde la factura: mandámelo por audio o por texto."]
    assert mensaje(admin, m)[0] == "rechazado" and compras(admin, est) == []


def test_gasoil_con_flete_sigue_siendo_un_solo_mensaje(canal, modelo, est, mandar):
    modelo.documento = facturas.leida(facturas.renglon("Diesel 500", **GASOIL),
                                      facturas.renglon("Flete", categoria="servicio"))
    mandar(est["tel_dueno"])
    assert canal.textos() == ["Leí 10.000 l de Diesel 500. El combustible no lo cargo desde la factura: mandámelo por audio "
                              "o por texto. No cargo lo que no es un producto: Flete."]


def test_gasoil_junto_con_otros_productos_dice_los_litros(canal, modelo, est, mandar):
    modelo.documento = facturas.leida(facturas.renglon(), facturas.renglon("Diesel 500", **GASOIL))
    mandar(est["tel_dueno"])
    assert canal.textos()[0] == ("El combustible no lo cargo desde la factura (10.000 l de Diesel 500): mandámelo por audio "
                                 "o por texto.")
    assert canal.ultimo().texto.startswith("Compra: 200 l de Glifosato 48%")


def test_la_factura_de_vicia_del_informe(canal, modelo, est, mandar):
    """Con Vicia ya en la lista de cultivos, va como cultivo y no hay nada que preguntar."""
    modelo.documento = facturas.leida(facturas.renglon("Vicia Villosa Massa", cultivo="vicia", **SEMILLA))
    mandar(est["tel_dueno"])
    assert "Villosa Massa: $ 1.000.000 en total; producto nuevo: semilla de Vicia, en bolsas de 25 kg" in canal.ultimo().texto
