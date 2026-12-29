"""Campo propio o alquilado y referencias por cultivo (26/12/2026): se agregan filas y rige la última (RN-29), las carga el dueño y
las ve quien ve todo (RB-18), aisladas entre establecimientos (RNF-16)."""
import psycopg
import pytest
from base_prueba import MIGRACIONES
from helpers import crear_establecimiento, ctx, falla, filas, uno

CHECK, PRIVILEGIO = psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege
TABLAS = ("alquiler_campo", "referencia_cultivo")


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Alquiler")
    e["soja"] = uno(admin, "select id from cultivo where nombre = 'Soja'")
    return e


def sentencia(tabla, e, **cambios):
    datos = {"establecimiento_id": e["est"]} | (
        {"campo_id": e["campo"], "campana_anio": 2026, "modo": "alquilado_kg", "kg_ha": 400, "cultivo_id": e["soja"], "pct": None}
        if tabla == "alquiler_campo" else
        {"cultivo_id": e["soja"], "rinde_malo": 1500, "rinde_normal": 2200, "rinde_bueno": 3000, "cosecha_usd_ha": 45,
         "gasto_total_usd_ha": 320}) | cambios
    return f"insert into {tabla} ({', '.join(datos)}) values ({', '.join(['%s'] * len(datos))}) returning id", *datos.values()


def test_los_valores_predeterminados(admin):
    assert filas(admin, "select distinct cosecha_usd_ha, flete_comision_usd_t from cultivo") == [(60, 56)]
    assert filas(admin, "select nombre, rinde_malo, rinde_normal, rinde_bueno from cultivo order by codigo") == [
        ("Soja", 1500, 2200, 3000), ("Maíz", 3500, 4500, 6000), ("Trigo", 800, 1200, 2000), ("Girasol", 1300, 1900, 2500),
        ("Sorgo", 1200, 1700, 2300), ("Cebada", None, None, None), ("Algodón", None, None, None),
        ("Vicia", None, None, None), ("Trébol", None, None, None)]


@pytest.mark.parametrize("tabla", TABLAS)
def test_el_dueno_carga_no_se_pisa_ni_se_borra_y_queda_en_la_auditoria(app, est, tabla):
    ctx(app, est["dueno"], est["est"])
    primera, segunda = uno(app, *sentencia(tabla, est)), uno(app, *sentencia(tabla, est))
    assert filas(app, f"select id, creado_por from {tabla} order by orden") == [(primera, est["dueno"]), (segunda, est["dueno"])]
    falla(app, PRIVILEGIO, f"update {tabla} set creado_en = now() where id = %s", primera)
    falla(app, PRIVILEGIO, f"delete from {tabla} where id = %s", primera)
    assert uno(app, "select count(*) from auditoria where tabla = %s and registro_id = %s", tabla, primera) == 1


@pytest.mark.parametrize("tabla, cambios", [
    ("alquiler_campo", {"modo": "propio"}), ("alquiler_campo", {"kg_ha": None}), ("alquiler_campo", {"cultivo_id": None}),
    ("alquiler_campo", {"pct": 20}), ("alquiler_campo", {"kg_ha": 0}), ("alquiler_campo", {"modo": "prestado"}),
    ("alquiler_campo", {"modo": "alquilado_pct", "kg_ha": None, "cultivo_id": None, "pct": 101}),
    ("alquiler_campo", {"campana_anio": 26}), ("alquiler_campo", {"kg_ha": "NaN"}),
    ("referencia_cultivo", {"rinde_malo": 2300}), ("referencia_cultivo", {"rinde_bueno": 2100}),
    ("referencia_cultivo", {"rinde_malo": -1}), ("referencia_cultivo", {"rinde_bueno": None}),
    ("referencia_cultivo", {"cosecha_usd_ha": -1}), ("referencia_cultivo", {"gasto_total_usd_ha": "NaN"})])
def test_lo_que_no_tiene_sentido_no_entra(app, est, tabla, cambios):
    ctx(app, est["dueno"], est["est"])
    falla(app, CHECK, *sentencia(tabla, est, **cambios))


@pytest.mark.parametrize("tabla, cambios", [
    ("alquiler_campo", {"modo": "propio", "kg_ha": None, "cultivo_id": None}),
    ("alquiler_campo", {"modo": "alquilado_pct", "kg_ha": None, "cultivo_id": None, "pct": 100}),
    ("referencia_cultivo", {"rinde_malo": None, "rinde_normal": None, "rinde_bueno": None, "cosecha_usd_ha": 0}),
    ("referencia_cultivo", {"cosecha_usd_ha": None, "gasto_total_usd_ha": None})])
def test_lo_que_si_vale(app, est, tabla, cambios):
    ctx(app, est["dueno"], est["est"])
    uno(app, *sentencia(tabla, est, **cambios))


@pytest.mark.parametrize("tabla", TABLAS)
@pytest.mark.parametrize("ve, cuantas", [("sin_costos", 0), ("costos", 0), ("todo", 1)])
def test_el_encargado_las_ve_solo_si_ve_todo_y_nunca_las_carga(app, admin, est, tabla, ve, cuantas):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (ve, est["est"]))
    ctx(app, est["dueno"], est["est"])
    uno(app, *sentencia(tabla, est))
    ctx(app, est["encargado"], est["est"])
    assert uno(app, f"select count(*) from {tabla}") == cuantas
    falla(app, PRIVILEGIO, *sentencia(tabla, est))


@pytest.mark.parametrize("tabla", TABLAS)
def test_no_cruza_de_un_establecimiento_a_otro(app, admin, est, tabla):
    vecino = {**crear_establecimiento(admin, "Alquiler vecino"), "soja": est["soja"]}
    ctx(app, vecino["dueno"], vecino["est"])
    uno(app, *sentencia(tabla, vecino))
    ctx(app, est["dueno"], est["est"])
    assert uno(app, f"select count(*) from {tabla}") == 0
    falla(app, PRIVILEGIO, *sentencia(tabla, vecino))
    if tabla == "alquiler_campo":
        falla(app, psycopg.errors.ForeignKeyViolation, *sentencia(tabla, {**est, "campo": vecino["campo"]}))


# Lo que ya estaba en cada lote pasa a su campo -------------------------------------------------------------------------

def test_el_alquiler_de_los_lotes_pasa_al_campo_si_coinciden(admin, est):
    maiz = uno(admin, "select id from cultivo where nombre = 'Maíz'")

    def campo(nombre, *lotes):
        c = uno(admin, "insert into campo (establecimiento_id, nombre) values (%s, %s) returning id", est["est"], nombre)
        for n, (cultivo, modo, kg, pct) in enumerate(lotes):
            lote = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, %s, 10) "
                              "returning id", est["est"], c, f"L{n}")
            ciclo = uno(admin, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, "
                               "fecha_inicio, estado) values (%s, %s, %s, 2026, 10, '2026-11-20', 'abierto') returning id",
                        est["est"], lote, cultivo)
            admin.execute("insert into proyeccion (establecimiento_id, ciclo_id, rinde_malo, rinde_normal, rinde_bueno, "
                          "gastos_a_mano_usd_ha, cosecha_usd_ha, campo, alquiler_kg_ha, alquiler_pct, creado_por) "
                          "values (%s, %s, 1, 2, 3, 100, 45, %s, %s, %s, %s)", (est["est"], ciclo, modo, kg, pct, est["dueno"]))
        return c

    soja = est["soja"]
    iguales = campo("Iguales", (soja, "alquilado_kg", 400, None), (soja, "alquilado_kg", 400, None))
    pct = campo("Porcentaje", (soja, "alquilado_pct", None, 20), (maiz, "alquilado_pct", None, 20))
    propio = campo("Propio", (soja, "propio", None, None))
    campo("Distintos", (soja, "propio", None, None), (soja, "alquilado_kg", 400, None))
    campo("Distinto grano", (soja, "alquilado_kg", 400, None), (maiz, "alquilado_kg", 400, None))
    texto = next(m for m in MIGRACIONES if m.name.endswith("alquiler_y_referencias.sql")).read_text(encoding="utf-8")
    admin.execute(texto[texto.rindex("insert into public.alquiler_campo"):])
    assert sorted(filas(admin, "select campo_id::text, campana_anio, modo, kg_ha, cultivo_id, pct, creado_por from alquiler_campo "
                               "where establecimiento_id = %s", est["est"])) == sorted([
        (str(iguales), 2026, "alquilado_kg", 400, soja, None, est["dueno"]),
        (str(pct), 2026, "alquilado_pct", None, None, 20, est["dueno"]),
        (str(propio), 2026, "propio", None, None, None, est["dueno"])])
