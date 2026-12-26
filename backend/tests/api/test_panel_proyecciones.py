"""API del panel: la calculadora de margen y con qué se paga una orden del plaguero (mejoras de diciembre, punto 2; RB-18,
RN-29, RNF-16). Contrato: docs/api-panel.md."""
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool, transaccion
from micampo.fechas import ZONA
from micampo.operaciones import campos as op_campos
from micampo.operaciones import labores as lab
from micampo.operaciones import ordenes as op_ordenes
from micampo.operaciones import productos as op_productos
from micampo.operaciones import valores as op_valores
from micampo.panel.auth import VerificadorTokens

HOY = date(2026, 12, 23)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture(scope="module")
def cliente(pool):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 23, 10, 0, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Las 80 con soja (US$ 84,65 por ha gastados) y Bajo, sin cultivo."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Panel calculadora")
    e["h_dueno"], e["h_encargado"] = con_cuenta(admin, e["dueno"]), con_cuenta(admin, e["encargado"])
    admin.execute("update lote set nombre = 'Las 80', ha_limpias = 80 where id = %s", (e["lote"],))
    e["soja"] = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        e["bajo"] = op_campos.crear_lote(conn, e["campo"], "Bajo", "20")
        lab.cargar_labor(conn, lab.preparar_labor(
            hoy=HOY, lote_id=e["lote"], tipo_labor="siembra", fecha=date(2026, 12, 1), ha="80", cultivo_id=e["soja"],
            contratado=True, precio_ha_declarado="84.65"))
        e["ciclo"] = str(op_campos.obtener_lote(conn, e["lote"]).ciclo.id)
    return e


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json()


def ruta(e, lote="lote"):
    return f"/api/lotes/{e[lote]}/proyeccion"


def cuerpo(e, **kw):
    return {"ciclo_id": e["ciclo"], "malo": "1500", "normal": "2200", "bueno": "2800", "precio": "300", "flete": "55",
            "falta_gastar": "120", "gastos_a_mano": None, "cosecha": "45", "campo": "alquilado_kg", "alquiler": "400", **kw}


def habilitar(admin, e, visibilidad):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, e["est"]))


def test_antes_de_guardar_trae_lo_que_ya_se_sabe(cliente, est):
    assert ok(cliente.get(ruta(est), headers=est["h_dueno"])) == {
        "lote": {"id": str(est["lote"]), "nombre": "Las 80", "campo": "Campo", "campo_id": str(est["campo"])},
        "ciclo": {"id": est["ciclo"], "nombre": "Soja 2026/27", "campana": 2026}, "cerrado": None, "cultivo": {"id": str(est["soja"]), "nombre": "Soja"},
        "ha": "80", "gastado_ha": "84.65", "incompletas": 0, "precio": None, "flete": "56",
        "datos": {"faltan": ["precio", "gasto_total", "alquiler"], "precio_desde": None, "malo": "1500", "normal": "2200",
                  "bueno": "3000", "gasto_total": None, "falta_gastar": None, "cosecha": "60", "alquiler": None, "resultado": None},
        "guardada": None, "cargado_despues": None, "resultado": None}


def test_se_guarda_y_queda(cliente, est):
    guardado = ok(cliente.put(ruta(est), json=cuerpo(est), headers=est["h_dueno"]))
    assert (guardado["precio"], guardado["flete"]) == (None, "56")         # los del grano no cambian
    assert guardado["guardada"] == {"malo": "1500", "normal": "2200", "bueno": "2800", "precio": "300", "flete": "55",
                                    "falta_gastar": "120", "gastos_a_mano": None, "cosecha": "45", "campo": "alquilado_kg", "alquiler": "400"}
    assert guardado["resultado"] == {"para_no_perder": "1419", "escenarios": [
        {"nombre": "malo", "rinde": "1500", "por_ha": "19.85", "lote": "1588"},
        {"nombre": "normal", "rinde": "2200", "por_ha": "191.35", "lote": "15308"},
        {"nombre": "bueno", "rinde": "2800", "por_ha": "338.35", "lote": "27068"}]}
    assert ok(cliente.get(ruta(est), headers=est["h_dueno"])) == guardado
    assert ok(cliente.get("/api/proyecciones", headers=est["h_dueno"])) == {
        "lotes": [guardado], "sin_cultivo": [{"id": str(est["bajo"]), "nombre": "Bajo", "campo": "Campo"}], "cerrados": []}


def test_al_cerrar_el_lote_la_cuenta_sigue_en_la_lista(cliente, pool, est):
    guardado = ok(cliente.put(ruta(est), json=cuerpo(est), headers=est["h_dueno"]))
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lab.cerrar_lote(conn, est["lote"], HOY, HOY)
    lista = ok(cliente.get("/api/proyecciones", headers=est["h_dueno"]))
    assert lista["lotes"] == []
    assert lista["cerrados"] == [{**guardado, "cerrado": HOY.isoformat(), "datos": {
        **guardado["datos"], "faltan": ["precio", "alquiler"], "falta_gastar": "0"}}]


def test_un_lote_sin_cultivo_no_tiene_calculadora(cliente, est):
    assert ok(cliente.get(ruta(est, "bajo"), headers=est["h_dueno"])) is None


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"normal": 2200}, "normal", "El rinde normal tiene que ir como texto, por ejemplo \"12.5\"."),
    ({"malo": "9000"}, "malo", "El rinde malo no puede ser más que el normal."),
    ({"alquiler": None}, "alquiler", "Falta el alquiler."),
    ({"ciclo_id": None}, "ciclo_id", "Falta la campaña."),
    ({"ciclo_id": "x"}, "ciclo_id", "Esa campaña no existe."),
])
def test_mensajes_del_contrato(cliente, est, cambio, campo, mensaje):
    r = cliente.put(ruta(est), json=cuerpo(est, **cambio), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


@pytest.mark.parametrize("visibilidad, ve", [("sin_costos", False), ("costos", False), ("todo", True)])
def test_que_puede_el_encargado(cliente, admin, est, visibilidad, ve):
    ok(cliente.put(ruta(est), json=cuerpo(est), headers=est["h_dueno"]))
    habilitar(admin, est, visibilidad)
    for r in (ruta(est), "/api/proyecciones"):
        assert cliente.get(r, headers=est["h_encargado"]).status_code == (200 if ve else 403)
    assert cliente.put(ruta(est), json=cuerpo(est, normal="2300"), headers=est["h_encargado"]).status_code == 403
    assert ok(cliente.get(ruta(est), headers=est["h_dueno"]))["guardada"]["normal"] == "2200"


def test_un_establecimiento_no_llega_a_la_de_otro(cliente, admin, est):
    ok(cliente.put(ruta(est), json=cuerpo(est), headers=est["h_dueno"]))
    otro = crear_establecimiento(admin, "Panel calculadora vecino")
    h = con_cuenta(admin, otro["dueno"])
    assert cliente.get(ruta(est), headers=h).status_code == 404
    assert cliente.put(ruta(est), json=cuerpo(est), headers=h).status_code == 404
    assert ok(cliente.get("/api/proyecciones", headers=h))["lotes"] == []


def test_sin_sesion_no_se_ve(cliente, est):
    assert cliente.get(ruta(est)).status_code == 401
    assert cliente.put(ruta(est), json=cuerpo(est)).status_code == 401


# Con qué se paga una orden --------------------------------------------------------------------------------------------

@pytest.fixture
def orden(pool, est):
    """2,5 l de un producto de US$ 4 y el mosquito a US$ 5: US$ 15 por ha."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        op_valores.cargar_valores(conn, [op_valores.ValorNuevo("pulverizacion", "5", "pulverizacion_mosquito")])
        glifo = op_productos.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        return str(op_ordenes.cargar_orden(conn, op_ordenes.preparar_orden(
            hoy=HOY, lote_id=est["lote"], ha="80", equipo="mosquito", tanque="3000", caldo="100",
            insumos=[op_ordenes.preparar_insumo(0, glifo, None, "2.5")])))


def test_la_orden_dice_con_que_se_paga(cliente, est, orden):
    def ver():
        return ok(cliente.get(f"/api/ordenes/{orden}", headers=est["h_dueno"]))["para_pagar"]
    assert ver() == {"costo_ha": "15", "kg_ha": None, "grano": "Soja", "falta": ["el precio de venta de soja"]}
    ok(cliente.put(f"/api/referencias/{est['soja']}", json={"precio": "300", "flete": "55"}, headers=est["h_dueno"]))
    assert ver() == {"costo_ha": "15", "kg_ha": "62", "grano": "Soja", "falta": []}


@pytest.mark.parametrize("visibilidad, ve", [("sin_costos", False), ("costos", False), ("todo", True)])
def test_la_orden_no_se_lo_dice_a_quien_no_ve_margenes(cliente, admin, est, orden, visibilidad, ve):
    habilitar(admin, est, visibilidad)
    una = ok(cliente.get(f"/api/ordenes/{orden}", headers=est["h_encargado"]))
    assert (una["para_pagar"] is not None) == ve
    assert "para_pagar" not in ok(cliente.get("/api/ordenes", headers=est["h_encargado"]))["ordenes"][0]


# Con los datos del lote -----------------------------------------------------------------------------------------------

def test_con_las_referencias_y_el_campo_no_hay_que_escribir_nada(cliente, est):
    hoy = ok(cliente.put(f"/api/referencias/{est['soja']}", headers=est["h_dueno"], json={
        "malo": "1500", "normal": "2200", "bueno": "2800", "precio": "300", "flete": "55", "cosecha": "45", "gasto_total": "204.65"}))
    desde = next(c for c in hoy["cultivos"] if c["cultivo"]["nombre"] == "Soja")["precio_desde"]
    ok(cliente.put(f"/api/campos/{est['campo']}/alquiler", headers=est["h_dueno"],
                   json={"campana": 2026, "modo": "alquilado_kg", "alquiler": "400", "cultivo_id": str(est["soja"])}))
    c = ok(cliente.get(ruta(est), headers=est["h_dueno"]))
    resultado = c["datos"].pop("resultado")
    assert desde and c["datos"] == {
        "faltan": [], "precio_desde": desde, "malo": "1500", "normal": "2200", "bueno": "2800", "gasto_total": "204.65",
        "falta_gastar": "120", "cosecha": "45",
        "alquiler": {"modo": "alquilado_kg", "alquiler": "400", "cultivo": {"id": str(est["soja"]), "nombre": "Soja"}, "usd_ha": None}}
    assert [e["por_ha"] for e in resultado["escenarios"]] == ["19.85", "191.35", "338.35"]
    assert (c["guardada"], c["resultado"]) == (None, None)
