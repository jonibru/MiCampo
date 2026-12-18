"""Productos mal transcriptos (RB-28): «randap» ofrece Roundup. Las consonantes de lo dicho contra las del catálogo.

Se revisa contra todo el catálogo base (supabase/catalogo/catalogo_base.csv): que encuentre lo que tiene que
encontrar y, sobre todo, que no ofrezca disparates.
"""
import pathlib

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo import catalogo
from micampo.db import crear_pool, transaccion
from micampo.operaciones import productos as prod
from micampo.operaciones.productos import mismas_consonantes

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

CSV = pathlib.Path(__file__).resolve().parents[3] / "supabase" / "catalogo" / "catalogo_base.csv"
CATALOGO = [f for f in catalogo.leer_csv(CSV) if f["activo"].upper() == "TRUE"]


def textos(fila):
    return [fila["nombre"], *(a.strip() for a in fila["alias"].split(";") if a.strip())]


def ofrecidos(dicho):
    return {f["nombre_visible"] for f in CATALOGO for t in textos(f) if mismas_consonantes(dicho, t)}


@pytest.mark.parametrize("dicho, texto, marca", [
    ("randap", "Roundup Control Max", "Roundup"),
    ("Raundap", "Roundup Control Max", "Roundup"),
    ("round up", "Roundup Control Max", "Roundup"),
    ("randap 54", "Roundup Control Max", "Roundup"),
    ("randap control", "Roundup Control Max", "Roundup Control"),
    ("sencórex", "Sencorex", "Sencorex"),
    ("randap", "Sencorex", None),
    ("randap cipermetrina", "Roundup Control Max", None),       # todo lo dicho tiene que estar, no una parte
    ("glufo", "glifo 66", None),                                  # 3 consonantes no alcanzan: glifo y glufo son otra cosa
    ("max", "Roundup Control Max", None),
    ("central", "Roundup Control Max", None),                     # «Control» no es la marca
    ("maestro", "Amistar", None),                                 # no empieza igual
    ("aeiou", "Opera", None),
    ("", "Opera", None),
])
def test_mismas_consonantes(dicho, texto, marca):
    assert mismas_consonantes(dicho, texto) == marca


@pytest.mark.parametrize("dicho, esperado", [
    ("randap", {"Glifosato 66%", "Glifosato 79%"}), ("raundap", {"Glifosato 66%", "Glifosato 79%"}),
    ("gramozone", set()),
    ("gramoxan", {"Paraquat 27.6%"}), ("banvil", {"Dicamba 57.8%"}), ("galent", {"Haloxifop 54%"}),
    ("lorsbon", {"Clorpirifós"}),
])
def test_marcas_mal_transcriptas_contra_el_catalogo(dicho, esperado):
    assert ofrecidos(dicho) == esperado


# Productos reales que no están en el catálogo base: tienen que crearse nuevos, sin ofrecer otro.
OTROS = ("cipermetrina", "metsulfuron", "picloram", "tordon", "starane", "clorimuron", "misil", "ampligo", "coragen",
         "engeo", "nativo", "folicur", "azoxistrobina", "sphere", "mancozeb", "carbendazim", "fipronil",
         "imidacloprid", "sulfato de amonio", "nitrato de amonio", "uan", "solmix", "cloruro de potasio", "spinosad",
         "deltametrina", "dimetoato", "lufenuron", "tebuconazole", "epoxiconazole", "pyraclostrobin", "saflufenacil",
         "topramezone", "acetoclor", "prometrina", "linuron", "bentazon", "fluroxipir", "clopiralid", "nicosulfuron",
         "heat", "sumilex", "belt", "connect", "intrepid", "tracer", "cruiser", "maxim", "vitavax", "rizobacter",
         "inoculante", "boro", "zinc", "azufre", "gasoil", "agua", "maestro", "muestra", "centro", "central")


@pytest.mark.parametrize("dicho", OTROS)
def test_un_producto_que_no_esta_no_ofrece_un_disparate(dicho):
    assert ofrecidos(dicho) == set()


def test_dentro_del_catalogo_las_consonantes_no_mezclan_productos():
    """Cada palabra de un nombre o alias solo se confunde con la misma palabra, escrita igual o casi (sulfentrazona y
    sulfentrazone), nunca con la de otro principio activo."""
    palabras = {p.lower() for f in CATALOGO for t in textos(f) for p in prod.palabras_para_comparar(t)}
    mezclas = {tuple(sorted((a, b))) for a in palabras for b in palabras if a < b and mismas_consonantes(a, b)}
    assert mezclas == {("curyiom", "curyom"), ("granulada", "granulado"), ("sulfentrazona", "sulfentrazone")}


# Contra la base -------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Consonantes")


def _catalogo(admin, nombre, alias, categoria="herbicida"):
    return admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, alias, "
                         "precio_referencia_usd) values (%s, %s, %s, 'l', %s, 7) returning id",
                         (codigo_libre(admin, categoria), nombre, categoria, alias)).fetchone()[0]


def test_busca_en_el_catalogo_y_en_los_propios_del_establecimiento(pool, admin, est):
    cat = _catalogo(admin, "Zqw sal", ["Vrondexil Max"])
    otro = crear_establecimiento(admin, "Consonantes B")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Trigdalon", categoria="herbicida", unidad="l")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        propio = prod.crear_producto(conn, nombre="Plomdizar", categoria="herbicida", unidad="l")
        assert [(e.catalogo_id, m) for e, m in prod.buscar_por_consonantes(conn, "vrandixol")] == [(cat, "Vrondexil")]
        assert [(e.producto_id, m) for e, m in prod.buscar_por_consonantes(conn, "plamduzer")] == [(propio, "Plomdizar")]
        assert prod.buscar_por_consonantes(conn, "tregdilan") == []        # es de otro establecimiento (RNF-16)


def test_un_producto_del_catalogo_ya_agregado_sale_una_sola_vez(pool, admin, est):
    cat = _catalogo(admin, "Zqy sal", ["Brontegul"])
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        propio = prod.agregar_desde_catalogo(conn, cat)
        encontrados = prod.buscar_por_consonantes(conn, "brantigal")
    assert [(e.producto_id, m) for e, m in encontrados] == [(propio, "Brontegul")]


def test_el_encargado_sin_costos_no_ve_el_precio(pool, admin, est):
    _catalogo(admin, "Zqz sal", ["Drospamel"])
    with transaccion(pool, est["encargado"], est["est"], "bot") as conn:
        (e, _), = prod.buscar_por_consonantes(conn, "draspimol")
    assert e.precio_usd is None                                              # RB-18
