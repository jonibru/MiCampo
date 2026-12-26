"""La calculadora de margen en la base (mejoras de diciembre, punto 2): una proyección por ciclo, que escribe solo el dueño y
ve solo quien ve todo (RB-18), aislada entre establecimientos (RNF-16); y el flete y comisión por tonelada, un valor de
referencia más."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

CHECK, PRIVILEGIO = psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege
DATOS = dict(rinde_malo=1500, rinde_normal=2200, rinde_bueno=2800, falta_gastar_usd_ha=120, gastado_al_guardar_usd_ha="84.65",
             gastos_a_mano_usd_ha=None, cosecha_usd_ha=45, campo="propio", alquiler_kg_ha=None, alquiler_pct=None)


def ciclo(admin, e, lote=None, estado="abierto"):
    return uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, "
                      "estado) values (%s, %s, (select id from cultivo where nombre = 'Soja'), 2026, 80, '2026-11-20', %s) "
                      "returning id", e["est"], lote or e["lote"], estado)


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Proyección")
    e["ciclo"] = ciclo(admin, e)
    return e


def sentencia(e, **cambios):
    datos = {"establecimiento_id": e["est"], "ciclo_id": e["ciclo"], **DATOS, **cambios}
    return (f"insert into proyeccion ({', '.join(datos)}) values ({', '.join(['%s'] * len(datos))}) returning id",
            *datos.values())


def poner(conn, e, **cambios):
    return uno(conn, *sentencia(e, **cambios))


def visibilidad(admin, e, valor):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (valor, e["est"]))


def test_el_dueno_la_guarda_y_la_cambia_y_queda_en_la_auditoria(app, est):
    ctx(app, est["dueno"], est["est"])
    p = poner(app, est)
    app.execute("update proyeccion set rinde_normal = 2300 where id = %s", (p,))
    assert filas(app, "select rinde_malo, rinde_normal, creado_por from proyeccion where id = %s", p) == [
        (1500, 2300, est["dueno"])]
    assert filas(app, "select antes->>'rinde_normal', despues->>'rinde_normal' from auditoria "
                      "where tabla = 'proyeccion' and registro_id = %s and accion = 'update'", p) == [("2200.00", "2300.00")]


def test_una_sola_por_ciclo(app, est):
    ctx(app, est["dueno"], est["est"])
    poner(app, est)
    falla(app, psycopg.errors.UniqueViolation, *sentencia(est))


@pytest.mark.parametrize("cambios", [
    {"rinde_malo": 2300}, {"rinde_bueno": 2100}, {"rinde_malo": -1}, {"cosecha_usd_ha": -1},
    {"campo": "prestado"}, {"campo": "alquilado_kg"}, {"campo": "alquilado_pct"}, {"alquiler_kg_ha": 400},
    {"campo": "alquilado_kg", "alquiler_kg_ha": 400, "alquiler_pct": 20}, {"campo": "alquilado_pct", "alquiler_pct": 101},
    {"campo": "alquilado_kg", "alquiler_kg_ha": 0},
    {"gastos_a_mano_usd_ha": 200}, {"falta_gastar_usd_ha": None}, {"gastado_al_guardar_usd_ha": None},
    {"rinde_normal": "NaN", "rinde_bueno": "NaN"}, {"cosecha_usd_ha": "Infinity"},
    {"precio_usd_t": 300}, {"flete_comision_usd_t": 55}, {"precio_usd_t": 0, "flete_comision_usd_t": 0},
    {"precio_usd_t": 300, "flete_comision_usd_t": -1}])
def test_lo_que_no_tiene_sentido_no_entra(app, est, cambios):
    ctx(app, est["dueno"], est["est"])
    falla(app, (CHECK, psycopg.errors.NumericValueOutOfRange), *sentencia(est, **cambios))


@pytest.mark.parametrize("cambios", [
    {"campo": "alquilado_kg", "alquiler_kg_ha": 400}, {"campo": "alquilado_pct", "alquiler_pct": 100},
    {"gastos_a_mano_usd_ha": 200, "falta_gastar_usd_ha": None, "gastado_al_guardar_usd_ha": None},
    {"rinde_malo": 0, "rinde_normal": 0, "rinde_bueno": 0}])
def test_lo_que_si_vale(app, est, cambios):
    ctx(app, est["dueno"], est["est"])
    poner(app, est, **cambios)


def test_no_se_borra_ni_se_cambia_de_ciclo_ni_quien_la_hizo(app, est):
    ctx(app, est["dueno"], est["est"])
    p = poner(app, est)
    falla(app, PRIVILEGIO, "delete from proyeccion where id = %s", p)
    falla(app, PRIVILEGIO, "update proyeccion set ciclo_id = ciclo_id where id = %s", p)
    falla(app, PRIVILEGIO, "update proyeccion set creado_por = creado_por where id = %s", p)


@pytest.mark.parametrize("ve, cuantas", [("sin_costos", 0), ("costos", 0), ("todo", 1)])
def test_el_encargado_la_ve_solo_si_ve_todo_y_nunca_la_cambia(app, admin, est, ve, cuantas):
    visibilidad(admin, est, ve)
    ctx(app, est["dueno"], est["est"])
    p = poner(app, est)
    ctx(app, est["encargado"], est["est"])
    assert uno(app, "select count(*) from proyeccion") == cuantas
    assert app.execute("update proyeccion set cosecha_usd_ha = 1 where id = %s", (p,)).rowcount == 0
    otro = {**est, "lote": uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) "
                                      "values (%s, %s, 'Otro', 10) returning id", est["est"], est["campo"])}
    falla(app, PRIVILEGIO, *sentencia({**otro, "ciclo": ciclo(admin, otro)}))


def test_no_cruza_de_un_establecimiento_a_otro(app, admin, est):
    vecino = crear_establecimiento(admin, "Proyección vecino")
    vecino["ciclo"] = ciclo(admin, vecino)
    ctx(app, vecino["dueno"], vecino["est"])
    p = poner(app, vecino)
    ctx(app, est["dueno"], est["est"])
    assert uno(app, "select count(*) from proyeccion") == 0
    assert app.execute("update proyeccion set cosecha_usd_ha = 1 where id = %s", (p,)).rowcount == 0
    falla(app, PRIVILEGIO, *sentencia({**vecino}))                                      # en el otro establecimiento
    falla(app, psycopg.errors.ForeignKeyViolation, *sentencia({**est, "ciclo": vecino["ciclo"]}))    # con su ciclo


# Flete y comisión por tonelada ---------------------------------------------------------------------------------------

def valor(e, concepto, soja=True, campana=2026, valor=55):
    return ("insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor) values (%s, %s, "
            "(select id from cultivo where nombre = 'Soja' and %s), %s, %s) returning id", e["est"], concepto, soja, campana,
            valor)


def test_el_flete_y_comision_es_un_valor_de_referencia_del_grano(app, est):
    ctx(app, est["dueno"], est["est"])
    v = uno(app, *valor(est, "flete_comision"))
    assert uno(app, "select v.valor from app.valor_referencia_vigente('flete_comision', '2026-12-31', null, "
                    "(select id from cultivo where nombre = 'Soja'), 2026) v where v.id = %s", v) == 55
    falla(app, CHECK, *valor(est, "flete_comision", soja=False))
    falla(app, CHECK, *valor(est, "flete_comision", campana=None))
    falla(app, CHECK, *valor(est, "flete_comision", valor=-1))


def test_los_demas_valores_siguen_igual(app, est):
    ctx(app, est["dueno"], est["est"])
    for concepto in ("precio_grano", "flete", "embolsado"):
        uno(app, *valor(est, concepto))
        falla(app, CHECK, *valor(est, concepto, campana=None))
    falla(app, CHECK, *valor(est, "otro"))
    falla(app, CHECK, *valor(est, "servicio_labor"))


def test_el_encargado_no_carga_el_flete_y_comision(app, admin, est):
    visibilidad(admin, est, "todo")
    ctx(app, est["encargado"], est["est"])
    falla(app, PRIVILEGIO, *valor(est, "flete_comision"))
