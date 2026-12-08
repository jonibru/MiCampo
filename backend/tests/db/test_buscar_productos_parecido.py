"""Parecido mínimo en app.buscar_productos (RB-26, RB-28, RF-03).

Un producto sin parecido con lo buscado no se devuelve (el bot usa directo el único resultado), pero el
autocompletado del panel sigue sugiriendo con 2 o 3 letras: el prefijo del nombre o de un alias alcanza.
"""
import uuid
from decimal import Decimal as D

import pytest
from helpers import codigo_libre, crear_establecimiento, ctx, filas, uno
from psycopg.rows import dict_row


@pytest.fixture(autouse=True)
def _catalogo_limpio(catalogo_limpio):
    """El catálogo es global: se borra lo que crean estos tests al terminar el módulo."""


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Parecido")


@pytest.fixture
def cat(admin):
    s = uuid.uuid4().hex[:6]
    ids = {"s": s}
    for clave, nombre, extra in [
        ("glx", f"Zkw{s}ato", {"alias": [f"Qpl Power {s}"], "precio_referencia_usd": D("5.3")}),
        ("glx2", f"Zkw{s}bis", {"precio_referencia_usd": D("6")}),
        ("otro", f"Mnb{s}", {}),
    ]:
        cols = ["codigo", "nombre", "categoria", "unidad", *extra]
        vals = [codigo_libre(admin, "herbicida"), nombre, "herbicida", "l", *extra.values()]
        ids[clave] = uno(admin, f"insert into catalogo_producto ({', '.join(cols)}) "
                                f"values ({', '.join(['%s'] * len(vals))}) returning id", *vals)
    return ids


def buscar(app, texto, categoria=None, limite=50):
    with app.cursor(row_factory=dict_row) as cur:
        return cur.execute("select * from app.buscar_productos(%s, %s, %s)", (texto, categoria, limite)).fetchall()


def ids(res):
    return [r["producto_id"] or r["catalogo_id"] for r in res]


def test_un_texto_sin_parecido_no_devuelve_nada(app, m, cat):
    """RB-26: con 'qwxz' no puede aparecer ningún producto para que el bot no elija uno equivocado."""
    ctx(app, m["dueno"], m["est"])
    assert buscar(app, "qwxz") == []
    assert buscar(app, "qwxz", "herbicida") == []


def test_texto_largo_parecido_encuentra(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    res = buscar(app, f"zkw{cat['s']}ato")
    assert ids(res)[0] == cat["glx"] and res[0]["similitud"] >= 0.3


def test_prefijo_corto_encuentra_aunque_la_similitud_sea_baja(app, m, cat):
    """RF-03: el panel autocompleta con 2 letras."""
    ctx(app, m["dueno"], m["est"])
    res = buscar(app, "zk")
    por_id = {i: r for i, r in zip(ids(res), res)}
    assert cat["glx"] in por_id and cat["glx2"] in por_id
    assert por_id[cat["glx"]]["similitud"] < 0.3
    assert cat["otro"] not in por_id
    # También con mayúsculas y acentos (se normaliza igual que el nombre).
    assert cat["glx"] in ids(buscar(app, "ZK"))


def test_prefijo_de_una_palabra_del_nombre(app, m, cat):
    """Contenido como palabra al inicio: 'power' encuentra el alias 'Qpl Power xxx'."""
    ctx(app, m["dueno"], m["est"])
    assert cat["glx"] in ids(buscar(app, "pow"))
    assert cat["glx"] not in ids(buscar(app, "ower"))  # a mitad de palabra no cuenta


def test_un_alias_sigue_encontrando(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    res = buscar(app, f"Qpl Power {cat['s']}")
    assert ids(res)[0] == cat["glx"] and res[0]["similitud"] == 1
    assert cat["glx"] in ids(buscar(app, "qp"))  # prefijo del alias


def test_propio_y_catalogo_con_prefijo_igual_y_parecido_bajo(app, m, cat):
    """Un producto propio y uno de catálogo con el mismo prefijo entran; el propio va antes (orden conservado)."""
    ctx(app, m["dueno"], m["est"])
    propio = uno(app, "select app.producto_desde_catalogo(%s)", cat["glx"])
    res = buscar(app, "zk")
    lista = ids(res)
    assert propio in lista and cat["glx2"] in lista and cat["glx"] not in lista  # el de catálogo ya copiado se oculta
    assert res[lista.index(propio)]["origen"] == "propio"
    # mismo puntaje: el propio antes que el catálogo
    a, b = res[lista.index(propio)], res[lista.index(cat["glx2"])]
    if a["similitud"] == b["similitud"]:
        assert lista.index(propio) < lista.index(cat["glx2"])


def test_orden_y_limite_no_cambian(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    res = buscar(app, "zk")
    claves = [(-r["similitud"], r["origen"] != "propio", r["nombre"]) for r in res]
    assert claves == sorted(claves)
    assert len(buscar(app, "zk", None, 1)) == 1
    assert len(buscar(app, "zk", None, 0)) == 1  # el mínimo sigue siendo 1
    assert len(buscar(app, "zk", None, 2)) == 2


def test_la_categoria_sigue_filtrando(app, m, cat):
    ctx(app, m["dueno"], m["est"])
    assert buscar(app, "zk", "fungicida") == []
    assert cat["glx"] in ids(buscar(app, "zk", "herbicida"))


def test_el_precio_sigue_oculto_para_el_encargado_sin_costos(app, admin, m, cat):
    """RB-18, RB-26: la lista va sin precios si carga un encargado sin los costos habilitados."""
    ctx(app, m["encargado"], m["est"])
    res = {i: r for i, r in zip(ids(buscar(app, "zk")), buscar(app, "zk"))}
    assert res[cat["glx"]]["precio_usd"] is None and res[cat["glx2"]]["precio_usd"] is None
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (m["est"],))
    res = {r["catalogo_id"]: r["precio_usd"] for r in buscar(app, "zk")}
    assert res[cat["glx"]] == D("5.3") and res[cat["glx2"]] == D("6")
    ctx(app, m["dueno"], m["est"])
    assert {r["catalogo_id"]: r["precio_usd"] for r in buscar(app, "zk")}[cat["glx"]] == D("5.3")


def test_un_propio_de_otro_establecimiento_no_aparece(app, admin, m, cat):
    """Aislamiento: el producto propio de A no se ve desde B, aunque coincida el prefijo."""
    otro = crear_establecimiento(admin, "Parecido B")
    ctx(app, m["dueno"], m["est"])
    propio = uno(app, "select app.producto_desde_catalogo(%s)", cat["glx"])
    ctx(app, otro["dueno"], otro["est"])
    res = buscar(app, "zk")
    assert propio not in ids(res) and cat["glx"] in ids(res)
