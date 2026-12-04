"""Operación de lluvias (RF-35, RN-09, RNF-01, RNF-16)."""
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import texto_opcional
from micampo.operaciones.lluvias import (anular_lluvia, cargar_lluvia, listar_lluvias, mm_cargados_el, obtener_lluvia,
                                         resumen_lluvia, validar_lluvia)

HOY = date(2026, 12, 3)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Lluvias")


def test_carga_con_quien_desde_donde_y_auditoria(pool, admin, est):
    with transaccion(pool, est["encargado"], est["est"], "panel") as conn:
        lluvia = cargar_lluvia(conn, date(2026, 12, 2), "12,55", HOY)
    fila = admin.execute("select fecha, mm, creado_por, origen, mensaje_id from lluvia where id = %s", (lluvia,)).fetchone()
    assert fila == (date(2026, 12, 2), Decimal("12.6"), est["encargado"], "panel", None)
    assert admin.execute("select count(*) from auditoria where registro_id = %s and accion = 'insert'",
                         (lluvia,)).fetchone()[0] == 1


@pytest.mark.parametrize("mm, error", [("-1", "negativos"), ("1000.1", "más de 1000"), ("veinte", "número"),
                                       ("NaN", "número"), ("Infinity", "número")])
def test_reglas_de_los_mm(mm, error):
    with pytest.raises(ErrorValidacion, match=error):
        validar_lluvia(HOY, mm, HOY)


def test_no_se_carga_una_lluvia_futura():
    with pytest.raises(ErrorValidacion, match="futura"):
        validar_lluvia(date(2026, 12, 4), 10, HOY)


def test_si_falla_no_queda_nada_escrito(pool, admin, est):
    with pytest.raises(ErrorValidacion):
        with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
            cargar_lluvia(conn, date(2026, 11, 1), 10, HOY)
            cargar_lluvia(conn, date(2026, 11, 2), -5, HOY)
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 0


def test_resumen_y_lo_cargado_por_dia_sin_anuladas(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        cargar_lluvia(conn, date(2026, 12, 1), 10, HOY)
        cargar_lluvia(conn, date(2026, 12, 1), 5.5, HOY)
        anulada = cargar_lluvia(conn, date(2026, 12, 2), 30, HOY)
        cargar_lluvia(conn, date(2026, 11, 30), 7, HOY)
        anular_lluvia(conn, anulada, "repetida")
    with transaccion(pool, est["encargado"], est["est"], "panel") as conn:
        resumen = resumen_lluvia(conn, date(2026, 12, 1), date(2026, 12, 31))
        assert resumen.total_mm == Decimal("15.5")
        assert resumen.dias == [(date(2026, 12, 1), Decimal("15.5"))]
        assert mm_cargados_el(conn, date(2026, 12, 1)) == Decimal("15.5")
        assert mm_cargados_el(conn, date(2026, 12, 2)) is None


def test_anular_dos_veces_avisa(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lluvia = cargar_lluvia(conn, date(2026, 12, 1), 10, HOY)
        anular_lluvia(conn, lluvia)
        with pytest.raises(ErrorValidacion, match="ya está anulada"):
            anular_lluvia(conn, lluvia)


def test_el_encargado_no_anula_lo_del_dueno(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lluvia = cargar_lluvia(conn, date(2026, 12, 1), 10, HOY)
    with pytest.raises(SinPermiso):
        with transaccion(pool, est["encargado"], est["est"], "panel") as conn:
            anular_lluvia(conn, lluvia)


def test_aislamiento_entre_establecimientos(pool, admin, est):
    """RNF-16: un establecimiento no ve, no suma ni anula las lluvias de otro."""
    otro = crear_establecimiento(admin, "Lluvias vecino")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        ajena = cargar_lluvia(conn, date(2026, 12, 1), 80, HOY)
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        assert mm_cargados_el(conn, date(2026, 12, 1)) is None
        assert resumen_lluvia(conn, date(2026, 12, 1), date(2026, 12, 31)).total_mm == 0
        with pytest.raises(NoExiste):
            anular_lluvia(conn, ajena)
    # Un usuario que pide un establecimiento ajeno no carga nada.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with transaccion(pool, est["dueno"], otro["est"], "panel") as conn:
            cargar_lluvia(conn, date(2026, 12, 1), 10, HOY)
    assert admin.execute("select anulada_en is null from lluvia where id = %s", (ajena,)).fetchone()[0]


def test_listar_lluvias_trae_cada_carga_con_quien_la_puede_anular(pool, admin):
    """El panel necesita cada carga con su id; la más nueva primero y sin anuladas (RF-35, RN-09)."""
    otro = crear_establecimiento(admin, "Listar lluvias")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        del_dueno = cargar_lluvia(conn, date(2026, 12, 1), 10, HOY)
        anulada = cargar_lluvia(conn, date(2026, 12, 2), 5, HOY)
        anular_lluvia(conn, anulada, "  ")
        cargar_lluvia(conn, date(2026, 10, 1), 7, HOY)
    with transaccion(pool, otro["encargado"], otro["est"], "bot") as conn:
        del_encargado = cargar_lluvia(conn, date(2026, 12, 3), "2,25", HOY)
    with transaccion(pool, otro["encargado"], otro["est"], "panel") as conn:
        lista = listar_lluvias(conn, date(2026, 11, 3), HOY)
    assert [(l.id, l.mm, l.origen, l.creado_por, l.puede_anular) for l in lista] == [
        (del_encargado, Decimal("2.3"), "bot", otro["encargado"], True),
        (del_dueno, Decimal("10.0"), "panel", otro["dueno"], False),
    ]
    assert lista[1].creado_por_nombre == "Dueño"
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        assert all(l.puede_anular for l in listar_lluvias(conn, date(2026, 11, 3), HOY))
        with pytest.raises(NoExiste):
            obtener_lluvia(conn, anulada)
    # El motivo en blanco quedó nulo, nunca vacío.
    assert admin.execute("select motivo_anulacion from lluvia where id = %s", (anulada,)).fetchone()[0] is None


def test_los_errores_dicen_que_campo_fallo():
    with pytest.raises(ErrorValidacion) as e:
        validar_lluvia(date(2026, 12, 4), 10, HOY)
    assert e.value.campo == "fecha"
    with pytest.raises(ErrorValidacion) as e:
        validar_lluvia(HOY, "-1", HOY)
    assert e.value.campo == "mm"


@pytest.mark.parametrize("valor, esperado", [
    (None, None), ("", None), ("   ", None), ("​", None), ("  ", None), (" repetida ", "repetida"),
])
def test_texto_opcional(valor, esperado):
    assert texto_opcional(valor) == esperado
