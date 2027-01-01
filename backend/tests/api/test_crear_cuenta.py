"""Crear la cuenta con código de invitación y pedir el código del WhatsApp (RF-23, RNF-04, RNF-16, RNF-19)."""
import logging
import re
import secrets
import threading
import uuid
from contextlib import contextmanager

import psycopg
import pytest
from base_prueba import conninfo
from db.helpers import crear_establecimiento, ctx
from fastapi.testclient import TestClient
from micampo import invitacion
from micampo.api import crear_app
from micampo.cuentas_auth import ClaveRechazada, EmailEnUso, ErrorCuentas
from micampo.db import crear_pool
from micampo.operaciones import cuenta
from micampo.panel.auth import VerificadorTokens
from micampo.panel.limites import LimitePedidos

from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta, token

CONTRASENA = "una-clave-larga-9"


class CuentasFalsas:
    """Supabase Auth de mentira, sobre la tabla auth.users de la base de prueba y en su propia conexión, como el real."""

    def __init__(self, admin):
        self.admin = admin
        self.falla_al_crear = None          # antes de crear
        self.falla_despues = None           # la creó, pero se cortó la respuesta
        self.falla_al_borrar = None
        self.al_crear = lambda: None
        self.llamadas = []

    def crear(self, id_, email, clave):
        self.llamadas.append(("crear", email))
        self.al_crear()
        if self.falla_al_crear:
            raise self.falla_al_crear
        try:
            self.admin.execute("insert into auth.users (id, email, raw_app_meta_data) values (%s, %s, %s)",
                               (id_, email, '{"micampo": "alta"}'))
        except psycopg.errors.UniqueViolation:
            raise EmailEnUso() from None
        if self.falla_despues:
            raise self.falla_despues

    def borrar(self, id_):
        self.llamadas.append(("borrar", id_))
        if self.falla_al_borrar:
            raise self.falla_al_borrar
        self.admin.execute("delete from auth.users where id = %s", (id_,))


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def cuentas(admin):
    return CuentasFalsas(admin)


def armar(pool, cuentas, **kw):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    return crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                     verificador=verificador, cuentas=cuentas, bot_telefono="+15550001111", **kw)


@pytest.fixture
def cliente(pool, cuentas):
    with TestClient(armar(pool, cuentas, limite_altas=LimitePedidos(1000, 60))) as c:
        yield c


@pytest.fixture
def codigo(admin):
    return invitacion.generar(admin, "Persona de prueba")[0]


def datos(codigo, /, **cambios):
    return {"codigo": codigo, "nombre": "Juana Pérez", "email": f"{uuid.uuid4().hex}@prueba.com",
            "clave": CONTRASENA, "telefono": f"3{secrets.randbelow(10**9):09d}", "establecimiento": "La Nueva",
            "terminos_version": cuenta.TERMINOS_VERSION, **cambios}


def usada(admin, codigo):
    return admin.execute("select usada_en is not null from invitacion where codigo_hash = %s",
                         (cuenta.hash_invitacion(codigo),)).fetchone()[0]


def usuario_de(admin, email):
    return admin.execute("select id, auth_user_id, telefono_whatsapp from usuario where email = %s", (email,)).fetchone()


def nada_quedo(admin, codigo, d):
    """Ni usuario, ni establecimiento, ni cuenta de Auth, y el código sigue sirviendo."""
    assert usuario_de(admin, d["email"]) is None
    assert admin.execute("select count(*) from establecimiento where nombre = %s",
                         (d["establecimiento"],)).fetchone()[0] == 0
    assert admin.execute("select count(*) from auth.users where email = %s", (d["email"],)).fetchone()[0] == 0
    assert not usada(admin, codigo)


def sesion(admin, email):
    return {"Authorization": f"Bearer {token(usuario_de(admin, email)[1])}"}


def rechazo(r, campo, mensaje=None):
    assert r.status_code == 422, r.text
    assert r.json()["campo"] == campo
    if mensaje:
        assert r.json()["mensaje"] == mensaje


# Alta completa --------------------------------------------------------------------------------------------------

def test_alta_completa(cliente, admin, codigo):
    d = datos(codigo, email="Juana.Alta@Prueba.com", telefono="03735 15-401122", establecimiento="  La Alta ")
    r = cliente.post("/api/cuenta", json=d)
    assert r.status_code == 201, r.text
    assert r.json() == {"telefono": "+5493735401122"}

    fila = admin.execute(
        "select id, nombre, email, telefono_por_verificar, telefono_verificado_en, terminos_version, "
        "terminos_aceptados_en is not null, es_administrador from usuario where telefono_whatsapp = '+5493735401122'"
    ).fetchone()
    assert fila[1:] == ("Juana Pérez", "juana.alta@prueba.com", True, None, cuenta.TERMINOS_VERSION, True, False)
    assert admin.execute("select usada_por from invitacion where codigo_hash = %s",
                         (cuenta.hash_invitacion(codigo),)).fetchone()[0] == fila[0]

    yo = cliente.get("/api/yo", headers=sesion(admin, "juana.alta@prueba.com")).json()
    assert (yo["rol"], yo["visibilidad"], yo["establecimiento"]["nombre"]) == ("dueno", "todo", "La Alta")
    assert yo["telefono_por_verificar"] == "+5493735401122"
    assert len(yo["establecimientos"]) == 1


def test_el_codigo_se_acepta_en_minusculas_y_sin_guiones(cliente, codigo):
    assert cliente.post("/api/cuenta", json=datos(f" {codigo.lower().replace('-', ' ')} ")).status_code == 201


def test_la_cuenta_nueva_no_ve_nada_de_otro_establecimiento(cliente, admin, codigo):
    """RNF-16: ni en sus listas ni pidiendo el ajeno."""
    otro = crear_establecimiento(admin, "Ajeno")
    admin.execute("insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) "
                  "values (%s, '2026-12-01', 33, %s, 'panel')", (otro["est"], otro["dueno"]))
    d = datos(codigo)
    assert cliente.post("/api/cuenta", json=d).status_code == 201
    h = sesion(admin, d["email"])
    assert cliente.get("/api/lluvias?desde=2026-11-30&hasta=2026-12-02", headers=h).json()["lluvias"] == []
    assert cliente.get("/api/campos", headers=h).json()["campos"] == []
    assert cliente.post("/api/yo/establecimiento", headers=h,
                        json={"establecimiento_id": str(otro["est"])}).status_code == 404


# Código de invitación -------------------------------------------------------------------------------------------

def test_codigo_invalido_vencido_y_usado_dan_el_mismo_error_y_no_tocan_auth(cliente, admin, cuentas, codigo):
    vencido = invitacion.generar(admin, "Vencido")[0]
    admin.execute("update invitacion set creado_en = now() - interval '3 days', vence_en = now() - interval '1 second' "
                  "where codigo_hash = %s", (cuenta.hash_invitacion(vencido),))
    assert cliente.post("/api/cuenta", json=datos(codigo)).status_code == 201
    cuentas.llamadas.clear()
    for malo in ("AAAA-BBBB-CCCC", vencido, codigo, "---"):
        rechazo(cliente.post("/api/cuenta", json=datos(malo)), "codigo", cuenta.CODIGO_INVALIDO)
    assert cuentas.llamadas == []


def test_dos_altas_a_la_vez_con_el_mismo_codigo_crean_una_sola(pool, admin, app_url, cuentas, codigo, base_de_prueba):
    """La primera queda detenida creando la cuenta de Auth mientras entra la segunda con el mismo código."""
    adentro, seguir = threading.Event(), threading.Event()

    def frenar():
        adentro.set()
        assert seguir.wait(15)

    cuentas.al_crear = frenar
    a, b = datos(codigo), datos(codigo)
    resultado = {}

    def alta(clave, d):
        try:
            resultado[clave] = cuenta.crear_cuenta(pool, cuentas, cuenta.validar_alta(d))
        except Exception as e:  # noqa: BLE001
            resultado[clave] = e

    uno = threading.Thread(target=alta, args=("a", a))
    dos = threading.Thread(target=alta, args=("b", b))
    uno.start()
    try:
        assert adentro.wait(10)
        dos.start()
        for _ in range(250):                 # hasta que la segunda queda esperando el candado del código
            if admin.execute("select count(*) from pg_stat_activity where datname = current_database() "
                             "and wait_event_type = 'Lock'").fetchone()[0]:
                break
            threading.Event().wait(0.02)
        else:
            pytest.fail("la segunda alta no esperó a la primera")
    finally:
        seguir.set()
    uno.join(15)
    dos.join(15)

    assert isinstance(resultado["a"], uuid.UUID)
    assert str(resultado["b"]) == cuenta.CODIGO_INVALIDO
    assert usuario_de(admin, b["email"]) is None
    assert [c for c in cuentas.llamadas if c[0] == "crear"] == [("crear", a["email"])]


def test_el_comando_guarda_el_hash_y_no_el_codigo(admin, base_de_prueba, capsys):
    url = conninfo(base_de_prueba)
    assert invitacion.main(["--para", "Comando", "--dias", "2", "--url", url]) == 0
    codigo = re.search(r"[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4}", capsys.readouterr().out).group()
    hash_, usada_en, fila = admin.execute("select codigo_hash, usada_en, to_jsonb(i)::text from invitacion i "
                                          "where para = 'Comando'").fetchone()
    assert (hash_, usada_en) == (cuenta.hash_invitacion(codigo), None)
    assert codigo not in fila and codigo.replace("-", "") not in fila
    assert invitacion.main(["--para", " ", "--url", url]) == 1
    assert invitacion.main(["--para", "x", "--dias", "0", "--url", url]) == 1


def test_el_backend_no_lee_ni_escribe_las_invitaciones(app):
    for sql in ("select * from invitacion", "update invitacion set usada_en = null",
                "insert into invitacion (codigo_hash, para, vence_en) values (repeat('a', 64), 'x', now() + '1 day')"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(sql)
        app.rollback()


# Datos repetidos ------------------------------------------------------------------------------------------------

def test_telefono_de_un_encargado_invitado_sin_cuenta(cliente, admin, cuentas, codigo):
    """Nadie se queda con ese usuario: se rechaza sin decir de quién es, y el usuario queda como estaba."""
    est = crear_establecimiento(admin, "Con encargado")
    admin.execute("update usuario set telefono_whatsapp = '+5493735409988' where id = %s", (est["encargado"],))
    antes = admin.execute("select to_jsonb(u) from usuario u where id = %s", (est["encargado"],)).fetchone()
    d = datos(codigo, telefono="3735 409988", establecimiento="Repetida por teléfono")
    r = cliente.post("/api/cuenta", json=d)
    rechazo(r, "telefono", cuenta.TELEFONO_NO_DISPONIBLE)
    assert "Encargado" not in r.text and "409988" not in r.text
    assert admin.execute("select to_jsonb(u) from usuario u where id = %s", (est["encargado"],)).fetchone() == antes
    assert cuentas.llamadas == []
    nada_quedo(admin, codigo, d)


def test_email_repetido_en_la_base(cliente, admin, cuentas, codigo):
    est = crear_establecimiento(admin, "Con email")
    email = f"{uuid.uuid4().hex}@prueba.com"
    admin.execute("update usuario set email = %s where id = %s", (email, est["dueno"]))
    rechazo(cliente.post("/api/cuenta", json=datos(codigo, email=email.upper())), "email", cuenta.EMAIL_NO_DISPONIBLE)
    assert cuentas.llamadas == []
    assert not usada(admin, codigo)


def test_email_de_una_cuenta_de_auth_que_no_es_de_un_alta(cliente, admin, cuentas, codigo):
    """Por ejemplo el usuario técnico de los audios: no se toca ni se borra."""
    email, id_ = f"{uuid.uuid4().hex}@prueba.com", uuid.uuid4()
    admin.execute("insert into auth.users (id, email, raw_app_meta_data) values (%s, %s, %s)",
                  (id_, email, '{"micampo": "bot_audios"}'))
    rechazo(cliente.post("/api/cuenta", json=datos(codigo, email=email)), "email", cuenta.EMAIL_NO_DISPONIBLE)
    assert admin.execute("select count(*) from auth.users where id = %s", (id_,)).fetchone()[0] == 1
    assert usuario_de(admin, email) is None and not usada(admin, codigo)
    assert [c[0] for c in cuentas.llamadas] == ["crear"]


def test_invitar_a_un_telefono_sin_verificar_no_le_da_el_establecimiento(cliente, admin, app, codigo):
    """Si alguien crea una cuenta con un teléfono ajeno, una invitación a ese teléfono no puede caer en su cuenta."""
    d = datos(codigo)
    assert cliente.post("/api/cuenta", json=d).status_code == 201
    usuario, _, tel = usuario_de(admin, d["email"])
    est = crear_establecimiento(admin, "Que invita")
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="no está verificado"):
        app.execute("select app.invitar_encargado('Pedro', %s)", (tel,))
    assert admin.execute("select count(*) from membresia where usuario_id = %s", (usuario,)).fetchone()[0] == 1


# Fallas a mitad de camino ---------------------------------------------------------------------------------------

def test_auth_caido_no_deja_nada_y_el_codigo_sigue_sirviendo(cliente, admin, cuentas, codigo):
    cuentas.falla_al_crear = ErrorCuentas("Auth no responde")
    d = datos(codigo, establecimiento="Auth caído")
    r = cliente.post("/api/cuenta", json=d)
    assert (r.status_code, r.json()["error"]) == (503, "no_disponible")
    nada_quedo(admin, codigo, d)
    cuentas.falla_al_crear = None
    assert cliente.post("/api/cuenta", json=d).status_code == 201


def test_auth_crea_la_cuenta_pero_se_corta_la_respuesta(cliente, admin, cuentas, codigo):
    cuentas.falla_despues = ErrorCuentas("tiempo agotado")
    d = datos(codigo, establecimiento="Respuesta cortada")
    assert cliente.post("/api/cuenta", json=d).status_code == 503
    nada_quedo(admin, codigo, d)
    cuentas.falla_despues = None
    assert cliente.post("/api/cuenta", json=d).status_code == 201          # el mismo código y el mismo email


def test_falla_la_base_despues_de_crear_la_cuenta(app_url, admin, cuentas, codigo):
    """Auth ya la creó y la base se cae antes de vincularla: se borra de Auth y el código sigue sirviendo."""
    propio = crear_pool(app_url)
    d = datos(codigo, establecimiento="Base cortada")
    cuentas.al_crear = lambda: admin.execute(
        "select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() "
        "and usename = 'micampo_app' and state = 'idle in transaction'")
    try:
        with pytest.raises(psycopg.OperationalError):
            cuenta.crear_cuenta(propio, cuentas, cuenta.validar_alta(d))
    finally:
        propio.close()
    assert [c[0] for c in cuentas.llamadas] == ["crear", "borrar"]
    nada_quedo(admin, codigo, d)


def test_si_tampoco_se_pudo_borrar_el_reintento_limpia_la_cuenta_suelta(cliente, admin, cuentas, codigo):
    cuentas.falla_despues = cuentas.falla_al_borrar = ErrorCuentas("sin red")
    d = datos(codigo)
    assert cliente.post("/api/cuenta", json=d).status_code == 503
    assert usuario_de(admin, d["email"]) is None and not usada(admin, codigo)
    suelta = admin.execute("select id from auth.users where email = %s", (d["email"],)).fetchone()[0]

    cuentas.falla_despues = cuentas.falla_al_borrar = None
    assert cliente.post("/api/cuenta", json=d).status_code == 201
    nueva = admin.execute("select id from auth.users where email = %s", (d["email"],)).fetchone()[0]
    assert nueva != suelta and usuario_de(admin, d["email"])[1] == nueva


def test_si_el_commit_entro_pero_se_corto_la_respuesta_no_se_borra_la_cuenta(pool, admin, cuentas, codigo, monkeypatch):
    real, veces = cuenta.transaccion, []

    @contextmanager
    def cortada(*a, **kw):
        with real(*a, **kw) as conn:
            yield conn
        veces.append(1)
        if len(veces) == 1:
            raise psycopg.OperationalError("se cortó después del commit")

    monkeypatch.setattr(cuenta, "transaccion", cortada)
    d = datos(codigo)
    usuario = cuenta.crear_cuenta(pool, cuentas, cuenta.validar_alta(d))
    id_, auth, _ = usuario_de(admin, d["email"])
    assert id_ == usuario and auth is not None
    assert [c[0] for c in cuentas.llamadas] == ["crear"]


def test_clave_rechazada_por_auth(cliente, admin, cuentas, codigo):
    cuentas.falla_al_crear = ClaveRechazada()
    d = datos(codigo, establecimiento="Clave fácil")
    rechazo(cliente.post("/api/cuenta", json=d), "clave", cuenta.CLAVE_FACIL)
    nada_quedo(admin, codigo, d)


def test_vincular_no_sirve_para_tomar_un_usuario_que_ya_existia(admin, app):
    est = crear_establecimiento(admin, "Ya existía")
    auth = uuid.uuid4()
    admin.execute("insert into auth.users (id) values (%s)", (auth,))
    ctx(app, est["encargado"], None)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app.execute("select app.vincular_alta(%s)", (auth,))


# Validación, límite y secretos ----------------------------------------------------------------------------------

@pytest.mark.parametrize("campo, valor", [
    ("codigo", None), ("codigo", " "), ("codigo", 5), ("nombre", ""), ("nombre", "\u200b"), ("nombre", "x" * 81),
    ("establecimiento", None), ("email", "sin-arroba"), ("email", "a@b"), ("email", "a b@c.com"),
    ("telefono", "123"), ("telefono", "abc"), ("telefono", "+54 9 3735 4011"), ("clave", None), ("clave", "corta"),
    ("clave", "á" * 37), ("terminos_version", None), ("terminos_version", "2020-01-01"),
    ("codigo", "ABCD!EFGH!2345"), ("codigo", "ABCD"), ("nombre", "1234"), ("establecimiento", "---"),
    ("establecimiento", "x" * 81), ("email", "a@b..com"), ("email", "a.@b.com"), ("email", "a@-b.com"),
    ("telefono", "11+12345678"), ("telefono", "++54 9 3735401122"), ("clave", " \u200b" * 5),
])
def test_datos_que_no_sirven_marcan_su_campo_y_no_gastan_el_codigo(cliente, admin, cuentas, codigo, campo, valor):
    rechazo(cliente.post("/api/cuenta", json=datos(codigo, **{campo: valor})), campo)
    assert cuentas.llamadas == [] and not usada(admin, codigo)


def test_un_cuerpo_que_no_es_un_objeto(cliente):
    assert cliente.post("/api/cuenta", content=b"[1]").status_code == 422
    assert cliente.post("/api/cuenta", content=b"{").status_code == 422


def test_limite_de_intentos(pool, admin, cuentas, codigo):
    with TestClient(armar(pool, cuentas, limite_altas=LimitePedidos(3, 600))) as c:
        for i in range(3):
            r = c.post("/api/cuenta", json=datos("AAAA-BBBB-CCCC"), headers={"X-Forwarded-For": f"10.0.0.{i}"})
            assert r.status_code == 422
        r = c.post("/api/cuenta", json=datos(codigo), headers={"X-Forwarded-For": "10.0.0.99"})
        assert (r.status_code, r.json()["error"], r.headers["retry-after"]) == (429, "demasiados_pedidos", "600")
    assert not usada(admin, codigo)


def test_sin_la_clave_secreta_no_hay_altas_y_lo_demas_sigue(pool, admin, codigo):
    with TestClient(armar(pool, None)) as c:
        assert c.post("/api/cuenta", json=datos(codigo)).status_code == 503
        assert c.get("/salud").status_code == 200
    assert not usada(admin, codigo)


def test_ni_la_contrasena_ni_el_codigo_van_a_los_logs_ni_a_la_auditoria(cliente, admin, cuentas, codigo, caplog):
    caplog.set_level(logging.DEBUG)
    cuentas.falla_despues = cuentas.falla_al_borrar = ErrorCuentas("sin red")
    d = datos(codigo)
    cliente.post("/api/cuenta", json=d)
    cuentas.falla_despues = cuentas.falla_al_borrar = None
    assert cliente.post("/api/cuenta", json=d).status_code == 201
    assert CONTRASENA not in caplog.text and codigo not in caplog.text
    assert CONTRASENA not in repr(cuenta.validar_alta(d))
    filas = admin.execute("select coalesce(antes::text, '') || coalesce(despues::text, '') from auditoria "
                          "where creado_en > now() - interval '1 minute'").fetchall()
    assert filas and not any(CONTRASENA in f or codigo in f for (f,) in filas)


# Código del teléfono --------------------------------------------------------------------------------------------

def test_codigo_del_telefono(cliente, admin, codigo):
    d = datos(codigo)
    cliente.post("/api/cuenta", json=d)
    r = cliente.post("/api/cuenta/codigo-telefono", headers=sesion(admin, d["email"]))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert re.fullmatch(r"\d{6}", cuerpo["codigo"]) and cuerpo["bot_telefono"] == "+15550001111"
    hash_, minutos = admin.execute("select codigo_verificacion_hash, extract(epoch from codigo_vencimiento - now()) / 60 "
                                   "from usuario where email = %s", (d["email"],)).fetchone()
    assert re.fullmatch(r"[0-9a-f]{64}", hash_) and 29 < minutos <= 30


def test_quien_no_tiene_nada_que_verificar_no_pide_codigo(cliente, admin):
    est = crear_establecimiento(admin, "Ya activo")
    h = con_cuenta(admin, est["dueno"])
    rechazo(cliente.post("/api/cuenta/codigo-telefono", headers=h), None, "Tu WhatsApp ya está activado.")


def test_el_codigo_del_telefono_pide_sesion(cliente):
    assert cliente.post("/api/cuenta/codigo-telefono").status_code == 401
