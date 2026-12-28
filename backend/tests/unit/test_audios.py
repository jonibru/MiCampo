"""Cliente de Storage del bot: sesión del usuario técnico, guardado sin reemplazar y enlaces temporales (RB-03)."""
import io
import json
import urllib.error
from datetime import datetime
from uuid import UUID

import pytest

from micampo.bot import audios
from micampo.bot.audios import AlmacenSupabase, ErrorAlmacen, ruta_audio, tipo_base
from micampo.fechas import ZONA

EST = UUID("11111111-1111-1111-1111-111111111111")
MSJ = UUID("22222222-2222-2222-2222-222222222222")


def test_ruta_con_establecimiento_mes_local_e_id_del_mensaje():
    assert ruta_audio(EST, MSJ, datetime(2026, 12, 3, 10, tzinfo=ZONA), "audio/ogg; codecs=opus") == \
        f"{EST}/2026/12/{MSJ}.ogg"


@pytest.mark.parametrize("tipo, extension", [("audio/mpeg", "mp3"), ("audio/mp4", "m4a"), ("audio/amr", "amr"),
                                             ("audio/x-raro", "bin")])
def test_extension_segun_el_tipo(tipo, extension):
    assert ruta_audio(EST, MSJ, datetime(2026, 1, 5, tzinfo=ZONA), tipo).endswith("." + extension)


def test_tipo_base_saca_los_parametros():
    assert tipo_base("Audio/OGG; codecs=opus") == "audio/ogg"


class Respuesta(io.BytesIO):
    def __init__(self, estado, cuerpo):
        super().__init__(cuerpo)
        self.status = estado

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Servidor:
    """Imita a Supabase Auth y Storage. `respuestas` es una lista (estado, cuerpo) para Storage, en orden."""

    def __init__(self, respuestas=None, expira=3600, login=200):
        self.pedidos = []
        self.respuestas = list(respuestas or [])
        self.expira = expira
        self.login = login
        self.tokens = 0

    def __call__(self, pedido, timeout=None):
        url = pedido.full_url
        cabeceras = {k.lower(): v for k, v in pedido.header_items()}
        self.pedidos.append((pedido.get_method(), url, cabeceras, pedido.data))
        if "/auth/v1/token" in url:
            if self.login != 200:
                raise urllib.error.HTTPError(url, self.login, "no", {}, io.BytesIO(b'{"error":"invalid_grant"}'))
            self.tokens += 1
            return Respuesta(200, json.dumps({"access_token": f"tok{self.tokens}", "expires_in": self.expira}).encode())
        estado, cuerpo = self.respuestas.pop(0) if self.respuestas else (200, b'{"Key":"ok"}')
        if estado != 200:
            raise urllib.error.HTTPError(url, estado, "error", {}, io.BytesIO(cuerpo))
        return Respuesta(estado, cuerpo)

    def storage(self):
        return [p for p in self.pedidos if "/storage/" in p[1]]


@pytest.fixture
def reloj():
    class Reloj:
        t = 0.0

        def __call__(self):
            return self.t
    return Reloj()


def almacen(monkeypatch, servidor, reloj):
    monkeypatch.setattr(audios.urllib.request, "urlopen", servidor)
    return AlmacenSupabase("https://proy.supabase.co/", "sb_publishable_x", "bot@micampo", "clave", reloj=reloj)


def test_guardar_entra_como_usuario_tecnico_y_sube_sin_reemplazar(monkeypatch, reloj):
    servidor = Servidor()
    almacen(monkeypatch, servidor, reloj).guardar("e/2026/12/m.ogg", b"OggS", "audio/ogg; codecs=opus")

    login, subida = servidor.pedidos
    assert login[0] == "POST" and login[1] == "https://proy.supabase.co/auth/v1/token?grant_type=password"
    assert json.loads(login[3]) == {"email": "bot@micampo", "password": "clave"}
    assert login[2]["apikey"] == "sb_publishable_x"
    metodo, url, cabeceras, datos = subida
    assert (metodo, url) == ("POST", "https://proy.supabase.co/storage/v1/object/audios-whatsapp/e/2026/12/m.ogg")
    assert cabeceras["authorization"] == "Bearer tok1"
    assert cabeceras["apikey"] == "sb_publishable_x"
    assert cabeceras["content-type"] == "audio/ogg"
    assert cabeceras["x-upsert"] == "false"
    assert datos == b"OggS"


def test_reusa_el_token_hasta_un_minuto_antes_de_que_venza(monkeypatch, reloj):
    servidor = Servidor(expira=3600)
    a = almacen(monkeypatch, servidor, reloj)
    a.guardar("a.ogg", b"1", "audio/ogg")
    reloj.t = 3539
    a.guardar("b.ogg", b"2", "audio/ogg")
    assert servidor.tokens == 1
    reloj.t = 3541
    a.guardar("c.ogg", b"3", "audio/ogg")
    assert servidor.tokens == 2


def test_si_el_token_vencio_antes_pide_otro_y_reintenta_una_vez(monkeypatch, reloj):
    servidor = Servidor([(403, b'{"message":"jwt expired"}'), (200, b"{}")])
    almacen(monkeypatch, servidor, reloj).guardar("a.ogg", b"1", "audio/ogg")
    assert servidor.tokens == 2
    assert [p[2]["authorization"] for p in servidor.storage()] == ["Bearer tok1", "Bearer tok2"]


def test_un_audio_ya_guardado_no_es_error(monkeypatch, reloj):
    servidor = Servidor([(400, b'{"statusCode":"409","error":"Duplicate","message":"The resource already exists"}')])
    almacen(monkeypatch, servidor, reloj).guardar("a.ogg", b"1", "audio/ogg")


def test_un_rechazo_de_storage_es_error(monkeypatch, reloj):
    servidor = Servidor([(403, b'{"message":"new row violates row-level security policy"}')])
    with pytest.raises(ErrorAlmacen, match="403"):
        almacen(monkeypatch, servidor, reloj).guardar("a.ogg", b"1", "audio/ogg")
    assert servidor.tokens == 1                                  # una regla que no deja no se arregla reintentando


def test_credenciales_malas_dan_un_error_claro_sin_la_clave(monkeypatch, reloj):
    with pytest.raises(ErrorAlmacen) as error:
        almacen(monkeypatch, Servidor(login=400), reloj).guardar("a.ogg", b"1", "audio/ogg")
    assert "usuario técnico" in str(error.value) and "clave" not in str(error.value)


def test_url_temporal(monkeypatch, reloj):
    servidor = Servidor([(200, b'{"signedURL":"/object/sign/audios-whatsapp/a.ogg?token=xyz"}')])
    url = almacen(monkeypatch, servidor, reloj).url_temporal("a.ogg", 300)
    assert url == "https://proy.supabase.co/storage/v1/object/sign/audios-whatsapp/a.ogg?token=xyz"
    _, destino, _, cuerpo = servidor.storage()[0]
    assert destino.endswith("/storage/v1/object/sign/audios-whatsapp/a.ogg")
    assert json.loads(cuerpo) == {"expiresIn": 300}


def test_los_documentos_van_a_su_carpeta(monkeypatch, reloj):
    from micampo.bot.audios import CARPETA_DOCUMENTOS
    servidor = Servidor([(200, b"{}")])
    monkeypatch.setattr(audios.urllib.request, "urlopen", servidor)
    AlmacenSupabase("https://proy.supabase.co/", "sb_publishable_x", "bot@micampo", "clave", reloj=reloj,
                    carpeta=CARPETA_DOCUMENTOS).guardar("e/2026/12/m.pdf", b"%PDF", "application/pdf")
    assert servidor.pedidos[-1][1].endswith("/storage/v1/object/documentos-whatsapp/e/2026/12/m.pdf")
