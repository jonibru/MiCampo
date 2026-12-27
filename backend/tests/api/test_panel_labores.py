"""API del panel: configuración, campos y lotes, valores de referencia, productos y labores (docs/api-panel.md).

RF-01, RF-03, RF-08 a RF-10, RF-34, RF-37; RN-07, RN-11, RN-30, RN-34; RB-18; RNF-01, RNF-16.
"""
import uuid
from datetime import datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento, labor_vieja_con_temporales
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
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
def est(admin):
    d = crear_establecimiento(admin, "Panel labores")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def labor(est, **kw):
    return {"lote_id": str(est["lote"]), "fecha": "2026-12-02", "tipo": "pulverizacion_mosquito", "ha": "50",
            "insumos": [], **kw}


def crear_producto(cliente, est, nombre="Glifosato", precio="4"):
    return ok(cliente.post("/api/productos", json={"nombre": nombre, "categoria": "herbicida", "unidad": "l",
                                                   "precio_usd": precio}, headers=est["h_dueno"]), 201)


# Configuración y valores de referencia ----------------------------------------------------------------------------

def test_configuracion_y_equipos(cliente, est):
    conf = ok(cliente.get("/api/configuracion", headers=est["h_encargado"]))
    assert conf["equipos_pulverizacion"] == ["mosquito"]
    assert conf["tipos_labor"][0]["codigo"] == "siembra" and conf["cultivos"][0]["nombre"] == "Soja"
    r = cliente.put("/api/configuracion/equipos", json={"equipos": ["dron"]}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")
    assert ok(cliente.put("/api/configuracion/equipos", json={"equipos": ["dron"]},
                          headers=est["h_dueno"]))["equipos_pulverizacion"] == ["dron"]


def test_valores_de_referencia(cliente, est):
    r = cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "5"}]}, headers=est["h_encargado"])
    assert r.status_code == 403 and r.json()["mensaje"] == "Solo el dueño puede cambiar los valores de referencia."
    r = cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": 5}]}, headers=est["h_dueno"])
    assert r.status_code == 422 and r.json()["campo"] == "valores.0.valor"
    assert cliente.post("/api/valores-referencia", json={"valores": []},
                        headers=est["h_dueno"]).json()["mensaje"] == "No hay ningún valor para guardar."
    v = ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "servicio_labor", "tipo_labor": "siembra", "valor": "48"},
        {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "12", "moneda": "USD"}]},
        headers=est["h_dueno"]))
    servicios = {s["tipo_labor"]["codigo"]: s for s in v["servicios"]}
    assert servicios["siembra"] == {"tipo_labor": {"codigo": "siembra", "nombre": "Siembra"}, "valor": "48.0000",
                                    "vigente_desde": "2026-12-04"} or servicios["siembra"]["valor"] == "48.0000"
    assert servicios["carpida"]["tipo_labor"] == {"codigo": "carpida", "nombre": "Carpida manual"}
    assert servicios["carpida"]["valor"] == "12.0000" and "otra" not in servicios
    assert set(v) == {"servicios", "equipos"}                          # sin pago_dia_temporal (17/12/2026)
    assert ok(cliente.get("/api/valores-referencia", headers=est["h_encargado"])) == v   # RB-18: los ve


def test_tipos_de_labor_con_su_costeo(cliente, est):
    """Decisión del 17/12/2026: la carpida va por ha; "otra", con el costo dicho."""
    tipos = {t["codigo"]: t["costeo"] for t in ok(cliente.get("/api/configuracion", headers=est["h_dueno"]))[
        "tipos_labor"]}
    assert tipos["carpida"] == "por_ha" and tipos["otra"] == "costo_dicho"
    assert set(tipos.values()) == {"por_ha", "costo_dicho"}


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    ({"concepto": "pago_dia_temporal", "valor": "30000"}, "valores.0.concepto",
     "El pago por día de los temporales ya no se carga: la carpida manual va con su precio por ha."),
    ({"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "30000", "moneda": "ARS"}, "valores.0.moneda",
     "Este valor va en US$."),
    ({"concepto": "servicio_labor", "tipo_labor": "otra", "valor": "3"}, "valores.0.tipo_labor",
     "Ese tipo de labor no tiene precio por ha."),
])
def test_valores_que_ya_no_van(cliente, est, cuerpo, campo, mensaje):
    r = cliente.post("/api/valores-referencia", json={"valores": [cuerpo]}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


# Campos y lotes -------------------------------------------------------------------------------------------------

def test_campos_y_lotes(cliente, est):
    campo = ok(cliente.post("/api/campos", json={"nombre": "La Loma"}, headers=est["h_dueno"]), 201)
    assert campo["lotes"] == []
    r = cliente.post("/api/lotes", json={"campo_id": campo["id"], "nombre": "Lote 4", "ha_limpias": 120},
                     headers=est["h_dueno"])
    assert r.json()["mensaje"] == 'Las ha tienen que ir como texto, por ejemplo "12.5".'
    r = cliente.post("/api/lotes", json={"campo_id": str(uuid.uuid4()), "nombre": "X", "ha_limpias": "1"},
                     headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, "campo_id", "El campo no existe.")
    lote = ok(cliente.post("/api/lotes", json={"campo_id": campo["id"], "nombre": "Lote 4", "ha_limpias": "120",
                                               "ha_monte": "30"}, headers=est["h_dueno"]), 201)
    assert (lote["ha_totales"], lote["ciclo"]) == ("150.00", None)
    lote = ok(cliente.patch(f"/api/lotes/{lote['id']}", json={"ha_monte": "10"}, headers=est["h_dueno"]))
    assert (lote["nombre"], lote["ha_limpias"], lote["ha_monte"]) == ("Lote 4", "120.00", "10.00")
    r = cliente.patch(f"/api/lotes/{lote['id']}", json={"nombre": "Y"}, headers=est["h_encargado"])
    assert r.status_code == 403
    nombres = [c["nombre"] for c in ok(cliente.get("/api/campos", headers=est["h_encargado"]))["campos"]]
    assert nombres == ["Campo", "La Loma"]
    assert cliente.delete(f"/api/campos/{campo['id']}", headers=est["h_dueno"]).json()["codigo"] == "en_uso"
    ok(cliente.delete(f"/api/lotes/{lote['id']}", headers=est["h_dueno"]), 204)
    ok(cliente.delete(f"/api/campos/{campo['id']}", headers=est["h_dueno"]), 204)
    assert cliente.delete(f"/api/campos/{campo['id']}", headers=est["h_dueno"]).status_code == 404


def test_cerrar_lote(cliente, est):
    ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=est["h_encargado"]), 201)
    r = cliente.post(f"/api/lotes/{est['lote']}/cerrar", json={"fecha": "2026-12-05"}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["campo"]) == (422, "fecha")
    lote = ok(cliente.post(f"/api/lotes/{est['lote']}/cerrar", json={"fecha": "2026-12-03"},
                           headers=est["h_encargado"]))
    assert lote["ciclo"] is None
    assert cliente.post(f"/api/lotes/{uuid.uuid4()}/cerrar", json={"fecha": "2026-12-03"},
                        headers=est["h_dueno"]).status_code == 404


# Productos --------------------------------------------------------------------------------------------------------

def test_productos(cliente, est):
    nuevo = crear_producto(cliente, est, "Glifo Panel", precio=None)
    assert (nuevo["origen"], nuevo["precio_pendiente"], nuevo["precio_usd"]) == ("propio", True, None)
    sin_costos = ok(cliente.get("/api/productos/buscar", params={"texto": "glifo panel"},
                                headers=est["h_encargado"]))["resultados"][0]
    assert "precio_usd" not in sin_costos and "precio_pendiente" not in sin_costos
    assert ok(cliente.get("/api/productos/buscar", params={"texto": "g"}, headers=est["h_dueno"])) == \
        {"resultados": []}
    r = cliente.post(f"/api/productos/{nuevo['producto_id']}/precio", json={"precio_usd": "5"},
                     headers=est["h_encargado"])
    assert r.status_code == 403
    ok(cliente.post(f"/api/productos/{nuevo['producto_id']}/precio", json={"precio_usd": "5"},
                    headers=est["h_dueno"]), 204)


# Labores ----------------------------------------------------------------------------------------------------------

def test_guardar_devuelve_el_stock_que_quedo_negativo_despues_de_revisar(cliente, est):
    """RN-32: otra carga se lleva el stock entre la revisión y el guardado. Sin importes (RB-18)."""
    prod = crear_producto(cliente, est)
    ok(cliente.post("/api/compras", json={"fecha": "2026-12-01", "items": [
        {"producto_id": prod["producto_id"], "cantidad": "150"}]}, headers=est["h_dueno"]), 201)
    cuerpo = labor(est, insumos=[{"producto_id": prod["producto_id"], "dosis_ha": "2", "unidad": "l"}])
    rev = ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=est["h_encargado"]))
    assert not any("stock" in a for a in rev["avisos"])
    ok(cliente.post("/api/labores", json=cuerpo, headers=est["h_dueno"]), 201)
    guardada = ok(cliente.post("/api/labores", json=cuerpo, headers=est["h_encargado"]), 201)
    assert "Ojo: el stock de Glifosato queda en -50 l." in guardada["avisos"]
    assert "costos" not in guardada and not any("US$" in a for a in guardada["avisos"])


def test_revisar_guardar_listar_y_anular(cliente, est):
    prod = crear_producto(cliente, est)
    cuerpo = labor(est, insumos=[{"producto_id": prod["producto_id"], "dosis_ha": "2", "unidad": "l"}])
    rev = ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=est["h_dueno"]))
    assert rev["ciclo"]["nuevo"] is True and rev["insumos"][0]["stock_despues"] == "-100.000"
    assert rev["costos"]["costo_insumos_usd"] == "400.00" and rev["costos"]["costo_incompleto"] is True
    assert "Ojo: el stock de Glifosato queda en -100 l." in rev["avisos"]
    assert ok(cliente.get("/api/labores", headers=est["h_dueno"]))["labores"] == []

    clave = {"Idempotency-Key": str(uuid.uuid4()), **est["h_dueno"]}
    guardada = ok(cliente.post("/api/labores", json=cuerpo, headers=clave), 201)
    assert guardada["avisos"] == rev["avisos"]
    assert ok(cliente.post("/api/labores", json=cuerpo, headers=clave), 201) == guardada     # RNF-01
    lista = ok(cliente.get("/api/labores", params={"lote_id": str(est["lote"])}, headers=est["h_dueno"]))
    assert [l["id"] for l in lista["labores"]] == [guardada["id"]]
    assert guardada["costos"]["costo_total_usd"] == "400.00" and guardada["puede_anular"]

    del_encargado = ok(cliente.get("/api/labores", headers=est["h_encargado"]))["labores"][0]
    assert "costos" not in del_encargado and "costo_usd" not in del_encargado["insumos"][0]      # RB-18
    assert del_encargado["puede_anular"] is False
    r = cliente.post(f"/api/labores/{guardada['id']}/anular", json={"motivo": "x"}, headers=est["h_encargado"])
    assert r.status_code == 403
    ok(cliente.post(f"/api/labores/{guardada['id']}/anular", json={"motivo": "Me equivoqué"},
                    headers=est["h_dueno"]), 204)
    assert cliente.post(f"/api/labores/{guardada['id']}/anular", headers=est["h_dueno"]).status_code == 404


def test_pulverizacion_con_un_equipo_que_no_es_propio_no_se_rechaza(cliente, est):
    """RN-11 (decidido el 15/12/2026)."""
    ok(cliente.post("/api/labores/revisar", json=labor(est, tipo="pulverizacion_avion"), headers=est["h_dueno"]))


@pytest.mark.parametrize("cambios, campo, codigo", [
    ({"ha": "101"}, "ha", "ha_de_mas"),
    ({"ha": 50}, "ha", None),
    ({"fecha": "2026-12-05"}, "fecha", None),
    ({"lote_id": str(uuid.uuid4())}, "lote_id", None),
    ({"insumos": [{"producto_id": str(uuid.uuid4()), "dosis_ha": "1", "unidad": "l"}]}, "insumos.0.producto_id",
     None),
    ({"insumos": [{"catalogo_id": str(uuid.uuid4()), "dosis_ha": "1", "unidad": "l"}]}, "insumos.0.catalogo_id",
     None),
    ({"insumos": [{"producto_id": str(uuid.uuid4()), "unidad": "l"}]}, "insumos.0.dosis_ha", None),
    ({"tipo": "disco", "costo_real": {"importe": "5", "por": "mes", "moneda": "USD"}}, "costo_real.por", None),
])
def test_errores_de_una_labor(cliente, est, cambios, campo, codigo):
    r = cliente.post("/api/labores/revisar", json=labor(est, **cambios), headers=est["h_dueno"])
    assert r.status_code == 422, r.text
    cuerpo = r.json()
    assert cuerpo["error"] == "validacion" and cuerpo["campo"] == campo and cuerpo.get("codigo") == codigo


def test_labor_de_otro_establecimiento(cliente, admin, est):
    """RNF-16: otro establecimiento no ve ni anula la labor, ni carga en el lote."""
    otro = crear_establecimiento(admin, "Otro panel")
    h_otro = con_cuenta(admin, otro["dueno"])
    guardada = ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=est["h_dueno"]), 201)
    assert ok(cliente.get("/api/labores", headers=h_otro))["labores"] == []
    assert cliente.post(f"/api/labores/{guardada['id']}/anular", headers=h_otro).status_code == 404
    r = cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=h_otro)
    assert (r.status_code, r.json()["campo"]) == (422, "lote_id")
    assert cliente.patch(f"/api/lotes/{est['lote']}", json={"nombre": "Mío"}, headers=h_otro).status_code == 404


def test_archivar_campos(cliente, est):
    """RN-07, RN-09: un campo con historial se archiva; sale de las listas y sus cargas quedan (decisión del 4/12)."""
    ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=est["h_dueno"]), 201)
    r = cliente.post(f"/api/campos/{est['campo']}/archivar", headers=est["h_dueno"])
    assert (r.status_code, r.json().get("codigo")) == (422, "ciclo_abierto")
    ok(cliente.post(f"/api/lotes/{est['lote']}/cerrar", json={"fecha": "2026-12-03"}, headers=est["h_dueno"]))
    assert cliente.post(f"/api/campos/{est['campo']}/archivar", headers=est["h_encargado"]).status_code == 403
    assert ok(cliente.post(f"/api/campos/{est['campo']}/archivar", headers=est["h_dueno"]))["archivado"] is True
    assert ok(cliente.get("/api/campos", headers=est["h_dueno"]))["campos"] == []
    todos = ok(cliente.get("/api/campos", params={"archivados": "1"}, headers=est["h_dueno"]))["campos"]
    assert [c["archivado"] for c in todos] == [True]
    assert len(ok(cliente.get("/api/labores", headers=est["h_dueno"]))["labores"]) == 1
    assert ok(cliente.post(f"/api/campos/{est['campo']}/desarchivar",
                           headers=est["h_dueno"]))["archivado"] is False
    assert cliente.post(f"/api/campos/{uuid.uuid4()}/archivar", headers=est["h_dueno"]).status_code == 404


def test_mensajes_de_ha_del_lote(cliente, est):
    for ha, mensaje in (("-1", "Las ha no pueden ser negativas."), ("x", "Las ha tienen que ser un número."),
                        (None, "Faltan las ha limpias.")):
        r = cliente.post("/api/lotes", json={"campo_id": str(est["campo"]), "nombre": "N", "ha_limpias": ha},
                         headers=est["h_dueno"])
        assert (r.json()["mensaje"], r.json()["campo"]) == (mensaje, "ha_limpias")


def test_carpida_con_el_precio_por_ha_o_con_el_costo_dicho(cliente, est, dolar_actual):
    """RN-17, RF-27 (17/12/2026): la carpida usa el precio por ha de referencia vigente a su fecha, o el costo dicho
    (por ha o total) sin marcar "contraté"."""
    dolar_actual(1000)
    sin = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", ha="20"), headers=est["h_dueno"]), 201)
    assert sin["costos"]["costo_incompleto"] is True and sin["temporales"] is None
    ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "15"}]}, headers=est["h_dueno"]))
    ref = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", ha="20"), headers=est["h_dueno"]), 201)
    assert (ref["costos"]["costo_servicio_usd"], ref["costos"]["costo_incompleto"]) == ("300.00", False)
    assert ref["costos"]["precio_servicio_ha_usd"] is not None                 # el detalle dice con qué precio se costeó
    dicho = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", ha="20", costo_real={
        "importe": "400000", "por": "total", "moneda": "ARS"}), headers=est["h_dueno"]), 201)
    assert dicho["costos"]["costo_servicio_usd"] == "400.00" and dicho["contratado"] is False
    assert dicho["costo_real"] == {"importe": "400000.00", "por": "total", "moneda": "ARS", "tipo_cambio": "1000.0000"}


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    ({"temporales": {"personas": 3, "dias": "2"}}, "temporales",
     "Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de referencia."),
    ({"temporales": {}}, "temporales",
     "Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de referencia."),
    ({"personal_propio": True}, "personal_propio",
     "El personal propio ya no se carga: la carpida manual va con el costo o con su precio por ha de referencia."),
    ({"personal_propio": "si"}, "personal_propio", "Tiene que ser sí o no."),
])
@pytest.mark.parametrize("ruta", ["/api/labores/revisar", "/api/labores"])
def test_temporales_y_personal_propio_dan_422(cliente, admin, est, ruta, cuerpo, campo, mensaje):
    r = cliente.post(ruta, json=labor(est, tipo="carpida", **cuerpo), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)
    assert admin.execute("select count(*) from labor where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0


def test_temporales_nulos_y_personal_propio_falso_se_aceptan(cliente, est):
    """Lo que el panel mandaba por defecto sigue entrando: null y false son "no hay"."""
    ok(cliente.post("/api/labores/revisar", json=labor(est, tipo="carpida", temporales=None, personal_propio=False),
                    headers=est["h_dueno"]))


def test_una_carpida_vieja_trae_sus_temporales_para_leer(cliente, admin, est):
    """RN-10: la lista y el historial del lote traen el detalle de los temporales de una labor de antes del
    17/12/2026 y su costo guardado; sin costos, solo personas y días (RB-18)."""
    disco = ok(cliente.post("/api/labores", json=labor(est, tipo="disco", ha="10"), headers=est["h_dueno"]), 201)
    vieja = str(labor_vieja_con_temporales(admin, est, disco["ciclo"]["id"], personas=2, dias=1, pago_dia=40000,
                                           tipo_cambio=1000))

    def de_la_lista(headers):
        return next(x for x in ok(cliente.get("/api/labores?desde=2026-11-01&hasta=2026-12-04", headers=headers))["labores"] if x["id"] == vieja)
    con = de_la_lista(est["h_dueno"])
    assert con["temporales"] == {"personas": 2, "dias": "1.00", "pago_dia": "40000.0000", "moneda": "ARS",
                                 "tipo_cambio": "1000.0000", "costo_usd": "80.00"}
    assert con["costos"]["costo_servicio_usd"] == "80.00" and con["tipo"]["codigo"] == "carpida"
    historial = ok(cliente.get(f"/api/lotes/{est['lote']}/historial?desde=2026-11-01&hasta=2026-12-04",
                               headers=est["h_dueno"]))["cargas"]
    assert next(c["labor"] for c in historial if c["tipo"] == "labor" and c["labor"]["id"] == vieja) == con
    sin = de_la_lista(est["h_encargado"])
    assert sin["temporales"] == {"personas": 2, "dias": "1.00"} and "costos" not in sin


def test_revisar_devuelve_la_confirmacion_completa(cliente, est, dolar_actual):
    """La confirmación sale entera del backend (decisión del 4/12/2026): descripción y costo real, además de lo de
    siempre. `temporales` y `personal_propio` van siempre vacíos en una labor nueva (17/12/2026)."""
    dolar_actual(1000)
    rev = ok(cliente.post("/api/labores/revisar", json=labor(
        est, tipo="carpida", descripcion=None, costo_real={"importe": "80000", "por": "total", "moneda": "ARS"}),
        headers=est["h_dueno"]))
    assert rev["temporales"] is None and rev["personal_propio"] is False and rev["descripcion"] is None
    assert rev["costos"]["costo_servicio_usd"] == "80.00"
    assert rev["costo_real"] == {"importe": "80000.00", "por": "total", "moneda": "ARS", "tipo_cambio": "1000.0000"}
    real = ok(cliente.post("/api/labores/revisar", json=labor(
        est, tipo="pulverizacion_dron", contratado=True,
        costo_real={"importe": "9", "por": "ha", "moneda": "USD"}), headers=est["h_dueno"]))
    assert real["costo_real"] == {"importe": "9.0000", "por": "ha", "moneda": "USD", "tipo_cambio": None}
    otra = ok(cliente.post("/api/labores/revisar", json=labor(est, tipo="otra", descripcion="Reparar alambrado"),
                           headers=est["h_dueno"]))
    assert otra["descripcion"] == "Reparar alambrado"
    assert otra["avisos"] == ["La labor queda con costo incompleto: falta el costo de lo que se hizo."]
    sin = ok(cliente.post("/api/labores/revisar", json=labor(
        est, tipo="carpida", costo_real={"importe": "80000", "por": "total", "moneda": "ARS"}),
        headers=est["h_encargado"]))                       # RB-18: sin importes
    assert "costos" not in sin and "costo_real" not in sin


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    ({"costo_real": {"importe": "5", "moneda": "USD"}}, "costo_real.por", "Elegí si el importe es por ha o total."),
    ({"costo_real": {"importe": "5", "por": "ha"}}, "costo_real.moneda", "Elegí la moneda del importe."),
    ({"costo_real": {"importe": "x", "por": "ha", "moneda": "USD"}}, "costo_real.importe",
     "El importe tiene que ser un número."),
    ({"costo_real": {"importe": "-1", "por": "ha", "moneda": "USD"}}, "costo_real.importe",
     "El importe no puede ser negativo."),
    ({"costo_real": {"importe": "5", "por": "ha", "moneda": "USD", "tipo_cambio": "1000"}}, "costo_real.tipo_cambio",
     "El tipo de cambio no se carga: se usa el actual."),
    ({"costo_real": {"importe": "5", "por": "ha", "moneda": "ARS", "tipo_cambio": "0"}}, "costo_real.tipo_cambio",
     "El tipo de cambio no se carga: se usa el actual."),
])
def test_mensajes_del_contrato(cliente, est, cuerpo, campo, mensaje):
    r = cliente.post("/api/labores/revisar", json=labor(est, tipo="disco", contratado=True, **cuerpo),
                     headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"], r.json()["mensaje"]) == (422, campo, mensaje)


def test_producto_nombre_sin_repetir_ignorando_tildes_y_espacios_y_precio_segun_costos(cliente, est):
    """RN-30, RB-18: el nombre no se repite aunque cambien mayúsculas, tildes o espacios; el precio solo lo pone
    quien ve los costos."""
    crear_producto(cliente, est, "Atrazína")
    r = cliente.post("/api/productos", json={"nombre": "  atrazina ", "categoria": "herbicida", "unidad": "l"},
                     headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"], r.json()["campo"]) == (422, "Ya hay un producto con ese nombre.",
                                                                        "nombre")
    r = cliente.post("/api/productos", json={"nombre": "Otro", "categoria": "herbicida"}, headers=est["h_dueno"])
    assert r.json()["mensaje"] == "Falta la unidad."
    r = cliente.post("/api/productos", json={"nombre": "Con precio", "categoria": "herbicida", "unidad": "l",
                                             "precio_usd": "3"}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo quien ve los costos puede poner el precio de un "
                                                         "producto.")


@pytest.mark.parametrize("metodo, ruta", [
    ("PATCH", "/api/campos/00000000-0000-0000-0000-000000000000"),
    ("DELETE", "/api/campos/00000000-0000-0000-0000-000000000000"),
    ("PATCH", "/api/lotes/00000000-0000-0000-0000-000000000000"),
    ("DELETE", "/api/lotes/00000000-0000-0000-0000-000000000000"),
    ("PUT", "/api/configuracion/equipos"),
])
def test_cors_deja_editar_y_borrar_desde_el_panel(pool, metodo, ruta):
    """El panel vive en otra dirección: si el método no está permitido en CORS, el navegador no manda el pedido y
    editar o borrar campos, lotes o equipos falla solo en producción (la API simulada no tiene CORS)."""
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=VerificadorTokens(), origenes_panel=["https://panel.test"])
    with TestClient(app) as c:
        r = c.options(ruta, headers={"Origin": "https://panel.test", "Access-Control-Request-Method": metodo,
                                     "Access-Control-Request-Headers": "authorization, content-type, idempotency-key"})
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == "https://panel.test"
        assert metodo in r.headers["access-control-allow-methods"]
        otro = c.options(ruta, headers={"Origin": "https://otro.test", "Access-Control-Request-Method": metodo})
        assert "access-control-allow-origin" not in otro.headers


def test_un_valor_de_carpida_nuevo_completa_las_carpidas_sin_precio(cliente, est):
    """RN-10 (excepción): la carpida que quedó sin precio toma el valor que se carga después; después queda fija."""
    c = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", ha="20"), headers=est["h_encargado"]), 201)
    for valor in ("12", "30"):
        ok(cliente.post("/api/valores-referencia", json={"valores": [
            {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": valor}]}, headers=est["h_dueno"]))
    lista = ok(cliente.get("/api/labores?desde=2026-11-01&hasta=2026-12-04", headers=est["h_dueno"]))["labores"]
    costos = next(x for x in lista if x["id"] == c["id"])["costos"]
    assert (costos["costo_servicio_usd"], costos["costo_incompleto"]) == ("240.00", False)


# Distancia entre surcos (pedido del 17/12/2026) ----------------------------------------------------------------------

def siembra(cliente, est, **kw):
    cultivos = ok(cliente.get("/api/configuracion", headers=est["h_dueno"]))["cultivos"]
    return labor(est, tipo="siembra", cultivo_id=cultivos[0]["id"], **kw)


@pytest.mark.parametrize("quien", ["h_dueno", "h_encargado"])
def test_notas_de_la_siembra(cliente, est, quien):
    cuerpo = siembra(cliente, est, notas=" 11 semillas por metro ")
    assert ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=est[quien]))["notas"] == "11 semillas por metro"
    assert ok(cliente.post("/api/labores", json=cuerpo, headers=est[quien]), 201)["notas"] == "11 semillas por metro"
    assert [l["notas"] for l in ok(cliente.get("/api/labores", headers=est[quien]))["labores"]] == ["11 semillas por metro"]
    for vacias in ("", "  ", None):
        assert ok(cliente.post("/api/labores/revisar", json=siembra(cliente, est, notas=vacias), headers=est[quien])
                  )["notas"] is None


def test_notas_invalidas(cliente, est):
    for cuerpo, mensaje in ((labor(est, notas="algo"), "Las notas se indican solo en la siembra."),
                            (siembra(cliente, est, notas="x" * 501), "Las notas pueden tener hasta 500 caracteres.")):
        r = cliente.post("/api/labores", json=cuerpo, headers=est["h_dueno"])
        assert (r.status_code, r.json()["mensaje"], r.json()["campo"]) == (422, mensaje, "notas")


@pytest.mark.parametrize("quien", ["h_dueno", "h_encargado"])
def test_surcos_se_revisa_se_guarda_y_se_lista(cliente, est, quien):
    cuerpo = siembra(cliente, est, distancia_surcos_cm="17.5")
    assert ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=est[quien]))["distancia_surcos_cm"] == "17.5"
    assert ok(cliente.post("/api/labores", json=cuerpo, headers=est[quien]), 201)["distancia_surcos_cm"] == "17.5"
    lista = ok(cliente.get("/api/labores", headers=est[quien]))["labores"]
    assert [l["distancia_surcos_cm"] for l in lista] == ["17.5"]


def test_surcos_sin_el_dato_vuelve_null(cliente, est):
    for cuerpo in (siembra(cliente, est), siembra(cliente, est, distancia_surcos_cm=None)):
        r = ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=est["h_dueno"]))
        assert r["distancia_surcos_cm"] is None


@pytest.mark.parametrize("valor, mensaje", [
    ("520", "La distancia entre surcos va de 15 a 100 cm."), ("0", "La distancia entre surcos va de 15 a 100 cm."),
    (52, 'La distancia entre surcos tiene que ir como texto, por ejemplo "12.5".'),
    ("mucho", "La distancia entre surcos tiene que ser un número.")])
def test_surcos_valores_invalidos(cliente, est, valor, mensaje):
    r = cliente.post("/api/labores", json=siembra(cliente, est, distancia_surcos_cm=valor), headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"], r.json()["campo"]) == (422, mensaje, "distancia_surcos_cm")


def test_surcos_fuera_de_la_siembra(cliente, est):
    r = cliente.post("/api/labores", json=labor(est, distancia_surcos_cm="52"), headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"], r.json()["campo"]) == (
        422, "La distancia entre surcos se indica solo en la siembra.", "distancia_surcos_cm")


# Resiembra y productos para elegir (pedidos del 20/12/2026) --------------------------------------------------------------

@pytest.mark.parametrize("quien", ["h_dueno", "h_encargado"])
def test_resiembra_se_revisa_se_guarda_y_se_lista(cliente, est, quien):
    cuerpo = siembra(cliente, est, ha="20", resiembra=True)
    rev = ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=est[quien]))
    assert rev["resiembra"] is True
    guardada = ok(cliente.post("/api/labores", json=cuerpo, headers=est[quien]), 201)
    lista = ok(cliente.get("/api/labores", headers=est[quien]))["labores"]
    assert [(x["id"], x["resiembra"], x["tipo"]["nombre"]) for x in lista] == [(guardada["id"], True, "Resiembra")]


def test_sin_decirlo_no_es_resiembra(cliente, est):
    assert ok(cliente.post("/api/labores", json=siembra(cliente, est), headers=est["h_dueno"]), 201)["resiembra"] is False


def test_resiembra_fuera_de_la_siembra(cliente, est):
    r = cliente.post("/api/labores", json=labor(est, resiembra=True), headers=est["h_dueno"])
    assert (r.status_code, r.json()["mensaje"], r.json()["campo"]) == (
        422, "La resiembra se indica solo en la siembra.", "resiembra")


def test_productos_para_elegir_por_rol_y_por_establecimiento(cliente, admin, est):
    crear_producto(cliente, est, "Herbicida Panel")
    ajeno = crear_establecimiento(admin, "Ajeno")
    ajeno["h_dueno"] = con_cuenta(admin, ajeno["dueno"])

    def lista(h):
        return {x["nombre"]: x for x in ok(cliente.get("/api/productos/para-elegir", headers=h))["productos"]}
    assert lista(est["h_dueno"])["Herbicida Panel"]["precio_usd"] is not None
    assert "precio_usd" not in lista(est["h_encargado"])["Herbicida Panel"]         # RB-18
    assert "Herbicida Panel" not in lista(ajeno["h_dueno"])                         # RNF-16
    assert cliente.get("/api/productos/para-elegir").status_code == 401
