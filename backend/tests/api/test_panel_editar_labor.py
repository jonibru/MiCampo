"""Editar una labor desde el panel (pedido del 28/12/2026; RN-09, RN-10, RN-31, RB-18, RNF-01, RNF-16)."""
import uuid

import pytest
from api.test_panel_labores import cliente, crear_producto, est, labor, ok, pool  # noqa: F401
from db.helpers import crear_establecimiento, labor_vieja_con_temporales

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


def referencia(cliente, est, tipo, valor, concepto="servicio_labor"):  # noqa: F811
    ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": concepto, "tipo_labor": tipo, "valor": valor}]}, headers=est["h_dueno"]))


def cargar(cliente, est, h="h_dueno", **kw):  # noqa: F811
    return ok(cliente.post("/api/labores", json=labor(est, **kw), headers=est[h]), 201)


def editar(cliente, est, id_, h="h_dueno", revisar=False, **kw):  # noqa: F811
    return cliente.post(f"/api/labores/{id_}/editar" + ("/revisar" if revisar else ""), json=labor(est, **kw), headers=est[h])


def stock(admin, producto):
    return admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s and anulada_en is null",
                         (producto,)).fetchone()[0]


def test_de_maquina_propia_a_servicio(cliente, est, admin):  # noqa: F811
    referencia(cliente, est, "rolo_picador", "15")
    vieja = cargar(cliente, est, tipo="rolo_picador", ha="80")
    assert vieja["costos"]["costo_total_usd"] == "1200.00"
    cuerpo = {"tipo": "rolo_picador", "ha": "80", "contratado": True,
              "costo_real": {"importe": "22", "por": "ha", "moneda": "USD"}}
    rev = ok(editar(cliente, est, vieja["id"], revisar=True, **cuerpo))
    assert rev["cambios"] == [
        {"dato": "Hecha con", "antes": "Máquina propia", "despues": "Servicio contratado"},
        {"dato": "Costo del servicio por ha", "antes": "US$ 15", "despues": "US$ 22"},
        {"dato": "Costo total", "antes": "US$ 1.200", "despues": "US$ 1.760"}]
    # Revisar no deja nada hecho.
    assert ok(cliente.get(f"/api/labores/{vieja['id']}", headers=est["h_dueno"]))["anulacion"] is None

    nueva = ok(editar(cliente, est, vieja["id"], **cuerpo))
    assert nueva["contratado"] and nueva["costos"]["costo_total_usd"] == "1760.00"
    d = ok(cliente.get(f"/api/labores/{nueva['id']}", headers=est["h_dueno"]))
    assert d["edicion"]["cambios"] == rev["cambios"] and d["edicion"]["cargada_en"] == vieja["creado_en"]
    assert ok(cliente.get(f"/api/labores/{vieja['id']}", headers=est["h_dueno"]))["anulacion"]["motivo"] == "Editada"
    # Una sola vigente, y la anterior ya no se edita.
    assert admin.execute("select count(*) from labor where establecimiento_id = %s and anulada_en is null",
                         (est["est"],)).fetchone()[0] == 1
    r = editar(cliente, est, vieja["id"], **cuerpo)
    assert (r.status_code, r.json()["mensaje"]) == (404, "La labor no existe o ya está anulada.")


def test_lo_que_no_se_toca_conserva_su_precio(cliente, est, admin):  # noqa: F811
    p, otro = crear_producto(cliente, est), crear_producto(cliente, est, "Cletodim", "10")
    referencia(cliente, est, "pulverizacion_mosquito", "6", "pulverizacion")
    usa = {"producto_id": p["producto_id"], "unidad": "l"}
    vieja = cargar(cliente, est, insumos=[{**usa, "dosis_ha": "2"}])
    assert vieja["costos"]["costo_total_usd"] == "700.00"                 # 50 ha x (6 + 2 x 4)
    referencia(cliente, est, "pulverizacion_mosquito", "9", "pulverizacion")
    ok(cliente.post(f"/api/productos/{p['producto_id']}/precio", json={"precio_usd": "7"}, headers=est["h_dueno"]), 204)

    nueva = ok(editar(cliente, est, vieja["id"], insumos=[
        {**usa, "dosis_ha": "3"}, {"producto_id": otro["producto_id"], "unidad": "l", "dosis_ha": "1"}]))
    c = nueva["costos"]
    assert (c["costo_servicio_usd"], c["costo_insumos_usd"]) == ("300.00", "1100.00")     # 3 l a 4 y 1 l a 10
    assert stock(admin, p["producto_id"]) == -150
    assert admin.execute("select precio_unitario_usd from movimiento_stock where producto_id = %s and anulada_en is null",
                         (p["producto_id"],)).fetchone()[0] == 4
    # Editada otra vez, sigue con el precio del primer día; con otra fecha, el servicio toma el que regía ese día.
    otra = ok(editar(cliente, est, nueva["id"], ha="40", insumos=[{**usa, "dosis_ha": "3"}]))
    assert (otra["costos"]["costo_servicio_usd"], otra["costos"]["costo_insumos_usd"]) == ("240.00", "480.00")
    assert stock(admin, otro["producto_id"]) == 0
    d = ok(cliente.get(f"/api/labores/{otra['id']}", headers=est["h_dueno"]))
    assert d["edicion"]["cargada_en"] == vieja["creado_en"]               # la primera de todas
    assert {"dato": "Cletodim", "antes": "1 l/ha", "despues": None} in d["edicion"]["cambios"]


def test_el_costo_en_pesos_conserva_su_dolar(cliente, est, admin, dolar_actual):  # noqa: F811
    dolar_actual(1000)
    pesos = {"importe": "12000", "por": "ha", "moneda": "ARS"}
    vieja = cargar(cliente, est, tipo="disco", contratado=True, costo_real=pesos)
    antes = vieja["costo_real"]["tipo_cambio"]
    admin.execute("update labor set tipo_cambio = 500 where id = %s", (vieja["id"],))
    nueva = ok(editar(cliente, est, vieja["id"], tipo="disco", contratado=True, ha="40", mantener_costo=True))
    assert antes and nueva["costo_real"] == {"importe": "12000.0000", "por": "ha", "moneda": "ARS", "tipo_cambio": "500.0000"}


def test_costo_con_maquina_propia_solo_al_editar(cliente, est):  # noqa: F811
    referencia(cliente, est, "disco", "8")
    costo = {"importe": "15", "por": "ha", "moneda": "USD"}
    r = cliente.post("/api/labores", json=labor(est, tipo="disco", costo_real=costo), headers=est["h_dueno"])
    assert r.status_code == 422
    vieja = cargar(cliente, est, tipo="disco")
    nueva = ok(editar(cliente, est, vieja["id"], tipo="disco", costo_real=costo))
    assert nueva["contratado"] is False and nueva["costos"]["costo_servicio_usd"] == "750.00"
    # Y al tocar otra cosa, el costo puesto a mano sigue.
    assert ok(editar(cliente, est, nueva["id"], tipo="disco", ha="10", mantener_costo=True))["costos"]["costo_servicio_usd"] == "150.00"


def test_sin_cambios_y_datos_invalidos(cliente, est):  # noqa: F811
    vieja = cargar(cliente, est, tipo="disco")
    r = editar(cliente, est, vieja["id"], tipo="disco")
    assert (r.status_code, r.json()["mensaje"]) == (422, "No cambiaste nada.")
    r = editar(cliente, est, vieja["id"], tipo="disco", ha="99999")
    assert (r.status_code, r.json()["campo"]) == (422, "ha")
    r = editar(cliente, est, vieja["id"], tipo="disco", mantener_costo=True, costo_real={"importe": "1", "por": "ha", "moneda": "USD"})
    assert r.status_code == 422
    # Lo rechazado no la anuló.
    assert ok(cliente.get(f"/api/labores/{vieja['id']}", headers=est["h_dueno"]))["anulacion"] is None
    assert editar(cliente, est, uuid.uuid4(), tipo="disco").status_code == 404


def test_encargado_solo_las_suyas_y_sin_ver_costos(cliente, est):  # noqa: F811
    del_dueno = cargar(cliente, est, tipo="disco")
    r = editar(cliente, est, del_dueno["id"], "h_encargado", tipo="disco", ha="10")
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")
    suya = cargar(cliente, est, "h_encargado", tipo="disco", contratado=True,
                  costo_real={"importe": "12", "por": "ha", "moneda": "USD"})
    rev = ok(editar(cliente, est, suya["id"], "h_encargado", revisar=True, tipo="disco", contratado=True, ha="40", mantener_costo=True))
    assert rev["cambios"] == [{"dato": "Hectáreas", "antes": "50 ha", "despues": "40 ha"}] and "costos" not in rev
    nueva = ok(editar(cliente, est, suya["id"], "h_encargado", tipo="disco", contratado=True, ha="40", mantener_costo=True))
    assert ok(cliente.get(f"/api/labores/{nueva['id']}", headers=est["h_dueno"]))["labor"]["costos"]["costo_servicio_usd"] == "480.00"
    d = ok(cliente.get(f"/api/labores/{nueva['id']}", headers=est["h_encargado"]))
    assert "US$" not in str(d)
    # Solo cambia un costo que después no ve: confirma el que dijo, y se guarda.
    rev = ok(editar(cliente, est, nueva["id"], "h_encargado", revisar=True, tipo="disco", contratado=True, ha="40",
                    costo_real={"importe": "15", "por": "ha", "moneda": "USD"}))
    assert rev["cambios"] == [{"dato": "Costo que dijiste", "antes": None, "despues": "US$ 15 por ha"}]


def test_otro_establecimiento_no_la_edita(cliente, est, admin):  # noqa: F811
    from api.test_panel_lluvias import con_cuenta
    vieja = cargar(cliente, est, tipo="disco")
    otro = crear_establecimiento(admin, "Ajeno")
    r = cliente.post(f"/api/labores/{vieja['id']}/editar", json=labor(otro, tipo="disco"), headers=con_cuenta(admin, otro["dueno"]))
    assert r.status_code == 404
    assert ok(cliente.get(f"/api/labores/{vieja['id']}", headers=est["h_dueno"]))["anulacion"] is None


def test_la_siembra_conserva_ciclo_y_campana(cliente, est, admin):  # noqa: F811
    soja = next(c["id"] for c in ok(cliente.get("/api/configuracion", headers=est["h_dueno"]))["cultivos"] if c["nombre"] == "Soja")
    vieja = cargar(cliente, est, tipo="siembra", cultivo_id=soja)
    admin.execute("update ciclo set campana_anio = campana_anio + 1 where id = %s", (vieja["ciclo"]["id"],))
    campana = admin.execute("select campana_anio from ciclo where id = %s", (vieja["ciclo"]["id"],)).fetchone()[0]
    nueva = ok(editar(cliente, est, vieja["id"], tipo="siembra", cultivo_id=soja, notas="11 semillas por metro"))
    assert nueva["ciclo"]["id"] == vieja["ciclo"]["id"] and nueva["ciclo"]["estado"] == "abierto"
    assert admin.execute("select campana_anio from ciclo where id = %s", (vieja["ciclo"]["id"],)).fetchone()[0] == campana


def test_ciclo_cerrado_no_se_edita(cliente, est, admin):  # noqa: F811
    vieja = cargar(cliente, est, tipo="disco")
    ok(cliente.post(f"/api/lotes/{est['lote']}/cerrar", json={"fecha": "2026-12-04"}, headers=est["h_dueno"]))
    r = editar(cliente, est, vieja["id"], tipo="disco", ha="10")
    assert (r.status_code, r.json()["codigo"]) == (422, "ciclo_cerrado")


def test_la_misma_edicion_dos_veces(cliente, est):  # noqa: F811
    vieja = cargar(cliente, est, tipo="disco")
    h = {**est["h_dueno"], "Idempotency-Key": str(uuid.uuid4())}
    cuerpo = labor(est, tipo="disco", ha="10")
    primera = ok(cliente.post(f"/api/labores/{vieja['id']}/editar", json=cuerpo, headers=h))
    assert ok(cliente.post(f"/api/labores/{vieja['id']}/editar", json=cuerpo, headers=h))["id"] == primera["id"]


def test_una_con_temporales_conserva_lo_que_costo(cliente, est, admin):  # noqa: F811
    ciclo = cargar(cliente, est, tipo="disco")["ciclo"]["id"]
    vieja = labor_vieja_con_temporales(admin, est, ciclo)                 # 3 personas x 2 días x US$ 30
    nueva = ok(editar(cliente, est, vieja, tipo="carpida", ha="10", fecha="2026-12-01", mantener_costo=True))
    assert nueva["costos"]["costo_servicio_usd"] == "180.00" and nueva["temporales"] is None


def test_la_base_no_deja_corregir_una_que_no_se_anulo(cliente, est, app):  # noqa: F811
    import psycopg
    from db.helpers import ctx
    vieja = cargar(cliente, est, tipo="disco")
    with app.transaction(force_rollback=True):
        ctx(app, est["dueno"], est["est"])
        with pytest.raises(psycopg.errors.CheckViolation, match="no se anuló"):
            app.execute("insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, corrige_id) values "
                        "(%s, %s, (select id from tipo_labor where codigo = 'disco'), '2026-12-02', 10, %s)",
                        (est["est"], est["lote"], vieja["id"]))
