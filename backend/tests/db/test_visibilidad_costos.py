"""Visibilidad de los costos del establecimiento para el encargado (RB-18, decisión del equipo del 2/12/2026).

Con visibilidad 'sin_costos' (por defecto), el encargado:
  * no ve ningún costo_general ni el historial de sueldos;
  * no carga sueldos (ni costo_general de tipo sueldo ni historial): error 42501 con mensaje claro;
  * sí carga viáticos, mantenimiento y otros, pero después no los ve (ni con RETURNING).
El dueño, y el encargado con visibilidad 'costos' o 'todo', ven y cargan todo. La base lo hace cumplir.
"""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

SIN_PERMISO = "no tenés permiso para cargar sueldos"


@pytest.fixture
def m(admin):
    """Establecimiento nuevo (encargado 'sin_costos'), con un empleado y su sueldo, y costos cargados por el dueño."""
    e = crear_establecimiento(admin, "Visibilidad")
    e["empleado"] = uno(admin, "insert into empleado (establecimiento_id, nombre) values (%s, 'Ana') returning id", e["est"])
    admin.execute("insert into sueldo_empleado (establecimiento_id, empleado_id, desde, moneda, monto, creado_por, origen) "
                  "values (%s, %s, '2026-01-01', 'USD', 900, %s, 'panel')", (e["est"], e["empleado"], e["dueno"]))
    for tipo, empleado in (("sueldo", e["empleado"]), ("viatico", None), ("mantenimiento", None), ("otro", None)):
        admin.execute("insert into costo_general (establecimiento_id, mes, tipo, empleado_id, descripcion, monto, "
                      "creado_por, origen) values (%s, '2026-11-01', %s, %s, 'Gasto', 100, %s, 'panel')",
                      (e["est"], tipo, empleado, e["dueno"]))
    return e


def visibilidad(app, m, valor):
    """El dueño cambia lo que ven los encargados (lo hace en la misma transacción: rige en el momento)."""
    ctx(app, m["dueno"], m["est"])
    app.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (valor, m["est"]))


def cargar(app, mes="2026-11-01", tipo="viatico", monto=50, empleado=None):
    """Carga con app.cargar_costo_general, que devuelve solo el id."""
    return uno(app, "select app.cargar_costo_general(%s::date, %s, %s, 'USD', %s::uuid, 'Gasto')", mes, tipo, monto,
               empleado)


def ve(app):
    return (uno(app, "select count(*) from costo_general"), uno(app, "select count(*) from sueldo_empleado"))


# No ve -----------------------------------------------------------------------------------------------

def test_el_encargado_sin_costos_no_ve_ningun_costo_ni_sueldo(app, m):
    ctx(app, m["encargado"], m["est"])
    assert ve(app) == (0, 0)
    assert filas(app, "select * from app.sueldo_vigente(%s, '2026-11-01')", m["empleado"]) == []
    # El empleado (el nombre) sí lo ve: no es un importe.
    assert uno(app, "select count(*) from empleado") == 1


def test_el_dueno_ve_todo(app, m):
    ctx(app, m["dueno"], m["est"])
    assert ve(app) == (4, 1)
    assert filas(app, "select monto from app.sueldo_vigente(%s, '2026-11-01')", m["empleado"]) == [(900,)]


def test_el_encargado_con_todo_ve_todo_y_carga_el_pago_de_sueldos_pero_no_la_referencia(app, m):
    visibilidad(app, m, "todo")
    ctx(app, m["encargado"], m["est"])
    assert ve(app) == (4, 1)
    cargar(app, tipo="sueldo", empleado=m["empleado"])
    assert ve(app) == (5, 1)
    # El sueldo de referencia lo carga solo el dueño (RN-29), aunque el encargado tenga 'todo'.
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo el dueño"):
        with app.transaction():
            app.execute("insert into sueldo_empleado (establecimiento_id, empleado_id, desde, monto) "
                        "values (%s, %s, '2026-12-01', 950)", (m["est"], m["empleado"]))


def test_el_encargado_con_costos_es_como_sin_costos_para_costos_generales_y_sueldos(app, m):
    """El nivel 'costos' es "labores, insumos y compras": no abre costos generales ni sueldos."""
    visibilidad(app, m, "costos")
    ctx(app, m["encargado"], m["est"])
    assert ve(app) == (0, 0)
    assert filas(app, "select * from app.sueldo_vigente(%s, '2026-11-01')", m["empleado"]) == []
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=SIN_PERMISO):
        with app.transaction():
            cargar(app, tipo="sueldo", empleado=m["empleado"])
    id_ = cargar(app, tipo="viatico", monto=77)
    assert uno(app, "select count(*) from costo_general where id = %s", id_) == 0
    assert app.execute("update costo_general set motivo_anulacion = 'x'").rowcount == 0
    app.execute("select app.anular_costo_general(%s)", (id_,))
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select anulada_por from costo_general where id = %s", id_) == m["encargado"]


def test_el_cambio_de_visibilidad_rige_en_el_momento(app, m):
    for valor, esperado in (("todo", (4, 1)), ("costos", (0, 0)), ("sin_costos", (0, 0)), ("todo", (4, 1))):
        visibilidad(app, m, valor)
        ctx(app, m["encargado"], m["est"])
        assert ve(app) == esperado, valor


def test_la_visibilidad_de_un_establecimiento_no_abre_los_costos_de_otro(app, m, admin):
    otro = crear_establecimiento(admin, "Visibilidad otro")
    admin.execute("update establecimiento set visibilidad_encargado = 'todo' where id = %s", (otro["est"],))
    ctx(app, m["encargado"], m["est"])
    assert ve(app) == (0, 0)


# No carga sueldos --------------------------------------------------------------------------------------

def test_el_encargado_sin_costos_no_carga_sueldos(app, m):
    ctx(app, m["encargado"], m["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=SIN_PERMISO):
        with app.transaction():
            cargar(app, tipo="sueldo", empleado=m["empleado"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=SIN_PERMISO):
        with app.transaction():
            app.execute("insert into costo_general (establecimiento_id, mes, tipo, empleado_id, monto) "
                        "values (%s, '2026-11-01', 'sueldo', %s, 100)", (m["est"], m["empleado"]))
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo el dueño"):
        with app.transaction():
            app.execute("insert into sueldo_empleado (establecimiento_id, empleado_id, desde, monto) "
                        "values (%s, %s, '2026-12-01', 950)", (m["est"], m["empleado"]))


# Carga viáticos, mantenimiento y otros, pero no los ve --------------------------------------------------

@pytest.mark.parametrize("tipo", ["viatico", "mantenimiento", "otro"])
def test_el_encargado_sin_costos_carga_otros_costos_y_no_los_ve(app, m, tipo):
    ctx(app, m["encargado"], m["est"])
    id_ = cargar(app, tipo=tipo, monto=77)
    assert id_ is not None
    assert uno(app, "select count(*) from costo_general where id = %s", id_) == 0
    # Quedó cargado, a su nombre: lo ve el dueño.
    ctx(app, m["dueno"], m["est"])
    assert filas(app, "select tipo, monto_usd, creado_por from costo_general where id = %s", id_) == [(tipo, 77, m["encargado"])]


def test_un_insert_directo_sin_returning_tambien_entra(app, m):
    ctx(app, m["encargado"], m["est"])
    app.execute("insert into costo_general (establecimiento_id, mes, tipo, monto) values (%s, '2026-11-01', 'mantenimiento', 33)",
                (m["est"],))
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from costo_general where monto = 33") == 1


def test_con_returning_no_puede_leer_lo_que_cargo(app, m):
    """RETURNING aplica la política de lectura: la carga se rechaza entera en vez de mostrar el monto."""
    ctx(app, m["encargado"], m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into costo_general (establecimiento_id, mes, tipo, monto) values (%s, '2026-11-01', 'mantenimiento', 33) "
          "returning monto_usd", m["est"])


def test_la_funcion_de_carga_respeta_el_contexto_y_las_reglas(app, m, admin):
    otro = crear_establecimiento(admin, "Visibilidad ajeno")
    ctx(app, m["encargado"], otro["est"])  # no es miembro
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.cargar_costo_general('2026-11-01', 'otro', 10)")
    ctx(app, m["encargado"], m["est"])
    falla(app, psycopg.errors.CheckViolation, "select app.cargar_costo_general('2026-11-15', 'otro', 10)")
    falla(app, psycopg.errors.CheckViolation, "select app.cargar_costo_general('2026-11-01', 'otro', 0)")


# Anular sin ver (decisión del equipo) ----------------------------------------------------------------

def anular(app, id_, motivo="me equivoqué"):
    app.execute("select app.anular_costo_general(%s, %s)", (id_, motivo))


def rechaza_anular(app, id_, texto):
    """Rechaza con un mensaje claro que no menciona el importe (todos los montos de estos tests terminan en 77)."""
    with pytest.raises(psycopg.Error, match=texto) as err:
        with app.transaction():
            anular(app, id_)
    assert "77" not in str(err.value) and "77" not in (err.value.diag.message_detail or "")
    return err.value


@pytest.mark.parametrize("tipo", ["viatico", "mantenimiento", "otro"])
def test_el_encargado_sin_costos_anula_lo_que_cargo_sin_verlo(app, m, tipo):
    ctx(app, m["encargado"], m["est"])
    id_ = cargar(app, tipo=tipo, monto=77)
    # Un UPDATE directo no lo encuentra (no lo ve); la función sí.
    assert app.execute("update costo_general set anulada_en = now(), anulada_por = %s where id = %s",
                       (m["encargado"], id_)).rowcount == 0
    anular(app, id_, "repetido")  # no devuelve nada (void)
    rechaza_anular(app, id_, "anulada")  # dos veces, no
    ctx(app, m["dueno"], m["est"])
    assert filas(app, "select anulada_por, motivo_anulacion, anulada_en is not null from costo_general where id = %s",
                 id_) == [(m["encargado"], "repetido", True)]
    antes, despues, usuario = filas(app, "select antes, despues, usuario_id from auditoria "
                                         "where registro_id = %s and accion = 'update'", id_)[0]
    assert (antes["anulada_en"], despues["anulada_por"], usuario) == (None, str(m["encargado"]), m["encargado"])


def test_el_encargado_sin_costos_no_anula_lo_de_otro_ni_sueldos(app, m, admin):
    ctx(app, m["dueno"], m["est"])
    del_dueno = cargar(app, tipo="otro", monto=77)
    sueldo_del_dueno = cargar(app, tipo="sueldo", monto=1077, empleado=m["empleado"])
    # Un sueldo que el encargado cargó cuando tenía visibilidad 'todo'.
    visibilidad(app, m, "todo")
    ctx(app, m["encargado"], m["est"])
    sueldo_propio = cargar(app, tipo="sueldo", monto=2077, empleado=m["empleado"])
    visibilidad(app, m, "sin_costos")
    ctx(app, m["encargado"], m["est"])
    rechaza_anular(app, del_dueno, "sus propias cargas")
    rechaza_anular(app, sueldo_del_dueno, "sus propias cargas")
    error = rechaza_anular(app, sueldo_propio, "no tenés permiso para anular sueldos")
    assert error.sqlstate == "42501"
    # De otro establecimiento, o inexistente: no existe (no revela nada).
    otro = crear_establecimiento(admin, "Visibilidad otro est")
    ajeno = uno(admin, "insert into costo_general (establecimiento_id, mes, tipo, monto, creado_por, origen) "
                       "values (%s, '2026-11-01', 'mantenimiento', 77, %s, 'panel') returning id", otro["est"], otro["dueno"])
    rechaza_anular(app, ajeno, "no existe")
    rechaza_anular(app, "00000000-0000-0000-0000-000000000000", "no existe")
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from costo_general where anulada_en is not null") == 0


def test_un_encargado_dado_de_baja_no_anula_ni_lo_suyo(app, m, admin):
    ctx(app, m["encargado"], m["est"])
    id_ = cargar(app, monto=77)
    admin.execute("update membresia set activa = false where usuario_id = %s", (m["encargado"],))
    try:
        rechaza_anular(app, id_, "no existe")
    finally:
        admin.execute("update membresia set activa = true where usuario_id = %s", (m["encargado"],))


def test_el_dueno_y_el_encargado_con_todo_anulan_como_siempre(app, m):
    ctx(app, m["dueno"], m["est"])
    del_dueno = cargar(app, tipo="otro", monto=77)
    app.execute("update costo_general set anulada_en = now(), anulada_por = %s where id = %s", (m["dueno"], del_dueno))
    sueldo = cargar(app, tipo="sueldo", monto=77, empleado=m["empleado"])
    anular(app, sueldo)  # el dueño también puede usar la función, sueldos incluidos
    visibilidad(app, m, "todo")
    ctx(app, m["encargado"], m["est"])
    propio = cargar(app, tipo="sueldo", monto=77, empleado=m["empleado"])
    assert app.execute("update costo_general set anulada_en = now(), anulada_por = %s where id = %s",
                       (m["encargado"], propio)).rowcount == 1
    assert uno(app, "select count(*) from costo_general where anulada_en is not null and id = any(%s)",
               [del_dueno, sueldo, propio]) == 3


# Ningún otro camino deja ver los montos -------------------------------------------------------------

def test_el_encargado_no_ve_la_auditoria_de_costos_ni_de_sueldos(app, m):
    ctx(app, m["encargado"], m["est"])
    cargar(app)
    assert uno(app, "select count(*) from auditoria") == 0
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from auditoria where tabla in ('costo_general', 'sueldo_empleado')") >= 6


def test_ninguna_vista_ni_funcion_del_backend_lee_costos_o_sueldos_sin_rls(admin):
    """Las vistas son security_invoker (test_contrato); acá: ninguna vista usa estas tablas, y las funciones de app
    que el backend ejecuta y las leen corren con los permisos de quien llama (no saltean el RLS). La única excepción
    es app.anular_costo_general, que no devuelve nada."""
    assert uno(admin, "select count(*) from pg_depend d join pg_rewrite r on r.oid = d.objid "
                      "where d.refobjid in ('public.costo_general'::regclass, 'public.sueldo_empleado'::regclass)") == 0
    for nombre, secdef, devuelve in filas(admin, """
            select p.oid::regprocedure::text, p.prosecdef, p.prorettype::regtype::text from pg_proc p
            where p.pronamespace = 'app'::regnamespace
              and (p.prosrc ~ 'costo_general' or p.prosrc ~ 'sueldo_empleado')
              and has_function_privilege('micampo_app', p.oid, 'execute')"""):
        if nombre == "app.anular_costo_general(uuid,text)":
            assert devuelve == "void"
        else:
            assert not secdef, f"{nombre} lee costos o sueldos con permisos de sistema"
