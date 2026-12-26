"""Cuánto es de insumos y cuánto de servicios, y cómo se nombran los lotes al preguntar por el gasto (RB-17, RB-18).

Logs del 26/12/2026: «Lote Acosta, 80 hectáreas y 130 hectáreas» no encontró el campo Julio Acosta ni sus lotes las 80
y las 130, y «¿me podés discriminar cuánto en servicio y cuánto en insumos?» repitió dos veces el total sin separar.
(Los nombres están cambiados.)
"""
from datetime import date

import pytest
from bot.test_consulta_gasto import elegir, est, labor, preguntar  # noqa: F401  (est es una fixture)
from db.helpers import crear_establecimiento
from micampo.bot import consulta_lote, prompts
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import gastos
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p

POR_LOTE = ("- Lote las 130 (Julio Acosta), Soja 2026/27 (en curso): US$ 1.300 (US$ 10/ha)\n"
            "- Lote las 80 (Julio Acosta), Soja 2026/27 (en curso): US$ 1.440 (US$ 18/ha)\n"
            "Total: US$ 2.740 (US$ 13,05/ha en 210 ha).\n")
RESUMEN = "Gasto en Julio Acosta, por lote:\n" + POR_LOTE + "Insumos US$ 640 y servicios US$ 2.100."
DESGLOSE = ("Gasto en Julio Acosta, por lote:\n"
            "- Lote las 130 (Julio Acosta), Soja 2026/27 (en curso): US$ 1.300 (US$ 10/ha). Insumos US$ 0 (US$ 0/ha) y "
            "servicios US$ 1.300 (US$ 10/ha).\n"
            "- Lote las 80 (Julio Acosta), Soja 2026/27 (en curso): US$ 1.440 (US$ 18/ha). Insumos US$ 640 (US$ 8/ha) y "
            "servicios US$ 800 (US$ 10/ha).\n"
            "Total: US$ 2.740 (US$ 13,05/ha en 210 ha).\n"
            "Insumos US$ 640 (US$ 3,05/ha) y servicios US$ 2.100 (US$ 10/ha).")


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


def test_discriminar_insumos_y_servicios_de_un_campo(worker, canal, enviar, acosta, modelo):
    texto = elegir(modelo, "¿Me podés discriminar cuánto gasté en servicio y cuánto en insumos?",
                   {"campo": "Julio Acosta", "desglose": True})
    assert preguntar(worker, canal, enviar, acosta["tel_dueno"], texto) == DESGLOSE


def test_el_encargado_sin_costos_no_ve_el_desglose(worker, canal, enviar, acosta, modelo):
    texto = elegir(modelo, "¿cuánto en insumos?", {"campo": "Julio Acosta", "desglose": True})
    assert preguntar(worker, canal, enviar, acosta["tel_encargado"], texto) == gastos.SIN_PERMISO


def test_aislamiento_el_campo_a_medias_de_otro_establecimiento(worker, canal, enviar, admin, acosta, modelo):
    otro = crear_establecimiento(admin, "Bot desglose vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    texto = elegir(modelo, "¿cuánto gasté en lo de Acosta?", {"lote": "Lote Acosta", "desglose": True})
    assert preguntar(worker, canal, enviar, tel, texto).startswith("No encontré «Lote Acosta»")


# El desglose en las demás consultas de gasto ---------------------------------------------------------------------------

@pytest.mark.parametrize("eleccion,renglones", [
    ({"lote": "lote 1"}, ["Insumos US$ 800 (US$ 7,62/ha) y servicios US$ 1.500 (US$ 14,29/ha)."]),
    ({"lote": "lote 2"}, ["Insumos US$ 0 (US$ 0/ha) y servicios US$ 500 (US$ 10/ha)."]),
    ({"lote": "lote 1", "campana": "anterior"},
     ["Insumos US$ 0 (US$ 0/ha), servicios US$ 800 (US$ 8/ha) y embolsado US$ 150 (US$ 1,5/ha)."]),
    ({"cultivo": "soja"}, ["- Lote 2: US$ 500 (US$ 10/ha). Insumos US$ 0 (US$ 0/ha) y servicios US$ 500 (US$ 10/ha).",
                           "Insumos US$ 800 (US$ 5,16/ha) y servicios US$ 2.000 (US$ 12,9/ha)."]),
    ({"campana": "actual"}, ["- Maíz 2026/27: US$ 600 (US$ 20/ha en 30 ha). Insumos US$ 0 (US$ 0/ha) y servicios US$ 600 "
                             "(US$ 20/ha).", "Entre todos los lotes: insumos US$ 800 y servicios US$ 2.600."]),
    ({"lote": "lote 1", "periodo": "mes", "mes": 11}, ["Insumos US$ 800 (US$ 7,62/ha) y servicios US$ 1.500 (US$ 14,29/ha)."]),
    ({"lote": "lote 1", "comparar": "anterior"},
     ["- Soja 2026/27: US$ 2.300 (US$ 21,9/ha en 105 ha). Insumos US$ 800 (US$ 7,62/ha) y servicios US$ 1.500 "
      "(US$ 14,29/ha)."]),
    ({"comparar": "anterior"}, ["- Campaña 2026/27: US$ 3.900 (US$ 21,08/ha en 185 ha). Insumos US$ 800 y servicios "
                                "US$ 2.600."]),
    ({"campo": "La Loma"}, ["- Lote 3, Maíz 2026/27 (en curso): US$ 600 (US$ 20/ha). Insumos US$ 0 (US$ 0/ha) y servicios "
                            "US$ 600 (US$ 20/ha)."]),
])
def test_el_desglose_vale_en_todas_las_consultas_de_gasto(worker, canal, enviar, est, modelo, eleccion, renglones):  # noqa: F811
    texto = elegir(modelo, "discriminámelo en insumos y servicios", {**eleccion, "desglose": True})
    respuesta = preguntar(worker, canal, enviar, est["tel_dueno"], texto).split("\n")
    for renglon in renglones:
        assert renglon in respuesta, "\n".join(respuesta)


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
    assert prompts.ESQUEMA_CONSULTA["properties"]["desglose"] == {"type": "boolean"}
    assert "desglose" not in prompts.ESQUEMA_CONSULTA["required"]          # opcional: no suma una unión
    assert "discriminar" in prompts.SELECTOR_CONSULTA
