"""Descarga automática y carga a mano del tipo de cambio (RF-21, RN-16, RN-01)."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from base_prueba import conninfo
from helpers import uno
from micampo import tipo_cambio as tc
from micampo.tipo_cambio import CotizacionInvalida, SinCotizacion, actualizar, cargar_manual, leer_respuesta_dolarapi

ZONA = tc.ZONA
# Fechas lejanas: así estas cotizaciones son las últimas y no chocan con las que cargan otros tests.
AHORA = datetime(2031, 3, 14, 14, 55, tzinfo=ZONA)  # viernes, 5 minutos antes del cierre


def a_las(hora, minuto=0, dia=14):
    return datetime(2031, 3, dia, hora, minuto, tzinfo=ZONA)


class FuenteFalsa:
    def __init__(self, momento, valor):
        self.dato = (momento, valor)

    def ultima(self):
        return self.dato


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


def respuesta(venta=1621, fecha="2026-12-04T16:00:00.000Z", **extra):
    return json.dumps({"moneda": "USD", "casa": "mayorista", "nombre": "Mayorista", "compra": 1612, "venta": venta,
                       "fechaActualizacion": fecha, **extra})


def actual(conn):
    return conn.execute("select valor, fuente from app.tipo_cambio_actual()").fetchone()


def test_guarda_la_cotizacion_del_momento_como_automatica(admin_tx):
    res = actualizar(admin_tx, FuenteFalsa(a_las(14, 50), Decimal("1702")), AHORA)
    assert (res.momento, res.valor, res.nueva) == (a_las(14, 50), Decimal("1702.0000"), True)
    assert actual(admin_tx) == (Decimal("1702"), "automatico")
    assert uno(admin_tx, "select (fecha_hora at time zone 'America/Argentina/Buenos_Aires')::text from tipo_cambio "
                         "where valor = 1702") == "2031-03-14 14:50:00"


def test_la_de_la_tarde_reemplaza_a_la_de_la_manana(admin_tx):
    """Las dos corridas del día: la de las 14:55 trae la del momento y pasa a ser la actual."""
    actualizar(admin_tx, FuenteFalsa(a_las(10, 3), Decimal("1700")), a_las(10, 5))
    actualizar(admin_tx, FuenteFalsa(a_las(14, 50), Decimal("1702")), AHORA)
    assert actual(admin_tx) == (Decimal("1702"), "automatico")
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 2


def test_correrla_de_mas_no_duplica(admin_tx):
    """Un feriado o un lunes temprano la fuente sigue dando la del último día hábil, que ya estaba."""
    fuente = FuenteFalsa(a_las(15, 0, dia=13), Decimal("1702"))
    actualizar(admin_tx, fuente, AHORA)
    res = actualizar(admin_tx, fuente, AHORA + timedelta(days=3))
    assert res.nueva is False
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 1


def test_con_fecha_futura_no_se_carga(admin_tx):
    with pytest.raises(CotizacionInvalida, match="fecha futura"):
        actualizar(admin_tx, FuenteFalsa(AHORA + timedelta(hours=2), Decimal("1702")), AHORA)
    actualizar(admin_tx, FuenteFalsa(AHORA + timedelta(minutes=30), Decimal("1702")), AHORA)  # relojes apenas corridos


def test_si_la_ultima_es_muy_vieja_avisa_y_no_carga(admin_tx):
    with pytest.raises(SinCotizacion, match="03/03/2031"):
        actualizar(admin_tx, FuenteFalsa(a_las(15, 0, dia=3), Decimal("1700")), AHORA)
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 0


@pytest.mark.parametrize("malo", [Decimal("0"), Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), "abc"])
def test_una_cotizacion_invalida_no_se_carga(admin_tx, malo):
    with pytest.raises(CotizacionInvalida):
        actualizar(admin_tx, FuenteFalsa(a_las(14, 50), malo), AHORA)
    assert uno(admin_tx, "select count(*) from tipo_cambio where fecha_hora >= '2031-03-01'") == 0


def test_carga_manual_es_la_actual_desde_que_se_carga(admin_tx):
    actualizar(admin_tx, FuenteFalsa(a_las(15, 0, dia=13), Decimal("1700")), AHORA)
    valor = cargar_manual(admin_tx, "1710,5", a_las(10))
    assert valor == Decimal("1710.5")
    assert actual(admin_tx) == (Decimal("1710.5"), "manual")


def test_una_descargada_posterior_reemplaza_a_la_manual(admin_tx):
    cargar_manual(admin_tx, Decimal("1710"), a_las(10))
    actualizar(admin_tx, FuenteFalsa(a_las(15, 0, dia=13), Decimal("1700")), AHORA)
    assert actual(admin_tx) == (Decimal("1710"), "manual")         # la descargada es de antes: sigue la manual
    actualizar(admin_tx, FuenteFalsa(a_las(14, 50), Decimal("1702")), AHORA)
    assert actual(admin_tx) == (Decimal("1702"), "automatico")


@pytest.mark.parametrize("malo", ["0", "-5", "nan", "inf", "mil"])
def test_carga_manual_invalida(admin_tx, malo):
    with pytest.raises(CotizacionInvalida):
        cargar_manual(admin_tx, malo, a_las(10))


def test_la_carga_queda_en_la_auditoria(admin_tx):
    actualizar(admin_tx, FuenteFalsa(a_las(14, 50), Decimal("1702")), AHORA)
    assert uno(admin_tx, "select count(*) from auditoria where tabla = 'tipo_cambio' and accion = 'insert' "
                         "and despues ->> 'valor' = '1702.0000' and establecimiento_id is null") == 1


def test_el_backend_no_puede_cargar_tipo_de_cambio(app):
    with pytest.raises(Exception, match="permission denied|permiso denegado"):
        app.execute("insert into tipo_cambio (fecha_hora, valor, fuente) values (now(), 1, 'manual')")


def test_las_cargas_en_pesos_usan_la_descargada(admin_tx):
    """Lo descargado es el tipo de cambio actual, el que toman las cargas en pesos de cualquier fecha (RN-16)."""
    actualizar(admin_tx, FuenteFalsa(a_las(14, 50), Decimal("1702")), AHORA)
    for fecha in (date(2020, 1, 1), AHORA.date()):
        assert admin_tx.execute("select valor, fuente from app.tipo_cambio_vigente(%s)", (fecha,)).fetchone() == (
            Decimal("1702"), "automatico")


# Respuesta de DolarApi -----------------------------------------------------------------------------------------

def test_lee_la_respuesta_de_dolarapi():
    """El valor de venta, con la hora de actualización pasada a Argentina."""
    assert leer_respuesta_dolarapi(respuesta(1621.5)) == (datetime(2026, 12, 4, 13, 0, tzinfo=ZONA),
                                                          Decimal("1621.5000"))


@pytest.mark.parametrize("cuerpo", [
    "no es json",
    "[]",
    json.dumps({"error": "algo"}),
    respuesta(casa="oficial"),
    respuesta(moneda="EUR"),
    respuesta(venta=None),
    respuesta(venta=True),
    respuesta(venta=0),
    respuesta(venta=-3),
    respuesta(venta="mil"),
    respuesta(fecha="04/12/2026"),
    respuesta(fecha="2026-12-04T13:00:00"),          # sin zona horaria
    respuesta(fecha=None),
])
def test_respuesta_de_dolarapi_inesperada(cuerpo):
    with pytest.raises(CotizacionInvalida):
        leer_respuesta_dolarapi(cuerpo)


# Línea de comandos ---------------------------------------------------------------------------------------------

def test_linea_de_comandos_descarga_y_muestra(admin, base_url_admin, capsys):
    momento = datetime.now(ZONA).replace(second=0, microsecond=0) - timedelta(minutes=5)
    fuente = FuenteFalsa(momento, Decimal("1702"))
    try:
        assert tc.main(["--url", base_url_admin], fuente=fuente) == 0
        assert f"Dólar mayorista del {momento:%d/%m/%Y %H:%M}: $ 1.702,00 (cargada)." in capsys.readouterr().out
        assert tc.main(["--url", base_url_admin], fuente=fuente) == 0
        assert "(ya estaba cargada)" in capsys.readouterr().out
    finally:
        admin.execute("delete from tipo_cambio where valor = 1702 and fuente = 'automatico'")


def test_linea_de_comandos_con_respuesta_mala_no_carga(base_url_admin, capsys):
    class Rota:
        def ultima(self):
            raise CotizacionInvalida("formato raro")
    assert tc.main(["--url", base_url_admin], fuente=Rota()) == 1
    assert "No se cargó el tipo de cambio: formato raro" in capsys.readouterr().err


def test_linea_de_comandos_sin_conexion(base_url_admin, capsys):
    class Caida:
        def ultima(self):
            raise OSError("timed out")
    assert tc.main(["--url", base_url_admin], fuente=Caida()) == 1
    assert "No se pudo descargar el tipo de cambio" in capsys.readouterr().err
