"""Consulta de compras por el bot: «pasame las compras de la última semana», «¿a cuánto pagué el cletodim la última
vez?», «¿qué le compré a Pérez?» (RB-17, RB-18, HU-07, HU-08, RNF-16; aprobada el 26/12/2026).

El modelo solo elige el período, el producto y el proveedor. Las compras salen de listar_compras, la misma operación
del panel.
"""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import consulta_compras, consultas, prompts, textos
from micampo.bot.formato import formatear
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import compras as op
from micampo.operaciones import productos as prod
from micampo.operaciones.combustible import cargar_combustible, preparar_combustible

HOY = date(2026, 12, 3)
SEMANA = {"periodo": "ultimos_dias", "dias": 7}
DE_LA_SEMANA = ("Compras de los últimos 7 días (del 27/11 al 3/12): US$ 3.500\n"
                "- 1/12, Cletodim: 200 l a US$ 11,5, US$ 2.300\n"
                "- 1/12, Glifosato 66%: 200 l a US$ 6, US$ 1.200")


def comprar(conn, fecha, items, proveedor=None, moneda="USD"):
    return op.cargar_compra(conn, op.preparar_compra(
        hoy=HOY, fecha=fecha, moneda=moneda, proveedor=proveedor,
        items=[op.preparar_item(n, p, None, cantidad, precio) for n, (p, cantidad, precio) in enumerate(items)]))


@pytest.fixture
def est(admin, pool, dolar_actual):
    """1/12: glifosato y cletodim a Pérez Agro. 10/11: glifosato. 5/3: cletodim. Una compra anulada el 2/12."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot compras")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        e["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", concentracion_pct="66")
        e["cleto"] = prod.crear_producto(conn, nombre="Cletodim", categoria="herbicida", unidad="l")
        e["filtro"] = prod.crear_producto(conn, nombre="Filtro de aceite", categoria="repuesto", unidad="unidad",
                                          tipo_repuesto="filtro", modelo="John Deere 5075")
        comprar(conn, date(2026, 3, 5), [(e["cleto"], "100", "9")])
        comprar(conn, date(2026, 11, 10), [(e["glifo"], "300", "5")])
        comprar(conn, date(2026, 12, 1), [(e["glifo"], "200", "6"), (e["cleto"], "200", "11.5")], "Pérez Agro")
        op.anular_compra(conn, comprar(conn, date(2026, 12, 2), [(e["cleto"], "999", "99")]))
    return e


@pytest.fixture
def pedir(worker, canal, enviar, modelo):
    def _pedir(tel, **eleccion):
        texto = f"compras {sorted(eleccion.items())}"
        modelo.consultas[texto] = {"consulta": "compras", **eleccion}
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        enviar(tel, texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _pedir


def test_las_compras_de_la_ultima_semana(pedir, est):
    """Log del 17/12/2026: contestaba que no podía. La anulada no aparece."""
    assert pedir(est["tel_dueno"], **SEMANA) == DE_LA_SEMANA


def test_sin_periodo_los_ultimos_30_dias(pedir, est):
    respuesta = pedir(est["tel_dueno"]).split("\n")
    assert respuesta[0] == "Compras de los últimos 30 días (del 4/11 al 3/12): US$ 5.000"
    assert respuesta[-1] == "- 10/11, Glifosato 66%: 300 l a US$ 5, US$ 1.500" and len(respuesta) == 4


def test_de_un_producto_mira_el_ultimo_ano_con_la_mas_nueva_primero(pedir, est):
    """«¿A cuánto pagué el cletodim la última vez?»"""
    assert pedir(est["tel_dueno"], producto="cletodim") == (
        "Compras de cletodim en el último año (del 4/12/2025 al 3/12/2026): US$ 3.200\n"
        "En total: 300 l.\n"
        "- 1/12/2026, Cletodim: 200 l a US$ 11,5, US$ 2.300\n"
        "- 5/3/2026, Cletodim: 100 l a US$ 9, US$ 900")


def test_de_un_producto_en_un_periodo(pedir, est):
    assert pedir(est["tel_dueno"], producto="glifosato", periodo="mes", mes=11) == (
        "Compras de glifosato en noviembre de 2026 (del 1/11 al 30/11): US$ 1.500\n"
        "- 10/11, Glifosato 66%: 300 l a US$ 5, US$ 1.500")
    assert pedir(est["tel_dueno"], producto="glifosato", periodo="este_mes").startswith(
        "Compras de glifosato, este mes (del 1/12 al 3/12): US$ 1.200")


def test_de_un_proveedor(pedir, est):
    assert pedir(est["tel_dueno"], proveedor="perez").startswith(
        "Compras a perez en el último año (del 4/12/2025 al 3/12/2026): US$ 3.500\n- 1/12/2026, Cletodim")
    assert pedir(est["tel_dueno"], proveedor="Gómez") == (
        "No hay compras cargadas a Gómez en el último año (del 4/12/2025 al 3/12/2026). Hay 2 compras sin el proveedor "
        "cargado.")


def test_repuestos_y_productos_que_no_estan(pedir, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        comprar(conn, HOY, [(est["filtro"], "1", "30")])
    assert pedir(est["tel_dueno"], producto="filtros").endswith("- 3/12/2026, Filtro de aceite: 1 unidad a US$ 30, US$ 30")
    assert pedir(est["tel_dueno"], producto="zapallo") == "No encontré «zapallo» entre tus compras ni tus productos."


def test_sin_compras_en_el_periodo(pedir, est):
    assert pedir(est["tel_dueno"], periodo="hoy") == "No hay compras cargadas hoy (el 3/12)."
    assert pedir(est["tel_dueno"], producto="glifosato", periodo="hoy") == \
        "No hay compras cargadas de glifosato hoy (el 3/12)."


def test_un_periodo_que_no_se_entiende(pedir, est):
    assert pedir(est["tel_dueno"], periodo="anio", anio=2030) == consultas.NO_ENTENDI_PERIODO


def test_en_pesos_va_en_dolares_y_sin_precio_se_avisa(pedir, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        nuevo = prod.crear_producto(conn, nombre="Aceite", categoria="otro", unidad="l")
        comprar(conn, HOY, [(est["cleto"], "10", "12000")], moneda="ARS")
        comprar(conn, HOY, [(nuevo, "50", None)])
    assert pedir(est["tel_dueno"], periodo="hoy") == (
        "Compras de hoy (el 3/12): US$ 120\n"
        "- 3/12, Cletodim: 10 l a US$ 12, US$ 120\n"
        "- 3/12, Aceite: 50 l, sin precio\n"
        "Ojo: hay 1 producto sin precio; el total puede ser mayor.")


def test_muchas_compras_se_cortan_y_el_resto_va_sumado(pedir, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for k in range(1, 14):
            comprar(conn, HOY, [(est["glifo"], str(k), "10")])
    respuesta = pedir(est["tel_dueno"], periodo="hoy").split("\n")
    assert respuesta[0] == "Compras de hoy (el 3/12): US$ 910" and len(respuesta) == 12
    assert respuesta[1].endswith("US$ 130") and respuesta[-1] == "- Y 3 más en el panel: US$ 60"


def test_el_gasoil_comprado_es_la_consulta_de_gasoil(pedir, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        cargar_combustible(conn, preparar_combustible(hoy=HOY, tipo="compra", fecha=HOY, litros=5000))
    assert pedir(est["tel_dueno"], producto="gasoil").startswith("Gasoil en el último año")


# Permisos, aislamiento y mismos números que el panel --------------------------------------------------------------------

def test_el_encargado_sin_costos_ve_cantidades_sin_precios(pedir, est):
    """RB-18. Van por nombre y no por importe: el orden también lo diría."""
    assert pedir(est["tel_encargado"]) == (
        "Compras de los últimos 30 días (del 4/11 al 3/12):\n"
        "- 1/12, Cletodim: 200 l\n- 1/12, Glifosato 66%: 200 l\n- 10/11, Glifosato 66%: 300 l")


def test_el_encargado_sin_costos_no_ve_importes_en_ningun_caso(pedir, est, pool, admin):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for _ in range(13):
            comprar(conn, HOY, [(est["glifo"], "1", "10")])
        nuevo = prod.crear_producto(conn, nombre="Aceite", categoria="otro", unidad="l")
        comprar(conn, HOY, [(nuevo, "50", None)])
    for eleccion in ({}, {"producto": "glifosato"}, {"producto": "aceite"}, {"proveedor": "perez"}):
        respuesta = pedir(est["tel_encargado"], **eleccion)
        assert "US$" not in respuesta and "precio" not in respuesta, respuesta
    detalles = admin.execute("select detalle from evento_bot where establecimiento_id = %s and paso = 'ejecutado'",
                             (est["est"],)).fetchall()
    assert detalles and not any("total_usd" in d for (d,) in detalles)


def test_el_encargado_con_costos_ve_lo_mismo_que_el_dueno(pedir, est, admin):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert pedir(est["tel_encargado"], **SEMANA) == DE_LA_SEMANA


def test_aislamiento_otro_establecimiento(pedir, est, admin):
    otro = crear_establecimiento(admin, "Bot compras vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    assert pedir(tel).startswith("No hay compras cargadas")
    assert pedir(tel, producto="cletodim").startswith("No encontré «cletodim»")
    assert pedir(tel, proveedor="perez").startswith("No hay compras cargadas a perez")


def test_el_total_es_el_de_las_compras(pool, est):
    """HU-07: los mismos números que el panel, que muestra total_usd de cada compra."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        _texto, detalle = consulta_compras.responder(conn, {}, HOY)
        assert detalle["total_usd"] == str(sum(c.total_usd for c in op.listar_compras(conn, date(2026, 11, 4), HOY)))


# Esquema, prompt, ayuda y formato ------------------------------------------------------------------------------------------

def test_el_modelo_puede_elegir_compras():
    props = prompts.ESQUEMA_CONSULTA["properties"]
    assert set(props["consulta"]["enum"]) == set(consultas.CONSULTAS)
    assert "proveedor" in props and "proveedor" not in prompts.ESQUEMA_CONSULTA["required"]
    assert "- compras:" in prompts.SELECTOR_CONSULTA


def test_la_ayuda_nombra_las_compras():
    assert "las compras" in textos.AYUDA and "compraste" in consultas.NO_DISPONIBLE


def test_con_formato_de_whatsapp():
    assert formatear(DE_LA_SEMANA) == (
        "🛒 *Compras de los últimos 7 días 🗓️ (del 27/11 al 3/12):* US$ 3.500\n\n"
        "- 1/12, Cletodim: 200 l a US$ 11,5, US$ 2.300\n- 1/12, Glifosato 66%: 200 l a US$ 6, US$ 1.200")
