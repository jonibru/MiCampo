"""Campos y lotes solo del dueño; las ha limpias corregidas llegan al ciclo abierto (RF-01, RN-12, RN-34).

Decisiones del 4/12/2026.
"""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno

SOLO_DUENO = "solo el dueño puede crear, cambiar o borrar campos y lotes"


def _ciclo(app, m, estado="en_preparacion"):
    """Ciclo del lote con las 100 ha limpias de partida."""
    soja = uno(app, "select id from cultivo where nombre = 'Soja'") if estado == "abierto" else None
    return uno(app, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, estado) "
                    "values (%s, %s, %s, %s, 100, '2026-09-01', %s) returning id",
               m["est"], m["lote"], soja, 2026 if soja else None, estado)


def _labor(app, m, ha, fecha="2026-09-10", precio=None):
    return uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, contratado, precio_ha_declarado) "
                    "values (%s, %s, (select id from tipo_labor where codigo = 'disco'), %s, %s, %s, %s) returning id",
               m["est"], m["lote"], fecha, ha, precio is not None, precio)


def _ha_ciclo(app, ciclo):
    return uno(app, "select ha_limpias from ciclo where id = %s", ciclo)


# 1) Ha limpias del lote y ciclo abierto -------------------------------------------------------------

@pytest.mark.parametrize("estado", ["en_preparacion", "abierto"])
def test_el_ciclo_abierto_o_en_preparacion_toma_las_ha_nuevas(app, admin, estado):
    """RF-01, RN-12: corregir las ha limpias del lote corrige el ciclo vigente en la misma transacción."""
    m = crear_establecimiento(admin, f"Ha {estado}")
    ctx(app, m["dueno"], m["est"])
    c = _ciclo(app, m, estado)
    app.execute("update lote set ha_limpias = 80 where id = %s", (m["lote"],))
    assert _ha_ciclo(app, c) == 80
    app.execute("update lote set ha_limpias = 130.5 where id = %s", (m["lote"],))
    assert _ha_ciclo(app, c) == D("130.5")


def test_el_ciclo_cerrado_no_cambia(app, admin):
    """RN-12: un ciclo cerrado guarda sus ha limpias; sin ciclo abierto solo cambia el lote."""
    m = crear_establecimiento(admin, "Ha cerrado")
    ctx(app, m["dueno"], m["est"])
    c = _ciclo(app, m)
    _labor(app, m, 100)
    app.execute("select app.cerrar_lote(%s, '2026-10-01')", (m["lote"],))
    app.execute("update lote set ha_limpias = 50 where id = %s", (m["lote"],))  # la labor de 100 ha es del cerrado
    assert _ha_ciclo(app, c) == 100
    assert uno(app, "select ha_limpias from lote where id = %s", m["lote"]) == 50
    assert uno(app, "select count(*) from ciclo where lote_id = %s", m["lote"]) == 1


def test_no_se_bajan_las_ha_por_debajo_de_una_labor_vigente(app, admin):
    """RN-34: si una labor vigente del ciclo tiene más ha que las nuevas limpias, se rechaza."""
    m = crear_establecimiento(admin, "Ha de más")
    ctx(app, m["dueno"], m["est"])
    c = _ciclo(app, m)
    _labor(app, m, 60)
    _labor(app, m, 100)
    with pytest.raises(psycopg.errors.CheckViolation) as e:
        with app.transaction():
            app.execute("update lote set ha_limpias = 99.5 where id = %s", (m["lote"],))
    assert e.value.diag.message_primary == "hay labores de 100 ha en este ciclo: no podés bajar las ha limpias a 99,5"
    assert e.value.diag.message_hint == "ha_de_mas"
    assert _ha_ciclo(app, c) == 100
    assert uno(app, "select ha_limpias from lote where id = %s", m["lote"]) == 100
    # justo las ha de la labor más grande, sí
    app.execute("update lote set ha_limpias = 100 where id = %s", (m["lote"],))


def test_el_mensaje_muestra_decimales_sin_ceros_de_mas(app, admin):
    """RN-34: el mensaje usa coma decimal y no muestra ceros de más."""
    m = crear_establecimiento(admin, "Ha decimales")
    ctx(app, m["dueno"], m["est"])
    _ciclo(app, m)
    _labor(app, m, D("12.5"))
    with pytest.raises(psycopg.errors.CheckViolation) as e:
        with app.transaction():
            app.execute("update lote set ha_limpias = 12 where id = %s", (m["lote"],))
    assert e.value.diag.message_primary == "hay labores de 12,5 ha en este ciclo: no podés bajar las ha limpias a 12"


def test_una_labor_anulada_no_frena_la_correccion(app, admin):
    """RN-34: solo cuentan las labores vigentes."""
    m = crear_establecimiento(admin, "Ha anulada")
    ctx(app, m["dueno"], m["est"])
    c = _ciclo(app, m)
    lab = _labor(app, m, 90)
    app.execute("update labor set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'error' where id = %s",
                (m["dueno"], lab))
    app.execute("update lote set ha_limpias = 50 where id = %s", (m["lote"],))
    assert _ha_ciclo(app, c) == 50


def test_subir_las_ha_anda_y_no_toca_las_labores_ni_sus_costos(app, admin):
    """RF-01, RN-12: corregir las ha no cambia las labores ya cargadas ni sus costos (RN-10)."""
    m = crear_establecimiento(admin, "Ha costos")
    ctx(app, m["dueno"], m["est"])
    c = _ciclo(app, m, "abierto")
    lab = _labor(app, m, 80, precio=25)
    columnas = "ha, ciclo_id, costo_servicio_usd, costo_total_usd, costo_total_ha_usd, precio_servicio_ha_usd"
    antes = filas(app, f"select {columnas} from labor where id = %s", lab)
    assert antes[0][3] == 2000
    app.execute("update lote set ha_limpias = 150 where id = %s", (m["lote"],))
    assert _ha_ciclo(app, c) == 150
    assert filas(app, f"select {columnas} from labor where id = %s", lab) == antes
    _labor(app, m, 140)  # el ciclo ya admite las ha nuevas (RN-34)


def test_cambiar_otra_columna_del_lote_no_toca_el_ciclo(app, admin):
    """RN-12: solo un cambio de ha limpias llega al ciclo; las ha de monte no."""
    m = crear_establecimiento(admin, "Ha monte")
    ctx(app, m["dueno"], m["est"])
    c = _ciclo(app, m)
    app.execute("update lote set ha_monte = 40, nombre = 'Lote norte' where id = %s", (m["lote"],))
    assert _ha_ciclo(app, c) == 100


# 2) Campos y lotes solo del dueño -------------------------------------------------------------------

def _rechazo_solo_dueno(app, sql, *params):
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as e:
        with app.transaction():
            app.execute(sql, params)
    assert e.value.diag.message_primary == SOLO_DUENO
    assert e.value.diag.sqlstate == "42501"


def test_el_encargado_no_crea_cambia_ni_borra_campos_ni_lotes(app, admin):
    """RF-01: campos y lotes los maneja solo el dueño."""
    m = crear_establecimiento(admin, "Solo dueño")
    ctx(app, m["dueno"], m["est"])
    campo_libre = uno(app, "insert into campo (establecimiento_id, nombre) values (%s, 'Libre') returning id", m["est"])
    lote_libre = uno(app, "insert into lote (establecimiento_id, campo_id, nombre) values (%s, %s, 'Libre') returning id",
                     m["est"], campo_libre)
    ctx(app, m["encargado"], m["est"])
    _rechazo_solo_dueno(app, "insert into campo (establecimiento_id, nombre) values (%s, 'Nuevo')", m["est"])
    _rechazo_solo_dueno(app, "update campo set nombre = 'Otro' where id = %s", m["campo"])
    _rechazo_solo_dueno(app, "delete from campo where id = %s", campo_libre)
    _rechazo_solo_dueno(app, "insert into lote (establecimiento_id, campo_id, nombre) values (%s, %s, 'Nuevo')",
                        m["est"], m["campo"])
    _rechazo_solo_dueno(app, "update lote set ha_limpias = 90 where id = %s", m["lote"])
    _rechazo_solo_dueno(app, "update lote set nombre = 'Otro' where id = %s", m["lote"])
    _rechazo_solo_dueno(app, "delete from lote where id = %s", lote_libre)
    # los sigue viendo
    assert uno(app, "select count(*) from campo") == 2
    assert uno(app, "select count(*) from lote") == 2
    assert uno(app, "select ha_limpias from lote where id = %s", m["lote"]) == 100


def test_el_dueno_crea_cambia_y_borra_campos_y_lotes(app, admin):
    """RF-01: el dueño puede todo sobre campos y lotes (el borrado, si no están en uso, RN-07)."""
    m = crear_establecimiento(admin, "Dueño campos")
    ctx(app, m["dueno"], m["est"])
    campo = uno(app, "insert into campo (establecimiento_id, nombre) values (%s, 'Nuevo') returning id", m["est"])
    app.execute("update campo set nombre = 'Renombrado' where id = %s", (campo,))
    lote = uno(app, "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'L', 10) returning id",
               m["est"], campo)
    app.execute("update lote set ha_limpias = 12, ha_monte = 3 where id = %s", (lote,))
    assert uno(app, "select ha_totales from lote where id = %s", lote) == 15
    assert app.execute("delete from lote where id = %s", (lote,)).rowcount == 1
    assert app.execute("delete from campo where id = %s", (campo,)).rowcount == 1


def test_el_encargado_sigue_cargando_labores_y_cerrando_lotes(app, admin):
    """RF-01: el bloqueo del lote (SELECT ... FOR UPDATE) en app.ciclo_para_labor y app.cerrar_lote no dispara la regla."""
    m = crear_establecimiento(admin, "Encargado labores")
    ctx(app, m["encargado"], m["est"])
    lab = _labor(app, m, 50)  # crea el ciclo en preparación
    c = uno(app, "select ciclo_id from labor where id = %s", lab)
    assert uno(app, "select app.cerrar_lote(%s, '2026-10-01')", m["lote"]) == c


def test_el_dueno_de_a_no_modifica_lotes_de_b(app, admin):
    """RF-01, RNF-16: aislamiento. El dueño de A no ve ni toca campos ni lotes de B, ni el ciclo de B."""
    a, b = crear_establecimiento(admin, "Lotes A"), crear_establecimiento(admin, "Lotes B")
    ctx(app, b["dueno"], b["est"])
    cb = _ciclo(app, b)
    ctx(app, a["dueno"], a["est"])
    assert app.execute("update lote set ha_limpias = 1 where id = %s", (b["lote"],)).rowcount == 0
    assert app.execute("delete from lote where id = %s", (b["lote"],)).rowcount == 0
    assert app.execute("update campo set nombre = 'hack' where id = %s", (b["campo"],)).rowcount == 0
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into lote (establecimiento_id, campo_id, nombre) values (%s, %s, 'Intruso')", b["est"], b["campo"])
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into campo (establecimiento_id, nombre) values (%s, 'Intruso')", b["est"])
    # el dueño de A con el contexto de B, sin ser miembro: no ve nada que cambiar
    ctx(app, a["dueno"], b["est"])
    assert app.execute("update lote set ha_limpias = 1 where id = %s", (b["lote"],)).rowcount == 0
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into campo (establecimiento_id, nombre) values (%s, 'Intruso')", b["est"])
    ctx(app, b["dueno"], b["est"])
    assert uno(app, "select ha_limpias from lote where id = %s", b["lote"]) == 100
    assert _ha_ciclo(app, cb) == 100
