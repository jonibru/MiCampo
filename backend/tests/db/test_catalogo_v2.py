"""Catálogo con código, alias, nombre sin concentración y semillas por bolsa (RN-13, RN-14, RN-30, RF-07, RB-18, RB-26)."""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import codigo_libre, crear_establecimiento, ctx, falla, filas, uno
from psycopg.rows import dict_row


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Catálogo v2")


@pytest.fixture
def cat(admin):
    """Un catálogo chico con nombres únicos por test (el catálogo es global)."""
    sufijo = str(uno(admin, "select gen_random_uuid()"))[:6]
    maiz = uno(admin, "select id from cultivo where codigo = 2")
    ids = {"sufijo": sufijo}
    for clave, nombre, cat_, unidad, extra in [
        ("g66", f"Glifo{sufijo}", "herbicida", "l",
         {"concentracion_pct": 66, "formulacion": "liquido", "alias": ["Power Plus", f"glifo54{sufijo}"],
          "principio_activo": "Glifosato", "precio_referencia_usd": D("5.3")}),
        ("g79", f"Glifo{sufijo}", "herbicida", "kg",
         {"concentracion_pct": 79, "formulacion": "solido", "precio_referencia_usd": D("7.1")}),
        ("ima_l", f"Imaz{sufijo}", "herbicida", "l", {"formulacion": "liquido", "precio_referencia_usd": 8}),
        ("ima_s", f"Imaz{sufijo}", "herbicida", "kg", {"formulacion": "solido", "precio_referencia_usd": 60}),
        ("maiz", f"Maíz {sufijo}", "semilla", "bolsa",
         {"cultivo_id": maiz, "variedad": f"V{sufijo}", "kg_por_bolsa": 22, "semillas_por_bolsa": 80000,
          "precio_referencia_usd": 170}),
    ]:
        cols = ["codigo", "nombre", "categoria", "unidad", *extra]
        vals = [codigo_libre(admin, cat_), nombre, cat_, unidad, *extra.values()]
        ids[clave] = uno(admin, f"insert into catalogo_producto ({', '.join(cols)}) "
                                f"values ({', '.join(['%s'] * len(vals))}) returning id", *vals)
    return ids


def buscar(app, texto, categoria=None, limite=5):
    with app.cursor(row_factory=dict_row) as cur:
        return cur.execute("select * from app.buscar_productos(%s, %s, %s)", (texto, categoria, limite)).fetchall()


# Cultivos --------------------------------------------------------------------------------------

def test_los_cultivos_tienen_codigo_fijo(admin):
    assert filas(admin, "select codigo, nombre from cultivo order by codigo") == [
        (1, "Soja"), (2, "Maíz"), (3, "Trigo"), (4, "Girasol"), (5, "Sorgo"), (6, "Cebada"), (7, "Algodón")]
    assert uno(admin, "select precio_defecto_usd_t from cultivo where codigo = 1") == D("371.10")


# Catálogo ---------------------------------------------------------------------------------------

def test_el_codigo_corresponde_a_la_categoria_y_no_se_repite(admin):
    with admin.transaction():
        falla(admin, psycopg.errors.CheckViolation,
              "insert into catalogo_producto (codigo, nombre, categoria, unidad) values (2999, 'X', 'herbicida', 'l')")
        falla(admin, psycopg.errors.NotNullViolation,
              "insert into catalogo_producto (nombre, categoria, unidad) values ('Sin código', 'herbicida', 'l')")
        c = codigo_libre(admin, "herbicida")
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad) values (%s, 'Uno', 'herbicida', 'l')", (c,))
        falla(admin, psycopg.errors.UniqueViolation,
              "insert into catalogo_producto (codigo, nombre, categoria, unidad) values (%s, 'Otro', 'herbicida', 'l')", c)
        raise psycopg.Rollback()


def test_nombre_concentracion_y_formulacion_no_se_repiten_en_el_catalogo(admin, cat):
    with admin.transaction():
        falla(admin, psycopg.errors.UniqueViolation,
              "insert into catalogo_producto (codigo, nombre, categoria, unidad, concentracion_pct, formulacion) "
              "values (%s, %s, 'herbicida', 'l', 66, 'liquido')", codigo_libre(admin, "herbicida"), f"glifo{cat['sufijo']}")
        raise psycopg.Rollback()


def test_variedad_y_semillas_por_bolsa_son_solo_de_semillas(admin):
    with admin.transaction():
        falla(admin, psycopg.errors.CheckViolation,
              "insert into catalogo_producto (codigo, nombre, categoria, unidad, semillas_por_bolsa) "
              "values (%s, 'Raro', 'herbicida', 'l', 1000)", codigo_libre(admin, "herbicida"))
        raise psycopg.Rollback()


# Copia al establecimiento ----------------------------------------------------------------------

def test_la_copia_del_establecimiento_lleva_alias_concentracion_formulacion_y_semillas(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    g = uno(app, "select app.producto_desde_catalogo(%s)", cat["g66"])
    assert filas(app, "select nombre, alias, principio_activo, concentracion_pct, formulacion, precio_promedio_usd "
                      "from producto where id = %s", g) == [
        (f"Glifo{cat['sufijo']}", ["Power Plus", f"glifo54{cat['sufijo']}"], "Glifosato", D("66"), "liquido", D("5.3"))]
    s = uno(app, "select app.producto_desde_catalogo(%s)", cat["maiz"])
    assert filas(app, "select variedad, kg_por_bolsa, semillas_por_bolsa from producto where id = %s", s) == [
        (f"V{cat['sufijo']}", D("22"), 80000)]


def test_dos_concentraciones_del_mismo_nombre_conviven_en_el_establecimiento(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    uno(app, "select app.producto_desde_catalogo(%s)", cat["g66"])
    uno(app, "select app.producto_desde_catalogo(%s)", cat["g79"])
    assert uno(app, "select count(*) from producto where establecimiento_id = %s and nombre = %s",
               m["est"], f"Glifo{cat['sufijo']}") == 2
    falla(app, psycopg.errors.UniqueViolation,
          "insert into producto (establecimiento_id, nombre, categoria, unidad, concentracion_pct, formulacion) "
          "values (%s, %s, 'herbicida', 'l', 66, 'liquido')", m["est"], f"glifo{cat['sufijo']}")


def test_un_producto_propio_puede_no_tener_concentracion(app, m):
    ctx(app, m["dueno"], m["est"])
    app.execute("insert into producto (establecimiento_id, nombre, categoria, unidad) values (%s, 'Mezcla sin datos', 'otro', 'l')",
                (m["est"],))
    app.execute("update producto set alias = array['la mezcla'] where establecimiento_id = %s and nombre = 'Mezcla sin datos'",
                (m["est"],))
    falla(app, psycopg.errors.InsufficientPrivilege,
          "update producto set concentracion_pct = 10 where establecimiento_id = %s", m["est"])


# Búsqueda (RB-26) -----------------------------------------------------------------------------------

def test_buscar_por_nombre_devuelve_todas_las_variantes_con_su_nombre_visible(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    res = buscar(app, f"glifo{cat['sufijo']}", "herbicida", 5)
    visibles = {r["nombre_visible"] for r in res if r["nombre"] == f"Glifo{cat['sufijo']}"}
    assert visibles == {f"Glifo{cat['sufijo']} 66%", f"Glifo{cat['sufijo']} 79%"}


def test_un_alias_exacto_encuentra_el_producto_primero(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    primero = buscar(app, f"GLIFO54{cat['sufijo']}", None, 3)[0]
    assert primero["catalogo_id"] == cat["g66"] and primero["similitud"] == 1


def test_la_formulacion_se_muestra_solo_para_distinguir(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    res = {r["catalogo_id"]: r["nombre_visible"] for r in buscar(app, f"Imaz{cat['sufijo']}", "herbicida", 5)}
    assert res[cat["ima_l"]] == f"Imaz{cat['sufijo']} líquido"
    assert res[cat["ima_s"]] == f"Imaz{cat['sufijo']} sólido"


def test_la_concentracion_decimal_se_muestra_con_coma(app):
    assert uno(app, "select app.nombre_visible('Paraquat', 27.6)") == "Paraquat 27,6%"
    assert uno(app, "select app.nombre_visible('Glifosato', 66.000)") == "Glifosato 66%"
    assert uno(app, "select app.nombre_visible('Curyom', null)") == "Curyom"


def test_el_encargado_sin_costos_no_ve_precios_en_la_lista(app, admin, m, cat):
    """RB-26: la lista va sin precios si carga un encargado que no tiene los costos habilitados (RB-18)."""
    ctx(app, m["dueno"], m["est"])
    propio = uno(app, "select app.producto_desde_catalogo(%s)", cat["g66"])
    ctx(app, m["encargado"], m["est"])
    res = {(r["producto_id"] or r["catalogo_id"]): r["precio_usd"] for r in buscar(app, f"glifo{cat['sufijo']}", "herbicida", 5)}
    assert res[propio] is None and res[cat["g79"]] is None
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (m["est"],))
    res = {(r["producto_id"] or r["catalogo_id"]): r["precio_usd"] for r in buscar(app, f"glifo{cat['sufijo']}", "herbicida", 5)}
    assert res[propio] == D("5.3") and res[cat["g79"]] == D("7.1")
    ctx(app, m["dueno"], m["est"])
    res = {(r["producto_id"] or r["catalogo_id"]): r["precio_usd"] for r in buscar(app, f"glifo{cat['sufijo']}", "herbicida", 5)}
    assert res[propio] == D("5.3")


# Siembra con semillas por hectárea (RN-13) -------------------------------------------------------

def test_siembra_en_semillas_por_ha_se_descuenta_en_bolsas(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    sem = uno(app, "select app.producto_desde_catalogo(%s)", cat["maiz"])
    maiz = uno(app, "select id from cultivo where codigo = 2")
    s = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) "
                 "values (%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', 40, %s) returning id",
            m["est"], m["lote"], maiz)
    i = uno(app, "insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                 "values (%s, %s, %s, 70000, 'semilla') returning id", m["est"], s, sem)
    assert filas(app, "select cantidad, cantidad_producto, costo_usd from labor_insumo where id = %s", i) == [
        (D("2800000"), D("35"), D("5950"))]   # 70.000 × 40 ha = 2.800.000 semillas = 35 bolsas × US$170


def test_semillas_por_ha_sin_semillas_por_bolsa_se_rechaza_con_un_mensaje_claro(app, m):
    ctx(app, m["dueno"], m["est"])
    soja = uno(app, "select id from cultivo where codigo = 1")
    sem = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad, cultivo_id, kg_por_bolsa, precio_inicial_usd) "
                   "values (%s, 'Soja propia', 'semilla', 'bolsa', %s, 40, 15) returning id", m["est"], soja)
    s = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) "
                 "values (%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', 10, %s) returning id",
            m["est"], m["lote"], soja)
    with pytest.raises(psycopg.errors.CheckViolation, match="no tiene cargadas las semillas por bolsa"):
        with app.transaction():
            app.execute("insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                        "values (%s, %s, %s, 350000, 'semilla')", (m["est"], s, sem))
