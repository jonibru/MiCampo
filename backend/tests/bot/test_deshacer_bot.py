"""Deshacer la última carga por el bot (RB-10, HU-03, RF-13, RN-09).

HU-03: "Tras «deshacer» la carga queda anulada, el stock y los costos se revierten y queda registro". Antes de anular,
el bot muestra qué carga es y espera el Sí. El encargado solo deshace lo suyo.
"""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.deshacer import es_deshacer
from micampo.db import transaccion
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as prod
from micampo.operaciones import valores as val
from micampo.operaciones.lluvias import anular_lluvia

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

LLUVIA = "ayer llovieron 23 mm"
PULVERIZACION = "ayer pulvericé el lote 1, 50 ha, con 2 litros de glifosato"
GASOIL = "hoy compré 5000 litros de gasoil a 2050 pesos el litro"


def telefono(admin, usuario):
    return admin.execute("select telefono_whatsapp from usuario where id = %s", (usuario,)).fetchone()[0]


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1200)
    datos = crear_establecimiento(admin, "Bot deshacer")
    datos["tel_dueno"] = telefono(admin, datos["dueno"])
    datos["tel_encargado"] = telefono(admin, datos["encargado"])
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", "10", "pulverizacion_mosquito")])
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48")
    return datos


@pytest.fixture(autouse=True)
def _frases(modelo):
    base = {"lote": None, "campo": None, "tipo": None, "equipo": None, "fecha_dicha": None, "ha": None,
            "cultivo": None, "contratado": None, "descripcion": None, "costo": None,
            "temporales": None, "insumos": [], "insumos_quitar": []}
    modelo.extracciones.update({
        PULVERIZACION: {**base, "lote": "lote 1", "tipo": "pulverizacion", "fecha_dicha": "ayer", "ha": 50,
                        "insumos": [{"producto": "glifosato", "dosis_ha": 2, "cantidad": None, "unidad": "l"}]},
        GASOIL: {"movimiento": "compra", "litros": 5000, "precio_litro": 2050, "total": None, "moneda": "ARS", "fecha_dicha": "hoy"},
    })


def conversar(worker, canal, enviar, tel, *mensajes):
    for m in mensajes:
        enviar(tel, m)
        worker.procesar_todo()
    return canal.ultimo()


def anulacion(admin, tabla, est):
    """(anulada_por, motivo) de cada carga del establecimiento, en orden."""
    return admin.execute(f"select anulada_por, motivo_anulacion from {tabla} where establecimiento_id = %s "
                         "order by creado_en", (est["est"],)).fetchall()


def stock(admin, producto):
    """El stock es la suma de los movimientos vigentes (RN-32): los de una carga anulada se anulan con ella."""
    return admin.execute("select coalesce((select stock from stock_producto where producto_id = %s), 0)",
                         (producto,)).fetchone()[0]


# HU-03 -----------------------------------------------------------------------------------------------------------

def test_hu03_deshacer_muestra_la_carga_y_la_anula_con_el_si(worker, canal, modelo, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí")
    llamadas = len(modelo.llamadas)

    pedido = enviar(tel, "deshacer")
    worker.procesar_todo()
    assert len(modelo.llamadas) == llamadas                         # reglas fijas, sin el modelo
    pregunta = canal.ultimo()
    assert pregunta.texto == "Tu última carga fue:\n\nLluvia: 23 mm el miércoles 2/12/2026.\n\n¿La anulo?"
    assert pregunta.opciones == ["Sí", "Cancelar"]
    assert anulacion(admin, "lluvia", est) == [(None, None)]        # nada se anula antes del Sí

    conversar(worker, canal, enviar, tel, "Sí")
    assert canal.ultimo().texto == "Listo, anulé la lluvia: 23 mm el miércoles 2/12/2026."
    assert anulacion(admin, "lluvia", est) == [(est["dueno"], "Deshecha por WhatsApp")]
    # Queda registro: la auditoría del cambio, unida al mensaje del pedido (RF-13, RNF-05).
    assert admin.execute("select count(*) from auditoria where tabla = 'lluvia' and accion = 'update' "
                         "and mensaje_id = %s and despues ->> 'anulada_en' is not null", (pedido,)).fetchone()[0] == 1
    assert admin.execute("select estado from mensaje_bot where id = %s", (pedido,)).fetchone()[0] == "ejecutado"
    assert [p for (p,) in admin.execute("select paso from evento_bot where mensaje_id = %s order by creado_en",
                                        (pedido,)).fetchall()] == [
        "recibido", "borrador", "pregunta", "respuesta", "respuesta_usuario", "confirmado", "ejecutado"]


def test_hu03_deshacer_una_labor_devuelve_el_stock_y_saca_el_costo(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, PULVERIZACION, "Sí")
    assert stock(admin, est["glifo"]) == -100
    pregunta = conversar(worker, canal, enviar, tel, "deshacé la última")
    assert pregunta.texto == ("Tu última carga fue:\n\nLabor: Pulverización con mosquito en Lote 1, 50 ha, el miércoles "
                              "2/12/2026.\n\n¿La anulo?")
    conversar(worker, canal, enviar, tel, "si")
    assert canal.ultimo().texto.startswith("Listo, anulé la labor: Pulverización con mosquito en Lote 1")
    assert stock(admin, est["glifo"]) == 0
    assert anulacion(admin, "labor", est) == [(est["dueno"], "Deshecha por WhatsApp")]
    # El costo de la labor anulada no cuenta en el lote.
    assert admin.execute("select coalesce(sum(costo_total_usd), 0) from labor where establecimiento_id = %s "
                         "and anulada_en is null", (est["est"],)).fetchone()[0] == 0


def test_hu03_deshacer_el_gasoil(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, GASOIL, "Sí")
    assert conversar(worker, canal, enviar, tel, "borrá la última carga").texto == (
        "Tu última carga fue:\n\nGasoil: compra de 5.000 litros el jueves 3/12/2026.\n\n¿La anulo?")
    conversar(worker, canal, enviar, tel, "Sí")
    assert anulacion(admin, "combustible", est) == [(est["dueno"], "Deshecha por WhatsApp")]


def test_deshace_la_ultima_y_no_otra(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", GASOIL, "Sí")
    conversar(worker, canal, enviar, tel, "deshacer", "Sí")
    assert anulacion(admin, "lluvia", est) == [(None, None)]
    assert anulacion(admin, "combustible", est) == [(est["dueno"], "Deshecha por WhatsApp")]


def test_cancelar_no_anula_nada(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", "deshacer")
    assert conversar(worker, canal, enviar, tel, "Cancelar").texto == textos.DESHACER_CANCELADO
    assert anulacion(admin, "lluvia", est) == [(None, None)]
    # Un "Sí" después ya no tiene nada que confirmar.
    assert conversar(worker, canal, enviar, tel, "Sí").texto == textos.NADA_PENDIENTE
    assert anulacion(admin, "lluvia", est) == [(None, None)]


def test_otra_respuesta_vuelve_a_preguntar(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", "deshacer")
    respuesta = conversar(worker, canal, enviar, tel, "Corregir")
    assert (respuesta.texto, respuesta.opciones) == (textos.SI_O_CANCELAR, ["Sí", "Cancelar"])
    conversar(worker, canal, enviar, tel, "Sí")
    assert anulacion(admin, "lluvia", est) == [(est["dueno"], "Deshecha por WhatsApp")]


def test_dos_veces_deshacer_no_anula_en_cadena(worker, canal, admin, enviar, est):
    """Deshacer es la última carga, una sola: si ya está anulada, se avisa y no se pasa a la anterior."""
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", GASOIL, "Sí", "deshacer", "Sí")
    assert conversar(worker, canal, enviar, tel, "deshacer").texto == (
        "Tu última carga (Gasoil: compra de 5.000 litros el jueves 3/12/2026) ya está anulada.")
    assert anulacion(admin, "lluvia", est) == [(None, None)]


def test_sin_cargas_no_hay_nada_para_deshacer(worker, canal, modelo, enviar, est):
    assert conversar(worker, canal, enviar, est["tel_dueno"], "deshacer").texto == textos.NADA_PARA_DESHACER
    assert modelo.llamadas == []


def test_una_carga_cancelada_no_cuenta(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", GASOIL, "Cancelar", "deshacer")
    assert canal.ultimo().texto.startswith("Tu última carga fue:\n\nLluvia")


def test_el_si_repetido_anula_una_sola_vez(worker, canal, admin, enviar, est):
    """RB-02: WhatsApp reenvía el "Sí"."""
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", "deshacer")
    enviar(tel, "Sí", id_canal=f"wamid.si-deshacer-{est['est']}")
    enviar(tel, "Sí", id_canal=f"wamid.si-deshacer-{est['est']}")
    worker.procesar_todo()
    assert anulacion(admin, "lluvia", est) == [(est["dueno"], "Deshecha por WhatsApp")]
    assert admin.execute("select count(*) from auditoria where tabla = 'lluvia' and accion = 'update' "
                         "and establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


# Permisos y aislamiento ------------------------------------------------------------------------------------------

def test_el_encargado_solo_deshace_lo_suyo(worker, canal, admin, enviar, est):
    """La última carga del encargado es la suya, aunque el dueño haya cargado algo después; y al revés."""
    conversar(worker, canal, enviar, est["tel_encargado"], LLUVIA, "Sí")
    conversar(worker, canal, enviar, est["tel_dueno"], GASOIL, "Sí")
    assert conversar(worker, canal, enviar, est["tel_encargado"], "deshacer").texto.startswith(
        "Tu última carga fue:\n\nLluvia")
    conversar(worker, canal, enviar, est["tel_encargado"], "Sí")
    assert anulacion(admin, "lluvia", est) == [(est["encargado"], "Deshecha por WhatsApp")]
    assert anulacion(admin, "combustible", est) == [(None, None)]


def test_el_encargado_sin_cargas_propias_no_deshace_las_del_dueno(worker, canal, admin, enviar, est):
    conversar(worker, canal, enviar, est["tel_dueno"], LLUVIA, "Sí")
    assert conversar(worker, canal, enviar, est["tel_encargado"], "deshacer").texto == textos.NADA_PARA_DESHACER
    assert anulacion(admin, "lluvia", est) == [(None, None)]


def test_no_deshace_cargas_de_otro_establecimiento(worker, canal, admin, enviar, est):
    """La misma persona en dos establecimientos: en el segundo no ve ni anula lo cargado en el primero (RNF-16)."""
    otro = crear_establecimiento(admin, "Bot deshacer, otro")
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'encargado')",
                  (est["dueno"], otro["est"]))
    conversar(worker, canal, enviar, est["tel_dueno"], LLUVIA, "Sí")
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (otro["est"], est["dueno"]))
    assert conversar(worker, canal, enviar, est["tel_dueno"], "deshacer").texto == textos.NADA_PARA_DESHACER
    assert anulacion(admin, "lluvia", est) == [(None, None)]


# Casos borde ---------------------------------------------------------------------------------------------------

def test_con_una_carga_esperando_confirmacion_no_adivina(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", GASOIL)
    respuesta = conversar(worker, canal, enviar, tel, "deshacer")
    assert (respuesta.texto, respuesta.opciones) == (textos.DESHACER_CON_PENDIENTE, ["Sí", "Corregir", "Cancelar"])
    assert anulacion(admin, "lluvia", est) == [(None, None)]
    conversar(worker, canal, enviar, tel, "Sí")                    # el Sí sigue siendo para el gasoil
    assert len(anulacion(admin, "combustible", est)) == 1


def test_una_labor_de_un_ciclo_cerrado_no_se_ofrece_deshacer(worker, canal, admin, enviar, est, pool):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, PULVERIZACION, "Sí")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lab.cerrar_lote(conn, est["lote"], date(2026, 12, 3), date(2026, 12, 3))
    respuesta = conversar(worker, canal, enviar, tel, "deshacer")
    assert respuesta.texto.startswith("No puedo anular tu última carga (Labor: Pulverización con mosquito")
    assert respuesta.opciones is None
    assert anulacion(admin, "labor", est) == [(None, None)]
    assert stock(admin, est["glifo"]) == -100


def test_si_la_anularon_desde_el_panel_antes_del_si(worker, canal, admin, enviar, est, pool):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", "deshacer")
    registro = admin.execute("select id from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        anular_lluvia(conn, registro, "desde el panel")
    respuesta = conversar(worker, canal, enviar, tel, "Sí")
    assert respuesta.texto.startswith("No puedo anular tu última carga (Lluvia: 23 mm")
    assert anulacion(admin, "lluvia", est) == [(est["dueno"], "desde el panel")]


def test_el_pedido_de_deshacer_vence_a_los_30_minutos(worker, canal, admin, enviar, est, reloj):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", "deshacer")
    reloj.avanzar(minutes=31)
    conversar(worker, canal, enviar, tel, "Sí")
    assert canal.ultimo().texto == ("Se venció el pedido para deshacer (Lluvia: 23 mm el miércoles 2/12/2026) "
                                    "y no anulé nada.")
    assert anulacion(admin, "lluvia", est) == [(None, None)]


@pytest.mark.parametrize("texto", ["deshacer", "Deshacer", "deshacé", "deshace", "deshacelo", "Deshacela",
                                   "deshacé la última", "deshacer la ultima carga", "deshacé eso por favor",
                                   "me equivoqué, deshacé", "borrá la última", "borrar la última carga",
                                   "anulá lo último", "anular la última carga", "eliminá la última"])
def test_variantes_de_deshacer(texto):
    assert es_deshacer(texto)


@pytest.mark.parametrize("texto", ["anula", "cancelar", "no", "sí", "pasé la rastra para deshacer los terrones",
                                   "borrá la lluvia de ayer", "", None])
def test_lo_que_no_es_deshacer(texto):
    assert not es_deshacer(texto)


def test_la_respuesta_al_pedido_vencido_no_se_toma_como_nueva(worker, canal, admin, enviar, est, reloj):
    tel = est["tel_dueno"]
    conversar(worker, canal, enviar, tel, LLUVIA, "Sí", "deshacer")
    reloj.avanzar(minutes=31)
    conversar(worker, canal, enviar, tel, "Cancelar")
    assert canal.ultimo().texto.startswith("Se venció el pedido para deshacer")
    reloj.avanzar(seconds=10)
    assert conversar(worker, canal, enviar, tel, "Sí").texto == textos.NADA_PENDIENTE
