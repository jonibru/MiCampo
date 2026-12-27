"""API del panel: comprar silobolsas, repuestos y otros (pedido del 26/12/2026; RF-03, RF-04, RF-19, RN-14, RN-36,
RNF-16). Contrato: docs/api-panel.md."""
import uuid
from datetime import datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import codigo_libre, crear_establecimiento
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
def est(admin, dolar_actual):
    dolar_actual(1000)
    d = crear_establecimiento(admin, "Panel insumos")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def rechazo(r):
    assert r.status_code == 422, r.text
    return r.json()["mensaje"], r.json()["campo"]


def con_clave(h):
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def nuevo(nombre, categoria, unidad, cantidad="1", precio=None, **extra):
    return {"nuevo": {"nombre": nombre, "categoria": categoria, "unidad": unidad, **extra}, "cantidad": cantidad,
            **({"precio_unitario": precio} if precio else {})}


def compra(*items):
    return {"fecha": "2026-12-03", "moneda": "USD", "items": list(items)}


def comprar(cliente, est, *items):
    return ok(cliente.post("/api/compras", json=compra(*items), headers=con_clave(est["h_dueno"])), 201)


def stock(cliente, h):
    return {p["nombre"]: p for p in ok(cliente.get("/api/productos", headers=h))["productos"]}


def buscar(cliente, h, texto, **params):
    r = ok(cliente.get("/api/productos/buscar", params={"texto": texto, **params}, headers=h))
    return [p["nombre"] for p in r["resultados"]]


def test_una_compra_con_los_tres_crea_los_productos_y_suma_stock(cliente, admin, est):
    ok(cliente.put("/api/configuracion/iva", json={"muestra_iva": True}, headers=est["h_dueno"]))
    c = comprar(cliente, est,
                nuevo("Silobolsa 9x75", "silobolsa", "unidad", "20", "150"),
                nuevo("Cubierta trasera", "repuesto", "unidad", "2", "400", tipo_repuesto="cubierta",
                      modelo="John Deere 5075", rodado="18.4-34"),
                nuevo("Paragolpes Hilux", "otro", "unidad", "1", "300"),
                nuevo("Arena", "otro", "kg", "500", "0.1"))
    assert c["total_usd"] == "4150.00"
    # IVA: nada de esto es fertilizante, va todo al 21%.
    assert [(x["alicuota"], x["base_usd"]) for x in c["iva"]["lineas"]] == [("21", "4150.00")]
    p = stock(cliente, est["h_dueno"])
    assert {n: (x["categoria"], x["unidad"], x["stock"]) for n, x in p.items()} == {
        "Silobolsa 9x75": ("silobolsa", "unidad", "20.000"), "Cubierta trasera": ("repuesto", "unidad", "2.000"),
        "Paragolpes Hilux": ("otro", "unidad", "1.000"), "Arena": ("otro", "kg", "500.000")}
    assert (p["Cubierta trasera"]["modelo"], p["Cubierta trasera"]["rodado"]) == ("John Deere 5075", "18.4-34")
    assert "modelo" not in p["Arena"]
    assert admin.execute("select tipo_repuesto from producto where establecimiento_id = %s and categoria = 'repuesto'",
                         (est["est"],)).fetchone()[0] == "cubierta"


@pytest.mark.parametrize("datos,mensaje,campo", [
    ({"categoria": "silobolsa", "unidad": "kg"}, "Las silobolsas se cuentan por unidad.", "unidad"),
    ({"categoria": "repuesto", "unidad": "l"}, "Los repuestos se cuentan por unidad.", "unidad"),
    ({"categoria": "herbicida", "unidad": "unidad"},
     "Por unidad se cuentan solo los repuestos, las silobolsas y los otros.", "unidad"),
    ({"categoria": "otro", "unidad": "bolsa"}, "Solo las semillas se cuentan en bolsas.", "unidad"),
    ({"categoria": "repuesto", "unidad": "unidad"}, "Falta el tipo de repuesto.", "tipo_repuesto"),
    ({"categoria": "repuesto", "unidad": "unidad", "tipo_repuesto": "filtro"}, "Falta el modelo.", "modelo"),
    ({"categoria": "repuesto", "unidad": "unidad", "tipo_repuesto": "cubierta", "modelo": "JD"},
     "El rodado va solo en las cubiertas, y en todas.", "rodado"),
])
def test_reglas_de_un_producto_nuevo(cliente, est, datos, mensaje, campo):
    r = cliente.post("/api/productos", json={"nombre": "Cosa", **datos}, headers=est["h_dueno"])
    assert rechazo(r) == (mensaje, campo)
    r = cliente.post("/api/compras/revisar", json=compra({"nuevo": {"nombre": "Cosa", **datos}, "cantidad": "1"}),
                     headers=est["h_dueno"])
    assert rechazo(r) == (mensaje, f"items.0.nuevo.{campo}")


def test_un_repuesto_no_se_repite_por_nombre_y_modelo(cliente, est):
    datos = {"nombre": "Filtro de aceite", "categoria": "repuesto", "unidad": "unidad", "tipo_repuesto": "filtro",
             "modelo": "John Deere 5075"}
    p = ok(cliente.post("/api/productos", json=datos, headers=est["h_encargado"]), 201)
    assert (p["modelo"], p["rodado"]) == ("John Deere 5075", None)
    r = cliente.post("/api/productos", json={**datos, "nombre": "filtros de Aceite", "modelo": " john deere 5075 "},
                     headers=est["h_dueno"])
    assert rechazo(r) == ("Ya está «Filtro de aceite» como repuesto para ese modelo.", "modelo")
    # otro nombre para el mismo modelo es otro repuesto
    ok(cliente.post("/api/productos", json={**datos, "nombre": "Filtro de aire"}, headers=est["h_dueno"]), 201)


def test_se_buscan_para_comprar_y_no_para_una_labor(cliente, est):
    comprar(cliente, est, nuevo("Silobolsa 9x75", "silobolsa", "unidad", "20", "150"),
            nuevo("Arena", "otro", "kg", "500"))
    h = est["h_dueno"]
    assert buscar(cliente, h, "silobolsa") == []
    assert buscar(cliente, h, "silobolsa", para="compra") == ["Silobolsa 9x75"]
    assert buscar(cliente, h, "arena") == ["Arena"]                        # en kilos sigue siendo insumo

    def para_elegir(**params):
        r = ok(cliente.get("/api/productos/para-elegir", params=params, headers=h))
        return {p["nombre"] for p in r["productos"]}

    assert "Silobolsa 9x75" not in para_elegir() and "Arena" in para_elegir()
    assert {"Silobolsa 9x75", "Arena"} <= para_elegir(para="compra")


def test_una_labor_no_los_acepta(cliente, est):
    comprar(cliente, est, nuevo("Silobolsa 9x75", "silobolsa", "unidad", "20", "150"))
    silobolsa = stock(cliente, est["h_dueno"])["Silobolsa 9x75"]["producto_id"]
    cuerpo = {"fecha": "2026-12-03", "tipo": "pulverizacion_dron", "lote_id": str(est["lote"]), "ha": "10",
              "contratista": False, "insumos": [{"producto_id": silobolsa, "dosis_ha": "1", "unidad": "unidad"}]}
    r = cliente.post("/api/labores/revisar", json=cuerpo, headers=est["h_dueno"])
    assert r.status_code == 422, r.text
    assert r.json()["mensaje"] == "Silobolsa 9x75 se cuenta por unidad: no es un insumo de una labor."
    assert r.json()["campo"] == "insumos.0.producto_id"
    assert stock(cliente, est["h_dueno"])["Silobolsa 9x75"]["stock"] == "20.000"


def test_no_pasan_de_un_establecimiento_a_otro(cliente, admin, est):
    """RNF-16."""
    comprar(cliente, est, nuevo("Silobolsa 9x75", "silobolsa", "unidad", "20", "150"))
    silobolsa = stock(cliente, est["h_dueno"])["Silobolsa 9x75"]["producto_id"]
    otro = crear_establecimiento(admin, "Otro insumos")
    h = con_cuenta(admin, otro["dueno"])
    assert buscar(cliente, h, "silobolsa", para="compra") == []
    assert stock(cliente, h) == {}
    r = cliente.post("/api/compras/revisar", json=compra({"producto_id": silobolsa, "cantidad": "1"}), headers=h)
    assert rechazo(r)[0] == "El producto no existe."


# Revisión cruzada (26/12/2026) -------------------------------------------------------------------------------------

def test_del_catalogo_no_se_reutiliza_un_homonimo_de_otra_unidad_o_categoria(cliente, admin, est):
    """Un «Urea» propio por unidad no es la urea del catálogo: otra unidad, otro IVA."""
    comprar(cliente, est, nuevo("Zqurea", "otro", "unidad", "3"))
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, formulacion) values "
                        "(%s, 'Zqurea', 'fertilizante', 'kg', null) returning id",
                        (codigo_libre(admin, "fertilizante"),)).fetchone()[0]
    comprar(cliente, est, {"catalogo_id": str(cat), "cantidad": "1000"})
    filas = admin.execute("select p.categoria, p.unidad, s.stock from producto p join stock_producto s on "
                          "s.producto_id = p.id where p.establecimiento_id = %s order by 1", (est["est"],)).fetchall()
    assert [(c, u, int(s)) for c, u, s in filas] == [("fertilizante", "kg", 1000), ("otro", "unidad", 3)]


def test_la_revision_y_el_historial_de_una_compra_distinguen_los_repuestos(cliente, est):
    filtro = {"tipo_repuesto": "filtro"}
    cuerpo = compra(nuevo("Filtro de aceite", "repuesto", "unidad", "2", modelo="John Deere", **filtro),
                    nuevo("Filtro de aceite", "repuesto", "unidad", "1", modelo="Massey", **filtro))
    modelos = ["John Deere", "Massey"]
    rev = ok(cliente.post("/api/compras/revisar", json=cuerpo, headers=est["h_dueno"]))
    assert [i["producto"]["modelo"] for i in rev["items"]] == modelos
    ok(cliente.post("/api/compras", json=cuerpo, headers=con_clave(est["h_dueno"])), 201)
    [guardada] = ok(cliente.get("/api/compras", headers=est["h_dueno"]))["compras"]
    assert [i["producto"]["modelo"] for i in guardada["items"]] == modelos
    [historial] = ok(cliente.get("/api/historial", headers=est["h_dueno"]))["cargas"]
    assert [i["producto"]["modelo"] for i in historial["compra"]["items"]] == modelos
