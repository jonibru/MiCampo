"""Casos borde de la migración de costos del establecimiento, cosecha y granos, y auditoría global.

Lo que intenta romper: aislamiento entre establecimientos (RNF-16), el cambio de app.auditar (RNF-05),
las reglas de carga (RN-09), los checks de cosecha y movimiento_grano (RN-20, RN-27, RN-33), los costos
generales (RN-15) y la plata (NUMERIC, redondeos, valores no finitos).

Los tests marcados xfail(strict=True) documentan un error real: pasan a fallar (XPASS) cuando se arregle.
"""
import random
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

import psycopg
import pytest
import test_contrato
from helpers import crear_establecimiento, ctx, falla, filas, uno

NUEVAS = ["empleado", "costo_general", "acopio", "cosecha", "movimiento_grano"]
CARGAS = ["costo_general", "cosecha", "movimiento_grano"]


class _Deshacer(Exception):
    """Revierte lo que hizo el administrador dentro de una transacción."""


# Datos ----------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def g(admin):
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    maiz = uno(admin, "select id from cultivo where nombre = 'Maíz'")
    datos = {}
    for clave in ("A", "B"):
        e = crear_establecimiento(admin, f"Bordes granos {clave}")
        e["soja"], e["maiz"] = soja, maiz
        e["ciclo"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                                "fecha_inicio, estado) values (%s, %s, %s, 2026, 100, '2026-11-01', 'abierto') returning id",
                         e["est"], e["lote"], soja)
        lote2 = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Lote P', 50) "
                           "returning id", e["est"], e["campo"])
        # En preparación, con el cultivo planeado pero sin siembra (RN-02).
        e["ciclo_planeado"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, ha_limpias, fecha_inicio) "
                                         "values (%s, %s, %s, 50, '2026-11-01') returning id", e["est"], lote2, maiz)
        e["acopio"] = uno(admin, "insert into acopio (establecimiento_id, nombre) values (%s, 'Acopio Norte') returning id",
                          e["est"])
        e["empleado"] = uno(admin, "insert into empleado (establecimiento_id, nombre, sueldo_mensual_usd) "
                                   "values (%s, 'José Pérez', 900) returning id", e["est"])
        datos[clave] = e
    return datos


def insertar(conn, tabla, **valores):
    cols = list(valores)
    return uno(conn, f"insert into {tabla} ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
               *valores.values())


def cosecha(app, e, **extra):
    return insertar(app, "cosecha", **{"establecimiento_id": e["est"], "ciclo_id": e["ciclo"], "fecha": "2027-04-10",
                                       "kg": 30000, "destino": "bolson", **extra})


def movimiento(app, e, clase, **extra):
    base = {"ajuste": {"desde": "bolson"},
            "envio": {"desde": "bolson", "hacia": "acopio", "acopio_id": e["acopio"], "camiones": 1},
            "venta": {"desde": "acopio", "hacia": "vendido", "acopio_id": e["acopio"], "precio_bruto_t_usd": 300}}[clase]
    return insertar(app, "movimiento_grano", **{"establecimiento_id": e["est"], "cultivo_id": e["soja"],
                                                "fecha": "2027-04-20", "kg": 10000, "tipo": clase, **base, **extra})


def costo(app, e, **extra):
    return insertar(app, "costo_general", **{"establecimiento_id": e["est"], "mes": "2026-11-01", "tipo": "otro",
                                             "monto_usd": 150, **extra})


def nueva_fila(app, e, tabla):
    if tabla == "empleado":
        return insertar(app, "empleado", establecimiento_id=e["est"], nombre="Bordes", sueldo_mensual_usd=800)
    if tabla == "acopio":
        return insertar(app, "acopio", establecimiento_id=e["est"], nombre="Acopio Bordes")
    if tabla == "costo_general":
        return costo(app, e)
    if tabla == "cosecha":
        return cosecha(app, e)
    return movimiento(app, e, "ajuste")


def rechaza(app, error, funcion, *args, **kwargs):
    with pytest.raises(error):
        with app.transaction():
            funcion(*args, **kwargs)


# =====================================================================================================
# Aislamiento entre establecimientos (RNF-16)
# =====================================================================================================

@pytest.mark.parametrize("tabla", NUEVAS)
def test_sin_contexto_no_se_carga_ni_se_modifica_nada(app, g, tabla):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    id_a = nueva_fila(app, a, tabla)
    ctx(app, None, None)
    assert uno(app, f"select count(*) from {tabla} where id = %s", id_a) == 0
    columna = {"empleado": "activo = false", "acopio": "nombre = 'x'"}.get(tabla, "motivo_anulacion = 'x'")
    assert app.execute(f"update {tabla} set {columna} where id = %s", (id_a,)).rowcount == 0
    rechaza(app, psycopg.errors.InsufficientPrivilege, nueva_fila, app, a, tabla)


@pytest.mark.parametrize("tabla", NUEVAS)
def test_un_usuario_con_un_establecimiento_ajeno_en_el_contexto_no_ve_ni_carga(app, g, tabla):
    """El dueño de A fija el establecimiento B (no es miembro): no ve, no toca y no carga en B."""
    a, b = g["A"], g["B"]
    ctx(app, b["dueno"], b["est"])
    id_b = nueva_fila(app, b, tabla)
    ctx(app, a["dueno"], b["est"])
    assert uno(app, f"select count(*) from {tabla}") == 0
    columna = {"empleado": "activo = false", "acopio": "nombre = 'x'"}.get(tabla, "motivo_anulacion = 'x'")
    assert app.execute(f"update {tabla} set {columna} where id = %s", (id_b,)).rowcount == 0
    rechaza(app, psycopg.errors.InsufficientPrivilege, nueva_fila, app, b, tabla)


@pytest.mark.parametrize("tabla", NUEVAS)
def test_no_se_puede_mudar_una_fila_a_otro_establecimiento(app, g, tabla):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    id_a = nueva_fila(app, a, tabla)
    falla(app, psycopg.errors.InsufficientPrivilege,
          f"update {tabla} set establecimiento_id = %s where id = %s", b["est"], id_a)


def test_un_miembro_dado_de_baja_pierde_el_acceso_en_el_momento(app, admin):
    e = crear_establecimiento(admin, "Bordes baja")
    admin.execute("insert into acopio (establecimiento_id, nombre) values (%s, 'Acopio X')", (e["est"],))
    admin.execute("update membresia set activa = false where usuario_id = %s", (e["encargado"],))
    ctx(app, e["encargado"], e["est"])
    assert uno(app, "select count(*) from acopio") == 0
    rechaza(app, psycopg.errors.InsufficientPrivilege, nueva_fila, app, e, "acopio")
    rechaza(app, psycopg.errors.InsufficientPrivilege, nueva_fila, app, e, "costo_general")
    admin.execute("update usuario set activo = false where id = %s", (e["dueno"],))
    ctx(app, e["dueno"], e["est"])
    assert uno(app, "select count(*) from acopio") == 0
    rechaza(app, psycopg.errors.InsufficientPrivilege, nueva_fila, app, e, "empleado")


def test_mas_referencias_cruzadas_rechazadas(app, g):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.ForeignKeyViolation, movimiento, app, a, "ajuste", desde="acopio", acopio_id=b["acopio"])
    rechaza(app, psycopg.errors.ForeignKeyViolation, movimiento, app, a, "venta", desde="bolson", camiones=1,
            acopio_id=b["acopio"])
    rechaza(app, psycopg.errors.ForeignKeyViolation, costo, app, a, tipo="viatico", empleado_id=b["empleado"])


def test_una_cosecha_en_un_ciclo_ajeno_no_filtra_su_cultivo(app, g):
    """El trigger de la cosecha no debe revelar datos del ciclo de B (ni su cultivo) al rechazar."""
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    with pytest.raises(psycopg.Error) as err:
        with app.transaction():
            cosecha(app, a, ciclo_id=b["ciclo"], cultivo_id=a["maiz"])
    assert "Soja" not in str(err.value)
    assert isinstance(err.value, (psycopg.errors.ForeignKeyViolation, psycopg.errors.NotNullViolation))


def test_el_encargado_puede_borrar_un_acopio_libre_pero_no_uno_de_otro_establecimiento(app, g):
    a, b = g["A"], g["B"]
    ctx(app, a["encargado"], a["est"])
    libre = nueva_fila(app, a, "acopio")
    assert app.execute("delete from acopio where id = %s", (b["acopio"],)).rowcount == 0
    assert app.execute("delete from acopio where id = %s", (libre,)).rowcount == 1


def test_un_acopio_usado_solo_por_una_cosecha_no_se_borra(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    acopio = nueva_fila(app, a, "acopio")
    cosecha(app, a, destino="acopio", acopio_id=acopio)
    falla(app, psycopg.errors.ForeignKeyViolation, "delete from acopio where id = %s", acopio)


def test_un_acopio_usado_por_una_carga_anulada_tampoco_se_borra(app, g):
    """RN-07/RN-09: la carga anulada sigue existiendo y apunta al acopio."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    acopio = nueva_fila(app, a, "acopio")
    m = movimiento(app, a, "envio", acopio_id=acopio)
    app.execute("update movimiento_grano set anulada_en = now(), anulada_por = %s where id = %s", (a["dueno"], m))
    falla(app, psycopg.errors.ForeignKeyViolation, "delete from acopio where id = %s", acopio)


# =====================================================================================================
# Auditoría: el cambio de app.auditar (RNF-05)
# =====================================================================================================

def test_app_auditar_sigue_siendo_security_definer_y_sin_permiso_para_el_backend(admin):
    secdef, config = filas(admin, "select prosecdef, proconfig from pg_proc where oid = 'app.auditar()'::regprocedure")[0]
    assert secdef and config == ["search_path=\"\""]
    assert not uno(admin, "select has_function_privilege('micampo_app', 'app.auditar()', 'execute')")


def test_ninguna_tabla_de_un_establecimiento_audita_en_modo_global(admin):
    """El modo 'global' deja la fila sin establecimiento: el dueño no la vería. Solo catálogo y tipo de cambio."""
    con_global = {r[0] for r in filas(admin, """
        select t.tgrelid::regclass::text from pg_trigger t join pg_proc p on p.oid = t.tgfoid
        where p.proname = 'auditar' and not t.tgisinternal and t.tgnargs > 0""")}
    assert con_global == {"catalogo_producto", "tipo_cambio"}


def _auditoria(conn, tabla, registro, acciones=("insert", "update", "delete")):
    return filas(conn, "select accion, establecimiento_id from auditoria where tabla = %s and registro_id = %s "
                       "and accion = any(%s) and creado_en = now() order by accion desc", tabla, registro, list(acciones))


def test_las_tablas_existentes_siguen_auditando_con_su_establecimiento(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    campo = uno(app, "insert into campo (establecimiento_id, nombre) values (%s, 'Campo auditado') returning id", a["est"])
    lote = uno(app, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'L', 10) "
                    "returning id", a["est"], campo)
    lluvia = uno(app, "insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-11-20', 12) returning id", a["est"])
    compra = uno(app, "insert into compra (establecimiento_id, fecha) values (%s, '2026-11-20') returning id", a["est"])
    ref = uno(app, "insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor) "
                   "values (%s, 'flete', %s, 2026, 120) returning id", a["est"], a["soja"])
    app.execute("update ciclo set campana_anio = 2026 where id = %s", (a["ciclo"],))  # sin cambios: no audita
    app.execute("update establecimiento set nombre = nombre || ' (auditado)' where id = %s", (a["est"],))
    app.execute("update usuario set nombre = 'Dueño auditado' where id = %s", (a["dueno"],))
    app.execute("delete from lote where id = %s", (lote,))
    for tabla, id_, acciones in (("campo", campo, ["insert"]), ("lote", lote, ["insert", "delete"]),
                                 ("lluvia", lluvia, ["insert"]), ("compra", compra, ["insert"]),
                                 ("valor_referencia", ref, ["insert"]), ("establecimiento", a["est"], ["update"]),
                                 ("usuario", a["dueno"], ["update"])):
        assert _auditoria(app, tabla, id_) == [(acc, a["est"]) for acc in acciones], tabla


def test_invitar_un_encargado_audita_usuario_y_membresia_en_el_establecimiento(app, g):
    from helpers import nuevo_telefono
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    nuevo = uno(app, "select app.invitar_encargado('Invitado', %s)", nuevo_telefono())
    assert _auditoria(app, "usuario", nuevo) == [("insert", a["est"])]
    memb = uno(app, "select id from membresia where usuario_id = %s", nuevo)
    assert _auditoria(app, "membresia", memb) == [("insert", a["est"])]


def test_la_auditoria_de_las_tablas_nuevas_registra_anulaciones_y_cambios(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    c = costo(app, a, monto_usd=D("123.45"))
    app.execute("update costo_general set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'repetido' "
                "where id = %s", (a["dueno"], c))
    app.execute("update empleado set sueldo_mensual_usd = 1000 where id = %s", (a["empleado"],))
    filas_costo = filas(app, "select accion, antes, despues from auditoria where registro_id = %s order by accion", c)
    assert [f[0] for f in filas_costo] == ["insert", "update"]
    assert filas_costo[1][1]["anulada_en"] is None and filas_costo[1][2]["motivo_anulacion"] == "repetido"
    assert filas_costo[0][2]["monto_usd"] == 123.45
    antes, despues = filas(app, "select antes, despues from auditoria where registro_id = %s and accion = 'update'",
                           a["empleado"])[0]
    assert (antes["sueldo_mensual_usd"], despues["sueldo_mensual_usd"]) == (900, 1000)


def test_el_encargado_no_ve_la_auditoria_de_las_tablas_nuevas(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    id_ = costo(app, a)
    assert uno(app, "select count(*) from auditoria where registro_id = %s", id_) == 0
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select count(*) from auditoria where registro_id = %s", id_) == 1


def test_el_dueno_de_otro_establecimiento_no_ve_la_auditoria_ajena(app, g):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    id_ = movimiento(app, a, "venta")
    ctx(app, b["dueno"], b["est"])
    assert uno(app, "select count(*) from auditoria where registro_id = %s", id_) == 0


@pytest.mark.parametrize("sql", [
    "insert into auditoria (establecimiento_id, tabla, accion) values ('{est}', 'acopio', 'insert')",
    "insert into auditoria (establecimiento_id, tabla, accion) values (null, 'tipo_cambio', 'update')",
    "update auditoria set antes = null",
    "update auditoria set establecimiento_id = null",
    "delete from auditoria",
    "truncate auditoria",
])
def test_nadie_escribe_edita_ni_borra_la_auditoria_desde_el_backend(app, g, sql):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    costo(app, a)
    falla(app, psycopg.errors.InsufficientPrivilege, sql.format(est=a["est"]))


@pytest.mark.parametrize("sql", [
    "create trigger x after insert on public.lluvia for each row execute function app.auditar('global')",
    "alter table public.lluvia disable trigger lluvia_auditar",
    "alter table public.costo_general disable trigger all",
    "drop trigger costo_general_auditar on public.costo_general",
    "set local session_replication_role = replica",
    "create or replace function app.auditar() returns trigger language plpgsql as $$ begin return null; end $$",
    "create function public.x() returns int language sql as $$ select 1 $$",
])
def test_el_backend_no_puede_apagar_ni_desviar_la_auditoria(app, g, sql):
    """Forzar el modo 'global', apagar los triggers o reemplazar app.auditar escondería la auditoría."""
    ctx(app, g["A"]["dueno"], g["A"]["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, sql)


def test_el_backend_no_tiene_permiso_trigger_en_ninguna_tabla(admin):
    for oid, nombre in filas(admin, test_contrato.TABLAS_PUBLIC):
        assert not uno(admin, "select has_table_privilege('micampo_app', %s, 'trigger')", oid), nombre


def test_las_filas_globales_no_se_ven_ni_con_establecimiento_nulo_en_el_contexto(app, admin, g):
    with admin.transaction():
        t = uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values ('2032-01-01 11:00-03', 1500, 'manual') "
                       "returning id")
    try:
        for usuario, est in ((g["A"]["dueno"], None), (None, None), (g["A"]["dueno"], g["A"]["est"])):
            ctx(app, usuario, est)
            assert uno(app, "select count(*) from auditoria where registro_id = %s", t) == 0
            assert uno(app, "select count(*) from auditoria where establecimiento_id is null") == 0
    finally:
        admin.execute("delete from tipo_cambio where id = %s", (t,))


def test_el_borrado_de_una_fila_global_tambien_queda_auditado(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            t = uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values ('2032-01-02 11:00-03', 1500, "
                           "'manual') returning id")
            admin.execute("delete from tipo_cambio where id = %s", (t,))
            assert [f[0] for f in filas(admin, "select accion from auditoria where registro_id = %s order by accion desc",
                                        t)] == ["insert", "delete"]
            raise _Deshacer


# =====================================================================================================
# test_contrato sigue detectando tablas sin proteger
# =====================================================================================================

def _con_tabla_nueva(admin, ddl, chequeo):
    """Crea una tabla dentro de una transacción que se revierte y corre un chequeo del contrato."""
    with pytest.raises(_Deshacer):
        with admin.transaction():
            admin.execute(ddl)
            try:
                chequeo(admin)
            except AssertionError:
                raise _Deshacer
            raise AssertionError("el contrato no detectó la tabla mal protegida")


def test_el_contrato_detecta_una_tabla_sin_rls(admin):
    _con_tabla_nueva(admin, "create table public.zz_sin_rls (id uuid primary key, establecimiento_id uuid)",
                     test_contrato.test_todas_las_tablas_tienen_rls_forzado)


def test_el_contrato_detecta_una_tabla_sin_auditoria(admin):
    _con_tabla_nueva(admin, "create table public.zz_sin_audit (id uuid primary key, establecimiento_id uuid); "
                            "alter table public.zz_sin_audit enable row level security; "
                            "alter table public.zz_sin_audit force row level security;",
                     test_contrato.test_toda_tabla_de_un_establecimiento_tiene_auditoria)


def test_el_contrato_detecta_una_tabla_de_cargas_sin_reglas_de_carga(admin):
    _con_tabla_nueva(admin, "create table public.zz_carga (id uuid primary key, anulada_en timestamptz)",
                     test_contrato.test_toda_tabla_de_cargas_aplica_las_reglas_de_carga)


@pytest.mark.xfail(strict=True, reason="BUG (contrato): una tabla de un establecimiento auditada con app.auditar('global') "
                                       "pasa test_toda_tabla_de_un_establecimiento_tiene_auditoria; sus filas de "
                                       "auditoría quedarían sin establecimiento y el dueño no las vería (RNF-05, RF-38)")
def test_el_contrato_detecta_una_tabla_de_un_establecimiento_auditada_como_global(admin):
    _con_tabla_nueva(admin, "create table public.zz_global (id uuid primary key, establecimiento_id uuid not null); "
                            "alter table public.zz_global enable row level security; "
                            "alter table public.zz_global force row level security; "
                            "create trigger zz_global_auditar after insert or update or delete on public.zz_global "
                            "for each row execute function app.auditar('global');",
                     test_contrato.test_toda_tabla_de_un_establecimiento_tiene_auditoria)


# =====================================================================================================
# Reglas de carga y columnas que calcula el sistema
# =====================================================================================================

@pytest.mark.parametrize("tabla, columna, valor", [
    ("cosecha", "costo_embolsado_usd", 1),
    ("cosecha", "valor_referencia_id", None),
    ("cosecha", "cultivo_id", "__maiz__"),
    ("cosecha", "kg", 1),
    ("cosecha", "destino", "acopio"),
    ("movimiento_grano", "flete_usd", 1),
    ("movimiento_grano", "valor_referencia_id", None),
    ("movimiento_grano", "cosecha_id", None),
    ("movimiento_grano", "precio_bruto_t_usd", 1),
    ("movimiento_grano", "tipo", "venta"),
    ("costo_general", "monto_usd", 1),
    ("costo_general", "empleado_id", None),
    ("costo_general", "mes", "2026-12-01"),
])
def test_el_backend_no_edita_columnas_de_una_carga(app, g, tabla, columna, valor):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    id_ = nueva_fila(app, a, tabla)
    valor = a["maiz"] if valor == "__maiz__" else valor
    falla(app, psycopg.errors.InsufficientPrivilege, f"update {tabla} set {columna} = %s where id = %s", valor, id_)


def test_el_backend_no_escribe_el_orden_ni_la_marca_revisar_al_cargar(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "ajuste", revisar=True)
    rechaza(app, (psycopg.errors.InsufficientPrivilege, psycopg.errors.GeneratedAlways), movimiento, app, a, "ajuste",
            orden=1)
    rechaza(app, psycopg.errors.InsufficientPrivilege, costo, app, a, anulada_en="2026-11-01", anulada_por=a["dueno"])
    rechaza(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, origen="bot")
    rechaza(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, mensaje_id="00000000-0000-0000-0000-000000000001")


def test_el_encargado_no_marca_revisado_un_movimiento_del_dueno(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    m = movimiento(app, a, "ajuste")
    ctx(app, a["encargado"], a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "update movimiento_grano set revisar = true where id = %s", m)


@pytest.mark.parametrize("tabla", CARGAS)
def test_una_carga_anulada_no_cambia_ni_su_motivo(app, g, tabla):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    id_ = nueva_fila(app, a, tabla)
    app.execute(f"update {tabla} set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'x' where id = %s",
                (a["dueno"], id_))
    falla(app, psycopg.errors.InsufficientPrivilege, f"update {tabla} set motivo_anulacion = 'otro' where id = %s", id_)
    falla(app, psycopg.errors.InsufficientPrivilege, f"update {tabla} set anulada_en = now() where id = %s", id_)


def test_un_encargado_dado_de_baja_no_anula_ni_lo_suyo(app, admin, g):
    e = crear_establecimiento(admin, "Bordes baja 2")
    ctx(app, e["encargado"], e["est"])
    c = costo(app, e)
    admin.execute("update membresia set activa = false where usuario_id = %s", (e["encargado"],))
    assert app.execute("update costo_general set anulada_en = now(), anulada_por = %s where id = %s",
                       (e["encargado"], c)).rowcount == 0


# =====================================================================================================
# Cosecha (RF-30, RN-02, RN-20)
# =====================================================================================================

@pytest.mark.xfail(strict=True, reason="BUG: el cultivo de la cosecha se valida solo al insertarla; después el backend "
                                       "cambia el cultivo del ciclo (grant update cultivo_id) y la cosecha de soja queda "
                                       "en un ciclo de maíz (rinde y margen del ciclo inconsistentes)")
def test_no_se_cambia_el_cultivo_de_un_ciclo_que_ya_tiene_cosechas(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    cosecha(app, a)
    falla(app, psycopg.Error, "update ciclo set cultivo_id = %s where id = %s", a["maiz"], a["ciclo"])


@pytest.mark.xfail(strict=True, reason="BUG: el backend deja un ciclo con cosechas sin cultivo (cultivo_id = null), "
                                       "lo que el trigger de cosecha prohíbe al cargar ('la cosecha va en un ciclo sembrado')")
def test_no_se_borra_el_cultivo_de_un_ciclo_con_cosechas(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    cosecha(app, a)
    falla(app, psycopg.Error, "update ciclo set cultivo_id = null, campana_anio = null where id = %s", a["ciclo"])


@pytest.mark.xfail(strict=True, reason="BUG a confirmar (RN-02): un ciclo en preparación con cultivo solo planeado (sin "
                                       "siembra ni campaña) acepta cosechas; el trigger solo mira cultivo_id, aunque su "
                                       "propio mensaje dice que la cosecha va en un ciclo sembrado")
def test_un_ciclo_en_preparacion_sin_siembra_no_acepta_cosechas(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, ciclo_id=a["ciclo_planeado"])


def test_cosecha_con_cultivo_explicito_igual_al_del_ciclo(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select cultivo_id from cosecha where id = %s", cosecha(app, a, cultivo_id=a["soja"])) == a["soja"]


@pytest.mark.parametrize("humedad, ok", [(D("99.94"), True), (D("99.95"), False), (D("0"), True), (D("-0.04"), True)])
def test_humedad_en_el_borde_redondea_antes_del_check(app, g, humedad, ok):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    if ok:
        c = cosecha(app, a, humedad_pct=humedad)
        assert 0 <= uno(app, "select humedad_pct from cosecha where id = %s", c) < 100
    else:
        rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, humedad_pct=humedad)


def test_cosecha_de_kilos_que_redondean_a_cero_se_rechaza(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, kg=D("0.004"))
    assert uno(app, "select kg from cosecha where id = %s", cosecha(app, a, kg=D("0.005"))) == D("0.01")


def test_cosecha_gigante_desborda_en_vez_de_truncarse(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.NumericValueOutOfRange, cosecha, app, a, kg=D("1e12"))
    assert uno(app, "select kg from cosecha where id = %s", cosecha(app, a, kg=D("999999999999.99"))) == D("999999999999.99")


def test_cosecha_al_acopio_sin_embolsado_y_al_bolson_con_embolsado_cero(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    cosecha(app, a, precio_embolsado_t_usd=0)
    rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, destino="acopio", acopio_id=a["acopio"],
            precio_embolsado_t_usd=0)
    rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, destino="Bolson")  # sin normalizar


# =====================================================================================================
# Movimientos de granos (RN-27, RN-33)
# =====================================================================================================

TIPOS = ["cosecha", "envio", "venta", "ajuste"]
DESDES = [None, "bolson", "acopio"]
HACIAS = [None, "bolson", "acopio", "vendido"]
VALIDAS = {("envio", "bolson", "acopio"), ("venta", "bolson", "vendido"), ("venta", "acopio", "vendido"),
           ("ajuste", "bolson", None), ("ajuste", "acopio", None)}


@pytest.mark.parametrize("tipo", ["envio", "venta", "ajuste"])
@pytest.mark.parametrize("desde", DESDES)
@pytest.mark.parametrize("hacia", HACIAS)
def test_todas_las_combinaciones_de_tipo_desde_hacia(app, g, tipo, desde, hacia):
    """Solo las combinaciones de RN-33 entran; el resto se rechaza, con o sin acopio y camiones."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    usa_acopio = desde == "acopio" or hacia == "acopio"
    extra = {"desde": desde, "hacia": hacia, "acopio_id": a["acopio"] if usa_acopio else None,
             "camiones": 1 if (tipo == "envio" or (tipo == "venta" and desde == "bolson")) else None,
             "precio_bruto_t_usd": 300 if tipo == "venta" else None}
    if (tipo, desde, hacia) in VALIDAS:
        movimiento(app, a, tipo, **extra)
    else:
        rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, tipo, **extra)


@pytest.mark.parametrize("clase, extra", [
    ("envio", {"hacia": "bolson", "acopio_id": None}),          # bolsón a bolsón
    ("venta", {"desde": "acopio", "acopio_id": None}),          # sin decir de qué acopio vende
    ("ajuste", {"motivo": "merma", "camiones": 1}),             # ajuste con camiones
    ("ajuste", {"kg_brutos": 100}),
    ("ajuste", {"tara_kg": 0}),
    ("ajuste", {"flete_camion_usd": 10}),
    ("envio", {"precio_bruto_t_usd": 300}),                     # un envío no tiene precio
    ("envio", {"humedad_pct": 14}),
    ("envio", {"camiones": -1}),
    ("envio", {"flete_camion_usd": -1}),
    ("envio", {"kg_brutos": 100, "tara_kg": 200}),
    ("envio", {"kg_brutos": 0}),
    ("venta", {"precio_bruto_t_usd": D("0.00004")}),            # redondea a 0
    ("venta", {"precio_bruto_t_usd": -300}),
    ("venta", {"motivo": "venta"}),
    ("ajuste", {"tipo": "Ajuste"}),
    ("ajuste", {"desde": "Bolson"}),
    ("ajuste", {"kg": D("0.004")}),                             # redondea a 0
])
def test_mas_movimientos_invalidos(app, g, clase, extra):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, clase, **extra)


def test_movimientos_validos_en_el_borde(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    movimiento(app, a, "envio", flete_camion_usd=0, camiones=2147483647)
    movimiento(app, a, "envio", kg_brutos=D("0.01"), tara_kg=0)
    movimiento(app, a, "venta", precio_bruto_t_usd=D("0.0001"), humedad_pct=0)
    movimiento(app, a, "ajuste", motivo="")
    rechaza(app, psycopg.errors.NumericValueOutOfRange, movimiento, app, a, "envio", camiones=2147483648)


def test_el_stock_es_la_suma_exacta_de_los_movimientos_no_anulados(app, g):
    """Propiedad: con muchos movimientos al azar, la suma en NUMERIC cierra exacto y las anulaciones se descuentan."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    azar = random.Random(20261203)
    esperado = {"bolson": D(0), "acopio": D(0), "vendido": D(0)}
    ids = []
    for _ in range(150):
        kg = D(azar.randint(1, 10_000_000)) / 100
        clase = azar.choice(["envio", "venta", "ajuste"])
        extra = {"cultivo_id": a["maiz"], "kg": kg}
        if clase == "venta" and azar.random() < 0.5:
            extra.update(desde="bolson", camiones=1)
        m = movimiento(app, a, clase, **extra)
        desde, hacia = filas(app, "select desde, hacia from movimiento_grano where id = %s", m)[0]
        anular = azar.random() < 0.2
        if anular:
            app.execute("update movimiento_grano set anulada_en = now(), anulada_por = %s where id = %s", (a["dueno"], m))
        else:
            esperado[desde] -= kg
            if hacia:
                esperado[hacia] += kg
        ids.append(m)
    stock = dict(filas(app, """
        select u, sum(k) from (
          select hacia u, kg k from movimiento_grano where id = any(%s) and anulada_en is null and hacia is not null
          union all
          select desde, -kg from movimiento_grano where id = any(%s) and anulada_en is null and desde is not null) s
        group by u""", ids, ids))
    for ubicacion, kg in esperado.items():
        assert stock.get(ubicacion, D(0)) == kg, ubicacion


# =====================================================================================================
# Costos del establecimiento y empleados (RN-15, RF-20)
# =====================================================================================================

@pytest.mark.parametrize("mes, ok", [("2026-11-01", True), ("2026-02-01", True), ("2024-02-29", False),
                                     ("2026-12-31", False), ("0001-01-01", True)])
def test_mes_del_costo_en_el_borde(app, g, mes, ok):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    if ok:
        costo(app, a, mes=mes)
    else:
        rechaza(app, psycopg.errors.CheckViolation, costo, app, a, mes=mes)


@pytest.mark.xfail(strict=True, reason="BUG: costo_general.mes acepta 'infinity': extract(day from 'infinity') es NULL y "
                                       "el check (extract(day from mes) = 1) pasa; un costo sin mes real nunca entra en "
                                       "ningún resultado mensual (RN-15)")
@pytest.mark.parametrize("mes", ["infinity", "-infinity"])
def test_el_mes_del_costo_no_es_infinito(app, g, mes):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, costo, app, a, mes=mes)


@pytest.mark.parametrize("monto, guardado", [(D("0.005"), D("0.01")), (D("2.675"), D("2.68")), (D("1234.565"), D("1234.57")),
                                             (D("99999999999999.99"), D("99999999999999.99"))])
def test_el_monto_redondea_a_centavos_sin_error_de_coma_flotante(app, g, monto, guardado):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select monto_usd from costo_general where id = %s", costo(app, a, monto_usd=monto)) == guardado


@pytest.mark.parametrize("monto", [D("0.004"), D("-0.004"), D("-0"), D("1e14")])
def test_montos_que_redondean_a_cero_o_desbordan_se_rechazan(app, g, monto):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, (psycopg.errors.CheckViolation, psycopg.errors.NumericValueOutOfRange), costo, app, a, monto_usd=monto)


def test_la_suma_de_muchos_costos_cierra_al_centavo(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    azar = random.Random(7)
    total = D(0)
    for _ in range(200):
        monto = (D(azar.randint(1, 10**9)) / 1000)  # tres decimales: la base redondea a centavos
        total += monto.quantize(D("0.01"), rounding=ROUND_HALF_UP)
        costo(app, a, monto_usd=monto, mes="2030-01-01")
    assert uno(app, "select sum(monto_usd) from costo_general where establecimiento_id = %s and mes = '2030-01-01'",
               a["est"]) == total


@pytest.mark.parametrize("tipo, con_empleado, ok", [
    ("sueldo", True, True), ("sueldo", False, False),
    ("viatico", True, True), ("viatico", False, True),
    ("mantenimiento", True, False), ("mantenimiento", False, True),
    ("otro", True, False), ("otro", False, True),
    ("Sueldo", True, False), ("viático", False, False),
])
def test_empleado_segun_el_tipo_de_costo(app, g, tipo, con_empleado, ok):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    extra = {"tipo": tipo, "empleado_id": a["empleado"] if con_empleado else None}
    if ok:
        costo(app, a, **extra)
    else:
        rechaza(app, psycopg.errors.CheckViolation, costo, app, a, **extra)


def test_empleado_inexistente_se_rechaza(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.ForeignKeyViolation, costo, app, a, tipo="sueldo",
            empleado_id="00000000-0000-0000-0000-000000000000")


@pytest.mark.parametrize("nombre", ["JOSÉ PÉREZ", "  josé pérez  "])
def test_el_nombre_del_empleado_es_unico_sin_importar_mayusculas_ni_espacios_de_los_bordes(app, g, nombre):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.UniqueViolation, insertar, app, "empleado", establecimiento_id=a["est"], nombre=nombre)


@pytest.mark.xfail(strict=True, reason="BUG: el nombre único del empleado no se normaliza como el resto (app.normalizar): "
                                       "'Jose Perez' (sin tildes, como suele llegar de una transcripción) o con doble "
                                       "espacio crea un segundo empleado; el bot no sabe a cuál asignar el sueldo")
@pytest.mark.parametrize("nombre", ["Jose Perez", "José  Pérez"])
def test_el_nombre_del_empleado_es_unico_sin_tildes_ni_espacios_internos(app, g, nombre):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.UniqueViolation, insertar, app, "empleado", establecimiento_id=a["est"], nombre=nombre)


@pytest.mark.xfail(strict=True, reason="BUG: el nombre único del acopio no se normaliza como el resto (app.normalizar): "
                                       "'Acopio  Norte' (doble espacio) o 'Acópio Norte' crean un segundo acopio y el "
                                       "stock de granos se parte en dos ubicaciones (RN-33)")
@pytest.mark.parametrize("nombre", ["Acopio  Norte", "Acópio Norte"])
def test_el_nombre_del_acopio_es_unico_sin_tildes_ni_espacios_internos(app, g, nombre):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.UniqueViolation, insertar, app, "acopio", establecimiento_id=a["est"], nombre=nombre)


@pytest.mark.xfail(strict=True, reason="BUG (menor): el check length(btrim(nombre)) > 0 solo quita espacios; un nombre "
                                       "hecho de tabulaciones o saltos de línea se acepta como empleado o acopio")
@pytest.mark.parametrize("tabla", ["empleado", "acopio"])
def test_un_nombre_de_solo_tabulaciones_o_saltos_se_rechaza(app, g, tabla):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, insertar, app, tabla, establecimiento_id=a["est"], nombre="\t\n")


def test_renombrar_un_acopio_al_nombre_de_otro_se_rechaza(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    otro = nueva_fila(app, a, "acopio")
    falla(app, psycopg.errors.UniqueViolation, "update acopio set nombre = ' ACOPIO NORTE ' where id = %s", otro)
    falla(app, psycopg.errors.CheckViolation, "update acopio set nombre = '' where id = %s", otro)


def test_el_sueldo_del_empleado_en_el_borde(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select sueldo_mensual_usd from empleado where id = %s",
               insertar(app, "empleado", establecimiento_id=a["est"], nombre="Cero", sueldo_mensual_usd=D("-0.004"))) == 0
    rechaza(app, psycopg.errors.CheckViolation, insertar, app, "empleado", establecimiento_id=a["est"], nombre="Neg",
            sueldo_mensual_usd=D("-0.005"))
    rechaza(app, psycopg.errors.NumericValueOutOfRange, insertar, app, "empleado", establecimiento_id=a["est"],
            nombre="Rico", sueldo_mensual_usd=D("1e12"))
    falla(app, psycopg.errors.InsufficientPrivilege, "insert into empleado (establecimiento_id, nombre, activo) "
                                                     "values (%s, 'Inactivo', false)", a["est"])


# =====================================================================================================
# Plata: valores no finitos
# =====================================================================================================

@pytest.mark.parametrize("valor", ["Infinity", "-Infinity"])
def test_infinito_no_entra_en_ningun_importe(app, g, valor):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    error = (psycopg.errors.NumericValueOutOfRange, psycopg.errors.CheckViolation)
    rechaza(app, error, costo, app, a, monto_usd=D(valor))
    rechaza(app, error, cosecha, app, a, kg=D(valor))
    rechaza(app, error, movimiento, app, a, "venta", precio_bruto_t_usd=D(valor))


@pytest.mark.xfail(strict=True, reason="BUG: NaN pasa los checks de importes y kilos (en PostgreSQL NaN es mayor que "
                                       "todo número, así que 'NaN' > 0 es verdadero); un solo NaN vuelve NaN toda suma "
                                       "de costos, stock o ventas")
@pytest.mark.parametrize("tabla, columna", [
    ("costo_general", "monto_usd"),
    ("empleado", "sueldo_mensual_usd"),
    ("cosecha", "kg"),
    ("cosecha", "precio_embolsado_t_usd"),
    ("movimiento_grano", "kg"),
    ("movimiento_grano", "precio_bruto_t_usd"),
    ("movimiento_grano", "flete_camion_usd"),
])
def test_nan_no_entra_en_ningun_importe_ni_en_los_kilos(app, g, tabla, columna):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    nan = D("NaN")
    if tabla == "costo_general":
        rechaza(app, psycopg.errors.CheckViolation, costo, app, a, monto_usd=nan)
    elif tabla == "empleado":
        rechaza(app, psycopg.errors.CheckViolation, insertar, app, "empleado", establecimiento_id=a["est"], nombre="NaN",
                sueldo_mensual_usd=nan)
    elif tabla == "cosecha":
        rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, **{columna: nan})
    elif columna == "precio_bruto_t_usd":
        rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, "venta", precio_bruto_t_usd=nan)
    else:
        rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, "envio", **{columna: nan})


def test_nan_en_la_humedad_se_rechaza(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, cosecha, app, a, humedad_pct=D("NaN"))
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, "venta", humedad_pct=D("NaN"))
