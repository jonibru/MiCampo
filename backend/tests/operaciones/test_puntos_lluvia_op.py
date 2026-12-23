"""Puntos de lluvia y promedio del día (RF-35, pedido del 22/12/2026)."""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.autoria import quien_cargo
from micampo.operaciones.lluvias import (anular_lluvia, avisos_lluvia, cargar_lluvia, cargar_mediciones, dia_de_lluvia, listar_lluvias,
                                         mm_cargados_el, por_punto, resumen_lluvia)
from micampo.operaciones.puntos_lluvia import (archivar_punto, buscar_punto, crear_punto, es_general, listar_puntos,
                                               renombrar_punto)

HOY = date(2026, 12, 22)
AYER = date(2026, 12, 21)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Puntos op")


@pytest.fixture
def conn(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as c:
        yield c


@pytest.fixture
def puntos(conn):
    return {n: crear_punto(conn, n) for n in ("Casa", "Rivas", "Estancia", "Gustavo")}


def cargar(conn, puntos, fecha=HOY, **mm):
    return cargar_mediciones(conn, fecha, [(puntos.get(n), v) for n, v in mm.items()], HOY)


def test_el_dia_es_el_promedio_de_los_puntos(conn, puntos):
    cargar(conn, puntos, Casa="15", Rivas="20", Estancia="40", Gustavo="15")
    assert mm_cargados_el(conn, HOY) == D("22.5")


def test_dos_chaparrones_en_un_punto_se_suman_antes_de_promediar(conn, puntos):
    cargar(conn, puntos, Casa="10", Rivas="20")
    cargar(conn, puntos, Casa="10")
    assert mm_cargados_el(conn, HOY) == D("10.0")                          # (20 + 20 + 0 + 0) / 4


def test_un_punto_sin_cargar_cuenta_como_cero(conn, puntos):
    cargar(conn, puntos, AYER, Casa="10", Rivas="20")
    cargar(conn, puntos, Casa="10", Rivas="20", Estancia="0", Gustavo="0")
    r = resumen_lluvia(conn, AYER, HOY)
    assert r.dias == [(AYER, D("7.5")), (HOY, D("7.5"))] and r.puntos == {AYER: 4, HOY: 4}
    assert dia_de_lluvia(conn, AYER).sin_dato == ["Estancia", "Gustavo"]


@pytest.fixture
def paso(pool, est):
    """Cada paso en su propia transacción: la hora de carga cambia, como en la vida real."""
    def _paso(hacer):
        with transaccion(pool, est["dueno"], est["est"], "panel") as c:
            return hacer(c)
    return _paso


def test_agregar_o_archivar_un_punto_no_cambia_los_dias_ya_cargados(paso):
    casa, rivas, estancia = (paso(lambda c, n=n: crear_punto(c, n)) for n in ("Casa", "Rivas", "Estancia"))
    paso(lambda c: cargar_lluvia(c, AYER, "30", HOY, casa))
    assert paso(lambda c: mm_cargados_el(c, AYER)) == D("10.0")
    paso(lambda c: crear_punto(c, "Gustavo"))
    paso(lambda c: archivar_punto(c, rivas))
    assert paso(lambda c: mm_cargados_el(c, AYER)) == D("10.0")
    # De acá en más cuentan los que están en uso: Casa, Estancia y Gustavo.
    paso(lambda c: cargar_lluvia(c, HOY, "12", HOY, casa))
    assert paso(lambda c: (mm_cargados_el(c, HOY), dia_de_lluvia(c, HOY).sin_dato)) == (D("4.0"), ["Estancia", "Gustavo"])


def test_una_fecha_vieja_cuenta_los_puntos_de_hoy(paso):
    casa, _ = (paso(lambda c, n=n: crear_punto(c, n)) for n in ("Casa", "Rivas"))
    paso(lambda c: cargar_lluvia(c, date(2026, 10, 1), "30", HOY, casa))
    assert paso(lambda c: mm_cargados_el(c, date(2026, 10, 1))) == D("15.0")


def test_sin_puntos_los_mm_del_dia_se_siguen_sumando(conn):
    cargar_lluvia(conn, HOY, "10", HOY)
    cargar_lluvia(conn, HOY, "2.5", HOY)
    assert mm_cargados_el(conn, HOY) == D("12.5")


def test_la_general_cuenta_en_todos_los_puntos(conn, puntos):
    cargar_lluvia(conn, HOY, "20", HOY)
    assert mm_cargados_el(conn, HOY) == D("20.0")
    assert resumen_lluvia(conn, HOY, HOY, puntos["Rivas"]).total_mm == D("20.0")
    cargar(conn, puntos, Casa="10")                                        # 20 + (10 + 0 + 0 + 0) / 4
    assert mm_cargados_el(conn, HOY) == D("22.5")
    assert resumen_lluvia(conn, HOY, HOY, puntos["Casa"]).total_mm == D("30.0")


@pytest.mark.parametrize("antes, nuevas", [
    ({}, {"Casa": "15", "Rivas": "20"}), ({"Casa": "15"}, {"Rivas": "20"}), ({"Casa": "15"}, {"Casa": "0.1"}),
    ({None: "8"}, {"Casa": "0.1", "Rivas": "0.2"}), ({"Casa": "15"}, {None: "3.3"}), ({None: "1"}, {None: "2"})])
def test_la_confirmacion_dice_lo_mismo_que_queda(conn, puntos, antes, nuevas):
    for n, mm in antes.items():
        cargar_lluvia(conn, HOY, mm, HOY, puntos.get(n))
    previsto = dia_de_lluvia(conn, HOY).con((str(puntos[n]) if n else None, n, D(mm)) for n, mm in nuevas.items())
    for n, mm in nuevas.items():
        cargar_lluvia(conn, HOY, mm, HOY, puntos.get(n))
    hecho = dia_de_lluvia(conn, HOY)
    assert previsto.mm == hecho.mm == mm_cargados_el(conn, HOY)
    assert previsto.contados == hecho.contados and previsto.sin_dato == hecho.sin_dato


def test_el_total_es_la_suma_de_los_dias_redondeados(conn, puntos):
    for f in (AYER, HOY):
        cargar(conn, puntos, f, Casa="10", Rivas="10", Estancia="11", Gustavo="10.1")     # 10,275
    r = resumen_lluvia(conn, AYER, HOY)
    assert (r.total_mm, [mm for _, mm in r.dias]) == (D("20.6"), [D("10.3"), D("10.3")])


def test_un_punto_solo_y_el_detalle_por_punto(conn, puntos):
    cargar(conn, puntos, AYER, Rivas="5")
    cargar(conn, puntos, Casa="15", Rivas="20")
    cargar_lluvia(conn, HOY, "1", HOY)
    assert resumen_lluvia(conn, AYER, HOY, puntos["Rivas"]).dias == [(AYER, D(5)), (HOY, D(21))]
    assert [(n, mm) for _, n, mm in por_punto(conn, AYER, HOY)] == [
        ("Casa", D(16)), ("Estancia", D(1)), ("Gustavo", D(1)), ("Rivas", D(26))]


def test_anular_un_punto_lo_deja_en_cero_y_anular_todo_saca_el_dia(conn, puntos):
    ids = cargar(conn, puntos, Casa="10", Rivas="30")
    anular_lluvia(conn, ids[1])
    assert mm_cargados_el(conn, HOY) == D("2.5")
    assert [x.punto for x in listar_lluvias(conn, HOY, HOY)] == ["Casa"]
    anular_lluvia(conn, ids[0])
    assert mm_cargados_el(conn, HOY) is None


def test_quien_cargo_dice_el_punto(conn, puntos):
    cargar(conn, puntos, Casa="10")
    assert any("en Casa" in a.que for a in quien_cargo(conn, HOY, HOY))


def test_avisos(conn, puntos):
    cargar(conn, puntos, Casa="15", Rivas="20")
    assert avisos_lluvia(conn, HOY, puntos["Casa"]) == ["Ojo: ese día ya hay 15 mm cargados en Casa."]
    assert avisos_lluvia(conn, HOY, puntos["Gustavo"]) == []
    assert avisos_lluvia(conn, HOY) == ["Ojo: ese día ya hay 8,8 mm cargados (promedio de los puntos)."]
    cargar_lluvia(conn, HOY, "8", HOY)
    assert avisos_lluvia(conn, HOY, puntos["Gustavo"]) == [
        "Ojo: ese día ya hay 8 mm de lluvia general, que se suman a todos los puntos."]


@pytest.mark.parametrize("mal, campo", [([], "mediciones"), ([("Casa", "1"), ("Casa", "2")], "mediciones"),
                                        ([("Casa", "1"), ("Rivas", "-2")], "mediciones.1.mm")])
def test_mediciones_que_no_valen_no_guardan_ninguna(conn, puntos, mal, campo):
    with pytest.raises(ErrorValidacion) as e:
        cargar_mediciones(conn, HOY, [(puntos[n], mm) for n, mm in mal], HOY)
    assert e.value.campo == campo
    assert mm_cargados_el(conn, HOY) is None


def test_archivado_no_recibe_lluvias_pero_las_viejas_cuentan(conn, puntos):
    cargar(conn, puntos, Casa="10")
    archivar_punto(conn, puntos["Casa"])
    with pytest.raises(ErrorValidacion, match="archivado"):
        cargar_lluvia(conn, HOY, "5", HOY, puntos["Casa"])
    assert mm_cargados_el(conn, HOY) == D("2.5")
    assert "Casa" not in [p.nombre for p in listar_puntos(conn)]


def test_no_se_usa_un_punto_de_otro_establecimiento(conn, admin):
    otro = crear_establecimiento(admin, "Puntos op vecino")
    ajeno = admin.execute("insert into punto_lluvia (establecimiento_id, nombre) values (%s, 'Rivas') returning id",
                          (otro["est"],)).fetchone()[0]
    with pytest.raises(ErrorValidacion, match="no existe"):
        cargar_lluvia(conn, HOY, "5", HOY, ajeno)
    with pytest.raises(NoExiste):
        renombrar_punto(conn, ajeno, "Mío")
    assert buscar_punto(conn, "Rivas") is None


def test_el_encargado_no_renombra(pool, est):
    with pytest.raises(SinPermiso, match="Solo el dueño"):
        with transaccion(pool, est["encargado"], est["est"], "panel") as c:
            renombrar_punto(c, crear_punto(c, "Casa"), "Otra")


@pytest.mark.parametrize("nombre, error", [("  ", "Falta"), ("General", "general"), ("x" * 61, "60")])
def test_nombres_que_no_valen(conn, nombre, error):
    with pytest.raises(ErrorValidacion, match=error):
        crear_punto(conn, nombre)


def test_nombre_repetido(conn, puntos):
    with pytest.raises(ErrorValidacion, match="Ya hay"):
        crear_punto(conn, "CASA")


@pytest.mark.parametrize("dicho, punto", [("casa", "Casa"), ("la casa", "Casa"), ("en lo de Gustavo", "Gustavo"),
                                          ("ribas", "Rivas"), ("la estansia", "Estancia"), ("casa nueva", None),
                                          ("cosa", None), ("molino", None)])
def test_buscar_un_punto_por_lo_dicho(conn, puntos, dicho, punto):
    hallado = buscar_punto(conn, dicho)
    assert (hallado.nombre if hallado else None) == punto


def test_los_numeros_no_se_confunden(conn):
    crear_punto(conn, "Pluviómetro 1")
    assert buscar_punto(conn, "pluviometro 2") is None
    assert buscar_punto(conn, "pluviometro 1").nombre == "Pluviómetro 1"


def test_en_general_no_es_un_punto():
    assert all(es_general(x) for x in ("general", "el campo", "en todos lados", "todo el establecimiento", "acá"))
    assert not any(es_general(x) for x in ("Casa", "campo de Rivas"))
