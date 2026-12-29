"""Compras de insumos por el bot: borrador, productos por nombre, producto nuevo, precio, permisos e idempotencia.

HU-02, HU-04, HU-13; RF-03 a RF-07; RN-01, RN-04, RN-16; RB-02, RB-07, RB-08, RB-18, RB-19, RB-26, RB-28, RB-29.
"""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.db import transaccion
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

GLIFO = "compré 200 litros de glifosato a 4,5 dólares el litro"


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Bot compras")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    with como(pool, datos) as conn:
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48")
    return datos


def como(pool, est, quien="dueno"):
    return transaccion(pool, est[quien], est["est"], "panel")


def item(producto, **kw):
    return {"producto": producto, "cantidad": None, "unidad": None, "precio": None, "precio_por": None,
            "categoria": None, "cultivo": None, "kg_por_bolsa": None, **kw}


def extraccion(*items, **kw):
    return {"items": list(items), "moneda": None, "proveedor": None, "fecha_dicha": None, "items_quitar": [], **kw}


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.extracciones.update({
        GLIFO: extraccion(item("glifosato", cantidad=200, unidad="l", precio=4.5, precio_por="unidad"),
                          moneda="USD"),
        "eran 300 litros": extraccion(item("glifosato", cantidad=300, unidad="l")),
    })


def conversar(worker, canal, enviar, tel, *mensajes):
    for m in mensajes:
        enviar(tel, m)
        worker.procesar_todo()
    return canal.ultimo()


def compras(admin, est):
    return admin.execute("select fecha, moneda, total_usd, monto_ars, creado_por, origen, mensaje_id from compra "
                         "where establecimiento_id = %s and anulada_en is null order by creado_en",
                         (est["est"],)).fetchall()


def stock_y_promedio(admin, producto):
    return admin.execute("select coalesce(s.stock, 0), p.precio_promedio_usd from producto p "
                         "left join stock_producto s on s.producto_id = p.id where p.id = %s", (producto,)).fetchone()


def producto(admin, est, nombre):
    return admin.execute("select id, categoria, unidad, precio_promedio_usd, cultivo_id, kg_por_bolsa from producto "
                         "where establecimiento_id = %s and nombre = %s", (est["est"], nombre)).fetchone()


# Carga completa ---------------------------------------------------------------------------------------------------

def test_compra_con_precio_se_confirma_y_suma_stock(worker, canal, admin, enviar, est):
    """RB-07: repite producto, cantidad y precio; nada se guarda hasta el Sí. RF-04, RF-05: suma stock y actualiza el
    promedio (con stock en 0, el promedio pasa a ser el de la compra, RN-04)."""
    m = enviar(est["tel_dueno"], GLIFO)
    worker.procesar_todo()
    pregunta = canal.ultimo()
    assert pregunta.texto == ("Compra: 200 l de Glifosato 48% el jueves 3/12/2026.\n"
                              "- Glifosato 48%: a US$ 4,5 el litro; el precio de referencia pasa de US$ 4 a US$ 4,5.\n"
                              "Total: US$ 900.\n"
                              "¿La cargo? Si algo está mal, decime qué cambia.")
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert compras(admin, est) == [] and stock_y_promedio(admin, est["glifo"]) == (0, Decimal("4.0000"))

    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert canal.ultimo().texto == "Listo, cargué la compra: 200 l de Glifosato 48% el jueves 3/12/2026."
    assert compras(admin, est) == [(date(2026, 12, 3), "USD", Decimal("900.00"), None, est["dueno"], "bot", m)]
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("200.000"), Decimal("4.5000"))
    assert admin.execute("select count(*) from auditoria where tabla = 'compra' and mensaje_id = %s",
                         (m,)).fetchone()[0] >= 1


def test_sin_precio_se_usa_el_de_referencia_y_no_cambia(worker, canal, admin, enviar, est, modelo):
    """RF-04 y decisión del 13/12/2026: sin precio se valúa al de referencia y se dice cuál, para corregirlo."""
    modelo.extracciones["compré 50 litros de glifosato"] = extraccion(item("glifosato", cantidad=50, unidad="l"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], "compré 50 litros de glifosato")
    assert r.texto == ("Compra: 50 l de Glifosato 48% el jueves 3/12/2026.\n"
                       "- Glifosato 48%: a US$ 4 el litro (precio de referencia).\nTotal: US$ 200.\n¿La cargo? Si algo está mal, decime qué cambia.")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("50.000"), Decimal("4.0000"))


def test_en_pesos_toma_el_tipo_de_cambio_actual(worker, canal, admin, enviar, est, modelo):
    """RN-01, RN-16: se guarda en US$ con el original en pesos."""
    texto = "compré 10 litros de glifosato a 5000 pesos el litro"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=10, unidad="l", precio=5000,
                                                 precio_por="unidad"), moneda="ARS")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "- Glifosato 48%: a $ 5.000 el litro; el precio de referencia pasa de US$ 4 a US$ 5.\nTotal: $ 50.000 (US$ 50)." in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert compras(admin, est)[0][1:4] == ("ARS", Decimal("50.00"), Decimal("50000.00"))


def test_rn01_decir_otra_moneda_no_toca_el_precio_dicho(worker, canal, admin, enviar, est, modelo):
    """Sin una factura con su cambio no hay nada que convertir: se aclara en qué moneda era el precio, ida y vuelta."""
    texto = "compré 10 litros de glifosato a 5000 el litro"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=10, unidad="l", precio=5000, precio_por="unidad"))
    modelo.extracciones["en pesos"] = extraccion(moneda="ARS")
    modelo.extracciones["en dólares"] = extraccion(moneda="USD")
    conversar(worker, canal, enviar, est["tel_dueno"], texto)
    for _ in range(2):
        assert "a $ 5.000 el litro" in conversar(worker, canal, enviar, est["tel_dueno"], "en pesos").texto
        assert "a US$ 5.000 el litro" in conversar(worker, canal, enviar, est["tel_dueno"], "en dólares").texto
    conversar(worker, canal, enviar, est["tel_dueno"], "en pesos")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert compras(admin, est)[0][1:4] == ("ARS", Decimal("50.00"), Decimal("50000.00"))


def test_el_precio_total_se_divide_por_la_cantidad(worker, canal, admin, enviar, est, modelo):
    texto = "compré 200 litros de glifosato, pagué 1000 dólares"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=200, unidad="l", precio=1000,
                                                 precio_por="total"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "- Glifosato 48%: US$ 1.000 en total; el precio de referencia pasa de US$ 4 a US$ 5.\nTotal: US$ 1.000." in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("200.000"), Decimal("5.0000"))


def test_varios_productos_y_unidades_que_se_convierten(worker, canal, admin, enviar, est, modelo):
    """2 toneladas son 2000 kg; el proveedor se repite en la confirmación."""
    with transaccion(worker.pool, est["dueno"], est["est"], "panel") as conn:
        urea = prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="0.5")
    texto = "en la cooperativa compré 20 litros de glifosato y 2 toneladas de urea"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=20, unidad="l"),
                                            item("urea", cantidad=2, unidad="t"), proveedor="la cooperativa")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == ("Compra: 20 l de Glifosato 48% y 2.000 kg de Urea el jueves 3/12/2026.\n"
                       "- Glifosato 48%: a US$ 4 el litro (precio de referencia).\n"
                       "- Urea: a US$ 0,5 el kilo (precio de referencia).\n"
                       "Proveedor: la cooperativa.\nTotal: US$ 1.080.\n¿La cargo? Si algo está mal, decime qué cambia.")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock_y_promedio(admin, urea)[0] == Decimal("2000.000")
    assert admin.execute("select proveedor from compra where establecimiento_id = %s",
                         (est["est"],)).fetchone()[0] == "la cooperativa"


def test_la_fecha_dicha_vale(worker, canal, admin, enviar, est, modelo):
    """RB-25: la fecha sale de lo dicho, no de la hora de llegada."""
    texto = "ayer compré 10 litros de glifosato"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=10, unidad="l"), fecha_dicha="ayer")
    conversar(worker, canal, enviar, est["tel_dueno"], texto, "si")
    assert compras(admin, est)[0][0] == date(2026, 12, 2)


# Lo que falta y correcciones ----------------------------------------------------------------------------------------

def test_sin_cantidad_se_pregunta_y_la_respuesta_no_pasa_por_el_modelo(worker, canal, modelo, admin, enviar, est):
    modelo.extracciones["compré glifosato"] = extraccion(item("glifosato"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], "compré glifosato")
    assert r.texto == "¿Cuánto Glifosato 48% compraste? Decime la cantidad en litros."
    llamadas = len(modelo.llamadas)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "100 litros")
    assert len(modelo.llamadas) == llamadas
    assert r.texto.startswith("Compra: 100 l de Glifosato 48%")


def test_una_unidad_que_no_es_la_del_producto_se_pregunta_en_la_suya(worker, canal, admin, enviar, est, modelo):
    texto = "compré 20 kilos de glifosato"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=20, unidad="kg"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == "Glifosato 48% se cuenta en litros. ¿Cuánto Glifosato 48% compraste? Decime la cantidad en litros."
    assert conversar(worker, canal, enviar, est["tel_dueno"], "20").texto.startswith("Compra: 20 l de Glifosato")


def test_hu02_corregir_la_cantidad(worker, canal, admin, enviar, est):
    conversar(worker, canal, enviar, est["tel_dueno"], GLIFO, "Corregir")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "eran 300 litros")
    assert r.texto.startswith("Compra: 300 l de Glifosato 48%")
    assert "Total: US$ 1.350." in r.texto                          # el precio dicho se mantiene
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock_y_promedio(admin, est["glifo"])[0] == Decimal("300.000")


def test_sin_productos_se_pregunta_que_compro(worker, canal, enviar, est, modelo):
    modelo.extracciones["hice una compra"] = extraccion()
    modelo.extracciones["200 litros de glifosato"] = extraccion(item("glifosato", cantidad=200, unidad="l"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], "hice una compra")
    assert r.texto == "¿Qué compraste y cuánto? Por ejemplo: «200 litros de glifosato»."
    assert conversar(worker, canal, enviar, est["tel_dueno"], "200 litros de glifosato").texto.startswith(
        "Compra: 200 l de Glifosato 48%")


# Productos por nombre: RB-19, RB-26, RB-28, HU-13 -------------------------------------------------------------------

def test_rb26_varios_productos_con_ese_nombre_lista_numerada(worker, canal, admin, pool, enviar, est):
    with como(pool, est) as conn:
        g66 = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                                  concentracion_pct="66")
    r = conversar(worker, canal, enviar, est["tel_dueno"], GLIFO)
    assert r.texto == ("«glifosato»: ¿cuál?\n1. Glifosato 48% (US$ 4 por litro)\n2. Glifosato 66% (US$ 6 por litro)")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "2")
    assert r.texto.startswith("Compra: 200 l de Glifosato 66%")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock_y_promedio(admin, g66)[0] == Decimal("200.000")


def test_la_opcion_y_el_precio_en_la_misma_respuesta(worker, canal, pool, enviar, est, modelo):
    """«El sesenta y seis, pero lo pagué 4 dólares»: el modelo entiende la opción de la lista y el precio va como
    corrección, en la misma respuesta (intérprete en contexto, 14/12)."""
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    texto = "el sesenta y seis, pero lo pagué 4 dólares el litro"
    modelo.extracciones[texto] = extraccion(item("glifosato 66", precio=4, precio_por="unidad"), moneda="USD")
    modelo.interpretaciones[texto] = {"opcion": 2}
    r = conversar(worker, canal, enviar, est["tel_dueno"], GLIFO, texto)
    assert r.texto.startswith("Compra: 200 l de Glifosato 66%")
    assert "US$ 4 " in r.texto and "4,5" not in r.texto
    assert r.texto.count("\n- ") <= 1


def test_rb19_producto_del_catalogo_se_agrega_con_la_compra(worker, canal, admin, enviar, est, modelo):
    nombre = f"Zqcompra{uuid.uuid4().hex[:6]}"
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                        "values (%s, %s, 'herbicida', 'l', 8) returning id",
                        (codigo_libre(admin, "herbicida"), nombre)).fetchone()[0]
    texto = f"compré 10 litros de {nombre.lower()}"
    modelo.extracciones[texto] = extraccion(item(nombre.lower(), cantidad=10, unidad="l"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert f"- {nombre}: lo agrego del catálogo a US$ 8 por litro (precio de referencia)." in r.texto
    assert admin.execute("select count(*) from producto where catalogo_id = %s", (cat,)).fetchone()[0] == 0
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    nuevo = admin.execute("select id from producto where catalogo_id = %s and establecimiento_id = %s",
                          (cat, est["est"])).fetchone()[0]
    assert stock_y_promedio(admin, nuevo) == (Decimal("10.000"), Decimal("8.0000"))


def test_hu13_producto_nuevo_sin_precio_queda_pendiente(worker, canal, admin, enviar, est, modelo):
    """HU-13: no está en ningún lado y no se dice el precio: se crea con el precio pendiente y sigue la compra."""
    texto = "compré 5 litros de zqinsecto"
    modelo.extracciones[texto] = extraccion(item("zqinsecto", cantidad=5, unidad="l", categoria="insecticida"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == ("Compra: 5 l de Zqinsecto el jueves 3/12/2026.\n"
                       "- Zqinsecto: producto nuevo: insecticida, en litros, sin precio (queda pendiente para el "
                       "dueño).\n¿La cargo? Si algo está mal, decime qué cambia.")
    assert producto(admin, est, "Zqinsecto") is None                   # nada se crea antes del Sí
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    p = producto(admin, est, "Zqinsecto")
    assert p[1:4] == ("insecticida", "l", None)
    assert stock_y_promedio(admin, p[0]) == (Decimal("5.000"), None)


def test_rb28_producto_nuevo_con_precio_toma_el_de_la_compra(worker, canal, admin, enviar, est, modelo):
    texto = "compré 100 kilos de zqfosfato a 0,8 dólares el kilo"
    modelo.extracciones[texto] = extraccion(item("zqfosfato", cantidad=100, unidad="kg", precio=0.8,
                                                 precio_por="unidad", categoria="fertilizante"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert ("- Zqfosfato: a US$ 0,8 el kilo; producto nuevo: fertilizante, en kilos, su precio es el de esta "
            "compra.") in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    p = producto(admin, est, "Zqfosfato")
    assert stock_y_promedio(admin, p[0]) == (Decimal("100.000"), Decimal("0.8000"))


def test_rb28_categoria_y_unidad_que_no_se_deducen_se_preguntan(worker, canal, admin, enviar, est, modelo):
    texto = "compré 3 de zqcosa"
    modelo.extracciones[texto] = extraccion(item("zqcosa", cantidad=3))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("«Zqcosa» no está entre tus productos ni en el catálogo: lo agrego como nuevo. ¿Qué es?")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "3")
    assert r.texto == "¿«Zqcosa» se mide en litros o en kilos?\n1. Litros\n2. Kilos"
    r = conversar(worker, canal, enviar, est["tel_dueno"], "litros")
    assert r.texto.startswith("Compra: 3 l de Zqcosa")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert producto(admin, est, "Zqcosa")[1:3] == ("fungicida", "l")


def test_rb28_semilla_nueva_toma_el_cultivo_dicho_y_el_peso_tipico(worker, canal, admin, enviar, est, modelo):
    algodon = admin.execute("select id from cultivo where nombre = 'Algodón'").fetchone()[0]
    for kg in ("25", "25", "20"):
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, cultivo_id, kg_por_bolsa) "
                      "values (%s, %s, 'semilla', 'bolsa', %s, %s)",
                      (codigo_libre(admin, "semilla"), f"Algodon {uuid.uuid4().hex[:8]}", algodon, kg))
    texto = "compré 30 bolsas de zqfibra"
    modelo.extracciones[texto] = extraccion(item("zqfibra", cantidad=30, unidad="bolsa", categoria="semilla"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    lista = [c for c, in admin.execute("select nombre from cultivo order by codigo")]
    assert r.texto == "¿De qué cultivo es la semilla Zqfibra?" + "".join(f"\n{k}. {c}" for k, c in enumerate(lista, 1))
    r = conversar(worker, canal, enviar, est["tel_dueno"], "algodón")
    assert ("- Zqfibra: producto nuevo: semilla de Algodón, en bolsas de 25 kg (el peso típico), sin precio "
            "(queda pendiente para el dueño).") in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert producto(admin, est, "Zqfibra")[1:] == ("semilla", "bolsa", None, algodon, Decimal("25.00"))


@pytest.mark.parametrize("total, avisa", [("11130.2", False), ("11145.01", True)])
def test_no_avisa_un_cambio_de_precio_que_redondeado_es_el_mismo(worker, canal, enviar, est, modelo, total, avisa):
    """3,71006667 el litro contra 3,71: se muestran igual, así que no hay nada que decir (informe del 28/12/2026)."""
    with transaccion(worker.pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Zqaceite", categoria="coadyuvante", unidad="l", precio_usd="3.71")
    texto = f"compré 3000 litros de zqaceite, pagué {total} dólares"
    modelo.extracciones[texto] = extraccion(item("zqaceite", cantidad=3000, unidad="l", precio=float(total),
                                                 precio_por="total"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "- Zqaceite: " in r.texto and ("el precio de referencia pasa de US$ 3,71 a US$ 3,72" in r.texto) is avisa
    assert ("precio de referencia pasa" in r.texto) is avisa


# RB-29 y permisos (RB-18) ---------------------------------------------------------------------------------------------

def test_rb29_un_precio_cinco_veces_fuera_del_promedio_se_avisa_sin_frenar(worker, canal, admin, enviar, est, modelo):
    texto = "compré 10 litros de glifosato a 250 dólares el litro"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=10, unidad="l", precio=250,
                                                 precio_por="unidad"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "Glifosato 48%: ¿US$ 250,00 por litro? El promedio es US$ 4,00.\n¿La cargo? Si algo está mal, decime qué cambia." in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert len(compras(admin, est)) == 1


def test_rb18_el_encargado_sin_costos_ve_lo_que_dijo_y_nunca_lo_calculado(worker, canal, admin, enviar, est, modelo):
    texto = "compré 10 litros de glifosato a 250 dólares el litro"
    modelo.extracciones[texto] = extraccion(item("glifosato", cantidad=10, unidad="l", precio=250,
                                                 precio_por="unidad"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_encargado"], texto)
    assert r.texto == ("Compra: 10 l de Glifosato 48% el jueves 3/12/2026.\n"
                       "- Glifosato 48%: a US$ 250 el litro.\n"
                       "Ojo: el precio de Glifosato 48% se aleja mucho de lo habitual.\n"
                       "¿La cargo? Si algo está mal, decime qué cambia.")
    conversar(worker, canal, enviar, est["tel_encargado"], "si")
    assert compras(admin, est)[0][4] == est["encargado"]


def test_rb18_el_encargado_ve_la_lista_sin_precios(worker, canal, admin, pool, enviar, est):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    r = conversar(worker, canal, enviar, est["tel_encargado"], GLIFO)
    assert r.texto == "«glifosato»: ¿cuál?\n1. Glifosato 48%\n2. Glifosato 66%"


def test_el_encargado_con_costos_ve_el_total(worker, canal, admin, enviar, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert "Total: US$ 900." in conversar(worker, canal, enviar, est["tel_encargado"], GLIFO).texto


# Idempotencia y aislamiento ------------------------------------------------------------------------------------------

def test_hu04_el_mismo_mensaje_dos_veces_genera_una_sola_compra(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    for texto, id_canal in ((GLIFO, f"wamid.compra-{est['est']}"), ("Sí", f"wamid.si-compra-{est['est']}")):
        enviar(tel, texto, id_canal=id_canal)
        enviar(tel, texto, id_canal=id_canal)
        worker.procesar_todo()
    assert len(compras(admin, est)) == 1
    assert stock_y_promedio(admin, est["glifo"])[0] == Decimal("200.000")


def test_no_usa_productos_de_otro_establecimiento(worker, canal, admin, pool, enviar, est, modelo):
    otro = crear_establecimiento(admin, "Bot compras, otro")
    with como(pool, otro) as conn:
        prod.crear_producto(conn, nombre="Zqajeno", categoria="herbicida", unidad="l", precio_usd="9")
    texto = "compré 10 litros de zqajeno"
    modelo.extracciones[texto] = extraccion(item("zqajeno", cantidad=10, unidad="l", categoria="herbicida"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "producto nuevo: herbicida, en litros" in r.texto            # el ajeno no aparece: se crea en este


# Deshacer (RB-10, HU-03) -------------------------------------------------------------------------------------------

def test_hu03_deshacer_una_compra_le_saca_el_stock(worker, canal, admin, enviar, est):
    """La compra también se deshace por WhatsApp: muestra cuál es, la anula con el Sí y el stock vuelve (RF-13)."""
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, GLIFO, "Sí")
    assert stock_y_promedio(admin, est["glifo"])[0] == 200
    pregunta = conversar(worker, canal, enviar, tel, "deshacer")
    assert pregunta.texto.startswith("Tu última carga fue:\n\nCompra")
    assert pregunta.texto.endswith("¿La anulo?")
    assert pregunta.opciones == ["Sí", "Cancelar"]
    conversar(worker, canal, enviar, tel, "Sí")
    assert canal.ultimo().texto.startswith("Listo, anulé la compra")
    assert compras(admin, est) == [] and stock_y_promedio(admin, est["glifo"])[0] == 0
    assert admin.execute("select anulada_por, motivo_anulacion from compra where establecimiento_id = %s",
                         (est["est"],)).fetchall() == [(est["dueno"], "Deshecha por WhatsApp")]


@pytest.mark.parametrize("respuesta", ["Dos.", "Glifosato 66%", "el 66"])
def test_rb26_en_la_compra_se_elige_con_el_numero_en_palabras_o_el_nombre(worker, canal, pool, enviar, est, modelo,
                                                                          respuesta):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    assert "¿cuál?" in conversar(worker, canal, enviar, est["tel_dueno"], GLIFO).texto
    r = conversar(worker, canal, enviar, est["tel_dueno"], respuesta)
    assert r.texto.startswith("Compra: 200 l de Glifosato 66% el jueves 3/12/2026.")


def test_una_marca_en_litros_que_va_en_kilos_se_compra_en_kilos(worker, canal, admin, enviar, est, modelo):
    s = uuid.uuid4().hex[:6]
    nombre, marca = f"Zqgranulado{s}", f"zqmarca{s}"
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd, alias) "
                  "values (%s, %s, 'herbicida', 'kg', 7, %s)", (codigo_libre(admin, "herbicida"), nombre,
                                                                   [f"{marca} control max"]))
    texto = f"compré 20 litros de {marca}"
    modelo.extracciones[texto] = extraccion(item(marca, cantidad=20, unidad="l", categoria="herbicida"))
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == f"{nombre} se cuenta en kilos. ¿Cuánto {nombre} compraste? Decime la cantidad en kilos."
    r = conversar(worker, canal, enviar, est["tel_dueno"], "20")
    assert r.texto.startswith(f"Compra: 20 kg de {marca.capitalize()} (equivale a {nombre}) el jueves 3/12/2026.")


def test_sin_precio_el_de_referencia_se_corrige_antes_del_si(worker, canal, admin, enviar, est, modelo):
    """Decisión del 13/12/2026: en la confirmación se puede cambiar; entonces pasa a ser una compra con precio."""
    modelo.extracciones["compré 50 litros de glifosato"] = extraccion(item("glifosato", cantidad=50, unidad="l"))
    modelo.extracciones["a 5 dólares el litro"] = extraccion(item("glifosato", precio=5, precio_por="unidad"),
                                                            moneda="USD")
    conversar(worker, canal, enviar, est["tel_dueno"], "compré 50 litros de glifosato", "Corregir")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "a 5 dólares el litro")
    assert "- Glifosato 48%: a US$ 5 el litro; el precio de referencia pasa de US$ 4 a US$ 5." in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert stock_y_promedio(admin, est["glifo"]) == (Decimal("50.000"), Decimal("5.0000"))


def test_el_encargado_sin_costos_no_ve_el_precio_de_referencia(worker, canal, admin, enviar, est, modelo):
    """RB-18: ni el de referencia ni su cambio; solo lo que dijo."""
    modelo.extracciones["compré 50 litros de glifosato"] = extraccion(item("glifosato", cantidad=50, unidad="l"))
    r = conversar(worker, canal, enviar, est["tel_encargado"], "compré 50 litros de glifosato")
    assert r.texto == "Compra: 50 l de Glifosato 48% el jueves 3/12/2026.\n¿La cargo? Si algo está mal, decime qué cambia."
    r = conversar(worker, canal, enviar, est["tel_encargado"], "Cancelar")
    r = conversar(worker, canal, enviar, est["tel_encargado"], GLIFO)
    assert "a US$ 4,5 el litro." in r.texto                       # lo que dijo, sí
    assert "referencia" not in r.texto and "Total" not in r.texto


def test_bolsas_con_fraccion_se_confirman_enteras_y_el_total_dicho_no_cambia(worker, canal, admin, enviar, est, modelo):
    """Decisión del 17/12/2026: las bolsas van enteras, para arriba. Lo que se confirma es lo que se guarda."""
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    sem = admin.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, cultivo_id, kg_por_bolsa, "
                        "creado_por) values (%s, 'Zqsoja', 'semilla', 'bolsa', %s, 40, %s) returning id",
                        (est["est"], soja, est["dueno"])).fetchone()[0]
    texto = "compré 10 bolsas y media de zqsoja, pagué 1100 dólares"
    modelo.extracciones[texto] = extraccion(item("zqsoja", cantidad="10.5", unidad="bolsa", precio=1100,
                                                 precio_por="total"), moneda="USD")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("Compra: 11 bolsas de Zqsoja")
    assert "Total: US$ 1.100." in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock_y_promedio(admin, sem) == (Decimal("11.000"), Decimal("100.0000"))
    assert compras(admin, est)[-1][2] == Decimal("1100.00")
