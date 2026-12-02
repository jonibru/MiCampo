"""Segunda ronda de casos borde de costos, granos, auditoría, mensajes del bot y controles de texto.

Prueba lo que agregaron 013a6e9 y ebc47f0 sobre 20261203120000_costos_granos_auditoria.sql:
  * moneda (RN-01, RN-16) en costo_general y en el flete de movimiento_grano (app.tipo_cambio_de_carga);
  * historial de sueldos (sueldo_empleado, app.sueldo_vigente);
  * visibilidad RB-18 del encargado 'sin_costos' y app.anular_costo_general;
  * la cosecha exige ciclo sembrado y el ciclo con cosechas conserva su cultivo (RN-02), también con cargas a la vez;
  * defensas nuevas: NaN e infinito, fechas finitas, textos con algún carácter visible, y test_contrato;
  * auditoría global, unicidad normalizada de acopio y empleado;
  * mensajes del bot por usuario (app.mensaje_del_contexto, app.tomar_mensaje, app.encolar_mensaje);
  * trigger nuevo de labor (tipo de cambio dicho y descripción de "otra").

Los errores encontrados quedan con xfail(strict=True) y su motivo: el arreglo lo hace quien corresponde.
"""
import random
import threading
import time
import uuid
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

import psycopg
import pytest
import test_contrato
from conftest import PASSWORD_APP, _conninfo
from helpers import crear_establecimiento, ctx, falla, filas, nuevo_telefono, uno

HOY_AR = "(now() at time zone 'America/Argentina/Buenos_Aires')::date"


class _Deshacer(Exception):
    pass


# Datos -----------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def z(admin):
    """Un establecimiento (encargado 'sin_costos', el valor por defecto) con empleado, sueldo, costos del dueño,
    ciclo de soja abierto y acopio; y otro establecimiento con lo mismo."""
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    maiz = uno(admin, "select id from cultivo where nombre = 'Maíz'")
    datos = {}
    for clave in ("A", "B"):
        e = crear_establecimiento(admin, f"Bordes2 {clave}")
        e["soja"], e["maiz"] = soja, maiz
        e["empleado"] = uno(admin, "insert into empleado (establecimiento_id, nombre) values (%s, 'Ana') returning id",
                            e["est"])
        admin.execute("insert into sueldo_empleado (establecimiento_id, empleado_id, desde, moneda, monto, creado_por) "
                      "values (%s, %s, '2026-01-01', 'USD', 977, %s)", (e["est"], e["empleado"], e["dueno"]))
        e["costo_dueno"] = uno(admin, "insert into costo_general (establecimiento_id, mes, tipo, monto, creado_por, origen) "
                                      "values (%s, '2026-11-01', 'otro', 4321, %s, 'panel') returning id",
                               e["est"], e["dueno"])
        e["sueldo_dueno"] = uno(admin, "insert into costo_general (establecimiento_id, mes, tipo, empleado_id, monto, "
                                       "creado_por, origen) values (%s, '2026-11-01', 'sueldo', %s, 9876, %s, 'panel') "
                                       "returning id", e["est"], e["empleado"], e["dueno"])
        e["ciclo"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                                "fecha_inicio, estado) values (%s, %s, %s, 2026, 100, '2026-11-01', 'abierto') returning id",
                         e["est"], e["lote"], soja)
        e["acopio"] = uno(admin, "insert into acopio (establecimiento_id, nombre) values (%s, 'Acopio Norte') returning id",
                          e["est"])
        datos[clave] = e
    return datos


@pytest.fixture(scope="module")
def dolar(admin):
    """Cotizaciones de 2019 (con bordes de medianoche en hora argentina) y una de ahora. Se borran al final."""
    filas_tc = (("2019-06-10 11:00-03", 40, "automatico"),
                ("2019-06-30 23:30-03", 42, "manual"),        # 30/6 en Argentina, 1/7 en UTC
                ("2019-07-01 00:30-03", 44, "automatico"))    # 1/7 en Argentina, 30/6 en UTC
    ids = [uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values (%s, %s, %s) returning id", *f)
           for f in filas_tc]
    ids.append(uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values (now(), 1437.5, 'automatico') "
                          "returning id"))
    yield
    admin.execute("delete from tipo_cambio where id = any(%s)", (ids,))


def vigente_hoy(app):
    return filas(app, f"select valor, fuente from app.tipo_cambio_vigente({HOY_AR})")[0]


def insertar(app, tabla, **valores):
    cols = list(valores)
    return uno(app, f"insert into {tabla} ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
               *valores.values())


def costo(app, e, **extra):
    return insertar(app, "costo_general", **{"establecimiento_id": e["est"], "mes": "2026-11-01", "tipo": "otro",
                                             "monto": 150, **extra})


def envio(app, e, **extra):
    return insertar(app, "movimiento_grano", **{
        "establecimiento_id": e["est"], "cultivo_id": e["soja"], "fecha": "2027-04-20", "kg": 10000, "tipo": "envio",
        "desde": "bolson", "hacia": "acopio", "acopio_id": e["acopio"], "camiones": 1, **extra})


def visibilidad(app, e, valor):
    ctx(app, e["dueno"], e["est"])
    app.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (valor, e["est"]))


def conexion_app(base):
    return psycopg.connect(_conninfo(base, "micampo_app", PASSWORD_APP))


def redondear(valor, decimales):
    return valor.quantize(D(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


# =====================================================================================================
# 1 y 8. Moneda (RN-01, RN-16)
# =====================================================================================================

@pytest.mark.parametrize("mes", ["2019-06-01", "2019-07-01", "2030-12-01"])
def test_costo_en_pesos_toma_el_dolar_del_dia_de_carga_y_no_el_del_mes(app, z, dolar, mes):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    valor, fuente = vigente_hoy(app)
    c = costo(app, a, mes=mes, moneda="ARS", monto=14_375)
    assert filas(app, "select tipo_cambio, tipo_cambio_fuente, monto_usd from costo_general where id = %s", c) == [
        (valor, fuente, redondear(D(14_375) / valor, 2))]


@pytest.mark.parametrize("fecha, esperado", [
    ("2019-06-09", None),                       # antes de la primera cotización: se rechaza
    ("2019-06-10", (40, "automatico")),
    ("2019-06-29", (40, "automatico")),
    ("2019-06-30", (42, "manual")),             # la de las 23:30 del 30/6 en Argentina ya vale ese día
    ("2019-07-01", (44, "automatico")),         # la de las 00:30 del 1/7 en Argentina no vale el 30/6
])
def test_flete_en_pesos_con_el_dolar_de_la_fecha_del_movimiento_en_hora_argentina(app, z, dolar, fecha, esperado):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    # Antes de 2019 no hay cotizaciones en la base de prueba salvo que otro módulo las deje: se mira antes.
    previa = filas(app, "select valor from app.tipo_cambio_vigente(%s::date)", fecha)
    if esperado is None:
        if previa:
            pytest.skip("hay cotizaciones anteriores a 2019 en la base de prueba")
        falla(app, psycopg.errors.CheckViolation, "insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, "
              "kg, tipo, desde, hacia, acopio_id, camiones, moneda, flete_camion) values (%s, %s, %s, 1000, 'envio', "
              "'bolson', 'acopio', %s, 1, 'ARS', 100)", a["est"], a["soja"], fecha, a["acopio"])
        return
    m = envio(app, a, fecha=fecha, moneda="ARS", flete_camion=D("8800"))
    assert filas(app, "select tipo_cambio, tipo_cambio_fuente, flete_camion_usd from movimiento_grano where id = %s",
                 m) == [(esperado[0], esperado[1], redondear(D(8800) / esperado[0], 4))]


def test_flete_con_fecha_futura_toma_la_ultima_cotizacion(app, z, dolar):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    valor, _ = filas(app, "select valor, fuente from app.tipo_cambio_vigente('2099-01-01')")[0]
    m = envio(app, a, fecha="2099-01-01", moneda="ARS", flete_camion=1000)
    assert uno(app, "select tipo_cambio from movimiento_grano where id = %s", m) == valor


TC_INVALIDOS = [0, -1, D("-0.0001"), D("NaN"), D("Infinity"), D("-Infinity"),
                D("0.00001"), D("0.00004")]  # los dos últimos redondean a 0,0000 en numeric(14,4)


@pytest.mark.parametrize("tc", TC_INVALIDOS)
@pytest.mark.parametrize("via", ["insert", "funcion", "flete"])
def test_tipo_de_cambio_dicho_invalido_se_rechaza_con_error_claro(app, z, dolar, tc, via):
    """Nunca 'division by zero': el bot necesita un error de datos para contestar algo entendible (infinito no entra
    en numeric(14,4) y da 22003 antes de llegar al trigger)."""
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NumericValueOutOfRange)):
        with app.transaction():
            if via == "insert":
                costo(app, a, moneda="ARS", monto=1000, tipo_cambio=tc)
            elif via == "funcion":
                app.execute("select app.cargar_costo_general('2026-11-01', 'otro', 1000, 'ARS', null, null, %s)", (tc,))
            else:
                envio(app, a, moneda="ARS", flete_camion=1000, tipo_cambio=tc)


@pytest.mark.parametrize("via", ["insert", "flete"])
def test_tipo_de_cambio_gigante_se_rechaza(app, z, dolar, via):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NumericValueOutOfRange)):
        with app.transaction():
            if via == "insert":
                costo(app, a, moneda="ARS", monto=1000, tipo_cambio=D("1e12"))
            else:
                envio(app, a, moneda="ARS", flete_camion=1000, tipo_cambio=D("1e12"))


def test_el_importe_en_dolares_sale_de_los_valores_guardados(app, z):
    """Propiedad: con muchos montos y tipos de cambio con decimales de más, monto_usd = round(monto / tc, 2) y
    flete_camion_usd = round(flete / tc, 4), con monto y tc tal como quedaron guardados (sin doble redondeo)."""
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    rnd = random.Random(20261203)
    for _ in range(150):
        monto = D(rnd.randint(1, 10**9)) / D(10 ** rnd.randint(0, 4))
        tc = D(rnd.randint(1, 3 * 10**8)) / D(10 ** rnd.randint(2, 7))
        if tc <= D("0.0001"):
            continue
        c = costo(app, a, moneda="ARS", monto=monto, tipo_cambio=tc)
        m_g, tc_g, usd = filas(app, "select monto, tipo_cambio, monto_usd from costo_general where id = %s", c)[0]
        assert m_g == redondear(monto, 2) and tc_g == redondear(tc, 4)
        assert usd == redondear(m_g / tc_g, 2), (monto, tc)
        f = envio(app, a, moneda="ARS", flete_camion=monto, tipo_cambio=tc)
        fl, tcf, fusd = filas(app, "select flete_camion, tipo_cambio, flete_camion_usd from movimiento_grano "
                                   "where id = %s", f)[0]
        assert fusd == redondear(fl / tcf, 4), (monto, tc)


def test_el_redondeo_a_centavos_es_hacia_arriba_en_la_mitad(app, z):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    c = costo(app, a, moneda="ARS", monto=1, tipo_cambio=200)     # 0,005 US$
    assert uno(app, "select monto_usd from costo_general where id = %s", c) == D("0.01")
    c = costo(app, a, moneda="ARS", monto=D("0.03"), tipo_cambio=2)  # 0,015 US$
    assert uno(app, "select monto_usd from costo_general where id = %s", c) == D("0.02")


def test_ars_sin_ninguna_cotizacion_cargada_se_rechaza(base_de_prueba, z):
    """Sin ninguna cotización (base recién creada), un costo en pesos sin tipo de cambio dicho no entra."""
    a = z["A"]
    with psycopg.connect(_conninfo(base_de_prueba)) as adm:   # transacción que se revierte
        try:
            adm.execute("set local session_replication_role = replica")  # sin claves foráneas ni triggers
            adm.execute("delete from tipo_cambio")
            adm.execute("set local session_replication_role = origin")
            ctx(adm, a["dueno"], a["est"])
            for sql, params in (
                    ("insert into costo_general (establecimiento_id, mes, tipo, monto, moneda, creado_por) "
                     "values (%s, '2026-11-01', 'otro', 1000, 'ARS', %s)", (a["est"], a["dueno"])),
                    ("insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, desde, hacia, "
                     "acopio_id, camiones, moneda, flete_camion, creado_por) values (%s, %s, '2027-01-01', 1, 'envio', "
                     "'bolson', 'acopio', %s, 1, 'ARS', 100, %s)", (a["est"], a["soja"], a["acopio"], a["dueno"]))):
                with pytest.raises(psycopg.errors.CheckViolation, match="no hay tipo de cambio"):
                    with adm.transaction():
                        adm.execute(sql, params)
        finally:
            adm.rollback()


@pytest.mark.parametrize("tabla, columna, valor", [
    ("costo_general", "monto_usd", 1),
    ("costo_general", "tipo_cambio_fuente", "manual"),
    ("costo_general", "creado_por", None),
    ("costo_general", "anulada_en", "now"),
    ("movimiento_grano", "flete_camion_usd", 1),
    ("movimiento_grano", "flete_usd", 1),
    ("movimiento_grano", "tipo_cambio_fuente", "manual"),
    ("movimiento_grano", "valor_referencia_id", None),
    ("sueldo_empleado", "orden", 1),
    ("sueldo_empleado", "creado_por", None),
])
def test_el_backend_no_escribe_lo_que_calcula_el_sistema(app, z, tabla, columna, valor):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    if valor is None:
        valor = a["dueno"] if columna == "creado_por" else str(uuid.uuid4())
    base = {"costo_general": {"establecimiento_id": a["est"], "mes": "2026-11-01", "tipo": "otro", "monto": 10},
            "movimiento_grano": {"establecimiento_id": a["est"], "cultivo_id": a["soja"], "fecha": "2027-04-20",
                                 "kg": 100, "tipo": "envio", "desde": "bolson", "hacia": "acopio",
                                 "acopio_id": a["acopio"], "camiones": 1, "flete_camion": 10},
            "sueldo_empleado": {"establecimiento_id": a["est"], "empleado_id": a["empleado"], "desde": "2027-01-01",
                                "monto": 10}}[tabla]
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.GeneratedAlways)):
        with app.transaction():
            insertar(app, tabla, **base, **{columna: valor})


# =====================================================================================================
# 2. Historial de sueldos
# =====================================================================================================

def sueldo(app, e, desde, monto, moneda="USD", empleado=None):
    return insertar(app, "sueldo_empleado", establecimiento_id=e["est"], empleado_id=empleado or e["empleado"],
                    desde=desde, moneda=moneda, monto=monto)


def test_sueldo_vigente_en_meses_raros(app, z):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    emp = insertar(app, "empleado", establecimiento_id=a["est"], nombre="Historial raro")
    sueldo(app, a, "2026-03-01", 100, empleado=emp)
    vig = lambda mes: filas(app, "select monto from app.sueldo_vigente(%s, %s::date)", emp, mes)  # noqa: E731
    assert vig("2026-02-28") == []          # el día antes del primero
    assert vig("2026-03-31") == [(100,)]    # un día cualquiera del mes (no hace falta el primero)
    assert vig(None) == []
    assert vig("infinity") == [(100,)]      # 'infinity' no rompe la consulta
    # Muchos cambios con el mismo desde, del dueño y de un encargado con costos: gana el último cargado.
    visibilidad(app, a, "costos")
    for i, quien in enumerate(["dueno", "encargado", "dueno", "encargado"]):
        ctx(app, a[quien], a["est"])
        sueldo(app, a, "2026-05-01", 200 + i, empleado=emp)
    ctx(app, a["dueno"], a["est"])
    assert vig("2026-05-01") == [(203,)]
    # Uno cargado después pero con un desde anterior no pisa al de mayo.
    sueldo(app, a, "2026-04-01", 999, empleado=emp)
    assert vig("2026-05-01") == [(203,)] and vig("2026-04-15") == [(999,)]
    visibilidad(app, a, "sin_costos")


def test_sueldo_vigente_de_un_empleado_ajeno_no_devuelve_nada_aunque_seas_dueno_de_los_dos(app, z, admin):
    a, b = z["A"], z["B"]
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'dueno') "
                  "on conflict do nothing", (a["dueno"], b["est"]))
    try:
        ctx(app, a["dueno"], a["est"])
        assert filas(app, "select * from app.sueldo_vigente(%s, '2026-11-01')", b["empleado"]) == []
        # Con el empleado ajeno en el historial propio: la clave compuesta lo rechaza.
        falla(app, psycopg.errors.ForeignKeyViolation,
              "insert into sueldo_empleado (establecimiento_id, empleado_id, desde, monto) values (%s, %s, '2027-01-01', 1)",
              a["est"], b["empleado"])
        falla(app, psycopg.errors.ForeignKeyViolation,
              "select app.cargar_costo_general('2026-11-01', 'sueldo', 1, 'USD', %s)", b["empleado"])
        ctx(app, a["dueno"], b["est"])
        assert filas(app, "select monto from app.sueldo_vigente(%s, '2026-11-01')", b["empleado"]) == [(977,)]
    finally:
        admin.execute("delete from membresia where usuario_id = %s and establecimiento_id = %s", (a["dueno"], b["est"]))


@pytest.mark.parametrize("sql", [
    "update sueldo_empleado set monto = 1 where empleado_id = %s",
    "update sueldo_empleado set desde = '2020-01-01' where empleado_id = %s",
    "delete from sueldo_empleado where empleado_id = %s",
    "update empleado set establecimiento_id = establecimiento_id where id = %s",
    "delete from empleado where id = %s",
])
def test_el_historial_de_sueldos_no_se_edita_ni_se_borra(app, z, sql):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, sql, a["empleado"])


# =====================================================================================================
# 3 y 9. Visibilidad RB-18 y app.anular_costo_general
# =====================================================================================================

def test_sin_costos_no_saca_montos_por_agregados_ni_subconsultas(app, z):
    a = z["A"]
    ctx(app, a["encargado"], a["est"])
    assert filas(app, "select count(*), sum(monto), max(monto_usd) from costo_general") == [(0, None, None)]
    assert uno(app, "select count(*) from empleado e where exists "
                    "(select 1 from sueldo_empleado s where s.empleado_id = e.id and s.monto > 0)") == 0
    assert uno(app, "select count(*) from costo_general where id = %s", a["costo_dueno"]) == 0
    assert filas(app, "select * from app.sueldo_vigente(%s, '2026-11-01')", a["empleado"]) == []


def test_las_estadisticas_del_planificador_no_muestran_montos(app, z, admin):
    """pg_stats tiene los valores más comunes de cada columna: con RLS activo no se deben ver."""
    admin.execute("analyze costo_general; analyze sueldo_empleado")
    a = z["A"]
    ctx(app, a["encargado"], a["est"])
    assert filas(app, "select attname, most_common_vals::text from pg_stats "
                      "where tablename in ('costo_general', 'sueldo_empleado') and most_common_vals is not null") == []


def test_ninguna_funcion_del_sistema_que_el_backend_ejecuta_lee_costos_o_auditoria(admin):
    """Funciones SECURITY DEFINER que el backend puede ejecutar y que tocan costos, sueldos o la auditoría: solo
    app.anular_costo_general (que no devuelve nada) y app.auditar (que no se ejecuta, es un trigger)."""
    sospechosas = {r[0] for r in filas(admin, """
        select p.oid::regprocedure::text from pg_proc p
        where p.pronamespace = 'app'::regnamespace and p.prosecdef
          and has_function_privilege('micampo_app', p.oid, 'execute')
          and p.prosrc ~ '(costo_general|sueldo_empleado|auditoria)'""")}
    assert sospechosas <= {"app.anular_costo_general(uuid,text)"}, sospechosas


def test_sin_costos_insertar_con_el_id_de_un_costo_ajeno_no_revela_su_monto(app, z):
    a = z["A"]
    ctx(app, a["encargado"], a["est"])
    with pytest.raises(psycopg.errors.UniqueViolation) as err:
        with app.transaction():
            app.execute("insert into costo_general (id, establecimiento_id, mes, tipo, monto) "
                        "values (%s, %s, '2026-11-01', 'otro', 1)", (a["costo_dueno"], a["est"]))
    texto = str(err.value) + (err.value.diag.message_detail or "")
    assert "4321" not in texto


def test_sin_costos_no_convierte_un_costo_en_sueldo_por_update(app, z):
    a = z["A"]
    ctx(app, a["encargado"], a["est"])
    c = uno(app, "select app.cargar_costo_general('2026-11-01', 'viatico', 10, 'USD', %s)", a["empleado"])
    for sql in ("update costo_general set tipo = 'sueldo' where id = %s",
                "update costo_general set monto = 1 where id = %s",
                "update costo_general set empleado_id = null where id = %s"):
        falla(app, psycopg.errors.InsufficientPrivilege, sql, c)


@pytest.mark.xfail(strict=True, reason="BUG (RB-18): un UPDATE sin WHERE no aplica la política de lectura, y app.reglas_carga "
                                       "no repite la regla de sueldos: el encargado sin costos anula un sueldo suyo, que "
                                       "app.anular_costo_general le rechaza")
def test_sin_costos_un_update_sin_where_no_anula_un_sueldo(app, admin):
    """La regla "el encargado sin costos no anula sueldos" vale para todo camino, no solo para la función."""
    e = crear_establecimiento(admin, "Bordes2 update sin where")
    e["empleado"] = uno(admin, "insert into empleado (establecimiento_id, nombre) values (%s, 'Ana') returning id",
                        e["est"])
    visibilidad(app, e, "costos")
    ctx(app, e["encargado"], e["est"])
    s = uno(app, "select app.cargar_costo_general('2026-11-01', 'sueldo', 5000, 'USD', %s)", e["empleado"])
    visibilidad(app, e, "sin_costos")
    ctx(app, e["encargado"], e["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="anular sueldos"):
        with app.transaction():
            app.execute("select app.anular_costo_general(%s)", (s,))
    try:
        with app.transaction():
            app.execute("update costo_general set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'x'",
                        (e["encargado"],))
    except psycopg.Error:
        pass
    ctx(app, e["dueno"], e["est"])
    assert uno(app, "select anulada_en is null from costo_general where id = %s", s), \
        "el encargado sin costos anuló un sueldo con un UPDATE sin WHERE"


@pytest.mark.xfail(strict=True, reason="BUG menor (RB-18): sin WHERE la política de lectura no se aplica y el error de "
                                       "app.reglas_carga revela que hay costos de otra persona que el encargado no ve")
def test_sin_costos_un_update_sin_where_no_revela_si_hay_costos_ajenos(app, admin):
    """Sin WHERE, la política de lectura no se aplica: el trigger de reglas de carga sí ve las filas ajenas."""
    e = crear_establecimiento(admin, "Bordes2 oraculo")
    ctx(app, e["encargado"], e["est"])
    filas_antes = app.execute("update costo_general set motivo_anulacion = 'x'").rowcount
    admin.execute("insert into costo_general (establecimiento_id, mes, tipo, monto, creado_por, origen) "
                  "values (%s, '2026-11-01', 'otro', 77, %s, 'panel')", (e["est"], e["dueno"]))
    ctx(app, e["encargado"], e["est"])
    try:
        with app.transaction():
            filas_despues = app.execute("update costo_general set motivo_anulacion = 'x'").rowcount
    except psycopg.Error as err:
        filas_despues = f"error: {err}"
    assert filas_antes == filas_despues, "la respuesta cambia según haya o no costos del dueño"


@pytest.mark.parametrize("motivo", ["", "   ", "\t\n", None, "x'); update costo_general set monto = 0; --",
                                    "Ñandú áéí 😀" * 50])
def test_anular_con_motivos_raros(app, z, motivo):
    """No hay regla de diseño que exija motivo (RN-09 pide quién y cuándo): se acepta y se guarda tal cual."""
    a = z["A"]
    ctx(app, a["encargado"], a["est"])
    c = uno(app, "select app.cargar_costo_general('2026-11-01', 'otro', 77)")
    app.execute("select app.anular_costo_general(%s, %s)", (c, motivo))
    ctx(app, a["dueno"], a["est"])
    assert filas(app, "select motivo_anulacion, monto from costo_general where id = %s", c) == [(motivo, 77)]
    assert uno(app, "select count(*) from costo_general where monto = 0") == 0


def test_anular_un_costo_de_otro_establecimiento_siendo_dueno_de_los_dos(app, z, admin):
    a, b = z["A"], z["B"]
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'dueno') "
                  "on conflict do nothing", (a["dueno"], b["est"]))
    try:
        ctx(app, a["dueno"], a["est"])
        with pytest.raises(psycopg.errors.InvalidParameterValue, match="no existe"):
            with app.transaction():
                app.execute("select app.anular_costo_general(%s)", (b["costo_dueno"],))
        assert uno(admin, "select anulada_en is null from costo_general where id = %s", b["costo_dueno"])
    finally:
        admin.execute("delete from membresia where usuario_id = %s and establecimiento_id = %s", (a["dueno"], b["est"]))


def test_anular_sin_contexto_o_con_un_usuario_inactivo_no_anula(app, z, admin):
    a = z["A"]
    for usuario, est in ((None, None), (a["encargado"], None), (None, a["est"])):
        app.execute("select app.fijar_contexto(%s::uuid, %s::uuid, 'panel')", (usuario, est))
        with pytest.raises(psycopg.errors.InvalidParameterValue):
            with app.transaction():
                app.execute("select app.anular_costo_general(%s)", (a["costo_dueno"],))
    admin.execute("update usuario set activo = false where id = %s", (a["dueno"],))
    try:
        ctx(app, a["dueno"], a["est"])
        with pytest.raises(psycopg.errors.InvalidParameterValue):
            with app.transaction():
                app.execute("select app.anular_costo_general(%s)", (a["costo_dueno"],))
    finally:
        admin.execute("update usuario set activo = true where id = %s", (a["dueno"],))


def test_anular_dos_veces_en_conexiones_simultaneas_anula_una_sola(base_de_prueba, z, admin):
    e = crear_establecimiento(admin, "Bordes2 anular doble")
    c = uno(admin, "insert into costo_general (establecimiento_id, mes, tipo, monto, creado_por, origen) "
                   "values (%s, '2026-11-01', 'otro', 77, %s, 'panel') returning id", e["est"], e["dueno"])
    c1, c2 = conexion_app(base_de_prueba), conexion_app(base_de_prueba)
    resultado = {}
    try:
        ctx(c1, e["dueno"], e["est"])
        c1.execute("select app.anular_costo_general(%s, 'primero')", (c,))

        def segundo():
            try:
                ctx(c2, e["dueno"], e["est"])
                c2.execute("select app.anular_costo_general(%s, 'segundo')", (c,))
                c2.commit()
                resultado["ok"] = True
            except psycopg.Error as err:
                c2.rollback()
                resultado["error"] = err

        hilo = threading.Thread(target=segundo)
        hilo.start()
        time.sleep(0.5)
        c1.commit()
        hilo.join(10)
    finally:
        c1.close()
        c2.close()
    assert "error" in resultado and "anulada" in str(resultado["error"])
    assert uno(admin, "select motivo_anulacion from costo_general where id = %s", c) == "primero"
    assert uno(admin, "select count(*) from auditoria where registro_id = %s and accion = 'update'", c) == 1


# =====================================================================================================
# 4. Cosecha y ciclo sembrado (RN-02), también con dos cargas a la vez
# =====================================================================================================

def _dos_a_la_vez(base, e, primero, segundo):
    """Corre primero en una conexión sin confirmar, segundo en otra (en un hilo, por si queda esperando), confirma la
    primera y después la segunda. Devuelve el error de cada una (o None)."""
    c1, c2 = conexion_app(base), conexion_app(base)
    errores = {"primero": None, "segundo": None}
    try:
        ctx(c1, e["dueno"], e["est"])
        try:
            primero(c1)
        except psycopg.Error as err:
            errores["primero"] = err
            c1.rollback()

        def correr():
            try:
                ctx(c2, e["dueno"], e["est"])
                segundo(c2)
            except psycopg.Error as err:
                errores["segundo"] = err

        hilo = threading.Thread(target=correr)
        hilo.start()
        hilo.join(1.5)
        if errores["primero"] is None:
            c1.commit()
        hilo.join(10)
        if errores["segundo"] is None:
            c2.commit()
        else:
            c2.rollback()
    finally:
        c1.close()
        c2.close()
    return errores


def _cosechas_inconsistentes(admin, est):
    return filas(admin, """
        select c.id from cosecha c join ciclo ci on ci.id = c.ciclo_id
        where c.establecimiento_id = %s and c.anulada_en is null
          and (ci.cultivo_id is distinct from c.cultivo_id or ci.estado = 'en_preparacion' or ci.campana_anio is null)""",
                 est)


def _ciclo_sembrado(admin, nombre):
    e = crear_establecimiento(admin, nombre)
    e["soja"] = uno(admin, "select id from cultivo where nombre = 'Soja'")
    e["maiz"] = uno(admin, "select id from cultivo where nombre = 'Maíz'")
    e["ciclo"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                            "fecha_inicio, estado) values (%s, %s, %s, 2026, 100, '2026-11-01', 'abierto') returning id",
                     e["est"], e["lote"], e["soja"])
    return e


def _insertar_cosecha(e):
    return lambda c: c.execute("insert into cosecha (establecimiento_id, ciclo_id, fecha, kg, destino) "
                               "values (%s, %s, '2027-04-10', 30000, 'bolson')", (e["est"], e["ciclo"]))


def _cambiar_cultivo(e):
    return lambda c: c.execute("update ciclo set cultivo_id = %s where id = %s", (e["maiz"], e["ciclo"]))


@pytest.mark.xfail(strict=True, reason="BUG: una cosecha y un cambio de cultivo del ciclo hechos a la vez (bot y panel) "
                                       "pasan los dos: la cosecha de soja queda en un ciclo de maíz (RN-02). Los "
                                       "triggers no se ven entre sí y nada bloquea la fila del ciclo")
def test_cosecha_y_cambio_de_cultivo_a_la_vez_cosecha_primero(base_de_prueba, admin):
    e = _ciclo_sembrado(admin, "Bordes2 carrera 1")
    _dos_a_la_vez(base_de_prueba, e, _insertar_cosecha(e), _cambiar_cultivo(e))
    assert _cosechas_inconsistentes(admin, e["est"]) == []


@pytest.mark.xfail(strict=True, reason="BUG: con el cambio de cultivo del ciclo sin confirmar, una cosecha cargada a la "
                                       "vez lee el ciclo viejo y entra con el cultivo anterior (RN-02)")
def test_cosecha_y_cambio_de_cultivo_a_la_vez_cambio_primero(base_de_prueba, admin):
    e = _ciclo_sembrado(admin, "Bordes2 carrera 2")
    _dos_a_la_vez(base_de_prueba, e, _cambiar_cultivo(e), _insertar_cosecha(e))
    assert _cosechas_inconsistentes(admin, e["est"]) == []


@pytest.mark.xfail(strict=True, reason="BUG: anular la única siembra mientras se carga una cosecha en el mismo ciclo deja "
                                       "la cosecha en un ciclo en preparación, sin cultivo (RN-02)")
def test_cosecha_y_anulacion_de_la_siembra_a_la_vez(base_de_prueba, admin, app):
    e = crear_establecimiento(admin, "Bordes2 carrera siembra")
    ctx(app, e["dueno"], e["est"])
    siembra = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) values "
                       "(%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', 50, "
                       "(select id from cultivo where nombre = 'Soja')) returning id", e["est"], e["lote"])
    e["ciclo"] = uno(app, "select ciclo_id from labor where id = %s", siembra)
    app.commit()
    anular = lambda c: c.execute("update labor set anulada_en = now(), anulada_por = %s where id = %s",  # noqa: E731
                                 (e["dueno"], siembra))
    _dos_a_la_vez(base_de_prueba, e, _insertar_cosecha(e), anular)
    assert _cosechas_inconsistentes(admin, e["est"]) == []


def test_resiembra_anular_una_de_dos_siembras_con_cosecha_se_permite(app, admin):
    e = crear_establecimiento(admin, "Bordes2 resiembra")
    ctx(app, e["dueno"], e["est"])
    siembras = [uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) values "
                         "(%s, %s, (select id from tipo_labor where codigo = 'siembra'), %s, 50, "
                         "(select id from cultivo where nombre = 'Soja')) returning id", e["est"], e["lote"], f)
                for f in ("2026-11-20", "2026-12-05")]
    ciclo = uno(app, "select ciclo_id from labor where id = %s", siembras[0])
    insertar(app, "cosecha", establecimiento_id=e["est"], ciclo_id=ciclo, fecha="2027-04-10", kg=1000, destino="bolson")
    app.execute("update labor set anulada_en = now(), anulada_por = %s where id = %s", (e["dueno"], siembras[0]))
    assert filas(app, "select estado, campana_anio from ciclo where id = %s", ciclo) == [("abierto", 2026)]
    # La segunda (y última) ya no se puede anular.
    falla(app, psycopg.errors.CheckViolation, "update labor set anulada_en = now(), anulada_por = %s where id = %s",
          e["dueno"], siembras[1])


def test_cerrar_y_reabrir_un_ciclo_con_cosechas_conserva_cultivo_y_campana(app, admin):
    e = crear_establecimiento(admin, "Bordes2 cerrar reabrir")
    ctx(app, e["dueno"], e["est"])
    siembra = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) values "
                       "(%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', 50, "
                       "(select id from cultivo where nombre = 'Soja')) returning id", e["est"], e["lote"])
    ciclo = uno(app, "select ciclo_id from labor where id = %s", siembra)
    c = insertar(app, "cosecha", establecimiento_id=e["est"], ciclo_id=ciclo, fecha="2027-04-10", kg=1000, destino="bolson")
    app.execute("select app.cerrar_lote(%s, '2027-04-15')", (e["lote"],))
    # Cerrado: la siembra no se anula (RN-02) y el cultivo no cambia.
    falla(app, psycopg.errors.CheckViolation, "update labor set anulada_en = now(), anulada_por = %s where id = %s",
          e["dueno"], siembra)
    falla(app, psycopg.errors.CheckViolation, "update ciclo set cultivo_id = null where id = %s", ciclo)
    app.execute("select app.reabrir_ciclo(%s)", (ciclo,))
    assert filas(app, "select estado, campana_anio from ciclo where id = %s", ciclo) == [("abierto", 2026)]
    # Anulada la cosecha, recién ahí se anula la siembra y el ciclo vuelve a preparación.
    app.execute("update cosecha set anulada_en = now(), anulada_por = %s where id = %s", (e["dueno"], c))
    app.execute("update labor set anulada_en = now(), anulada_por = %s where id = %s", (e["dueno"], siembra))
    assert uno(app, "select estado from ciclo where id = %s", ciclo) == "en_preparacion"
    falla(app, psycopg.errors.CheckViolation, "insert into cosecha (establecimiento_id, ciclo_id, fecha, kg, destino) "
          "values (%s, %s, '2027-04-10', 1, 'bolson')", e["est"], ciclo)


def test_la_cosecha_no_toma_un_cultivo_ajeno_ni_con_un_ciclo_ajeno(app, z):
    a, b = z["A"], z["B"]
    ctx(app, a["dueno"], a["est"])
    for est, ciclo in ((a["est"], b["ciclo"]), (b["est"], b["ciclo"]), (b["est"], a["ciclo"])):
        with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.InsufficientPrivilege,
                            psycopg.errors.NotNullViolation)):
            with app.transaction():
                insertar(app, "cosecha", establecimiento_id=est, ciclo_id=ciclo, fecha="2027-04-10", kg=1, destino="bolson")


# =====================================================================================================
# 5. Constraints nuevas: NaN, infinito, textos visibles; test_contrato; la migración sobre datos
# =====================================================================================================

def test_ninguna_columna_es_de_un_tipo_que_escape_a_las_defensas(admin):
    """rechazar_no_finitos y el contrato miran el nombre del tipo: un dominio sobre numeric, un arreglo o un interval
    ('infinity' existe desde PostgreSQL 17) se les escapan. Hoy no hay ninguno."""
    assert filas(admin, """
        select c.relname, a.attname, t.typname from pg_class c
        join pg_attribute a on a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped
        join pg_type t on t.oid = a.atttypid
        where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace
          and (t.typtype = 'd' or t.typname in ('interval', 'money', 'float4', 'float8', '_numeric', '_date',
                                                  '_timestamp', '_timestamptz', '_interval'))""") == []


def _con_tabla_nueva(admin, ddl, chequeo):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            admin.execute(ddl)
            try:
                chequeo(admin)
            except AssertionError:
                raise _Deshacer
            raise AssertionError("el contrato no detectó la tabla mal protegida")


@pytest.mark.xfail(strict=True, reason="BUG (contrato): un importe declarado con un dominio sobre numeric no lo ve "
                                       "test_contrato ni lo cubre app.rechazar_no_finitos (miran typname = 'numeric')")
def test_el_contrato_detecta_un_dominio_numerico_sin_defensa(admin):
    _con_tabla_nueva(admin, "create domain public.zz_importe as numeric(12, 2) check (value > 0); "
                            "create table public.zz_dominio (id uuid primary key, monto public.zz_importe not null)",
                     test_contrato.test_ninguna_columna_numerica_acepta_nan_ni_infinito)


def test_rechazar_no_finitos_y_el_check_de_nombre_cubren_una_tabla_nueva(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            admin.execute("create table public.zz_nueva (id uuid primary key, monto numeric(10, 2), "
                          "fecha date, hora timestamptz, nombre text)")
            admin.execute("select app.rechazar_no_finitos('public.zz_nueva')")
            admin.execute("select app.rechazar_no_finitos('public.zz_nueva')")  # dos veces no duplica
            test_contrato.test_ninguna_columna_numerica_acepta_nan_ni_infinito(admin)
            test_contrato.test_ninguna_fecha_acepta_infinito(admin)
            for valores in ("(gen_random_uuid(), 'NaN', null, null, 'a')", "(gen_random_uuid(), null, 'infinity', null, 'a')",
                            "(gen_random_uuid(), null, null, '-infinity', 'a')"):
                with pytest.raises(psycopg.errors.CheckViolation):
                    with admin.transaction():
                        admin.execute(f"insert into public.zz_nueva values {valores}")
            raise _Deshacer


def test_el_backend_no_ejecuta_rechazar_no_finitos(app):
    falla(app, psycopg.errors.InsufficientPrivilege, "select app.rechazar_no_finitos('public.lote')")


CERO_ANCHO = pytest.mark.xfail(strict=True, reason="BUG menor: un nombre o una descripción de un solo espacio de "
                                                  "ancho cero (U+200B) pasa el control de algún carácter visible")


@pytest.mark.parametrize("nombre", ["\u00a0", "\u00a0\u00a0", pytest.param("\u200b", marks=CERO_ANCHO),
                                    "\u3000", "\u2003"])
@pytest.mark.parametrize("tabla", ["empleado", "acopio"])
def test_un_nombre_de_espacios_unicode_no_es_visible(app, z, tabla, nombre):
    """Espacio duro (lo deja un copiar y pegar de Excel o de WhatsApp web), de ancho cero, ideográfico, eme."""
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            insertar(app, tabla, establecimiento_id=a["est"], nombre=nombre)


def test_textos_obligatorios_sin_ningun_control(admin):
    """Columnas de texto not null de las tablas públicas sin ningún check (ni lista de valores ni carácter visible).
    Las que el sistema completa solo se aceptan; las que dice la persona deberían tener control."""
    del_sistema = {("mensaje_bot", "telefono"), ("usuario", "telefono_whatsapp"), ("auditoria", "tabla"),
                   ("auditoria", "accion"),
                   ("tipo_labor", "codigo")}  # global, lo carga el administrador; los códigos los usa el sistema
    sueltas = {(t, c) for t, c in filas(admin, """
        select c.relname, a.attname from pg_class c
        join pg_attribute a on a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped
        where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace and a.atttypid = 'text'::regtype
          and a.attnotnull
          and not exists (select 1 from pg_constraint k where k.conrelid = c.oid and k.contype = 'c'
                          and a.attnum = any(k.conkey))""")}
    assert sueltas - del_sistema == set()


def test_la_migracion_se_aplica_sobre_una_base_con_el_catalogo_y_datos_validos(admin):
    """Repite el bloque final de la migración (rechazar_no_finitos y el check de nombre) sobre la base ya cargada:
    no agrega nada nuevo ni falla. La aplicación completa sobre una base con el catálogo base cargado por
    micampo.catalogo se probó a mano (ver el reporte)."""
    antes = uno(admin, "select count(*) from pg_constraint where connamespace = 'public'::regnamespace")
    with admin.transaction():
        admin.execute("""
            do $$
            declare t record;
            begin
              for t in select c.oid::regclass as tabla from pg_class c
                       where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace loop
                perform app.rechazar_no_finitos(t.tabla);
              end loop;
            end $$""")
    assert uno(admin, "select count(*) from pg_constraint where connamespace = 'public'::regnamespace") == antes


# =====================================================================================================
# 6 y 7. Auditoría global, unicidad normalizada
# =====================================================================================================

def test_el_backend_no_escribe_las_tablas_globales_auditadas(app, z):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    for sql in ("update cultivo set nombre = nombre", "insert into cultivo (nombre) values ('Colza')",
                "update tipo_labor set nombre = nombre", "delete from tipo_labor",
                "insert into tipo_cambio (fecha_hora, valor, fuente) values (now(), 1, 'manual')"):
        falla(app, psycopg.errors.InsufficientPrivilege, sql)


def test_cambiar_un_cultivo_audita_global_aunque_el_admin_tenga_contexto(admin, z):
    a = z["A"]
    with pytest.raises(_Deshacer):
        with admin.transaction():
            ctx(admin, a["dueno"], a["est"], origen="sistema")
            admin.execute("update cultivo set nombre = nombre || ' x' where nombre = 'Soja'")
            assert filas(admin, "select establecimiento_id, usuario_id from auditoria where tabla = 'cultivo' "
                                "order by creado_en desc limit 1") == [(None, a["dueno"])]
            raise _Deshacer


BLANCO_EN_BORDE = pytest.mark.xfail(strict=True, reason="BUG: app.normalizar hace btrim (solo espacios) antes de "
                                                       "unaccent y de la regex de blancos: una tabulación, un salto de "
                                                       "línea o un espacio duro al principio o al final quedan como un "
                                                       "espacio y el nombre se duplica (RN-09, bot empareja por nombre)")


@pytest.mark.parametrize("nombre", ["ANA", " ana ", "Aná", pytest.param("\tana", marks=BLANCO_EN_BORDE),
                                    pytest.param("\nAna", marks=BLANCO_EN_BORDE),
                                    pytest.param("ana\t", marks=BLANCO_EN_BORDE),
                                    pytest.param("Ana\n", marks=BLANCO_EN_BORDE),
                                    pytest.param("Ana\u00a0", marks=BLANCO_EN_BORDE)])
def test_el_empleado_duplicado_por_mayusculas_tildes_o_blancos_se_rechaza(app, z, nombre):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.UniqueViolation, "insert into empleado (establecimiento_id, nombre) values (%s, %s)",
          a["est"], nombre)


@pytest.mark.parametrize("nombre", ["Acopio\u00a0Norte", "Acopio  Nórte", "ACOPIO\tNORTE",
                                    pytest.param("Acopio Norte\u00a0", marks=BLANCO_EN_BORDE),
                                    pytest.param("Acopio Norte\r\n", marks=BLANCO_EN_BORDE)])
def test_el_acopio_duplicado_con_espacios_raros_se_rechaza(app, z, nombre):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.UniqueViolation, "insert into acopio (establecimiento_id, nombre) values (%s, %s)",
          a["est"], nombre)


def test_tilde_combinada_y_tilde_precompuesta_son_el_mismo_empleado(app, z):
    """'José' escrito con la tilde como carácter aparte (NFD, típico de macOS) vs. precompuesta (NFC)."""
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    insertar(app, "empleado", establecimiento_id=a["est"], nombre="José")
    falla(app, psycopg.errors.UniqueViolation, "insert into empleado (establecimiento_id, nombre) values (%s, %s)",
          a["est"], "José")


def test_renombrar_un_empleado_a_otro_existente_se_rechaza(app, z):
    a = z["A"]
    ctx(app, a["dueno"], a["est"])
    otro = insertar(app, "empleado", establecimiento_id=a["est"], nombre="Beto")
    falla(app, psycopg.errors.UniqueViolation, "update empleado set nombre = ' ANA ' where id = %s", otro)


# =====================================================================================================
# 10. Mensajes del bot por usuario
# =====================================================================================================

@pytest.fixture
def mb(admin):
    e = crear_establecimiento(admin, "Bordes2 mensajes")
    admin.execute("update mensaje_bot set estado = 'ejecutado' where estado in ('recibido', 'en_espera', 'procesando', "
                  "'esperando_confirmacion')")
    for quien in ("dueno", "encargado"):
        tel = uno(admin, "select telefono_whatsapp from usuario where id = %s", e[quien])
        e[f"tel_{quien}"] = tel
        e[f"wamid_{quien}"] = f"wamid.{uuid.uuid4().hex}"
        e[f"msg_{quien}"] = uno(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', %s, null, "
                                       "%s)", e[f"wamid_{quien}"], tel, f"Sueldo de Ana 1.500.000, de {quien}",
                                "2026-12-01 10:00-03" if quien == "dueno" else "2026-12-01 11:00-03")
    return e


@pytest.mark.xfail(strict=True, reason="BUG (RB-18, mensajes por usuario): app.tomar_mensaje es SECURITY DEFINER, no mira "
                                       "el contexto y devuelve el mensaje entero de cualquier persona: con el contexto "
                                       "de un encargado devuelve el texto del dueño (y lo pasa a 'procesando')")
def test_un_encargado_no_toma_ni_lee_el_mensaje_del_dueno_con_tomar_mensaje(app, mb):
    ctx(app, mb["encargado"], mb["est"])
    tomados = filas(app, "select id, texto from app.tomar_mensaje()")
    assert all(id_ != mb["msg_dueno"] for id_, _ in tomados), tomados


def test_reencolar_el_mensaje_del_dueno_no_devuelve_su_contenido(app, mb):
    """RB-02: el mismo id del canal devuelve el existente; solo ids, nunca el texto ni el borrador."""
    ctx(app, mb["encargado"], mb["est"])
    r = filas(app, "select * from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'otro', null, now())",
              mb["wamid_dueno"], mb["tel_encargado"])
    assert r == [(mb["msg_dueno"], False, mb["dueno"], mb["est"])]
    assert uno(app, "select count(*) from mensaje_bot where id = %s", mb["msg_dueno"]) == 0
    assert uno(app, "select count(*) from mensaje_bot where id_canal = %s", mb["wamid_dueno"]) == 0


@pytest.mark.parametrize("llamada", [
    "select (app.actualizar_mensaje(%s)).texto",
    "select (app.actualizar_mensaje(%s, p_metricas => '{}')).borrador",
    "select app.registrar_evento(%s, 'pregunta')",
    "select app.mensaje_del_contexto(%s)",
])
def test_el_encargado_no_toca_el_mensaje_del_dueno_por_ninguna_funcion(app, mb, llamada):
    ctx(app, mb["encargado"], mb["est"], origen="bot")
    with pytest.raises(psycopg.Error, match="otra persona|permission denied"):
        with app.transaction():
            app.execute(llamada, (mb["msg_dueno"],))


def test_el_contexto_sin_usuario_no_abre_los_mensajes_del_establecimiento(app, mb):
    """El worker procesa sin contexto los de números desconocidos; con establecimiento pero sin usuario, nada."""
    app.execute("select app.fijar_contexto(null, %s::uuid, 'bot')", (mb["est"],))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            app.execute("select (app.actualizar_mensaje(%s)).texto", (mb["msg_dueno"],))
    assert uno(app, "select count(*) from mensaje_bot") == 0


def test_un_encargado_dado_de_baja_no_lee_ni_sus_propios_mensajes(app, mb, admin):
    admin.execute("update membresia set activa = false where usuario_id = %s", (mb["encargado"],))
    try:
        ctx(app, mb["encargado"], mb["est"])
        assert uno(app, "select count(*) from mensaje_bot") == 0
        assert uno(app, "select count(*) from evento_bot") == 0
    finally:
        admin.execute("update membresia set activa = true where usuario_id = %s", (mb["encargado"],))


def test_dos_workers_toman_mensajes_de_personas_distintas_en_paralelo(base_de_prueba, mb):
    c1, c2 = conexion_app(base_de_prueba), conexion_app(base_de_prueba)
    try:
        r1 = filas(c1, "select id, usuario_id from app.tomar_mensaje()")
        r2 = filas(c2, "select id, usuario_id from app.tomar_mensaje()")
        assert {r1[0][0], r2[0][0]} == {mb["msg_dueno"], mb["msg_encargado"]}
    finally:
        c1.rollback()
        c2.rollback()
        c1.close()
        c2.close()


def test_un_numero_desconocido_no_queda_visible_para_nadie(app, mb, admin):
    desconocido = uno(admin, "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, 'texto', 'hola', null, now())",
                      f"wamid.{uuid.uuid4().hex}", nuevo_telefono())
    ctx(app, mb["dueno"], mb["est"])
    assert uno(app, "select count(*) from mensaje_bot where id = %s", desconocido) == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            app.execute("select (app.actualizar_mensaje(%s)).texto", (desconocido,))


# =====================================================================================================
# 11. Trigger nuevo de labor y textos visibles
# =====================================================================================================

def _labor(app, e, codigo, **extra):
    valores = {"establecimiento_id": e["est"], "lote_id": e["lote"], "fecha": "2026-11-25", "ha": 10, **extra}
    cols = list(valores)
    return uno(app, f"insert into labor ({', '.join(cols)}, tipo_labor_id) values ({', '.join(['%s'] * len(cols))}, "
                    "(select id from tipo_labor where codigo = %s)) returning id", *valores.values(), codigo)


@pytest.mark.parametrize("tc", TC_INVALIDOS)
def test_labor_con_tipo_de_cambio_invalido_da_23514(app, admin, tc):
    e = crear_establecimiento(admin, "Bordes2 labor tc")
    ctx(app, e["dueno"], e["est"])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NumericValueOutOfRange)):
        with app.transaction():
            _labor(app, e, "disco", moneda="ARS", costo_declarado=1000, contratado=True, tipo_cambio=tc)


@pytest.mark.parametrize("descripcion", ["\u00a0", pytest.param("\u200b", marks=CERO_ANCHO), "\u3000"])
def test_labor_otra_con_descripcion_de_espacios_unicode(app, admin, descripcion):
    e = crear_establecimiento(admin, "Bordes2 labor otra")
    ctx(app, e["dueno"], e["est"])
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            _labor(app, e, "otra", descripcion=descripcion)
