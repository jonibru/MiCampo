"""API del panel: órdenes para el plaguero y el tanque y el caldo de cada equipo (mejoras de diciembre, punto B; RB-18,
RN-09, RNF-01, RNF-16). Contrato: docs/api-panel.md."""
import io
import uuid
from datetime import datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
from micampo.panel.auth import VerificadorTokens
from pypdf import PdfReader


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
def est(admin):
    d = crear_establecimiento(admin, "Viento Norte")
    d["h_dueno"], d["h_encargado"] = con_cuenta(admin, d["dueno"]), con_cuenta(admin, d["encargado"])
    admin.execute("update lote set nombre = 'Las 80', ha_limpias = 80 where id = %s", (d["lote"],))
    for clave, nombre in (("glifosato", "Glifosato 66%"), ("sulfentrazone", "Sulfentrazone"), ("aceite", "Aceite metilado")):
        d[clave] = str(admin.execute(
            "insert into producto (establecimiento_id, creado_por, nombre, categoria, unidad) values (%s, %s, %s, "
            "'herbicida', 'l') returning id", (d["est"], d["dueno"], nombre)).fetchone()[0])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def cuerpo(e, **kw):
    return {"lote_id": str(e["lote"]), "ha": "80", "equipo": "mosquito", "tanque": "3000", "caldo": "100",
            "insumos": [{"producto_id": e["glifosato"], "dosis_ha": "2.5"},
                        {"producto_id": e["sulfentrazone"], "dosis_ha": "1"},
                        {"producto_id": e["aceite"], "dosis_ha": "1"}], **kw}


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def guardar(cliente, e, quien="h_dueno", **kw):
    return ok(cliente.post("/api/ordenes", json=cuerpo(e, **kw), headers=con_clave(e[quien])), 201)


def test_se_guarda_se_lista_y_se_abre(cliente, est):
    o = guardar(cliente, est, "h_encargado")
    fila = lambda nombre, dosis, *n: {"nombre": nombre, "unidad": "l", "dosis_ha": dosis, "por_tachada": None, "envases": None,
                                      "partes": [n[0], n[1]], "llena": n[0], "ultima": n[1],
                                      "total": n[2]}
    assert o.pop("texto_whatsapp").startswith("*Orden de pulverización*\nCampo, Las 80: 80 ha\n2 tachadas de 30 ha")
    assert {k: v for k, v in o.items() if k not in ("id", "creado_en")} == {
        "numero": 1, "nombre": "Orden 001", "fecha": "2026-12-23",
        "lote": {"id": str(est["lote"]), "nombre": "Las 80", "campo": "Campo"}, "ha": "80",
        "equipo": {"codigo": "mosquito", "nombre": "Mosquito"}, "tanque": "3000", "caldo": "100",
        "estado": "pendiente", "labor": None,
        "insumos": [{"producto": {"id": est[c], "nombre": n, "unidad": "l"}, "dosis_ha": d, "por_tachada": None} for c, n, d in (
            ("glifosato", "Glifosato 66%", "2.5"), ("sulfentrazone", "Sulfentrazone", "1"), ("aceite", "Aceite metilado", "1"))],
        "tachadas": {"resumen": "2 tachadas de 30 ha y 1 de 20 ha", "dichas": False, "con_agua": True,
                     "grupos": [{"cantidad": 2, "ha": "30"}, {"cantidad": 1, "ha": "20"}], "llenas": 2, "ha_llena": "30", "ha_ultima": "20",
                     "filas": [fila("Glifosato 66%", "2.5", "75", "50", "200"), fila("Sulfentrazone", "1", "30", "20", "80"),
                               fila("Aceite metilado", "1", "30", "20", "80"), fila("Agua", "95.5", "2865", "1910", "7640")]},
        "origen": "panel", "creado_por": {"id": str(est["encargado"]), "nombre": "Encargado"}, "puede_anular": True}
    lista = ok(cliente.get("/api/ordenes", headers=est["h_dueno"]))["ordenes"]
    assert [x["id"] for x in lista] == [o["id"]]
    assert ok(cliente.get(f"/api/ordenes/{o['id']}", headers=est["h_dueno"])) == {**lista[0], "para_pagar": None}


def test_no_lleva_ningun_importe(cliente, est):
    assert "usd" not in str(guardar(cliente, est)).lower()


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"lote_id": None}, "lote_id", "Falta el lote."),
    ({"lote_id": str(uuid.uuid4())}, "lote_id", "El lote no existe."),
    ({"ha": "81"}, "ha", "El lote tiene 80 ha limpias."),
    ({"ha": 80}, "ha", 'Las ha tienen que ir como texto, por ejemplo "12.5".'),
    ({"equipo": "avion"}, "equipo", "Elegí con qué se aplica."),
    ({"tanque": None}, "tanque", "Falta el tanque."),
    ({"caldo": "3"}, "caldo", "Los productos suman 4,5 litros por ha y el caldo es de 3. Revisá las dosis o el caldo."),
    ({"tachadas": [{"cantidad": "2", "ha": "30"}]}, "tachadas", "Las tachadas suman 60 ha y la orden es de 80."),
    ({"tachadas": [{"cantidad": "2", "ha": "40"}]}, "tachadas",
     "En una tachada de 40 ha van 4.000 litros de caldo y el tanque es de 3.000."),
    ({"tachadas": [{"cantidad": 2, "ha": "40"}]}, "tachadas.0.cantidad",
     'La cantidad de tachadas tiene que ir como texto, por ejemplo "12.5".'),
    ({"tachadas": [{"cantidad": "1.5", "ha": "40"}]}, "tachadas.0.cantidad",
     "La cantidad de tachadas tiene que ser un número entero."),
    ({"tachadas": "2 de 40"}, "tachadas", "Las tachadas tienen que ir en una lista."),
    ({"insumos": [{"producto_id": str(uuid.uuid4()), "por_tachada": "0"}]}, "insumos.0.por_tachada",
     "Lo que va en cada tachada tiene que ser más que cero."),
    ({"insumos": []}, "insumos", "Agregá al menos un producto."),
    ({"insumos": "glifosato"}, "insumos", "Los productos tienen que ir en una lista."),
    ({"insumos": [{"producto_id": str(uuid.uuid4()), "dosis_ha": "1"}]}, "insumos.0.producto_id", "El producto no existe."),
    ({"insumos": [{"catalogo_id": str(uuid.uuid4()), "dosis_ha": "1"}]}, "insumos.0.catalogo_id",
     "El producto no está en el catálogo."),
])
def test_mensajes_del_contrato(cliente, est, cambio, campo, mensaje):
    r = cliente.post("/api/ordenes", json=cuerpo(est, **cambio), headers=con_clave(est["h_dueno"]))
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


def test_lo_que_va_por_tachada_en_vez_de_la_dosis(cliente, est):
    o = guardar(cliente, est, insumos=[{"producto_id": est["glifosato"], "dosis_ha": "2.5"},
                                       {"producto_id": est["aceite"], "dosis_ha": None, "por_tachada": "2"}])
    assert [(i["dosis_ha"], i["por_tachada"]) for i in o["insumos"]] == [("2.5", None), ("0.075", "2")]
    f = o["tachadas"]["filas"][1]
    assert (f["por_tachada"], f["partes"], f["total"]) == ("2", ["2", "2"], "6")


def test_con_las_tachadas_dichas_el_tanque_y_el_caldo_pueden_faltar(cliente, est):
    o = guardar(cliente, est, tanque=None, caldo=None, tachadas=[{"cantidad": "2", "ha": "30"}, {"cantidad": None, "ha": None}])
    t = o["tachadas"]
    assert (o["tanque"], o["caldo"], t["dichas"], t["con_agua"]) == (None, None, True, False)
    assert t["grupos"] == [{"cantidad": 2, "ha": "30"}, {"cantidad": 1, "ha": "20"}]
    assert [(f["nombre"], f["partes"]) for f in t["filas"]] == [
        ("Glifosato 66%", ["75", "50"]), ("Sulfentrazone", ["30", "20"]), ("Aceite metilado", ["30", "20"])]
    assert ok(cliente.get(f"/api/ordenes/{o['id']}", headers=est["h_dueno"]))["tachadas"] == t
    assert cliente.get(f"/api/ordenes/{o['id']}/pdf", headers=est["h_dueno"]).status_code == 200


def test_un_reintento_con_la_misma_clave_no_la_duplica(cliente, est):
    h = con_clave(est["h_dueno"])
    primera, segunda = (ok(cliente.post("/api/ordenes", json=cuerpo(est), headers=h), 201) for _ in range(2))
    assert primera == segunda
    assert len(ok(cliente.get("/api/ordenes", headers=est["h_dueno"]))["ordenes"]) == 1


def test_el_pdf_se_baja_con_su_nombre(cliente, est):
    o = guardar(cliente, est)
    r = cliente.get(f"/api/ordenes/{o['id']}/pdf", headers=est["h_encargado"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == 'attachment; filename="Orden 001.pdf"'
    assert r.headers["cache-control"] == "no-store"
    texto = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert "Orden 001" in texto and "Viento Norte" in texto and "2.865 l" in texto
    assert cliente.get(f"/api/ordenes/{o['id']}/pdf").status_code == 401


# Hecha ------------------------------------------------------------------------------------------------------------------

def hecha(cliente, e, orden_id, quien="h_dueno", paso="", **kw):
    h = con_clave(e[quien]) if not paso else e[quien]
    return cliente.post(f"/api/ordenes/{orden_id}/hecha{paso}", json=kw, headers=h)


def test_revisar_y_marcar_como_hecha(cliente, est):
    o = guardar(cliente, est)
    r = ok(hecha(cliente, est, o["id"], paso="/revisar"))
    assert "Ojo: el stock de Aceite metilado queda en -80 l." in r["avisos"]
    assert ok(cliente.get(f"/api/ordenes/{o['id']}", headers=est["h_dueno"]))["estado"] == "pendiente"
    corregido = {"fecha": "2026-12-22", "ha": "75", "insumos": [{"producto_id": est["aceite"], "dosis_ha": "0.8"}]}
    h = ok(hecha(cliente, est, o["id"], **corregido), 201)
    assert (h["estado"], h["puede_anular"], h["labor"]["fecha"]) == ("hecha", False, "2026-12-22")
    labores = ok(cliente.get("/api/labores?desde=2026-12-01&hasta=2026-12-23", headers=est["h_dueno"]))["labores"]
    assert [(l["id"], l["ha"], [i["cantidad_producto"] for i in l["insumos"]]) for l in labores] == [
        (h["labor"]["id"], "75.00", ["187.500", "75.000", "60.000"])]


def test_marcarla_sin_decir_nada_mas_carga_lo_de_la_orden_y_devuelve_los_avisos(cliente, est):
    """El botón del panel: un toque, con la fecha de hoy, y los avisos de lo que quedó en negativo (RN-32)."""
    o = guardar(cliente, est)
    avisos = ok(hecha(cliente, est, o["id"], paso="/revisar"))["avisos"]
    clave = con_clave(est["h_dueno"])
    h = ok(cliente.post(f"/api/ordenes/{o['id']}/hecha", json={}, headers=clave), 201)
    assert (h["estado"], h["labor"]["fecha"], h["avisos"]) == ("hecha", "2026-12-23", avisos)
    assert "Ojo: el stock de Aceite metilado queda en -80 l." in avisos
    # Reintentar con la misma clave devuelve lo mismo y no carga otra (RNF-01).
    assert ok(cliente.post(f"/api/ordenes/{o['id']}/hecha", json={}, headers=clave), 201) == h
    assert "avisos" not in ok(cliente.get(f"/api/ordenes/{o['id']}", headers=est["h_dueno"]))


def test_el_dron_acepta_lo_que_costo(cliente, est):
    o = guardar(cliente, est, equipo="dron", tanque="40", caldo="10")
    assert o["equipo"] == {"codigo": "dron", "nombre": "Dron contratado"}
    h = ok(hecha(cliente, est, o["id"], costo_real={"importe": "9", "por": "ha", "moneda": "USD"}), 201)
    labor = ok(cliente.get("/api/labores", headers=est["h_dueno"]))["labores"][0]
    assert labor["id"] == h["labor"]["id"] and labor["contratado"] and labor["costos"]["costo_servicio_usd"] == "720.00"


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"fecha": "2026-12-24"}, "fecha", "La fecha de la labor no puede ser futura."),
    ({"ha": "81"}, "ha", "El lote tiene 80 ha limpias en este ciclo y la labor dice 81 ha."),
    ({"insumos": [{"producto_id": "x", "dosis_ha": "1"}]}, "insumos.0.producto_id", "El producto no existe."),
])
def test_lo_que_no_vale_al_marcarla(cliente, est, cambio, campo, mensaje):
    o = guardar(cliente, est)
    r = hecha(cliente, est, o["id"], **cambio)
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


def test_una_dosis_de_un_producto_que_no_es_de_la_orden_se_rechaza(cliente, est):
    o = guardar(cliente, est, insumos=[{"producto_id": est["aceite"], "dosis_ha": "1"}])
    r = hecha(cliente, est, o["id"], insumos=[{"producto_id": est["glifosato"], "dosis_ha": "1"}])
    assert (r.status_code, r.json()["mensaje"]) == (422, "Ese producto no está en la orden.")


def test_marcarla_dos_veces_y_anular(cliente, est):
    o = guardar(cliente, est)
    ok(hecha(cliente, est, o["id"]), 201)
    r = hecha(cliente, est, o["id"])
    assert (r.status_code, r.json()["codigo"]) == (422, "orden_hecha")
    r = cliente.post(f"/api/ordenes/{o['id']}/anular", json={}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"]) == (422, "La orden ya está hecha: anulá primero la labor.")
    labor = ok(cliente.get(f"/api/ordenes/{o['id']}", headers=est["h_dueno"]))["labor"]["id"]
    ok(cliente.post(f"/api/labores/{labor}/anular", json={}, headers=est["h_dueno"]), 204)
    ok(cliente.post(f"/api/ordenes/{o['id']}/anular", json={"motivo": "error"}, headers=est["h_dueno"]), 204)
    assert ok(cliente.get("/api/ordenes", headers=est["h_dueno"]))["ordenes"] == []


def test_un_establecimiento_no_llega_a_las_de_otro(cliente, admin, est):
    otro = crear_establecimiento(admin, "Panel órdenes vecino")
    h = con_cuenta(admin, otro["dueno"])
    o = guardar(cliente, est)
    for r in (cliente.get(f"/api/ordenes/{o['id']}", headers=h), cliente.get(f"/api/ordenes/{o['id']}/pdf", headers=h),
              cliente.post(f"/api/ordenes/{o['id']}/hecha", json={}, headers=con_clave(h)),
              cliente.post(f"/api/ordenes/{o['id']}/anular", json={}, headers=h), cliente.get("/api/ordenes/x", headers=h)):
        assert r.status_code == 404
    assert ok(cliente.get("/api/ordenes", headers=h)) == {"ordenes": []}


# Tanque y caldo en Valores de referencia ----------------------------------------------------------------------------------

def test_el_tanque_y_el_caldo_van_con_los_valores_de_referencia(cliente, est):
    ruta = "/api/valores-referencia"
    vacio = [{"equipo": "mosquito", "nombre": "Mosquito", "tanque": None, "caldo": None},
             {"equipo": "dron", "nombre": "Dron contratado", "tanque": None, "caldo": None}]
    assert ok(cliente.get(ruta, headers=est["h_encargado"]))["equipos"] == vacio
    v = ok(cliente.post(ruta, json={"equipos": [{"equipo": "mosquito", "tanque": "3000", "caldo": "100"}]}, headers=est["h_dueno"]))
    assert v["equipos"][0] == {"equipo": "mosquito", "nombre": "Mosquito", "tanque": "3000", "caldo": "100"}
    v = ok(cliente.post(ruta, json={"valores": [{"concepto": "pulverizacion", "tipo_labor": "pulverizacion_dron", "valor": "9"}],
                                    "equipos": [{"equipo": "dron", "tanque": "40", "caldo": "10"}]}, headers=est["h_dueno"]))
    assert v["equipos"][1]["tanque"] == "40"
    assert next(s["valor"] for s in v["servicios"] if s["tipo_labor"]["codigo"] == "pulverizacion_dron") == "9.0000"


@pytest.mark.parametrize("quien, enviado, estado, campo, mensaje", [
    ("h_encargado", {"equipos": [{"equipo": "mosquito", "tanque": "1", "caldo": "1"}]}, 403, None,
     "Solo el dueño puede cambiar el tanque y el caldo."),
    ("h_dueno", {"equipos": [{"equipo": "mosquito", "tanque": "", "caldo": "100"}]}, 422, "equipos.0.tanque", "Falta el tanque."),
    ("h_dueno", {"equipos": [{"equipo": "mosquito", "tanque": "3000", "caldo": "0"}]}, 422, "equipos.0.caldo",
     "El caldo tiene que ser más que cero."),
    ("h_dueno", {"equipos": [{"equipo": "avion", "tanque": "3000", "caldo": "1"}]}, 422, "equipos.0.equipo", "Ese equipo no existe."),
    ("h_dueno", {"equipos": {}}, 422, "equipos", "Los equipos tienen que ir en una lista."),
    ("h_dueno", {"valores": [], "equipos": []}, 422, "valores", "No hay ningún valor para guardar."),
])
def test_tanque_y_caldo_que_no_se_guardan(cliente, est, quien, enviado, estado, campo, mensaje):
    r = cliente.post("/api/valores-referencia", json=enviado, headers=est[quien])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (estado, campo, mensaje)


def test_si_un_equipo_no_vale_no_se_guarda_ningun_valor(cliente, est):
    r = cliente.post("/api/valores-referencia", headers=est["h_dueno"], json={
        "valores": [{"concepto": "pulverizacion", "tipo_labor": "pulverizacion_dron", "valor": "9"}],
        "equipos": [{"equipo": "dron", "tanque": "0", "caldo": "10"}]})
    assert r.status_code == 422
    v = ok(cliente.get("/api/valores-referencia", headers=est["h_dueno"]))
    assert all(s["valor"] is None for s in v["servicios"])
