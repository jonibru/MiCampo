"""error_sistema: errores sin mensaje del bot (webhook, bucle del worker), agrupados por día, servicio y motivo.
Solo se ve por SQL; el backend solo llama a app.registrar_error_sistema (tarea 8, 17/12/2026; RNF-16)."""
import uuid

import psycopg
import pytest


def fila(admin, servicio, motivo):
    return admin.execute(
        "select veces, estado_http, primero_en <= ultimo_en from error_sistema where servicio = %s and motivo = %s "
        "and dia = (now() at time zone 'America/Argentina/Buenos_Aires')::date", (servicio, motivo)).fetchone()


def registrar(conn, *args):
    conn.execute("select app.registrar_error_sistema(" + ", ".join(["%s"] * len(args)) + ")", args)


def test_el_backend_registra_y_se_agrupa_por_dia_servicio_y_motivo(app, admin):
    motivo = f"prueba {uuid.uuid4().hex[:8]}"
    registrar(app, "webhook", motivo, 401)
    registrar(app, "webhook", motivo, 401, 4)
    app.commit()
    assert fila(admin, "webhook", motivo) == (5, 401, True)
    assert admin.execute("select count(*) from error_sistema where motivo = %s", (motivo,)).fetchone()[0] == 1


def test_el_backend_no_lee_ni_escribe_la_tabla_directo(app):
    for sql in ("select * from error_sistema",
                "insert into error_sistema (dia, servicio, motivo) values (current_date, 'webhook', 'x')",
                "update error_sistema set veces = 1",
                "delete from error_sistema"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(sql)
        app.rollback()


def test_el_motivo_se_acorta_y_se_limpia(app, admin):
    sufijo = uuid.uuid4().hex[:8]
    registrar(app, "worker", f"  bucle:\n\t{sufijo}  " + "x" * 300)
    registrar(app, "worker", " ​ ")                      # solo blancos: queda "sin detalle"
    app.commit()
    motivo = admin.execute("select motivo from error_sistema where motivo like %s", (f"bucle: {sufijo}%",)).fetchone()[0]
    assert len(motivo) == 200 and motivo.startswith(f"bucle: {sufijo} x")
    assert fila(admin, "worker", "sin detalle") is not None


@pytest.mark.parametrize("args, error", [
    (("otro", "x"), psycopg.errors.CheckViolation),            # servicio fuera de la lista
    (("webhook", "x", 99), psycopg.errors.CheckViolation),     # estado HTTP que no existe
    (("webhook", "x", None, 0), psycopg.errors.InvalidParameterValue),
    (("webhook", "x", None, None), psycopg.errors.InvalidParameterValue),
])
def test_rechaza_lo_que_no_es_un_error_valido(app, args, error):
    with pytest.raises(error):
        registrar(app, *args)


def test_la_auditoria_registra_el_alta_y_no_cada_suma(app, admin):
    motivo = f"auditoria {uuid.uuid4().hex[:8]}"
    for _ in range(3):
        registrar(app, "webhook", motivo, 400)
    app.commit()
    acciones = admin.execute(
        "select a.accion, a.establecimiento_id from auditoria a join error_sistema e on e.id = a.registro_id "
        "where a.tabla = 'error_sistema' and e.motivo = %s", (motivo,)).fetchall()
    assert acciones == [("insert", None)]
    assert fila(admin, "webhook", motivo)[0] == 3


def test_anon_y_authenticated_no_registran(admin):
    for rol in ("anon", "authenticated"):
        assert not admin.execute("select has_function_privilege(%s, 'app.registrar_error_sistema(text, text, integer, integer)', 'execute')",
                                 (rol,)).fetchone()[0]
