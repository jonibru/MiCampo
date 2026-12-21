"""Auditoría de las tablas globales (RNF-05): el catálogo base y el tipo de cambio no son excepción.

Toda escritura deja una fila con el valor anterior y el nuevo. Esas filas no pertenecen a ningún
establecimiento (establecimiento_id nulo): el backend no las ve; solo el administrador, desde la base.
"""
import pytest
from helpers import codigo_libre, ctx, filas, uno

GLOBALES_AUDITADAS = ["catalogo_producto", "tipo_cambio", "cultivo", "tipo_labor", "interruptor_bot"]


class _Deshacer(Exception):
    """Se lanza al final de cada test para revertir lo que escribió el administrador."""


def auditoria(conn, tabla, registro):
    return {r[0]: r for r in filas(
        conn, "select accion, antes, despues, establecimiento_id, usuario_id, origen "
              "from auditoria where tabla = %s and registro_id = %s", tabla, registro)}


def test_las_tablas_globales_editables_tienen_auditoria(admin):
    for tabla in GLOBALES_AUDITADAS:
        triggers = filas(admin, "select t.tgargs from pg_trigger t join pg_proc p on p.oid = t.tgfoid "
                                "where t.tgrelid = ('public.' || %s)::regclass and p.proname = 'auditar' "
                                "and not t.tgisinternal", tabla)
        assert len(triggers) == 1, tabla
        assert bytes(triggers[0][0]).split(b"\x00")[0] == b"global", tabla


def test_catalogo_insert_update_y_delete_con_antes_y_despues(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            codigo = codigo_libre(admin, "herbicida")
            p = uno(admin, "insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                           "values (%s, 'Auditado', 'herbicida', 'l', 4.5) returning id", codigo)
            admin.execute("update catalogo_producto set precio_referencia_usd = 5.1 where id = %s", (p,))
            admin.execute("delete from catalogo_producto where id = %s", (p,))
            r = auditoria(admin, "catalogo_producto", p)
            assert set(r) == {"insert", "update", "delete"}
            assert r["insert"][1] is None and r["insert"][2]["precio_referencia_usd"] == 4.5
            assert r["update"][1]["precio_referencia_usd"] == 4.5 and r["update"][2]["precio_referencia_usd"] == 5.1
            assert r["delete"][1]["nombre"] == "Auditado" and r["delete"][2] is None
            assert all(fila[3] is None for fila in r.values())
            raise _Deshacer


def test_tipo_de_cambio_insert_y_update_con_antes_y_despues(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            t = uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values ('2031-01-02 11:00-03', 1500, 'automatico') "
                           "returning id")
            admin.execute("update tipo_cambio set valor = 1510, fuente = 'manual' where id = %s", (t,))
            r = auditoria(admin, "tipo_cambio", t)
            assert set(r) == {"insert", "update"}
            assert r["insert"][1] is None and r["insert"][2]["valor"] == 1500
            assert (r["update"][1]["valor"], r["update"][1]["fuente"]) == (1500, "automatico")
            assert (r["update"][2]["valor"], r["update"][2]["fuente"]) == (1510, "manual")
            assert all(fila[3] is None for fila in r.values())
            raise _Deshacer


def test_cultivo_y_tipo_de_labor_quedan_auditados_sin_establecimiento(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
            admin.execute("update cultivo set humedad_base = 13.0 where id = %s", (soja,))
            nuevo = uno(admin, "insert into cultivo (codigo, nombre, humedad_base) values (99, 'Colza', 9) returning id")
            disco = uno(admin, "select id from tipo_labor where codigo = 'disco'")
            admin.execute("update tipo_labor set nombre = 'Disco doble' where id = %s", (disco,))
            r = auditoria(admin, "cultivo", soja)["update"]
            assert (r[1]["humedad_base"], r[2]["humedad_base"], r[3]) == (13.5, 13.0, None)
            r = auditoria(admin, "cultivo", nuevo)["insert"]
            assert (r[1], r[2]["nombre"], r[3]) == (None, "Colza", None)
            r = auditoria(admin, "tipo_labor", disco)["update"]
            assert (r[1]["nombre"], r[2]["nombre"], r[3]) == ("Disco desencontrado", "Disco doble", None)
            raise _Deshacer


def test_una_modificacion_sin_cambios_no_genera_registro(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            t = uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values ('2031-01-03 11:00-03', 1500, 'automatico') "
                           "returning id")
            admin.execute("update tipo_cambio set valor = valor where id = %s", (t,))
            assert set(auditoria(admin, "tipo_cambio", t)) == {"insert"}
            raise _Deshacer


def test_con_un_establecimiento_en_el_contexto_la_fila_sigue_siendo_global(admin, mundo):
    """Aunque quien escribe tenga fijado un establecimiento (por ejemplo, el administrador entrando como uno,
    RF-42), la fila de una tabla global no queda a nombre de ese establecimiento: queda quién lo hizo."""
    a = mundo["A"]
    with pytest.raises(_Deshacer):
        with admin.transaction():
            ctx(admin, a["dueno"], a["est"])
            t = uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values ('2031-01-04 11:00-03', 1500, 'manual') "
                           "returning id")
            _, _, _, est, usuario, origen = auditoria(admin, "tipo_cambio", t)["insert"]
            assert (est, usuario, origen) == (None, a["dueno"], "panel")
            raise _Deshacer


@pytest.fixture
def cambios_globales(admin, mundo):
    """El administrador, con el establecimiento A en el contexto, cambia el tipo de cambio y el catálogo, y deja
    todo confirmado para que el backend (otra conexión) lo pueda mirar. Al terminar se borra lo cargado."""
    a = mundo["A"]
    with admin.transaction():
        ctx(admin, a["dueno"], a["est"])
        t = uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values ('2031-01-05 11:00-03', 1500, 'manual') "
                       "returning id")
        admin.execute("update tipo_cambio set valor = 1501 where id = %s", (t,))
        p = uno(admin, "insert into catalogo_producto (codigo, nombre, categoria, unidad) "
                       "values (%s, 'Oculto en la auditoría', 'otro', 'kg') returning id", codigo_libre(admin, "otro"))
    assert uno(admin, "select count(*) from auditoria where registro_id in (%s, %s) and establecimiento_id is null",
               t, p) == 3
    yield {"tipo_cambio": t, "catalogo_producto": p}
    admin.execute("delete from tipo_cambio where id = %s", (t,))
    admin.execute("delete from catalogo_producto where id = %s", (p,))


def test_el_backend_no_ve_la_auditoria_de_las_tablas_globales(app, mundo, cambios_globales):
    """Ni el dueño (que ve la auditoría de su establecimiento) ve las filas del catálogo o del tipo de cambio."""
    a = mundo["A"]
    ctx(app, a["dueno"], a["est"])
    app.execute("insert into lluvia (establecimiento_id, fecha, mm) values (%s, '2026-11-20', 12)", (a["est"],))
    assert uno(app, "select count(*) from auditoria where registro_id = any(%s)", list(cambios_globales.values())) == 0
    assert uno(app, "select count(*) from auditoria where tabla in ('tipo_cambio', 'catalogo_producto')") == 0
    assert uno(app, "select count(*) from auditoria where establecimiento_id is null") == 0
    # Lo de su establecimiento lo sigue viendo.
    assert uno(app, "select count(*) from auditoria where tabla = 'lluvia'") >= 1


def test_el_encargado_y_otro_establecimiento_tampoco_la_ven(app, mundo, cambios_globales):
    for clave, rol in (("A", "encargado"), ("B", "dueno"), ("B", "encargado")):
        ctx(app, mundo[clave][rol], mundo[clave]["est"])
        assert uno(app, "select count(*) from auditoria where registro_id = any(%s)", list(cambios_globales.values())) == 0
    ctx(app, None, None)
    assert uno(app, "select count(*) from auditoria") == 0
