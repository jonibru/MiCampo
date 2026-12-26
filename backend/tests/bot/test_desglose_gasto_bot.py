"""Cuánto es de insumos y cuánto de servicios, y cómo se nombran los lotes al preguntar por el gasto (RB-17, RB-18).

Logs del 26/12/2026: «Lote Acosta, 80 hectáreas y 130 hectáreas» no encontró el campo Julio Acosta ni sus lotes las 80
y las 130, y «¿me podés discriminar cuánto en servicio y cuánto en insumos?» repitió dos veces el total sin separar.
(Los nombres están cambiados.)
"""
from datetime import date
from decimal import Decimal

import pytest
from bot.test_consulta_gasto import elegir, est, labor, preguntar  # noqa: F401  (est es una fixture)
from db.helpers import crear_establecimiento
from micampo.bot import consulta_gasto, consulta_lote, prompts
from micampo.bot.formato import formatear
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import gastos
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p

POR_LOTE = ("- Lote las 130 (Julio Acosta), Soja 2026/27: US$ 1.300 (US$ 10/ha)\n"
            "- Lote las 80 (Julio Acosta), Soja 2026/27: US$ 1.440 (US$ 18/ha)\n"
            "Total: US$ 2.740 (US$ 13,05/ha en 210 ha).\n")
RESUMEN = "Gasto en Julio Acosta, por lote:\n" + POR_LOTE + "Insumos US$ 640 y servicios US$ 2.100."
TITULO = "Gasto en Julio Acosta, Soja 2026/27: US$ 2.740 (US$ 13,05/ha en 210 ha)\n"
SERVICIOS = "Servicios: US$ 2.100 (US$ 10/ha)\n- Siembra: US$ 2.100 (US$ 10/ha)"
INSUMOS = "Insumos: US$ 640 (US$ 3,05/ha)\n- Glifosato: US$ 640 (160 l)"
DESGLOSE = (TITULO + SERVICIOS + "\n" + INSUMOS + "\nPor lote:\n"
            "- Lote las 130: US$ 1.300 (US$ 10/ha)\n"
            "- Lote las 80: US$ 1.440 (US$ 18/ha)")


@pytest.fixture
def acosta(admin, pool, dolar_actual):
    """Julio Acosta: las 80 (siembra a US$ 10/ha con 2 l/ha de un producto a US$ 4) y las 130 (solo la siembra). Otro
    campo, Casa, también tiene un lote «las 80»."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot desglose")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        c.renombrar_campo(conn, e["campo"], "Casa")
        c.crear_lote(conn, e["campo"], "Lote las 80", "80")
        campo = c.crear_campo(conn, "Julio Acosta")
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        for nombre, ha, insumos in (("Lote las 80", "80", [lab.preparar_insumo(0, glifo, None, "l", "2")]),
                                    ("Lote las 130", "130", [])):
            e[nombre] = c.crear_lote(conn, campo, nombre, ha)
            labor(conn, e[nombre], "siembra", date(2026, 11, 15), ha, cultivo_id=soja, contratado=True,
                  precio_ha_declarado="10", insumos=insumos)
    return e


# Los audios del 26/12/2026 ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("eleccion", [
    {"lote": "Lote Acosta"},                                         # lo que eligió el modelo ese día
    {"campo": "Acosta"},
    {"campo": "Acosta", "lote": "80 hectáreas y 130 hectáreas"},
    {"campo": "Julio Acosta", "lote": "las 80 y las 130"},
])
def test_el_campo_nombrado_a_medias_y_sus_lotes_por_las_ha(worker, canal, enviar, acosta, modelo, eleccion):
    texto = elegir(modelo, "Decime qué gasto tuve en Lote Acosta, 80 hectáreas y 130 hectáreas.", eleccion)
    assert preguntar(worker, canal, enviar, acosta["tel_dueno"], texto) == RESUMEN


@pytest.mark.parametrize("desglose,respuesta", [("todo", DESGLOSE), ("servicios", TITULO + SERVICIOS),
                                                ("insumos", TITULO + INSUMOS)])
def test_discriminar_insumos_y_servicios_de_un_campo(worker, canal, enviar, acosta, modelo, desglose, respuesta):
    texto = elegir(modelo, "¿Me podés discriminar cuánto gasté en servicio y cuánto en insumos?",
                   {"campo": "Julio Acosta", "desglose": desglose})
    assert preguntar(worker, canal, enviar, acosta["tel_dueno"], texto) == respuesta


def test_el_encargado_sin_costos_no_ve_el_desglose(worker, canal, enviar, acosta, modelo):
    texto = elegir(modelo, "¿cuánto en insumos?", {"campo": "Julio Acosta", "desglose": "todo"})
    assert preguntar(worker, canal, enviar, acosta["tel_encargado"], texto) == gastos.SIN_PERMISO


def test_aislamiento_el_campo_a_medias_de_otro_establecimiento(worker, canal, enviar, admin, acosta, modelo):
    otro = crear_establecimiento(admin, "Bot desglose vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    texto = elegir(modelo, "¿cuánto gasté en lo de Acosta?", {"lote": "Lote Acosta", "desglose": "todo"})
    assert preguntar(worker, canal, enviar, tel, texto).startswith("No encontré «Lote Acosta»")


# El desglose en las demás consultas de gasto ---------------------------------------------------------------------------

@pytest.mark.parametrize("eleccion,renglones", [
    ({"lote": "lote 1"}, ["Gasto en el Lote 1, Soja 2026/27: US$ 2.300 (US$ 21,9/ha en 105 ha)",
                          "Servicios: US$ 1.500 (US$ 14,29/ha)", "- Siembra: US$ 1.000 (US$ 9,52/ha)",
                          "- Pulverización con mosquito: US$ 500 (US$ 4,76/ha)", "- Disco desencontrado: sin costo cargado",
                          "Insumos: US$ 800 (US$ 7,62/ha)", "- Glifosato: US$ 800 (200 l)"]),
    ({"lote": "lote 2"}, ["Servicios: US$ 500 (US$ 10/ha)", "Insumos: US$ 0 (US$ 0/ha)"]),
    ({"lote": "lote 1", "campana": "anterior"}, ["Embolsado: US$ 150 (US$ 1,5/ha)"]),
    ({"cultivo": "soja"}, ["Gasto en la campaña Soja 2026/27: US$ 2.800 (US$ 18,06/ha en 155 ha)",
                           "Servicios: US$ 2.000 (US$ 12,9/ha)", "- Glifosato: US$ 800 (200 l)", "Por lote:",
                           "- Lote 2: US$ 500 (US$ 10/ha)"]),
    ({"campana": "actual"}, ["Servicios: US$ 2.600 (US$ 14,05/ha)", "- Siembra: US$ 2.100 (US$ 11,35/ha)",
                             "Insumos: US$ 800 (US$ 4,32/ha)", "- Glifosato: US$ 800 (200 l)", "Por cultivo:",
                             "- Maíz 2026/27: US$ 600 (US$ 20/ha en 30 ha)", "- Desmontes: US$ 500 (5 ha)"]),
    ({"lote": "lote 1", "periodo": "mes", "mes": 11}, ["Servicios: US$ 1.500 (US$ 14,29/ha)",
                                                       "- Glifosato: US$ 800 (200 l)"]),
    ({"lote": "lote 1", "comparar": "anterior"},
     ["- Soja 2026/27: US$ 2.300 (US$ 21,9/ha en 105 ha). Insumos US$ 800 (US$ 7,62/ha) y servicios US$ 1.500 "
      "(US$ 14,29/ha)."]),
    ({"comparar": "anterior"}, ["- Campaña 2026/27: US$ 3.900 (los cultivos, US$ 18,38/ha en 185 ha). Insumos US$ 800 y "
                                "servicios US$ 2.600."]),
    ({"campo": "La Loma"}, ["- Lote 3, Maíz 2026/27: US$ 600 (US$ 20/ha). Insumos US$ 0 (US$ 0/ha) y servicios "
                            "US$ 600 (US$ 20/ha).", consulta_gasto.PEDIR_DETALLE]),
])
def test_el_desglose_vale_en_todas_las_consultas_de_gasto(worker, canal, enviar, est, modelo, eleccion, renglones):  # noqa: F811
    texto = elegir(modelo, "discriminámelo en insumos y servicios", {**eleccion, "desglose": "todo"})
    respuesta = preguntar(worker, canal, enviar, est["tel_dueno"], texto).split("\n")
    for renglon in renglones:
        assert renglon in respuesta, "\n".join(respuesta)


def test_el_desglose_suma_lo_mismo_que_el_total(pool, est):  # noqa: F811
    """El detalle sale de otra cuenta que los totales: tienen que dar igual (HU-07)."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        g = gastos.gasto_lote(conn, est["lote"])[0]
        periodo = (date(2026, 11, 1), date(2026, 11, 30))
        for total, d in ((g, gastos.detalle_ciclos(conn, [g.ciclo_id])),
                         (gastos.gasto_periodo(conn, *periodo), gastos.detalle_periodo(conn, *periodo, None))):
            assert sum(s.total_usd for s in d.servicios) == total.servicios_usd
            assert sum(i.total_usd for i in d.insumos) == total.insumos_usd


@pytest.mark.parametrize("por_lote,lotes,dice", [
    ([1], 1, ""), ([1, 1], 2, ""), ([3], 1, ", 3 veces"), ([2], 2, ", 2 veces"), ([2, 2], 2, ", 2 en cada lote"),
    ([2, 2], 3, ", 4 en total"), ([3, 2], 2, ", 5 en total"), ([2, 2], None, ", 4 en total")])
def test_cuantas_veces_se_hizo_una_labor(por_lote, lotes, dice):
    assert consulta_gasto._veces(por_lote, lotes) == dice


def test_labores_repetidas_y_resiembra(worker, canal, enviar, pool, acosta, modelo):
    """Pedido del 26/12/2026: varias pulverizaciones van juntas, con cuántas fueron; la resiembra, aparte."""
    with transaccion(pool, acosta["dueno"], acosta["est"], "panel") as conn:
        for nombre, ha in (("Lote las 80", "80"), ("Lote las 130", "130")):
            for dia in (20, 25):
                labor(conn, acosta[nombre], "pulverizacion_mosquito", date(2026, 11, dia), ha, contratado=True,
                      precio_ha_declarado="3")
        soja = conn.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
        labor(conn, acosta["Lote las 80"], "siembra", date(2026, 11, 28), "20", cultivo_id=soja, contratado=True,
              precio_ha_declarado="10", resiembra=True)
    texto = elegir(modelo, "¿cuánto en servicios?", {"campo": "Julio Acosta", "desglose": "servicios"})
    assert preguntar(worker, canal, enviar, acosta["tel_dueno"], texto).split("\n")[1:] == [
        "Servicios: US$ 3.560 (US$ 16,95/ha)",
        "- Siembra: US$ 2.100 (US$ 10/ha)",
        "- Pulverización con mosquito, 2 en cada lote: US$ 1.260 (US$ 6/ha)",
        "- Resiembra: US$ 200 (US$ 0,95/ha)"]


@pytest.mark.parametrize("desglose,esta,no_esta", [("insumos", "Insumos: ", ("Servicios", "Por cultivo")),
                                                   ("servicios", "Servicios: ", ("Insumos", "Por cultivo"))])
def test_una_sola_parte_en_todo_el_establecimiento(worker, canal, enviar, est, modelo, desglose, esta, no_esta):  # noqa: F811
    texto = elegir(modelo, "¿y en total?", {"desglose": desglose})
    respuesta = preguntar(worker, canal, enviar, est["tel_dueno"], texto)
    assert respuesta.startswith("Gasto del establecimiento en la campaña 2026/27") and esta in respuesta
    assert not any(x in respuesta for x in no_esta)


def test_muchos_insumos_se_cortan_y_el_resto_va_sumado():
    def detalle(n):
        return gastos.DetalleGasto([], [gastos.InsumoUsado(None, f"P{k}", "l", Decimal(k), Decimal(100 - k), 0)
                                        for k in range(1, n + 1)])
    x = consulta_gasto._Suma(Decimal(0), Decimal(0), Decimal(0))
    lineas = consulta_gasto._partes(x, detalle(13), "insumos", Decimal(1))
    assert len(lineas) == 12 and lineas[-1] == "- Y 3 más: US$ 264"
    assert consulta_gasto._partes(x, detalle(11), "insumos", Decimal(1))[-1] == "- P11: US$ 89 (11 l)"


def test_un_insumo_sin_precio_se_dice():
    i = gastos.InsumoUsado(None, "Randap", "bolsa", Decimal(1), Decimal(0), 1)
    assert consulta_gasto._insumo(i) == "- Randap: sin precio (1 bolsa)"


def test_el_desglose_con_formato_de_whatsapp():
    assert formatear(DESGLOSE) == (
        "💰 Gastos en *Julio Acosta*\nSoja 2026/27\n---\n*US$ 2.740*\n*US$ 13,05/ha* en 210 ha\n---\n\n"
        "🚜 *Servicios: US$ 2.100* (US$ 10/ha)\n- Siembra: US$ 2.100 (US$ 10/ha)\n\n"
        "🧪 *Insumos: US$ 640* (US$ 3,05/ha)\n- Glifosato: US$ 640 (160 l)\n\n"
        "Por lote:\n- Lote las 130: US$ 1.300 (US$ 10/ha)\n"
        "- Lote las 80: US$ 1.440 (US$ 18/ha)")


@pytest.mark.parametrize("liso,con_formato", [
    ("Gasto en el Lote las 80 (Gustavo Lasarzuk), Soja 2026/27: US$ 8.842 (US$ 110,53/ha en 80 ha).\n"
     "Insumos US$ 6.282 y servicios US$ 2.560.",
     "💰 Gastos en el *Lote las 80*, campo *Gustavo Lasarzuk*\nSoja 2026/27\n---\n*US$ 8.842*\n"
     "*US$ 110,53/ha* en 80 ha\n---\n*Insumos: US$ 6.282*\n*Servicios: US$ 2.560*"),
    ("Gasto en el Lote 1 (Campo Casa), Soja 2025/26 (cerrado el 10/4/2026): US$ 950 (US$ 9,5/ha en 100 ha).\n"
     "Insumos US$ 0, servicios US$ 800 y embolsado US$ 150.",
     "💰 Gastos en el *Lote 1*, *Campo Casa*\nSoja 2025/26 (cerrado el 10/4/2026)\n---\n*US$ 950*\n"
     "*US$ 9,5/ha* en 100 ha\n---\n*Insumos: US$ 0*\n*Servicios: US$ 800*\n*Embolsado: US$ 150*"),
    ("Gasto en La Loma, por lote:\n- Lote 1, Soja 2026/27: US$ 500 (US$ 10/ha)\nTotal: US$ 500 (US$ 10/ha en 50 ha).\n"
     "Insumos US$ 0 y servicios US$ 500.",
     "💰 Gastos en *La Loma*, por lote:\n\n- Lote 1, Soja 2026/27: US$ 500 (US$ 10/ha)\n\n"
     "---\nTotal: *US$ 500*\n*US$ 10/ha* en 50 ha\n---\n*Insumos: US$ 0*\n*Servicios: US$ 500*"),
    ("Gasto en el Lote 1 en noviembre de 2026 (del 1/11 al 30/11): US$ 2.300 (US$ 21,9/ha en 105 ha).\n"
     "Insumos US$ 800 y servicios US$ 1.500.",
     "💰 Gastos en el *Lote 1*\nNoviembre de 2026 🗓️ (del 1/11 al 30/11)\n---\n*US$ 2.300*\n"
     "*US$ 21,9/ha* en 105 ha\n---\n*Insumos: US$ 800*\n*Servicios: US$ 1.500*"),
    ("Gasto en la campaña Soja 2026/27: US$ 2.800 (US$ 18,06/ha en 155 ha), en 2 lotes.",
     "💰 Gastos en la campaña Soja 2026/27\n2 lotes\n---\n*US$ 2.800*\n*US$ 18,06/ha* en 155 ha"),
    ("Gasto del establecimiento en la campaña 2026/27 (del 1/5/2026 al 30/4/2027): US$ 3.900.",
     "💰 Gastos del establecimiento\nCampaña 2026/27 🗓️ (del 1/5/2026 al 30/4/2027)\n---\n*US$ 3.900*"),
    ("Gasto del establecimiento este mes (del 1/12 al 26/12): US$ 2.800.",
     "💰 Gastos del establecimiento\nEste mes 🗓️ (del 1/12 al 26/12)\n---\n*US$ 2.800*"),
])
def test_el_esquema_del_gasto(liso, con_formato):
    """Cada dato en su renglón y las partes separadas; en negrita, el lugar, el total, su costo por ha y lo que
    separa servicios de insumos (26/12/2026)."""
    assert formatear(liso) == con_formato


# Cómo se nombra el lugar -----------------------------------------------------------------------------------------------

@pytest.fixture
def lugares(pool, acosta):
    with transaccion(pool, acosta["dueno"], acosta["est"], "panel") as conn:
        c.crear_lote(conn, c.crear_campo(conn, "Pedro Rojas"), "Norte", "50")
        c.crear_lote(conn, c.crear_campo(conn, "Luis Rojas"), "Sur", "50")
        c.crear_lote(conn, acosta["campo"], "Molino", "60")
        c.crear_lote(conn, c.crear_campo(conn, "El Molino Viejo"), "Bajo", "60")
        yield lambda lote, campo=None: consulta_lote.resolver_lugar(conn, lote, campo)


def test_varios_lotes_de_campos_distintos(lugares):
    lugar = lugares("las 130 de Julio Acosta y el Norte de Pedro Rojas")
    assert lugar.es_campo and lugar.en == "Lote las 130 (Julio Acosta) y Norte (Pedro Rojas)"
    assert len(lugar.lote_ids) == 2


def test_un_lote_dicho_por_sus_hectareas(lugares, acosta):
    assert lugares("las 130 hectáreas").lote_ids == [acosta["Lote las 130"]]
    assert lugares("80 has", "Acosta").lote_ids == [acosta["Lote las 80"]]


def test_si_falta_uno_de_los_lotes_se_dice_cual(lugares):
    """No se contesta por uno solo como si fueran los dos."""
    assert lugares("las 130 y las 200", "Acosta").startswith("No encontré «las 200»")


def test_un_nombre_a_medias_de_dos_campos_no_se_adivina(lugares):
    assert lugares("Rojas").startswith("No encontré «Rojas»")


def test_un_lote_con_ese_nombre_va_antes_que_un_campo_a_medias(lugares):
    assert lugares("molino").en == "Molino (Casa)"


def test_el_modelo_puede_pedir_el_desglose():
    assert prompts.ESQUEMA_CONSULTA["properties"]["desglose"]["enum"] == ["todo", "servicios", "insumos"]
    assert "desglose" not in prompts.ESQUEMA_CONSULTA["required"]          # opcional: no suma una unión
    assert "discriminar" in prompts.SELECTOR_CONSULTA
