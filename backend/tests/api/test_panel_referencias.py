"""API del panel: referencias por cultivo y alquiler de cada campo (26/12/2026; RF-47, RN-07, RN-29, RB-18, RNF-16)."""
import uuid

import pytest
from api.test_panel_lluvias import con_cuenta
from api.test_panel_proyecciones import cliente, habilitar, ok, pool  # noqa: F401 (fixtures)
from db.helpers import crear_establecimiento


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Panel referencias")
    e["h_dueno"], e["h_encargado"] = con_cuenta(admin, e["dueno"]), con_cuenta(admin, e["encargado"])
    e["soja"] = str(admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0])
    return e


REFERENCIA = {"malo": "1400", "normal": "2000", "bueno": "2800", "cosecha": "45", "precio": "310", "flete": "40", "gasto_total": "320.5"}


def de(respuesta, cultivo="Soja"):
    return next(c for c in respuesta["cultivos"] if c["cultivo"]["nombre"] == cultivo)


def ruta_alquiler(e):
    return f"/api/campos/{e['campo']}/alquiler"


def en_kilos(e, **kw):
    return {"campana": 2026, "modo": "alquilado_kg", "alquiler": "400", "cultivo_id": e["soja"], **kw}


# Por cultivo ---------------------------------------------------------------------------------------------------------

def test_sin_cargar_trae_los_rindes_de_arranque(cliente, est):
    r = ok(cliente.get("/api/referencias", headers=est["h_dueno"]))
    assert [c["cultivo"]["nombre"] for c in r["cultivos"]] == ["Soja", "Maíz", "Trigo", "Girasol", "Sorgo", "Cebada", "Algodón",
                                                              "Vicia", "Trébol"]
    assert de(r) == {"cultivo": {"id": est["soja"], "nombre": "Soja"}, "malo": "1500", "normal": "2200", "bueno": "3000",
                     "cosecha": "60", "precio": None, "precio_desde": None, "flete": "56", "gasto_total": None, "vigente_desde": None}
    assert (de(r, "Cebada")["normal"], de(r, "Cebada")["cosecha"], de(r, "Cebada")["flete"]) == (None, "60", "56")


def test_el_dueno_pone_los_suyos_y_rige_lo_ultimo(cliente, admin, est):
    ruta = f"/api/referencias/{est['soja']}"
    r = de(ok(cliente.put(ruta, json=REFERENCIA, headers=est["h_dueno"])))
    assert {k: r[k] for k in REFERENCIA} == REFERENCIA and r["vigente_desde"]
    r = de(ok(cliente.put(ruta, json={"cosecha": "50", "precio": "310"}, headers=est["h_dueno"])))
    assert (r["normal"], r["cosecha"], r["flete"], r["gasto_total"]) == ("2200", "50", "56", None)  # lo que falta, predeterminado
    assert admin.execute("select count(*) from referencia_cultivo where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 2


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"normal": None}, "normal", "Falta el rinde normal."),
    ({"malo": "2100"}, "malo", "El rinde bajo no puede ser más que el normal."),
    ({"bueno": "1900"}, "bueno", "El rinde bueno no puede ser menos que el normal."),
    ({"cosecha": "-1"}, "cosecha", "La cosecha no puede ser negativa."),
    ({"gasto_total": "mucho"}, "gasto_total", "El gasto total tiene que ser un número."),
    ({"gasto_total": 320}, "gasto_total", 'El gasto total tiene que ir como texto, por ejemplo "12.5".'),
    ({"precio": "0"}, "precio", "El precio de venta tiene que ser más que cero."),
    ({"flete": "-1"}, "flete", "El flete y comisión no puede ser negativo.")])
def test_lo_que_no_vale_por_cultivo(cliente, est, cambio, campo, mensaje):
    r = cliente.put(f"/api/referencias/{est['soja']}", json=REFERENCIA | cambio, headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"], r.json().get("campo")) == (422, mensaje, campo)


def test_vacio_vuelve_a_lo_predeterminado(cliente, est):
    ruta = f"/api/referencias/{est['soja']}"
    ok(cliente.put(ruta, json=REFERENCIA, headers=est["h_dueno"]))
    r = de(ok(cliente.put(ruta, json={"precio": "310"}, headers=est["h_dueno"])))
    assert [r[k] for k in REFERENCIA] == ["1500", "2200", "3000", "60", "310", "56", None]


def test_el_precio_no_se_vacia_y_dice_desde_cuando(cliente, est):
    ruta = f"/api/referencias/{est['soja']}"
    r = de(ok(cliente.put(ruta, json=REFERENCIA, headers=est["h_dueno"])))
    assert r["precio_desde"] == r["vigente_desde"]
    r = cliente.put(ruta, json={**REFERENCIA, "precio": ""}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "precio", "Falta el precio de venta.")


def test_sin_flete_predeterminado_se_carga_y_despues_no_se_vacia(cliente, admin, est):
    ruta = "/api/referencias/%s" % admin.execute("select id from cultivo where nombre = 'Cebada'").fetchone()[0]
    # Hoy todos lo tienen (27/12/2026): se le saca a uno para probarlo.
    admin.execute("update cultivo set flete_comision_usd_t = null where nombre = 'Cebada'")
    try:
        assert de(ok(cliente.put(ruta, json={}, headers=est["h_dueno"])), "Cebada")["flete"] is None
        assert de(ok(cliente.put(ruta, json={"flete": "0"}, headers=est["h_dueno"])), "Cebada")["flete"] == "0"
        r = cliente.put(ruta, json={}, headers=est["h_dueno"])
        assert (r.status_code, r.json()["campo"]) == (422, "flete")
    finally:
        admin.execute("update cultivo set flete_comision_usd_t = 56 where nombre = 'Cebada'")


def test_un_cultivo_que_no_existe(cliente, est):
    assert cliente.put(f"/api/referencias/{uuid.uuid4()}", json=REFERENCIA, headers=est["h_dueno"]).status_code == 404


# Por campo -----------------------------------------------------------------------------------------------------------

def test_sin_definir_hasta_que_se_carga_y_cada_campana_lleva_lo_suyo(cliente, est):
    assert ok(cliente.get("/api/alquileres", headers=est["h_dueno"])) == {"campana": 2026, "alquileres": []}
    ok(cliente.put(ruta_alquiler(est), json=en_kilos(est, campana=2025), headers=est["h_dueno"]))
    ok(cliente.put(ruta_alquiler(est), json=en_kilos(est), headers=est["h_dueno"]))
    r = ok(cliente.put(ruta_alquiler(est), json={"campana": 2026, "modo": "alquilado_pct", "alquiler": "20"}, headers=est["h_dueno"]))
    assert r["alquileres"] == [
        {"campo_id": str(est["campo"]), "campana": 2026, "modo": "alquilado_pct", "alquiler": "20", "cultivo": None},
        {"campo_id": str(est["campo"]), "campana": 2025, "modo": "alquilado_kg", "alquiler": "400",
         "cultivo": {"id": est["soja"], "nombre": "Soja"}}]


def test_propio_no_guarda_lo_que_haya_quedado_escrito(cliente, est):
    r = ok(cliente.put(ruta_alquiler(est), json=en_kilos(est, modo="propio"), headers=est["h_dueno"]))
    assert r["alquileres"][0] | {"campo_id": None} == {"campo_id": None, "campana": 2026, "modo": "propio", "alquiler": None,
                                                       "cultivo": None}


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"modo": None}, "modo", "Elegí si el campo es propio o alquilado."),
    ({"alquiler": ""}, "alquiler", "Falta el alquiler."),
    ({"alquiler": "0.001"}, "alquiler", "El alquiler tiene que ser más que cero."),
    ({"alquiler": "101", "modo": "alquilado_pct"}, "alquiler", "El alquiler no puede pasar del 100 %."),
    ({"cultivo_id": None}, "cultivo_id", "Elegí en qué grano se paga."),
    ({"cultivo_id": "soja"}, "cultivo_id", "Ese cultivo no existe."),
    ({"campana": "2026"}, "campana", "Esa campaña no existe."), ({"campana": 26}, "campana", "Esa campaña no existe.")])
def test_lo_que_no_vale_por_campo(cliente, est, cambio, campo, mensaje):
    r = cliente.put(ruta_alquiler(est), json=en_kilos(est) | cambio, headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"], r.json().get("campo")) == (422, mensaje, campo)


def test_un_campo_con_alquiler_cargado_no_se_borra(cliente, admin, est):
    admin.execute("delete from lote where id = %s", (est["lote"],))
    ok(cliente.put(ruta_alquiler(est), json=en_kilos(est), headers=est["h_dueno"]))
    r = cliente.delete(f"/api/campos/{est['campo']}", headers=est["h_dueno"])
    assert (r.status_code, r.json()["codigo"]) == (422, "en_uso")


# Permisos y aislamiento ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("visibilidad, estado", [("sin_costos", 403), ("costos", 403), ("todo", 200)])
def test_el_encargado_los_ve_solo_si_ve_todo_y_no_los_cambia(cliente, admin, est, visibilidad, estado):
    habilitar(admin, est, visibilidad)
    for ruta in ("/api/referencias", "/api/alquileres"):
        assert cliente.get(ruta, headers=est["h_encargado"]).status_code == estado
    assert cliente.put(ruta_alquiler(est), json=en_kilos(est), headers=est["h_encargado"]).status_code == 403
    assert cliente.put(f"/api/referencias/{est['soja']}", json=REFERENCIA, headers=est["h_encargado"]).status_code == 403


def test_no_cruza_de_un_establecimiento_a_otro(cliente, admin, est):
    vecino = crear_establecimiento(admin, "Panel referencias vecino")
    h = con_cuenta(admin, vecino["dueno"])
    ok(cliente.put(ruta_alquiler(vecino), json=en_kilos(est), headers=h))
    ok(cliente.put(f"/api/referencias/{est['soja']}", json=REFERENCIA, headers=h))
    assert ok(cliente.get("/api/alquileres", headers=est["h_dueno"]))["alquileres"] == []
    assert de(ok(cliente.get("/api/referencias", headers=est["h_dueno"])))["normal"] == "2200"
    r = cliente.put(ruta_alquiler(vecino), json=en_kilos(est), headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"]) == (404, "El campo no existe.")
