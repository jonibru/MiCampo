"""API del panel: sesión y lluvias (docs/api-panel.md; RF-35, RN-09, RNF-16, RB-18)."""
import time
import uuid
from datetime import datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from db.helpers import crear_establecimiento, nuevo_telefono
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
from micampo.panel.auth import VerificadorTokens

EMISOR = "http://supabase.test/auth/v1"
SECRETO = "secreto-de-prueba-hs256-con-largo-suficiente"
CLAVE = ec.generate_private_key(ec.SECP256R1())


def token(auth_id, *, clave=CLAVE, alg="ES256", vence=3600, aud="authenticated", iss=EMISOR, kid=None, **extra):
    datos = {"sub": str(auth_id), "aud": aud, "iss": iss, "exp": int(time.time()) + vence, "role": "authenticated",
             **extra}
    return jwt.encode({k: v for k, v in datos.items() if v is not None}, clave, algorithm=alg,
                      headers={"kid": kid} if kid else None)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture(scope="module")
def cliente(pool):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app) as c:
        yield c


def dar_cuenta(admin, usuario):
    """Le da una cuenta (nueva) de Supabase Auth al usuario. Devuelve su id."""
    auth = uuid.uuid4()
    admin.execute("insert into auth.users (id) values (%s)", (auth,))
    admin.execute("update usuario set auth_user_id = %s where id = %s", (auth, usuario))
    return auth


def con_cuenta(admin, usuario):
    """Le da una cuenta de Supabase Auth al usuario y devuelve los encabezados del panel."""
    return {"Authorization": f"Bearer {token(dar_cuenta(admin, usuario))}"}


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Panel lluvias")
    datos["h_dueno"] = con_cuenta(admin, datos["dueno"])
    datos["h_encargado"] = con_cuenta(admin, datos["encargado"])
    return datos


def cargar(cliente, h, fecha, mm):
    r = cliente.post("/api/lluvias", json={"fecha": fecha, "mm": mm}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


# Sesión ---------------------------------------------------------------------------------------------------------

def test_yo(cliente, est):
    r = cliente.get("/api/yo", headers=est["h_dueno"])
    assert r.status_code == 200
    assert r.json() == {
        "usuario": {"id": str(est["dueno"]), "nombre": "Dueño"},
        "establecimiento": {"id": str(est["est"]), "nombre": "Panel lluvias"},
        "rol": "dueno", "visibilidad": "todo", "es_administrador": False, "muestra_iva": False,
        "telefono_por_verificar": None,
        "establecimientos": [{"id": str(est["est"]), "nombre": "Panel lluvias", "rol": "dueno"}],
    }
    yo = cliente.get("/api/yo", headers=est["h_encargado"]).json()
    assert (yo["rol"], yo["visibilidad"]) == ("encargado", "sin_costos")


def test_yo_con_la_marca_de_administrador(cliente, admin, est):
    admin.execute("update usuario set es_administrador = true where id = %s", (est["dueno"],))
    try:
        assert cliente.get("/api/yo", headers=est["h_dueno"]).json()["es_administrador"] is True
    finally:
        admin.execute("update usuario set es_administrador = false where id = %s", (est["dueno"],))


@pytest.mark.parametrize("encabezados", [
    {},
    {"Authorization": "Bearer"},
    {"Authorization": "Bearer basura"},
    {"Authorization": "Basic dXN1YXJpbzpjbGF2ZQ=="},
])
def test_sin_token_valido_no_entra(cliente, encabezados):
    r = cliente.get("/api/yo", headers=encabezados)
    assert r.status_code == 401
    assert r.json()["error"] == "sin_sesion"


@pytest.mark.parametrize("cambio", [
    {"vence": -60},                                                        # vencido
    {"aud": "anon"},                                                       # otra audiencia
    {"iss": "http://otro.test/auth/v1"},                                   # otro proyecto
    {"clave": ec.generate_private_key(ec.SECP256R1())},                    # firmado con otra clave
    {"alg": "HS256", "clave": "otro-secreto-que-no-es-el-del-proyecto-xx"},
    {"vence": None},                                                       # sin vencimiento
])
def test_tokens_que_no_sirven(cliente, admin, est, cambio):
    auth = dar_cuenta(admin, est["dueno"])
    exp = cambio.pop("vence", 3600)
    if exp is None:
        t = jwt.encode({"sub": str(auth), "aud": "authenticated", "iss": EMISOR}, CLAVE, algorithm="ES256")
    else:
        t = token(auth, vence=exp, **cambio)
    assert cliente.get("/api/yo", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_un_token_hs256_con_el_secreto_del_proyecto_sirve(cliente, admin, est):
    auth = dar_cuenta(admin, est["dueno"])
    t = token(auth, alg="HS256", clave=SECRETO)
    assert cliente.get("/api/yo", headers={"Authorization": f"Bearer {t}"}).status_code == 200


def test_un_token_sin_firma_no_entra(cliente, admin, est):
    auth = dar_cuenta(admin, est["dueno"])
    t = jwt.encode({"sub": str(auth), "aud": "authenticated", "iss": EMISOR, "exp": int(time.time()) + 60},
                   None, algorithm="none")
    assert cliente.get("/api/yo", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_una_cuenta_sin_usuario_de_mi_campo(cliente):
    r = cliente.get("/api/yo", headers={"Authorization": f"Bearer {token(uuid.uuid4())}"})
    assert (r.status_code, r.json()["error"]) == (403, "sin_acceso")


def test_un_usuario_dado_de_baja_o_sin_membresia_no_entra(cliente, admin, est):
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["encargado"],))
    r = cliente.get("/api/lluvias", headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_acceso")
    admin.execute("update usuario set activo = false where id = %s", (est["dueno"],))
    assert cliente.get("/api/yo", headers=est["h_dueno"]).status_code == 403


def test_con_varias_membresias_entra_al_ultimo_establecimiento_usado(cliente, admin, est):
    otro = crear_establecimiento(admin, "AAA primero por nombre")
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (est["dueno"], otro["est"]))
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (est["est"], est["dueno"]))
    assert cliente.get("/api/yo", headers=est["h_dueno"]).json()["establecimiento"]["id"] == str(est["est"])
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (otro["est"], est["dueno"]))
    yo = cliente.get("/api/yo", headers=est["h_dueno"]).json()
    assert (yo["establecimiento"]["id"], yo["rol"]) == (str(otro["est"]), "encargado")


def test_el_panel_no_elige_el_establecimiento(cliente, admin, est):
    """RNF-16: un usuario común que manda X-Establecimiento-Id de otro establecimiento sigue en el suyo."""
    otro = crear_establecimiento(admin, "Panel ajeno")
    cargar(cliente, con_cuenta(admin, otro["dueno"]), "2026-12-01", "77")
    h = {**est["h_dueno"], "X-Establecimiento-Id": str(otro["est"])}
    assert cliente.get("/api/yo", headers=h).json()["establecimiento"]["id"] == str(est["est"])
    assert cliente.get("/api/lluvias", headers=h).json()["lluvias"] == []


# Lluvias --------------------------------------------------------------------------------------------------------

def test_cargar_y_listar(cliente, est):
    primera = cargar(cliente, est["h_dueno"], "2026-12-01", "12,5")
    segunda = cargar(cliente, est["h_encargado"], "2026-12-02", "25")
    cargar(cliente, est["h_dueno"], "2026-10-01", "9")                    # fuera de los últimos 30 días
    assert segunda["mm"] == "25.0" and segunda["origen"] == "panel" and segunda["puede_anular"] is True
    assert segunda["creado_por"] == {"id": str(est["encargado"]), "nombre": "Encargado"}
    assert segunda["creado_en"].endswith("-03:00")
    r = cliente.get("/api/lluvias", headers=est["h_dueno"]).json()
    assert (r["desde"], r["hasta"], r["total_mm"]) == ("2026-11-03", "2026-12-03", "37.5")
    assert [(l["id"], l["fecha"], l["mm"]) for l in r["lluvias"]] == [
        (segunda["id"], "2026-12-02", "25.0"), (primera["id"], "2026-12-01", "12.5")]
    # El encargado ve todas, pero solo puede anular las suyas.
    r = cliente.get("/api/lluvias?desde=2026-10-01&hasta=2026-12-31", headers=est["h_encargado"]).json()
    assert [(l["fecha"], l["puede_anular"]) for l in r["lluvias"]] == [
        ("2026-12-02", True), ("2026-12-01", False), ("2026-10-01", False)]
    assert r["total_mm"] == "46.5"


def test_lista_vacia(cliente, est):
    r = cliente.get("/api/lluvias?desde=2026-12-01&hasta=2026-12-01", headers=est["h_dueno"]).json()
    assert r == {"desde": "2026-12-01", "hasta": "2026-12-01", "total_mm": "0.0", "dias": [], "zonas_por_dia": {}, "por_zonas": [],
                 "comparacion_zonas": {"general_mm": None, "zonas": []}, "lluvias": []}


@pytest.mark.parametrize("consulta, campo", [
    ("desde=2026-12-05&hasta=2026-12-01", "desde"),
    ("desde=ayer", "desde"),
    ("hasta=2026-02-30", "hasta"),
    ("desde=20261201", "desde"),
])
def test_fechas_de_la_lista_invalidas(cliente, est, consulta, campo):
    r = cliente.get(f"/api/lluvias?{consulta}", headers=est["h_dueno"])
    assert (r.status_code, r.json()["error"], r.json()["campo"]) == (422, "validacion", campo)


def test_revisar_avisa_sin_frenar_y_no_escribe(cliente, admin, est):
    r = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-02", "mm": "25"}, headers=est["h_dueno"])
    assert r.json() == {"fecha": "2026-12-02", "mm": "25.0", "avisos": []}
    cargar(cliente, est["h_dueno"], "2026-12-02", "20")
    r = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-02", "mm": "5,25"}, headers=est["h_encargado"])
    assert r.json() == {"fecha": "2026-12-02", "mm": "5.3", "avisos": ["Ojo: ese día ya hay 20 mm cargados."]}
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


@pytest.mark.parametrize("cuerpo, campo, mensaje", [
    ({"fecha": "2026-12-04", "mm": "10"}, "fecha", "La fecha de la lluvia no puede ser futura."),
    ({"fecha": "2026-12-02", "mm": "-1"}, "mm", "Los mm no pueden ser negativos."),
    ({"fecha": "2026-12-02", "mm": "1000,1"}, "mm", "No puede haber más de 1000 mm en una lluvia."),
    ({"fecha": "2026-12-02", "mm": "mucho"}, "mm", "Los mm tienen que ser un número."),
    ({"fecha": "2026-12-02", "mm": "NaN"}, "mm", "Los mm tienen que ser un número."),
    ({"fecha": "2026-12-02", "mm": 12.5}, "mm", "Los mm tienen que ir como texto, por ejemplo \"12.5\"."),
    ({"fecha": "2026-12-02", "mm": "  "}, "mm", "Faltan los mm."),
    ({"fecha": "2026-12-02"}, "mm", "Faltan los mm."),
    ({"mm": "10"}, "fecha", "Falta la fecha."),
    ({"fecha": "2/12/2026", "mm": "10"}, "fecha", "La fecha tiene que ser AAAA-MM-DD."),
    ({"fecha": "2026-02-30", "mm": "10"}, "fecha", "Esa fecha no existe."),
    ([1, 2], None, "El pedido no es válido."),
])
@pytest.mark.parametrize("ruta", ["/api/lluvias/revisar", "/api/lluvias"])
def test_validaciones(cliente, admin, est, ruta, cuerpo, campo, mensaje):
    r = cliente.post(ruta, json=cuerpo, headers=est["h_dueno"])
    assert r.status_code == 422
    assert r.json() == {"error": "validacion", "mensaje": mensaje, "campo": campo}
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0


def test_un_cuerpo_que_no_es_json(cliente, est):
    r = cliente.post("/api/lluvias", content=b"{no es json", headers={**est["h_dueno"], "Content-Type": "application/json"})
    assert (r.status_code, r.json()["error"]) == (422, "validacion")


def test_guardar_queda_con_origen_panel_y_auditado(cliente, admin, est):
    lluvia = cargar(cliente, est["h_encargado"], "2026-12-03", "3")
    assert admin.execute("select origen, creado_por, mensaje_id from lluvia where id = %s",
                         (lluvia["id"],)).fetchone() == ("panel", est["encargado"], None)
    assert admin.execute("select origen, usuario_id from auditoria where registro_id = %s and accion = 'insert'",
                         (lluvia["id"],)).fetchone() == ("panel", est["encargado"])


def test_anular(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": "Estaba repetida"}, headers=est["h_dueno"])
    assert (r.status_code, r.content) == (204, b"")
    assert admin.execute("select anulada_por, motivo_anulacion from lluvia where id = %s",
                         (lluvia["id"],)).fetchone() == (est["dueno"], "Estaba repetida")
    assert cliente.get("/api/lluvias", headers=est["h_dueno"]).json()["lluvias"] == []
    # Ya anulada: 404.
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", headers=est["h_dueno"])
    assert (r.status_code, r.json()["error"]) == (404, "no_existe")


@pytest.mark.parametrize("cuerpo", [None, {}, {"motivo": None}, {"motivo": "   "}, {"motivo": "​"}])
def test_anular_sin_motivo_lo_deja_nulo(cliente, admin, est, cuerpo):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json=cuerpo, headers=est["h_dueno"])
    assert r.status_code == 204
    assert admin.execute("select motivo_anulacion from lluvia where id = %s", (lluvia["id"],)).fetchone()[0] is None


def test_el_encargado_no_anula_una_ajena(cliente, admin, est):
    del_dueno = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{del_dueno['id']}/anular", json={"motivo": "no"}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")
    assert admin.execute("select anulada_en from lluvia where id = %s", (del_dueno["id"],)).fetchone()[0] is None
    suya = cargar(cliente, est["h_encargado"], "2026-12-02", "4")
    assert cliente.post(f"/api/lluvias/{suya['id']}/anular", headers=est["h_encargado"]).status_code == 204


@pytest.mark.parametrize("lluvia_id", ["no-es-un-id", str(uuid.uuid4())])
def test_anular_algo_que_no_existe(cliente, est, lluvia_id):
    r = cliente.post(f"/api/lluvias/{lluvia_id}/anular", headers=est["h_dueno"])
    assert (r.status_code, r.json()["error"]) == (404, "no_existe")


def test_aislamiento_entre_establecimientos(cliente, admin, est):
    """RNF-16: otro establecimiento no ve, no suma, no revisa contra ni anula las lluvias de este."""
    otro = crear_establecimiento(admin, "Panel vecino")
    h_otro = con_cuenta(admin, otro["dueno"])
    mia = cargar(cliente, est["h_dueno"], "2026-12-01", "50")
    r = cliente.get("/api/lluvias", headers=h_otro).json()
    assert (r["lluvias"], r["total_mm"]) == ([], "0.0")
    assert cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": "1"},
                        headers=h_otro).json()["avisos"] == []
    r = cliente.post(f"/api/lluvias/{mia['id']}/anular", headers=h_otro)
    assert (r.status_code, r.json()["error"]) == (404, "no_existe")
    assert admin.execute("select anulada_en from lluvia where id = %s", (mia["id"],)).fetchone()[0] is None


def test_lo_que_cargo_el_administrador_figura_como_administrador(cliente, admin, est):
    """Decisión del equipo (3/12/2026): el dueño ve "Administrador", no el nombre ni un nulo."""
    ajeno = admin.execute("insert into usuario (nombre, telefono_whatsapp) values ('Admin', %s) returning id",
                          (nuevo_telefono(),)).fetchone()[0]
    admin.execute("insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) "
                  "values (%s, '2026-12-01', 1, %s, 'administrador')", (est["est"], ajeno))
    [lluvia] = cliente.get("/api/lluvias", headers=est["h_dueno"]).json()["lluvias"]
    assert lluvia["creado_por"] == {"id": str(ajeno), "nombre": "Administrador"}
    assert lluvia["origen"] == "administrador"


def test_el_nombre_de_alguien_que_no_se_ve_viaja_nulo(cliente, admin, est):
    """Una persona que ya no es miembro (RLS no la muestra): nombre nulo, nunca inventado."""
    ex = admin.execute("insert into usuario (nombre, telefono_whatsapp) values ('Ex encargado', %s) returning id",
                       (nuevo_telefono(),)).fetchone()[0]
    admin.execute("insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) "
                  "values (%s, '2026-12-01', 1, %s, 'panel')", (est["est"], ex))
    [lluvia] = cliente.get("/api/lluvias", headers=est["h_dueno"]).json()["lluvias"]
    assert lluvia["creado_por"] == {"id": str(ex), "nombre": None}


def test_sin_token_da_401_aunque_el_cuerpo_este_roto(cliente):
    r = cliente.post("/api/lluvias", content=b"{roto", headers={"Content-Type": "application/json"})
    assert (r.status_code, r.json()["error"]) == (401, "sin_sesion")


def test_si_supabase_no_responde_es_503_y_no_sesion_vencida(pool):
    """El JWKS caído es una falla del servicio: no se le dice a la persona que se le venció la sesión."""
    verificador = VerificadorTokens(supabase_url="http://127.0.0.1:9")      # puerto cerrado
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador)
    with TestClient(app) as c:
        t = token(uuid.uuid4(), iss="http://127.0.0.1:9/auth/v1", kid="clave-1")
        r = c.get("/api/yo", headers={"Authorization": f"Bearer {t}"})
    assert (r.status_code, r.json()["error"]) == (503, "no_disponible")


@pytest.mark.parametrize("mm, esperado", [("-0", "0.0"), ("-0,0", "0.0")])
def test_menos_cero_se_muestra_y_guarda_como_cero(cliente, est, mm, esperado):
    assert cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": mm},
                        headers=est["h_dueno"]).json()["mm"] == esperado


def test_un_negativo_chico_es_negativo(cliente, est):
    r = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": "-0,04"}, headers=est["h_dueno"])
    assert r.json() == {"error": "validacion", "mensaje": "Los mm no pueden ser negativos.", "campo": "mm"}


@pytest.mark.parametrize("ruta", ["/api/lluvias", "/api/lluvias/00000000-0000-0000-0000-000000000000/anular"])
def test_cors_deja_cargar_desde_el_panel_con_la_clave_contra_duplicados(pool, ruta):
    """El panel vive en otra dirección y manda Idempotency-Key en cada carga: el navegador pregunta antes (preflight)
    y, si el encabezado no está permitido, no manda el pedido."""
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=VerificadorTokens(), origenes_panel=["https://panel.test"])
    with TestClient(app) as c:
        r = c.options(ruta, headers={
            "Origin": "https://panel.test", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type, idempotency-key"})
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == "https://panel.test"
        assert "idempotency-key" in r.headers["access-control-allow-headers"].lower()
        otro = c.options(ruta, headers={"Origin": "https://otro.test", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in otro.headers
