"""Puntos de lluvia y promedio del día (RF-35, pedido del 22/12/2026)."""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.autoria import quien_cargo
from micampo.operaciones.lluvias import (anular_lluvia, avisos_lluvia, cargar_lluvia, cargar_mediciones, listar_lluvias,
                                         mm_cargados_el, por_punto, promedio, resumen_lluvia)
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
    assert promedio([(1, D(15)), (2, D(20)), (3, D(40)), (4, D(15))]) == D("22.5")


def test_dos_chaparrones_en_un_punto_se_suman_antes_de_promediar(conn, puntos):
    cargar(conn, puntos, Casa="10", Rivas="20")
    cargar(conn, puntos, Casa="10")
    assert mm_cargados_el(conn, HOY) == D("20.0")
    assert promedio([(1, D(10)), (2, D(20)), (1, D(10))]) == D("20.0")


def test_un_punto_sin_dato_no_cuenta_y_uno_con_cero_si(conn, puntos):
    cargar(conn, puntos, AYER, Casa="10", Rivas="20")
    cargar(conn, puntos, Casa="10", Rivas="20", Estancia="0")
    assert resumen_lluvia(conn, AYER, HOY).dias == [(AYER, D("15.0")), (HOY, D("10.0"))]


def test_sin_puntos_los_mm_del_dia_se_siguen_sumando(conn):
    cargar_lluvia(conn, HOY, "10", HOY)
    cargar_lluvia(conn, HOY, "2.5", HOY)
    assert mm_cargados_el(conn, HOY) == D("12.5")


def test_la_general_es_un_punto_mas(conn, puntos):
    cargar_lluvia(conn, HOY, "20", HOY)
    cargar(conn, puntos, Casa="10")
    assert mm_cargados_el(conn, HOY) == D("15.0")


def test_el_total_es_la_suma_de_los_dias_redondeados(conn, puntos):
    for f in (AYER, HOY):
        cargar(conn, puntos, f, Casa="10", Rivas="10", Estancia="11")     # 10,33…
    r = resumen_lluvia(conn, AYER, HOY)
    assert (r.total_mm, [mm for _, mm in r.dias]) == (D("20.6"), [D("10.3"), D("10.3")])


def test_el_redondeo_es_el_mismo_en_la_base_y_en_la_confirmacion(conn, puntos):
    cargar(conn, puntos, Casa="0.1", Rivas="0.2")                          # 0,15
    assert mm_cargados_el(conn, HOY) == promedio([(1, D("0.1")), (2, D("0.2"))]) == D("0.2")


def test_un_punto_solo_y_el_detalle_por_punto(conn, puntos):
    cargar(conn, puntos, AYER, Rivas="5")
    cargar(conn, puntos, Casa="15", Rivas="20")
    cargar_lluvia(conn, HOY, "1", HOY)
    assert resumen_lluvia(conn, AYER, HOY, puntos["Rivas"]).total_mm == D("25.0")
    assert [(n, mm) for _, n, mm in por_punto(conn, AYER, HOY)] == [("Casa", D(15)), ("Rivas", D(25)), ("General", D(1))]


def test_anular_un_punto_saca_solo_ese_del_promedio(conn, puntos):
    ids = cargar(conn, puntos, Casa="10", Rivas="30")
    anular_lluvia(conn, ids[1])
    assert mm_cargados_el(conn, HOY) == D("10.0")
    assert [x.punto for x in listar_lluvias(conn, HOY, HOY)] == ["Casa"]


def test_quien_cargo_dice_el_punto(conn, puntos):
    cargar(conn, puntos, Casa="10")
    assert any("en Casa" in a.que for a in quien_cargo(conn, HOY, HOY))


def test_avisos(conn, puntos):
    cargar(conn, puntos, Casa="15", Rivas="20")
    assert avisos_lluvia(conn, HOY, puntos["Casa"]) == ["Ojo: ese día ya hay 15 mm cargados en Casa."]
    assert avisos_lluvia(conn, HOY, puntos["Gustavo"]) == []
    assert avisos_lluvia(conn, HOY) == ["Ojo: ese día ya hay 17,5 mm cargados (promedio de los puntos)."]
    cargar_lluvia(conn, HOY, "8", HOY)
    assert avisos_lluvia(conn, HOY, puntos["Gustavo"]) == [
        "Ojo: ese día ya hay 8 mm cargados sin punto, que entran en el promedio."]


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
    assert mm_cargados_el(conn, HOY) == D("10.0")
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
