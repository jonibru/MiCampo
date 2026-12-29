"""API del panel: compras de insumos (RF-04, RF-05, RN-01, RN-04, RN-09, RN-16, RB-18, RB-19, RB-28, RB-29, RNF-16).
Contrato: docs/api-panel.md. Mismas operaciones que el bot: los números tienen que coincidir (HU-07)."""
import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import codigo_libre, crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool, transaccion
from micampo.fechas import ZONA
from micampo.operaciones import compras as op
from micampo.operaciones import productos as prod
from micampo.panel.auth import VerificadorTokens

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture(scope="module")
def cliente(pool):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 4, 10, 0, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Glifosato 48% a US$ 4 de referencia, sin stock."""
    dolar_actual(1000)
    d = crear_establecimiento(admin, "Panel compras")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    with transaccion(pool, d["dueno"], d["est"], "panel") as conn:
        d["glifo"] = str(prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48"))
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def compra(est, **kw):
    return {"fecha": "2026-12-03", "moneda": "USD",
            "items": [{"producto_id": est["glifo"], "cantidad": "200", "precio_unitario": "4.5"}], **kw}


def stock_y_promedio(admin, producto):
    return admin.execute("select coalesce(s.stock, 0), p.precio_promedio_usd from producto p "
                         "left join stock_producto s on s.producto_id = p.id where p.id = %s", (producto,)).fetchone()


def test_compra_con_precio_en_dolares(cliente, admin, est):
    """Como en el bot: 200 l a US$ 4,5 son US$ 900; suma stock y el precio de referencia pasa a ser el de la compra."""
    rev = ok(cliente.post("/api/compras/revisar", json=compra(est), headers=est["h_dueno"]))
    assert (rev["fecha"], rev["moneda"], rev["total_usd"], rev["monto_ars"], rev["avisos"]) == (
        "2026-12-03", "USD", "900.00", None, [])
    [i] = rev["items"]
    assert i["producto"] == {"id": est["glifo"], "nombre": "Glifosato 48%", "unidad": "l"}
    assert (i["cantidad"], i["precio_unitario"], i["precio_unitario_usd"], i["stock"], i["precio_promedio_usd"],
            i["referencia_anterior_usd"], i["alta"]) == ("200.000", "4.5000", "4.5000", "200.000", "4.5000",
                                                          "4.0000", None)
    assert stock_y_promedio(admin, est["glifo"])[0] == 0           # revisar no guarda nada

    c = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    assert (c["total_usd"], c["origen"], c["puede_anular"], c["creado_por"]["id"]) == (
        "900.00", "panel", True, str(est["dueno"]))
    assert stock_y_promedio(admin, est["glifo"]) == (200, 4.5)
    lista = ok(cliente.get("/api/compras", params={"desde": "2026-12-01"}, headers=est["h_dueno"]))
    assert [x["id"] for x in lista["compras"]] == [c["id"]] and lista["total_usd"] == "900.00"


def test_compra_en_pesos_usa_el_tipo_de_cambio_actual(cliente, est, dolar_actual):
    """RN-01, RN-16: 50 l a $ 5.000 con el dólar a 1.000 son US$ 250; se guarda el monto original."""
    dolar_actual(1000)
    cuerpo = compra(est, moneda="ARS", items=[{"producto_id": est["glifo"], "cantidad": "50",
                                               "precio_unitario": "5000"}])
    c = ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)
    assert (c["moneda"], c["tipo_cambio"], c["monto_ars"], c["total_usd"]) == ("ARS", "1000.0000", "250000.00",
                                                                                "250.00")
    assert c["items"][0]["precio_unitario_usd"] == "5.0000"


def test_rn01_una_factura_en_pesos_cargada_en_dolares_trae_su_original(cliente, est, pool):
    """La carga el bot; el panel la muestra en la lista y en el historial, también anulada. Sin costos no se ve (RB-18)."""
    hoy = date(2026, 12, 4)
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        c = str(op.cargar_compra(conn, op.preparar_compra(
            hoy=hoy, fecha=hoy, moneda="USD", items=[op.preparar_item(0, uuid.UUID(est["glifo"]), None, 200, "5")],
            original=op.MontoOriginal(Decimal("1624000"), Decimal("1624")))))
    original = {"monto_ars": "1624000.00", "tipo_cambio": "1624.0000", "fuente": "factura"}
    comun = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    assert comun["original"] is None

    def ver(quien, **filtros):
        lista = ok(cliente.get("/api/compras", headers=est[quien]))["compras"]
        cargas = ok(cliente.get("/api/historial", params={"tipo": "compra", **filtros}, headers=est[quien]))["cargas"]
        return [x for x in [*lista, *(h["compra"] for h in cargas)] if x["id"] == c]

    vistas = ver("h_dueno")
    assert len(vistas) == 2
    for x in vistas:
        assert (x["original"], x["moneda"], x["tipo_cambio"], x["monto_ars"], x["total_usd"]) == (
            original, "USD", None, None, "1000.00")
    sin_costos = ver("h_encargado")
    assert len(sin_costos) == 2 and all("original" not in x and "1624" not in str(x) for x in sin_costos)
    ok(cliente.post(f"/api/compras/{c}/anular", json={}, headers=est["h_dueno"]), 204)
    [anulada] = ver("h_dueno", anuladas="solo")
    assert anulada["original"] == original


def test_sin_moneda_son_dolares_y_sin_precio_se_valua_al_de_referencia(cliente, est):
    cuerpo = {"fecha": "2026-12-04", "items": [{"producto_id": est["glifo"], "cantidad": "10"}]}
    c = ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)
    assert (c["moneda"], c["total_usd"], c["items"][0]["precio_de_referencia"],
            c["items"][0]["precio_promedio_usd"]) == ("USD", "40.00", True, "4.0000")


def test_varios_productos_y_proveedor(cliente, admin, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        urea = str(prod.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="0.5"))
    cuerpo = compra(est, proveedor="  Agro Sur ", items=[
        {"producto_id": est["glifo"], "cantidad": "20"}, {"producto_id": urea, "cantidad": "2000"}])
    c = ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)
    assert c["proveedor"] == "Agro Sur" and c["total_usd"] == "1080.00"
    assert [i["producto"]["nombre"] for i in c["items"]] == ["Glifosato 48%", "Urea"]


def test_rb19_producto_del_catalogo_se_agrega_con_la_compra(cliente, admin, est):
    nombre = f"Zqcompra{uuid.uuid4().hex[:6]}"
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                        "values (%s, %s, 'herbicida', 'l', 5) returning id",
                        (codigo_libre(admin, "herbicida"), nombre)).fetchone()[0]
    cuerpo = compra(est, items=[{"catalogo_id": str(cat), "cantidad": "10"}])
    rev = ok(cliente.post("/api/compras/revisar", json=cuerpo, headers=est["h_dueno"]))
    assert rev["items"][0]["alta"] == "catalogo"
    assert admin.execute("select count(*) from producto where catalogo_id = %s", (cat,)).fetchone()[0] == 0
    c = ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)
    assert c["items"][0]["producto"]["nombre"] == nombre and c["total_usd"] == "50.00"
    assert admin.execute("select count(*) from producto where catalogo_id = %s", (cat,)).fetchone()[0] == 1


def test_rb28_producto_nuevo_dentro_de_la_compra(cliente, admin, est):
    """Se crea sin precio en la misma transacción; revisar no lo deja creado; con precio dicho, toma el de la compra."""
    nombre = f"Zqinsecto{uuid.uuid4().hex[:6]}"
    nuevo = {"nombre": nombre, "categoria": "insecticida", "unidad": "l"}
    cuerpo = compra(est, items=[{"nuevo": nuevo, "cantidad": "5", "precio_unitario": "12"}])
    rev = ok(cliente.post("/api/compras/revisar", json=cuerpo, headers=est["h_dueno"]))
    assert rev["items"][0]["alta"] == "nuevo" and rev["total_usd"] == "60.00"
    assert admin.execute("select count(*) from producto where nombre = %s", (nombre,)).fetchone()[0] == 0
    c = ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)
    assert (c["items"][0]["producto"]["nombre"], c["items"][0]["precio_promedio_usd"], c["total_usd"]) == (
        nombre, "12.0000", "60.00")
    sin_precio = compra(est, items=[{"nuevo": {**nuevo, "nombre": nombre + "b"}, "cantidad": "3"}])
    c2 = ok(cliente.post("/api/compras", json=sin_precio, headers=con_clave(est["h_dueno"])), 201)
    assert admin.execute("select precio_promedio_usd from producto where id = %s",
                         (c2["items"][0]["producto"]["id"],)).fetchone()[0] is None      # pendiente para el dueño


def test_producto_nuevo_con_datos_incompletos_no_deja_nada_creado(cliente, admin, est):
    nombre = f"Zqmal{uuid.uuid4().hex[:6]}"
    cuerpo = compra(est, items=[{"producto_id": est["glifo"], "cantidad": "1"},
                                {"nuevo": {"nombre": nombre, "categoria": "semilla", "unidad": "bolsa"},
                                 "cantidad": "2"}])
    r = cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "items.1.nuevo.cultivo_id",
                                                                       "Falta el cultivo de la semilla.")
    assert admin.execute("select count(*) from producto where nombre = %s", (nombre,)).fetchone()[0] == 0
    assert ok(cliente.get("/api/compras", params={"desde": "2026-12-01"}, headers=est["h_dueno"]))["compras"] == []


def test_rb29_aviso_de_un_precio_cinco_veces_fuera_del_promedio(cliente, est):
    cuerpo = compra(est, items=[{"producto_id": est["glifo"], "cantidad": "10", "precio_unitario": "40"}])
    rev = ok(cliente.post("/api/compras/revisar", json=cuerpo, headers=est["h_dueno"]))
    assert rev["avisos"] == [{"producto": "Glifosato 48%",
                              "texto": "Glifosato 48%: ¿US$ 40,00 por litro? El promedio es US$ 4,00."}]
    # El aviso no frena la carga.
    ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    ({"items": []}, "items", "Falta al menos un producto."),
    ({"items": None}, "items", "Falta al menos un producto."),
    ({"items": "glifosato"}, "items", "Los productos tienen que ir en una lista."),
    ({"fecha": None}, "fecha", "Falta la fecha."),
    ({"fecha": "2026-12-05"}, "fecha", "La fecha de la compra no puede ser futura."),
    ({"fecha": "ayer"}, "fecha", "La fecha tiene que ser AAAA-MM-DD."),
    ({"moneda": "EUR"}, "moneda", "Elegí la moneda del precio."),
    ({"tipo_cambio": "1000"}, "tipo_cambio", "El tipo de cambio no se carga: se usa el actual."),
    ({"proveedor": 5}, "proveedor", None),
])
def test_mensajes_del_contrato(cliente, est, cuerpo, campo, mensaje):
    r = cliente.post("/api/compras/revisar", json={**compra(est), **cuerpo}, headers=est["h_dueno"])
    assert r.status_code == 422 and r.json()["campo"] == campo
    if mensaje:
        assert r.json()["mensaje"] == mensaje


@pytest.mark.parametrize("item, campo, mensaje", [
    ({"cantidad": "5"}, "items.0.producto", "Falta el producto."),
    ({"producto_id": "x", "cantidad": "5"}, "items.0.producto_id", "El producto no existe."),
    ({"producto_id": "GLIFO", "cantidad": None}, "items.0.cantidad", "Falta la cantidad."),
    ({"producto_id": "GLIFO", "cantidad": "0"}, "items.0.cantidad", "La cantidad tiene que ser más que cero."),
    ({"producto_id": "GLIFO", "cantidad": 5}, "items.0.cantidad", None),
    ({"producto_id": "GLIFO", "cantidad": "5", "precio_unitario": "-1"}, "items.0.precio_unitario", None),
    ({"producto_id": "GLIFO", "catalogo_id": str(uuid.uuid4()), "cantidad": "5"}, "items.0.producto", None),
    ({"producto_id": "GLIFO", "nuevo": {"nombre": "x"}, "cantidad": "5"}, "items.0.producto", None),
    ({"producto_id": str(uuid.uuid4()), "cantidad": "5"}, "items.0", "El producto no existe."),
    ("texto", "items.0", None),
])
def test_mensajes_de_los_productos(cliente, est, item, campo, mensaje):
    if isinstance(item, dict) and item.get("producto_id") == "GLIFO":
        item = {**item, "producto_id": est["glifo"]}
    r = cliente.post("/api/compras/revisar", json=compra(est, items=[item]), headers=est["h_dueno"])
    assert r.status_code == 422, r.text
    assert r.json()["campo"].startswith(campo)
    if mensaje:
        assert r.json()["mensaje"] == mensaje


def test_una_compra_lleva_hasta_50_productos(cliente, est):
    items = [{"producto_id": est["glifo"], "cantidad": "1"}] * 51
    r = cliente.post("/api/compras/revisar", json=compra(est, items=items), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "items",
                                                                       "Una compra lleva hasta 50 productos.")


def test_encargado_sin_costos_compra_y_ve_la_compra_sin_importes(cliente, admin, est):
    """RB-18: productos y cantidades, sí; precios, totales, moneda y avisos con importes, no."""
    admin.execute("update establecimiento set visibilidad_encargado = 'sin_costos' where id = %s", (est["est"],))
    h = est["h_encargado"]
    cuerpo = compra(est, items=[{"producto_id": est["glifo"], "cantidad": "10", "precio_unitario": "40"}])
    rev = ok(cliente.post("/api/compras/revisar", json=cuerpo, headers=h))
    c = ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(h)), 201)
    lista = ok(cliente.get("/api/compras", headers=h))
    prohibidas = {"moneda", "tipo_cambio", "monto_ars", "total_usd", "precio_unitario", "precio_unitario_usd",
                  "precio_promedio_usd", "referencia_anterior_usd", "precio_de_referencia"}
    for r in (rev, c, lista, *lista["compras"], *rev["items"], *c["items"], *lista["compras"][0]["items"]):
        assert not prohibidas & set(r), r
    assert rev["avisos"] == [{"producto": "Glifosato 48%",
                              "texto": "El precio de Glifosato 48% se aleja mucho de lo habitual."}]
    assert "US$" not in str(rev) and "US$" not in str(lista)
    assert c["items"][0]["cantidad"] == "10.000" and lista["compras"][0]["items"][0]["stock"] == "10.000"
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert ok(cliente.get("/api/compras", headers=h))["compras"][0]["total_usd"] == "400.00"


def test_el_precio_de_un_producto_nuevo_no_viene_en_el_cuerpo(cliente, admin, est):
    """RN-30, RB-28: el producto nuevo queda sin precio (pendiente para el dueño) aunque el cuerpo traiga uno."""
    nuevo = {"nombre": f"Zqnuevo{uuid.uuid4().hex[:6]}", "categoria": "fungicida", "unidad": "l", "precio_usd": "9"}
    c = ok(cliente.post("/api/compras", json=compra(est, items=[{"nuevo": nuevo, "cantidad": "1"}]),
                        headers=con_clave(est["h_dueno"])), 201)
    assert admin.execute("select precio_promedio_usd from producto where id = %s",
                         (c["items"][0]["producto"]["id"],)).fetchone()[0] is None


def test_anular_revierte_el_stock_y_el_encargado_solo_lo_suyo(cliente, admin, est):
    del_dueno = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    suya = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_encargado"])), 201)
    assert stock_y_promedio(admin, est["glifo"])[0] == 400
    r = cliente.post(f"/api/compras/{del_dueno['id']}/anular", json={}, headers=con_clave(est["h_encargado"]))
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo podés anular las compras que cargaste vos.")
    ok(cliente.post(f"/api/compras/{suya['id']}/anular", json={"motivo": "repetida"},
                    headers=con_clave(est["h_encargado"])), 204)
    assert stock_y_promedio(admin, est["glifo"])[0] == 200
    ok(cliente.post(f"/api/compras/{del_dueno['id']}/anular", json=None, headers=con_clave(est["h_dueno"])), 204)
    assert stock_y_promedio(admin, est["glifo"]) == (0, 4)         # el de referencia vuelve al anterior (RN-04)
    assert ok(cliente.get("/api/compras", headers=est["h_dueno"]))["compras"] == []
    assert admin.execute("select motivo_anulacion, anulada_por from compra where id = %s",
                         (suya["id"],)).fetchone() == ("repetida", est["encargado"])
    r = cliente.post(f"/api/compras/{suya['id']}/anular", json={}, headers=con_clave(est["h_dueno"]))
    assert r.status_code == 404


def test_puede_anular_depende_de_quien_la_pide(cliente, est):
    ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    suya = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_encargado"])), 201)
    puede = {x["id"]: x["puede_anular"] for x in ok(cliente.get("/api/compras", headers=est["h_encargado"]))["compras"]}
    assert sorted(puede.values()) == [False, True] and puede[suya["id"]] is True


def test_el_motivo_tiene_que_ser_un_texto(cliente, est):
    c = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    r = cliente.post(f"/api/compras/{c['id']}/anular", json={"motivo": 5}, headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"]) == (422, "motivo")


def test_el_listado_filtra_por_fechas_y_va_de_la_mas_nueva(cliente, est):
    a = ok(cliente.post("/api/compras", json=compra(est, fecha="2026-11-10"), headers=con_clave(est["h_dueno"])), 201)
    b = ok(cliente.post("/api/compras", json=compra(est, fecha="2026-12-02"), headers=con_clave(est["h_dueno"])), 201)
    todas = ok(cliente.get("/api/compras", params={"desde": "2026-11-01", "hasta": "2026-12-04"},
                           headers=est["h_dueno"]))
    assert [x["id"] for x in todas["compras"]] == [b["id"], a["id"]] and todas["total_usd"] == "1800.00"
    por_defecto = ok(cliente.get("/api/compras", headers=est["h_dueno"]))                # últimos 30 días
    assert (por_defecto["desde"], por_defecto["hasta"]) == ("2026-11-04", "2026-12-04")
    assert [x["id"] for x in por_defecto["compras"]] == [b["id"], a["id"]]
    r = cliente.get("/api/compras", params={"desde": "2026-12-04", "hasta": "2026-12-01"}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "desde")


def test_reintento_con_la_misma_clave_no_duplica(cliente, admin, est):
    h = con_clave(est["h_dueno"])
    a = ok(cliente.post("/api/compras", json=compra(est), headers=h), 201)
    b = ok(cliente.post("/api/compras", json=compra(est), headers=h), 201)
    assert a == b and len(ok(cliente.get("/api/compras", headers=est["h_dueno"]))["compras"]) == 1
    assert stock_y_promedio(admin, est["glifo"])[0] == 200


def test_el_reintento_de_quien_ya_no_ve_costos_sale_sin_importes(cliente, admin, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    h = con_clave(est["h_encargado"])
    con_importes = ok(cliente.post("/api/compras", json=compra(est), headers=h), 201)
    assert con_importes["total_usd"] == "900.00"
    admin.execute("update establecimiento set visibilidad_encargado = 'sin_costos' where id = %s", (est["est"],))
    reintento = ok(cliente.post("/api/compras", json=compra(est), headers=h), 201)
    assert "total_usd" not in reintento and "precio_unitario" not in reintento["items"][0]


def test_una_compra_cargada_por_el_panel_y_otra_por_el_bot_suman_igual(cliente, admin, est):
    """HU-07: la misma operación; la compra del panel queda como las del bot (stock y promedio de la base)."""
    ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    assert stock_y_promedio(admin, est["glifo"]) == (200, 4.5)
    assert admin.execute("select count(*), sum(total_usd) from compra where establecimiento_id = %s "
                         "and origen = 'panel' and mensaje_id is null", (est["est"],)).fetchone() == (1, 900)


def test_sin_sesion(cliente, est):
    assert cliente.get("/api/compras").status_code == 401
    assert cliente.post("/api/compras", json=compra(est)).status_code == 401
    assert cliente.post("/api/compras/revisar", json=compra(est)).status_code == 401
    assert cliente.post(f"/api/compras/{uuid.uuid4()}/anular", json={}).status_code == 401


def test_otro_establecimiento_no_ve_ni_anula_ni_usa_sus_productos(cliente, admin, est):
    c = ok(cliente.post("/api/compras", json=compra(est), headers=con_clave(est["h_dueno"])), 201)
    otro = crear_establecimiento(admin, "Otro panel compras")
    h = con_cuenta(admin, otro["dueno"])
    assert ok(cliente.get("/api/compras", headers=h))["compras"] == []
    assert cliente.post(f"/api/compras/{c['id']}/anular", json={}, headers=con_clave(h)).status_code == 404
    r = cliente.post("/api/compras", json=compra(est), headers=con_clave(h))          # el producto es del otro
    assert (r.status_code, r.json()["campo"]) == (422, "items.0")
    assert stock_y_promedio(admin, est["glifo"])[0] == 200
