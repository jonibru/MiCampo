"""Casos borde de la API del panel: tokens, sesión, datos raros y anulaciones (docs/api-panel.md; RF-35, RF-42,
RN-09, RNF-16, RB-18).

Los errores que encontraron estos tests ya están arreglados; el que sigue marcado xfail(strict=True) espera una decisión del equipo.
"""
import threading
import time
import uuid
from datetime import datetime, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.db import crear_pool
from micampo.fechas import ZONA
from micampo.panel.auth import VerificadorTokens

EMISOR = "http://supabase.test/auth/v1"
SECRETO = "secreto-de-prueba-hs256-con-largo-suficiente"
CLAVE = ec.generate_private_key(ec.SECP256R1())
PEM_PUBLICA = CLAVE.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def token(auth_id, *, clave=CLAVE, alg="ES256", vence=3600, aud="authenticated", iss=EMISOR, headers=None, **extra):
    datos = {"sub": str(auth_id) if auth_id is not None else None, "aud": aud, "iss": iss,
             "exp": int(time.time()) + vence if vence is not None else None, "role": "authenticated", **extra}
    return jwt.encode({k: v for k, v in datos.items() if v is not None}, clave, algorithm=alg, headers=headers)


def _app(pool, reloj, verificador=None):
    verificador = verificador or VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(),
                                                   emisor=EMISOR)
    return crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                     verificador=verificador, reloj=reloj)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url, maximo=8)
    yield p
    p.close()


@pytest.fixture(scope="module")
def cliente(pool):
    app = _app(pool, lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def dar_cuenta(admin, usuario):
    auth = uuid.uuid4()
    admin.execute("insert into auth.users (id) values (%s)", (auth,))
    admin.execute("update usuario set auth_user_id = %s where id = %s", (auth, usuario))
    return auth


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "Bordes panel")
    datos["auth_dueno"] = dar_cuenta(admin, datos["dueno"])
    datos["auth_encargado"] = dar_cuenta(admin, datos["encargado"])
    datos["h_dueno"] = bearer(token(datos["auth_dueno"]))
    datos["h_encargado"] = bearer(token(datos["auth_encargado"]))
    return datos


def cargar(cliente, h, fecha, mm):
    r = cliente.post("/api/lluvias", json={"fecha": fecha, "mm": mm}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def cantidad_lluvias(admin, est_id):
    return admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est_id,)).fetchone()[0]


# Tokens ---------------------------------------------------------------------------------------------------------

def test_hs256_firmado_con_la_clave_publica_como_secreto_no_entra(cliente, est):
    """Confusión de algoritmos: el token elige HS256 y usa la clave pública (que es pública) como secreto."""
    # PyJWT se niega a firmar HS256 con un PEM; se arma a mano.
    import base64
    import hashlib
    import hmac
    import json

    def b64(b):
        return base64.urlsafe_b64encode(b).rstrip(b"=")
    cabeza = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    cuerpo = b64(json.dumps({"sub": str(est["auth_dueno"]), "aud": "authenticated", "iss": EMISOR,
                             "exp": int(time.time()) + 60}).encode())
    firma = b64(hmac.new(PEM_PUBLICA, cabeza + b"." + cuerpo, hashlib.sha256).digest())
    t = (cabeza + b"." + cuerpo + b"." + firma).decode()
    assert cliente.get("/api/yo", headers=bearer(t)).status_code == 401


def test_hs256_sin_secreto_configurado_no_entra(pool, est):
    """Si el proyecto no tiene secreto HS256, un token HS256 (con cualquier secreto) no sirve."""
    verificador = VerificadorTokens(clave_publica=CLAVE.public_key(), emisor=EMISOR)
    with TestClient(_app(pool, lambda: datetime.now(ZONA), verificador), raise_server_exceptions=False) as c:
        for secreto in ["x", SECRETO]:
            t = token(est["auth_dueno"], alg="HS256", clave=secreto)
            assert c.get("/api/yo", headers=bearer(t)).status_code == 401


@pytest.mark.parametrize("alg", ["none", "None", "NONE", "nOnE"])
def test_alg_none_en_cualquier_forma_no_entra(cliente, est, alg):
    import base64
    import json

    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    t = b64({"alg": alg, "typ": "JWT"}) + "." + b64(
        {"sub": str(est["auth_dueno"]), "aud": "authenticated", "iss": EMISOR, "exp": int(time.time()) + 60}) + "."
    assert cliente.get("/api/yo", headers=bearer(t)).status_code == 401


def test_cambiar_el_alg_del_encabezado_a_rs256_no_entra(cliente, est):
    t = token(est["auth_dueno"])
    cabeza, cuerpo, firma = t.split(".")
    import base64
    import json
    nueva = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    assert cliente.get("/api/yo", headers=bearer(f"{nueva}.{cuerpo}.{firma}")).status_code == 401


def test_rs256_con_una_clave_rsa_ajena_no_entra(cliente, est):
    rsa_ajena = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], clave=rsa_ajena, alg="RS256"))
                       ).status_code == 401


@pytest.mark.parametrize("alg", ["ES384", "HS512", "PS256", "EdDSA"])
def test_algoritmos_no_previstos_no_entran(cliente, est, alg):
    clave = {"ES384": ec.generate_private_key(ec.SECP384R1()), "HS512": SECRETO,
             "PS256": rsa.generate_private_key(public_exponent=65537, key_size=2048)}.get(alg)
    if clave is None:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        clave = ed25519.Ed25519PrivateKey.generate()
    assert cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], clave=clave, alg=alg))).status_code == 401


@pytest.mark.parametrize("kid", ["../../etc/passwd", "x" * 5000, "", "' or 1=1 --"])
def test_kid_raro_con_firma_valida_no_rompe(cliente, est, kid):
    """Con clave fija el kid no se usa: la firma válida entra y un kid raro no provoca un 500."""
    r = cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], headers={"kid": kid})))
    assert r.status_code == 200


@pytest.mark.parametrize("sub", ["admin", "", "00000000-0000-0000-0000-00000000000g", 123, ["x"], {"a": 1}])
def test_sub_que_no_es_uuid(cliente, sub):
    t = jwt.encode({"sub": sub, "aud": "authenticated", "iss": EMISOR, "exp": int(time.time()) + 60}, CLAVE,
                   algorithm="ES256")
    r = cliente.get("/api/yo", headers=bearer(t))
    assert (r.status_code, r.json()["error"]) == (401, "sin_sesion")


def test_sub_ausente(cliente):
    t = jwt.encode({"aud": "authenticated", "iss": EMISOR, "exp": int(time.time()) + 60}, CLAVE, algorithm="ES256")
    assert cliente.get("/api/yo", headers=bearer(t)).status_code == 401


def test_sin_aud_no_entra(cliente, est):
    assert cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], aud=None))).status_code == 401


def test_sin_iss_no_entra_si_se_conoce_el_emisor(cliente, est):
    assert cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], iss=None))).status_code == 401


@pytest.mark.parametrize("aud, estado", [
    (["authenticated"], 200),
    (["anon", "authenticated"], 200),        # PyJWT acepta si la audiencia está en la lista (como el estándar)
    (["anon"], 401),
    ([], 401),
    ("Authenticated", 401),
    ("authenticated ", 401),
])
def test_aud_como_lista_o_con_variantes(cliente, est, aud, estado):
    assert cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], aud=aud))).status_code == estado


def test_nbf_en_el_futuro_no_entra(cliente, est):
    t = token(est["auth_dueno"], nbf=int(time.time()) + 3600)
    assert cliente.get("/api/yo", headers=bearer(t)).status_code == 401


def test_vencido_hace_mas_que_el_margen_no_entra(cliente, est):
    assert cliente.get("/api/yo", headers=bearer(token(est["auth_dueno"], vence=-11))).status_code == 401


def test_token_de_una_cuenta_cuyo_usuario_cambio_de_cuenta(cliente, admin, est):
    """Si al usuario se le asigna otra cuenta de Auth, el token de la cuenta vieja deja de servir."""
    viejo = est["h_dueno"]
    dar_cuenta(admin, est["dueno"])
    r = cliente.get("/api/yo", headers=viejo)
    assert (r.status_code, r.json()["error"]) == (403, "sin_acceso")


@pytest.mark.parametrize("valor, estado", [
    ("bearer {t}", 200),
    ("BEARER {t}", 200),
    ("Bearer    {t}   ", 200),
    ("Bearer {t} {t}", 401),
    ("Bearer {t},{t}", 401),
    ("Bearer\t{t}", 401),
    ("Token {t}", 401),
    ("{t}", 401),
    ("Bearer  ", 401),
])
def test_encabezado_authorization_con_variantes(cliente, est, valor, estado):
    t = token(est["auth_dueno"])
    r = cliente.get("/api/yo", headers={"Authorization": valor.format(t=t)})
    assert r.status_code == estado
    if estado == 401:
        assert r.json()["error"] == "sin_sesion"


def test_token_en_la_url_no_sirve(cliente, est):
    t = token(est["auth_dueno"])
    assert cliente.get(f"/api/yo?access_token={t}").status_code == 401


def test_token_enorme_no_rompe(cliente):
    assert cliente.get("/api/yo", headers=bearer("a" * 200_000)).status_code in (401, 431)


# Sesión ---------------------------------------------------------------------------------------------------------

def test_ultimo_establecimiento_con_membresia_inactiva_entra_al_activo(cliente, admin, est):
    viejo = crear_establecimiento(admin, "AAA dado de baja")
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol, activa) values (%s, %s, 'dueno', false)",
                  (est["encargado"], viejo["est"]))
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (viejo["est"], est["encargado"]))
    yo = cliente.get("/api/yo", headers=est["h_encargado"]).json()
    assert (yo["establecimiento"]["id"], yo["rol"]) == (str(est["est"]), "encargado")
    cargar(cliente, est["h_encargado"], "2026-12-01", "4")
    assert cantidad_lluvias(admin, viejo["est"]) == 0


def test_ultimo_establecimiento_ajeno_no_da_acceso(cliente, admin, est):
    ajeno = crear_establecimiento(admin, "AAA ajeno")
    admin.execute("insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) "
                  "values (%s, '2026-12-01', 66, %s, 'panel')", (ajeno["est"], ajeno["dueno"]))
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (ajeno["est"], est["dueno"]))
    assert cliente.get("/api/yo", headers=est["h_dueno"]).json()["establecimiento"]["id"] == str(est["est"])
    r = cliente.get("/api/lluvias?desde=2026-01-01", headers=est["h_dueno"]).json()
    assert r["lluvias"] == [] and r["total_mm"] == "0.0"


def test_varias_membresias_todas_inactivas(cliente, admin, est):
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["dueno"],))
    r = cliente.get("/api/lluvias", headers=est["h_dueno"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_acceso")


def test_baja_de_la_membresia_corta_el_acceso_con_el_mismo_token(cliente, admin, est):
    assert cliente.get("/api/yo", headers=est["h_encargado"]).status_code == 200
    admin.execute("update membresia set activa = false where usuario_id = %s", (est["encargado"],))
    r = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "3"}, headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_acceso")
    assert cantidad_lluvias(admin, est["est"]) == 0


def test_visibilidad_del_encargado_sigue_lo_que_eligio_el_dueno(cliente, admin, est):
    """RB-18 / HU-08: el panel recibe la visibilidad real, no una fija."""
    for v in ["costos", "todo", "sin_costos"]:
        admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (v, est["est"]))
        assert cliente.get("/api/yo", headers=est["h_encargado"]).json()["visibilidad"] == v
    # Al dueño no le cambia.
    assert cliente.get("/api/yo", headers=est["h_dueno"]).json()["visibilidad"] == "todo"


def test_administrador_dado_de_baja_no_entra(cliente, admin, est):
    admin.execute("update usuario set es_administrador = true, activo = false where id = %s", (est["dueno"],))
    r = cliente.get("/api/yo", headers=est["h_dueno"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_acceso")


def test_administrador_con_membresia_que_pide_otro_establecimiento_sigue_en_el_suyo(cliente, admin, est):
    """RNF-16: la entrada del administrador por X-Establecimiento-Id todavía no existe; mandar el encabezado no
    lo cambia de establecimiento ni lo deja en modo administrador."""
    otro = crear_establecimiento(admin, "Ajeno para el admin")
    admin.execute("insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) "
                  "values (%s, '2026-12-01', 55, %s, 'panel')", (otro["est"], otro["dueno"]))
    admin.execute("update usuario set es_administrador = true where id = %s", (est["encargado"],))
    try:
        h = {**est["h_encargado"], "X-Establecimiento-Id": str(otro["est"])}
        yo = cliente.get("/api/yo", headers=h).json()
        assert (yo["establecimiento"]["id"], yo["rol"], yo["visibilidad"]) == (str(est["est"]), "encargado", "sin_costos")
        assert cliente.get("/api/lluvias", headers=h).json()["lluvias"] == []
        lluvia = cargar(cliente, h, "2026-12-02", "1")
        assert lluvia["origen"] == "panel"
        assert cantidad_lluvias(admin, otro["est"]) == 1
    finally:
        admin.execute("update usuario set es_administrador = false where id = %s", (est["encargado"],))


def test_el_cuerpo_no_elige_establecimiento_ni_autor_ni_origen(cliente, admin, est):
    otro = crear_establecimiento(admin, "Ajeno por el cuerpo")
    r = cliente.post("/api/lluvias", headers=est["h_encargado"], json={
        "fecha": "2026-12-01", "mm": "8", "establecimiento_id": str(otro["est"]), "creado_por": str(otro["dueno"]),
        "origen": "administrador", "mensaje_id": str(uuid.uuid4()), "id": str(uuid.uuid4())})
    assert r.status_code == 201
    fila = admin.execute("select establecimiento_id, creado_por, origen, mensaje_id from lluvia where id = %s",
                         (r.json()["id"],)).fetchone()
    assert fila == (est["est"], est["encargado"], "panel", None)
    assert cantidad_lluvias(admin, otro["est"]) == 0


def test_la_respuesta_de_lluvias_no_trae_importes(cliente, est):
    """RB-18: nada de costos ni importes en lo que recibe el encargado."""
    cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.get("/api/lluvias", headers=est["h_encargado"]).json()
    claves = set(r) | {k for l in r["lluvias"] for k in l}
    assert not {k for k in claves if any(p in k for p in ("costo", "importe", "precio", "usd", "ars", "margen"))}


# Datos raros: mm ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mm, esperado", [
    ("1e3", "1000.0"),
    ("12.34567", "12.3"),
    ("12.25", "12.3"),          # redondeo hacia arriba en el medio, como el bot
    ("  12  ", "12.0"),
    ("+5", "5.0"),
    (".5", "0.5"),
    ("0", "0.0"),
    ("999.95", "1000.0"),       # redondea a 1000.0, que es el máximo
    ("1000.04", "1000.0"),
    ("12,5", "12.5"),
    ("1e-999999999", "0.0"),    # positivo diminuto: redondea a cero, no es negativo
])
def test_mm_aceptados_y_lo_que_se_muestra_es_lo_que_se_guarda(cliente, admin, est, mm, esperado):
    rev = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": mm}, headers=est["h_dueno"])
    assert (rev.status_code, rev.json()["mm"]) == (200, esperado)
    guardada = cargar(cliente, est["h_dueno"], "2026-12-01", mm)
    assert guardada["mm"] == esperado
    assert str(admin.execute("select mm from lluvia where id = %s", (guardada["id"],)).fetchone()[0]) == esperado


@pytest.mark.parametrize("mm", ["-0", "-0.04", "-0,0", "-1e-999999999"])
def test_mm_negativo_que_redondea_a_cero(cliente, admin, est, mm):
    rev = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": mm}, headers=est["h_dueno"])
    # O se rechaza como negativo, o se muestra igual a lo que se guarda ("0.0"); nunca "-0.0".
    assert rev.status_code == 422 or rev.json()["mm"] == "0.0"
    g = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": mm}, headers=est["h_dueno"])
    assert g.status_code == 422 or g.json()["mm"] == rev.json()["mm"]


@pytest.mark.parametrize("mm", ["0x10", "1" * 5000, "1e999999", "-1e999999", "Infinity", "-Infinity", "inf", "sNaN",
                                "-NaN", "12,5,3", "1.000,5", "12 5", "12mm", "doce", "\x00", "12\x00"])
def test_mm_rechazados_con_422_y_sin_escribir(cliente, admin, est, mm):
    for ruta in ["/api/lluvias/revisar", "/api/lluvias"]:
        r = cliente.post(ruta, json={"fecha": "2026-12-01", "mm": mm}, headers=est["h_dueno"])
        assert (r.status_code, r.json()["error"], r.json()["campo"]) == (422, "validacion", "mm"), (ruta, mm, r.text)
    assert cantidad_lluvias(admin, est["est"]) == 0


@pytest.mark.parametrize("mm", [True, False, [], {}, ["12"], 0, 10**30])
def test_mm_que_no_es_texto(cliente, admin, est, mm):
    r = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": mm}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "mm")
    assert cantidad_lluvias(admin, est["est"]) == 0


@pytest.mark.parametrize("mm, esperado", [("١٢", "12.0"), (" 12", "12.0"), ("1_000", "1000.0")])
def test_mm_con_digitos_no_ascii_o_separadores_raros(cliente, est, mm, esperado):
    """Decimal de Python acepta dígitos arábigos, espacio duro y guiones bajos. Se documenta: entra y se muestra
    normalizado, así la persona ve lo que se guarda."""
    r = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": mm}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["mm"]) == (200, esperado)


# Datos raros: fechas --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("fecha", [2026, None, ["2026-12-01"], "2026-12-01\n", "２０２６-１２-０１", "2026-12-01T00:00",
                                   " 2026-12-01", "2026-13-01", "0000-01-01", "+2026-12-01", "2026-1-01"])
def test_fechas_mal_formadas(cliente, admin, est, fecha):
    r = cliente.post("/api/lluvias", json={"fecha": fecha, "mm": "1"}, headers=est["h_dueno"])
    assert (r.status_code, r.json()["campo"]) == (422, "fecha"), r.text
    assert cantidad_lluvias(admin, est["est"]) == 0


def test_lluvia_de_hace_siglos_se_acepta(cliente, est):
    """No hay regla de fecha mínima en el diseño: se documenta que una lluvia del año 1 entra."""
    assert cargar(cliente, est["h_dueno"], "0001-01-01", "5")["fecha"] == "0001-01-01"


@pytest.mark.parametrize("consulta", ["hasta=0001-01-01", "hasta=0001-01-29"])
def test_lista_con_hasta_en_el_año_1_sin_desde(cliente, est, consulta):
    r = cliente.get(f"/api/lluvias?{consulta}", headers=est["h_dueno"])
    assert r.status_code in (200, 422)
    assert "error" in r.json() or "lluvias" in r.json()


def test_rango_enorme(cliente, est):
    cargar(cliente, est["h_dueno"], "0001-01-01", "1")
    cargar(cliente, est["h_dueno"], "2026-12-03", "2")
    r = cliente.get("/api/lluvias?desde=0001-01-01&hasta=9999-12-31", headers=est["h_dueno"])
    assert r.status_code == 200
    assert (r.json()["total_mm"], len(r.json()["lluvias"])) == ("3.0", 2)


def test_lista_con_desde_igual_a_hasta_y_borde_inclusivo(cliente, est):
    cargar(cliente, est["h_dueno"], "2026-11-03", "1")       # justo 30 días antes de hoy: entra
    cargar(cliente, est["h_dueno"], "2026-11-02", "100")     # 31 días antes: no entra
    r = cliente.get("/api/lluvias", headers=est["h_dueno"]).json()
    assert (r["desde"], r["total_mm"]) == ("2026-11-03", "1.0")


@pytest.mark.parametrize("ahora_utc, hoy_ar", [
    (datetime(2026, 12, 4, 2, 30, tzinfo=timezone.utc), "2026-12-03"),    # 23:30 en Argentina
    (datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc), "2026-12-04"),     # medianoche en Argentina
    (datetime(2026, 12, 4, 2, 59, 59, tzinfo=timezone.utc), "2026-12-03"),
])
def test_hoy_es_el_de_argentina_aunque_el_reloj_venga_en_utc(pool, est, ahora_utc, hoy_ar):
    with TestClient(_app(pool, lambda: ahora_utc), raise_server_exceptions=False) as c:
        r = c.get("/api/lluvias", headers=est["h_dueno"]).json()
        assert r["hasta"] == hoy_ar
        assert c.post("/api/lluvias/revisar", json={"fecha": hoy_ar, "mm": "1"}, headers=est["h_dueno"]).status_code == 200
        manana = "2026-12-04" if hoy_ar == "2026-12-03" else "2026-12-05"
        r = c.post("/api/lluvias", json={"fecha": manana, "mm": "1"}, headers=est["h_dueno"])
        assert (r.status_code, r.json()["campo"]) == (422, "fecha")


def test_creado_en_se_muestra_en_hora_argentina_cerca_de_medianoche(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "1")
    admin.execute("update lluvia set creado_en = '2026-12-02 02:30:00+00' where id = %s", (lluvia["id"],))
    [l] = cliente.get("/api/lluvias", headers=est["h_dueno"]).json()["lluvias"]
    assert l["creado_en"] == "2026-12-01T23:30:00-03:00"


# Anular ---------------------------------------------------------------------------------------------------------

def test_anular_dos_veces_seguidas(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r1 = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": "primera"}, headers=est["h_dueno"])
    r2 = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": "segunda"}, headers=est["h_dueno"])
    assert (r1.status_code, r2.status_code) == (204, 404)
    assert admin.execute("select motivo_anulacion from lluvia where id = %s", (lluvia["id"],)).fetchone()[0] == "primera"
    assert admin.execute("select count(*) from auditoria where registro_id = %s and accion = 'update'",
                         (lluvia["id"],)).fetchone()[0] == 1


def test_anular_en_paralelo_queda_una_sola_anulacion(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    resultados, barrera = [], threading.Barrier(6)

    def anular(h, motivo):
        barrera.wait()
        resultados.append(cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": motivo}, headers=h)
                          .status_code)
    hilos = [threading.Thread(target=anular, args=(est["h_dueno"] if i % 2 else est["h_encargado"], f"m{i}"))
             for i in range(6)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    # El encargado no puede anular la del dueño: 403 o 404 si ya estaba anulada. Exactamente un 204.
    assert resultados.count(204) == 1, resultados
    assert set(resultados) <= {204, 403, 404}
    assert admin.execute("select anulada_por from lluvia where id = %s", (lluvia["id"],)).fetchone()[0] == est["dueno"]
    assert admin.execute("select count(*) from auditoria where registro_id = %s and accion = 'update'",
                         (lluvia["id"],)).fetchone()[0] == 1


def test_motivo_de_100_kb(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    motivo = "á" * 100_000
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": motivo}, headers=est["h_dueno"])
    assert r.status_code in (204, 422)
    if r.status_code == 204:
        assert admin.execute("select length(motivo_anulacion) from lluvia where id = %s",
                             (lluvia["id"],)).fetchone()[0] == 100_000


def test_motivo_con_nul_en_el_medio(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": "repe\u0000tida"}, headers=est["h_dueno"])
    assert r.status_code in (204, 422)
    assert r.json()["campo"] == "motivo" if r.status_code == 422 else True


@pytest.mark.parametrize("motivo, guardado", [
    ("\x00", None),                                   # solo un control: nulo
    ("​  ﻿", None),               # solo invisibles: nulo
    ("  Estaba repetida  ", "Estaba repetida"),
    ("línea 1\nlínea 2", "línea 1\nlínea 2"),
    ("ÑANDÚ ÁRBOL", "ÑANDÚ ÁRBOL"),
])
def test_motivos_raros(cliente, admin, est, motivo, guardado):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": motivo}, headers=est["h_dueno"])
    assert r.status_code == 204, r.text
    assert admin.execute("select motivo_anulacion from lluvia where id = %s", (lluvia["id"],)).fetchone()[0] == guardado


@pytest.mark.parametrize("cuerpo", [{"motivo": 12}, {"motivo": ["a"]}, {"motivo": {"a": 1}}, {"motivo": True},
                                    [1], "texto", 5])
def test_anular_con_cuerpo_invalido_no_anula(cliente, admin, est, cuerpo):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json=cuerpo, headers=est["h_dueno"])
    assert (r.status_code, r.json()["error"]) == (422, "validacion")
    assert admin.execute("select anulada_en from lluvia where id = %s", (lluvia["id"],)).fetchone()[0] is None


@pytest.mark.parametrize("forma", [str.upper, lambda s: "{" + s + "}", lambda s: "urn:uuid:" + s,
                                   lambda s: s.replace("-", "")])
def test_anular_con_el_id_en_otra_forma(cliente, admin, est, forma):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    r = cliente.post(f"/api/lluvias/{forma(lluvia['id'])}/anular", headers=est["h_dueno"])
    assert r.status_code == 204


def test_el_encargado_anula_la_suya_despues_de_que_lo_pasan_a_dueno_y_vuelve(cliente, admin, est):
    """El permiso se evalúa en cada pedido, no queda guardado en el token."""
    del_dueno = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    [l] = cliente.get("/api/lluvias", headers=est["h_encargado"]).json()["lluvias"]
    assert l["puede_anular"] is False
    admin.execute("update membresia set rol = 'dueno' where usuario_id = %s", (est["encargado"],))
    [l] = cliente.get("/api/lluvias", headers=est["h_encargado"]).json()["lluvias"]
    assert l["puede_anular"] is True
    admin.execute("update membresia set rol = 'encargado' where usuario_id = %s", (est["encargado"],))
    r = cliente.post(f"/api/lluvias/{del_dueno['id']}/anular", headers=est["h_encargado"])
    assert (r.status_code, r.json()["error"]) == (403, "sin_permiso")


def test_guardar_dos_veces_seguidas_crea_dos_lluvias(cliente, admin, est):
    """El panel no tiene clave de idempotencia (RB-02 es del bot): un doble clic crea dos cargas y la segunda
    revisión lo avisa. Se documenta el comportamiento."""
    cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    assert cantidad_lluvias(admin, est["est"]) == 2


def test_rutas_desconocidas_y_metodos_no_previstos_no_exponen_nada(cliente, est):
    for metodo, ruta in [("GET", "/api/lluvias/" + str(uuid.uuid4())), ("DELETE", "/api/lluvias"),
                         ("PUT", "/api/lluvias"), ("GET", "/api/usuarios")]:
        r = cliente.request(metodo, ruta, headers=est["h_dueno"])
        assert r.status_code in (404, 405)
