"""IVA por el bot (pedido del 26/12/2026; RB-07, RB-17, RB-18): apagado no se nombra; prendido va una sola vez, al final de
la compra y aparte del gasto del lote.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot.formato import formatear
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import compras as com
from micampo.operaciones import iva
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as prod

HOY = date(2026, 12, 3)


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot IVA")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    with como(pool, e) as conn:
        iva.fijar_muestra_iva(conn, True)
        e["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="5")
        e["urea"] = prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="0.6")
    return e


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def item(producto, cantidad, unidad, precio):
    return {"producto": producto, "cantidad": cantidad, "unidad": unidad, "precio": precio, "precio_por": "unidad"}


GLIFO, UREA = item("glifosato", 420, "l", 5), item("urea", 3000, "kg", 0.6)
NOTA = "El precio queda como nota: no suma a los costos."
PREGUNTA = "¿La cargo? Si algo está mal, decime qué cambia."


@pytest.fixture
def decir(worker, canal, enviar, modelo):
    """Un mensaje, con lo que extraería el modelo."""
    def _decir(tel, texto, extraido=None):
        if extraido is not None:
            modelo.extracciones[texto] = extraido
        enviar(tel, texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _decir


@pytest.fixture
def consultar(worker, canal, enviar, modelo):
    def _consultar(tel, consulta, **eleccion):
        texto = f"{consulta} {sorted(eleccion.items())}"
        modelo.consultas[texto] = {"consulta": consulta, **eleccion}
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        enviar(tel, texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _consultar


def test_la_compra_muestra_el_iva_una_sola_vez_al_final(decir, est, admin):
    texto = decir(est["tel_dueno"], "compré glifosato y urea", {"items": [GLIFO, UREA], "moneda": "USD"})
    assert texto.endswith("- Glifosato: a US$ 5 el litro.\n- Urea: a US$ 0,6 el kilo.\n"
                          "Costo: US$ 3.900\n+IVA 21%: US$ 441\n+IVA 10,5%: US$ 189\nCosto total con IVA: US$ 4.530\n"
                          + PREGUNTA)
    decir(est["tel_dueno"], "sí")
    assert admin.execute("select total_usd from compra where establecimiento_id = %s",
                         (est["est"],)).fetchone()[0] == Decimal("3900.00")


def test_dicho_con_iva_se_separa_y_no_se_suma_de_nuevo(decir, est, admin):
    texto = decir(est["tel_dueno"], "compré glifosato a 12,1 con IVA",
                  {"items": [item("glifosato", 100, "l", 12.1)], "moneda": "USD", "iva": "incluido"})
    assert "- Glifosato: a US$ 12,1 el litro con IVA (US$ 10 el litro sin IVA); el precio de referencia pasa de US$ 5 a US$ 10." in texto
    assert "Costo: US$ 1.000\n+IVA 21%: US$ 210\nCosto total con IVA: US$ 1.210\n" in texto
    # «no, es más IVA» lo corrige.
    texto = decir(est["tel_dueno"], "no, es más IVA", {"iva": "aparte"})
    assert "Costo: US$ 1.210\n+IVA 21%: US$ 254,1\nCosto total con IVA: US$ 1.464,1\n" in texto


def test_una_compra_en_pesos(decir, est):
    texto = decir(est["tel_dueno"], "compré glifosato en pesos",
                  {"items": [item("glifosato", 100, "l", 10000)], "moneda": "ARS"})
    assert ("Costo: $ 1.000.000 (US$ 1.000)\n+IVA 21%: $ 210.000\nCosto total con IVA: $ 1.210.000 (US$ 1.210)\n") in texto


def test_apagado_no_se_nombra_nunca(decir, consultar, est, pool, admin):
    with como(pool, est) as conn:
        iva.fijar_muestra_iva(conn, False)
    dichos = [decir(est["tel_dueno"], "compré glifosato a 5 con IVA", {"items": [GLIFO], "moneda": "USD", "iva": "incluido"}),
              decir(est["tel_dueno"], "sí"),
              decir(est["tel_dueno"], "hoy compré 1000 litros de gasoil a 1210",
                    {"movimiento": "compra", "litros": 1000, "precio_litro": 1210, "fecha_dicha": "hoy", "iva": "incluido"}),
              decir(est["tel_dueno"], "sí"),
              consultar(est["tel_dueno"], "compras"), consultar(est["tel_dueno"], "gasoil"),
              consultar(est["tel_dueno"], "gasto", lote="lote 1")]
    assert not [t for t in dichos if "IVA" in t]
    assert "Total: US$ 2.100." in dichos[0] and "Total: $ 1.210.000 (US$ 1.210)." in dichos[2]
    # El precio queda como se dijo, igual que antes de este cambio.
    assert admin.execute("select precio_unitario, precio_con_iva from compra_item where establecimiento_id = %s",
                         (est["est"],)).fetchone() == (Decimal("5.0000"), None)


def test_el_encargado_sin_costos_no_ve_iva_pero_se_guarda_bien(decir, est, admin):
    texto = decir(est["tel_encargado"], "compré glifosato a 12,1 con IVA",
                  {"items": [item("glifosato", 100, "l", 12.1)], "moneda": "USD", "iva": "incluido"})
    assert "a US$ 12,1 el litro" in texto and "IVA" not in texto
    decir(est["tel_encargado"], "sí")
    assert admin.execute("select precio_unitario, precio_con_iva from compra_item where establecimiento_id = %s",
                         (est["est"],)).fetchone() == (Decimal("10.0000"), Decimal("12.1000"))
    texto = decir(est["tel_encargado"], "hoy compré 1000 litros de gasoil a 1210",
                  {"movimiento": "compra", "litros": 1000, "precio_litro": 1210, "fecha_dicha": "hoy"})
    assert "Precio: $ 1.210 el litro." in texto and "IVA" not in texto


GASOIL = {"movimiento": "compra", "litros": 1000, "precio_litro": 1210, "moneda": "ARS", "fecha_dicha": "hoy"}


def test_el_gasoil_trae_el_iva_adentro_salvo_que_se_diga(decir, consultar, est, admin):
    texto = decir(est["tel_dueno"], "hoy compré 1000 litros de gasoil a 1210", GASOIL)
    assert ("Precio: $ 1.210 el litro.\nIVA: incluido en ese precio.\nCosto: $ 1.000.000 (US$ 1.000)\n+IVA 21%: $ 210.000\n"
            f"Costo total con IVA: $ 1.210.000 (US$ 1.210)\n{NOTA}\n") in texto
    texto = decir(est["tel_dueno"], "es más IVA", {"iva": "aparte"})
    assert ("IVA: aparte, ese precio es sin IVA.\nCosto: $ 1.210.000 (US$ 1.210)\n+IVA 21%: $ 254.100\n"
            "Costo total con IVA: $ 1.464.100 (US$ 1.464,1)\n") in texto
    decir(est["tel_dueno"], "sí")
    assert admin.execute("select precio_litro, precio_con_iva from combustible where establecimiento_id = %s",
                         (est["est"],)).fetchone() == (Decimal("1210.0000"), False)
    texto = consultar(est["tel_dueno"], "gasoil")
    assert ("Precio anotado, no suma a los costos.\nCosto: US$ 1.210\n+IVA 21%: US$ 254,1\n"
            "Costo total con IVA: US$ 1.464,1\n") in texto


def test_la_consulta_de_compras_lo_suma_una_vez_al_final(consultar, est, pool):
    with como(pool, est) as conn:
        for cantidad in ("200", "220"):
            com.cargar_compra(conn, com.preparar_compra(hoy=HOY, fecha=HOY, moneda="USD",
                                                        items=[com.preparar_item(0, est["glifo"], None, cantidad, "5")]))
        com.cargar_compra(conn, com.preparar_compra(hoy=HOY, fecha=HOY, moneda="USD",
                                                    items=[com.preparar_item(0, est["urea"], None, "3000", "0.6")]))
    final = "\nCosto: US$ 3.900\n+IVA 21%: US$ 441\n+IVA 10,5%: US$ 189\nCosto total con IVA: US$ 4.530"
    texto = consultar(est["tel_dueno"], "compras")
    assert texto.startswith("Compras de los últimos 30 días (del 4/11 al 3/12): US$ 3.900\n- ") and texto.endswith(final)
    # De un solo producto, solo el suyo.
    assert consultar(est["tel_dueno"], "compras", producto="urea").endswith(
        "\nCosto: US$ 1.800\n+IVA 10,5%: US$ 189\nCosto total con IVA: US$ 1.989")
    assert "IVA" not in consultar(est["tel_encargado"], "compras")


@pytest.fixture
def aplicado(est, pool, admin):
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with como(pool, est) as conn:
        lab.cargar_labor(conn, lab.preparar_labor(
            hoy=HOY, lote_id=est["lote"], tipo_labor="siembra", fecha=date(2026, 12, 1), ha="100", cultivo_id=soja,
            contratado=True, precio_ha_declarado="10",
            insumos=[lab.preparar_insumo(0, est["glifo"], None, "l", "4.2"), lab.preparar_insumo(1, est["urea"], None, "kg", "30")]))
    return est


APARTE = "Aparte, IVA de insumos: US$ 630 (21%: US$ 441 y 10,5%: US$ 189)."


def test_el_gasto_del_lote_lo_dice_aparte_sin_sumarlo(consultar, aplicado):
    texto = consultar(aplicado["tel_dueno"], "gasto", lote="lote 1")
    assert texto == ("Gasto en el Lote 1, Soja 2026/27: US$ 4.900 (US$ 49/ha en 100 ha).\n"
                     f"Insumos US$ 3.900 y servicios US$ 1.000.\n{APARTE}")
    assert formatear(texto) == ("💰 Gastos en el *Lote 1*\nSoja 2026/27\n---\n*US$ 4.900*\n*US$ 49/ha* en 100 ha\n---\n"
                                f"*Insumos: US$ 3.900*\n*Servicios: US$ 1.000*\n\n{APARTE}")


@pytest.mark.parametrize("eleccion", [
    {"cultivo": "soja"}, {"campana": "actual"}, {"periodo": "ultimos_dias", "dias": 7}, {"campo": "Campo"},
    {"lote": "lote 1", "desglose": "todo"}, {"lote": "lote 1", "desglose": "insumos"},
    {"campana": "actual", "desglose": "insumos"}, {"campana": "actual", "desglose": "todo"},
    {"lote": "lote 1", "periodo": "ultimos_dias", "dias": 7, "desglose": "todo"},
])
def test_va_una_sola_vez_en_cada_total(consultar, aplicado, eleccion):
    texto = consultar(aplicado["tel_dueno"], "gasto", **eleccion)
    assert texto.count(APARTE) == 1 and texto.count("IVA") == 1, texto


def test_no_va_si_piden_solo_servicios_ni_en_una_comparacion(consultar, aplicado):
    tel = aplicado["tel_dueno"]
    assert "IVA" not in consultar(tel, "gasto", lote="lote 1", desglose="servicios")
    assert "IVA" not in consultar(tel, "gasto", campana="actual", comparar="anterior")


def test_el_formato_de_whatsapp_de_la_compra(decir, est):
    texto = formatear(decir(est["tel_dueno"], "compré glifosato y urea", {"items": [GLIFO, UREA], "moneda": "USD"}))
    assert ("\n\n💰 *Costo:* US$ 3.900\n*+IVA 21%:* US$ 441\n*+IVA 10,5%:* US$ 189\n*Costo total con IVA:* US$ 4.530\n\n"
            "👉 *¿La cargo?") in texto
