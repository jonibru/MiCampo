"""API del panel: cosecha y granos (RF-14, RF-16, RF-30, RN-20, RN-33, RB-18, RNF-01, RNF-16). Contrato: docs/api-panel.md."""
import uuid

import pytest
from api.test_panel_silobolsas import cliente, con_clave, ok, pool  # noqa: F401  (fixtures)
from api.test_panel_lluvias import con_cuenta
from db.helpers import crear_establecimiento
from operaciones.test_granos_op import referencias, sembrar

HOY = "2026-12-23"


@pytest.fixture
def est(admin):
    d = crear_establecimiento(admin, "Panel granos")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    d["girasol"] = admin.execute("select id from cultivo where nombre = 'Girasol'").fetchone()[0]
    d["ciclo"] = sembrar(admin, d, d["lote"])
    return d


def cosechar(cliente, e, *partes, quien="h_dueno", estado=201, **kw):
    cuerpo = {"fecha": HOY, "lote_id": str(e["lote"]), "partes": list(partes), **kw}
    return ok(cliente.post("/api/cosechas", json=cuerpo, headers=con_clave(e[quien])), estado)


def a_bolsa(toneladas="60", nombre="Casa-01", **kw):
    return {"destino": "bolson", "toneladas": toneladas, "silobolsa": nombre, **kw}


def pedir(cliente, e, ruta, quien="h_dueno", estado=200):
    return ok(cliente.get(f"/api/{ruta}", headers=e[quien]), estado)


def sacar(cliente, e, quien="h_dueno", estado=201, **kw):
    return ok(cliente.post("/api/granos/salidas", json={"fecha": HOY, **kw}, headers=con_clave(e[quien])), estado)


def test_una_cosecha_en_tres_partes(cliente, est):
    r = cosechar(cliente, est, a_bolsa("180"), {"destino": "acopio", "toneladas": "36", "acopio": "Unión Agrícola"},
                 {"destino": "directa", "toneladas": "30", "comprador": "Molino"}, humedad="11.5")
    assert [c["que_fue"] for c in r["cargas"]] == [
        "Cosecha de 180 t de girasol a la Silobolsa Casa-01", "Cosecha de 36 t de girasol a Unión Agrícola",
        "Cosecha de 30 t de girasol, vendidas a Molino"]
    assert r["cargas"][2]["condicion"] == 1 and r["cargas"][0]["humedad"] == "11.5"
    assert (r["resultado"]["cosechado"], r["resultado"]["rinde"], r["resultado"]["guardado"],
            r["resultado"]["vendido_sin_precio"]) == ("246", "2460", "216", "30")
    g = pedir(cliente, est, "granos")
    assert [(s["nombre"], s["toneladas"], s["donde"], s["lotes"][0]["nombre"]) for s in g["silobolsas"]] == [
        ("Casa-01", "180", None, "Lote 1")]
    assert [(a["acopio"]["nombre"], a["toneladas"]) for a in g["acopios"]] == [("Unión Agrícola", "36")]
    assert [(v["toneladas"], v["comprador"]) for v in g["sin_precio"]] == [("30", "Molino")]
    assert [a["nombre"] for a in g["lista_acopios"]] == ["Unión Agrícola"]


def test_opciones_para_cargar(cliente, est):
    antes = pedir(cliente, est, f"cosechas/opciones?lote_id={est['lote']}")
    assert antes["ciclo"]["cultivo"]["nombre"] == "Girasol" and antes["cosechado"] == "0" and antes["rinde"] is None
    assert (antes["nombre_en_lote"], antes["nombre_en_casa"], antes["silobolsas"]) == ("Campo-01", "Casa-01", [])
    cosechar(cliente, est, a_bolsa())
    despues = pedir(cliente, est, f"cosechas/opciones?lote_id={est['lote']}")
    assert (despues["cosechado"], despues["rinde"], despues["nombre_en_casa"]) == ("60", "600", "Casa-02")
    assert [s["nombre"] for s in despues["silobolsas"]] == ["Casa-01"]


def test_opciones_sin_siembra(cliente, est, admin):
    lote = admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Vacío', 10) "
                         "returning id", (est["est"], est["campo"])).fetchone()[0]
    r = pedir(cliente, est, f"cosechas/opciones?lote_id={lote}", estado=422)
    assert (r["campo"], r["codigo"]) == ("lote_id", "ciclo_sin_siembra")
    assert pedir(cliente, est, "cosechas/opciones", estado=422)["campo"] == "lote_id"


def test_se_suma_a_una_bolsa_que_ya_esta(cliente, est):
    cosechar(cliente, est, a_bolsa())
    bolsa = pedir(cliente, est, "granos")["silobolsas"][0]["id"]
    cosechar(cliente, est, {"destino": "bolson", "toneladas": "20.5", "silobolsa_id": bolsa})
    assert [s["toneladas"] for s in pedir(cliente, est, "granos")["silobolsas"]] == ["80.5"]


def test_una_parte_mal_no_carga_ninguna(cliente, est):
    r = cosechar(cliente, est, a_bolsa(), {"destino": "acopio", "toneladas": "10"}, estado=422)
    assert (r["campo"], r["mensaje"]) == ("partes.1.acopio_id", "Elegí el acopio.")
    assert pedir(cliente, est, "granos")["silobolsas"] == []


@pytest.mark.parametrize("cambio, campo", [
    ({"partes": []}, "partes"), ({"partes": None}, "partes"), ({"fecha": "2026-12-24"}, "fecha"),
    ({"lote_id": None}, "lote_id"), ({"humedad": "120"}, "humedad"),
    ({"partes": [{"destino": "bolson", "toneladas": 60, "silobolsa": "Casa-01"}]}, "partes.0.toneladas"),
    ({"partes": [{"destino": "tolva", "toneladas": "60"}]}, "partes.0.destino"),
    ({"partes": [{"destino": "directa", "toneladas": "60", "condicion": 3}]}, "partes.0.condicion"),
    ({"partes": ["60"]}, None),
])
def test_cosecha_invalida(cliente, est, cambio, campo):
    cuerpo = {"fecha": HOY, "lote_id": str(est["lote"]), "partes": [a_bolsa()], **cambio}
    assert ok(cliente.post("/api/cosechas", json=cuerpo, headers=con_clave(est["h_dueno"])), 422).get("campo") == campo


def test_el_mismo_pedido_dos_veces_carga_una(cliente, est):
    h, cuerpo = con_clave(est["h_dueno"]), {"fecha": HOY, "lote_id": str(est["lote"]), "partes": [a_bolsa()]}
    a, b = (ok(cliente.post("/api/cosechas", json=cuerpo, headers=h), 201) for _ in range(2))
    assert a == b and pedir(cliente, est, "granos")["silobolsas"][0]["toneladas"] == "60"


def test_venta_precio_y_margen(cliente, est, admin):
    referencias(admin, est)
    cosechar(cliente, est, a_bolsa("100"))
    bolsa = pedir(cliente, est, "granos")["silobolsas"][0]["id"]
    v = sacar(cliente, est, tipo="venta", silobolsa_id=bolsa, toneladas="40", comprador="Molino")
    assert v["queda"] == "60" and v["carga"]["precio_t"] is None and v["carga"]["que_fue"].startswith("Venta de 40 t")
    con = ok(cliente.post(f"/api/granos/movimientos/{v['carga']['id']}/precio", json={"precio_t": "350"},
                          headers=est["h_dueno"]))
    assert con["precio_t"] == "350" and pedir(cliente, est, "granos")["sin_precio"] == []
    r = pedir(cliente, est, f"lotes/{est['lote']}/cosecha")["resultado"]
    # 40 t a 350 y 60 t a los 400 de referencia, menos 100 t de flete a 50 y 100 ha de cosecha a 60.
    assert (r["precio_promedio_t"], r["precio_referencia_t"], r["faltan"]) == ("350.00", "400", [])
    assert r["margen"] == {"entra": "38000.00", "flete": "5000.00", "alquiler": "0.00", "gastos": "0.00",
                           "cosecha": "6000.00", "queda": "27000.00", "queda_ha": "270.00", "estimado": True}


def test_el_encargado_no_ve_precios_ni_margen(cliente, est, admin):
    referencias(admin, est)
    cosechar(cliente, est, {"destino": "directa", "toneladas": "30", "precio_t": "350"})
    r = pedir(cliente, est, f"lotes/{est['lote']}/cosecha", "h_encargado")["resultado"]
    assert r["cosechado"] == "30" and r["rinde"] == "300"
    assert (r["margen"], r["precio_promedio_t"], r["precio_referencia_t"]) == (None, None, None)
    carga = pedir(cliente, est, "historial?tipo=grano", "h_encargado")["cargas"][0]["grano"]
    assert carga.get("precio_t") is None and carga["toneladas"] == "30"
    # Tampoco en la respuesta de lo que carga él.
    suya = cosechar(cliente, est, {"destino": "directa", "toneladas": "5", "precio_t": "360"}, quien="h_encargado")
    assert suya["cargas"][0]["precio_t"] is None and "360" not in str(suya)


def test_salidas_de_todo_tipo(cliente, est):
    cosechar(cliente, est, a_bolsa("100"))
    bolsa = pedir(cliente, est, "granos")["silobolsas"][0]["id"]
    e = sacar(cliente, est, tipo="envio", silobolsa_id=bolsa, toneladas="30", acopio_destino="Unión Agrícola", camiones=1)
    assert e["carga"]["que_fue"] == "Envío de 30 t de girasol de la Silobolsa Casa-01 a Unión Agrícola"
    a = sacar(cliente, est, tipo="alquiler", silobolsa_id=bolsa, toneladas="20", campo_id=str(est["campo"]))
    assert a["carga"]["campo"] == "Campo" and a["queda"] == "50"
    fin = sacar(cliente, est, tipo="vaciado", silobolsa_id=bolsa)
    assert fin["queda"] == "0" and pedir(cliente, est, "granos")["silobolsas"] == []
    acopio = pedir(cliente, est, "granos")["acopios"][0]
    v = sacar(cliente, est, tipo="venta", acopio_id=acopio["acopio"]["id"], cultivo_id=acopio["cultivo"]["id"], toneladas="35")
    assert v["queda"] == "-5"                          # salió más de lo que había: se permite y se avisa (RN-32)


@pytest.mark.parametrize("cambio, campo", [
    ({"tipo": "regalo"}, "tipo"), ({"tipo": "envio"}, "acopio_destino_id"), ({"tipo": "alquiler"}, "campo_id"),
    ({"tipo": "venta", "silobolsa_id": None}, "desde"), ({"tipo": "venta", "toneladas": None}, "toneladas"),
    ({"tipo": "venta", "silobolsa_id": "x"}, "desde"), ({"tipo": "venta", "precio_t": 350}, "precio"),
])
def test_salida_invalida(cliente, est, cambio, campo):
    cosechar(cliente, est, a_bolsa())
    bolsa = pedir(cliente, est, "granos")["silobolsas"][0]["id"]
    assert sacar(cliente, est, estado=422, **{"silobolsa_id": bolsa, "toneladas": "10", **cambio})["campo"] == campo


def test_anular_devuelve_y_queda_en_el_historial(cliente, est):
    carga = cosechar(cliente, est, a_bolsa())["cargas"][0]
    del_lote = pedir(cliente, est, f"lotes/{est['lote']}/historial")["cargas"]
    assert [c["grano"]["id"] for c in del_lote if c["tipo"] == "grano"] == [carga["id"]]
    ok(cliente.post(f"/api/granos/movimientos/{carga['id']}/anular", json={"motivo": "era otro lote"},
                    headers=est["h_dueno"]), 204)
    assert pedir(cliente, est, "granos")["silobolsas"] == []
    assert pedir(cliente, est, f"lotes/{est['lote']}/cosecha") == {"resultado": None}
    assert pedir(cliente, est, "historial?tipo=grano")["cargas"] == []
    anulada = pedir(cliente, est, "historial?tipo=grano&anuladas=con")["cargas"]
    assert [(c["grano"]["anulada"], c["anulacion"]["motivo"]) for c in anulada] == [(True, "era otro lote")]


def test_el_encargado_no_anula_lo_ajeno(cliente, est):
    carga = cosechar(cliente, est, a_bolsa())["cargas"][0]
    r = cliente.post(f"/api/granos/movimientos/{carga['id']}/anular", json={}, headers=est["h_encargado"])
    assert r.status_code == 403


def test_otro_establecimiento_no_ve_ni_toca(cliente, est, admin):
    carga = cosechar(cliente, est, a_bolsa())["cargas"][0]
    otro = crear_establecimiento(admin, "Otro granos")
    otro["h_dueno"] = con_cuenta(admin, otro["dueno"])
    assert pedir(cliente, otro, "granos")["silobolsas"] == []
    for ruta in (f"granos/movimientos/{carga['id']}", f"lotes/{est['lote']}/cosecha",
                 f"cosechas/opciones?lote_id={est['lote']}", f"granos/movimientos/{uuid.uuid4()}"):
        pedir(cliente, otro, ruta, estado=404)
    r = cliente.post(f"/api/granos/movimientos/{carga['id']}/precio", json={"precio_t": "1"}, headers=otro["h_dueno"])
    assert r.status_code == 404
    cosechar(cliente, {**otro, "lote": est["lote"]}, a_bolsa(), estado=404)


def test_sin_sesion(cliente):
    assert cliente.get("/api/granos").status_code == 401
