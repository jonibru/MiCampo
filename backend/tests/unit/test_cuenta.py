"""Alta de la cuenta: teléfono, códigos, versión de los términos y el cliente de Supabase Auth (RF-23, RNF-19)."""
import io
import json
import pathlib
import re
import urllib.error
import uuid

import pytest
from micampo import cuentas_auth
from micampo.config import Config
from micampo.cuentas_auth import ClaveRechazada, CuentasSupabase, EmailEnUso, ErrorCuentas
from micampo.operaciones import ErrorValidacion, cuenta

RAIZ = pathlib.Path(__file__).resolve().parents[3]
SECRETA = "sb_secret_no_tiene_que_aparecer"


@pytest.mark.parametrize("escrito", [
    "3735 401122", "3735401122", "03735 401122", "03735 15 401122", "3735-15-401122", "+54 9 3735 40-1122",
    "5493735401122", "+54 3735 401122", "+54 9 03735 15 401122", "0054 9 3735 401122", "543735401122",
])
def test_un_celular_argentino_escrito_de_cualquier_forma(escrito):
    assert cuenta.normalizar_telefono(escrito) == "+5493735401122"


@pytest.mark.parametrize("escrito, queda", [
    ("11 1234-5678", "+5491112345678"), ("011 15 1234-5678", "+5491112345678"),
    ("011 15 1512-3456", "+5491115123456"),                   # el área es 11: el segundo 15 es del número
    ("351 15 512 3456", "+5493515123456"), ("+595 981 123456", "+595981123456"), ("+1 (555) 000-1111", "+15550001111"),
])
def test_otras_areas_y_paises(escrito, queda):
    assert cuenta.normalizar_telefono(escrito) == queda


@pytest.mark.parametrize("escrito", ["", None, "401122", "3735 4011223344", "+1 555", "tel 3735401122", 3735401122])
def test_telefonos_que_no_se_adivinan(escrito):
    with pytest.raises(ErrorValidacion) as e:
        cuenta.normalizar_telefono(escrito)
    assert e.value.campo == "telefono"


def test_los_codigos_de_invitacion_son_distintos_y_sin_letras_que_se_confunden():
    codigos = {cuenta.nuevo_codigo_invitacion() for _ in range(200)}
    assert len(codigos) == 200
    for c in codigos:
        assert re.fullmatch(r"[2-9A-Z]{4}-[2-9A-Z]{4}-[2-9A-Z]{4}", c) and not set(c) & set("01OILUV")


def test_la_version_de_los_terminos_es_la_que_muestra_el_panel():
    """Si cambia el texto y no la versión de los dos lados, lo que se registra no es lo que la persona leyó."""
    panel = (RAIZ / "frontend" / "src" / "terminos.ts").read_text(encoding="utf-8")
    assert re.search(r'TERMINOS_VERSION = "([^"]+)"', panel).group(1) == cuenta.TERMINOS_VERSION


class Respuesta(io.BytesIO):
    status = 200


def con_respuesta(monkeypatch, estado, cuerpo):
    pedidos = []

    def abrir(pedido, timeout):
        pedidos.append(pedido)
        crudo = json.dumps(cuerpo(pedido) if callable(cuerpo) else cuerpo).encode()
        if estado >= 400:
            raise urllib.error.HTTPError(pedido.full_url, estado, "x", {}, io.BytesIO(crudo))
        return Respuesta(crudo)

    monkeypatch.setattr(cuentas_auth.urllib.request, "urlopen", abrir)
    return pedidos


def test_crea_la_cuenta_confirmada_marcada_y_con_el_id_pedido(monkeypatch):
    pedidos = con_respuesta(monkeypatch, 200, lambda p: {"id": json.loads(p.data)["id"]})
    id_ = uuid.uuid4()
    CuentasSupabase("https://x.supabase.co/", SECRETA).crear(id_, "a@b.com", "clave-larga")
    p = pedidos[0]
    assert (p.method, p.full_url) == ("POST", "https://x.supabase.co/auth/v1/admin/users")
    assert p.get_header("Apikey") == SECRETA and p.get_header("Authorization") is None
    assert json.loads(p.data) == {"id": str(id_), "email": "a@b.com", "password": "clave-larga",
                                  "email_confirm": True, "app_metadata": {"micampo": "alta"}}


@pytest.mark.parametrize("estado, codigo, error", [
    (422, "email_exists", EmailEnUso), (422, "weak_password", ClaveRechazada), (401, "no_authorization", ErrorCuentas),
    (500, None, ErrorCuentas),
])
def test_los_errores_de_auth_no_llevan_secretos(monkeypatch, estado, codigo, error):
    con_respuesta(monkeypatch, estado, {"error_code": codigo, "msg": f"eco {SECRETA} clave-larga"})
    with pytest.raises(error) as e:
        CuentasSupabase("https://x.supabase.co", SECRETA).crear(uuid.uuid4(), "a@b.com", "clave-larga")
    assert type(e.value) is error
    assert SECRETA not in str(e.value) and "clave-larga" not in str(e.value)


def test_sin_red_es_un_error_del_servicio(monkeypatch):
    def abrir(pedido, timeout):
        raise TimeoutError()
    monkeypatch.setattr(cuentas_auth.urllib.request, "urlopen", abrir)
    with pytest.raises(ErrorCuentas, match="TimeoutError"):
        CuentasSupabase("https://x.supabase.co", SECRETA).borrar(uuid.uuid4())


def test_borrar_una_cuenta_que_no_existe_no_es_un_error(monkeypatch):
    con_respuesta(monkeypatch, 404, {"error_code": "user_not_found"})
    CuentasSupabase("https://x.supabase.co", SECRETA).borrar(uuid.uuid4())


def test_la_configuracion_no_muestra_la_clave_secreta(monkeypatch):
    for v in ("DATABASE_URL", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET",
              "WHATSAPP_VERIFY_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(v, "x")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", SECRETA)
    c = Config.desde_entorno()
    assert c.supabase_clave_secreta == SECRETA and SECRETA not in repr(c)
