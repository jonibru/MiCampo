"""Alias del catálogo que elegían un producto sin preguntar (RB-26, RF-36, decisión del 18/12/2026)."""
import pytest
from base_prueba import RAIZ
from helpers import crear_establecimiento, ctx, filas, uno

from micampo.catalogo import importar, leer_csv
from micampo.operaciones.productos import buscar_por_consonantes

MIGRACION = RAIZ / "supabase" / "migrations" / "20261218160000_alias_ambiguos.sql"
CSV = RAIZ / "supabase" / "catalogo" / "catalogo_base.csv"
# Los que se sacaron, en el lugar que tenían (desde 1): código, posición y alias.
SACADOS = [(1006, 3, "flumi"), (1011, 3, "imazeta"), (1013, 2, "cleto"), (5002, 3, "fosfato")]


@pytest.fixture
def catalogo(admin):
    """El catálogo del CSV, en una transacción que se revierte."""
    admin.autocommit = False
    admin.execute("delete from catalogo_producto where not exists "
                  "(select 1 from producto p where p.catalogo_id = catalogo_producto.id)")
    importar(admin, leer_csv(CSV), aplicar=True)
    yield admin
    admin.rollback()
    admin.autocommit = True


def alias(conn, codigo, tabla="catalogo_producto", est=None):
    if tabla == "producto":
        return uno(conn, "select p.alias from producto p join catalogo_producto c on c.id = p.catalogo_id "
                         "where c.codigo = %s and p.establecimiento_id = %s", codigo, est)
    return uno(conn, "select alias from catalogo_producto where codigo = %s", codigo)


def como_antes(conn):
    """Deja los alias del catálogo como estaban antes de la migración."""
    for codigo, pos, a in SACADOS:
        conn.execute("update catalogo_producto set alias = alias[:%s] || %s::text || alias[%s:] where codigo = %s",
                     (pos - 1, a, pos, codigo))
    conn.execute("update catalogo_producto set alias = array_remove(alias, 'Roundup') where codigo = 1001")


def copiar(conn, m, *codigos):
    ctx(conn, m["dueno"], m["est"])
    for codigo in codigos:
        conn.execute("select app.producto_desde_catalogo(id) from catalogo_producto where codigo = %s", (codigo,))


def buscar(conn, texto):
    return filas(conn, "select nombre_visible, similitud, unidad from app.buscar_productos(%s, null, 50)", texto)


@pytest.mark.parametrize("dicho, esperados", [
    ("cleto", {"Cletodim 24%", "Cletodim 36%", "Cletodim 48%"}),
    ("flumi", {"Flumioxazin 30%", "Flumioxazin 48%"}),
    ("fosfato", {"Fosfato diamónico", "Fosfato monoamónico"}),
])
@pytest.mark.parametrize("copiado", [False, True])
def test_un_apodo_de_dos_productos_no_elige_solo(catalogo, dicho, esperados, copiado):
    m = crear_establecimiento(catalogo)
    ctx(catalogo, m["dueno"], m["est"])
    if copiado:
        copiar(catalogo, m, 1006, 1013, 5002)
    r = buscar(catalogo, dicho)
    assert {f[0] for f in r} == esperados
    assert all(f[1] < 1 for f in r)                  # ninguno exacto: el bot pregunta (RB-26)


def test_imazeta_ofrece_el_liquido_y_el_solido(catalogo):
    m = crear_establecimiento(catalogo)
    ctx(catalogo, m["dueno"], m["est"])
    r = [f for f in buscar(catalogo, "imazeta") if f[0].startswith("Imazetapir")]
    assert {f[2] for f in r} == {"l", "kg"} and all(f[1] < 1 for f in r)


def test_roundup_es_el_liquido_y_control_max_el_granulado(catalogo):
    m = crear_establecimiento(catalogo)
    ctx(catalogo, m["dueno"], m["est"])
    assert [(f[0], f[2]) for f in buscar(catalogo, "roundup") if f[1] >= 1] == [("Glifosato 66%", "l")]
    assert [(f[0], f[2]) for f in buscar(catalogo, "roundup control max") if f[1] >= 1] == [("Glifosato 79%", "kg")]


def test_randap_ofrece_los_dos_roundup(catalogo):
    """RB-28: suena como los dos, así que el bot los lista, primero el líquido."""
    m = crear_establecimiento(catalogo)
    ctx(catalogo, m["dueno"], m["est"])
    assert [(e.nombre, marca) for e, marca in buscar_por_consonantes(catalogo, "randap")] == [
        ("Glifosato 66%", "Roundup"), ("Glifosato 79%", "Roundup")]


def test_la_migracion_deja_el_catalogo_igual_que_el_csv(catalogo):
    como_antes(catalogo)
    assert alias(catalogo, 1013) == ["Select", "cleto", "cleto 24"]
    for _ in range(2):                               # correrla de nuevo no cambia nada
        catalogo.execute(MIGRACION.read_text(encoding="utf-8"))
        r = importar(catalogo, leer_csv(CSV), aplicar=False)
        assert not r.agregados and not r.actualizados


def test_la_migracion_corrige_los_productos_copiados(catalogo):
    como_antes(catalogo)
    a, b = crear_establecimiento(catalogo, "Alias A"), crear_establecimiento(catalogo, "Alias B")
    copiar(catalogo, a, 1001, 1003, 1013)
    copiar(catalogo, b, 1013)
    # Un alias propio del establecimiento se conserva; un producto suyo, ajeno al catálogo, no se toca.
    catalogo.execute("update producto set alias = alias || 'el de siempre'::text where establecimiento_id = %s "
                     "and nombre = 'Cletodim'", (a["est"],))
    catalogo.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, alias) "
                     "values (%s, 'Otro', 'herbicida', 'l', '{cleto}')", (b["est"],))
    ctx(catalogo, a["dueno"], a["est"])
    catalogo.execute(MIGRACION.read_text(encoding="utf-8"))
    assert alias(catalogo, 1013, "producto", a["est"]) == ["Select", "cleto 24", "el de siempre"]
    assert alias(catalogo, 1013, "producto", b["est"]) == ["Select", "cleto 24"]
    assert alias(catalogo, 1001, "producto", a["est"])[0] == "Roundup"
    assert "Roundup" not in alias(catalogo, 1003, "producto", a["est"])
    assert uno(catalogo, "select alias from producto where establecimiento_id = %s and nombre = 'Otro'",
               b["est"]) == ["cleto"]
