"""Descarga automática y carga a mano del tipo de cambio (RF-21, RN-16, RN-01)."""
import json
from datetime import date, datetime
from decimal import Decimal

import pytest
from base_prueba import conninfo
from helpers import uno
from micampo import tipo_cambio as tc
from micampo.tipo_cambio import CotizacionInvalida, SinCotizacion, actualizar, cargar_manual, leer_respuesta_bcra

ZONA = tc.ZONA
# Fechas lejanas: así estas cotizaciones son las últimas y no chocan con las que cargan otros tests.
HOY = date(2031, 3, 14)  # viernes


class FuenteFalsa:
    def __init__(self, cotizaciones):
        self.datos = cotizaciones
        self.pedidos = []

    def cotizaciones(self, desde, hasta):
        self.pedidos.append((desde, hasta))
        return list(self.datos)


@pytest.fixture
def admin_tx(admin):
    """Cada test trabaja dentro de una transacción que se revierte."""
    admin.autocommit = False
    admin.execute("savepoint inicio")  # con la transacción abierta, las de actualizar() son savepoints
    yield admin
    admin.rollback()
    admin.autocommit = True


@pytest.fixture
def base_url_admin(base_de_prueba):
    return conninfo(base_de_prueba)


def vigente(conn, fecha):
    return conn.execute("select valor, fuente from app.tipo_cambio_vigente(%s)", (fecha,)).fetchone()


def respuesta_bcra(*dias):
    return json.dumps({"status": 200, "results": [
        {"fecha": f, "detalle": [{"codigoMoneda": "USD", "descripcion": "DOLAR E.E.U.U.", "tipoPase": 0.0,
                                  "tipoCotizacion": v}]} for f, v in dias]})


def actual(conn):
    return conn.execute("select valor, fuente from app.tipo_cambio_actual()").fetchone()


def test_guarda_solo_la_ultima_cotizacion_como_automatica(admin_tx):
    fuente = FuenteFalsa([(date(2031, 3, 13), Decimal("1700.5")), (date(2031, 3, 14), Decimal("1702"))])
    res = actualizar(admin_tx, fuente, HOY)
    assert (res.fecha, res.valor, res.nueva) == (HOY, Decimal("1702.0000"), True)
    assert actual(admin_tx) == (Decimal("1702"), "automatico")
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 1
    # Se guarda en el día de la cotización, hora de Argentina (15 h), sin correrse de fecha.
    assert uno(admin_tx, "select (fecha_hora at time zone 'America/Argentina/Buenos_Aires')::text from tipo_cambio "
                         "where valor = 1702") == "2031-03-14 15:00:00"


def test_pide_los_ultimos_dias_para_encontrar_la_ultima_publicada(admin_tx):
    fuente = FuenteFalsa([(date(2031, 3, 13), Decimal("1700"))])  # un lunes: la última es la del viernes
    res = actualizar(admin_tx, fuente, HOY)
    assert fuente.pedidos == [(date(2031, 3, 4), HOY)]
    assert (res.fecha, res.nueva) == (date(2031, 3, 13), True)


def test_correrla_de_mas_no_duplica(admin_tx):
    fuente = FuenteFalsa([(HOY, Decimal("1702"))])
    actualizar(admin_tx, fuente, HOY)
    res = actualizar(admin_tx, fuente, HOY)
    assert res.nueva is False
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 1


def test_ignora_lo_que_cae_fuera_del_rango_pedido(admin_tx):
    res = actualizar(admin_tx, FuenteFalsa([(date(2031, 3, 15), Decimal("1800")), (HOY, Decimal("1702"))]), HOY)
    assert (res.fecha, res.valor) == (HOY, Decimal("1702.0000"))


def test_sin_cotizaciones_en_los_ultimos_dias_avisa(admin_tx):
    with pytest.raises(SinCotizacion):
        actualizar(admin_tx, FuenteFalsa([]), HOY)


@pytest.mark.parametrize("malo", [Decimal("0"), Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), "abc"])
def test_una_cotizacion_invalida_no_se_carga(admin_tx, malo):
    with pytest.raises(CotizacionInvalida):
        actualizar(admin_tx, FuenteFalsa([(date(2031, 3, 13), Decimal("1700")), (HOY, malo)]), HOY)
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 0


def test_carga_manual_es_la_actual_desde_que_se_carga(admin_tx):
    actualizar(admin_tx, FuenteFalsa([(date(2031, 3, 13), Decimal("1700"))]), HOY)
    valor = cargar_manual(admin_tx, "1710,5", datetime(2031, 3, 14, 10, 0, tzinfo=ZONA))
    assert valor == Decimal("1710.5")
    assert actual(admin_tx) == (Decimal("1710.5"), "manual")


def test_la_del_bcra_de_un_dia_posterior_reemplaza_a_la_manual(admin_tx):
    cargar_manual(admin_tx, Decimal("1710"), datetime(2031, 3, 14, 10, 0, tzinfo=ZONA))
    actualizar(admin_tx, FuenteFalsa([(date(2031, 3, 13), Decimal("1700"))]), HOY)
    assert actual(admin_tx) == (Decimal("1710"), "manual")         # la del BCRA es de antes: sigue la manual
    actualizar(admin_tx, FuenteFalsa([(HOY, Decimal("1702"))]), HOY)
    assert actual(admin_tx) == (Decimal("1702"), "automatico")


@pytest.mark.parametrize("malo", ["0", "-5", "nan", "inf", "mil"])
def test_carga_manual_invalida(admin_tx, malo):
    with pytest.raises(CotizacionInvalida):
        cargar_manual(admin_tx, malo, datetime(2031, 3, 14, 10, 0, tzinfo=ZONA))


def test_la_carga_queda_en_la_auditoria(admin_tx):
    actualizar(admin_tx, FuenteFalsa([(HOY, Decimal("1702"))]), HOY)
    assert uno(admin_tx, "select count(*) from auditoria where tabla = 'tipo_cambio' and accion = 'insert' "
                         "and despues ->> 'valor' = '1702.0000' and establecimiento_id is null") == 1


def test_el_backend_no_puede_cargar_tipo_de_cambio(app):
    with pytest.raises(Exception, match="permission denied|permiso denegado"):
        app.execute("insert into tipo_cambio (fecha_hora, valor, fuente) values (now(), 1, 'manual')")


def test_las_cargas_en_pesos_usan_la_descargada(admin_tx):
    """Lo descargado es el tipo de cambio actual, el que toman las cargas en pesos de cualquier fecha (RN-16)."""
    actualizar(admin_tx, FuenteFalsa([(HOY, Decimal("1702"))]), HOY)
    for fecha in (date(2020, 1, 1), HOY):
        assert admin_tx.execute("select valor, fuente from app.tipo_cambio_vigente(%s)", (fecha,)).fetchone() == (
            Decimal("1702"), "automatico")


# Respuesta del BCRA -------------------------------------------------------------------------------------------

def test_lee_la_respuesta_del_bcra():
    cuerpo = respuesta_bcra(("2026-12-04", 1621.0), ("2026-12-03", 1618.25))
    assert leer_respuesta_bcra(cuerpo) == [(date(2026, 12, 4), Decimal("1621.0000")),
                                           (date(2026, 12, 3), Decimal("1618.2500"))]


def test_respuesta_sin_dias():
    assert leer_respuesta_bcra(json.dumps({"status": 200, "results": []})) == []


@pytest.mark.parametrize("cuerpo", [
    "no es json",
    json.dumps({"status": 400, "errorMessages": ["algo"]}),
    json.dumps({"results": [{"fecha": "04/12/2026", "detalle": [{"codigoMoneda": "USD", "tipoCotizacion": 1}]}]}),
    json.dumps({"results": [{"fecha": "2026-12-04", "detalle": []}]}),
    json.dumps({"results": [{"fecha": "2026-12-04", "detalle": [{"codigoMoneda": "USD"}]}]}),
    respuesta_bcra(("2026-12-04", 0)),
    respuesta_bcra(("2026-12-04", -3)),
    respuesta_bcra(("2026-12-04", 1621), ("2026-12-04", 1622)),
])
def test_respuesta_del_bcra_inesperada(cuerpo):
    with pytest.raises(CotizacionInvalida):
        leer_respuesta_bcra(cuerpo)


# Línea de comandos ---------------------------------------------------------------------------------------------

def test_linea_de_comandos_descarga_y_muestra(admin, base_url_admin, capsys):
    hoy = datetime.now(ZONA).date()
    fuente = FuenteFalsa([(hoy, Decimal("1702"))])
    try:
        assert tc.main(["--url", base_url_admin], fuente=fuente) == 0
        assert f"Última cotización oficial: {hoy:%d/%m/%Y}, $ 1.702,00 (cargada)." in capsys.readouterr().out
        assert tc.main(["--url", base_url_admin], fuente=fuente) == 0
        assert "(ya estaba cargada)" in capsys.readouterr().out
    finally:
        admin.execute("delete from tipo_cambio where valor = 1702 and fuente = 'automatico'")


def test_linea_de_comandos_con_respuesta_mala_no_carga(base_url_admin, capsys):
    class Rota:
        def cotizaciones(self, desde, hasta):
            raise CotizacionInvalida("formato raro")
    assert tc.main(["--url", base_url_admin], fuente=Rota()) == 1
    assert "No se cargó el tipo de cambio: formato raro" in capsys.readouterr().err


def test_linea_de_comandos_sin_conexion(base_url_admin, capsys):
    class Caida:
        def cotizaciones(self, desde, hasta):
            raise OSError("timed out")
    assert tc.main(["--url", base_url_admin], fuente=Caida()) == 1
    assert "No se pudo descargar el tipo de cambio" in capsys.readouterr().err
