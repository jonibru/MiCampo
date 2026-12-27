"""API del panel: uso de silobolsas, repuestos y otros, con anulación (pedido del dueño del 26/12/2026; RF-19, RN-09,
RN-32, RNF-01, RNF-16). Contrato: docs/api-panel.md."""
import pytest
from api.test_panel_insumos_unidad import (cliente, comprar, con_clave, est, nuevo, ok, pool, rechazo,  # noqa: F401
                                           stock)
from api.test_panel_lluvias import con_cuenta
from db.helpers import crear_establecimiento

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture
def cosas(cliente, est):
    comprar(cliente, est, nuevo("Silobolsa 9x75", "silobolsa", "unidad", "10", "150"),
            nuevo("Filtro de aceite", "repuesto", "unidad", "2", tipo_repuesto="filtro", modelo="John Deere"),
            nuevo("Caño de riego", "otro", "m", "100"), nuevo("Zqurea", "fertilizante", "kg", "500"))
    return {nombre: p["producto_id"] for nombre, p in stock(cliente, est["h_dueno"]).items()}


def uso(producto, cantidad="1", fecha="2026-12-03", **extra):
    return {"fecha": fecha, "producto_id": producto, "cantidad": cantidad, **extra}


def usar(cliente, h, cuerpo):
    return ok(cliente.post("/api/usos", json=cuerpo, headers=con_clave(h)), 201)


def queda(cliente, est, nombre):
    return stock(cliente, est["h_dueno"])[nombre]["stock"]


def test_usar_descuenta_del_stock_y_se_lista(cliente, admin, est, cosas):
    h = est["h_encargado"]
    u = usar(cliente, h, uso(cosas["Silobolsa 9x75"]))
    assert (u["cantidad"], u["stock"], u["aviso"], u["puede_anular"]) == ("1", "9", None, True)
    assert u["producto"] == {"id": cosas["Silobolsa 9x75"], "nombre": "Silobolsa 9x75", "categoria": "silobolsa",
                             "unidad": "unidad", "modelo": None, "rodado": None}
    assert not [k for k in u if "usd" in k or "precio" in k]                  # sin importes (RB-18)
    r = usar(cliente, h, uso(cosas["Filtro de aceite"]))
    assert r["producto"]["modelo"] == "John Deere"
    usar(cliente, h, uso(cosas["Caño de riego"], "12,5"))
    assert [queda(cliente, est, n) for n in ("Silobolsa 9x75", "Filtro de aceite", "Caño de riego")] == [
        "9.000", "1.000", "87.500"]
    lista = ok(cliente.get("/api/usos", headers=h))
    assert [x["producto"]["nombre"] for x in lista["usos"]] == ["Caño de riego", "Filtro de aceite", "Silobolsa 9x75"]
    assert [f[0] for f in admin.execute("select tipo from movimiento_stock where establecimiento_id = %s "
                                        "and tipo like 'uso%%' order by orden", (est["est"],)).fetchall()] == [
        "uso", "uso_repuesto", "uso"]


def test_usar_mas_de_lo_que_hay_se_guarda_y_avisa_el_negativo(cliente, est, cosas):
    r = usar(cliente, est["h_dueno"], uso(cosas["Silobolsa 9x75"], "12"))
    assert r["stock"] == "-2"
    assert r["aviso"] == "Ojo: el stock de Silobolsa 9x75 queda en -2 unidades. Revisalo."
    assert queda(cliente, est, "Silobolsa 9x75") == "-2.000"


def test_anular_devuelve_el_stock_y_el_encargado_solo_los_suyos(cliente, est, cosas):
    del_dueno = usar(cliente, est["h_dueno"], uso(cosas["Silobolsa 9x75"], "3"))
    del_encargado = usar(cliente, est["h_encargado"], uso(cosas["Silobolsa 9x75"], "2"))
    r = cliente.post(f"/api/usos/{del_dueno['id']}/anular", headers=con_clave(est["h_encargado"]))
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo podés anular los usos que cargaste vos.")
    ok(cliente.post(f"/api/usos/{del_encargado['id']}/anular", headers=con_clave(est["h_encargado"])), 204)
    assert queda(cliente, est, "Silobolsa 9x75") == "7.000"
    ok(cliente.post(f"/api/usos/{del_dueno['id']}/anular", json={"motivo": "no se usó"},
                    headers=con_clave(est["h_dueno"])), 204)
    assert queda(cliente, est, "Silobolsa 9x75") == "10.000"
    r = cliente.post(f"/api/usos/{del_dueno['id']}/anular", headers=con_clave(est["h_dueno"]))
    assert r.status_code == 404, r.text
    assert ok(cliente.get("/api/usos", headers=est["h_dueno"]))["usos"] == []


def test_los_usos_estan_en_el_historial_y_no_las_compras(cliente, est, cosas):
    u = usar(cliente, est["h_encargado"], uso(cosas["Silobolsa 9x75"]))
    r = ok(cliente.get("/api/historial", params={"tipo": "uso"}, headers=est["h_dueno"]))
    assert (r["total"], [c["uso"]["id"] for c in r["cargas"]]) == (1, [u["id"]])
    todo = ok(cliente.get("/api/historial", headers=est["h_dueno"]))
    assert sorted(c["tipo"] for c in todo["cargas"]) == ["compra", "uso"]
    ok(cliente.post(f"/api/usos/{u['id']}/anular", json={"motivo": "error"}, headers=con_clave(est["h_dueno"])), 204)
    anuladas = ok(cliente.get("/api/historial", params={"anuladas": "solo"}, headers=est["h_dueno"]))["cargas"]
    assert [(c["tipo"], c["anulacion"]["motivo"], c["uso"]["puede_anular"]) for c in anuladas] == [
        ("uso", "error", False)]


def test_la_misma_clave_no_descuenta_dos_veces(cliente, est, cosas):
    h = con_clave(est["h_dueno"])
    a = ok(cliente.post("/api/usos", json=uso(cosas["Silobolsa 9x75"]), headers=h), 201)
    b = ok(cliente.post("/api/usos", json=uso(cosas["Silobolsa 9x75"]), headers=h), 201)
    assert a == b and queda(cliente, est, "Silobolsa 9x75") == "9.000"


@pytest.mark.parametrize("cambios,mensaje,campo", [
    ({"cantidad": "0"}, "La cantidad tiene que ser más que cero.", "cantidad"),
    ({"cantidad": "-1"}, "La cantidad no puede ser negativa.", "cantidad"),
    ({"cantidad": None}, "Falta la cantidad.", "cantidad"),
    ({"fecha": "2026-12-05"}, "La fecha del uso no puede ser futura.", "fecha"),
    ({"producto_id": None}, "Falta el producto.", "producto_id"),
    ({"producto_id": "11111111-1111-1111-1111-111111111111"}, "El producto no existe.", "producto_id"),
])
def test_lo_que_no_se_puede_cargar(cliente, est, cosas, cambios, mensaje, campo):
    r = cliente.post("/api/usos", json={**uso(cosas["Silobolsa 9x75"]), **cambios}, headers=con_clave(est["h_dueno"]))
    assert rechazo(r) == (mensaje, campo)
    assert queda(cliente, est, "Silobolsa 9x75") == "10.000"


def test_un_agroquimico_no_se_carga_como_uso(cliente, est, cosas):
    r = cliente.post("/api/usos", json=uso(cosas["Zqurea"]), headers=con_clave(est["h_dueno"]))
    assert rechazo(r) == (
        "Ese producto se usa en una labor: acá van las silobolsas, los repuestos y los otros.", "producto_id")


def test_un_establecimiento_no_ve_ni_toca_los_usos_de_otro(cliente, admin, est, cosas):
    u = usar(cliente, est["h_dueno"], uso(cosas["Silobolsa 9x75"]))
    otro = crear_establecimiento(admin, "Panel usos ajeno")
    h = con_cuenta(admin, otro["dueno"])
    r = cliente.post("/api/usos", json=uso(cosas["Silobolsa 9x75"]), headers=con_clave(h))
    assert rechazo(r) == ("El producto no existe.", "producto_id")
    assert cliente.post(f"/api/usos/{u['id']}/anular", headers=con_clave(h)).status_code == 404
    assert ok(cliente.get("/api/usos", headers=h))["usos"] == []
    assert ok(cliente.get("/api/historial", params={"tipo": "uso"}, headers=h))["total"] == 0
    assert queda(cliente, est, "Silobolsa 9x75") == "9.000"
