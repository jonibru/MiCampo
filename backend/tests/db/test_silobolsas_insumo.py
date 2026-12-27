"""Migración 20261226240000_silobolsas_insumo.sql (pedido del 26/12/2026; RF-03, RN-03, RN-14, RN-36).

- Sobre una base con las migraciones anteriores y datos cargados, no cambia ningún producto, catálogo, movimiento ni
  costo.
- Silobolsas por unidad; «otro» en litros, kilos o unidades; el resto como antes. En el catálogo, código 9xxx.
- Lo que se cuenta por unidad no es insumo de una labor.
"""
import psycopg
import pytest
from base_prueba import MIGRACIONES, base_descartable, conninfo
from helpers import crear_establecimiento, ctx, falla, uno

MIGRACION = "20261226240000_silobolsas_insumo.sql"


@pytest.fixture(scope="module")
def base_vieja(puerto_postgres):
    anteriores = [archivo for archivo in MIGRACIONES if archivo.name < MIGRACION]
    with base_descartable(puerto_postgres, anteriores) as base:
        yield base


def _producto(conn, est, nombre, categoria, unidad, **extra):
    cols = ["establecimiento_id", "nombre", "categoria", "unidad", *extra]
    vals = [est, nombre, categoria, unidad, *extra.values()]
    return uno(conn, f"insert into producto ({', '.join(cols)}) values ({', '.join(['%s'] * len(vals))}) returning id",
               *vals)


def _labor(conn, m, producto, unidad="l"):
    labor = uno(conn, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha) values (%s, %s, "
                      "(select id from tipo_labor where codigo = 'pulverizacion_dron'), '2026-12-01', 20) returning id",
                m["est"], m["lote"])
    conn.execute("insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                 "values (%s, %s, %s, 1, %s)", (m["est"], labor, producto, unidad))
    return labor


def _foto(conn):
    """Los datos que la migración no puede tocar."""
    return [conn.execute(sql).fetchall() for sql in (
        "select * from producto order by id", "select * from catalogo_producto order by id",
        "select * from movimiento_stock order by id", "select * from labor order by id",
        "select * from labor_insumo order by id")]


def test_no_cambia_los_datos_que_habia(base_vieja):
    with psycopg.connect(conninfo(base_vieja)) as admin:
        a = crear_establecimiento(admin, "Con datos")
        ctx(admin, a["dueno"], a["est"])
        glifo = _producto(admin, a["est"], "Glifosato", "herbicida", "l", precio_inicial_usd=4)
        _producto(admin, a["est"], "Filtro de aceite", "repuesto", "unidad", tipo_repuesto="filtro",
                  modelo="John Deere 5075", precio_inicial_usd=12)
        _producto(admin, a["est"], "Alambre", "otro", "kg")
        _producto(admin, a["est"], "Aceite mineral", "otro", "l")
        _labor(admin, a, glifo)
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, modelo, tipo_repuesto) values "
                      "(1001, 'Glifosato', 'herbicida', 'l', null, null), (7001, 'Filtro', 'repuesto', 'unidad', 'JD', "
                      "'filtro'), (8001, 'Alambre', 'otro', 'kg', null, null)")
        admin.commit()
        antes = _foto(admin)
        catalogo = len(antes[1])
        assert len(antes[0]) == 4 and catalogo == 3

    with psycopg.connect(conninfo(base_vieja), autocommit=True) as admin:
        admin.execute((MIGRACIONES[0].parent / MIGRACION).read_text(encoding="utf-8"))
        assert _foto(admin) == antes


@pytest.fixture
def dos(admin, app):
    """Dos establecimientos; la conexión de la app queda con el contexto del primero."""
    a = crear_establecimiento(admin, "Silobolsas A")
    b = crear_establecimiento(admin, "Silobolsas B")
    ctx(app, a["dueno"], a["est"])
    return a, b


@pytest.mark.parametrize("categoria,unidad,extra", [
    ("silobolsa", "unidad", {}), ("otro", "unidad", {}), ("otro", "kg", {}), ("otro", "l", {}),
    ("repuesto", "unidad", {"tipo_repuesto": "filtro", "modelo": "JD"}), ("herbicida", "l", {}),
])
def test_unidades_que_se_aceptan(app, dos, categoria, unidad, extra):
    a, _ = dos
    assert _producto(app, a["est"], f"{categoria} {unidad}", categoria, unidad, **extra)


@pytest.mark.parametrize("categoria,unidad,extra", [
    ("silobolsa", "kg", {}), ("silobolsa", "l", {}), ("herbicida", "unidad", {}), ("fertilizante", "unidad", {}),
    ("otro", "bolsa", {}), ("repuesto", "l", {"tipo_repuesto": "filtro", "modelo": "JD"}),
])
def test_unidades_que_no(app, dos, categoria, unidad, extra):
    a, _ = dos
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        _producto(app, a["est"], "Cosa", categoria, unidad, **extra)


@pytest.mark.parametrize("categoria,unidad,nombre", [("silobolsa", "unidad", "Silobolsa 9x75"),
                                                     ("otro", "unidad", "Paragolpes Hilux")])
def test_lo_que_va_por_unidad_no_entra_en_una_labor(app, dos, categoria, unidad, nombre):
    a, _ = dos
    producto = _producto(app, a["est"], nombre, categoria, unidad)
    with pytest.raises(psycopg.errors.CheckViolation, match=f"{nombre} se cuenta por unidad"), app.transaction():
        _labor(app, a, producto, "unidad")


def test_el_otro_en_kilos_sigue_siendo_insumo(app, dos):
    a, _ = dos
    arena = _producto(app, a["est"], "Arena", "otro", "kg")
    labor = _labor(app, a, arena, "kg")
    assert uno(app, "select cantidad_producto from labor_insumo where labor_id = %s", labor) == 20


def test_una_silobolsa_no_cruza_de_establecimiento(app, admin, dos):
    """RNF-16: B no la ve, no le puede cargar stock ni usarla."""
    a, b = dos
    producto = _producto(app, a["est"], "Silobolsa 9x75", "silobolsa", "unidad")
    ctx(app, b["dueno"], b["est"])
    assert uno(app, "select count(*) from producto where id = %s", producto) == 0
    falla(app, psycopg.Error,
          "insert into producto (establecimiento_id, nombre, categoria, unidad) values (%s, 'X', 'silobolsa', 'unidad')",
          a["est"])
    with pytest.raises(psycopg.Error), app.transaction():
        _labor(app, b, producto, "unidad")


def test_en_el_catalogo_las_silobolsas_van_con_el_9(admin):
    insertar = ("insert into catalogo_producto (codigo, nombre, categoria, unidad) values (%s, %s, %s, %s)")
    admin.autocommit = False
    try:
        admin.execute(insertar, (9001, "Silobolsa de prueba", "silobolsa", "unidad"))
        admin.execute(insertar, (8998, "Poste de prueba", "otro", "unidad"))
        for codigo, categoria, unidad in ((9002, "otro", "l"), (8999, "silobolsa", "unidad"),
                                          (9003, "silobolsa", "kg"), (1998, "herbicida", "unidad")):
            falla(admin, psycopg.errors.CheckViolation, insertar, codigo, f"Mal {codigo}", categoria, unidad)
    finally:
        admin.rollback()
        admin.autocommit = True
