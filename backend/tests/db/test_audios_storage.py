"""Carpeta de audios del bot: solo el usuario técnico sube y lee, y solo ahí (RB-03, RNF-16, RNF-17)."""
import json
import uuid

import psycopg
import pytest

BOT = {"sub": str(uuid.uuid4()), "role": "authenticated", "app_metadata": {"micampo": "bot_audios"}}
PERSONA = {"sub": str(uuid.uuid4()), "role": "authenticated", "app_metadata": {"provider": "email"}}
FALSO = {"sub": str(uuid.uuid4()), "role": "authenticated", "user_metadata": {"micampo": "bot_audios"}}


@pytest.fixture
def otra_carpeta(admin):
    admin.execute("insert into storage.buckets (id, name) values ('otra', 'otra') on conflict do nothing")


def como(admin_url_conn, rol: str, claims: dict | None):
    """Abre una transacción con el rol y los claims del token, como hace Storage con cada pedido."""
    admin_url_conn.execute("begin")
    admin_url_conn.execute(f"set local role {rol}")
    if claims is not None:
        admin_url_conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))


@pytest.fixture
def conn(base_de_prueba):
    from base_prueba import conninfo
    with psycopg.connect(conninfo(base_de_prueba), autocommit=True) as c:
        yield c
        c.execute("rollback")


def subir(conn, carpeta="audios-whatsapp", nombre=None):
    conn.execute("insert into storage.objects (bucket_id, name) values (%s, %s)",
                 (carpeta, nombre or f"{uuid.uuid4()}/2026/12/{uuid.uuid4()}.ogg"))


def test_la_carpeta_es_privada_y_solo_de_audio(admin):
    publica, limite, tipos = admin.execute(
        "select public, file_size_limit, allowed_mime_types from storage.buckets where id = 'audios-whatsapp'").fetchone()
    assert publica is False
    assert limite == 25 * 1024 * 1024
    assert tipos == ["audio/*"]


def test_el_bot_sube_y_lee_en_la_carpeta_de_audios(conn):
    como(conn, "authenticated", BOT)
    nombre = f"{uuid.uuid4()}/2026/12/{uuid.uuid4()}.ogg"
    subir(conn, nombre=nombre)
    assert conn.execute("select count(*) from storage.objects where name = %s", (nombre,)).fetchone()[0] == 1


def test_el_bot_no_sube_en_otra_carpeta(conn, otra_carpeta):
    como(conn, "authenticated", BOT)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        subir(conn, "otra")


def test_el_bot_no_reemplaza_ni_borra_audios(conn, admin):
    admin.execute("insert into storage.objects (bucket_id, name) values ('audios-whatsapp', 'fijo/audio.ogg')")
    como(conn, "authenticated", BOT)
    assert conn.execute("update storage.objects set name = 'otro.ogg' where name = 'fijo/audio.ogg'").rowcount == 0
    assert conn.execute("delete from storage.objects where name = 'fijo/audio.ogg'").rowcount == 0


@pytest.mark.parametrize("claims", [PERSONA, FALSO], ids=["usuario_comun", "marca_en_user_metadata"])
def test_otra_cuenta_no_sube_ni_ve_audios(conn, admin, claims):
    """user_metadata lo puede cambiar el propio usuario: la marca solo vale en app_metadata."""
    admin.execute("insert into storage.objects (bucket_id, name) values ('audios-whatsapp', 'ajeno/audio.ogg')")
    como(conn, "authenticated", claims)
    assert conn.execute("select count(*) from storage.objects").fetchone()[0] == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        subir(conn)


def test_sin_sesion_no_entra(conn, admin):
    admin.execute("insert into storage.objects (bucket_id, name) values ('audios-whatsapp', 'anon/audio.ogg')")
    como(conn, "anon", None)
    assert conn.execute("select count(*) from storage.objects").fetchone()[0] == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        subir(conn)


# Fotos y PDF de facturas (28/12/2026): otra carpeta, las mismas reglas -------------------------------------------------

DOCUMENTOS = "documentos-whatsapp"


def test_la_carpeta_de_documentos_es_privada_y_solo_de_fotos_y_pdf(admin):
    assert admin.execute("select public, file_size_limit, allowed_mime_types from storage.buckets where id = %s",
                         (DOCUMENTOS,)).fetchone() == (False, 25 * 1024 * 1024,
                                                       ["image/jpeg", "image/png", "image/webp", "application/pdf"])


def test_el_bot_sube_y_lee_documentos_y_no_los_cambia(conn):
    como(conn, "authenticated", BOT)
    nombre = f"{uuid.uuid4()}/2026/12/{uuid.uuid4()}.pdf"
    subir(conn, DOCUMENTOS, nombre)
    assert conn.execute("select count(*) from storage.objects where name = %s", (nombre,)).fetchone()[0] == 1
    assert conn.execute("update storage.objects set name = 'otro.pdf' where name = %s", (nombre,)).rowcount == 0
    assert conn.execute("delete from storage.objects where name = %s", (nombre,)).rowcount == 0


@pytest.mark.parametrize("rol, claims", [("authenticated", PERSONA), ("authenticated", FALSO), ("anon", None)])
def test_nadie_mas_sube_ni_ve_documentos(conn, admin, rol, claims):
    admin.execute("insert into storage.objects (bucket_id, name) values (%s, 'ajeno/f.pdf')", (DOCUMENTOS,))
    como(conn, rol, claims)
    assert conn.execute("select count(*) from storage.objects").fetchone()[0] == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        subir(conn, DOCUMENTOS)
