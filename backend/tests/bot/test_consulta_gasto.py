"""Consulta de gasto en el bot: «¿cuánto se va gastando en el lote 1?», «¿cuánto llevo gastado en la campaña de soja
26/27?», «¿cuánto se gastó en el lote 1 el año pasado?» (RN-10, RN-18, RN-20, RF-39, RB-17, RB-18, HU-07, HU-08,
RNF-16; decisiones del 15/12/2026).

- El gasto del lote es el de su ciclo en curso o, si no tiene, el del último cerrado; también por campaña o cultivo.
- El desmonte es gasto del establecimiento: se aclara aparte y no suma.
- Las labores con costo incompleto suman lo que tienen y se avisa.
- «La campaña» sin grano: se pide el grano, no se suman granos distintos.
- Solo el dueño o el encargado con costos habilitados.
"""
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.bot import consulta_gasto, consultas, prompts, textos
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.fechas import ZONA
from micampo.operaciones import campos as c
from micampo.operaciones import desmontes as des
from micampo.operaciones.combustible import cargar_combustible, preparar_combustible
from micampo.operaciones import gastos
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.panel.auth import VerificadorTokens

HOY = date(2026, 12, 3)

LOTE1 = "¿cuánto se va gastando en el lote 1?"
ANIO_PASADO = "¿cuánto se gastó en el lote 1 el año pasado?"
CAMPANA_SOJA = "¿cuánto llevo gastado en la campaña de soja 26/27?"
CAMPANA_SIN_GRANO = "¿cuánto gasté en la campaña 26/27?"
MAIZ = "¿cuánto llevo gastado en el maíz?"
ESTE_LOTE = "¿cuánto se gastó en este lote?"
CAMPO = "¿cuánto se gastó en La Loma?"
ARROZ = "¿cuánto gasté en el arroz?"
VIEJA = "¿cuánto se gastó en el lote 1 en la campaña 24/25?"

ELECCIONES = {
    LOTE1: {"lote": "lote 1"},
    ANIO_PASADO: {"lote": "lote 1", "campana": "anterior"},
    CAMPANA_SOJA: {"cultivo": "soja", "campana": "anio", "anio": 2026},
    CAMPANA_SIN_GRANO: {"campana": "anio", "anio": 2026},
    MAIZ: {"cultivo": "maíz"},
    ESTE_LOTE: {"lote": "este"},
    CAMPO: {"campo": "La Loma"},
    ARROZ: {"cultivo": "arroz"},
    VIEJA: {"lote": "lote 1", "campana": "anio", "anio": 2024},
}

GASTO_LOTE1 = (
    "Gasto en el Lote 1, Soja 2026/27: US$ 2.300 (US$ 21,9/ha en 105 ha).\n"
    "Insumos US$ 800 y servicios US$ 1.500.\n"
    "Ojo: 1 labor tiene el costo incompleto; el total puede ser mayor:\n"
    "- Disco desencontrado del 25/11/2026: falta el valor de referencia de Disco desencontrado.\n"
    "Aparte, el desmonte de 5 ha del 10/5/2026: US$ 500, gasto del establecimiento (no suma al lote).")
DISCO = "- Disco desencontrado del 25/11/2026 en el Lote 1: falta el valor de referencia de Disco desencontrado."


def labor(conn, lote, tipo, fecha, ha, **kw):
    return lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=fecha, ha=ha,
                                                     **kw))


@pytest.fixture
def est(admin, pool, dolar_actual):
    """La Loma. Lote 1: Soja 2025/26 (siembra 100 ha a US$ 8, embolsado US$ 150, cerrado el 10/4), desmonte de 5 ha
    a US$ 100 (10/5) y Soja 2026/27 (siembra 100 ha a US$ 10, mosquito 100 ha a US$ 5 con glifosato 2 l/ha a US$ 4,
    disco sin precio y una fertilización anulada). Lote 2: Soja 2026/27 (50 ha a US$ 10). Lote 3: Maíz 2026/27
    (30 ha a US$ 20)."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot gastos")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    maiz = admin.execute("select id from cultivo where nombre = 'Maíz'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        c.renombrar_campo(conn, e["campo"], "La Loma")
        labor(conn, e["lote"], "siembra", date(2025, 11, 10), "100", cultivo_id=soja, contratado=True,
              precio_ha_declarado="8")
        e["ciclo_viejo"] = lab.cerrar_lote(conn, e["lote"], date(2026, 4, 10), HOY)
        des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=e["lote"], fecha=date(2026, 5, 10), ha="5", importe="100", por="ha", moneda="USD"))
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        labor(conn, e["lote"], "siembra", date(2026, 11, 15), "100", cultivo_id=soja, contratado=True,
              precio_ha_declarado="10")
        labor(conn, e["lote"], "pulverizacion_mosquito", date(2026, 11, 20), "100", contratado=True,
              precio_ha_declarado="5", insumos=[lab.preparar_insumo(0, glifo, None, "l", "2")])
        labor(conn, e["lote"], "disco", date(2026, 11, 25), "100")
        lab.anular_labor(conn, labor(conn, e["lote"], "fertilizacion", date(2026, 11, 26), "100", contratado=True,
                                     precio_ha_declarado="7"))
        e["lote2"] = c.crear_lote(conn, e["campo"], "Lote 2", "50")
        labor(conn, e["lote2"], "siembra", date(2026, 11, 20), "50", cultivo_id=soja, contratado=True,
              precio_ha_declarado="10")
        e["lote3"] = c.crear_lote(conn, e["campo"], "Lote 3", "30")
        labor(conn, e["lote3"], "siembra", date(2026, 11, 22), "30", cultivo_id=maiz, contratado=True,
              precio_ha_declarado="20")
    admin.execute("insert into cosecha (establecimiento_id, ciclo_id, fecha, kg, destino, costo_embolsado_usd, "
                  "creado_por, origen) values (%s, %s, '2026-04-05', 300000, 'bolson', 150, %s, 'panel')",
                  (e["est"], e["ciclo_viejo"], e["dueno"]))
    return e


@pytest.fixture(autouse=True)
def _elecciones(modelo):
    for texto, eleccion in ELECCIONES.items():
        modelo.consultas[texto] = {"consulta": "gasto", **eleccion}
        modelo.clasificaciones[texto] = Clasificacion("consulta")


def preguntar(worker, canal, enviar, tel, texto):
    enviar(tel, texto)
    worker.procesar_todo()
    return canal.ultimo().texto


# Lote -------------------------------------------------------------------------------------------------------------

def test_gasto_del_lote_en_curso(worker, canal, admin, enviar, est, modelo):
    m = enviar(est["tel_dueno"], LOTE1)
    worker.procesar_todo()
    assert canal.ultimo().texto == GASTO_LOTE1
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "consulta_respondida"
    assert sorted(x[0] for x in modelo.llamadas) == ["clasificar", "elegir_consulta"]      # RB-17: no hay carga


def test_el_ano_pasado_es_la_campana_anterior_con_el_embolsado(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], ANIO_PASADO) == (
        "Gasto en el Lote 1, Soja 2025/26 (cerrado el 10/4/2026): US$ 950 (US$ 9,5/ha en 100 ha).\n"
        "Insumos US$ 0, servicios US$ 800 y embolsado US$ 150.")


def test_lote_sin_gasto_en_esa_campana(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], VIEJA) == \
        "No hay gastos cargados en el Lote 1 en la campaña 2024/25."


def test_sin_ciclo_en_curso_responde_el_ultimo_cerrado(worker, canal, enviar, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lab.cerrar_lote(conn, est["lote"], date(2026, 12, 1), HOY)
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], LOTE1)
    assert texto.startswith("Gasto en el Lote 1, Soja 2026/27 (cerrado el 1/12/2026): US$ 2.300")


def test_un_campo_lista_sus_lotes_sin_sumar_granos_distintos(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CAMPO) == (
        "Gasto en La Loma, por lote:\n"
        "- Lote 1, Soja 2026/27: US$ 2.300 (US$ 21,9/ha)\n"
        "- Lote 2, Soja 2026/27: US$ 500 (US$ 10/ha)\n"
        "- Lote 3, Maíz 2026/27: US$ 600 (US$ 20/ha)\n"
        "No sumo cultivos distintos: para un total, preguntame por la campaña, por ejemplo «¿cuánto llevo gastado en "
        "la soja 2026/27?».\n"
        "Ojo: 1 labor tiene el costo incompleto; el total puede ser mayor:\n" + DISCO)


def test_lote_ambiguo_pide_la_consulta_completa(worker, canal, enviar, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        c.crear_lote(conn, c.crear_campo(conn, "Gutiérrez"), "Lote 1", "10")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], LOTE1) == (
        "Hay más de un «lote 1»:\n1. Lote 1 (Gutiérrez)\n2. Lote 1 (La Loma)\n"
        "¿Cuál? Respondé con el número o el nombre.")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "el de La Loma").startswith(
        "Gasto en el Lote 1 (La Loma), Soja 2026/27: US$ 2.300")


def test_este_lote_sin_nombre_pide_lote_o_campana(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], ESTE_LOTE) == (
        "¿De qué lote o campaña?\n1. Lote 1\n2. Lote 2\n3. Lote 3\n¿Cuál? Respondé con el número o el nombre.")


# Campaña ----------------------------------------------------------------------------------------------------------

def test_gasto_de_la_campana_de_soja(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SOJA) == (
        "Gasto en la campaña Soja 2026/27: US$ 2.800 (US$ 18,06/ha en 155 ha), en 2 lotes.\n"
        "Insumos US$ 800 y servicios US$ 2.000.\n"
        "- Lote 1: US$ 2.300 (US$ 21,9/ha)\n"
        "- Lote 2: US$ 500 (US$ 10/ha)\n"
        "Ojo: 1 labor tiene el costo incompleto; el total puede ser mayor:\n" + DISCO)


def test_cultivo_sin_campana_es_la_campana_actual(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], MAIZ) == (
        "Gasto en la campaña Maíz 2026/27: US$ 600 (US$ 20/ha en 30 ha), en 1 lote.\n"
        "Insumos US$ 0 y servicios US$ 600.\n"
        "- Lote 3: US$ 600 (US$ 20/ha)")


GASTO_ESTABLECIMIENTO = (
    "Gasto del establecimiento en la campaña 2026/27 (del 1/5/2026 al 30/4/2027): US$ 3.900."
    "\nInsumos US$ 800 y servicios US$ 2.600."
    "\n- Soja 2026/27: US$ 2.800 (US$ 18,06/ha en 155 ha)\n"
    "- Maíz 2026/27: US$ 600 (US$ 20/ha en 30 ha)\n"
    "- Desmontes: US$ 500 (5 ha)\n"
    "Los cultivos: US$ 18,38/ha en 185 ha, sin contar desmontes.\n"
    "Ojo: 1 labor tiene el costo incompleto; el total puede ser mayor:\n" + DISCO)


def test_la_campana_sin_grano_es_el_gasto_del_establecimiento(worker, canal, enviar, est):
    """Mejora 1 (pedido del 15/12/2026): cada grano por separado, más los gastos del establecimiento."""
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SIN_GRANO) == GASTO_ESTABLECIMIENTO


def usar(pool, est, precio="400", nombre="Silobolsa"):
    from micampo.operaciones import usos
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        bolsa = p.crear_producto(conn, nombre=nombre, categoria="silobolsa", unidad="unidad", precio_usd=precio)
        usos.cargar_uso(conn, usos.preparar_uso(hoy=HOY, fecha=date(2026, 11, 20), producto_id=bolsa, cantidad="1"))


def test_lo_usado_de_silobolsas_repuestos_y_otros_tiene_su_renglon(worker, canal, enviar, pool, est):
    """RF-19, RN-15 (dueño, 27/12/2026)."""
    usar(pool, est)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SIN_GRANO) == (
        GASTO_ESTABLECIMIENTO.replace("US$ 3.900.", "US$ 4.300.")
        .replace("(5 ha)\n", "(5 ha)\n- Silobolsas, repuestos y otros: US$ 400\n")
        .replace("sin contar desmontes", "sin contar desmontes ni silobolsas, repuestos y otros"))


def test_un_uso_sin_precio_se_avisa(worker, canal, enviar, pool, est):
    usar(pool, est, precio=None)
    r = preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SIN_GRANO)
    assert "US$ 3.900." in r and "- Silobolsas, repuestos y otros: sin precio cargado\n" in r
    usar(pool, est, nombre="Silobolsa 9x60")
    r = preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SIN_GRANO)
    assert "- Silobolsas, repuestos y otros: US$ 400 (1 uso sin precio: puede ser más)\n" in r


def test_el_gasoil_no_cambia_el_gasto_del_establecimiento(worker, canal, enviar, pool, est):
    """Decisión del 21/12/2026: el precio de cada labor ya incluye el gasoil; sumarlo lo contaría dos veces."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        cargar_combustible(conn, preparar_combustible(hoy=date(2026, 12, 3), tipo="compra", fecha=date(2026, 11, 20), litros=5000,
                                                      precio_litro=2, moneda="USD"))
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SIN_GRANO) == GASTO_ESTABLECIMIENTO


def test_un_cultivo_que_no_existe(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], ARROZ) == (
        # La base de pruebas ordena por código (C.UTF-8): la é va después de la i.
        "No conozco el cultivo «arroz». Los cultivos son Algodón, Cebada, Girasol, Maíz, Soja, Sorgo, Trigo, Trébol y Vicia.")


@pytest.mark.parametrize("eleccion", [{"campana": "anio", "anio": 1990}, {"campana": "anio", "anio": None},
                                      {"campana": "anio", "anio": 2030}])
def test_una_campana_sin_sentido_no_se_adivina(worker, canal, enviar, est, modelo, eleccion):
    modelo.consultas["¿cuánto gasté en la soja?"] = {"consulta": "gasto", "cultivo": "soja", **eleccion}
    modelo.clasificaciones["¿cuánto gasté en la soja?"] = Clasificacion("consulta")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuánto gasté en la soja?") == \
        consulta_gasto.NO_ENTENDI_CAMPANA


# Permisos, aislamiento y mismos números que el panel --------------------------------------------------------------

def test_el_encargado_sin_costos_no_tiene_permiso(worker, canal, enviar, est):
    """HU-08: si consulta algo no habilitado, el bot responde que no tiene permiso."""
    for texto in (LOTE1, CAMPANA_SOJA, ESTE_LOTE):
        assert preguntar(worker, canal, enviar, est["tel_encargado"], texto) == gastos.SIN_PERMISO


@pytest.mark.parametrize("visibilidad", ["costos", "todo"])
def test_el_encargado_con_costos_ve_lo_mismo_que_el_dueno(worker, canal, admin, enviar, est, visibilidad):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
    for texto in (LOTE1, CAMPANA_SOJA):
        assert preguntar(worker, canal, enviar, est["tel_encargado"], texto) == \
            preguntar(worker, canal, enviar, est["tel_dueno"], texto)


def test_aislamiento_otro_establecimiento(worker, canal, enviar, admin, est):
    otro = crear_establecimiento(admin, "Bot gastos vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    assert preguntar(worker, canal, enviar, tel, CAMPANA_SOJA) == "No hay lotes con Soja 2026/27."
    assert preguntar(worker, canal, enviar, tel, LOTE1) == "No hay gastos cargados en el Lote 1."


def test_mismos_numeros_que_el_panel(worker, canal, admin, pool, enviar, est):
    """HU-07: el bot responde con los mismos números que el panel."""
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app) as cliente:
        h = con_cuenta(admin, est["dueno"])
        lote = cliente.get(f"/api/lotes/{est['lote']}/gasto", headers=h).json()["ciclos"][0]
        soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
        campana = cliente.get("/api/campanas/gasto", params={"cultivo_id": str(soja), "campana": "2026"},
                              headers=h).json()
    assert (lote["total_usd"], lote["total_ha_usd"], lote["insumos_usd"], lote["servicios_usd"]) == (
        "2300.00", "21.90", "800.00", "1500.00")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], LOTE1).startswith(
        "Gasto en el Lote 1, Soja 2026/27: US$ 2.300 (US$ 21,9/ha en 105 ha).")
    assert (campana["total_usd"], campana["total_ha_usd"]) == ("2800.00", "18.06")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CAMPANA_SOJA).startswith(
        "Gasto en la campaña Soja 2026/27: US$ 2.800 (US$ 18,06/ha en 155 ha)")


# Esquema, prompt y ayuda ------------------------------------------------------------------------------------------

def test_el_modelo_puede_elegir_la_consulta_de_gasto():
    props = prompts.ESQUEMA_CONSULTA["properties"]
    assert "gasto" in props["consulta"]["enum"]
    assert set(props["campana"]["anyOf"][0]["enum"]) == set(consulta_gasto.CAMPANAS)
    assert {"cultivo", "campana"} <= set(prompts.ESQUEMA_CONSULTA["required"])
    for frase in ("año pasado", "campaña", "gast"):
        assert frase in prompts.SELECTOR_CONSULTA


def test_la_ayuda_nombra_la_consulta_de_gasto():
    assert "gast" in textos.AYUDA and "gast" in consultas.NO_DISPONIBLE


# Establecimiento, período y comparación (pedido del 15/12/2026) ---------------------------------------------------

def elegir(modelo, texto, eleccion):
    modelo.consultas[texto] = {"consulta": "gasto", **eleccion}
    modelo.clasificaciones[texto] = Clasificacion("consulta")
    return texto


@pytest.mark.parametrize("eleccion", [{"campana": "actual"}, {}, {"campo": "el establecimiento"}])
def test_los_costos_totales_del_establecimiento(worker, canal, enviar, est, modelo, eleccion):
    """Logs del 15/12: «Pasame los costos totales del establecimiento esta campaña» pedía el grano."""
    texto = elegir(modelo, "Pasame los costos totales del establecimiento esta campaña.", eleccion)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == GASTO_ESTABLECIMIENTO


def test_gasto_de_un_lote_en_un_periodo(worker, canal, enviar, est, modelo):
    """Logs del 15/12: «los costos de este mes del lote molino» ignoraba el mes."""
    texto = elegir(modelo, "Pasame los costos de noviembre del lote 1.", {"lote": "lote 1", "periodo": "mes",
                                                                         "mes": 11})
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == (
        "Gasto en el Lote 1 en noviembre de 2026 (del 1/11 al 30/11): US$ 2.300 (US$ 21,9/ha en 105 ha).\n"
        "Insumos US$ 800 y servicios US$ 1.500.\n"
        "Ojo: 1 labor tiene el costo incompleto; el total puede ser mayor:\n"
        "- Disco desencontrado del 25/11/2026: falta el valor de referencia de Disco desencontrado.")


def test_gasto_del_establecimiento_en_un_periodo(worker, canal, enviar, est, modelo):
    texto = elegir(modelo, "¿cuánto se gastó este mes?", {"periodo": "este_mes"})
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == \
        "No hay gastos cargados del establecimiento este mes (del 1/12 al 3/12)."


def test_comparar_el_lote_con_la_campana_anterior(worker, canal, enviar, est, modelo):
    texto = elegir(modelo, "comparame el lote 1 con el año pasado", {"lote": "lote 1", "comparar": "anterior"})
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == (
        "Gasto en el Lote 1, Soja 2026/27 contra Soja 2025/26:\n"
        "- Soja 2026/27: US$ 2.300 (US$ 21,9/ha en 105 ha)\n"
        "- Soja 2025/26: US$ 950 (US$ 9,5/ha en 100 ha)\n"
        "Por ha: US$ 12,4 más (+130,5%).\n"
        "Por labor, por ha:\n"
        "- Pulverización con mosquito: US$ 12,38 contra US$ 0\n"
        "- Siembra: US$ 9,52 contra US$ 8\n"
        "- Disco desencontrado: US$ 0 contra US$ 0")


def test_comparar_una_campana_de_un_grano_con_otra(worker, canal, enviar, est, modelo):
    texto = elegir(modelo, "comparame la soja 26/27 con la 25/26",
                   {"cultivo": "soja", "campana": "anio", "anio": 2026, "comparar": "anio", "anio_comparar": 2025})
    respuesta = preguntar(worker, canal, enviar, est["tel_dueno"], texto)
    assert respuesta.startswith("Gasto en Soja 2026/27 contra Soja 2025/26:\n"
                                "- Soja 2026/27: US$ 2.800 (US$ 18,06/ha en 155 ha)\n"
                                "- Soja 2025/26: US$ 950 (US$ 9,5/ha en 100 ha)\n"
                                "Por ha: US$ 8,56 más (+90,1%).")


def test_comparar_el_establecimiento(worker, canal, enviar, est, modelo):
    texto = elegir(modelo, "¿gasté más que el año pasado?", {"comparar": "anterior"})
    respuesta = preguntar(worker, canal, enviar, est["tel_dueno"], texto)
    assert respuesta.startswith(
        "Gasto del establecimiento, campaña 2026/27 contra 2025/26:\n"
        "- Campaña 2026/27: US$ 3.900 (los cultivos, US$ 18,38/ha en 185 ha)\n"
        "- Campaña 2025/26: US$ 950 (los cultivos, US$ 9,5/ha en 100 ha)\n")


@pytest.mark.parametrize("eleccion", [{"comparar": "anio", "anio_comparar": None},
                                      {"comparar": "anio", "anio_comparar": 2030},
                                      {"campana": "actual", "comparar": "anio", "anio_comparar": 2026}])
def test_comparar_sin_otra_campana_clara_no_se_adivina(worker, canal, enviar, est, modelo, eleccion):
    texto = elegir(modelo, "comparame el gasto", eleccion)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == consulta_gasto.NO_ENTENDI_COMPARAR


def test_comparar_sin_datos_de_la_otra_campana(worker, canal, enviar, est, modelo):
    texto = elegir(modelo, "comparame el maíz con el año pasado", {"cultivo": "maíz", "comparar": "anterior"})
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == "No hay lotes con Maíz 2025/26 para comparar."


def test_el_encargado_sin_costos_tampoco_ve_el_establecimiento_ni_la_comparacion(worker, canal, enviar, est, modelo):
    for texto, eleccion in (("total", {}), ("comparar", {"comparar": "anterior"}), ("mes", {"periodo": "este_mes"})):
        assert preguntar(worker, canal, enviar, est["tel_encargado"], elegir(modelo, texto, eleccion)) == \
            gastos.SIN_PERMISO


@pytest.mark.parametrize("cultivo, dicho", [("Trébol", "el trébol"), ("Vicia", "la vicia"), ("Maíz", "el maíz")])
def test_el_ejemplo_nombra_el_cultivo_con_su_articulo(cultivo, dicho):
    assert consulta_gasto._ejemplo_campana(cultivo, 2026) == f"«¿cuánto llevo gastado en {dicho} 2026/27?»"
