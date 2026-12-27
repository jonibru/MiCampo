"""La misma labor en varios lotes desde el panel (RF-08; decisión del 21/12/2026: una carga por lote).

Reparto de los totales según las ha (RB-05: se muestra antes de guardar), todo o nada (RNF-01), sin duplicados
(RB-02), sin importes para el encargado (RB-18) y sin cruzar establecimientos (RNF-16).
"""
import uuid
from decimal import Decimal

import pytest
from api.test_panel_labores import cliente, est, pool  # noqa: F401  (fixtures)
from api.test_panel_labores import crear_producto, ok
from api.test_panel_lluvias import con_cuenta
from db.helpers import codigo_libre, crear_establecimiento

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


def nuevo_lote(cliente, est, nombre, ha):
    return ok(cliente.post("/api/lotes", json={"campo_id": str(est["campo"]), "nombre": nombre, "ha_limpias": ha},
                           headers=est["h_dueno"]), 201)["id"]


@pytest.fixture
def lotes(cliente, est):  # noqa: F811
    """El lote de 100 ha del establecimiento, uno de 50 y uno de 33,33."""
    return [str(est["lote"]), nuevo_lote(cliente, est, "Lote 2", "50"), nuevo_lote(cliente, est, "Lote 3", "33.33")]


def cuerpo(lotes, ha=("100", "50", "33.33"), **kw):
    return {"lotes": [{"lote_id": i, "ha": h} for i, h in zip(lotes, ha)], "fecha": "2026-12-02",
            "tipo": "pulverizacion_mosquito", "insumos": [], **kw}


def insumo(producto, **kw):
    return {"producto_id": producto["producto_id"], "unidad": producto["unidad"], **kw}


def semilla(cliente, est, kg_por_bolsa="40"):
    soja = ok(cliente.get("/api/configuracion", headers=est["h_dueno"]))["cultivos"][0]["id"]
    p = ok(cliente.post("/api/productos", json={
        "nombre": f"Semilla {uuid.uuid4().hex[:6]}", "categoria": "semilla", "unidad": "bolsa", "cultivo_id": soja,
        "kg_por_bolsa": kg_por_bolsa, "precio_usd": "30"}, headers=est["h_dueno"]), 201)
    return soja, p


def guardar(cliente, headers, c, clave=None, estado=201):
    h = {**headers, **({"Idempotency-Key": clave} if clave else {})}
    return ok(cliente.post("/api/labores/varias", json=c, headers=h), estado)


@pytest.fixture
def catalogo(admin):
    """Un producto del catálogo que el establecimiento todavía no tiene."""
    codigo = codigo_libre(admin, "herbicida")
    return {"unidad": "l", "catalogo_id": str(admin.execute(
        "insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
        "values (%s, %s, 'herbicida', 'l', 6) returning id", (codigo, f"Varios lotes {codigo}")).fetchone()[0])}


def guardadas(admin, est):
    """Lo que hay escrito del establecimiento: labores, movimientos de stock, ciclos y productos."""
    return tuple(admin.execute(f"select count(*) from {t} where establecimiento_id = %s", (est["est"],)).fetchone()[0]
                 for t in ("labor", "movimiento_stock", "ciclo", "producto"))


def descontado(admin, producto):
    return -admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s",
                          (producto["producto_id"],)).fetchone()[0]


def test_dosis_por_ha_es_una_carga_por_lote_con_su_stock_y_costo(cliente, est, lotes, admin):  # noqa: F811
    glifo = crear_producto(cliente, est)
    ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "pulverizacion", "tipo_labor": "pulverizacion_mosquito", "valor": "10"}]}, headers=est["h_dueno"]))
    r = guardar(cliente, est["h_dueno"], cuerpo(lotes, insumos=[insumo(glifo, dosis_ha="2")]))

    assert [(l["lote"]["id"], l["ha"]) for l in r["labores"]] == list(zip(lotes, ["100.00", "50.00", "33.33"]))
    assert [l["insumos"][0]["cantidad_producto"] for l in r["labores"]] == ["200.000", "100.000", "66.660"]
    assert [l["costos"]["costo_servicio_usd"] for l in r["labores"]] == ["1000.00", "500.00", "333.30"]
    assert [l["costos"]["costo_insumos_usd"] for l in r["labores"]] == ["800.00", "400.00", "266.64"]
    assert descontado(admin, glifo) == Decimal("366.660")                       # una sola vez
    assert guardadas(admin, est)[:2] == (3, 3)
    assert r["avisos"] == ["Ojo: el stock de Glifosato queda en -366,66 l."]    # una vez, con el stock final


def test_un_total_se_reparte_por_ha_y_las_partes_suman_lo_dicho(cliente, est, lotes, admin):  # noqa: F811
    glifo = crear_producto(cliente, est)
    r = guardar(cliente, est["h_dueno"], cuerpo(lotes, contratado=True, insumos=[insumo(glifo, cantidad="100")],
                                                costo_real={"importe": "1000", "por": "total", "moneda": "USD"}))

    cantidades = [Decimal(l["insumos"][0]["cantidad_producto"]) for l in r["labores"]]
    assert cantidades == [Decimal("54.547"), Decimal("27.273"), Decimal("18.180")]
    assert sum(cantidades) == 100 == descontado(admin, glifo)
    importes = [Decimal(l["costo_real"]["importe"]) for l in r["labores"]]
    assert importes == [Decimal("545.47"), Decimal("272.73"), Decimal("181.80")]
    assert sum(importes) == 1000 == sum(Decimal(l["costos"]["costo_servicio_usd"]) for l in r["labores"])


def test_un_total_en_pesos_se_reparte_en_pesos(cliente, est, lotes, dolar_actual):  # noqa: F811
    dolar_actual(1000)
    r = guardar(cliente, est["h_dueno"], cuerpo(lotes, tipo="carpida",
                                                costo_real={"importe": "400000", "por": "total", "moneda": "ARS"}))
    assert sum(Decimal(l["costo_real"]["importe"]) for l in r["labores"]) == Decimal("400000")
    assert {l["costo_real"]["moneda"] for l in r["labores"]} == {"ARS"}


def test_un_precio_por_ha_va_igual_en_cada_lote(cliente, est, lotes):  # noqa: F811
    r = guardar(cliente, est["h_dueno"], cuerpo(lotes, contratado=True,
                                                costo_real={"importe": "12", "por": "ha", "moneda": "USD"}))
    assert [l["costos"]["costo_servicio_usd"] for l in r["labores"]] == ["1200.00", "600.00", "399.96"]


@pytest.mark.parametrize("unidad, total, kg_por_bolsa, bolsas", [
    ("bolsa", "10", "40", [5, 3, 2]),            # repartido con fracciones y redondeado por lote darían 11
    ("bolsa", "10.5", "40", [6, 3, 2]),          # como en un solo lote: 10,5 bolsas descuentan 11
    ("kg", "410", "40", [6, 3, 2]),              # 410 kg son 11 bolsas (10,25)
    ("kg", "400", "40", [5, 3, 2]),
])
def test_las_bolsas_se_reparten_enteras(cliente, est, lotes, admin, unidad, total, kg_por_bolsa, bolsas):  # noqa: F811
    soja, p = semilla(cliente, est, kg_por_bolsa)
    r = guardar(cliente, est["h_dueno"], cuerpo(lotes, tipo="siembra", cultivo_id=soja, insumos=[
        {"producto_id": p["producto_id"], "unidad": unidad, "cantidad": total}]))
    assert [int(Decimal(l["insumos"][0]["cantidad_producto"])) for l in r["labores"]] == bolsas
    assert descontado(admin, p) == sum(bolsas)


def test_menos_bolsas_que_lotes_no_se_carga_nada(cliente, est, lotes, admin):  # noqa: F811
    soja, p = semilla(cliente, est)
    antes = guardadas(admin, est)
    c = cuerpo(lotes, tipo="siembra", cultivo_id=soja,
               insumos=[{"producto_id": p["producto_id"], "unidad": "bolsa", "cantidad": "2"}])
    for ruta, estado in (("/api/labores/varias/revisar", 422), ("/api/labores/varias", 422)):
        r = ok(cliente.post(ruta, json=c, headers=est["h_dueno"]), estado)
        assert r["campo"] == "insumos.0.cantidad"
        assert r["mensaje"] == ("No alcanza para los 3 lotes: las bolsas van enteras. Cargá la dosis por ha o "
                                "cada lote por separado.")
    assert guardadas(admin, est) == antes


def test_revisar_muestra_el_reparto_y_no_escribe(cliente, est, lotes, admin):  # noqa: F811
    glifo = crear_producto(cliente, est)
    antes = guardadas(admin, est)
    r = ok(cliente.post("/api/labores/varias/revisar", json=cuerpo(lotes, insumos=[insumo(glifo, cantidad="100")]),
                        headers=est["h_dueno"]))
    assert [l["ha"] for l in r["labores"]] == ["100.00", "50.00", "33.33"]
    assert [l["insumos"][0]["cantidad_producto"] for l in r["labores"]] == ["54.547", "27.273", "18.180"]
    assert "Ojo: el stock de Glifosato queda en -100 l." in r["avisos"]
    assert guardadas(admin, est) == antes


@pytest.mark.parametrize("ruta", ["/api/labores/varias/revisar", "/api/labores/varias"])
def test_si_falla_un_lote_no_queda_nada(cliente, est, lotes, admin, catalogo, ruta):  # noqa: F811
    glifo = crear_producto(cliente, est)
    antes = guardadas(admin, est)
    r = cliente.post(ruta, json=cuerpo(lotes, ha=("100", "60", "33.33"), insumos=[
        insumo(glifo, dosis_ha="2"), {"catalogo_id": catalogo["catalogo_id"], "unidad": catalogo["unidad"],
                                      "dosis_ha": "1"}]), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["codigo"]) == (422, "lotes.1.ha", "ha_de_mas")
    assert r.json()["mensaje"] == "Lote 2 (Campo): El lote tiene 50 ha limpias en este ciclo y la labor dice 60 ha."
    assert guardadas(admin, est) == antes          # ni el primer lote, ni el producto copiado del catálogo


def test_un_producto_del_catalogo_se_copia_una_sola_vez(cliente, est, lotes, admin, catalogo):  # noqa: F811
    linea = {"catalogo_id": catalogo["catalogo_id"], "unidad": catalogo["unidad"], "dosis_ha": "1"}
    r = ok(cliente.post("/api/labores/varias/revisar", json=cuerpo(lotes, insumos=[linea]), headers=est["h_dueno"]))
    assert all(l["insumos"][0]["producto"]["id"] is None for l in r["labores"])
    guardar(cliente, est["h_dueno"], cuerpo(lotes, insumos=[linea]))
    assert guardadas(admin, est)[3] == 1


def test_siembra_con_otro_cultivo_abierto_dice_en_que_lote(cliente, est, lotes, admin):  # noqa: F811
    cultivos = ok(cliente.get("/api/configuracion", headers=est["h_dueno"]))["cultivos"]
    ok(cliente.post("/api/labores", json={"lote_id": lotes[2], "fecha": "2026-11-20", "tipo": "siembra", "ha": "10",
                                          "cultivo_id": cultivos[1]["id"], "insumos": []}, headers=est["h_dueno"]), 201)
    antes = guardadas(admin, est)
    r = cliente.post("/api/labores/varias", json=cuerpo(lotes, tipo="siembra", cultivo_id=cultivos[0]["id"]),
                     headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["codigo"]) == (422, "lotes.2.lote_id", "otro_ciclo_abierto")
    assert r.json()["mensaje"].startswith("Lote 3 (Campo): El lote tiene abierto el ciclo de ")
    assert guardadas(admin, est) == antes


def test_un_reintento_con_la_misma_clave_no_carga_de_nuevo(cliente, est, lotes, admin):  # noqa: F811
    glifo = crear_producto(cliente, est)
    c = cuerpo(lotes, insumos=[insumo(glifo, cantidad="100")])
    clave = str(uuid.uuid4())
    primera = guardar(cliente, est["h_dueno"], c, clave)
    assert guardar(cliente, est["h_dueno"], c, clave) == primera
    assert guardadas(admin, est)[:2] == (3, 3) and descontado(admin, glifo) == 100
    r = guardar(cliente, est["h_dueno"], cuerpo(lotes[:2], ha=("100", "50")), clave, estado=409)
    assert r["error"] == "clave_repetida"
    assert guardadas(admin, est)[0] == 3


def test_el_encargado_carga_sin_ver_importes(cliente, est, lotes, admin):  # noqa: F811
    glifo = crear_producto(cliente, est)
    c = cuerpo(lotes, contratado=True, insumos=[insumo(glifo, dosis_ha="2")],
               costo_real={"importe": "1000", "por": "total", "moneda": "USD"})
    rev = ok(cliente.post("/api/labores/varias/revisar", json=c, headers=est["h_encargado"]))
    clave = str(uuid.uuid4())
    hecha = guardar(cliente, est["h_encargado"], c, clave)
    otra_vez = guardar(cliente, est["h_encargado"], c, clave)
    for r in (rev, hecha, otra_vez):
        texto = str(r)
        assert "costo" not in texto and "precio" not in texto and "545.47" not in texto
    del_dueno = ok(cliente.get(f"/api/labores?lote_id={lotes[0]}", headers=est["h_dueno"]))["labores"][0]
    assert del_dueno["costo_real"]["importe"] == "545.47"
    assert del_dueno["creado_por"]["id"] == str(est["encargado"])


def test_no_se_carga_en_un_lote_de_otro_establecimiento(cliente, est, lotes, admin):  # noqa: F811
    otro = crear_establecimiento(admin, "Ajeno")
    otro["h_dueno"] = con_cuenta(admin, otro["dueno"])
    antes, antes_otro = guardadas(admin, est), guardadas(admin, otro)
    r = cliente.post("/api/labores/varias", json=cuerpo([lotes[0], str(otro["lote"])], ha=("10", "10")),
                     headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "lotes.1.lote_id", "El lote no existe.")
    assert (guardadas(admin, est), guardadas(admin, otro)) == (antes, antes_otro)


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"lotes": []}, "lotes", "Elegí al menos un lote."),
    ({"lotes": None}, "lotes", "Elegí al menos un lote."),
    ({"lotes": "x"}, "lotes", "Los lotes tienen que ir en una lista."),
])
def test_lista_de_lotes_invalida(cliente, est, lotes, cambio, campo, mensaje):  # noqa: F811
    r = cliente.post("/api/labores/varias", json={**cuerpo(lotes), **cambio}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


def test_lote_repetido_o_sin_ha(cliente, est, lotes, admin):  # noqa: F811
    antes = guardadas(admin, est)
    r = cliente.post("/api/labores/varias", json=cuerpo([lotes[0], lotes[0]], ha=("10", "10")), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "lotes.1.lote_id", "Hay un lote repetido.")
    r = cliente.post("/api/labores/varias", json=cuerpo(lotes[:2], ha=("10", "")), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "lotes.1.ha", "Faltan las ha.")
    assert guardadas(admin, est) == antes
