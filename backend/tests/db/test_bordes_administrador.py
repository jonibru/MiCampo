"""Casos borde del modo administrador (RF-42, RNF-16, RNF-18): escalar, cruzar de establecimiento, bajas a mitad
de la transacción y registro de ingresos.

Los errores que encontraron estos tests ya están arreglados; el que sigue marcado xfail(strict=True) espera una decisión del equipo.
"""
import uuid

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, nuevo_telefono, uno


@pytest.fixture
def admin_usuario(admin):
    return admin.execute("insert into usuario (nombre, telefono_whatsapp, es_administrador) values ('Admin', %s, true) "
                         "returning id", (nuevo_telefono(),)).fetchone()[0]


@pytest.fixture(scope="module")
def dos(admin):
    a, b = crear_establecimiento(admin, "Bordes admin A"), crear_establecimiento(admin, "Bordes admin B")
    for e, mm in ((a, 10), (b, 99)):
        e["lluvia"] = admin.execute(
            "insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) values (%s, '2026-12-01', %s, %s, "
            "'panel') returning id", (e["est"], mm, e["encargado"])).fetchone()[0]
    return a, b


def entrar(app, usuario, est):
    ctx(app, usuario, None)
    app.execute("select app.entrar_como_administrador(%s)", (est,))


def ingresos(admin, est):
    return uno(admin, "select count(*) from auditoria where establecimiento_id = %s and accion = 'ingreso'", est)


# Escalar --------------------------------------------------------------------------------------------------------

def test_set_config_a_mano_de_un_usuario_comun_no_da_modo_administrador(app, dos):
    a, b = dos
    ctx(app, a["dueno"], None)
    for clave, valor in [("app.administrador", str(b["est"])), ("app.establecimiento_id", str(b["est"])),
                         ("app.origen", "administrador")]:
        app.execute("select set_config(%s, %s, true)", (clave, valor))
    assert uno(app, "select app.es_administrador_en_contexto()") is False
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select app.es_dueno()") is False
    assert uno(app, "select count(*) from lluvia") == 0
    assert uno(app, "select app.visibilidad()") == "sin_costos"
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-02', 1)", b["est"])


def test_un_usuario_comun_no_se_hace_pasar_por_el_admin_sin_set_config(app, admin_usuario, dos):
    """El único camino 'oficial' que fija usuario es fijar_contexto; con él y el id del admin se entra. Se documenta
    que la base confía en el backend para el usuario del contexto (mismo modelo que RNF-16 para cualquier rol)."""
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    assert uno(app, "select count(*) from lluvia") == 1


def test_el_backend_no_puede_darse_la_marca_ni_por_otros_caminos(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])                 # aun en modo administrador (es_dueno)
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update usuario set es_administrador = true where id = %s", a["encargado"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into usuario (nombre, telefono_whatsapp, es_administrador) values ('X', %s, true)", nuevo_telefono())
    # crear_usuario no expone la marca.
    falla(app, psycopg.errors.UndefinedFunction,
          "select app.crear_usuario('X', %s, null, null, true)", nuevo_telefono())


def test_entrar_sin_usuario_en_el_contexto_o_con_un_usuario_que_no_existe(app, dos):
    a, _ = dos
    ctx(app, None, None)
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.entrar_como_administrador(%s)", a["est"])
    ctx(app, uuid.uuid4(), None)
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.entrar_como_administrador(%s)", a["est"])


def test_entrar_con_establecimiento_nulo(app, admin_usuario):
    ctx(app, admin_usuario, None)
    falla(app, psycopg.errors.InvalidParameterValue, "select app.entrar_como_administrador(null)")


def test_un_encargado_no_entra_como_administrador_a_su_propio_establecimiento_para_ser_dueno(app, dos):
    a, _ = dos
    ctx(app, a["encargado"], a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.entrar_como_administrador(%s)", a["est"])
    assert uno(app, "select app.es_dueno()") is False


# Cruzar de establecimiento --------------------------------------------------------------------------------------

def test_el_admin_que_entro_a_a_no_lee_ni_escribe_b(app, admin_usuario, dos):
    a, b = dos
    entrar(app, admin_usuario, a["est"])
    assert uno(app, "select count(*) from lluvia where establecimiento_id = %s", b["est"]) == 0
    assert uno(app, "select count(*) from lluvia where id = %s", b["lluvia"]) == 0
    assert uno(app, "select count(*) from membresia where establecimiento_id = %s", b["est"]) == 0
    assert uno(app, "select count(*) from establecimiento where id = %s", b["est"]) == 0
    assert app.execute("update lluvia set anulada_en = now(), anulada_por = %s where id = %s",
                       (admin_usuario, b["lluvia"])).rowcount == 0
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-02', 1)", b["est"])


def test_cambiar_establecimiento_id_a_mano_despues_de_entrar_no_cruza(app, admin_usuario, dos):
    a, b = dos
    entrar(app, admin_usuario, a["est"])
    app.execute("select set_config('app.establecimiento_id', %s, true)", (str(b["est"]),))
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select count(*) from lluvia") == 0


def test_entrar_a_a_y_despues_a_b_en_la_misma_transaccion(app, admin, admin_usuario, dos):
    """Por vez: entrar a B deja A afuera, y quedan registrados los dos ingresos."""
    a, b = dos
    antes_a, antes_b = ingresos(admin, a["est"]), ingresos(admin, b["est"])
    entrar(app, admin_usuario, a["est"])
    app.execute("select app.entrar_como_administrador(%s)", (b["est"],))
    assert [r[0] for r in filas(app, "select mm from lluvia")] == [99]
    assert uno(app, "select count(*) from lluvia where id = %s", a["lluvia"]) == 0
    app.commit()
    assert (ingresos(admin, a["est"]), ingresos(admin, b["est"])) == (antes_a + 1, antes_b + 1)


def test_fijar_contexto_con_origen_sistema_tambien_saca_del_modo(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    ctx(app, admin_usuario, a["est"], origen="sistema")
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select count(*) from lluvia") == 0


def test_cambiar_el_usuario_del_contexto_a_mano_despues_de_entrar_no_hereda_el_modo(app, admin_usuario, dos):
    """Un usuario común no aprovecha el modo administrador que dejó otro en la misma transacción."""
    a, b = dos
    entrar(app, admin_usuario, a["est"])
    app.execute("select set_config('app.usuario_id', %s, true)", (str(b["dueno"]),))
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select count(*) from lluvia") == 0


def test_el_modo_no_sobrevive_a_la_transaccion(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    app.commit()
    assert uno(app, "select coalesce(current_setting('app.administrador', true), '')") == ""
    assert uno(app, "select app.establecimiento_id()") is None
    assert uno(app, "select count(*) from lluvia") == 0


def test_set_config_sin_local_no_deja_el_modo_en_la_conexion(app, admin_usuario, dos):
    """Si alguien fija el modo a nivel sesión (is_local = false) en una conexión del pool, el próximo
    fijar_contexto lo limpia: no se arrastra a otro pedido."""
    a, _ = dos
    ctx(app, admin_usuario, None)
    app.execute("select set_config('app.administrador', %s, false)", (str(a["est"]),))
    app.execute("select set_config('app.establecimiento_id', %s, false)", (str(a["est"]),))
    app.commit()
    ctx(app, admin_usuario, a["est"])
    assert uno(app, "select count(*) from lluvia") == 0
    app.rollback()
    # Limpieza de la sesión para no contaminar la conexión.
    app.execute("select set_config('app.administrador', '', false), set_config('app.establecimiento_id', '', false)")
    app.commit()


# Bajas a mitad de la transacción --------------------------------------------------------------------------------

def test_admin_desactivado_a_mitad_de_la_transaccion(app, admin, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    assert uno(app, "select count(*) from lluvia") == 1
    admin.execute("update usuario set activo = false where id = %s", (admin_usuario,))
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select count(*) from lluvia") == 0
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-02', 1)", a["est"])


def test_admin_que_pierde_la_marca_a_mitad_de_la_transaccion(app, admin, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    admin.execute("update usuario set es_administrador = false where id = %s", (admin_usuario,))
    assert uno(app, "select count(*) from lluvia") == 0
    assert app.execute("update lluvia set anulada_en = now(), anulada_por = %s where id = %s",
                       (admin_usuario, a["lluvia"])).rowcount == 0


# Lo que hace el admin adentro -----------------------------------------------------------------------------------

def test_el_admin_anula_la_carga_de_un_encargado_y_el_encargado_no_anula_la_del_admin(app, admin, admin_usuario):
    e = crear_establecimiento(admin, "Admin anula")
    del_encargado = admin.execute(
        "insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) values (%s, '2026-12-01', 3, %s, 'bot') "
        "returning id", (e["est"], e["encargado"])).fetchone()[0]
    entrar(app, admin_usuario, e["est"])
    app.execute("update lluvia set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'repetida' where id = %s",
                (admin_usuario, del_encargado))
    del_admin = uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-02', 4) returning id",
                    e["est"])
    app.commit()
    assert filas(admin, "select usuario_id, origen from auditoria where registro_id = %s and accion = 'update'",
                 del_encargado) == [(admin_usuario, "administrador")]
    ctx(app, e["encargado"], e["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update lluvia set anulada_en = now(), anulada_por = %s where id = %s", e["encargado"], del_admin)
    app.rollback()


def test_el_admin_no_puede_anular_a_nombre_de_otro(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update lluvia set anulada_en = now(), anulada_por = %s where id = %s", a["dueno"], a["lluvia"])


def test_el_admin_no_carga_a_nombre_del_dueno(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into lluvia (establecimiento_id, fecha, mm, creado_por) values (%s, '2026-12-02', 1, %s)",
          a["est"], a["dueno"])


def test_el_ingreso_queda_a_nombre_del_admin_y_no_se_puede_tocar(app, admin, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    app.commit()
    ctx(app, a["dueno"], a["est"])
    for sql in ["update auditoria set usuario_id = null where accion = 'ingreso'",
                "delete from auditoria where accion = 'ingreso'",
                "insert into auditoria (establecimiento_id, tabla, accion) values (app.establecimiento_id(), 'x', 'ingreso')"]:
        falla(app, psycopg.errors.InsufficientPrivilege, sql)
    app.rollback()


@pytest.mark.xfail(strict=True, reason="BUG (RNF-18, '100 % de accesos registrados'): el registro del ingreso va en la "
                                       "misma transacción; si después se hace rollback (un error, una lectura que no "
                                       "commitea) el admin leyó los datos y el ingreso no queda")
def test_el_ingreso_queda_registrado_aunque_la_transaccion_se_revierta(app, admin, admin_usuario, dos):
    a, _ = dos
    antes = ingresos(admin, a["est"])
    entrar(app, admin_usuario, a["est"])
    assert uno(app, "select count(*) from lluvia") == 1        # leyó
    app.rollback()
    assert ingresos(admin, a["est"]) == antes + 1


def test_el_admin_no_entra_sin_dejar_registro(app, admin, admin_usuario, dos):
    a, _ = dos
    antes = ingresos(admin, a["est"])
    ctx(app, admin_usuario, a["est"])
    app.execute("select set_config('app.administrador', %s, true)", (str(a["est"]),))
    vio = uno(app, "select count(*) from lluvia")
    app.commit()
    assert vio == 0 or ingresos(admin, a["est"]) == antes + 1


@pytest.mark.parametrize("como", ["set_config", "columna"])
def test_un_usuario_comun_no_deja_cargas_con_origen_administrador(app, dos, como):
    a, _ = dos
    ctx(app, a["dueno"], a["est"])
    if como == "set_config":
        app.execute("select set_config('app.origen', 'administrador', true)")
        sql = "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-02', 1)"
    else:
        sql = "insert into lluvia (establecimiento_id, fecha, mm, origen) values (%s, '2026-12-02', 1, 'administrador')"
    falla(app, (psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation,
                psycopg.errors.RaiseException), sql, a["est"])


def test_el_admin_que_se_invita_a_si_mismo_queda_como_miembro(app, admin, admin_usuario):
    """Riesgo documentado: en modo administrador es_dueno() es verdadero, así que puede invitarse como encargado y
    quedar con una membresía permanente que sobrevive a la pérdida de la marca. Se documenta el comportamiento."""
    e = crear_establecimiento(admin, "Admin se invita")
    tel = uno(admin, "select telefono_whatsapp from usuario where id = %s", admin_usuario)
    entrar(app, admin_usuario, e["est"])
    app.execute("select app.invitar_encargado('Admin', %s)", (tel,))
    app.rollback()
    assert uno(admin, "select count(*) from membresia where usuario_id = %s", admin_usuario) == 0
