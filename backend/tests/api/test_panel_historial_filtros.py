"""API del panel: historial de cargas con filtros, GET /api/historial, /api/historial/personas y /api/labores/{id}
(contrato: docs/api-panel.md; RF-38, HU-19, RB-18, RB-25, RN-09, RNF-16)."""
import uuid
from datetime import date, datetime, timedelta
from itertools import product

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento, nuevo_telefono
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool, transaccion
from micampo.fechas import ZONA
from micampo.operaciones import combustible as comb
from micampo.operaciones import compras as com
from micampo.operaciones import desmontes as des
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones import silobolsas as sil
from micampo.operaciones.autoria import quien_cargo
from micampo.operaciones.campos import crear_lote
from micampo.operaciones.lluvias import anular_lluvia, cargar_lluvia
from micampo.panel.auth import VerificadorTokens

HOY = date(2026, 12, 4)
TODO = {"desde": "2026-10-01", "hasta": "2026-12-04"}
TIPOS = ("labor", "lluvia", "gasoil", "desmonte", "compra", "silobolsa")
DEL_LOTE = ("labor", "desmonte", "silobolsa")


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


@pytest.fixture(scope="module")
def cliente(pool):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 4, 10, 0, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


def cargar(conn, e, tipo, fecha, lote=None):
    """Una carga de cada tipo, con lo mínimo."""
    lote = lote or e["lote"]
    if tipo == "labor":
        return lab.cargar_labor(conn, lab.preparar_labor(
            hoy=HOY, lote_id=lote, tipo_labor="pulverizacion_mosquito", fecha=fecha, ha="10",
            insumos=[lab.preparar_insumo(0, e["glifo"], None, "l", "2")]))
    if tipo == "desmonte":
        return des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=lote, fecha=fecha, ha="1", importe="100", por="ha", moneda="USD"))
    if tipo == "gasoil":
        return comb.cargar_combustible(conn, comb.preparar_combustible(
            hoy=HOY, tipo="compra", fecha=fecha, litros="100", precio_litro="1.5", total=None, moneda="USD"))
    if tipo == "compra":
        return com.cargar_compra(conn, com.preparar_compra(
            hoy=HOY, fecha=fecha, moneda="USD", proveedor="Agro Sur",
            items=[com.preparar_item(0, e["glifo"], None, "50", "4")]))
    if tipo == "silobolsa":
        return sil.cargar_silobolsa(conn, sil.preparar_silobolsa(
            hoy=HOY, fecha=fecha, nombre=sil.nombre_sugerido(conn), cultivo_id=e["soja"], toneladas="120", lote_id=lote))
    return cargar_lluvia(conn, fecha, 12, HOY)


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Dos lotes; el dueño y el encargado cargaron cada tipo, en días distintos."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Panel historial filtros")
    e["h_dueno"] = con_cuenta(admin, e["dueno"])
    e["h_encargado"] = con_cuenta(admin, e["encargado"])
    e["soja"] = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        e["glifo"] = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        e["lote2"] = crear_lote(conn, e["campo"], "Lote 2", "50", "20")
    e["cargas"] = []                             # (tipo, id, fecha, quién, lote)
    dias = {"labor": date(2026, 11, 20), "lluvia": date(2026, 11, 22), "gasoil": date(2026, 11, 24),
            "desmonte": date(2026, 11, 10), "compra": date(2026, 11, 5), "silobolsa": date(2026, 11, 14)}
    for quien, lote, mas in (("dueno", e["lote"], 0), ("encargado", e["lote2"], 2)):
        with transaccion(pool, e[quien], e["est"], "panel" if quien == "dueno" else "bot") as conn:
            for tipo in TIPOS:
                dia = dias[tipo] + timedelta(days=mas)
                con_lote = lote if tipo in DEL_LOTE else None
                e["cargas"].append((tipo, str(cargar(conn, e, tipo, dia, lote)), dia, quien, con_lote))
    return e


def get(cliente, e, quien="h_dueno", ruta="/api/historial", **params):
    return cliente.get(ruta, params=params, headers=e[quien])


def ok(r, estado=200):
    assert r.status_code == estado, r.text
    return r.json() if r.content else None


def ids(cuerpo):
    return [c[c["tipo"]]["id"] for c in cuerpo["cargas"]]


def anular(cliente, e, tipo, id_, quien="h_dueno", motivo="Estaba repetida"):
    ruta = {"labor": "labores", "lluvia": "lluvias", "gasoil": "combustible", "desmonte": "desmontes",
            "compra": "compras", "silobolsa": "silobolsas"}[tipo]
    ok(cliente.post(f"/api/{ruta}/{id_}/anular", json={"motivo": motivo}, headers=e[quien]), 204)


def de(e, tipo, quien="dueno"):
    return next(c[1] for c in e["cargas"] if c[0] == tipo and c[3] == quien)


# Lista y filtros ----------------------------------------------------------------------------------------------------

def test_todas_las_cargas_de_la_mas_nueva_a_la_mas_vieja(cliente, est):
    cuerpo = ok(get(cliente, est, **TODO))
    assert (cuerpo["desde"], cuerpo["hasta"], cuerpo["total"], cuerpo["siguiente"]) == (
        "2026-10-01", "2026-12-04", 12, None)
    # El mismo día, primero la última cargada (el encargado cargó después que el dueño).
    esperado = [c for _n, c in sorted(enumerate(est["cargas"]), key=lambda x: (x[1][2], x[0]), reverse=True)]
    assert [(c["tipo"], c["fecha"]) for c in cuerpo["cargas"]] == [(c[0], c[2].isoformat()) for c in esperado]
    assert set(ids(cuerpo)) == {c[1] for c in est["cargas"]}
    assert all("anulacion" not in c for c in cuerpo["cargas"])


def test_sin_fechas_son_los_ultimos_30_dias(cliente, est):
    cuerpo = ok(get(cliente, est))
    assert (cuerpo["desde"], cuerpo["hasta"]) == ("2026-11-04", "2026-12-04")
    assert cuerpo["total"] == 12


@pytest.mark.parametrize("quien", ["h_dueno", "h_encargado"])
def test_cada_carga_trae_el_mismo_cuerpo_que_su_listado(cliente, est, quien):
    """Los mismos datos y los mismos permisos que cada listado (RB-18)."""
    cargas = ok(get(cliente, est, quien, **TODO))["cargas"]
    for tipo, ruta, clave in (("labor", "labores", "labores"), ("lluvia", "lluvias", "lluvias"),
                              ("gasoil", "combustible", "cargas"), ("desmonte", "desmontes", "desmontes"),
                              ("compra", "compras", "compras"), ("silobolsa", "silobolsas", "silobolsas")):
        listado = ok(get(cliente, est, quien, f"/api/{ruta}", **TODO))[clave]
        assert len(listado) == 2
        assert [c[tipo] for c in cargas if c["tipo"] == tipo] == listado


@pytest.mark.parametrize("tipo, quien, lote, rango", list(product(
    (None, *TIPOS), (None, "dueno", "encargado"), (None, "lote", "lote2"),
    (None, (date(2026, 11, 10), date(2026, 11, 22))))))
def test_los_filtros_se_combinan(cliente, est, tipo, quien, lote, rango):
    """Cada combinación da exactamente las cargas que cumplen todo. Con un lote entran sus labores y desmontes, las
    silobolsas que están ahí y las lluvias, que son del establecimiento; el gasoil y las compras no (decisión del 18/12/2026)."""
    params = dict(TODO)
    if tipo:
        params["tipo"] = tipo
    if quien:
        params["persona"] = str(est[quien])
    if lote:
        params["lote"] = str(est[lote])
    if rango:
        params |= {"desde": rango[0].isoformat(), "hasta": rango[1].isoformat()}
    esperado = {id_ for t, id_, dia, q, l in est["cargas"]
                if (not tipo or t == tipo) and (not quien or q == quien)
                and (not rango or rango[0] <= dia <= rango[1])
                and (not lote or l == est[lote] or t == "lluvia")}
    cuerpo = ok(get(cliente, est, **params))
    assert set(ids(cuerpo)) == esperado and cuerpo["total"] == len(esperado) == len(cuerpo["cargas"])


def test_filtro_por_costo_incompleto_para_la_alerta_de_inicio(cliente, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        urea = p.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd=None)
        incompleta = str(lab.cargar_labor(conn, lab.preparar_labor(
            hoy=HOY, lote_id=est["lote"], tipo_labor="fertilizacion", fecha=date(2026, 12, 1), ha="10",
            insumos=[lab.preparar_insumo(0, urea, None, "kg", "100")])))
    cargas = ok(get(cliente, est, ver="costo-incompleto", **TODO))["cargas"]
    assert incompleta in [c["labor"]["id"] for c in cargas]
    assert all(c["tipo"] == "labor" and c["labor"]["costos"]["costo_incompleto"] for c in cargas)
    listado = ok(get(cliente, est, ruta="/api/labores", **TODO))["labores"]
    assert len(cargas) == sum(x["costos"]["costo_incompleto"] for x in listado)
    r = get(cliente, est, "h_encargado", ver="costo-incompleto", **TODO)
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")


def test_el_panel_y_el_bot_dan_lo_mismo(cliente, est, pool):
    """«¿Quién cargó…?» del bot (quien_cargo) y el historial del panel: las mismas cargas, en el mismo orden."""
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        for tipo in (None, *TIPOS):
            bot = quien_cargo(conn, date(2026, 10, 1), HOY, tipo=tipo)
            panel = ok(get(cliente, est, **TODO, **({"tipo": tipo} if tipo else {})))["cargas"]
            assert [(str(a.id), a.quien, a.origen) for a in bot] == [
                (c[c["tipo"]]["id"], c[c["tipo"]]["creado_por"]["nombre"], c[c["tipo"]]["origen"]) for c in panel]


@pytest.mark.parametrize("params, mensaje, campo", [
    ({"tipo": "cosecha"}, "Ese tipo de carga no existe.", "tipo"),
    ({"persona": "juan"}, "Esa persona no existe.", "persona"),
    ({"lote": "el del fondo"}, "El lote no existe.", "lote"),
    ({"anuladas": "quizas"}, "Las anuladas van sin, con o solo.", "anuladas"),
    ({"ver": "cualquiera"}, "Ese filtro no existe.", "ver"),
    ({"desde": "2026-12-05", "hasta": "2026-12-01"}, "La fecha desde no puede ser posterior a la fecha hasta.",
     "desde"),
    ({"hasta": "2026-02-30"}, "Esa fecha no existe.", "hasta"),
    ({"limite": "0"}, "El límite tiene que ser un número entre 1 y 100.", "limite"),
    ({"limite": "101"}, "El límite tiene que ser un número entre 1 y 100.", "limite"),
    ({"limite": "x"}, "El límite tiene que ser un número entre 1 y 100.", "limite"),
    ({"cursor": "cualquiera"}, "Esa página no existe.", "cursor"),
    ({"cursor": "ñandú"}, "Esa página no existe.", "cursor"),
])
def test_errores_de_validacion(cliente, est, params, mensaje, campo):
    r = get(cliente, est, **params)
    assert (r.status_code, r.json()["mensaje"], r.json()["campo"]) == (422, mensaje, campo)


def test_sin_sesion(cliente):
    assert cliente.get("/api/historial").status_code == 401
    assert cliente.get("/api/historial/personas").status_code == 401


# Paginado -----------------------------------------------------------------------------------------------------------

def paginas(cliente, e, limite, entre=None, **params):
    """Recorre todas las páginas. `entre` corre después de la primera."""
    vistos, cursor, n = [], None, 0
    while True:
        cuerpo = ok(get(cliente, e, limite=limite, **params, **({"cursor": cursor} if cursor else {})))
        assert len(cuerpo["cargas"]) <= limite
        vistos += ids(cuerpo)
        cursor = cuerpo["siguiente"]
        n += 1
        if entre and n == 1:
            entre()
        if cursor is None:
            return vistos
        assert len(cuerpo["cargas"]) == limite
        assert n < 100


@pytest.fixture
def mismo_dia(est, pool):
    """Muchas cargas del mismo día y, dentro de cada transacción, de la misma hora exacta."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for _ in range(3):
            for tipo in TIPOS:
                cargar(conn, est, tipo, date(2026, 12, 1))
    return est


@pytest.mark.parametrize("limite", [1, 2, 3, 7, 29, 30, 100])
def test_el_paginado_no_repite_ni_saltea(cliente, mismo_dia, limite):
    todas = ids(ok(get(cliente, mismo_dia, limite=100, **TODO)))
    assert len(todas) == len(set(todas)) == 30
    assert paginas(cliente, mismo_dia, limite, **TODO) == todas


def test_el_paginado_respeta_los_filtros(cliente, mismo_dia):
    filtro = {**TODO, "tipo": "lluvia", "persona": str(mismo_dia["dueno"])}
    vistas = paginas(cliente, mismo_dia, 2, **filtro)
    assert len(vistas) == len(set(vistas)) == 4


def test_una_carga_o_una_anulacion_entre_paginas_no_repite_ni_saltea(cliente, mismo_dia, pool):
    """El bot puede cargar mientras se mira el historial: las páginas siguientes siguen desde la última vista."""
    antes = ids(ok(get(cliente, mismo_dia, limite=100, **TODO)))

    def entre():
        with transaccion(pool, mismo_dia["dueno"], mismo_dia["est"], "bot") as conn:
            cargar_lluvia(conn, date(2026, 12, 3), 5, HOY)
            anular_lluvia(conn, next(uuid.UUID(c[1]) for c in mismo_dia["cargas"] if c[0] == "lluvia"))
    vistas = paginas(cliente, mismo_dia, 4, entre, **TODO)
    anulada = next(c[1] for c in mismo_dia["cargas"] if c[0] == "lluvia")
    assert vistas == [i for i in antes if i != anulada]


# Anuladas (RF-38, RN-09) --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tipo", TIPOS)
def test_las_anuladas_con_quien_cuando_y_por_que(cliente, est, tipo):
    id_ = de(est, tipo, "encargado")
    anular(cliente, est, tipo, id_)
    assert id_ not in ids(ok(get(cliente, est, **TODO)))            # por defecto, solo lo vigente
    con = ok(get(cliente, est, anuladas="con", **TODO))
    assert con["total"] == 12
    solo = ok(get(cliente, est, anuladas="solo", **TODO))
    assert ids(solo) == [id_] and solo["total"] == 1
    [c] = solo["cargas"]
    a = c["anulacion"]
    assert (a["anulada_por"], a["origen"], a["motivo"]) == (
        {"id": str(est["dueno"]), "nombre": "Dueño"}, "panel", "Estaba repetida")
    assert datetime.fromisoformat(a["anulada_en"]).utcoffset() == timedelta(hours=-3)
    assert c[tipo]["puede_anular"] is False                          # ya está anulada
    assert c[tipo]["creado_por"]["nombre"] == "Encargado"
    assert sum("anulacion" in x for x in con["cargas"]) == 1


def test_una_anulacion_sin_motivo_y_por_el_bot(cliente, est, pool):
    """Deshacer por WhatsApp (RB-10): queda que fue por el bot y sin motivo."""
    with transaccion(pool, est["encargado"], est["est"], "bot") as conn:
        anular_lluvia(conn, uuid.UUID(de(est, "lluvia", "encargado")))
    [c] = ok(get(cliente, est, anuladas="solo", **TODO))["cargas"]
    assert (c["anulacion"]["anulada_por"]["nombre"], c["anulacion"]["origen"], c["anulacion"]["motivo"]) == (
        "Encargado", "bot", None)


def test_las_anuladas_se_combinan_con_los_demas_filtros(cliente, est):
    for tipo in ("labor", "gasoil"):
        anular(cliente, est, tipo, de(est, tipo, "encargado"))
    solo = {**TODO, "anuladas": "solo"}
    assert ids(ok(get(cliente, est, tipo="gasoil", **solo))) == [de(est, "gasoil", "encargado")]
    assert ids(ok(get(cliente, est, lote=str(est["lote2"]), **solo))) == [de(est, "labor", "encargado")]
    assert ids(ok(get(cliente, est, persona=str(est["dueno"]), **solo))) == []


# Lo que corrige el administrador (RF-42) ----------------------------------------------------------------------------

@pytest.fixture
def con_administrador(admin, app_url, est):
    import psycopg
    adm = admin.execute("insert into usuario (nombre, telefono_whatsapp, es_administrador) "
                        "values ('Equipo', %s, true) returning id", (nuevo_telefono(),)).fetchone()[0]
    with psycopg.connect(app_url) as conn:
        conn.execute("select app.fijar_contexto(%s, null, 'panel')", (adm,))
        conn.execute("select app.entrar_como_administrador(%s)", (est["est"],))
        est["lluvia_adm"] = str(cargar_lluvia(conn, date(2026, 12, 2), 7, HOY))
        anular_lluvia(conn, uuid.UUID(de(est, "lluvia")), "Corregida a pedido")
    return est


def test_lo_del_administrador_se_ve_y_se_filtra(cliente, con_administrador):
    e = con_administrador
    [c] = ok(get(cliente, e, persona="administrador", **TODO))["cargas"]
    assert (c["lluvia"]["id"], c["lluvia"]["creado_por"]["nombre"]) == (e["lluvia_adm"], "Administrador")
    [a] = ok(get(cliente, e, anuladas="solo", **TODO))["cargas"]
    assert (a["anulacion"]["anulada_por"]["nombre"], a["anulacion"]["origen"]) == ("Administrador", "administrador")
    assert "administrador" in [x["id"] for x in ok(get(cliente, e, ruta="/api/historial/personas"))["personas"]]


# Permisos (RB-18) ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("visibilidad", ["sin_costos", "costos", "todo"])
@pytest.mark.parametrize("params", [{"persona": "encargado"}, {"persona": "dueno"}, {"persona": "administrador"},
                                    {"anuladas": "con"}, {"anuladas": "solo"}])
def test_el_encargado_no_filtra_por_persona_ni_ve_anuladas(cliente, est, admin, params, visibilidad):
    """El «quién cargó qué» es del dueño, aunque el encargado vea los costos."""
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
    params = {k: str(est[v]) if v in ("encargado", "dueno") else v for k, v in params.items()}
    r = get(cliente, est, "h_encargado", **TODO, **params)
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")


def test_el_encargado_conserva_los_demas_filtros_y_no_ve_anuladas(cliente, est):
    anular(cliente, est, "labor", de(est, "labor"))
    cuerpo = ok(get(cliente, est, "h_encargado", **TODO))
    assert cuerpo["total"] == 11 and de(est, "labor") not in ids(cuerpo)
    assert all("anulacion" not in c for c in cuerpo["cargas"])
    assert ids(ok(get(cliente, est, "h_encargado", tipo="gasoil", **TODO))) == [
        de(est, "gasoil", "encargado"), de(est, "gasoil")]
    assert ok(get(cliente, est, "h_encargado", anuladas="sin", **TODO))["total"] == 11
    assert get(cliente, est, "h_encargado", ruta="/api/historial/personas").status_code == 403


def claves(x):
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in claves(v)}
    return {k for v in x for k in claves(v)} if isinstance(x, list) else set()


def test_el_encargado_sin_costos_no_recibe_importes(cliente, est, admin):
    prohibidas = {"costos", "costo_real", "costo", "costo_usd", "precio_unitario", "precio_unitario_usd", "total_usd",
                  "importe_total", "precio_litro", "moneda", "tipo_cambio", "monto_ars", "precio_promedio_usd"}
    assert not claves(ok(get(cliente, est, "h_encargado", **TODO))) & prohibidas
    assert not claves(ok(get(cliente, est, "h_encargado", f"/api/labores/{de(est, 'labor')}"))) & prohibidas
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert {"costos", "costo_usd", "total_usd"} <= claves(ok(get(cliente, est, "h_encargado", **TODO)))


# Aislamiento entre establecimientos (RNF-16) ------------------------------------------------------------------------

@pytest.fixture
def vecino(admin, pool, est):
    v = crear_establecimiento(admin, "Panel historial filtros vecino")
    v["h_dueno"] = con_cuenta(admin, v["dueno"])
    with transaccion(pool, v["dueno"], v["est"], "panel") as conn:
        v["lluvia"] = str(cargar_lluvia(conn, date(2026, 12, 1), 33, HOY))
    return v


def test_aislamiento_cada_uno_ve_solo_lo_suyo(cliente, est, vecino):
    assert ids(ok(get(cliente, vecino, **TODO))) == [vecino["lluvia"]]
    assert vecino["lluvia"] not in ids(ok(get(cliente, est, anuladas="con", **TODO)))


def test_aislamiento_un_lote_o_una_persona_ajenos_no_devuelven_nada(cliente, est, vecino):
    """Tampoco las lluvias propias: un lote ajeno se trata igual que uno que no existe."""
    for params in ({"lote": str(est["lote"])}, {"lote": str(uuid.uuid4())}, {"persona": str(est["dueno"])},
                   {"persona": str(est["encargado"])}, {"persona": str(uuid.uuid4())}):
        cuerpo = ok(get(cliente, vecino, anuladas="con", **TODO, **params))
        assert (cuerpo["cargas"], cuerpo["total"], cuerpo["siguiente"]) == ([], 0, None), params


def test_aislamiento_una_pagina_de_otro_establecimiento_no_muestra_nada_ajeno(cliente, est, vecino):
    cursor = ok(get(cliente, est, limite=1, **TODO))["siguiente"]
    assert set(ids(ok(get(cliente, vecino, cursor=cursor, **TODO)))) <= {vecino["lluvia"]}


def test_aislamiento_de_una_persona_que_esta_en_los_dos(cliente, est, vecino, admin, pool):
    """Un encargado de dos establecimientos: filtrar por él en uno no trae lo que cargó en el otro."""
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (est["encargado"], vecino["est"]))
    assert ok(get(cliente, vecino, persona=str(est["encargado"]), **TODO))["cargas"] == []


def test_aislamiento_de_una_labor_y_de_las_personas(cliente, est, vecino):
    r = get(cliente, vecino, ruta=f"/api/labores/{de(est, 'labor')}")
    assert r.status_code == 404
    personas = {x["id"] for x in ok(get(cliente, vecino, ruta="/api/historial/personas"))["personas"]}
    assert personas == {str(vecino["dueno"]), str(vecino["encargado"])}


# Personas y detalle de una labor ------------------------------------------------------------------------------------

def test_personas_del_establecimiento_tambien_las_dadas_de_baja(cliente, est, admin):
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["encargado"],))
    assert ok(get(cliente, est, ruta="/api/historial/personas"))["personas"] == [
        {"id": str(est["dueno"]), "nombre": "Dueño", "activa": True},
        {"id": str(est["encargado"]), "nombre": "Encargado", "activa": False}]
    # Lo que cargó sigue en el historial, con su nombre.
    cargas = ok(get(cliente, est, persona=str(est["encargado"]), **TODO))["cargas"]
    assert len(cargas) == 6 and {c[c["tipo"]]["creado_por"]["nombre"] for c in cargas} == {"Encargado"}


def test_una_labor_por_su_id_aunque_sea_vieja(cliente, est, pool):
    """El historial filtra fechas viejas: «Ver la labor» no puede depender de los últimos 30 días."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        vieja = cargar(conn, est, "labor", date(2026, 10, 2))
    for quien in ("h_dueno", "h_encargado"):
        cuerpo = ok(get(cliente, est, quien, f"/api/labores/{vieja}"))
        listado = ok(get(cliente, est, quien, "/api/labores", desde="2026-10-01", hasta="2026-10-31"))["labores"]
        assert [cuerpo["labor"]] == listado and cuerpo["anulacion"] is None


def test_una_labor_anulada_la_ve_solo_el_dueno(cliente, est):
    id_ = de(est, "labor", "encargado")
    anular(cliente, est, "labor", id_)
    cuerpo = ok(get(cliente, est, ruta=f"/api/labores/{id_}"))
    assert (cuerpo["anulacion"]["motivo"], cuerpo["labor"]["puede_anular"]) == ("Estaba repetida", False)
    r = get(cliente, est, "h_encargado", f"/api/labores/{id_}")
    assert (r.status_code, r.json()["mensaje"]) == (404, "La labor no existe o ya está anulada.")
    assert get(cliente, est, ruta="/api/labores/no-es-un-id").status_code == 404
