"""Casos borde de la API del panel para labores, campos y lotes, valores de referencia y productos (tester).

Prioridades: RB-18 (ningún importe para el encargado sin costos), RNF-16 (ids ajenos en la ruta y en el cuerpo),
Idempotency-Key (RNF-01), y que ningún dato raro dé 500. Los que fallan por un error real van con
xfail(strict=True) y el motivo.
"""
import re
import threading
import time
import uuid
from datetime import datetime

import psycopg
import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from base_prueba import conninfo
from db.helpers import codigo_libre, crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
from micampo.panel.auth import VerificadorTokens

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

_IMPORTE = re.compile(r"usd|precio|costo|pago|importe|tipo_cambio", re.I)
_TECNICO = re.compile(r"\b(violates|constraint|null value|column|relation|syntax|overflow|division|numeric|"
                      r"invalid|error|exception|row|table|duplicate|permission|denied|psycopg|sql)\b", re.I)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url, maximo=8)
    yield p
    p.close()


@pytest.fixture(scope="module")
def cliente(pool):
    """Sin levantar las excepciones del servidor: un error no controlado se ve como 500, como lo vería el panel."""
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 4, 10, 0, tzinfo=ZONA))
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c

@pytest.fixture
def catalogo(admin):
    """Crea productos del catálogo (global) y los desactiva al terminar, para no ensuciar otras búsquedas."""
    creados = []

    def crear(nombre, precio=6):
        cod = codigo_libre(admin, "herbicida")
        creados.append(admin.execute(
            "insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
            "values (%s, %s, 'herbicida', 'l', %s) returning id", (cod, f"{nombre} {cod}", precio)).fetchone()[0])
        return creados[-1]
    yield crear
    if creados:
        admin.execute("update catalogo_producto set activo = false where id = any(%s)", (creados,))


@pytest.fixture
def est(admin):
    d = crear_establecimiento(admin, "Bordes panel")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    d["h_encargado"] = con_cuenta(admin, d["encargado"])
    return d


@pytest.fixture
def otro(admin):
    d = crear_establecimiento(admin, "Bordes panel otro")
    d["h_dueno"] = con_cuenta(admin, d["dueno"])
    return d


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def labor(est, **kw):
    return {"lote_id": str(est["lote"]), "fecha": "2026-12-02", "tipo": "pulverizacion_mosquito", "ha": "50",
            "insumos": [], **kw}


def crear_producto(cliente, e, nombre="Glifosato", precio="4", **kw):
    cuerpo = {"nombre": nombre, "categoria": "herbicida", "unidad": "l", "precio_usd": precio, **kw}
    return ok(cliente.post("/api/productos", json=cuerpo, headers=e["h_dueno"]), 201)


def labores_de(admin, e):
    return admin.execute("select count(*) from labor where establecimiento_id = %s", (e["est"],)).fetchone()[0]


def claves(valor):
    """Todas las claves de un JSON, a cualquier profundidad."""
    if isinstance(valor, dict):
        for k, v in valor.items():
            yield k
            yield from claves(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from claves(v)


def sin_importes(cuerpo):
    malas = [k for k in claves(cuerpo) if _IMPORTE.search(k)]
    assert not malas, malas


def error_legible(r):
    """Un rechazo con el cuerpo de siempre y un mensaje para la persona (nunca un 500)."""
    assert r.status_code != 500, r.text
    if r.status_code >= 400:
        cuerpo = r.json()
        assert set(cuerpo) >= {"error", "mensaje", "campo"}, cuerpo
        assert not _TECNICO.search(cuerpo["mensaje"]), cuerpo["mensaje"]


# Datos raros en cada campo del cuerpo de una labor: nunca 500 ---------------------------------------------------

_RAROS = [1, 1.5, True, [], {}, "1e400", "NaN", "-Infinity", " ", "1,2,3", "-1", "0", "9" * 40, "1e-1001",
          "​", "abc", None]
_CAMPOS = ["lote_id", "fecha", "tipo", "ha", "contratado", "personal_propio", "cultivo_id", "descripcion",
           "costo_real", "temporales", "insumos"]


@pytest.mark.parametrize("raro", _RAROS, ids=repr)
@pytest.mark.parametrize("campo", _CAMPOS)
def test_campo_raro_de_la_labor(cliente, est, campo, raro):
    for ruta in ("/api/labores/revisar", "/api/labores"):
        error_legible(cliente.post(ruta, json=labor(est, **{campo: raro}), headers=est["h_dueno"]))


@pytest.mark.parametrize("raro", _RAROS, ids=repr)
@pytest.mark.parametrize("campo", ["importe", "por", "moneda", "tipo_cambio"])
def test_costo_real_raro(cliente, est, campo, raro):
    real = {"importe": "100", "por": "total", "moneda": "ARS", campo: raro}
    error_legible(cliente.post("/api/labores", json=labor(est, tipo="disco", contratado=True, costo_real=real),
                               headers=est["h_dueno"]))


@pytest.mark.parametrize("raro", _RAROS + [10 ** 30, -3, 2.0], ids=repr)
@pytest.mark.parametrize("campo", ["personas", "dias", "pago_dia", "moneda"])
def test_temporales_raros(cliente, est, campo, raro):
    """Desde el 17/12/2026 los temporales no se cargan: cualquier cosa que venga es 422 en `temporales`."""
    t = {"personas": 2, "dias": "1", "pago_dia": "40", campo: raro}
    r = cliente.post("/api/labores", json=labor(est, tipo="carpida", temporales=t), headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "temporales")


@pytest.mark.parametrize("raro", _RAROS, ids=repr)
@pytest.mark.parametrize("campo", ["producto_id", "catalogo_id", "dosis_ha", "cantidad", "unidad", "<item>"])
def test_insumo_raro(cliente, est, campo, raro):
    prod = crear_producto(cliente, est)
    item = {"producto_id": prod["producto_id"], "dosis_ha": "2", "unidad": "l"}
    item = raro if campo == "<item>" else {**item, campo: raro}
    error_legible(cliente.post("/api/labores", json=labor(est, insumos=[item]), headers=est["h_dueno"]))


@pytest.mark.parametrize("cuerpo", ["[]", "1", "\"x\"", "null", "{", "{\"ha\": NaN}", "{\"ha\": Infinity}"])
def test_cuerpos_que_no_son_un_objeto(cliente, est, cuerpo):
    r = cliente.post("/api/labores", content=cuerpo, headers={**est["h_dueno"], "Content-Type": "application/json"})
    error_legible(r)
    assert r.status_code == 422


def test_json_muy_anidado(cliente, est):
    r = cliente.post("/api/labores", content="[" * 100000, headers={**est["h_dueno"],
                                                                    "Content-Type": "application/json"})
    assert r.status_code == 422


@pytest.mark.parametrize("params", [{"desde": "2026-02-30"}, {"hasta": "x"}, {"lote_id": "no-uuid"},
                                    {"desde": "2026-12-05", "hasta": "2026-12-01"}, {"hasta": "0001-01-01"},
                                    {"desde": "0001-01-01", "hasta": "9999-12-31"}, {"lote_id": ""},
                                    {"desde": "２０２６-01-01"}, {"hasta": "2026-12-01\n"}])
def test_listar_con_parametros_raros(cliente, est, params):
    error_legible(cliente.get("/api/labores", params=params, headers=est["h_dueno"]))


# Números que la columna de la base no admite: el panel recibe 500 ---------------------------------------------

@pytest.mark.parametrize("cuerpo", [
    pytest.param({"insumos": "<prod>9999999999"}, id="dosis_por_ha_gigante"),
    pytest.param({"tipo": "carpida", "costo_real": {"importe": "9999999999", "por": "ha", "moneda": "ARS"}},
                 id="carpida_pesos_por_ha_con_dolar_chico"),
    pytest.param({"tipo": "disco", "contratado": True, "costo_real": {"importe": "9999999999", "por": "ha",
                                                                      "moneda": "ARS"}},
                 id="pesos_por_ha_con_dolar_chico"),
])
def test_labor_que_desborda_una_columna(cliente, est, dolar_actual, cuerpo):
    dolar_actual("0.5")                                         # dólar chico: los pesos desbordan en US$
    if cuerpo.get("insumos"):
        prod = crear_producto(cliente, est)
        cuerpo = {"insumos": [{"producto_id": prod["producto_id"], "dosis_ha": cuerpo["insumos"][6:],
                               "unidad": "l"}]}
    r = cliente.post("/api/labores", json=labor(est, **cuerpo), headers=est["h_dueno"])
    assert r.status_code == 422, r.text


@pytest.mark.parametrize("ruta, cuerpo", [
    pytest.param("/api/productos", {"nombre": "Caro", "categoria": "herbicida", "unidad": "l", "precio_usd": "1e20"},
                 id="precio_producto"),
    pytest.param("/api/productos", {"nombre": "Bolsón", "categoria": "semilla", "unidad": "bolsa",
                                    "cultivo_id": "<soja>", "kg_por_bolsa": "1000000"}, id="kg_por_bolsa"),
    pytest.param("/api/productos", {"nombre": "Muchas", "categoria": "semilla", "unidad": "bolsa",
                                    "cultivo_id": "<soja>", "kg_por_bolsa": "40",
                                    "semillas_por_bolsa": "3000000000"}, id="semillas_por_bolsa"),
    pytest.param("/api/lotes", {"campo_id": "<campo>", "nombre": "Enorme", "ha_limpias": "9999999999.99",
                                "ha_monte": "1"}, id="ha_totales_lote"),
    pytest.param("/api/productos/<pendiente>/precio", {"precio_usd": "1e20"}, id="precio_pendiente"),
])
def test_producto_o_lote_que_desborda_una_columna(cliente, admin, est, ruta, cuerpo):
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    cuerpo = {k: {"<soja>": str(soja), "<campo>": str(est["campo"])}.get(v, v) for k, v in cuerpo.items()}
    if "<pendiente>" in ruta:
        ruta = ruta.replace("<pendiente>", crear_producto(cliente, est, "Pendiente", precio=None)["producto_id"])
    r = cliente.post(ruta, json=cuerpo, headers=est["h_dueno"])
    assert r.status_code == 422, r.text


# Configuración, valores, productos, campos: tipos raros --------------------------------------------------------

@pytest.mark.parametrize("cuerpo", [{"equipos": "dron"}, {"equipos": [["dron"]]}, {"equipos": [{}]},
                                    {"equipos": None}, {}, {"equipos": ["dron", "dron"]}, {"equipos": [1]}])
def test_equipos_raros(cliente, est, cuerpo):
    error_legible(cliente.put("/api/configuracion/equipos", json=cuerpo, headers=est["h_dueno"]))


@pytest.mark.parametrize("item", ["x", 1, None, {"concepto": ["servicio_labor"], "valor": "1"},
                                  {"concepto": "servicio_labor", "tipo_labor": {}, "valor": "1"},
                                  {"concepto": "servicio_labor", "tipo_labor": "disco", "valor": "1e400"},
                                  {"concepto": "servicio_labor", "tipo_labor": "disco", "valor": "99999999999"},
                                  {"concepto": "horas_dia_temporal", "valor": "8"},
                                  {"concepto": "pago_hora_temporal", "valor": "4"},
                                  {"concepto": "pago_dia_temporal", "valor": "0.00001", "moneda": "USD"},
                                  {"concepto": "pago_dia_temporal", "valor": "99999999999"},
                                  {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "1",
                                   "moneda": ["ARS"]},
                                  {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "1", "moneda": {}},
                                  {"concepto": "servicio_labor", "tipo_labor": "disco", "valor": "1", "moneda": "ARS"},
                                  {"concepto": "pago_dia_temporal", "tipo_labor": "disco", "valor": "1"},
                                  {"concepto": "servicio_labor", "tipo_labor": "otra", "valor": "1"},
                                  {"concepto": "precio_grano", "valor": "1"}])
def test_valores_raros(cliente, est, item):
    error_legible(cliente.post("/api/valores-referencia", json={"valores": [item]}, headers=est["h_dueno"]))




@pytest.mark.parametrize("campo, raro", [
    pytest.param(c, r, id=f"{c}-{r!r}",
                 )
    for c in ("nombre", "categoria", "unidad", "precio_usd", "cultivo_id", "variedad", "kg_por_bolsa",
              "semillas_por_bolsa", "concentracion_pct")
    for r in (1, True, [], {}, " ", "NaN", "-1", "1e400", "\x00")])
def test_producto_raro(cliente, est, campo, raro):
    cuerpo = {"nombre": f"Raro {uuid.uuid4().hex[:6]}", "categoria": "herbicida", "unidad": "l", campo: raro}
    error_legible(cliente.post("/api/productos", json=cuerpo, headers=est["h_dueno"]))


@pytest.mark.parametrize("texto", ["%%", "__", "'; drop table producto; --", "\x00\x00", "a" * 5000, "ñandú"])
def test_buscar_con_texto_raro(cliente, est, texto):
    error_legible(cliente.get("/api/productos/buscar", params={"texto": texto}, headers=est["h_dueno"]))


@pytest.mark.parametrize("cuerpo", [{"nombre": 1}, {"nombre": " ​ "}, {"nombre": "a\x00b"},
                                    {"campo_id": 1, "nombre": "L", "ha_limpias": "1"},
                                    {"campo_id": "<campo>", "nombre": "L", "ha_limpias": "1", "ha_monte": "-0"},
                                    {"campo_id": "<campo>", "nombre": "Lote 1 ", "ha_limpias": "1"}])
def test_campos_y_lotes_raros(cliente, est, cuerpo):
    cuerpo = {k: str(est["campo"]) if v == "<campo>" else v for k, v in cuerpo.items()}
    ruta = "/api/lotes" if "campo_id" in cuerpo else "/api/campos"
    error_legible(cliente.post(ruta, json=cuerpo, headers=est["h_dueno"]))


# Idempotency-Key en POST /api/labores (RNF-01) ------------------------------------------------------------------

def test_misma_clave_con_otro_cuerpo_da_409_y_no_carga(cliente, admin, est):
    h = {**est["h_dueno"], "Idempotency-Key": str(uuid.uuid4())}
    ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=h), 201)
    r = cliente.post("/api/labores", json=labor(est, tipo="disco", ha="40"), headers=h)
    assert (r.status_code, r.json()["error"]) == (409, "clave_repetida")
    r = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "3"}, headers=h)
    assert r.status_code == 409
    assert labores_de(admin, est) == 1


def _a_la_vez(cliente, admin, base_de_prueba, pedidos):
    """Manda los pedidos en paralelo con la tabla labor trabada, así todos pasan por la búsqueda de la clave antes
    de que el primero guarde; después la suelta."""
    respuestas = [None] * len(pedidos)
    with psycopg.connect(conninfo(base_de_prueba)) as traba:
        traba.execute("lock table public.labor in share mode")

        def mandar(n, cuerpo, h):
            respuestas[n] = cliente.post("/api/labores", json=cuerpo, headers=h)

        hilos = [threading.Thread(target=mandar, args=(n, *p)) for n, p in enumerate(pedidos)]
        for t in hilos:
            t.start()
        time.sleep(1.5)
        traba.commit()
    for t in hilos:
        t.join(30)
    return respuestas


def test_reintento_concurrente_con_la_misma_clave_carga_una_vez(cliente, admin, base_de_prueba, est):
    h = {**est["h_dueno"], "Idempotency-Key": str(uuid.uuid4())}
    rs = _a_la_vez(cliente, admin, base_de_prueba, [(labor(est, tipo="disco"), h)] * 3)
    assert labores_de(admin, est) == 1
    buenas = [r for r in rs if r.status_code == 201]
    assert buenas and len({r.json()["id"] for r in buenas}) == 1
    assert all(r.status_code == 201 or r.json()["error"] == "clave_en_curso" for r in rs), [r.text for r in rs]


def test_misma_clave_con_otro_cuerpo_a_la_vez(cliente, admin, base_de_prueba, est):
    h = {**est["h_dueno"], "Idempotency-Key": str(uuid.uuid4())}
    rs = _a_la_vez(cliente, admin, base_de_prueba, [(labor(est, tipo="disco"), h),
                                                    (labor(est, tipo="disco", ha="40"), h)])
    assert labores_de(admin, est) == 1
    assert sorted(r.status_code for r in rs) == [201, 409], [r.text for r in rs]


def test_revisar_no_gasta_la_clave(cliente, admin, est):
    h = {**est["h_dueno"], "Idempotency-Key": str(uuid.uuid4())}
    ok(cliente.post("/api/labores/revisar", json=labor(est, tipo="disco", ha="10"), headers=h))
    ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=h), 201)
    assert labores_de(admin, est) == 1


def test_reintento_despues_de_quitar_costos_no_muestra_importes(cliente, admin, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    h = {**est["h_encargado"], "Idempotency-Key": str(uuid.uuid4())}
    primera = ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=h), 201)
    assert "costos" in primera
    admin.execute("update establecimiento set visibilidad_encargado = 'sin_costos' where id = %s", (est["est"],))
    sin_importes(ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=h), 201))


# RB-18: ningún importe para el encargado sin costos; con costos, sí ---------------------------------------------

def _preparar_costos(cliente, catalogo, e, dolar_actual):
    dolar_actual(1)                                             # pesos = dólares, para leer fácil
    prod = crear_producto(cliente, e)
    pendiente = crear_producto(cliente, e, "Pendiente rb18", precio=None)
    ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "pulverizacion", "tipo_labor": "pulverizacion_mosquito", "valor": "10"},
        {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "4"}]},
        headers=e["h_dueno"]))
    cat = catalogo("Rb18 cat")
    insumos = [{"producto_id": prod["producto_id"], "dosis_ha": "2", "unidad": "l"},
               {"producto_id": pendiente["producto_id"], "cantidad": "10", "unidad": "l"},
               {"catalogo_id": str(cat), "dosis_ha": "1", "unidad": "l"}]
    return [labor(e, insumos=insumos),
            labor(e, tipo="disco", contratado=True, costo_real={"importe": "1000", "por": "total", "moneda": "ARS"}),
            labor(e, tipo="carpida", ha="20")]


def test_encargado_sin_costos_no_recibe_ningun_importe(cliente, admin, catalogo, est, dolar_actual):
    cuerpos = _preparar_costos(cliente, catalogo, est, dolar_actual)
    h = est["h_encargado"]
    for cuerpo in cuerpos:
        sin_importes(ok(cliente.post("/api/labores/revisar", json=cuerpo, headers=h)))
        sin_importes(ok(cliente.post("/api/labores", json=cuerpo, headers=h), 201))
    sin_importes(ok(cliente.get("/api/labores", headers=h)))
    sin_importes(ok(cliente.get("/api/productos/buscar", params={"texto": "glifosato"}, headers=h)))
    sin_importes(ok(cliente.get("/api/productos/buscar", params={"texto": "rb18 cat"}, headers=h)))
    # RN-30, RB-18: sin costos no puede poner el precio (403); sin precio lo crea y queda pendiente para el dueño
    r = cliente.post("/api/productos", json={"nombre": "Del encargado", "categoria": "herbicida", "unidad": "l",
                                             "precio_usd": "3"}, headers=h)
    assert (r.status_code, r.json()["mensaje"]) == (403, "Solo quien ve los costos puede poner el precio de un "
                                                         "producto.")
    nuevo = ok(cliente.post("/api/productos", json={"nombre": "Del encargado", "categoria": "herbicida",
                                                    "unidad": "l"}, headers=h), 201)
    sin_importes(nuevo)


def test_encargado_con_costos_los_recibe(cliente, admin, catalogo, est, dolar_actual):
    cuerpos = _preparar_costos(cliente, catalogo, est, dolar_actual)
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    h = est["h_encargado"]
    rev = ok(cliente.post("/api/labores/revisar", json=cuerpos[0], headers=h))
    assert rev["costos"]["costo_insumos_usd"] == "700.00"         # 100 l × 4 + 10 l sin precio + 50 l × 6
    assert rev["costos"]["costo_incompleto"] is True
    pesos = ok(cliente.post("/api/labores", json=cuerpos[1], headers=h), 201)
    assert pesos["costo_real"] == {"importe": "1000.00", "por": "total", "moneda": "ARS", "tipo_cambio": "1.0000"}
    assert pesos["costos"]["costo_total_usd"] == "1000.00"
    carpida = ok(cliente.post("/api/labores", json=cuerpos[2], headers=h), 201)
    assert carpida["costos"]["costo_servicio_usd"] == "80.00"           # 20 ha × US$ 4 de referencia
    busq = ok(cliente.get("/api/productos/buscar", params={"texto": "glifosato"}, headers=h))["resultados"][0]
    assert busq["precio_usd"] == "4.0000"


def test_revisar_marca_el_producto_del_catalogo_sin_id(cliente, admin, catalogo, est, dolar_actual):
    cuerpos = _preparar_costos(cliente, catalogo, est, dolar_actual)
    rev = ok(cliente.post("/api/labores/revisar", json=cuerpos[0], headers=est["h_dueno"]))
    assert [i["producto"]["id"] is None for i in rev["insumos"]] == [False, False, True]
    assert rev["insumos"][2]["producto"]["catalogo_id"] is not None


# RNF-16: ids de otro establecimiento en la ruta y en el cuerpo -------------------------------------------------

def test_ids_ajenos_en_el_cuerpo(cliente, admin, est, otro):
    ajeno = crear_producto(cliente, otro, "Ajeno")
    for cuerpo, campo in [
        (labor(otro), "lote_id"),
        (labor(est, insumos=[{"producto_id": ajeno["producto_id"], "dosis_ha": "1", "unidad": "l"}]),
         "insumos.0.producto_id"),
        (labor(est, tipo="siembra", cultivo_id=str(uuid.uuid4())), "cultivo_id"),
        (labor(est, insumos=[{"catalogo_id": ajeno["producto_id"], "dosis_ha": "1", "unidad": "l"}]),
         "insumos.0.catalogo_id"),
    ]:
        for ruta in ("/api/labores/revisar", "/api/labores"):
            r = cliente.post(ruta, json=cuerpo, headers=est["h_dueno"])
            assert (r.status_code, r.json()["campo"]) == (422, campo), r.text
    r = cliente.post("/api/lotes", json={"campo_id": str(otro["campo"]), "nombre": "Intruso", "ha_limpias": "1"},
                     headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "campo_id")
    assert labores_de(admin, est) == labores_de(admin, otro) == 0
    assert admin.execute("select count(*) from producto where establecimiento_id = %s",
                         (est["est"],)).fetchone()[0] == 0


def test_ids_ajenos_en_la_ruta(cliente, admin, est, otro):
    ajena = ok(cliente.post("/api/labores", json=labor(otro, tipo="disco"), headers=otro["h_dueno"]), 201)
    pendiente = crear_producto(cliente, otro, "Ajeno pendiente", precio=None)
    campo_vacio = ok(cliente.post("/api/campos", json={"nombre": "Vacío ajeno"}, headers=otro["h_dueno"]), 201)
    h = est["h_dueno"]
    pedidos = [
        ("post", f"/api/labores/{ajena['id']}/anular", {"motivo": "x"}),
        ("patch", f"/api/campos/{otro['campo']}", {"nombre": "Mío"}),
        ("delete", f"/api/campos/{campo_vacio['id']}", None),
        ("patch", f"/api/lotes/{otro['lote']}", {"ha_limpias": "1"}),
        ("delete", f"/api/lotes/{otro['lote']}", None),
        ("post", f"/api/lotes/{otro['lote']}/cerrar", {"fecha": "2026-12-03"}),
        ("post", f"/api/productos/{pendiente['producto_id']}/precio", {"precio_usd": "1"}),
    ]
    for metodo, ruta, cuerpo in pedidos:
        r = cliente.request(metodo.upper(), ruta, json=cuerpo, headers=h)
        assert (r.status_code, r.json()["error"]) == (404, "no_existe"), (ruta, r.text)
    for metodo, ruta, cuerpo in pedidos:                      # el encargado tampoco
        r = cliente.request(metodo.upper(), ruta, json=cuerpo, headers=est["h_encargado"])
        assert r.status_code in (403, 404), (ruta, r.text)
    assert ok(cliente.get("/api/labores", params={"lote_id": str(otro["lote"])}, headers=h))["labores"] == []
    vista = ok(cliente.get("/api/labores", headers=otro["h_dueno"]))["labores"]
    assert [l["id"] for l in vista] == [ajena["id"]]
    assert admin.execute("select nombre, ha_limpias from lote where id = %s", (otro["lote"],)).fetchone() == \
        ("Lote 1", 100)
    assert admin.execute("select count(*) from campo where id = %s", (campo_vacio["id"],)).fetchone()[0] == 1
    assert admin.execute("select precio_promedio_usd from producto where id = %s",
                         (pendiente["producto_id"],)).fetchone()[0] is None
    nombres = [x["nombre"] for x in ok(cliente.get("/api/campos", headers=h))["campos"]]
    assert "Vacío ajeno" not in nombres
    busq = ok(cliente.get("/api/productos/buscar", params={"texto": "ajeno pendiente"}, headers=h))["resultados"]
    assert all(b["producto_id"] != pendiente["producto_id"] for b in busq)


def test_valores_y_equipos_no_cruzan(cliente, est, otro):
    ok(cliente.put("/api/configuracion/equipos", json={"equipos": ["dron", "avion"]}, headers=otro["h_dueno"]))
    ok(cliente.post("/api/valores-referencia", json={"valores": [
        {"concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "77"}]}, headers=otro["h_dueno"]))
    assert ok(cliente.get("/api/configuracion", headers=est["h_dueno"]))["equipos_pulverizacion"] == ["mosquito"]
    servicios = ok(cliente.get("/api/valores-referencia", headers=est["h_dueno"]))["servicios"]
    assert next(s for s in servicios if s["tipo_labor"]["codigo"] == "carpida")["valor"] is None
    # RNF-16: la carpida de est no toma el valor de otro, ni al cargarla ni después
    c = ok(cliente.post("/api/labores", json=labor(est, tipo="carpida", ha="10"), headers=est["h_dueno"]), 201)
    assert c["costos"]["costo_incompleto"] is True


# Anular por la API ------------------------------------------------------------------------------------------------

def test_anular_siembra_devuelve_stock_y_ciclo(cliente, admin, est):
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    sem = ok(cliente.post("/api/productos", json={"nombre": "Sem api", "categoria": "semilla", "unidad": "bolsa",
                                                  "cultivo_id": str(soja), "kg_por_bolsa": "40", "precio_usd": "30"},
                          headers=est["h_dueno"]), 201)
    cuerpo = labor(est, tipo="siembra", cultivo_id=str(soja),
                   insumos=[{"producto_id": sem["producto_id"], "dosis_ha": "80", "unidad": "kg"}])
    l = ok(cliente.post("/api/labores", json=cuerpo, headers=est["h_encargado"]), 201)
    assert l["insumos"][0]["cantidad_producto"] == "100.000" and l["ciclo"]["estado"] == "abierto"
    ok(cliente.post(f"/api/labores/{l['id']}/anular", json={"motivo": " "}, headers=est["h_encargado"]), 204)
    lote = ok(cliente.get("/api/campos", headers=est["h_dueno"]))["campos"][0]["lotes"][0]
    assert (lote["ciclo"]["estado"], lote["ciclo"]["cultivo"]) == ("en_preparacion", None)
    assert admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s "
                         "and anulada_en is null", (sem["producto_id"],)).fetchone()[0] == 0


def test_labor_el_dia_del_cierre_va_al_ciclo_siguiente(cliente, est):
    """RN-02: cerrado el 03/12, una labor del 03/12 abre el ciclo siguiente; una del 02/12 choca con el cerrado."""
    ok(cliente.post("/api/labores", json=labor(est, tipo="disco", fecha="2026-12-01"), headers=est["h_dueno"]), 201)
    ok(cliente.post(f"/api/lotes/{est['lote']}/cerrar", json={"fecha": "2026-12-03"}, headers=est["h_encargado"]))
    rev = ok(cliente.post("/api/labores/revisar", json=labor(est, tipo="disco", fecha="2026-12-03"),
                          headers=est["h_dueno"]))
    assert rev["ciclo"]["nuevo"] is True
    r = cliente.post("/api/labores", json=labor(est, tipo="disco", fecha="2026-12-02"), headers=est["h_dueno"])
    assert (r.status_code, r.json()["codigo"], r.json()["campo"]) == (422, "ciclo_cerrado", "fecha")


@pytest.mark.parametrize("cuerpo", [[], "x", {"motivo": 1}, {"motivo": ["a"]}, {"motivo": "a\x00"}])
def test_anular_con_cuerpo_raro(cliente, est, cuerpo):
    l = ok(cliente.post("/api/labores", json=labor(est, tipo="disco"), headers=est["h_dueno"]), 201)
    r = cliente.post(f"/api/labores/{l['id']}/anular", json=cuerpo, headers=est["h_dueno"])
    error_legible(r)
    assert r.status_code == 422


def test_mensaje_403_del_precio_como_el_contrato(cliente, est):
    pendiente = crear_producto(cliente, est, "Pendiente 403", precio=None)
    r = cliente.post(f"/api/productos/{pendiente['producto_id']}/precio", json={"precio_usd": "5"},
                     headers=est["h_encargado"])
    assert (r.status_code, r.json()["mensaje"]) == (
        403, "Solo el dueño o quien ve los costos puede cambiar el precio de un producto.")


# Precio de referencia (RN-30; decisión del 13/12/2026) ------------------------------------------------------------

def test_el_precio_de_referencia_se_cambia_cuando_se_quiera_y_se_ve_en_la_lista(cliente, est):
    p = crear_producto(cliente, est, "Precio cambiable", precio="4")
    for precio in ("4.5", "5"):                                    # ya tiene precio: igual se cambia
        assert cliente.post(f"/api/productos/{p['producto_id']}/precio", json={"precio_usd": precio},
                            headers=est["h_dueno"]).status_code == 204
    lista = ok(cliente.get("/api/productos", headers=est["h_dueno"]))["productos"]
    fila = next(x for x in lista if x["producto_id"] == p["producto_id"])
    assert (fila["nombre"], fila["precio_usd"], fila["precio_pendiente"], fila["stock"]) == (
        "Precio cambiable", "5.0000", False, "0.000")


def test_el_encargado_sin_costos_ve_la_lista_sin_precios(cliente, est):
    crear_producto(cliente, est, "Sin precio a la vista", precio="4")
    lista = ok(cliente.get("/api/productos", headers=est["h_encargado"]))["productos"]
    fila = next(x for x in lista if x["nombre"] == "Sin precio a la vista")
    assert "precio_usd" not in fila and "precio_pendiente" not in fila


def test_la_lista_es_solo_del_establecimiento(cliente, est, admin):
    crear_producto(cliente, est, "Solo de este", precio="4")
    otro = {"dueno": crear_establecimiento(admin, "Otro lista")["dueno"]}
    h = con_cuenta(admin, otro["dueno"])
    assert all(x["nombre"] != "Solo de este" for x in ok(cliente.get("/api/productos", headers=h))["productos"])
