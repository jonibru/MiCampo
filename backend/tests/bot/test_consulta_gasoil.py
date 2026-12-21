"""Consulta de gasoil por el bot: «¿cuándo se cargó gasoil?», «¿cuánto gasoil se cargó este año?»
(RF-45, decisión del 21/12/2026: ni stock ni costo, son cargas sueltas con el precio opcional; RB-17, RB-18, RNF-16).

El número sale de listar_combustible, la operación de GET /api/combustible.
"""
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.bot import consultas
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.fechas import ZONA
from micampo.operaciones.combustible import cargar_combustible, preparar_combustible
from micampo.panel.auth import VerificadorTokens

CUANDO = "¿cuándo se cargó gasoil?"
ESTE_ANIO = "¿cuánto gasoil se cargó este año?"
EN_OCTUBRE = "¿cuánto gasoil se cargó en octubre?"
EN_AGOSTO = "¿cuánto gasoil se cargó en agosto?"
QUEDA = "¿cuánto gasoil queda?"
HOY = date(2026, 12, 3)


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Bot gasoil")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        for fecha, litros, precio in [(date(2026, 12, 3), 2000, 2250), (date(2026, 10, 1), 5000, 2000),
                                      (date(2026, 1, 15), 1000, 1800), (date(2025, 11, 20), 500, 1500)]:
            cargar_combustible(conn, preparar_combustible(hoy=HOY, fecha=fecha, litros=litros, precio_litro=precio))
    return datos


@pytest.fixture(autouse=True)
def _elecciones(modelo):
    for texto, eleccion in {CUANDO: {"periodo": None}, ESTE_ANIO: {"periodo": "este_anio"},
                            EN_OCTUBRE: {"periodo": "mes", "mes": 10}, EN_AGOSTO: {"periodo": "mes", "mes": 8},
                            QUEDA: {"consulta": "stock", "producto": "gasoil"}}.items():
        modelo.clasificaciones[texto] = Clasificacion("consulta")   # el modelo falso toma «gasoil» como carga
        modelo.consultas[texto] = {"consulta": "gasoil", **eleccion}


def preguntar(worker, canal, enviar, tel, texto):
    enviar(tel, texto)
    worker.procesar_todo()
    return canal.ultimo().texto


def test_cuanto_gasoil_se_cargo_este_anio(worker, canal, admin, enviar, est, modelo):
    m = enviar(est["tel_dueno"], ESTE_ANIO)
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil en lo que va de 2026 (del 1/1 al 3/12): 8.000 l en 3 cargas:"
                                    "\n- 3/12: 2.000 l\n- 1/10: 5.000 l\n- 15/1: 1.000 l\nPrecio anotado: US$ 16.300, no suma a los costos.")
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "consulta_respondida"
    assert [x[0] for x in modelo.llamadas] == ["clasificar", "elegir_consulta"]     # RB-17: no hay carga


def test_cuando_se_cargo_sin_periodo_mira_el_ultimo_anio(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], CUANDO) == (
        "Gasoil en el último año (del 4/12/2025 al 3/12/2026): 8.000 l en 3 cargas:"
        "\n- 3/12: 2.000 l\n- 1/10: 5.000 l\n- 15/1: 1.000 l\nPrecio anotado: US$ 16.300, no suma a los costos.")


def test_un_mes_con_una_sola_carga(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], EN_OCTUBRE) == \
        "Gasoil en octubre de 2026 (del 1/10 al 31/10): 5.000 l en 1 carga, el 1/10.\nPrecio anotado: US$ 10.000, no suma a los costos."


def test_las_cargas_sin_precio_se_cuentan_en_litros(worker, canal, enviar, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        cargar_combustible(conn, preparar_combustible(hoy=HOY, fecha=date(2026, 10, 5), litros=15000))
    assert preguntar(worker, canal, enviar, est["tel_dueno"], EN_OCTUBRE) == (
        "Gasoil en octubre de 2026 (del 1/10 al 31/10): 20.000 l en 2 cargas:\n- 5/10: 15.000 l\n- 1/10: 5.000 l"
        "\nPrecio anotado: US$ 10.000 (en 1 de 2 cargas), no suma a los costos.")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        cargar_combustible(conn, preparar_combustible(hoy=HOY, fecha=date(2026, 8, 5), litros=100))
    assert preguntar(worker, canal, enviar, est["tel_dueno"], EN_AGOSTO) == \
        "Gasoil en agosto de 2026 (del 1/8 al 31/8): 100 l en 1 carga, el 5/8."


def test_un_periodo_sin_cargas(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], EN_AGOSTO) == \
        "No hay cargas de gasoil en agosto de 2026 (del 1/8 al 31/8)."


def test_mas_de_cinco_cargas_se_resumen(worker, canal, enviar, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for dia in range(1, 5):
            cargar_combustible(conn, preparar_combustible(hoy=HOY, fecha=date(2026, 11, dia), litros=100,
                                                          precio_litro=2000))
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], ESTE_ANIO)
    assert texto.startswith("Gasoil en lo que va de 2026 (del 1/1 al 3/12): 8.400 l en 7 cargas:"
                            "\n- 3/12: 2.000 l\n- 4/11: 100 l\n- 3/11: 100 l\n- 2/11: 100 l\n- 1/11: 100 l\n"
                            "Y 2 más en el panel.")


def test_las_cargas_anuladas_no_cuentan(worker, canal, admin, enviar, est):
    admin.execute("update combustible set anulada_en = now(), anulada_por = creado_por "
                  "where establecimiento_id = %s and fecha = '2026-10-01'", (est["est"],))
    assert preguntar(worker, canal, enviar, est["tel_dueno"], EN_OCTUBRE) == \
        "No hay cargas de gasoil en octubre de 2026 (del 1/10 al 31/10)."


def test_el_gasoil_no_tiene_stock(worker, canal, enviar, est, modelo):
    modelo.consultas[QUEDA] = {"consulta": "stock", "producto": "gasoil"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], QUEDA) == consultas.GASOIL_SIN_STOCK


# Permisos (RB-18) -----------------------------------------------------------------------------------------------

def test_el_encargado_ve_fechas_y_litros_sin_el_gasto(worker, canal, enviar, est):
    texto = preguntar(worker, canal, enviar, est["tel_encargado"], EN_OCTUBRE)
    assert texto == "Gasoil en octubre de 2026 (del 1/10 al 31/10): 5.000 l en 1 carga, el 1/10."
    assert "$" not in texto


def test_el_encargado_con_costos_habilitados_ve_el_gasto(worker, canal, admin, enviar, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert preguntar(worker, canal, enviar, est["tel_encargado"], EN_OCTUBRE).endswith("\nPrecio anotado: US$ 10.000, no suma a los costos.")


# Aislamiento (RNF-16) y mismo número que el panel ---------------------------------------------------------------

def test_aislamiento_otro_establecimiento_no_ve_las_cargas(worker, canal, admin, enviar, est):
    otro = crear_establecimiento(admin, "Bot gasoil vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    assert preguntar(worker, canal, enviar, tel, ESTE_ANIO) == \
        "No hay cargas de gasoil en lo que va de 2026 (del 1/1 al 3/12)."


def test_mismo_numero_que_get_api_combustible(worker, canal, admin, pool, enviar, est):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app) as cliente:
        r = cliente.get("/api/combustible", params={"desde": "2026-01-01", "hasta": "2026-12-03"},
                        headers=con_cuenta(admin, est["dueno"]))
    assert r.status_code == 200, r.text
    assert (r.json()["litros"], r.json()["total_usd"], len(r.json()["cargas"])) == ("8000.00", "16300.00", 3)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], ESTE_ANIO).endswith("8.000 l en 3 cargas:"
        "\n- 3/12: 2.000 l\n- 1/10: 5.000 l\n- 15/1: 1.000 l\nPrecio anotado: US$ 16.300, no suma a los costos.")
