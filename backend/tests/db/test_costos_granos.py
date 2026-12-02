"""Costos del establecimiento y cosecha y granos: tablas, reglas de integridad y protección.

RF-20, RN-15 (empleados y costos generales), RF-30, RN-05, RN-20 (cosecha), RF-14, RF-16, RF-41, RN-27,
RN-32, RN-33 (movimientos de granos), RN-07, RN-09 (nada se borra), RNF-16 (aislamiento).
Las operaciones del piloto 2 (costos de embolsar y flete, stock, ventas, rinde) no están acá: solo las tablas.
"""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

NUEVAS = ["empleado", "costo_general", "acopio", "cosecha", "movimiento_grano"]
CARGAS = ["costo_general", "cosecha", "movimiento_grano"]


@pytest.fixture(scope="module")
def g(admin):
    """Dos establecimientos, cada uno con un ciclo de soja abierto, uno sin cultivo, uno cerrado,
    un acopio y un empleado."""
    soja = uno(admin, "select id from cultivo where nombre = 'Soja'")
    maiz = uno(admin, "select id from cultivo where nombre = 'Maíz'")
    datos = {}
    for clave in ("A", "B"):
        e = crear_establecimiento(admin, f"Granos {clave}")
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
        e["empleado"] = uno(admin, "insert into empleado (establecimiento_id, nombre, sueldo_mensual_usd) "
                                   "values (%s, 'Juan', 900) returning id", e["est"])
        datos[clave] = e
    return datos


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
    valores = {"establecimiento_id": e["est"], "mes": "2026-11-01", "tipo": "otro", "monto_usd": 150, **extra}
    return insertar(app, "costo_general", **valores)


def nueva_fila(app, e, tabla):
    """Una fila válida de cada tabla nueva, cargada por quien tenga el contexto."""
    if tabla == "empleado":
        return insertar(app, "empleado", establecimiento_id=e["est"], nombre="Pedro", sueldo_mensual_usd=800)
    if tabla == "acopio":
        return insertar(app, "acopio", establecimiento_id=e["est"], nombre="Acopio Sur")
    if tabla == "costo_general":
        return costo(app, e)
    if tabla == "cosecha":
        return cosecha(app, e)
    return movimiento(app, e, "ajuste")


def anular(app, tabla, id_, usuario):
    app.execute(f"update {tabla} set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'me equivoqué' "
                "where id = %s", (usuario, id_))


def rechaza(app, texto, sql, *params, error=psycopg.errors.CheckViolation):
    with pytest.raises(error, match=texto):
        with app.transaction():
            app.execute(sql, params)


def rechaza_fila(app, error, funcion, *args, **kwargs):
    with pytest.raises(error):
        with app.transaction():
            funcion(*args, **kwargs)


# Protección ----------------------------------------------------------------------------------------

def test_las_tablas_nuevas_estan_protegidas(admin):
    for tabla in NUEVAS:
        habilitado, forzado = filas(admin, "select relrowsecurity, relforcerowsecurity from pg_class "
                                           "where oid = ('public.' || %s)::regclass", tabla)[0]
        assert habilitado and forzado, tabla
        assert uno(admin, "select count(*) from pg_trigger t join pg_proc p on p.oid = t.tgfoid "
                          "where t.tgrelid = ('public.' || %s)::regclass and p.proname = 'auditar'", tabla) == 1, tabla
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
        creado_por, origen, msg = filas(app, f"select creado_por, origen, mensaje_id::text from {tabla} where id = %s", id_)[0]
        assert (creado_por, origen, msg) == (a["encargado"], "bot", mensaje), tabla


def test_no_se_puede_falsificar_quien_cargo(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, costo, app, a, creado_por=a["dueno"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, creado_por=a["dueno"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "ajuste", creado_por=a["dueno"])


# Aislamiento (RNF-16) --------------------------------------------------------------------------------

@pytest.mark.parametrize("tabla", NUEVAS)
def test_un_establecimiento_no_ve_ni_toca_lo_de_otro(app, g, tabla):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    id_a = nueva_fila(app, a, tabla)
    assert uno(app, f"select count(*) from {tabla} where id = %s", id_a) == 1
    ctx(app, b["dueno"], b["est"])
    assert uno(app, f"select count(*) from {tabla} where establecimiento_id = %s", a["est"]) == 0
    columna = {"empleado": "activo = false", "acopio": "nombre = 'hack'"}.get(
        tabla, "anulada_en = now(), anulada_por = '%s'" % b["dueno"])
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


# Nada se borra (RN-07, RN-09) ---------------------------------------------------------------------

def test_las_cargas_y_los_empleados_no_se_borran(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for tabla in CARGAS + ["empleado"]:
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
    costo(app, a, tipo="sueldo", empleado_id=a["empleado"], monto_usd=900)
    app.execute("update empleado set activo = false, sueldo_mensual_usd = 950 where id = %s", (a["empleado"],))
    assert filas(app, "select activo, sueldo_mensual_usd from empleado where id = %s", a["empleado"])[0] == (False, 950)
    # El costo del mes ya cargado no cambia (RN-10).
    assert uno(app, "select monto_usd from costo_general where empleado_id = %s", a["empleado"]) == 900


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
    falla(app, psycopg.errors.InsufficientPrivilege, "update costo_general set monto_usd = 1 where id = %s", costo(app, a))
    falla(app, psycopg.errors.InsufficientPrivilege, "update cosecha set kg = 1 where id = %s", cosecha(app, a))
    falla(app, psycopg.errors.InsufficientPrivilege, "update movimiento_grano set kg = 1 where id = %s",
          movimiento(app, a, "ajuste"))


def test_el_backend_no_escribe_lo_que_calcula_el_sistema(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    ref = uno(app, "insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor) "
                   "values (%s, 'embolsado', %s, 2026, 5) returning id", a["est"], a["soja"])
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, costo_embolsado_usd=150)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, cosecha, app, a, valor_referencia_id=ref)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "envio", flete_usd=500)
    rechaza_fila(app, psycopg.errors.InsufficientPrivilege, movimiento, app, a, "envio", valor_referencia_id=ref)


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
    costo(app, a, tipo="sueldo", empleado_id=a["empleado"], monto_usd=900)
    costo(app, a, tipo="viatico", empleado_id=a["empleado"], monto_usd=50)
    costo(app, a, tipo="viatico", monto_usd=80)
    costo(app, a, tipo="mantenimiento", monto_usd=300, descripcion="Service del tractor")
    costo(app, a, tipo="otro", monto_usd=20.5)
    assert uno(app, "select sum(monto_usd) from costo_general where establecimiento_id = %s", a["est"]) == 1350.5


def test_costos_generales_invalidos(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    for extra in ({"tipo": "flete"},                                   # los fletes van en movimiento_grano
                  {"tipo": "sueldo"},                                  # un sueldo lleva empleado
                  {"tipo": "mantenimiento", "empleado_id": a["empleado"]},
                  {"mes": "2026-11-15"},                               # el mes es su primer día
                  {"monto_usd": 0},
                  {"monto_usd": -10}):
        rechaza_fila(app, psycopg.errors.CheckViolation, costo, app, a, **extra)


def test_empleados_invalidos(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.CheckViolation, insertar, app, "empleado",
                 establecimiento_id=a["est"], nombre="  ", sueldo_mensual_usd=100)
    rechaza_fila(app, psycopg.errors.CheckViolation, insertar, app, "empleado",
                 establecimiento_id=a["est"], nombre="Ana", sueldo_mensual_usd=-1)
    rechaza_fila(app, psycopg.errors.UniqueViolation, insertar, app, "empleado",
                 establecimiento_id=a["est"], nombre=" juan ", sueldo_mensual_usd=100)


def test_el_mismo_nombre_se_repite_entre_establecimientos(app, g):
    b = g["B"]
    ctx(app, b["dueno"], b["est"])
    insertar(app, "acopio", establecimiento_id=b["est"], nombre="Acopio Sur")
    insertar(app, "empleado", establecimiento_id=b["est"], nombre="Pedro")


# Acopios ---------------------------------------------------------------------------------------------

def test_acopios_con_nombre_unico_en_el_establecimiento(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza_fila(app, psycopg.errors.UniqueViolation, insertar, app, "acopio", establecimiento_id=a["est"], nombre="acopio norte")
    rechaza_fila(app, psycopg.errors.CheckViolation, insertar, app, "acopio", establecimiento_id=a["est"], nombre=" ")
    app.execute("update acopio set nombre = 'Acopio Norte SA' where id = %s", (a["acopio"],))


def test_el_encargado_puede_agregar_un_acopio(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    assert nueva_fila(app, a, "acopio") is not None


# Cosecha (RF-30, RN-05, RN-20) -----------------------------------------------------------------------

def test_hu14_la_cosecha_toma_el_cultivo_de_su_ciclo(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    c = cosecha(app, a, humedad_pct=15.2)
    assert filas(app, "select cultivo_id, kg, humedad_pct, destino, acopio_id from cosecha where id = %s", c)[0] == (
        a["soja"], 30000, D("15.2"), "bolson", None)
    al_acopio = cosecha(app, a, destino="acopio", acopio_id=a["acopio"], cultivo_id=a["soja"])
    assert uno(app, "select acopio_id from cosecha where id = %s", al_acopio) == a["acopio"]


def test_la_cosecha_es_del_cultivo_del_ciclo(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="el ciclo es de Soja"):
        with app.transaction():
            cosecha(app, a, cultivo_id=a["maiz"])
    with pytest.raises(psycopg.errors.CheckViolation, match="no tiene cultivo"):
        with app.transaction():
            cosecha(app, a, ciclo_id=a["ciclo_sin_cultivo"])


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
                  {"precio_embolsado_t_usd": -1}):
        rechaza_fila(app, psycopg.errors.CheckViolation, cosecha, app, a, **extra)
    cosecha(app, a, precio_embolsado_t_usd=6)  # el valor dicho al embolsar (RN-29)


# Movimientos de granos (RF-14, RF-16, RF-41, RN-27, RN-32, RN-33) -------------------------------------

def test_hu06_envio_del_bolson_a_un_acopio_con_camiones(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    m = movimiento(app, a, "envio", camiones=3, flete_camion_usd=120, patente="AB123CD", carta_porte="CP-0001",
                   kg_brutos=45000, tara_kg=15000, kg=30000)
    assert filas(app, "select desde, hacia, acopio_id, camiones from movimiento_grano where id = %s", m)[0] == (
        "bolson", "acopio", a["acopio"], 3)


def test_rn08_una_carta_de_porte_repetida_no_se_rechaza(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    movimiento(app, a, "envio", carta_porte="CP-0002")
    movimiento(app, a, "envio", carta_porte="CP-0002")


def test_hu18_ventas_desde_un_acopio_o_desde_el_bolson(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    movimiento(app, a, "venta", humedad_pct=14)
    movimiento(app, a, "venta", desde="bolson", acopio_id=None, camiones=2, flete_camion_usd=100)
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
    ("envio", {"camiones": None}),
    ("envio", {"camiones": 0}),
    ("envio", {"motivo": "x"}),                                             # el motivo es de los ajustes
    ("envio", {"kg_brutos": 10000, "tara_kg": 10000}),                       # la tara es menor que el bruto
    ("venta", {"precio_bruto_t_usd": None}),                                # la venta lleva precio
    ("venta", {"precio_bruto_t_usd": 0}),
    ("venta", {"hacia": "acopio"}),
    ("venta", {"desde": None}),
    ("venta", {"camiones": 1}),                                             # desde un acopio no hay camiones
    ("venta", {"desde": "bolson", "acopio_id": None}),                      # desde el bolsón sí: falta camiones
    ("venta", {"humedad_pct": 100}),
    ("ajuste", {"humedad_pct": 14}),                                        # la humedad es de las ventas
    ("ajuste", {"patente": "AB123CD"}),                                     # datos del camión sin camiones
    ("ajuste", {"carta_porte": "CP-1"}),
])
def test_movimientos_invalidos(app, g, tipo, extra):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    extra = {k: (a["acopio"] if v == "__acopio__" else v) for k, v in extra.items()}
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.InvalidTextRepresentation)):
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
