"""Órdenes de trabajo para el plaguero en la base (mejoras de diciembre, punto B): número por establecimiento, el estado
sale de la labor (nunca una columna), una sola labor vigente por orden, y aislamiento entre establecimientos (RNF-16)."""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

ESTADO = ("select case when o.anulada_en is not null then 'anulada' when exists (select 1 from labor l "
          "where l.orden_id = o.id and l.anulada_en is null) then 'hecha' else 'pendiente' end "
          "from orden_trabajo o where o.id = %s")


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Órdenes")
    e["glifosato"] = producto(admin, e, "Glifosato")
    e["aceite"] = producto(admin, e, "Aceite", "coadyuvante")
    return e


def producto(admin, e, nombre, categoria="herbicida", unidad="l", **kw):
    columnas = "".join(f", {k}" for k in kw)
    return admin.execute(
        f"insert into producto (establecimiento_id, creado_por, nombre, categoria, unidad{columnas}) "
        f"values (%s, %s, %s, %s, %s{', %s' * len(kw)}) returning id",
        (e["est"], e["dueno"], nombre, categoria, unidad, *kw.values())).fetchone()[0]


def orden(conn, e, ha=80, equipo="mosquito", tanque=3000, caldo=100, lote=None, fecha="2026-12-23"):
    return uno(conn, "insert into orden_trabajo (establecimiento_id, lote_id, fecha, ha, equipo, tanque_l, caldo_l_ha) "
                     "values (%s, %s, %s, %s, %s, %s, %s) returning id",
               e["est"], lote or e["lote"], fecha, ha, equipo, tanque, caldo)


def insumo(conn, e, o, producto_id, dosis="2.5", posicion=1):
    return uno(conn, "insert into orden_insumo (establecimiento_id, orden_id, producto_id, dosis_ha, posicion) "
                     "values (%s, %s, %s, %s, %s) returning id", e["est"], o, producto_id, dosis, posicion)


def labor(conn, e, o, tipo="pulverizacion_mosquito", lote=None, ha=80, fecha="2026-12-23"):
    return uno(conn, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, orden_id) "
                     "values (%s, %s, (select id from tipo_labor where codigo = %s), %s, %s, %s) returning id",
               e["est"], lote or e["lote"], tipo, fecha, ha, o)


def anular(conn, tabla, id_, usuario):
    return conn.execute(f"update {tabla} set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'error' "
                        "where id = %s and anulada_en is null", (usuario, id_)).rowcount


def test_la_orden_se_guarda_con_quien_la_cargo_y_no_mueve_stock_ni_costos(app, est):
    ctx(app, est["encargado"], est["est"], "bot")
    o = orden(app, est)
    insumo(app, est, o, est["glifosato"])
    assert filas(app, "select numero, equipo, tanque_l, caldo_l_ha, creado_por, origen, anulada_en from orden_trabajo "
                      "where id = %s", o) == [(1, "mosquito", 3000, 100, est["encargado"], "bot", None)]
    assert uno(app, "select count(*) from movimiento_stock") == 0
    assert uno(app, "select count(*) from labor") == 0
    assert uno(app, ESTADO, o) == "pendiente"


def test_el_numero_es_correlativo_por_establecimiento_y_no_se_repite_al_anular(app, admin, est):
    vecino = crear_establecimiento(admin, "Órdenes vecino")
    ctx(app, est["dueno"], est["est"])
    primera, segunda = orden(app, est), orden(app, est)
    anular(app, "orden_trabajo", segunda, est["dueno"])
    tercera = orden(app, est)
    assert [uno(app, "select numero from orden_trabajo where id = %s", o) for o in (primera, segunda, tercera)] == [1, 2, 3]
    ctx(app, vecino["dueno"], vecino["est"])
    assert uno(app, "select numero from orden_trabajo where id = %s", orden(app, vecino)) == 1


def test_el_backend_no_elige_el_numero_ni_edita_la_orden(app, est):
    ctx(app, est["dueno"], est["est"])
    o = orden(app, est)
    i = insumo(app, est, o, est["glifosato"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into orden_trabajo (establecimiento_id, lote_id, fecha, ha, equipo, tanque_l, caldo_l_ha, numero) "
          "values (%s, %s, '2026-12-23', 80, 'mosquito', 3000, 100, 9)", est["est"], est["lote"])
    falla(app, psycopg.errors.InsufficientPrivilege, "update orden_trabajo set ha = 10 where id = %s", o)
    falla(app, psycopg.errors.InsufficientPrivilege, "update orden_insumo set dosis_ha = 9 where id = %s", i)
    falla(app, psycopg.errors.InsufficientPrivilege, "delete from orden_trabajo where id = %s", o)


@pytest.mark.parametrize("cambio", [
    {"ha": 0}, {"ha": -1}, {"ha": None}, {"ha": "NaN"}, {"tanque": 0}, {"tanque": "Infinity"},
    {"caldo": 0}, {"caldo": "NaN"}, {"equipo": "avion"}, {"equipo": None}, {"fecha": None},
    {"fecha": "infinity"},
])
def test_datos_que_no_valen(app, est, cambio):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation,
                        psycopg.errors.NumericValueOutOfRange)), app.transaction():
        orden(app, est, **cambio)


def test_los_productos_van_en_litros_o_kilos_y_no_se_repiten(app, admin, est):
    maiz = uno(admin, "select id from cultivo where nombre = 'Maíz'")
    semilla = producto(admin, est, "Semilla", "semilla", "bolsa", cultivo_id=maiz, kg_por_bolsa=20)
    sal = producto(admin, est, "Sal", "coadyuvante", "kg")
    ctx(app, est["dueno"], est["est"])
    o = orden(app, est)
    insumo(app, est, o, est["glifosato"], posicion=1)
    insumo(app, est, o, sal, posicion=2)
    with pytest.raises(psycopg.errors.CheckViolation, match="litros o en kilos"), app.transaction():
        insumo(app, est, o, semilla, posicion=3)
    with pytest.raises(psycopg.errors.UniqueViolation), app.transaction():
        insumo(app, est, o, est["glifosato"], posicion=3)
    for dosis in (0, -1, "NaN"):
        with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
            insumo(app, est, o, est["aceite"], dosis=dosis, posicion=3)


def test_a_una_orden_ya_guardada_no_se_le_agregan_productos(app, admin, est):
    ctx(app, est["dueno"], est["est"])
    o = orden(app, est)
    app.commit()
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="ya está guardada"), app.transaction():
        insumo(app, est, o, est["glifosato"])


def test_queda_hecha_con_su_labor_y_vuelve_a_pendiente_al_anularla(app, est):
    ctx(app, est["dueno"], est["est"])
    o = orden(app, est)
    l = labor(app, est, o, fecha="2026-12-26", ha=75)               # la fecha y las ha pueden ser otras
    assert uno(app, ESTADO, o) == "hecha"
    with pytest.raises(psycopg.errors.UniqueViolation), app.transaction():
        labor(app, est, o)
    anular(app, "labor", l, est["dueno"])
    assert uno(app, ESTADO, o) == "pendiente"
    labor(app, est, o)
    assert uno(app, ESTADO, o) == "hecha"


def test_el_encargado_marca_como_hecha_una_orden_del_dueno(app, est):
    ctx(app, est["dueno"], est["est"])
    o = orden(app, est)
    ctx(app, est["encargado"], est["est"])
    labor(app, est, o)
    assert uno(app, ESTADO, o) == "hecha"


def test_la_labor_es_del_lote_y_del_equipo_de_la_orden(app, admin, est):
    otro_lote = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) "
                           "values (%s, %s, 'Lote 2', 100) returning id", est["est"], est["campo"])
    ctx(app, est["dueno"], est["est"])
    o, dron = orden(app, est), orden(app, est, equipo="dron", tanque=40, caldo=10)
    with pytest.raises(psycopg.errors.CheckViolation, match="otro lote"), app.transaction():
        labor(app, est, o, lote=otro_lote)
    for tipo in ("pulverizacion_dron", "disco"):
        with pytest.raises(psycopg.errors.CheckViolation, match="otro equipo"), app.transaction():
            labor(app, est, o, tipo=tipo)
    labor(app, est, dron, tipo="pulverizacion_dron")


def test_una_orden_hecha_no_se_anula_y_una_anulada_no_se_hace(app, est):
    ctx(app, est["dueno"], est["est"])
    hecha, anulada = orden(app, est), orden(app, est)
    l = labor(app, est, hecha)
    with pytest.raises(psycopg.errors.CheckViolation, match="anulá primero la labor"), app.transaction():
        anular(app, "orden_trabajo", hecha, est["dueno"])
    assert anular(app, "orden_trabajo", anulada, est["dueno"]) == 1
    with pytest.raises(psycopg.errors.CheckViolation, match="está anulada"), app.transaction():
        labor(app, est, anulada)
    anular(app, "labor", l, est["dueno"])
    assert anular(app, "orden_trabajo", hecha, est["dueno"]) == 1


def test_el_encargado_anula_solo_las_suyas(app, est):
    ctx(app, est["dueno"], est["est"])
    ajena = orden(app, est)
    ctx(app, est["encargado"], est["est"])
    propia = orden(app, est)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="sus propias cargas"), app.transaction():
        anular(app, "orden_trabajo", ajena, est["encargado"])
    assert anular(app, "orden_trabajo", propia, est["encargado"]) == 1


def test_un_establecimiento_no_ve_ni_usa_lo_de_otro(app, admin, est):
    vecino = crear_establecimiento(admin, "Órdenes ajenas")
    ctx(app, est["dueno"], est["est"])
    o = orden(app, est)
    insumo(app, est, o, est["glifosato"])
    app.execute("insert into equipo_pulverizador (establecimiento_id, equipo, tanque_l, caldo_l_ha) "
                "values (%s, 'mosquito', 3000, 100)", (est["est"],))
    ctx(app, vecino["dueno"], vecino["est"])
    for tabla in ("orden_trabajo", "orden_insumo", "equipo_pulverizador"):
        assert uno(app, f"select count(*) from {tabla}") == 0
    with pytest.raises(psycopg.errors.ForeignKeyViolation), app.transaction():
        orden(app, vecino, lote=est["lote"])
    propia = orden(app, vecino)
    with pytest.raises(psycopg.Error), app.transaction():
        insumo(app, vecino, propia, est["glifosato"])
    with pytest.raises(psycopg.Error), app.transaction():           # la labor de otro no puede cerrar esta orden
        labor(app, vecino, o)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.transaction():
        orden(app, {**est, "lote": est["lote"]})


# Tanque y caldo de cada equipo ------------------------------------------------------------------------------------

def test_el_tanque_y_el_caldo_los_carga_el_dueno_y_un_cambio_no_pisa_el_anterior(app, est):
    ctx(app, est["dueno"], est["est"])
    for tanque in (3000, 2500):
        app.execute("insert into equipo_pulverizador (establecimiento_id, equipo, tanque_l, caldo_l_ha) "
                    "values (%s, 'mosquito', %s, 100)", (est["est"], tanque))
    assert filas(app, "select tanque_l from equipo_pulverizador order by orden") == [(3000,), (2500,)]
    falla(app, psycopg.errors.InsufficientPrivilege, "update equipo_pulverizador set tanque_l = 1")
    ctx(app, est["encargado"], est["est"])
    assert uno(app, "select count(*) from equipo_pulverizador") == 2                # los ve, no los cambia
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into equipo_pulverizador (establecimiento_id, equipo, tanque_l, caldo_l_ha) "
          "values (%s, 'mosquito', 1, 1)", est["est"])


@pytest.mark.parametrize("equipo, tanque, caldo", [("avion", 1, 1), ("dron", 0, 1), ("dron", 1, 0), ("dron", "NaN", 1),
                                                   ("dron", None, 1), ("dron", 1, None)])
def test_tanque_y_caldo_que_no_valen(app, est, equipo, tanque, caldo):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)), app.transaction():
        app.execute("insert into equipo_pulverizador (establecimiento_id, equipo, tanque_l, caldo_l_ha) "
                    "values (%s, %s, %s, %s)", (est["est"], equipo, tanque, caldo))


# La orden de una labor ya cargada (26/12/2026) ------------------------------------------------------------------------

def poner(conn, labor_id, orden_id):
    return conn.execute("update labor set orden_id = %s where id = %s", (orden_id, labor_id)).rowcount


def test_una_labor_ya_cargada_toma_su_orden_una_sola_vez(app, est):
    ctx(app, est["dueno"], est["est"])
    l, o, otra = labor(app, est, None), orden(app, est), orden(app, est)
    assert poner(app, l, o) == 1 and uno(app, ESTADO, o) == "hecha"
    for nueva in (otra, None):
        with pytest.raises(psycopg.errors.CheckViolation, match="ya tiene su orden"), app.transaction():
            poner(app, l, nueva)
    segunda = labor(app, est, None)
    with pytest.raises(psycopg.errors.UniqueViolation), app.transaction():
        poner(app, segunda, o)


def test_la_orden_que_se_le_pone_es_de_su_lote_y_equipo_y_esta_vigente(app, admin, est):
    otro_lote = uno(admin, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) "
                           "values (%s, %s, 'Lote 2', 100) returning id", est["est"], est["campo"])
    ctx(app, est["dueno"], est["est"])
    l, anulada = labor(app, est, None), orden(app, est)
    anular(app, "orden_trabajo", anulada, est["dueno"])
    for o, motivo in ((orden(app, est, lote=otro_lote), "otro lote"), (anulada, "anulada"),
                      (orden(app, est, equipo="dron", tanque=40, caldo=10), "otro equipo")):
        with pytest.raises(psycopg.errors.CheckViolation, match=motivo), app.transaction():
            poner(app, l, o)


def test_el_encargado_le_pone_la_orden_solo_a_las_suyas(app, est):
    ctx(app, est["dueno"], est["est"])
    del_dueno, o = labor(app, est, None), orden(app, est)
    ctx(app, est["encargado"], est["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="sus propias cargas"), app.transaction():
        poner(app, del_dueno, o)
    assert poner(app, labor(app, est, None), o) == 1


def test_no_se_le_pone_una_orden_a_la_labor_de_otro_establecimiento(app, admin, est):
    b = crear_establecimiento(admin, "Otro con órdenes")
    ctx(app, b["dueno"], b["est"])
    ajena, suya = labor(app, b, None), orden(app, b)
    ctx(app, est["dueno"], est["est"])
    assert poner(app, ajena, orden(app, est)) == 0
    with pytest.raises(psycopg.Error), app.transaction():
        poner(app, labor(app, est, None), suya)


# Tachadas por ha (31/12/2026) ---------------------------------------------------------------------------------------------

def sin_litros(conn, e):
    return uno(conn, "insert into orden_trabajo (establecimiento_id, lote_id, fecha, ha, equipo) "
                     "values (%s, %s, '2026-12-03', 80, 'mosquito') returning id", e["est"], e["lote"])


def tachada(conn, e, orden, cantidad=2, ha="40", posicion=1):
    conn.execute("insert into orden_tachada (establecimiento_id, orden_id, posicion, cantidad, ha) values (%s, %s, %s, %s, %s)",
                 (e["est"], orden, posicion, cantidad, ha))


def test_con_las_tachadas_el_tanque_y_el_caldo_pueden_faltar(app, est):
    ctx(app, est["dueno"], est["est"])
    tachada(app, est, sin_litros(app, est))
    app.execute("set constraints all immediate")
    assert filas(app, "select cantidad, ha from orden_tachada") == [(2, 40)]


@pytest.mark.parametrize("falta", [{"tanque": None}, {"caldo": None}, {"tanque": None, "caldo": None}])
def test_sin_tachadas_y_sin_tanque_o_caldo_no_se_guarda(app, est, falta):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="le faltan las tachadas"), app.transaction():
        orden(app, est, **falta)
        app.execute("set constraints all immediate")


@pytest.mark.parametrize("cambio", [{"cantidad": 0}, {"cantidad": 201}, {"ha": "0"}, {"ha": "-1"}, {"ha": "NaN"}, {"posicion": 0}])
def test_tachadas_que_no_valen(app, est, cambio):
    ctx(app, est["dueno"], est["est"])
    orden = sin_litros(app, est)
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        tachada(app, est, orden, **cambio)


def test_no_se_le_agregan_tachadas_a_una_orden_ya_guardada(admin, app, est):
    ctx(admin, est["dueno"], est["est"])
    vieja = uno(admin, "insert into orden_trabajo (establecimiento_id, lote_id, fecha, ha, equipo, tanque_l, caldo_l_ha, creado_por, origen) "
                       "values (%s, %s, '2026-12-03', 80, 'mosquito', 3000, 100, %s, 'panel') returning id", est["est"], est["lote"], est["dueno"])
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="ya está guardada"), app.transaction():
        tachada(app, est, vieja)


def test_un_vecino_no_ve_ni_carga_las_tachadas_de_otro(admin, app, est):
    ctx(app, est["dueno"], est["est"])
    orden = sin_litros(app, est)
    tachada(app, est, orden)
    vecino = crear_establecimiento(admin, "Vecino de tachadas")
    ctx(app, vecino["dueno"], vecino["est"])
    assert filas(app, "select 1 from orden_tachada") == []
    with pytest.raises(psycopg.Error), app.transaction():
        tachada(app, est, orden, posicion=2)


COLUMNAS = "establecimiento_id, orden_id, producto_id, dosis_ha, posicion, por_tachada, envase, envase_trae"


def por_tachada(conn, e, *valores):
    return uno(conn, f"insert into orden_insumo ({COLUMNAS}) values (%s, %s, %s, 1, 1, %s, %s, %s) returning id",
               e["est"], orden(conn, e), e["glifosato"], *valores)


@pytest.mark.parametrize("valores", [("30", None, None), ("25", "bolsa", "25"), ("10", "bidon", "5")])
def test_lo_que_va_en_cada_tachada(app, est, valores):
    ctx(app, est["dueno"], est["est"])
    assert por_tachada(app, est, *valores)


@pytest.mark.parametrize("valores", [("0", None, None), ("NaN", None, None), ("25", "bolsa", None), ("25", None, "25"),
                                     (None, "bolsa", "25"), ("25", "balde", "25"), ("25", "bolsa", "0")])
def test_por_tachada_que_no_vale(app, est, valores):
    ctx(app, est["dueno"], est["est"])
    with pytest.raises(psycopg.errors.CheckViolation), app.transaction():
        por_tachada(app, est, *valores)
