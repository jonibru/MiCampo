"""API del panel: configuración, campos y lotes, valores de referencia, productos y labores (docs/api-panel.md).

RF-01, RF-03, RF-08 a RF-10, RF-34, RF-37; RN-07, RN-11, RN-30, RN-34; RB-18; RNF-01, RNF-16.
"""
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
    r = cliente.post("/api/valores-referencia", json={"valores": [{"concepto": "pago_dia_temporal", "valor": "5"}]},
                     headers=est["h_encargado"])
    assert r.status_code == 403 and r.json()["mensaje"] == "Solo el dueño puede cambiar los valores de referencia."
    r = cliente.post("/api/valores-referencia", json={"valores": [{"concepto": "pago_dia_temporal", "valor": 5}]},
                     headers=est["h_dueno"])
    assert r.status_code == 422 and r.json()["campo"] == "valores.0.valor"
    assert cliente.post("/api/valores-referencia", json={"valores": []},
                        headers=est["h_dueno"]).json()["mensaje"] == "No hay ningún valor para guardar."
    v = ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "servicio_labor", "tipo_labor": "siembra", "valor": "48"},
        {"concepto": "pago_dia_temporal", "valor": "35", "moneda": "USD"}]}, headers=est["h_dueno"]))
    assert v["servicios"][0] == {"tipo_labor": {"codigo": "siembra", "nombre": "Siembra"}, "valor": "48.0000",
                                 "vigente_desde": "2026-12-04"} or v["servicios"][0]["valor"] == "48.0000"
    assert v["pago_dia_temporal"] == {"valor": "35.0000", "moneda": "USD", "valor_usd": "35.0000", "tipo_cambio": None,
                                      "vigente_desde": v["pago_dia_temporal"]["vigente_desde"]}
    assert "horas_dia_temporal" not in v and "pago_hora_temporal" not in v
    assert ok(cliente.get("/api/valores-referencia", headers=est["h_encargado"])) == v   # RB-18: los ve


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


@pytest.mark.parametrize("cambios, campo, codigo", [
    ({"ha": "101"}, "ha", "ha_de_mas"),
    ({"tipo": "pulverizacion_avion"}, "contratado", "equipo_no_propio"),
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


def test_temporales_en_pesos(cliente, est):
    """RN-01: pago por día en pesos (por defecto), costo guardado en US$; sin tipo de cambio del día, se pide."""
    temporales = {"personas": 2, "dias": "1", "pago_dia": "40000"}
    r = cliente.post("/api/labores/revisar", json=labor(est, tipo="carpida", temporales=temporales),
                     headers=est["h_dueno"])
    assert r.status_code == 422 and "No hay tipo de cambio cargado" in r.json()["mensaje"]
    guardada = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida",
                                                          temporales={**temporales, "tipo_cambio": "1000"}),
                               headers=est["h_dueno"]), 201)
    assert guardada["temporales"] == {"personas": 2, "dias": "1.00", "pago_dia": "40000.0000",
                                      "moneda": "ARS", "tipo_cambio": "1000.0000", "costo_usd": "80.00"}
    en_dolares = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", temporales={
        "personas": 2, "dias": "1", "pago_dia": "30", "moneda": "USD"}), headers=est["h_dueno"]), 201)
    assert en_dolares["temporales"] == {"personas": 2, "dias": "1.00", "pago_dia": "30.0000", "moneda": "USD",
                                        "tipo_cambio": None, "costo_usd": "60.00"}
    assert guardada["costo_real"] is None


def test_revisar_devuelve_la_confirmacion_completa(cliente, est):
    """La confirmación sale entera del backend (decisión del 4/12/2026): temporales, personal propio, descripción y
    costo real, además de lo de siempre."""
    rev = ok(cliente.post("/api/labores/revisar", json=labor(
        est, tipo="carpida", descripcion=None,
        temporales={"personas": 2, "dias": "1", "pago_dia": "40000", "tipo_cambio": "1000"}),
        headers=est["h_dueno"]))
    assert rev["temporales"]["personas"] == 2 and rev["temporales"]["costo_usd"] == "80.00"
    assert rev["personal_propio"] is False and rev["descripcion"] is None and rev["costo_real"] is None
    real = ok(cliente.post("/api/labores/revisar", json=labor(
        est, tipo="pulverizacion_dron", contratado=True,
        costo_real={"importe": "9", "por": "ha", "moneda": "USD"}), headers=est["h_dueno"]))
    assert real["costo_real"] == {"importe": "9.0000", "por": "ha", "moneda": "USD", "tipo_cambio": None}
    propio = ok(cliente.post("/api/labores/revisar", json=labor(est, tipo="otra", descripcion="Reparar alambrado",
                                                                  personal_propio=True), headers=est["h_dueno"]))
    assert propio["personal_propio"] is True and propio["descripcion"] == "Reparar alambrado"
    sin = ok(cliente.post("/api/labores/revisar", json=labor(
        est, tipo="carpida", temporales={"personas": 2, "dias": "1", "pago_dia": "40000", "tipo_cambio": "1000"}),
        headers=est["h_encargado"]))                       # RB-18: sin importes
    assert "costos" not in sin and "costo_real" not in sin
    assert sin["temporales"] == {"personas": 2, "dias": "1.00"}


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    ({"costo_real": {"importe": "5", "moneda": "USD"}}, "costo_real.por", "Elegí si el importe es por ha o total."),
    ({"costo_real": {"importe": "5", "por": "ha"}}, "costo_real.moneda", "Elegí la moneda del importe."),
    ({"costo_real": {"importe": "x", "por": "ha", "moneda": "USD"}}, "costo_real.importe",
     "El importe tiene que ser un número."),
    ({"costo_real": {"importe": "-1", "por": "ha", "moneda": "USD"}}, "costo_real.importe",
     "El importe no puede ser negativo."),
    ({"costo_real": {"importe": "5", "por": "ha", "moneda": "USD", "tipo_cambio": "1000"}}, "costo_real.tipo_cambio",
     "El tipo de cambio va solo con importes en pesos."),
    ({"costo_real": {"importe": "5", "por": "ha", "moneda": "ARS", "tipo_cambio": "0"}}, "costo_real.tipo_cambio",
     "El tipo de cambio tiene que ser mayor que cero."),
    ({"temporales": {"personas": 0, "dias": "1"}}, "temporales.personas",
     "Las personas tienen que ser un número entero más que cero."),
    ({"temporales": {"personas": 1, "dias": "0"}}, "temporales.dias", "Los días tienen que ser un número más que cero."),
    ({"temporales": {"personas": 1, "dias": "1", "pago_dia": "-1"}}, "temporales.pago_dia",
     "El pago por día tiene que ser un número, de 0 en adelante."),
    ({"temporales": {"personas": 1, "dias": "1", "pago_dia": "10", "moneda": "EUR"}}, "temporales.moneda",
     "Elegí la moneda del pago."),
    ({"temporales": {"personas": 1, "dias": "1", "pago_dia": "10", "moneda": "USD", "tipo_cambio": "1000"}},
     "temporales.tipo_cambio", "El tipo de cambio va solo con importes en pesos."),
    ({"temporales": {"personas": 1, "dias": "1", "tipo_cambio": "1000"}}, "temporales.tipo_cambio",
     "El tipo de cambio va solo con importes en pesos."),
])
def test_mensajes_del_contrato(cliente, est, cuerpo, campo, mensaje):
    tipo = "carpida" if "temporales" in cuerpo else "disco"
    r = cliente.post("/api/labores/revisar", json=labor(est, tipo=tipo, contratado=True, **cuerpo),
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


def test_pago_por_dia_de_referencia_en_pesos(cliente, admin, est):
    """RN-01, RN-16, RN-17: el pago por día de referencia va en pesos por defecto; la base lo pasa a US$ con el
    tipo de cambio del día y la carpida lo usa en US$ (decisión del 4/12/2026)."""
    tc = admin.execute("insert into tipo_cambio (fecha_hora, valor, fuente) values (now() - interval '1 second', "
                       "1250, 'automatico') returning id").fetchone()[0]
    try:
        v = ok(cliente.post("/api/valores-referencia", json={"valores": [
            {"concepto": "pago_dia_temporal", "valor": "50000"}]}, headers=est["h_dueno"]))
        p = v["pago_dia_temporal"]
        assert (p["valor"], p["moneda"], p["valor_usd"], p["tipo_cambio"]) == ("50000.0000", "ARS", "40.0000",
                                                                               "1250.0000")
        carpida = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", temporales={
            "personas": 3, "dias": "2"}), headers=est["h_dueno"]), 201)
        assert carpida["temporales"]["costo_usd"] == "240.00"           # 3 × 2 × 40
        assert carpida["costos"]["costo_incompleto"] is False
    finally:
        admin.execute("delete from tipo_cambio where id = %s", (tc,))
