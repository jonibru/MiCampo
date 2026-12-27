"""Migración 20261226240000_silobolsas_insumo.sql (pedido del 26/12/2026; RF-03, RN-03, RN-14, RN-36).

- Sobre una base con las migraciones anteriores y datos cargados, no cambia ningún producto, catálogo, movimiento ni
  costo.
- Silobolsas por unidad; «otro» en litros, kilos, unidades o metros; el resto como antes. En el catálogo, código 9xxx.
- Lo que se cuenta por unidad o por metro no es insumo de una labor.
- Como uso se cargan las silobolsas, los repuestos y los otros; se anula y queda marcado si el stock es negativo.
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
    ("silobolsa", "unidad", {}), ("otro", "unidad", {}), ("otro", "kg", {}), ("otro", "l", {}), ("otro", "m", {}),
    ("repuesto", "unidad", {"tipo_repuesto": "filtro", "modelo": "JD"}), ("herbicida", "l", {}),
])
def test_unidades_que_se_aceptan(app, dos, categoria, unidad, extra):
    a, _ = dos
    assert _producto(app, a["est"], f"{categoria} {unidad}", categoria, unidad, **extra)


@pytest.mark.parametrize("categoria,unidad,extra", [
    ("silobolsa", "kg", {}), ("silobolsa", "l", {}), ("herbicida", "unidad", {}), ("fertilizante", "unidad", {}),
    ("otro", "bolsa", {}), ("repuesto", "l", {"tipo_repuesto": "filtro", "modelo": "JD"}),
    ("silobolsa", "m", {}), ("herbicida", "m", {}),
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


def test_lo_que_va_por_metro_no_entra_en_una_labor(app, dos):
    a, _ = dos
    cano = _producto(app, a["est"], "Caño", "otro", "m")
    with pytest.raises(psycopg.errors.CheckViolation, match="Caño se cuenta por metro"), app.transaction():
        _labor(app, a, cano, "m")


_MOVER = ("insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo) "
          "values (%s, %s, '2026-12-01', %s, %s) returning id")


@pytest.mark.parametrize("categoria,unidad,extra,tipo", [
    ("silobolsa", "unidad", {}, "uso"), ("otro", "m", {}, "uso"),
    ("repuesto", "unidad", {"tipo_repuesto": "filtro", "modelo": "JD"}, "uso_repuesto"),
])
def test_el_uso_descuenta_marca_el_negativo_y_se_anula(app, dos, categoria, unidad, extra, tipo):
    a, _ = dos
    p = _producto(app, a["est"], "Cosa", categoria, unidad, **extra)
    movimiento = uno(app, _MOVER, a["est"], p, -2, tipo)
    assert app.execute("select stock_resultante, revisar, creado_por from movimiento_stock where id = %s",
                       (movimiento,)).fetchone() == (-2, True, a["dueno"])
    app.execute("update movimiento_stock set anulada_en = now(), anulada_por = app.usuario_id() where id = %s",
                (movimiento,))
    assert uno(app, "select stock from stock_producto where producto_id = %s", p) == 0


@pytest.mark.parametrize("categoria,unidad,extra,tipo,cantidad", [
    ("herbicida", "l", {}, "uso", -1), ("herbicida", "l", {}, "uso_repuesto", -1),
    ("repuesto", "unidad", {"tipo_repuesto": "filtro", "modelo": "JD"}, "uso", -1),
    ("silobolsa", "unidad", {}, "uso_repuesto", -1), ("silobolsa", "unidad", {}, "uso", 1),
])
def test_usos_que_la_base_no_acepta(app, dos, categoria, unidad, extra, tipo, cantidad):
    a, _ = dos
    p = _producto(app, a["est"], "Cosa", categoria, unidad, **extra)
    falla(app, psycopg.errors.CheckViolation, _MOVER, a["est"], p, cantidad, tipo)


def test_un_uso_no_cruza_de_establecimiento(app, dos):
    """RNF-16: B no puede descontar ni anular lo de A."""
    a, b = dos
    p = _producto(app, a["est"], "Silobolsa 9x75", "silobolsa", "unidad")
    movimiento = uno(app, _MOVER, a["est"], p, -1, "uso")
    ctx(app, b["dueno"], b["est"])
    falla(app, psycopg.Error, _MOVER, a["est"], p, -1, "uso")
    falla(app, psycopg.Error, _MOVER, b["est"], p, -1, "uso")
    assert app.execute("update movimiento_stock set anulada_en = now(), anulada_por = app.usuario_id() "
                       "where id = %s returning id", (movimiento,)).fetchall() == []
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select stock from stock_producto where producto_id = %s", p) == -1


def test_la_clave_de_un_nombre_ignora_mayusculas_tildes_y_plural(app, dos):
    claves = [uno(app, "select app.clave_nombre(%s)", t) for t in
              ("Bulón  cónico", "BULONES CONICOS", "bulon conico", "Silobolsa 9x75", "silobolsa 9x60", "Luz", "luces")]
    assert claves[0] == claves[1] == claves[2] and claves[3] != claves[4] and claves[5] == claves[6]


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


# Segunda revisión (26/12/2026) ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("uno_,otro", [
    ("Ranger XLS", "Ranger XL"), ("Paragolpes Ranger XLS", "paragolpe ranger xl"), ("Corolla XLE", "Corolla XL"),
    ("Golf GTS", "Golf GT"), ("Filtro A5S", "Filtro A5"),
])
def test_la_clave_no_toca_los_codigos_de_modelo(app, dos, uno_, otro):
    assert uno(app, "select app.clave_nombre(%s) <> app.clave_nombre(%s)", uno_, otro)


@pytest.mark.parametrize("uno_,otro", [("ejes", "eje"), ("Luces", "luz"), ("bronces", "bronce"), ("rejas", "reja"),
                                       ("Espejos Isuzu", "espejo isuzu")])
def test_la_clave_sigue_juntando_plurales(app, dos, uno_, otro):
    assert uno(app, "select app.clave_nombre(%s) = app.clave_nombre(%s)", uno_, otro)


def _del_catalogo(admin, codigo, nombre, categoria, unidad, **extra):
    cols = ["codigo", "nombre", "categoria", "unidad", *extra]
    return uno(admin, f"insert into catalogo_producto ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) "
                      "returning id", codigo, nombre, categoria, unidad, *extra.values())


@pytest.fixture
def catalogo(admin, app):
    """Agrega productos al catálogo y los saca al terminar."""
    ids = []

    def agregar(*args, **extra):
        ids.append(_del_catalogo(admin, *args, **extra))
        return ids[-1]
    yield agregar
    app.rollback()                           # suelta las filas del catálogo que usó la prueba
    admin.execute("update catalogo_producto set activo = false, codigo = codigo + 400 where id = any(%s)", (ids,))


def test_un_homonimo_de_otra_categoria_no_esconde_el_del_catalogo(app, dos, catalogo):
    a, _ = dos
    cat = catalogo(5501, "Zqurea oculta", "fertilizante", "kg")
    propio = _producto(app, a["est"], "Zqurea oculta", "otro", "kg")
    filas = app.execute("select producto_id, catalogo_id from app.buscar_productos('Zqurea oculta')").fetchall()
    assert filas == [(propio, None), (None, cat)]


def test_el_mismo_del_catalogo_sigue_sin_repetirse(app, dos, catalogo):
    a, _ = dos
    catalogo(5502, "Zqurea igual", "fertilizante", "kg")
    propio = _producto(app, a["est"], "Zqurea igual", "fertilizante", "kg")
    assert app.execute("select producto_id, catalogo_id from app.buscar_productos('Zqurea igual')").fetchall() == [
        (propio, None)]


def test_el_catalogo_no_confunde_xl_con_xls(app, dos, catalogo):
    a, _ = dos
    cat = catalogo(7501, "Filtro zq", "repuesto", "unidad", tipo_repuesto="filtro", modelo="Ranger XL")
    xls = _producto(app, a["est"], "Filtro zq", "repuesto", "unidad", tipo_repuesto="filtro", modelo="Ranger XLS")
    assert uno(app, "select app.producto_desde_catalogo(%s)", cat) != xls


def test_dos_repuestos_iguales_de_distinto_tipo_no_se_eligen_solos(app, dos, catalogo):
    a, _ = dos
    cat = catalogo(7502, "Correas zq", "repuesto", "unidad", tipo_repuesto="correa", modelo="JD zq")
    for tipo in ("filtro", "otro"):
        _producto(app, a["est"], "Correa zq", "repuesto", "unidad", tipo_repuesto=tipo, modelo="JD zq")
    with pytest.raises(psycopg.errors.InvalidParameterValue, match="hay más de un producto"), app.transaction():
        uno(app, "select app.producto_desde_catalogo(%s)", cat)


def test_del_catalogo_el_plural_se_suma_al_propio(app, dos, catalogo):
    a, _ = dos
    cat = catalogo(9501, "Silobolsas zq 9x75", "silobolsa", "unidad")
    propio = _producto(app, a["est"], "Silobolsa zq 9x75", "silobolsa", "unidad")
    assert uno(app, "select app.producto_desde_catalogo(%s)", cat) == propio


def test_el_catalogo_admite_dos_filtros_del_mismo_modelo(admin, catalogo):
    catalogo(7503, "Filtro de aire zq", "repuesto", "unidad", tipo_repuesto="filtro", modelo="JD 5075 zq")
    catalogo(7504, "Filtro de aceite zq", "repuesto", "unidad", tipo_repuesto="filtro", modelo="JD 5075 zq")
    falla(admin, psycopg.errors.UniqueViolation,
          "insert into catalogo_producto (codigo, nombre, categoria, unidad, tipo_repuesto, modelo) values "
          "(7505, 'filtro de AIRE zq', 'repuesto', 'unidad', 'filtro', 'jd 5075 ZQ')")
