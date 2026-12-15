"""Lotes dichos como se dicen en el campo (logs del 15/12/2026): «el lote del molino de la casa» es el Lote molino
del Campo Casa; «la casa» es el Campo Casa. Se busca con reglas fijas, solo en el establecimiento (RN-09)."""
import pytest
from db.helpers import crear_establecimiento
from micampo.bot import consulta_lote
from micampo.bot.cargas.labor import Labor
from micampo.db import transaccion
from micampo.operaciones import campos as c


@pytest.fixture
def est(admin, pool):
    e = crear_establecimiento(admin, "Bot lugares")
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        c.renombrar_campo(conn, e["campo"], "Campo Sanchez")
        casa = c.crear_campo(conn, "Campo Casa")
        e["frente"] = c.crear_lote(conn, casa, "Lote frente", "77")
        e["molino"] = c.crear_lote(conn, casa, "Lote molino", "110")
    return e


@pytest.mark.parametrize("lote, campo", [
    ("del molino de la casa", None),
    ("el lote del molino de la casa", None),
    ("Lote molino de Campo Casa", None),
    ("Lote molino", "la casa"),
    ("Lote molino", "Campo Casa"),
    ("molino", "del campo Casa"),
    ("Molino", None),
])
def test_el_lote_del_molino_de_la_casa(pool, est, lote, campo):
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        lugar = consulta_lote.resolver_lugar(conn, lote, campo)
    assert not isinstance(lugar, str), lugar
    assert lugar.lote_ids == [est["molino"]]


@pytest.mark.parametrize("campo", ["la casa", "Casa", "campo casa", "el campo de la casa"])
def test_el_campo_dicho_con_articulos(pool, est, campo):
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        lugar = consulta_lote.resolver_lugar(conn, None, campo)
    assert lugar.es_campo and set(lugar.lote_ids) == {est["frente"], est["molino"]}


@pytest.mark.parametrize("dicho", ["este", "este lote", "ese lote"])
def test_este_lote_sin_nombre_no_se_adivina(pool, est, dicho):
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        lugar = consulta_lote.resolver_lugar(conn, dicho, None)
    assert lugar.sin_elegir == consulta_lote.FALTA_LOTE                  # no se adivina: se ofrece la lista
    assert [n for n, _ in lugar.opciones] == ["Lote 1 (Campo Sanchez)", "Lote frente (Campo Casa)",
                                              "Lote molino (Campo Casa)"]


def test_la_carga_de_una_labor_tambien_lo_encuentra(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        from micampo.operaciones.campos import listar_campos
        lotes = [(l, k.nombre) for k in listar_campos(conn) for l in k.lotes]
    assert [l.id for l in Labor._buscar_lote(lotes, "del molino de la casa", None)] == [est["molino"]]
    assert [l.id for l in Labor._buscar_lote(lotes, "Lote molino", "la casa")] == [est["molino"]]
    assert [l.id for l in Labor._buscar_lote(lotes, "frente", "de la Casa")] == [est["frente"]]
