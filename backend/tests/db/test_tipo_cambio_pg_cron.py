"""Tipo de cambio descargado por la base con pg_cron (decisión del 14/12/2026; RF-21, RN-16, RN-01).

Se prueba app.guardar_cotizacion_dolarapi, que tiene las mismas reglas que micampo.tipo_cambio, sin red. El pedido
web (app.actualizar_tipo_cambio) y pg_cron solo existen en la base de Supabase: la programación se prueba ejecutando las
migraciones con un pg_cron de mentira, dentro de una transacción que se revierte.
"""
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import psycopg
import pytest
from base_prueba import MIGRACIONES

ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
# Fechas lejanas: así no chocan con las cotizaciones que cargan otros tests.
AHORA = datetime(2032, 5, 14, 14, 55, tzinfo=ZONA)
MOMENTO = "2032-05-14T17:50:00.000Z"          # 14:50 de Argentina


def cuerpo(**cambios):
    datos = {"moneda": "USD", "casa": "mayorista", "nombre": "Mayorista", "compra": 1590, "venta": 1625.5,
             "fechaActualizacion": MOMENTO}
    datos.update(cambios)
    return json.dumps({k: v for k, v in datos.items() if v is not ...})


@pytest.fixture
def tx(admin):
    admin.autocommit = False
    yield admin
    admin.rollback()
    admin.autocommit = True


def guardar(conn, texto, ahora=AHORA):
    return conn.execute("select * from app.guardar_cotizacion_dolarapi(%s, %s)", (texto, ahora)).fetchone()


def automaticas(conn):
    return conn.execute("select fecha_hora, valor, fuente from tipo_cambio where fecha_hora >= '2032-05-01' "
                        "order by fecha_hora").fetchall()


def test_guarda_el_valor_de_venta_con_su_hora(tx):
    momento = datetime(2032, 5, 14, 14, 50, tzinfo=ZONA)
    assert guardar(tx, cuerpo()) == (momento, Decimal("1625.5000"), True)
    assert automaticas(tx) == [(momento, Decimal("1625.5000"), "automatico")]
    actual = tx.execute("select valor, fuente from app.tipo_cambio_actual()").fetchone()
    assert actual == (Decimal("1625.5000"), "automatico")


def test_la_misma_cotizacion_dos_veces_no_se_duplica(tx):
    guardar(tx, cuerpo())
    assert guardar(tx, cuerpo())[2] is False
    assert len(automaticas(tx)) == 1


@pytest.mark.parametrize("venta, valor", [("1625,5", "1625.5000"), (" 1625.50 ", "1625.5000"),
                                          (1625.123456, "1625.1235"), (1700, "1700.0000")])
def test_acepta_el_valor_como_numero_o_texto(tx, venta, valor):
    assert guardar(tx, cuerpo(venta=venta))[1] == Decimal(valor)


def test_otro_huso_horario_es_el_mismo_momento(tx):
    momento = guardar(tx, cuerpo(fechaActualizacion="2032-05-14T14:50:00-03:00"))[0]
    assert momento == datetime(2032, 5, 14, 14, 50, tzinfo=ZONA)


@pytest.mark.parametrize("texto, mensaje", [
    ("no es json", "no es JSON"),
    ("[1, 2]", "no es la del dólar mayorista"),
    (cuerpo(casa="blue"), "no es la del dólar mayorista"),
    (cuerpo(moneda="EUR"), "no es la del dólar mayorista"),
    (cuerpo(venta=...), "no trae el valor de venta"),
    (cuerpo(venta=None), "no trae el valor de venta"),
    (cuerpo(venta=True), "no trae el valor de venta"),
    (cuerpo(venta=0), "no es una cotización válida"),
    (cuerpo(venta=-1), "no es una cotización válida"),
    (cuerpo(venta="NaN"), "no es una cotización válida"),
    (cuerpo(venta="Infinity"), "no es una cotización válida"),
    (cuerpo(venta="abc"), "no es una cotización válida"),
    (cuerpo(fechaActualizacion=...), "no trae zona horaria"),
    (cuerpo(fechaActualizacion="2032-05-14T17:50:00"), "no trae zona horaria"),
    (cuerpo(fechaActualizacion="ayer Z"), "no es válida"),
    (cuerpo(fechaActualizacion="2032-05-14T19:00:00Z"), "fecha futura"),
    (cuerpo(fechaActualizacion="2032-05-03T17:50:00Z"), "más de 10 días"),
])
def test_una_respuesta_invalida_no_carga_nada(tx, texto, mensaje):
    tx.execute("savepoint antes")
    with pytest.raises(psycopg.errors.RaiseException, match=mensaje):
        guardar(tx, texto)
    tx.execute("rollback to savepoint antes")
    assert automaticas(tx) == []


def test_hasta_una_hora_en_el_futuro_se_acepta(tx):
    """Diferencias de reloj con la fuente, como en micampo.tipo_cambio."""
    adelantada = (AHORA + timedelta(minutes=59)).isoformat()
    assert guardar(tx, cuerpo(fechaActualizacion=adelantada))[2] is True


def test_el_backend_no_descarga_ni_guarda_cotizaciones(admin):
    """El backend (micampo_app) solo lee el tipo de cambio: no hace pedidos web ni carga cotizaciones."""
    for funcion in ("app.guardar_cotizacion_dolarapi(text, timestamptz)", "app.actualizar_tipo_cambio()"):
        for rol in ("micampo_app", "anon", "authenticated"):
            puede = admin.execute("select has_function_privilege(%s, %s, 'execute')", (rol, funcion)).fetchone()[0]
            assert not puede, f"{rol} puede ejecutar {funcion}"


def test_nadie_mas_que_el_administrador_hace_pedidos_web(admin):
    """La extensión http está en el esquema "red", que solo usa el administrador (las funciones en sí son de todos)."""
    assert admin.execute("select extnamespace::regnamespace::text from pg_extension where extname = 'http'"
                         ).fetchone()[0] == "red"
    for rol in ("micampo_app", "anon", "authenticated", "public"):
        puede = admin.execute("select has_schema_privilege(%s, 'red', 'usage')", (rol,)).fetchone()[0] \
            if rol != "public" else admin.execute(
                "select exists (select 1 from aclexplode((select nspacl from pg_namespace where nspname = 'red')) a "
                "where a.grantee = 0)").fetchone()[0]
        assert not puede, f"{rol} puede usar el esquema red"


DESCARGAR = "select app.actualizar_tipo_cambio()"
TARDE, ASEGURADA = (next(m for m in MIGRACIONES if m.name == nombre) for nombre in
                   ("20261226220000_tipo_cambio_tarde.sql", "20261226230000_tipo_cambio_tarde_asegurada.sql"))


def simular(conn, instalado=False, disponible=True, base_de_cron=True, con_schedule=True):
    """Pone delante de pg_catalog un catálogo de mentira, que dice si pg_cron está instalado, si se puede instalar y
    si esta es su base, y un cron.schedule que anota en cron.job (como el real, el mismo nombre reemplaza)."""
    conn.execute("create schema simulado")
    base = "coalesce(pg_catalog.current_setting('cron.database_name', true), 'postgres')" if base_de_cron else "'otra'"
    conn.execute(f"create function simulado.current_database() returns name language sql as $f$ "
                 f"select ({base})::name $f$")
    for vista, hay in (("pg_extension", instalado), ("pg_available_extensions", disponible)):
        columna = "extname" if vista == "pg_extension" else "name"
        conn.execute(f"create view simulado.{vista} as select 'pg_cron'::name as {columna} where {hay}")
    conn.execute("create schema cron")
    conn.execute("create table cron.job (jobname text primary key, schedule text, command text)")
    if con_schedule:
        conn.execute("create function cron.schedule(text, text, text) returns bigint language sql as $f$ "
                     "insert into cron.job values ($1, $2, $3) on conflict (jobname) do update "
                     "set schedule = excluded.schedule, command = excluded.command returning 1::bigint $f$")
    conn.execute("set local search_path = simulado, pg_catalog")


def programados(conn):
    filas = conn.execute("select * from cron.job where jobname like 'tipo-cambio%'").fetchall()
    return {nombre: (horario, comando) for nombre, horario, comando in filas}


def ejecutar(conn, archivo):
    """Los bloques de la migración que programan trabajos, sin instalar la extensión real (en la base de los tests no
    se puede)."""
    for bloque in re.findall(r"^do \$\$.*?^end\s*\$\$;", archivo.read_text(encoding="utf-8"), re.S | re.M):
        if "cron.schedule" in bloque:
            conn.execute(re.sub(r"create extension[^;]*pg_cron[^;]*;", "", bloque))


def avisos(conn, sql):
    recibidos = []
    anotar = lambda d: recibidos.append((d.severity_nonlocalized, d.message_primary))
    conn.add_notice_handler(anotar)
    try:
        conn.execute(sql)
    finally:
        conn.remove_notice_handler(anotar)
    return recibidos


def test_la_base_descarga_cuatro_veces_por_dia_de_lunes_a_viernes(tx):
    """Las migraciones, en orden, dejan programados estos trabajos (en UTC; Argentina es UTC-3 todo el año). Las dos
    de la tarde se sumaron el 26/12/2026: a las 14:55 DolarApi todavía daba el valor de la mañana."""
    simular(tx, instalado=True)
    for archivo in MIGRACIONES:
        ejecutar(tx, archivo)
    assert programados(tx) == {
        "tipo-cambio-apertura": ("5 13 * * 1-5", DESCARGAR),    # 10:05
        "tipo-cambio-cierre": ("55 17 * * 1-5", DESCARGAR),     # 14:55
        "tipo-cambio-tarde": ("0 19 * * 1-5", DESCARGAR),       # 16:00
        "tipo-cambio-noche": ("15 22 * * 1-5", DESCARGAR),      # 19:15
    }


@pytest.mark.parametrize("archivo", [TARDE, ASEGURADA], ids=lambda a: a.stem)
def test_cada_migracion_de_la_tarde_programa_sus_dos_trabajos(tx, archivo):
    """Una por una: si no, lo que programa una taparía lo que dejó de programar la otra."""
    simular(tx, instalado=True)
    ejecutar(tx, archivo)
    assert sorted(programados(tx)) == ["tipo-cambio-noche", "tipo-cambio-tarde"]


def test_con_pg_cron_instalado_la_tarde_se_asegura_siempre(tx):
    """Aunque cron.database_name no coincida con el nombre de la base: si la extensión está, acá van los trabajos."""
    simular(tx, instalado=True, base_de_cron=False)
    tx.execute(ASEGURADA.read_text(encoding="utf-8"))
    assert sorted(programados(tx)) == ["tipo-cambio-noche", "tipo-cambio-tarde"]


def test_con_pg_cron_instalado_si_no_se_puede_programar_la_migracion_falla(tx):
    """Así no queda como aplicada sin los trabajos."""
    simular(tx, instalado=True, con_schedule=False)
    with pytest.raises(psycopg.errors.UndefinedFunction, match="cron.schedule"):
        tx.execute(ASEGURADA.read_text(encoding="utf-8"))


@pytest.mark.parametrize("disponible, base_de_cron", [(False, True), (True, False), (False, False)])
def test_sin_pg_cron_la_migracion_no_falla_y_lo_avisa(tx, disponible, base_de_cron):
    """Un Postgres sin pg_cron, o una base que no es la suya (como las de los tests): no se programa nada, y queda
    como advertencia, no como un aviso que pasa inadvertido."""
    simular(tx, disponible=disponible, base_de_cron=base_de_cron)
    recibidos = avisos(tx, ASEGURADA.read_text(encoding="utf-8"))
    assert [(nivel, "no quedó programada" in texto) for nivel, texto in recibidos] == [("WARNING", True)]
    assert programados(tx) == {}
