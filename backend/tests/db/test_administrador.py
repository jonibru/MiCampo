"""Administrador de plataforma: entra a un establecimiento por vez, con registro (RF-42, RNF-16, RNF-18)."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, nuevo_telefono, uno


@pytest.fixture(scope="module")
def admin_usuario(admin):
    u = admin.execute("insert into usuario (nombre, telefono_whatsapp, es_administrador) values ('Admin', %s, true) "
                      "returning id", (nuevo_telefono(),)).fetchone()[0]
    return u


@pytest.fixture(scope="module")
def dos(admin):
    a, b = crear_establecimiento(admin, "Admin A"), crear_establecimiento(admin, "Admin B")
    admin.execute("insert into lluvia (establecimiento_id, fecha, mm, creado_por, origen) values "
                  "(%s, '2026-12-01', 10, %s, 'panel'), (%s, '2026-12-01', 99, %s, 'panel')",
                  (a["est"], a["dueno"], b["est"], b["dueno"]))
    return a, b


def entrar(app, usuario, est):
    ctx(app, usuario, None)
    app.execute("select app.entrar_como_administrador(%s)", (est,))


def test_todas_las_tablas_de_cargas_aceptan_el_origen_administrador(admin):
    viejos = filas(admin, "select conrelid::regclass::text from pg_constraint where contype = 'c' "
                          "and pg_get_constraintdef(oid) like '%%origen = ANY%%' and pg_get_constraintdef(oid) not like '%%administrador%%'")
    assert viejos == []
    # Una por cada tabla de cargas (las que tienen origen y creado_por).
    assert uno(admin, "select count(*) from pg_constraint where contype = 'c' "
                      "and pg_get_constraintdef(oid) like '%%origen = ANY%%administrador%%'") == uno(admin, """
        select count(*) from information_schema.tables t where t.table_schema = 'public'
          and exists (select 1 from information_schema.columns c where c.table_schema = 'public'
                      and c.table_name = t.table_name and c.column_name = 'origen')
          and exists (select 1 from information_schema.columns c where c.table_schema = 'public'
                      and c.table_name = t.table_name and c.column_name = 'creado_por')""")


def test_el_backend_no_puede_darse_la_marca(app, dos):
    a, _ = dos
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "update usuario set es_administrador = true where id = %s", a["dueno"])


def test_un_usuario_comun_no_entra_a_un_establecimiento_ajeno(app, dos):
    a, b = dos
    ctx(app, a["dueno"], None)
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.entrar_como_administrador(%s)", b["est"])
    # Tampoco pidiendo el origen ni armando el contexto a mano.
    falla(app, psycopg.errors.InvalidParameterValue, "select app.fijar_contexto(%s, %s, 'administrador')", a["dueno"], b["est"])
    app.execute("select set_config('app.administrador', %s, true)", (str(b["est"]),))
    ctx(app, a["dueno"], b["est"])
    assert uno(app, "select count(*) from lluvia") == 0


def test_un_usuario_comun_que_arma_el_modo_a_mano_no_ve_nada(app, dos):
    a, b = dos
    app.execute("select app.fijar_contexto(%s, %s, 'panel')", (a["dueno"], b["est"]))
    app.execute("select set_config('app.administrador', %s, true)", (str(b["est"]),))
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select count(*) from lluvia") == 0


def test_el_administrador_ve_solo_el_establecimiento_al_que_entro(app, admin_usuario, dos):
    a, b = dos
    ctx(app, admin_usuario, a["est"])                   # sin entrar, aunque pida el establecimiento: nada
    assert uno(app, "select count(*) from lluvia") == 0
    entrar(app, admin_usuario, a["est"])
    assert [r[0] for r in filas(app, "select mm from lluvia")] == [10]
    assert uno(app, "select app.es_dueno()") is True
    assert uno(app, "select app.visibilidad()") == "todo"


def test_volver_a_fijar_el_contexto_saca_del_modo_administrador(app, admin_usuario, dos):
    a, b = dos
    entrar(app, admin_usuario, a["est"])
    ctx(app, admin_usuario, b["est"])                   # cambiar de establecimiento sin entrar de nuevo
    assert uno(app, "select count(*) from lluvia") == 0
    ctx(app, admin_usuario, a["est"])                   # ni volver al mismo
    assert uno(app, "select count(*) from lluvia") == 0


def test_lo_que_carga_el_administrador_lleva_su_origen_y_queda_auditado(app, admin, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    lluvia = uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-02', 5) returning id", a["est"])
    assert filas(app, "select origen, creado_por from lluvia where id = %s", lluvia) == [("administrador", admin_usuario)]
    app.commit()
    assert filas(admin, "select origen, usuario_id from auditoria where registro_id = %s and accion = 'insert'", lluvia) == [
        ("administrador", admin_usuario)]
    admin.execute("update lluvia set anulada_en = now(), anulada_por = creado_por where id = %s", (lluvia,))


def test_cada_ingreso_queda_registrado_y_lo_ve_el_dueno(app, admin, admin_usuario, dos):
    """RNF-18: el ingreso se registra y se informa al dueño (historial, RF-38)."""
    a, b = dos
    antes = uno(admin, "select count(*) from auditoria where establecimiento_id = %s and accion = 'ingreso'", a["est"])
    entrar(app, admin_usuario, a["est"])
    app.commit()
    assert uno(admin, "select count(*) from auditoria where establecimiento_id = %s and accion = 'ingreso'", a["est"]) == antes + 1
    ctx(app, a["dueno"], a["est"])
    assert filas(app, "select usuario_id, origen from auditoria where accion = 'ingreso' order by creado_en desc limit 1") == [
        (admin_usuario, "administrador")]
    ctx(app, b["dueno"], b["est"])                       # el ingreso a A no aparece en B
    assert uno(app, "select count(*) from auditoria where accion = 'ingreso' and establecimiento_id = %s", a["est"]) == 0
    app.rollback()


def test_un_administrador_dado_de_baja_no_entra(app, admin, dos):
    a, _ = dos
    baja = admin.execute("insert into usuario (nombre, telefono_whatsapp, es_administrador, activo) "
                         "values ('Admin baja', %s, true, false) returning id", (nuevo_telefono(),)).fetchone()[0]
    ctx(app, baja, None)
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.entrar_como_administrador(%s)", a["est"])


def test_entrar_a_un_establecimiento_que_no_existe(app, admin_usuario):
    ctx(app, admin_usuario, None)
    falla(app, psycopg.errors.InvalidParameterValue,
          "select app.entrar_como_administrador('00000000-0000-0000-0000-000000000000')")


def test_soy_administrador(app, admin_usuario, dos):
    a, _ = dos
    ctx(app, admin_usuario, None)
    assert uno(app, "select app.soy_administrador()") is True
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select app.soy_administrador()") is False


def test_toda_tabla_de_cargas_controla_el_origen_administrador(admin):
    """Las tablas con origen y creado_por tienen el trigger origen_de_carga (también las que se creen después, vía
    app.proteger_tabla)."""
    sin_trigger = filas(admin, """
        select t.table_name from information_schema.tables t
        where t.table_schema = 'public'
          and exists (select 1 from information_schema.columns c where c.table_schema = 'public'
                      and c.table_name = t.table_name and c.column_name = 'origen')
          and exists (select 1 from information_schema.columns c where c.table_schema = 'public'
                      and c.table_name = t.table_name and c.column_name = 'creado_por')
          and not exists (select 1 from pg_trigger g where g.tgrelid = ('public.' || t.table_name)::regclass
                          and g.tgfoid = 'app.origen_de_carga'::regproc)""")
    assert sin_trigger == []


def test_proteger_tabla_le_pone_el_control_de_origen_a_una_tabla_nueva(admin):
    admin.execute("create table public.carga_de_prueba (id uuid primary key default gen_random_uuid(), "
                  "establecimiento_id uuid not null, creado_por uuid not null, origen text not null)")
    try:
        admin.execute("select app.proteger_tabla('public.carga_de_prueba', p_carga => true)")
        assert uno(admin, "select count(*) from pg_trigger where tgrelid = 'public.carga_de_prueba'::regclass "
                          "and tgfoid = 'app.origen_de_carga'::regproc") == 1
    finally:
        admin.execute("drop table public.carga_de_prueba")


def test_en_modo_administrador_no_se_carga_con_otro_origen(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into lluvia (establecimiento_id, fecha, mm, origen) values (%s, '2026-12-02', 5, 'panel')", a["est"])


def test_armar_el_modo_a_mano_con_origen_y_todo_no_alcanza(app, admin_usuario, dos):
    """RNF-18: sin el ingreso registrado en esta transacción no hay modo administrador."""
    a, _ = dos
    ctx(app, admin_usuario, a["est"])
    app.execute("select set_config('app.origen', 'administrador', true), set_config('app.administrador', %s, true)",
                (str(a["est"]),))
    assert uno(app, "select app.es_miembro()") is False
    assert uno(app, "select count(*) from lluvia") == 0
    app.rollback()


# Alcance: el administrador solo corrige datos (decisión del equipo, 3/12/2026) ------------------------------------

@pytest.fixture
def con_mensaje(admin, dos):
    a, _ = dos
    m = admin.execute("select mensaje_id from app.encolar_mensaje('whatsapp', %s, (select telefono_whatsapp from usuario "
                      "where id = %s), 'texto', 'llovieron 10', null, now())", (f"wamid.{nuevo_telefono()}", a["dueno"])
                      ).fetchone()[0]
    return a, m


@pytest.mark.parametrize("sql, param", [
    ("select app.invitar_encargado('Nuevo', '+5491100000001')", None),
    ("update membresia set activa = false where usuario_id = %s", "dueno"),
    ("update membresia set rol = 'dueno' where usuario_id = %s", "encargado"),
    ("update usuario set nombre = 'Otro' where id = %s", "dueno"),
    ("update establecimiento set nombre = 'Otro' where id = %s", "est"),
    ("update establecimiento set visibilidad_encargado = 'todo' where id = %s", "est"),
    ("update establecimiento set equipos_pulverizacion = array['dron'] where id = %s", "est"),
])
def test_el_administrador_no_toca_personas_ni_configuracion(app, admin, admin_usuario, dos, sql, param):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, sql, *([a[param]] if param else []))
    assert uno(admin, "select count(*) from membresia where establecimiento_id = %s and activa", a["est"]) == 2


def test_el_administrador_no_lee_los_mensajes_del_bot(app, admin_usuario, con_mensaje):
    a, m = con_mensaje
    entrar(app, admin_usuario, a["est"])
    assert uno(app, "select count(*) from mensaje_bot") == 0
    assert uno(app, "select count(*) from evento_bot") == 0
    app.rollback()
    ctx(app, a["dueno"], a["est"])                       # el dueño los sigue viendo
    assert uno(app, "select count(*) from mensaje_bot where id = %s", m) == 1
    app.rollback()


def test_el_administrador_si_corrige_datos_y_ve_el_historial(app, admin_usuario, dos):
    a, _ = dos
    entrar(app, admin_usuario, a["est"])
    lluvia = uno(app, "select id from lluvia where establecimiento_id = %s and anulada_en is null limit 1", a["est"])
    app.execute("update lluvia set anulada_en = now(), anulada_por = app.usuario_id() where id = %s", (lluvia,))
    uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-12-01', 12) returning id", a["est"])
    app.execute("update lote set nombre = 'Lote corregido' where id = %s", (a["lote"],))
    assert uno(app, "select count(*) from auditoria where establecimiento_id = %s", a["est"]) > 0
    app.rollback()
