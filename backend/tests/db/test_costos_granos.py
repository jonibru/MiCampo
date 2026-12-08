"""Costos del establecimiento y cosecha y granos: tablas, reglas de integridad y protección.

RF-20, RN-15 (empleados, historial de sueldos y costos generales), RN-01, RN-16 (pesos con tipo de cambio),
RF-30, RN-02, RN-05, RN-20 (cosecha), RF-14, RF-16, RF-41, RN-27, RN-32, RN-33 (movimientos de granos),
RN-07, RN-09 (nada se borra), RNF-16 (aislamiento).
Las operaciones del piloto 2 (costos de embolsar y flete total, stock, ventas, rinde) no están acá: solo las tablas.
La visibilidad de los costos para el encargado (RB-18) está en test_visibilidad_costos.py.
"""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

NUEVAS = ["empleado", "sueldo_empleado", "costo_general", "acopio", "cosecha", "movimiento_grano"]
CARGAS = ["costo_general", "cosecha", "movimiento_grano"]


@pytest.fixture(scope="module")
def g(admin):
    """Dos establecimientos (los encargados con visibilidad 'todo'), cada uno con un ciclo de soja abierto,
    uno en preparación sin cultivo, uno cerrado, un acopio y un empleado."""
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    maiz = uno(admin, "select id from cultivo where nombre = 'Maíz'")
    datos = {}
    for clave in ("A", "B"):
        e = crear_establecimiento(admin, f"Granos {clave}")
        admin.execute("update establecimiento set visibilidad_encargado = 'todo' where id = %s", (e["est"],))
        e["soja"], e["maiz"] = soja, maiz
        e["ciclo"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                                "fecha_inicio, estado) values (%s, %s, %s, 2026, 100, '2026-11-01', 'abierto') returning id",
                         e["est"], e["lote"], soja)
        lote2 = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Lote 2', 50) "
                           "returning id", e["est"], e["campo"])
        e["ciclo_sin_cultivo"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, ha_limpias, fecha_inicio) "
                                            "values (%s, %s, 50, '2026-11-01') returning id", e["est"], lote2)
        lote3 = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Lote 3', 80) "
                           "returning id", e["est"], e["campo"])
        e["ciclo_cerrado"] = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                                        "fecha_inicio, fecha_cierre, estado) values (%s, %s, %s, 2025, 80, '2025-11-01', "
                                        "'2026-05-10', 'cerrado') returning id", e["est"], lote3, maiz)
        e["acopio"] = uno(admin, "insert into acopio (establecimiento_id, nombre) values (%s, 'Acopio Norte') returning id",
                          e["est"])
        e["empleado"] = uno(admin, "insert into empleado (establecimiento_id, nombre) values (%s, 'Juan') returning id",
                            e["est"])
        datos[clave] = e
    return datos


@pytest.fixture(scope="module")
def dolar_2024(admin):
    """Cotizaciones de marzo de 2024 y una de hoy. Se borran al terminar el módulo."""
    ids = [uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values (%s, %s, %s) returning id", fh, v, f)
           for fh, v, f in (("2024-03-10 11:00-03", 900, "automatico"), ("2024-03-29 16:00-03", 950, "manual"),
                            ("2024-04-02 11:00-03", 990, "automatico"))]
    ids.append(uno(admin, "insert into tipo_cambio (fecha_hora, valor, fuente) values (now(), 1234, 'automatico') returning id"))
    yield
    admin.execute("delete from tipo_cambio where id = any(%s)", (ids,))


# Ayudas ---------------------------------------------------------------------------------------------

def insertar(app, tabla, **valores):
    cols = list(valores)
    return uno(app, f"insert into {tabla} ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
               *valores.values())


def cosecha(app, e, **extra):
    valores = {"establecimiento_id": e["est"], "ciclo_id": e["ciclo"], "fecha": "2027-04-10", "kg": 30000,
               "destino": "bolson", **extra}
    return insertar(app, "cosecha", **valores)


def movimiento(app, e, clase, **extra):
    """Un movimiento válido de la clase pedida (ajuste, envío o venta), con lo que se quiera cambiar en extra."""
    base = {"ajuste": {"desde": "bolson"},
            "envio": {"desde": "bolson", "hacia": "acopio", "acopio_id": e["acopio"], "camiones": 1},
            "venta": {"desde": "acopio", "hacia": "vendido", "acopio_id": e["acopio"], "precio_bruto_t_usd": 300}}[clase]
    valores = {"establecimiento_id": e["est"], "cultivo_id": e["soja"], "fecha": "2027-04-20", "kg": 10000,
               "tipo": clase, **base, **extra}
    return insertar(app, "movimiento_grano", **valores)


def costo(app, e, **extra):
    valores = {"establecimiento_id": e["est"], "mes": "2026-11-01", "tipo": "otro", "descripcion": "Gasto varios", "monto": 150, **extra}
    return insertar(app, "costo_general", **valores)


def sueldo(app, e, desde="2026-01-01", monto=1_000_000, moneda="ARS", empleado=None):
    return insertar(app, "sueldo_empleado", establecimiento_id=e["est"], empleado_id=empleado or e["empleado"],
                    desde=desde, moneda=moneda, monto=monto)


def nueva_fila(app, e, tabla):
    """Una fila válida de cada tabla nueva, cargada por quien tenga el contexto."""
    if tabla == "empleado":
        return insertar(app, "empleado", establecimiento_id=e["est"], nombre="Pedro")
    if tabla == "sueldo_empleado":
        return sueldo(app, e)
    if tabla == "acopio":
        return insertar(app, "acopio", establecimiento_id=e["est"], nombre="Acopio Sur")
    if tabla == "costo_general":
        return costo(app, e)
    if tabla == "cosecha":
        return cosecha(app, e)
    return movimiento(app, e, "ajuste")


def fila(app, tabla, id_, columnas):
    return filas(app, f"select {columnas} from {tabla} where id = %s", id_)[0]


def anular(app, tabla, id_, usuario):
    app.execute(f"update {tabla} set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'me equivoqué' "
                "where id = %s", (usuario, id_))


def rechaza_fila(app, error, funcion, *args, match=None, **kwargs):
    with pytest.raises(error, match=match):
        with app.transaction():
            funcion(*args, **kwargs)


# Protección ----------------------------------------------------------------------------------------

def test_las_tablas_nuevas_estan_protegidas(admin):
    for tabla in NUEVAS:
        habilitado, forzado = filas(admin, "select relrowsecurity, relforcerowsecurity from pg_class "
                                           "where oid = ('public.' || %s)::regclass", tabla)[0]
        assert habilitado and forzado, tabla
        assert uno(admin, "select count(*) from pg_trigger t join pg_proc p on p.oid = t.tgfoid "
                          "where t.tgrelid = ('public.' || %s)::regclass and p.proname = 'auditar' "
                          "and t.tgnargs = 0", tabla) == 1, tabla
    for tabla in CARGAS:
        assert uno(admin, "select count(*) from pg_trigger t join pg_proc p on p.oid = t.tgfoid "
                          "where t.tgrelid = ('public.' || %s)::regclass and p.proname = 'reglas_carga'", tabla) == 1, tabla


@pytest.mark.parametrize("tabla", NUEVAS)
def test_cada_carga_queda_en_la_auditoria_con_su_establecimiento(app, g, tabla):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    id_ = nueva_fila(app, a, tabla)
    est, accion, despues = filas(app, "select establecimiento_id, accion, despues from auditoria "
                                      "where tabla = %s and registro_id = %s", tabla, id_)[0]
    assert (est, accion, despues["id"]) == (a["est"], "insert", str(id_))


def test_las_cargas_guardan_quien_origen_y_mensaje(app, g):
    a = g["A"]
    mensaje = "00000000-0000-0000-0000-0000000000cc"
    ctx(app, a["encargado"], a["est"], origen="bot", mensaje=mensaje)
    for tabla in CARGAS:
        id_ = nueva_fila(app, a, tabla)
        assert fila(app, tabla, id_, "creado_por, origen, mensaje_id::text") == (a["encargado"], "bot", mensaje), tabla


def test_no_se_puede_falsificar_quien_cargo(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, costo, app, a, creado_por=a["dueno"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, creado_por=a["dueno"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "ajuste", creado_por=a["dueno"])
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, insertar, app, "sueldo_empleado", establecimiento_id=a["est"],
                 empleado_id=a["empleado"], desde="2026-01-01", monto=1, creado_por=a["encargado"])


# Aislamiento (RNF-16) --------------------------------------------------------------------------------

ACTUALIZACION = {"empleado": "activo = false", "acopio": "nombre = 'hack'", "sueldo_empleado": None}


@pytest.mark.parametrize("tabla", NUEVAS)
def test_un_establecimiento_no_ve_ni_toca_lo_de_otro(app, g, tabla):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    id_a = nueva_fila(app, a, tabla)
    assert uno(app, f"select count(*) from {tabla} where id = %s", id_a) == 1
    ctx(app, b["dueno"], b["est"])
    assert uno(app, f"select count(*) from {tabla} where establecimiento_id = %s", a["est"]) == 0
    columna = ACTUALIZACION.get(tabla, "anulada_en = now(), anulada_por = '%s'" % b["dueno"])
    if columna:
        assert app.execute(f"update {tabla} set {columna} where id = %s", (id_a,)).rowcount == 0
    if tabla == "acopio":
        assert app.execute("delete from acopio where id = %s", (id_a,)).rowcount == 0
    # Con el contexto de B no se carga nada a nombre de A.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app.transaction():
            nueva_fila(app, a, tabla)


def test_sin_contexto_no_se_ve_nada(app, g):
    for tabla in NUEVAS:
        assert uno(app, f"select count(*) from {tabla}") == 0, tabla


def test_un_usuario_no_entra_a_un_establecimiento_ajeno(app, g):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], b["est"])
    assert uno(app, "select count(*) from acopio") == 0
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, nueva_fila, app, b, "acopio")


def test_las_referencias_no_cruzan_de_establecimiento(app, g):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, cosecha, app, a, ciclo_id=b["ciclo"], cultivo_id=a["soja"])
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, cosecha, app, a, destino="acopio", acopio_id=b["acopio"])
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, movimiento, app, a, "envio", acopio_id=b["acopio"])
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, movimiento, app, a, "venta", acopio_id=b["acopio"])
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, costo, app, a, tipo="sueldo", empleado_id=b["empleado"])
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, sueldo, app, a, empleado=b["empleado"])


# Nada se borra (RN-07, RN-09) ---------------------------------------------------------------------

def test_las_cargas_los_empleados_y_sus_sueldos_no_se_borran(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for tabla in CARGAS + ["empleado", "sueldo_empleado"]:
        nueva_fila(app, a, tabla)
        falla(app, psycopg.errors.InsufficientPrivilege, f"delete from {tabla}")


def test_un_acopio_sin_uso_se_borra_y_uno_en_uso_no(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    libre = nueva_fila(app, a, "acopio")
    assert app.execute("delete from acopio where id = %s", (libre,)).rowcount == 1
    movimiento(app, a, "envio")
    falla(app, psycopg.errors.ForeignKeyViolation, "delete from acopio where id = %s", a["acopio"])


def test_un_empleado_con_costos_no_se_borra_pero_se_da_de_baja(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    costo(app, a, tipo="sueldo", empleado_id=a["empleado"], monto=900)
    app.execute("update empleado set activo = false where id = %s", (a["empleado"],))
    assert uno(app, "select activo from empleado where id = %s", a["empleado"]) is False
    falla(app, psycopg.errors.InsufficientPrivilege, "insert into empleado (establecimiento_id, nombre, activo) "
                                                     "values (%s, 'Inactivo', false)", a["est"])


# Reglas de las cargas -----------------------------------------------------------------------------

@pytest.mark.parametrize("tabla", CARGAS)
def test_el_encargado_corrige_solo_lo_suyo_y_el_dueno_todo(app, g, tabla):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    del_dueno = nueva_fila(app, a, tabla)
    ctx(app, a["encargado"], a["est"])
    propia = nueva_fila(app, a, tabla)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="sus propias cargas"):
        with app.transaction():
            anular(app, tabla, del_dueno, a["encargado"])
    anular(app, tabla, propia, a["encargado"])
    ctx(app, a["dueno"], a["est"])
    anular(app, tabla, del_dueno, a["dueno"])
    assert uno(app, f"select count(*) from {tabla} where id in (%s, %s) and anulada_en is not null", del_dueno, propia) == 2


@pytest.mark.parametrize("tabla", CARGAS)
def test_una_carga_anulada_no_se_des_anula_y_quien_cargo_no_cambia(app, g, tabla):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    id_ = nueva_fila(app, a, tabla)
    falla(app, psycopg.errors.InsufficientPrivilege, f"update {tabla} set creado_por = %s where id = %s", a["encargado"], id_)
    falla(app, psycopg.errors.InsufficientPrivilege, f"update {tabla} set origen = 'bot' where id = %s", id_)
    falla(app, psycopg.errors.CheckViolation, f"update {tabla} set anulada_en = now() where id = %s", id_)
    falla(app, psycopg.errors.InsufficientPrivilege,
          f"update {tabla} set anulada_en = now(), anulada_por = %s where id = %s", a["encargado"], id_)
    anular(app, tabla, id_, a["dueno"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          f"update {tabla} set anulada_en = null, anulada_por = null where id = %s", id_)


def test_las_cargas_no_se_editan_solo_se_anulan(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "update costo_general set monto = 1 where id = %s", costo(app, a))
    falla(app, psycopg.errors.InsufficientPrivilege, "update cosecha set kg = 1 where id = %s", cosecha(app, a))
    falla(app, psycopg.errors.InsufficientPrivilege, "update movimiento_grano set kg = 1 where id = %s",
          movimiento(app, a, "ajuste"))
    falla(app, psycopg.errors.InsufficientPrivilege, "update sueldo_empleado set monto = 1 where id = %s", sueldo(app, a))


def test_el_backend_no_escribe_lo_que_calcula_el_sistema(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    ref = uno(app, "insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor) "
                   "values (%s, 'embolsado', %s, 2026, 5) returning id", a["est"], a["soja"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, costo_embolsado_usd=150)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, valor_referencia_id=ref)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "envio", flete_usd=500)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "envio", flete_camion_usd=500)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "envio", valor_referencia_id=ref)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "envio", tipo_cambio_fuente="manual")
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, costo, app, a, monto_usd=150)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, costo, app, a, tipo_cambio_fuente="manual")


def test_los_movimientos_de_cosecha_no_los_carga_el_backend(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    c = cosecha(app, a)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "ajuste",
                 tipo="cosecha", desde=None, hacia="bolson", cosecha_id=c)
    rechaza_fila(app, psycopg.errors.CheckViolation, movimiento, app, a, "ajuste", tipo="cosecha", desde=None, hacia="bolson")


# Costos del establecimiento (RF-20, RN-15) -----------------------------------------------------------

def test_costos_generales_validos(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    costo(app, a, tipo="sueldo", empleado_id=a["empleado"], monto=900)
    costo(app, a, tipo="viatico", empleado_id=a["empleado"], monto=50)
    costo(app, a, tipo="viatico", monto=80)
    costo(app, a, tipo="mantenimiento", monto=300, descripcion="Service del tractor")
    costo(app, a, tipo="otro", monto=20.5)
    assert uno(app, "select sum(monto_usd) from costo_general where establecimiento_id = %s", a["est"]) == D("1350.50")


def test_costos_generales_invalidos(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for extra in ({"tipo": "flete"},                                   # los fletes van en movimiento_grano
                  {"tipo": "sueldo"},                                  # un sueldo lleva empleado
                  {"tipo": "mantenimiento", "empleado_id": a["empleado"]},
                  {"mes": "2026-11-15"},                               # el mes es su primer día
                  {"monto": 0},
                  {"monto": -10},
                  {"moneda": "EUR"},
                  {"tipo_cambio": 1000},                               # tipo de cambio sin pesos
                  {"moneda": "ARS", "tipo_cambio": 0},
                  {"moneda": "ARS", "tipo_cambio": -1000},
                  {"moneda": "ARS", "tipo_cambio": D("NaN")},
                  {"mes": "infinity"}):
        rechaza_fila(app, psycopg.errors.CheckViolation, costo, app, a, **extra)


@pytest.mark.parametrize("mes", ["2024-03-01", "2026-11-01", "2030-01-01"])
def test_rn01_costo_en_pesos_con_el_dolar_del_dia_en_que_se_carga(app, g, dolar_2024, mes):
    """RN-16: el vigente el día de la carga, con su fuente, sea cual sea el mes del costo (decisión del equipo)."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for tipo, empleado in (("sueldo", a["empleado"]), ("viatico", None), ("mantenimiento", None), ("otro", None)):
        c = costo(app, a, tipo=tipo, empleado_id=empleado, mes=mes, moneda="ARS", monto=12_340)
        assert fila(app, "costo_general", c, "monto, tipo_cambio, tipo_cambio_fuente, monto_usd") == (
            12_340, 1234, "automatico", 10), tipo


def test_rn01_costo_en_pesos_no_lleva_tipo_de_cambio_dicho(app, g, dolar_2024):
    """Desde el 4/12/2026 el tipo de cambio solo se dice en una venta (RN-16)."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.CheckViolation, costo, app, a, tipo="viatico", mes="2024-03-01", moneda="ARS",
                 monto=100_000, tipo_cambio=1000, match="el tipo de cambio no se dice")
    u = costo(app, a, mes="2024-03-01", monto=D("123.456"))  # en dólares, sin tipo de cambio
    assert fila(app, "costo_general", u, "moneda, tipo_cambio, tipo_cambio_fuente, monto_usd") == (
        "USD", None, None, D("123.46"))


def test_empleados_invalidos(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.CheckViolation, insertar, app, "empleado", establecimiento_id=a["est"], nombre="  ")
    rechaza_fila(app, psycopg.errors.UniqueViolation, insertar, app, "empleado", establecimiento_id=a["est"], nombre=" júan ")


def test_el_mismo_nombre_se_repite_entre_establecimientos(app, g):
    b = g["B"]
    ctx(app, b["dueno"], b["est"])
    insertar(app, "acopio", establecimiento_id=b["est"], nombre="Acopio Sur")
    insertar(app, "empleado", establecimiento_id=b["est"], nombre="Pedro")


# Historial de sueldos (RF-20; un cambio es una fila nueva) --------------------------------------------

def test_el_sueldo_vigente_es_el_ultimo_desde_ese_mes(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    emp = insertar(app, "empleado", establecimiento_id=a["est"], nombre="Con historial")
    sueldo(app, a, desde="2026-01-01", monto=1_000_000, empleado=emp)
    sueldo(app, a, desde="2026-06-01", monto=1_200_000, empleado=emp)
    vigente = lambda mes: filas(app, "select moneda, monto from app.sueldo_vigente(%s, %s::date)", emp, mes)  # noqa: E731
    assert vigente("2025-12-01") == []                          # antes del primero, no hay
    assert vigente("2026-01-01") == [("ARS", 1_000_000)]
    assert vigente("2026-05-01") == [("ARS", 1_000_000)]
    assert vigente("2026-06-01") == [("ARS", 1_200_000)]
    assert vigente("2027-03-01") == [("ARS", 1_200_000)]
    # Un cambio con el mismo "desde" es otra fila: rige la última cargada y la anterior queda.
    sueldo(app, a, desde="2026-06-01", monto=1_250_000, empleado=emp)
    assert vigente("2026-07-01") == [("ARS", 1_250_000)]
    assert uno(app, "select count(*) from sueldo_empleado where empleado_id = %s", emp) == 3


def test_el_sueldo_pagado_es_el_costo_del_mes_y_no_cambia_con_la_referencia(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    sueldo(app, a, desde="2026-01-01", monto=900, moneda="USD")
    c = costo(app, a, tipo="sueldo", empleado_id=a["empleado"], mes="2026-03-01", monto=950)
    sueldo(app, a, desde="2026-03-01", monto=1100, moneda="USD")
    assert uno(app, "select monto_usd from costo_general where id = %s", c) == 950


def test_sueldos_invalidos(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for extra in ({"desde": "2026-01-15"}, {"monto": 0}, {"monto": -1}, {"moneda": "EUR"}, {"desde": "infinity"},
                  {"monto": D("NaN")}):
        rechaza_fila(app, psycopg.errors.CheckViolation, sueldo, app, a, **extra)
    rechaza_fila(app, psycopg.errors.ForeignKeyViolation, sueldo, app, a, empleado="00000000-0000-0000-0000-000000000000")


@pytest.mark.parametrize("valor", ["sin_costos", "costos", "todo"])
def test_el_sueldo_de_referencia_lo_carga_solo_el_dueno(app, g, valor):
    """RN-29: como los valores de referencia. El encargado, aunque tenga 'todo', no lo carga ni lo anula."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    app.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (valor, a["est"]))
    s = sueldo(app, a)
    ctx(app, a["encargado"], a["est"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, sueldo, app, a, match="solo el dueño")
    assert app.execute("update sueldo_empleado set anulada_en = now(), anulada_por = %s where id = %s",
                       (a["encargado"], s)).rowcount == 0


@pytest.mark.parametrize("valor, puede", [("sin_costos", False), ("costos", False), ("todo", True)])
def test_el_pago_de_un_sueldo_lo_carga_el_encargado_solo_con_todo(app, g, valor, puede):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    app.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (valor, a["est"]))
    ctx(app, a["encargado"], a["est"])
    llamada = "select app.cargar_costo_general('2026-11-01', 'sueldo', 900, 'USD', %s)"
    if puede:
        assert uno(app, llamada, a["empleado"]) is not None
    else:
        falla(app, psycopg.errors.InsufficientPrivilege, llamada, a["empleado"])


def test_un_sueldo_cargado_mal_se_anula_y_deja_de_regir(app, g):
    """RN-09: un "desde" mal cargado se anula; el sueldo vigente ignora las filas anuladas."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    emp = insertar(app, "empleado", establecimiento_id=a["est"], nombre="Con error")
    sueldo(app, a, desde="2026-01-01", monto=1000, empleado=emp)
    mal = sueldo(app, a, desde="2026-03-01", monto=99999, empleado=emp)
    vigente = lambda: uno(app, "select monto from app.sueldo_vigente(%s, '2026-06-01')", emp)  # noqa: E731
    assert vigente() == 99999
    anular(app, "sueldo_empleado", mal, a["dueno"])
    assert vigente() == 1000
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update sueldo_empleado set anulada_en = null, anulada_por = null where id = %s", mal)
    assert uno(app, "select count(*) from auditoria where registro_id = %s and accion = 'update'", mal) == 1


# Acopios ---------------------------------------------------------------------------------------------

def test_acopios_con_nombre_unico_en_el_establecimiento(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for nombre in ("acopio norte", "Acópio  Norte", " ACOPIO NORTE "):
        rechaza_fila(app, psycopg.errors.UniqueViolation, insertar, app, "acopio", establecimiento_id=a["est"], nombre=nombre)
    for nombre in (" ", "\t\n"):
        rechaza_fila(app, psycopg.errors.CheckViolation, insertar, app, "acopio", establecimiento_id=a["est"], nombre=nombre)
    app.execute("update acopio set nombre = 'Acopio Norte SA' where id = %s", (a["acopio"],))


def test_el_encargado_puede_agregar_un_acopio(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    assert nueva_fila(app, a, "acopio") is not None


# Cosecha (RF-30, RN-02, RN-05, RN-20) ----------------------------------------------------------------

def test_hu14_la_cosecha_toma_el_cultivo_de_su_ciclo(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    c = cosecha(app, a, humedad_pct=15.2)
    assert fila(app, "cosecha", c, "cultivo_id, kg, humedad_pct, destino, acopio_id") == (
        a["soja"], 30000, D("15.2"), "bolson", None)
    al_acopio = cosecha(app, a, destino="acopio", acopio_id=a["acopio"], cultivo_id=a["soja"])
    assert uno(app, "select acopio_id from cosecha where id = %s", al_acopio) == a["acopio"]


def test_la_cosecha_es_del_cultivo_de_un_ciclo_sembrado(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.CheckViolation, cosecha, app, a, cultivo_id=a["maiz"], match="el ciclo es de Soja")
    rechaza_fila(app, psycopg.errors.CheckViolation, cosecha, app, a, ciclo_id=a["ciclo_sin_cultivo"],
                 match="no está sembrado")


def test_un_ciclo_cerrado_acepta_cosechas(app, g):
    """RN-02: en un ciclo cerrado no se cargan labores, pero sí cosechas."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    c = cosecha(app, a, ciclo_id=a["ciclo_cerrado"], fecha="2026-05-10")
    assert uno(app, "select cultivo_id from cosecha where id = %s", c) == a["maiz"]


def test_cosechas_invalidas(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for extra in ({"kg": 0}, {"kg": -100}, {"humedad_pct": 100}, {"humedad_pct": -1},
                  {"destino": "silo"},
                  {"destino": "acopio"},                                   # sin decir cuál
                  {"destino": "bolson", "acopio_id": a["acopio"]},
                  {"destino": "acopio", "acopio_id": a["acopio"], "precio_embolsado_t_usd": 5},  # embolsado solo al bolsón
                  {"precio_embolsado_t_usd": -1},
                  {"fecha": "infinity"}, {"fecha": "-infinity"}):
        rechaza_fila(app, psycopg.errors.CheckViolation, cosecha, app, a, **extra)
    cosecha(app, a, precio_embolsado_t_usd=6)  # el valor dicho al embolsar (RN-29), en US$/t


# Un ciclo con cosechas conserva su cultivo (RN-02, decisión del equipo) -------------------------------

def test_un_ciclo_con_cosechas_no_cambia_ni_pierde_su_cultivo(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    c = cosecha(app, a)
    for sql in ("update ciclo set cultivo_id = %s where id = %s",
                "update ciclo set cultivo_id = null, campana_anio = null where id = %s",
                "update ciclo set campana_anio = null where id = %s"):
        params = (a["maiz"], a["ciclo"]) if sql.count("%s") == 2 else (a["ciclo"],)
        falla(app, psycopg.errors.CheckViolation, sql, *params)
    # Cambiar la campaña a otra sí se puede (RN-31).
    app.execute("update ciclo set campana_anio = 2027 where id = %s", (a["ciclo"],))
    # Con la cosecha anulada, el cultivo se puede corregir.
    anular(app, "cosecha", c, a["dueno"])
    app.execute("update ciclo set cultivo_id = %s where id = %s", (a["maiz"], a["ciclo"]))


def test_no_se_anula_la_siembra_de_un_ciclo_con_cosechas(app, admin):
    m = crear_establecimiento(admin, "Siembra con cosecha")
    ctx(app, m["dueno"], m["est"])
    siembra = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) values "
                       "(%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', 50, "
                       "(select id from cultivo where nombre = 'Soja')) returning id", m["est"], m["lote"])
    ciclo = uno(app, "select ciclo_id from labor where id = %s", siembra)
    c = cosecha(app, {"est": m["est"], "ciclo": ciclo})
    with pytest.raises(psycopg.errors.CheckViolation, match="tiene cosechas cargadas"):
        with app.transaction():
            anular(app, "labor", siembra, m["dueno"])
    anular(app, "cosecha", c, m["dueno"])
    anular(app, "labor", siembra, m["dueno"])
    assert uno(app, "select estado from ciclo where id = %s", ciclo) == "en_preparacion"


# Movimientos de granos (RF-14, RF-16, RF-41, RN-27, RN-32, RN-33) -------------------------------------

def test_hu06_envio_del_bolson_a_un_acopio_con_camiones(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    m = movimiento(app, a, "envio", camiones=3, flete_camion=120, patente_chasis="AB123CD", carta_porte="CP-0001",
                   kg_brutos=45000, tara_kg=15000, kg=30000)
    assert fila(app, "movimiento_grano", m, "desde, hacia, acopio_id, camiones, flete_camion_usd") == (
        "bolson", "acopio", a["acopio"], 3, 120)


def test_rn01_flete_en_pesos_con_el_dolar_actual(app, g, dolar_2024):
    """El flete en pesos va con el tipo de cambio actual, sea cual sea la fecha; solo en una venta se puede decir
    otro (RN-16, decisión del 4/12/2026)."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    m = movimiento(app, a, "envio", fecha="2024-03-30", moneda="ARS", flete_camion=123_400)
    assert fila(app, "movimiento_grano", m, "flete_camion, tipo_cambio, tipo_cambio_fuente, flete_camion_usd") == (
        123_400, 1234, "automatico", 100)
    m = movimiento(app, a, "venta", desde="bolson", camiones=2, fecha="2024-03-11", moneda="ARS", flete_camion=246_800)
    assert fila(app, "movimiento_grano", m, "tipo_cambio, tipo_cambio_fuente, flete_camion_usd") == (1234, "automatico", 200)
    m = movimiento(app, a, "venta", desde="bolson", camiones=1, moneda="ARS", flete_camion=100_000, tipo_cambio=1000)
    assert fila(app, "movimiento_grano", m, "tipo_cambio, tipo_cambio_fuente, flete_camion_usd") == (1000, "manual", 100)
    # En un envío el tipo de cambio no se dice; sin flete dicho no hay pesos; sin pesos no hay tipo de cambio.
    rechaza_fila(app, psycopg.errors.CheckViolation, movimiento, app, a, "envio", moneda="ARS", flete_camion=100_000,
                 tipo_cambio=1000, match="el tipo de cambio no se dice")
    rechaza_fila(app, psycopg.errors.CheckViolation, movimiento, app, a, "envio", moneda="ARS")
    rechaza_fila(app, psycopg.errors.CheckViolation, movimiento, app, a, "venta", desde="bolson", camiones=1,
                 flete_camion=100, tipo_cambio=1000, match="solo con importes en pesos")
    rechaza_fila(app, psycopg.errors.CheckViolation, movimiento, app, a, "ajuste", moneda="ARS", flete_camion=1)


def test_rn08_una_carta_de_porte_repetida_no_se_rechaza(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    movimiento(app, a, "envio", carta_porte="CP-0002")
    movimiento(app, a, "envio", carta_porte="CP-0002")


def test_hu18_ventas_desde_un_acopio_o_desde_el_bolson(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    movimiento(app, a, "venta", humedad_pct=14)
    movimiento(app, a, "venta", desde="bolson", acopio_id=None, camiones=2, flete_camion=100)
    movimiento(app, a, "venta", desde="bolson", camiones=1)  # puede indicar el acopio que compra
    assert uno(app, "select count(*) from movimiento_grano where tipo = 'venta' and hacia = 'vendido' "
                    "and establecimiento_id = %s", a["est"]) == 3


def test_ajustes_de_stock_sin_precio_y_con_motivo_opcional(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    movimiento(app, a, "ajuste", motivo="consumo propio")
    movimiento(app, a, "ajuste", desde="acopio", acopio_id=a["acopio"])


def test_rn32_un_movimiento_que_deja_stock_negativo_se_permite_y_se_marca_para_revisar(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    m = movimiento(app, a, "ajuste", cultivo_id=a["maiz"], kg=999999)
    app.execute("update movimiento_grano set revisar = true where id = %s", (m,))
    app.execute("update movimiento_grano set revisar = false where id = %s", (m,))


@pytest.mark.parametrize("tipo, extra", [
    ("ajuste", {"tipo": "traslado"}),                                       # tipo inválido
    ("ajuste", {"kg": 0}),
    ("ajuste", {"kg": -5}),
    ("ajuste", {"desde": "vendido"}),                                       # ubicación inválida
    ("ajuste", {"desde": None}),                                            # el ajuste dice de dónde sale
    ("ajuste", {"hacia": "bolson"}),                                        # el ajuste solo saca grano
    ("ajuste", {"precio_bruto_t_usd": 200}),                                # sin precio
    ("ajuste", {"desde": "acopio"}),                                        # sin decir qué acopio
    ("ajuste", {"acopio_id": "__acopio__"}),                                # acopio de más
    ("envio", {"desde": "acopio"}),
    ("envio", {"hacia": "vendido"}),
    ("envio", {"desde": None}),
    ("envio", {"acopio_id": None}),
    ("ajuste", {"camiones": 1}),                                           # camiones de más
    ("envio", {"camiones": 0}),
    ("envio", {"motivo": "x"}),                                             # el motivo es de los ajustes
    ("envio", {"kg_brutos": 10000, "tara_kg": 10000}),                      # la tara es menor que el bruto
    ("envio", {"flete_camion": -1}),
    ("envio", {"fecha": "infinity"}),
    ("venta", {"precio_bruto_t_usd": None}),                                # la venta lleva precio
    ("venta", {"precio_bruto_t_usd": 0}),
    ("venta", {"hacia": "acopio"}),
    ("venta", {"desde": None}),
    ("venta", {"camiones": 1}),                                             # desde un acopio no hay camiones
    ("venta", {"desde": "bolson", "camiones": 0}),
    ("venta", {"humedad_pct": 100}),
    ("ajuste", {"humedad_pct": 14}),                                        # la humedad es de las ventas
    ("ajuste", {"patente_chasis": "AB123CD"}),                                   # datos del camión sin camiones
    ("ajuste", {"carta_porte": "CP-1"}),
    ("ajuste", {"flete_camion": 10}),
])
def test_movimientos_invalidos(app, g, tipo, extra):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    extra = {k: (a["acopio"] if v == "__acopio__" else v) for k, v in extra.items()}
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            movimiento(app, a, tipo, **extra)


def test_movimientos_de_un_acopio_de_otro_cultivo_conviven(app, g):
    """El stock es por grano y ubicación: el mismo acopio recibe soja y maíz."""
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    movimiento(app, a, "envio")
    movimiento(app, a, "envio", cultivo_id=a["maiz"])
    assert {f[0] for f in filas(app, "select cultivo_id from movimiento_grano where acopio_id = %s", a["acopio"])} == {
        a["soja"], a["maiz"]}


def test_un_establecimiento_nuevo_no_hereda_granos(app, admin):
    m = crear_establecimiento(admin, "Sin granos")
    ctx(app, m["dueno"], m["est"])
    for tabla in NUEVAS:
        assert uno(app, f"select count(*) from {tabla}") == 0, tabla
