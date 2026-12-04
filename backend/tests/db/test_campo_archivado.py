"""Campos archivados: salen de las listas sin borrarse; sus cargas y costos quedan intactos (RN-07, RN-09, RF-01).

Decisión del 4/12/2026 (contrato del panel).
"""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, filas, uno

CICLO_ABIERTO = "cerrá los lotes de este campo antes de archivarlo"


def _ciclo(app, m, estado):
    soja = uno(app, "select id from cultivo where nombre = 'Soja'") if estado == "abierto" else None
    return uno(app, "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, estado) "
                    "values (%s, %s, %s, %s, 100, '2026-09-01', %s) returning id",
               m["est"], m["lote"], soja, 2026 if soja else None, estado)


def _labor(app, m, ha, precio=None):
    return uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, contratado, precio_ha_declarado) "
                    "values (%s, %s, (select id from tipo_labor where codigo = 'disco'), '2026-09-10', %s, %s, %s) returning id",
               m["est"], m["lote"], ha, precio is not None, precio)


def _archivado(app, campo):
    return uno(app, "select archivado from campo where id = %s", campo)


def test_un_campo_nuevo_no_esta_archivado(app, admin):
    """RF-01: por defecto un campo está en uso."""
    m = crear_establecimiento(admin, "Archivo defecto")
    ctx(app, m["dueno"], m["est"])
    assert _archivado(app, m["campo"]) is False


def test_el_dueno_archiva_y_desarchiva(app, admin):
    """RN-07, RN-09, RF-01: el dueño archiva un campo sin ciclos vigentes y lo puede volver a usar."""
    m = crear_establecimiento(admin, "Archivo dueño")
    ctx(app, m["dueno"], m["est"])
    assert app.execute("update campo set archivado = true where id = %s", (m["campo"],)).rowcount == 1
    assert _archivado(app, m["campo"]) is True
    # sigue existiendo con sus lotes
    assert uno(app, "select count(*) from lote where campo_id = %s", m["campo"]) == 1
    assert app.execute("update campo set archivado = false where id = %s", (m["campo"],)).rowcount == 1
    assert _archivado(app, m["campo"]) is False


def test_el_encargado_no_archiva(app, admin):
    """RF-01: archivar es cosa del dueño."""
    m = crear_establecimiento(admin, "Archivo encargado")
    ctx(app, m["encargado"], m["est"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as e:
        with app.transaction():
            app.execute("update campo set archivado = true where id = %s", (m["campo"],))
    assert e.value.diag.sqlstate == "42501"
    assert _archivado(app, m["campo"]) is False


@pytest.mark.parametrize("estado", ["en_preparacion", "abierto"])
def test_no_se_archiva_con_un_ciclo_vigente(app, admin, estado):
    """RN-07, RN-09: un campo con un lote en ciclo abierto o en preparación no se archiva."""
    m = crear_establecimiento(admin, f"Archivo {estado}")
    ctx(app, m["dueno"], m["est"])
    # otro lote del campo sin ciclo: igual alcanza con uno vigente
    uno(app, "insert into lote (establecimiento_id, campo_id, nombre) values (%s, %s, 'Sin ciclo') returning id",
        m["est"], m["campo"])
    _ciclo(app, m, estado)
    with pytest.raises(psycopg.errors.CheckViolation) as e:
        with app.transaction():
            app.execute("update campo set archivado = true where id = %s", (m["campo"],))
    assert e.value.diag.message_primary == CICLO_ABIERTO
    assert e.value.diag.message_hint == "ciclo_abierto"
    assert e.value.diag.sqlstate == "23514"
    assert _archivado(app, m["campo"]) is False


def test_el_ciclo_vigente_de_otro_campo_no_frena(app, admin):
    """RN-07: solo cuentan los lotes del campo que se archiva."""
    m = crear_establecimiento(admin, "Archivo otro campo")
    ctx(app, m["dueno"], m["est"])
    _ciclo(app, m, "abierto")
    otro = uno(app, "insert into campo (establecimiento_id, nombre) values (%s, 'Otro') returning id", m["est"])
    uno(app, "insert into lote (establecimiento_id, campo_id, nombre) values (%s, %s, 'L') returning id", m["est"], otro)
    assert app.execute("update campo set archivado = true where id = %s", (otro,)).rowcount == 1


def test_con_ciclo_cerrado_se_archiva_y_las_labores_no_cambian(app, admin):
    """RN-07, RN-09, RN-10: con los lotes cerrados se archiva; labores, ciclo y costos quedan intactos."""
    m = crear_establecimiento(admin, "Archivo cerrado")
    ctx(app, m["dueno"], m["est"])
    lab = _labor(app, m, 80, precio=25)
    c = uno(app, "select ciclo_id from labor where id = %s", lab)
    app.execute("select app.cerrar_lote(%s, '2026-10-01')", (m["lote"],))
    columnas = "ha, ciclo_id, anulada_en, costo_servicio_usd, costo_total_usd, costo_total_ha_usd, precio_servicio_ha_usd"
    antes_labor = filas(app, f"select {columnas} from labor where id = %s", lab)
    antes_ciclo = filas(app, "select estado, ha_limpias, fecha_cierre from ciclo where id = %s", c)
    assert antes_labor[0][4] == 2000
    app.execute("update campo set archivado = true where id = %s", (m["campo"],))
    assert _archivado(app, m["campo"]) is True
    assert filas(app, f"select {columnas} from labor where id = %s", lab) == antes_labor
    assert filas(app, "select estado, ha_limpias, fecha_cierre from ciclo where id = %s", c) == antes_ciclo
    assert uno(app, "select count(*) from lote where campo_id = %s", m["campo"]) == 1


def test_desarchivar_con_ciclo_vigente_se_puede(app, admin):
    """RF-01: desarchivar siempre se puede, aunque un lote haya quedado con un ciclo vigente."""
    m = crear_establecimiento(admin, "Desarchivo")
    ctx(app, m["dueno"], m["est"])
    app.execute("update campo set archivado = true where id = %s", (m["campo"],))
    _ciclo(app, m, "en_preparacion")  # no está decidido bloquear cargas en campos archivados
    assert app.execute("update campo set archivado = false where id = %s", (m["campo"],)).rowcount == 1
    assert _archivado(app, m["campo"]) is False


def test_archivar_queda_en_la_auditoria(app, admin):
    """RN-09: el cambio queda registrado con valor anterior y nuevo."""
    m = crear_establecimiento(admin, "Archivo auditoría")
    ctx(app, m["dueno"], m["est"])
    app.execute("update campo set archivado = true where id = %s", (m["campo"],))
    assert uno(app, "select count(*) from auditoria where tabla = 'campo' and registro_id = %s and accion = 'update' "
                      "and (antes->>'archivado')::boolean = false and (despues->>'archivado')::boolean = true",
               m["campo"]) == 1


def test_el_ciclo_sin_cultivo_se_llama_en_preparacion(app, admin):
    """RF-08: un ciclo sin cultivo se nombra 'en preparación'; con cultivo y campaña, igual que antes."""
    m = crear_establecimiento(admin, "Nombre ciclo")
    ctx(app, m["encargado"], m["est"])
    c = _ciclo(app, m, "en_preparacion")
    assert uno(app, "select app.nombre_ciclo(%s)", c) == "en preparación"
    ctx(app, m["dueno"], m["est"])
    app.execute("select app.cerrar_lote(%s, '2026-10-01')", (m["lote"],))
    c2 = _ciclo(app, m, "abierto")
    assert uno(app, "select app.nombre_ciclo(%s)", c2) == "Soja 2026/27"


def test_el_dueno_de_a_no_archiva_campos_de_b(app, admin):
    """RF-01, RNF-16: aislamiento. El dueño de A no archiva campos de B, ni con el contexto de B."""
    a, b = crear_establecimiento(admin, "Archivo A"), crear_establecimiento(admin, "Archivo B")
    ctx(app, a["dueno"], a["est"])
    assert app.execute("update campo set archivado = true where id = %s", (b["campo"],)).rowcount == 0
    ctx(app, a["dueno"], b["est"])
    assert app.execute("update campo set archivado = true where id = %s", (b["campo"],)).rowcount == 0
    ctx(app, b["dueno"], b["est"])
    assert _archivado(app, b["campo"]) is False
