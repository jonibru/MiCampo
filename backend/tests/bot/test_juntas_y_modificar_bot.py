"""Decisiones del 17/12/2026, a partir de la prueba del 17/12 en Viento Norte:

- Varias cargas de un mismo mensaje se confirman juntas: "Sí" carga todas, «la 2 …» corrige esa, «la 2 no» la saca,
  "Cancelar" no carga ninguna (reemplaza "confirmar de a una" de HU-21 dentro de un mensaje).
- Corregir o anular por el bot una carga reciente, no solo la última (amplía RB-10): la corregida anula la anterior en
  la misma transacción (RF-13).
- Un costo de servicio dicho en una labor sin decir si fue contratada se pregunta, no traba la carga.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import textos
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import productos as prod
from micampo.operaciones import valores as val

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

TRES_LLUVIAS = "ayer llovieron 15, hoy 3 más y hace 4 días 25"
PULVERIZACION = "hoy pulvericé el lote 1 con 2 litros de glifosato"
DRON = "Che, me equivoqué. En realidad se pulverizó con dron, 10 dólares la hectárea."


def extraccion(**kw):
    base = {"lote": None, "campo": None, "tipo": None, "equipo": None, "fecha_dicha": None, "ha": None,
            "cultivo": None, "contratado": None, "descripcion": None, "costo": None,
            "temporales": None, "insumos": [], "insumos_quitar": []}
    return {**base, **kw}


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1200)
    datos = crear_establecimiento(admin, "Bot juntas")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                 (datos["dueno"],)).fetchone()[0]
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", "10", "pulverizacion_mosquito"),
                                  val.ValorNuevo("pulverizacion", "12", "pulverizacion_dron")])
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48")
    return datos


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.clasificaciones[TRES_LLUVIAS] = Clasificacion("carga", [
        FragmentoCarga("lluvia", "ayer llovieron 15"), FragmentoCarga("lluvia", "hoy 3 más"),
        FragmentoCarga("lluvia", "hace 4 días 25")])
    modelo.extracciones.update({
        PULVERIZACION: extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="hoy",
                                  insumos=[{"producto": "glifosato", "dosis_ha": 2, "unidad": "l"}]),
        DRON: extraccion(equipo="dron", costo={"importe": 10, "por": "ha", "moneda": "USD"}),
    })


def conversar(worker, canal, enviar, tel, *mensajes):
    for m in mensajes:
        enviar(tel, m)
        worker.procesar_todo()
    return canal.ultimo()


def lluvias(admin, est):
    return admin.execute("select fecha, mm from lluvia where establecimiento_id = %s and anulada_en is null "
                         "order by fecha", (est["est"],)).fetchall()


def labores(admin, est):
    return admin.execute(
        "select t.codigo, l.contratado, l.precio_ha_declarado, l.anulada_en is not null from labor l "
        "join tipo_labor t on t.id = l.tipo_labor_id where l.establecimiento_id = %s order by l.creado_en",
        (est["est"],)).fetchall()


def stock(admin, producto):
    """La suma de los movimientos vigentes: los de una carga anulada se anulan con ella."""
    return admin.execute("select coalesce((select stock from stock_producto where producto_id = %s), 0)",
                         (producto,)).fetchone()[0]


# Varias cargas juntas ------------------------------------------------------------------------------------------------

def test_tres_lluvias_en_un_mensaje_se_muestran_juntas_y_un_si_carga_todas(worker, canal, admin, enviar, est):
    r = conversar(worker, canal, enviar, est["tel"], TRES_LLUVIAS)
    assert r.texto == (
        "Entendí 3 cargas. Revisalas:\n\n"
        "1. Lluvia: 15 mm el miércoles 2/12/2026.\n\n"
        "2. Lluvia: 3 mm el jueves 3/12/2026.\n\n"
        "3. Lluvia: 25 mm el domingo 29/11/2026.\n"
        "La fecha la calculé de «hace 4 días»: si no es esa, decime qué día fue.\n\n"
        + textos.CONFIRMAR_GRUPO.format(n=3))
    assert r.opciones == ["Sí, cargar todas", "Corregir", "Cancelar todas"]
    r = conversar(worker, canal, enviar, est["tel"], "Sí, cargar todas")
    assert r.texto == ("Listo, cargué las 3:\n- Lluvia: 15 mm el miércoles 2/12/2026.\n"
                       "- Lluvia: 3 mm el jueves 3/12/2026.\n- Lluvia: 25 mm el domingo 29/11/2026.")
    assert [mm for _, mm in lluvias(admin, est)] == [Decimal("25.0"), Decimal("15.0"), Decimal("3.0")]


def test_la_2_corrige_esa_y_vuelve_a_mostrar_todas(worker, canal, admin, enviar, est):
    conversar(worker, canal, enviar, est["tel"], TRES_LLUVIAS)
    r = conversar(worker, canal, enviar, est["tel"], "la 2 fueron 7 mm")
    assert "2. Lluvia: 7 mm el jueves 3/12/2026." in r.texto and "1. Lluvia: 15 mm" in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert sorted(mm for _, mm in lluvias(admin, est)) == [Decimal("7.0"), Decimal("15.0"), Decimal("25.0")]


def test_corregir_con_el_boton_y_despues_nombrarla(worker, canal, admin, enviar, est):
    conversar(worker, canal, enviar, est["tel"], TRES_LLUVIAS)
    assert conversar(worker, canal, enviar, est["tel"], "Corregir").texto == textos.PEDIR_CORRECCION_GRUPO
    r = conversar(worker, canal, enviar, est["tel"], "la tercera")
    assert r.texto == textos.QUE_CAMBIA.format(k=3, resumen="Lluvia: 25 mm el domingo 29/11/2026")
    r = conversar(worker, canal, enviar, est["tel"], "fue el lunes")
    assert "3. Lluvia: 25 mm el lunes 30/11/2026." in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert date(2026, 11, 30) in [f for f, _ in lluvias(admin, est)]


def test_el_modelo_dice_cual_cuando_no_hay_numero(worker, canal, admin, enviar, est, modelo):
    texto = "la del domingo fue el sábado"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [3]}
    conversar(worker, canal, enviar, est["tel"], TRES_LLUVIAS)
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "3. Lluvia: 25 mm el sábado 28/11/2026." in r.texto
    modo, lista = modelo.listas[-1]
    assert modo == "pendientes" and lista[2] == "Lluvia: 25 mm el domingo 29/11/2026"


def test_el_modelo_no_puede_elegir_una_carga_que_no_esta(worker, canal, admin, enviar, est, modelo):
    texto = "la otra estaba mal"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [7]}
    conversar(worker, canal, enviar, est["tel"], TRES_LLUVIAS)
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto.startswith("No entendí «la otra estaba mal». Te las repito:\n\nEntendí 3 cargas.")
    assert r.opciones == ["Sí, cargar todas", "Corregir", "Cancelar todas"]
    assert lluvias(admin, est) == []


def test_sacar_una_y_cancelar_el_resto(worker, canal, admin, enviar, est):
    conversar(worker, canal, enviar, est["tel"], TRES_LLUVIAS)
    r = conversar(worker, canal, enviar, est["tel"], "sacá la 1")
    assert canal.textos()[-2] == textos.QUITADA.format(k=1)
    assert r.texto.startswith("Entendí 2 cargas. Revisalas:\n\n2. Lluvia: 3 mm")
    assert conversar(worker, canal, enviar, est["tel"], "Cancelar todas").texto == textos.NINGUNA_CARGADA
    assert lluvias(admin, est) == []


def test_lo_que_falta_se_pregunta_antes_de_mostrar_todas(worker, canal, admin, enviar, est, modelo):
    texto = "ayer llovieron 10 y hace unos días otros 20"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("lluvia", "ayer llovieron 10"),
                                                            FragmentoCarga("lluvia", "hace unos días 20")])
    modelo_extraer = modelo.extraer

    def extraer(tipo, t, actual=None, pregunta=None, contexto=None):
        if t == "hace unos días 20":
            modelo.llamadas.append(("extraer", tipo, t, actual))
            return {"mm": 20, "fecha_dicha": "hace unos días"}, modelo._uso()
        return modelo_extraer(tipo, t, actual, pregunta, contexto)
    modelo.extraer = extraer
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto.startswith("Carga 2 de 2. No entendí la fecha «hace unos días».")
    r = conversar(worker, canal, enviar, est["tel"], "el lunes")
    assert r.texto.startswith("Entendí 2 cargas.") and "2. Lluvia: 20 mm el lunes 30/11/2026." in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert len(lluvias(admin, est)) == 2


# Costo dicho sin decir si fue contratada -------------------------------------------------------------------------------

def test_un_costo_sin_contratado_se_pregunta_y_con_no_queda_el_valor_de_referencia(worker, canal, admin, enviar,
                                                                                    est, modelo):
    texto = "hoy pulvericé el lote 1 con el mosquito, el servicio salió 9 dólares la ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", equipo="mosquito",
                                            costo={"importe": 9, "por": "ha", "moneda": "USD"})
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto == textos.COSTO_SIN_CONTRATAR + " Respondé Sí o No."
    r = conversar(worker, canal, enviar, est["tel"], "No")
    assert ("Con equipo propio no uso el costo que dijiste (US$ 9 por ha): va el valor de referencia."
            in r.texto)
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert labores(admin, est) == [("pulverizacion_mosquito", False, None, False)]


def test_un_costo_sin_contratado_con_si_queda_contratada(worker, canal, admin, enviar, est, modelo):
    texto = "hoy pulvericé el lote 1, el servicio salió 9 dólares la ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion",
                                            costo={"importe": 9, "por": "ha", "moneda": "USD"})
    conversar(worker, canal, enviar, est["tel"], texto)
    r = conversar(worker, canal, enviar, est["tel"], "Sí")
    assert "Servicio contratado: US$ 9 por ha." in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert labores(admin, est) == [("pulverizacion_mosquito", True, Decimal("9.0000"), False)]


# Corregir o anular una carga ya hecha ---------------------------------------------------------------------------------

def test_me_equivoque_fue_con_dron_corrige_la_labor_recien_cargada(worker, canal, admin, enviar, est, modelo):
    conversar(worker, canal, enviar, est["tel"], PULVERIZACION, "Sí")
    assert stock(admin, est["glifo"]) == Decimal("-200")
    modelo.elecciones[DRON] = {"accion": "corregir", "cargas": [1]}
    r = conversar(worker, canal, enviar, est["tel"], DRON)
    # Dijo un costo sin decir si fue contratada: se pregunta (antes trababa la carga, 17/12/2026).
    assert r.texto == textos.COSTO_SIN_CONTRATAR + " Respondé Sí o No."
    r = conversar(worker, canal, enviar, est["tel"], "Sí")
    assert r.texto.startswith(textos.CORRIJO_LABOR.format(
        resumen="Pulverización con mosquito en Lote 1, 100 ha, el jueves 3/12/2026")
        + "\n- Labor: Pulverización con mosquito → Pulverización con dron\n"
        "- Cómo se hizo: Servicio propio → Servicio contratado\n- Costo")
    assert "US$ 10" in r.texto
    assert r.texto.endswith(textos.CORRIJO)
    r = conversar(worker, canal, enviar, est["tel"], "Sí")
    assert r.texto == "Listo, corregí la labor: Pulverización con dron en Lote 1, 100 ha, el jueves 3/12/2026."
    assert labores(admin, est) == [("pulverizacion_mosquito", False, None, True),
                                   ("pulverizacion_dron", True, Decimal("10.0000"), False)]
    assert stock(admin, est["glifo"]) == Decimal("-200")          # el stock no se descuenta dos veces
    assert modelo.listas[-1] == ("cargadas", ["Labor: Pulverización con mosquito en Lote 1, 100 ha, el jueves 3/12/2026"])


def test_borra_la_otra_anula_la_que_eligio_el_modelo(worker, canal, admin, enviar, est, modelo):
    conversar(worker, canal, enviar, est["tel"], PULVERIZACION, "Sí", "llovieron 12 mm", "Sí")
    texto = "Creo que cargaste 2 veces la fumigación. Borrá la otra."
    modelo.elecciones[texto] = {"accion": "anular", "cargas": [2]}         # 1 es la lluvia, la más nueva
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto == textos.CONFIRMAR_ANULAR.format(
        resumen="Labor: Pulverización con mosquito en Lote 1, 100 ha, el jueves 3/12/2026")
    assert r.opciones == ["Sí", "Cancelar"]
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert labores(admin, est) == [("pulverizacion_mosquito", False, None, True)]
    assert stock(admin, est["glifo"]) == Decimal("0")
    assert len(lluvias(admin, est)) == 1


def test_si_no_se_sabe_cual_se_pregunta_con_la_lista(worker, canal, admin, enviar, est, modelo):
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí", "anoche llovieron 30 mm", "Sí")
    texto = "me equivoqué en la lluvia, eran 20"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": []}
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto == ("¿Cuál de tus últimas cargas querés corregir?\n1. Lluvia: 30 mm el miércoles 2/12/2026\n"
                       "2. Lluvia: 12 mm el jueves 3/12/2026\n" + textos.RESPONDE_NUMERO)
    r = conversar(worker, canal, enviar, est["tel"], "2")
    assert "Lluvia: 20 mm el jueves 3/12/2026." in r.texto and r.texto.endswith(textos.CORRIJO)
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert sorted(mm for _, mm in lluvias(admin, est)) == [Decimal("20.0"), Decimal("30.0")]


def test_encuentra_la_que_nombra_aunque_haya_mas_de_ocho_mas_nuevas(worker, canal, admin, enviar, est, modelo):
    """Logs del 27/12/2026: la siembra tenía 26 cargas más nuevas y el bot solo miraba las últimas 8."""
    conversar(worker, canal, enviar, est["tel"], PULVERIZACION, "Sí")
    for mm in range(11, 21):
        conversar(worker, canal, enviar, est["tel"], f"llovieron {mm} mm", "Sí")
    texto = "Anulá, me equivoqué, la pulverización del lote 1"
    modelo.elecciones[texto] = {"accion": "anular", "cargas": [11]}
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert len(modelo.listas[-1][1]) == 11
    assert r.texto == textos.CONFIRMAR_ANULAR.format(
        resumen="Labor: Pulverización con mosquito en Lote 1, 100 ha, el jueves 3/12/2026")
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert labores(admin, est) == [("pulverizacion_mosquito", False, None, True)]


def test_si_pueden_ser_varias_pregunta_solo_con_esas(worker, canal, admin, enviar, est, modelo):
    for mm in (11, 12, 13):
        conversar(worker, canal, enviar, est["tel"], f"llovieron {mm} mm", "Sí")
    texto = "me equivoqué en una lluvia, eran 20"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1, 3]}
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto == ("¿Cuál de tus últimas cargas querés corregir?\n1. Lluvia: 13 mm el jueves 3/12/2026\n"
                       "2. Lluvia: 11 mm el jueves 3/12/2026\n" + textos.RESPONDE_NUMERO)
    conversar(worker, canal, enviar, est["tel"], "2", "Sí")
    assert sorted(mm for _, mm in lluvias(admin, est)) == [Decimal("12.0"), Decimal("13.0"), Decimal("20.0")]


def test_la_misma_lista_no_se_repite(worker, canal, admin, enviar, est, modelo):
    for mm in range(11, 21):
        conversar(worker, canal, enviar, est["tel"], f"llovieron {mm} mm", "Sí")
    r = conversar(worker, canal, enviar, est["tel"], "me equivoqué en la siembra")
    assert r.texto.startswith("¿Cuál de tus últimas cargas") and "\n8. " in r.texto and "\n9. " not in r.texto
    r = conversar(worker, canal, enviar, est["tel"], "me equivoqué en la siembra del lote 2")
    assert r.texto == textos.NO_ENCUENTRO_LA_CARGA.format(dias=7)
    assert admin.execute("select count(*) from mensaje_bot where establecimiento_id = %s "
                         "and estado = 'esperando_confirmacion'", (est["est"],)).fetchone()[0] == 0
    assert len(lluvias(admin, est)) == 10


@pytest.mark.parametrize("respuesta", ["Cancelar modificación.", "cancelá la corrección", "No, cancelar los cambios"])
def test_cancelar_la_modificacion_con_otras_palabras(worker, canal, admin, enviar, est, modelo, respuesta):
    """Logs del 27/12/2026: contestó «No te puedo responder eso»."""
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí", "me equivoqué en algo")
    assert conversar(worker, canal, enviar, est["tel"], respuesta).texto == textos.NADA_CAMBIADO
    assert len(lluvias(admin, est)) == 1


def test_cancelar_la_eleccion_no_cambia_nada(worker, canal, admin, enviar, est, modelo):
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí")
    texto = "me equivoqué en algo"
    modelo.elecciones[texto] = {"accion": "no_se_sabe", "cargas": []}
    conversar(worker, canal, enviar, est["tel"], texto)
    assert conversar(worker, canal, enviar, est["tel"], "Cancelar").texto == textos.NADA_CAMBIADO
    assert len(lluvias(admin, est)) == 1


def test_sin_cargas_recientes_no_hay_nada_para_corregir(worker, canal, enviar, est):
    r = conversar(worker, canal, enviar, est["tel"], "me equivoqué en la lluvia")
    assert r.texto == textos.NADA_PARA_MODIFICAR.format(dias=7)


def test_corregir_con_una_carga_esperando_pide_terminar_esa_primero(worker, canal, admin, enviar, est, modelo):
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí", "anoche llovieron 30 mm")
    texto = "che, cargaste mal la anterior"
    modelo.interpretaciones[texto] = {"accion": "otra_cosa"}
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    conversar(worker, canal, enviar, est["tel"], texto)
    assert canal.textos()[-2:] == [textos.MODIFICAR_CON_PENDIENTE,
                                   "Lluvia: 30 mm el miércoles 2/12/2026.\n" + textos.LA_CARGO]
    assert canal.ultimo().opciones == ["Sí", "Corregir", "Cancelar"]
