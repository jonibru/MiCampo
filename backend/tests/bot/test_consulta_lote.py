"""Consultas por lote en el bot: «¿cuándo arrancó la siembra en el lote 3?», «¿cuándo se fumigó en La Loma?»,
«¿qué se hizo en el lote 5 este mes?» (RB-17, RB-18, RB-25, RNF-16; decisiones del 15/12/2026).

- El historial del bot son las cargas de un lote o de un campo: labores, desmonte y las lluvias del establecimiento.
- Un nombre suelto se busca primero como campo (todos sus lotes) y después como lote.
- Lote ambiguo, inexistente o sin nombrar: el bot lista los lotes numerados y, si el mensaje siguiente elige uno
  («2», «el de La Loma»), responde con ese (pedido del 15/12/2026). Si no, el mensaje sigue su camino.
- Las respuestas no llevan importes (los costos son la consulta de la etapa 3).
"""
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.bot import consultas, textos
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.fechas import ZONA
from micampo.operaciones import campos as c
from micampo.operaciones import desmontes as des
from micampo.operaciones import granos as g
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones.lluvias import cargar_lluvia
from micampo.panel.auth import VerificadorTokens

HOY = date(2026, 12, 3)

ARRANCO = "¿cuándo arrancó la siembra en el lote 3 de La Loma?"
FUMIGO = "¿cuándo se fumigó en La Loma?"
LOTE5 = "¿qué se hizo en el lote 5 este mes?"
LOTE3 = "¿qué se hizo en el lote 3?"
ESTE_LOTE = "¿qué se hizo en este lote?"
LOTE3_LOMA = "pasame un resumen del lote 3 de La Loma"
LOTE3_NOVIEMBRE = "¿qué se hizo en el lote 3 de La Loma en noviembre?"
TODA_LA_LOMA = "¿qué se hizo en La Loma?"
LOTE9 = "¿qué se hizo en el lote 9?"
GUTIERREZ = "¿cuándo se fumigó en el lote de Gutiérrez?"
SANCHEZ = "¿qué se hizo en Sánchez en noviembre?"

ELECCIONES = {
    ARRANCO: {"lote": "lote 3", "campo": "La Loma", "pregunta": "cuando_arranco", "tipo_labor": "siembra"},
    FUMIGO: {"campo": "La Loma", "pregunta": "ultimas", "tipo_labor": "pulverizacion"},
    LOTE5: {"lote": "lote 5", "pregunta": "que_se_hizo", "periodo": "este_mes"},
    LOTE3: {"lote": "lote 3", "pregunta": "que_se_hizo"},
    ESTE_LOTE: {"pregunta": "que_se_hizo", "lote": "este"},
    LOTE3_LOMA: {"lote": "lote 3", "campo": "La Loma", "pregunta": "que_se_hizo"},
    LOTE3_NOVIEMBRE: {"lote": "lote 3", "campo": "La Loma", "pregunta": "que_se_hizo", "periodo": "mes", "mes": 11},
    TODA_LA_LOMA: {"campo": "La Loma", "pregunta": "que_se_hizo"},
    LOTE9: {"lote": "lote 9", "pregunta": "que_se_hizo"},
    GUTIERREZ: {"lote": "lote de Gutiérrez", "pregunta": "ultimas", "tipo_labor": "pulverizacion"},
    SANCHEZ: {"lote": "Sánchez", "pregunta": "que_se_hizo", "periodo": "mes", "mes": 11},
}


def labor(conn, lote, tipo, fecha, ha="10", **kw):
    return lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=fecha, ha=ha,
                                                     **kw))


@pytest.fixture
def est(admin, pool, dolar_actual):
    """La Loma: Lote 3 (siembra 15/11, mosquito con glifosato 20/11, dron 2/12), Lote 5 (fertilización 1/12) y
    Sánchez (desmonte 5/11). Gutiérrez: Lote 3 (siembra 10/11, mosquito 25/11). Lluvias: 12/11 y 1/12."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot lotes")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        loma, gut = c.crear_campo(conn, "La Loma"), c.crear_campo(conn, "Gutiérrez")
        e["loma3"], e["loma5"] = c.crear_lote(conn, loma, "Lote 3", "100"), c.crear_lote(conn, loma, "Lote 5", "50")
        e["sanchez"] = c.crear_lote(conn, loma, "Sánchez", "40", "10")
        e["gut3"] = c.crear_lote(conn, gut, "Lote 3", "80")
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4",
                                 concentracion_pct="66")
        e["siembra"] = labor(conn, e["loma3"], "siembra", date(2026, 11, 15), cultivo_id=soja)
        e["mosquito"] = labor(conn, e["loma3"], "pulverizacion_mosquito", date(2026, 11, 20),
                              insumos=[lab.preparar_insumo(0, glifo, None, "l", "2")])
        e["dron"] = labor(conn, e["loma3"], "pulverizacion_dron", date(2026, 12, 2), contratado=True)
        e["fert"] = labor(conn, e["loma5"], "fertilizacion", date(2026, 12, 1), ha="50")
        e["desmonte"] = des.cargar_desmonte(conn, des.preparar_desmonte(
            hoy=HOY, lote_id=e["sanchez"], fecha=date(2026, 11, 5), ha="5", importe="100", por="ha", moneda="USD"))
        labor(conn, e["gut3"], "siembra", date(2026, 11, 10), cultivo_id=soja)
        e["gut_pulv"] = labor(conn, e["gut3"], "pulverizacion_mosquito", date(2026, 11, 25))
        cargar_lluvia(conn, date(2026, 11, 12), 30, HOY)
        cargar_lluvia(conn, date(2026, 12, 1), 12, HOY)
    return e


class _Consultas(dict):
    """Lo que elige el modelo para cada texto; cada texto que se agrega también se clasifica como consulta (el
    modelo falso tomaría «fumigó» como una carga)."""

    def __init__(self, modelo):
        super().__init__(modelo.consultas)
        self.modelo = modelo

    def __setitem__(self, texto, eleccion):
        super().__setitem__(texto, eleccion)
        self.modelo.clasificaciones[texto] = Clasificacion("consulta")


@pytest.fixture(autouse=True)
def _elecciones(modelo):
    modelo.consultas = _Consultas(modelo)
    for texto, eleccion in ELECCIONES.items():
        modelo.consultas[texto] = {"consulta": "historial", **eleccion}


def preguntar(worker, canal, enviar, tel, texto):
    enviar(tel, texto)
    worker.procesar_todo()
    return canal.ultimo().texto


# Las tres preguntas ---------------------------------------------------------------------------------------------

def test_cuando_arranco_la_siembra(worker, canal, admin, enviar, est, modelo):
    m = enviar(est["tel_dueno"], ARRANCO)
    worker.procesar_todo()
    assert canal.ultimo().texto == ("La siembra en el Lote 3 (La Loma) arrancó el domingo 15/11/2026 "
                                    "(ciclo Soja 2026/27).")
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "consulta_respondida"
    assert sorted(x[0] for x in modelo.llamadas) == ["clasificar", "elegir_consulta"]      # RB-17: no hay carga


def test_cuando_se_fumigo_en_un_campo_con_fecha_y_productos(worker, canal, enviar, est):
    """«La Loma» es un campo: junta sus lotes. Lo de Gutiérrez no aparece."""
    assert preguntar(worker, canal, enviar, est["tel_dueno"], FUMIGO) == (
        "Últimas pulverizaciones en La Loma:\n"
        "- 2/12/2026, Lote 3: Pulverización con dron, 10 ha. Servicio contratado.\n"
        "- 20/11/2026, Lote 3: Pulverización con mosquito, 10 ha. Servicio propio. Glifosato 66%: 2 l/ha.")


def test_que_se_hizo_en_un_lote_este_mes_con_las_lluvias(worker, canal, enviar, est):
    """Las lluvias son del establecimiento (RF-35): entran en el historial de cualquier lote."""
    assert preguntar(worker, canal, enviar, est["tel_dueno"], LOTE5) == (
        "En el Lote 5 (La Loma) este mes (del 1/12 al 3/12):\n"
        "- 1/12/2026: llovieron 12 mm (en el establecimiento).\n"
        "- 1/12/2026: Fertilización, 50 ha. Servicio propio.")


def test_un_nombre_que_es_un_campo_muestra_sus_lotes(worker, canal, enviar, est):
    """«El lote de Gutiérrez»: hay un campo Gutiérrez, así que son sus lotes."""
    assert preguntar(worker, canal, enviar, est["tel_dueno"], GUTIERREZ) == (
        "Últimas pulverizaciones en Gutiérrez:\n- 25/11/2026, Lote 3: Pulverización con mosquito, 10 ha. Servicio propio.")


def test_un_nombre_que_no_es_campo_se_busca_como_lote(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], SANCHEZ) == (
        "En Sánchez (La Loma) en noviembre de 2026 (del 1/11 al 30/11):\n"
        "- 12/11/2026: llovieron 30 mm (en el establecimiento).\n"
        "- 5/11/2026: Desmonte de 5 ha.")


def test_sin_periodo_son_los_ultimos_60_dias(worker, canal, enviar, est, modelo):
    modelo.consultas["¿qué se hizo en el lote 3 de Gutiérrez?"] = {
        "consulta": "historial", "lote": "lote 3", "campo": "Gutiérrez", "pregunta": "que_se_hizo"}
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], "¿qué se hizo en el lote 3 de Gutiérrez?")
    assert texto.startswith("En el Lote 3 (Gutiérrez) en los últimos 60 días (del 5/10 al 3/12):\n")
    assert "- 25/11/2026: Pulverización con mosquito, 10 ha. Servicio propio." in texto
    assert "- 10/11/2026: Siembra, 10 ha. Servicio propio." in texto


def _cosechar(pool, e, lote, *dias):
    """Una cosecha de 20 t por día, vendida, en el ciclo sembrado del lote."""
    ids = []
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        ciclo = conn.execute("select id from ciclo where lote_id = %s and estado <> 'cerrado'", (lote,)).fetchone()[0]
        for dia in dias:
            ids.append(g.cargar_cosecha(conn, g.preparar_cosecha(hoy=HOY, fecha=dia, ciclo_id=ciclo, toneladas="20",
                                                                 destino="directa")))
    return ids


def test_sin_periodo_un_lote_va_desde_su_ultima_cosecha(worker, canal, enviar, est, pool):
    """Pedido de Maxi del 29/12/2026: 60 días o desde la última cosecha, lo más reciente. La cosecha de dos días es una sola."""
    cosechas = _cosechar(pool, est, est["loma3"], date(2026, 11, 28), date(2026, 11, 30))
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3_LOMA)
    assert texto.startswith("En el Lote 3 (La Loma) desde la última cosecha (del 28/11 al 3/12):\n- 2/12/2026: ")
    assert texto.count("Cosecha de 20 t") == 2 and "Siembra" not in texto and "20/11" not in texto
    assert texto.endswith("\nPara ver lo de antes, preguntame por un mes: «¿qué se hizo en el Lote 3 de La Loma en noviembre?».")
    # Con un período dicho, manda el período.
    assert "- 15/11/2026: Siembra" in preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3_NOVIEMBRE)
    # Anulada no cuenta: vuelven los 60 días.
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for id_ in cosechas:
            g.anular_cosecha(conn, id_, "prueba")
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3_LOMA)
    assert "en los últimos 60 días (del 5/10 al 3/12)" in texto and "- 15/11/2026: Siembra" in texto
    assert "lo de antes" not in texto


def test_una_cosecha_de_hace_mas_de_60_dias_no_alarga_el_resumen(worker, canal, enviar, est, admin):
    ciclo = admin.execute("select id from ciclo where lote_id = %s", (est["loma3"],)).fetchone()[0]
    admin.execute("update ciclo set fecha_inicio = '2026-03-01' where id = %s", (ciclo,))
    soja = admin.execute("select cultivo_id from ciclo where id = %s", (ciclo,)).fetchone()[0]
    admin.execute("insert into cosecha (establecimiento_id, ciclo_id, cultivo_id, fecha, kg, destino, creado_por, origen) "
                  "values (%s, %s, %s, '2026-09-01', 1000, 'directa', %s, 'panel')", (est["est"], ciclo, soja, est["dueno"]))
    assert "en los últimos 60 días (del 5/10 al 3/12)" in preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3_LOMA)


def test_un_campo_con_un_lote_cosechado_sigue_con_los_60_dias(worker, canal, enviar, est, pool):
    _cosechar(pool, est, est["loma3"], date(2026, 11, 28))
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], TODA_LA_LOMA)
    assert texto.startswith("En La Loma en los últimos 60 días (del 5/10 al 3/12):\n") and "Siembra" in texto


def test_las_lluvias_no_tapan_las_labores(worker, canal, enviar, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for dia in range(21, 31):
            cargar_lluvia(conn, date(2026, 11, dia), 5, HOY)
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3_LOMA)
    assert "llovieron" not in texto and texto.endswith("- Lluvias: 92 mm en 12 días.")
    assert "- 15/11/2026: Siembra" in texto and "más en el panel" not in texto


def test_cuando_arranco_sin_esa_labor_en_el_ciclo_abierto(worker, canal, enviar, est, modelo):
    modelo.consultas["¿cuándo arrancó la siembra en el lote 5?"] = {
        "consulta": "historial", "lote": "lote 5", "pregunta": "cuando_arranco", "tipo_labor": "siembra"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuándo arrancó la siembra en el lote 5?") == \
        "No hay siembra cargada en el ciclo abierto del Lote 5 (La Loma)."


def test_cuando_arranco_sin_decir_la_labor(worker, canal, enviar, est, modelo):
    modelo.consultas["¿cuándo arrancó el lote 5?"] = {"consulta": "historial", "lote": "lote 5",
                                                      "pregunta": "cuando_arranco"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuándo arrancó el lote 5?") == \
        consultas.NO_ENTENDI_LABOR


# Lote ambiguo, sin nombre o inexistente: ayudar a completar la consulta -----------------------------------------

LOTE3_CUAL = ("Hay más de un «lote 3»:\n1. Lote 3 (Gutiérrez)\n2. Lote 3 (La Loma)\n"
              "¿Cuál? Respondé con el número o el nombre.")


def test_lote_ambiguo_lista_los_posibles_numerados(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3) == LOTE3_CUAL


@pytest.mark.parametrize("respuesta", ["2", "el dos", "Lote 3 de La Loma", "el de La Loma"])
def test_se_elige_el_lote_de_la_lista_sin_repetir_la_consulta(worker, canal, enviar, est, modelo, respuesta):
    preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3)
    directo = "¿qué se hizo en el lote 3 de La Loma?"
    modelo.consultas[directo] = {"consulta": "historial", "lote": "lote 3", "campo": "La Loma",
                                 "pregunta": "que_se_hizo"}
    modelo.clasificaciones[directo] = Clasificacion("consulta")
    esperado = preguntar(worker, canal, enviar, est["tel_encargado"], directo)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], respuesta) == esperado
    assert esperado.startswith("En el Lote 3 (La Loma)")


def test_la_eleccion_vale_una_sola_vez(worker, canal, enviar, est, modelo):
    preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3)
    preguntar(worker, canal, enviar, est["tel_dueno"], "1")
    assert not preguntar(worker, canal, enviar, est["tel_dueno"], "2").startswith("En el Lote 3")


def test_otro_mensaje_despues_de_la_lista_sigue_su_camino(worker, canal, enviar, est, modelo):
    """La lista no bloquea: si el mensaje siguiente no elige ninguno, se procesa como siempre."""
    preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], FUMIGO).startswith("Últimas")


def test_una_carga_larga_que_nombra_un_lote_no_es_una_eleccion(worker, canal, enviar, est, modelo):
    preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3)
    texto = "ayer pasamos el disco en todo el lote 3 de la loma"
    modelo.clasificaciones[texto] = Clasificacion("otro")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == textos.FUERA_DE_TEMA


def test_la_lista_vence_a_los_30_minutos(worker, canal, enviar, admin, est, modelo):
    preguntar(worker, canal, enviar, est["tel_dueno"], LOTE3)
    admin.execute("update mensaje_bot set borrador = jsonb_set(borrador, '{elegir,preguntado_en}', "
                  "'\"2026-12-03T09:00:00-03:00\"') where borrador ? 'elegir' and usuario_id = %s", (est["dueno"],))
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "2") == textos.FUERA_DE_TEMA


@pytest.mark.parametrize("eleccion", [{"campo": "el campo"}, {}, {"lote": "todos los lotes"},
                                      {"campo": "el establecimiento"}])
def test_sin_nombrar_un_lugar_es_todo_el_establecimiento(worker, canal, enviar, est, modelo, eleccion):
    """Logs del 15/12/2026: «¿qué se hizo esta semana en el campo?», «en el campo en general». Cada línea dice el
    lote con su campo (hay un Lote 3 en cada campo)."""
    texto = "¿qué se hizo esta semana en el campo?"
    modelo.consultas[texto] = {"consulta": "historial", "pregunta": "que_se_hizo", "periodo": "esta_semana",
                               **eleccion}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], texto) == (
        "En el establecimiento esta semana (del 30/11 al 3/12):\n"
        "- 2/12/2026, Lote 3 (La Loma): Pulverización con dron, 10 ha. Servicio contratado.\n"
        "- 1/12/2026: llovieron 12 mm (en el establecimiento).\n"
        "- 1/12/2026, Lote 5 (La Loma): Fertilización, 50 ha. Servicio propio.")


TODOS = ("1. Lote 1 (Campo)\n2. Lote 3 (Gutiérrez)\n3. Lote 3 (La Loma)\n4. Lote 5 (La Loma)\n5. Sánchez (La Loma)\n"
         "¿Cuál? Respondé con el número o el nombre.")


def test_este_lote_sin_nombre_pide_el_lote(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], ESTE_LOTE) == "¿De qué lote?\n" + TODOS
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "Sánchez").startswith("En Sánchez (La Loma)")


def test_un_lote_que_no_existe(worker, canal, enviar, est):
    assert preguntar(worker, canal, enviar, est["tel_dueno"], LOTE9) == (
        "No encontré «lote 9» entre tus lotes ni tus campos. ¿Es alguno de estos?\n" + TODOS)


def test_con_una_carga_esperando_no_queda_esperando_la_eleccion(worker, canal, enviar, est, modelo):
    """Si la consulta llega mientras se confirma una carga, la respuesta es la de antes (pide la consulta completa):
    el «2» siguiente tiene que ir a la carga."""
    carga = "llovieron 20 mm ayer"
    modelo.clasificaciones[carga] = Clasificacion("carga", [FragmentoCarga("lluvia", carga)])
    modelo.extracciones[carga] = {"mm": 20, "fecha_dicha": "ayer"}
    preguntar(worker, canal, enviar, est["tel_dueno"], carga)
    modelo.interpretaciones[LOTE3] = {"accion": "otra_cosa"}
    enviar(est["tel_dueno"], LOTE3)
    worker.procesar_todo()
    textos_enviados = [e.texto for e in canal.enviados[-2:]]
    assert textos_enviados[0].startswith("Hay más de un «lote 3»: Lote 3 (Gutiérrez), Lote 3 (La Loma). Preguntame")


def test_con_un_solo_lote_no_hace_falta_nombrarlo(worker, canal, enviar, admin, modelo):
    solo = crear_establecimiento(admin, "Bot un lote")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (solo["dueno"],)).fetchone()[0]
    assert preguntar(worker, canal, enviar, tel, ESTE_LOTE) == \
        "No hay cargas en el Lote 1 en los últimos 60 días (del 5/10 al 3/12)."


# Anuladas, permisos, aislamiento y mismos datos que el panel ----------------------------------------------------

def test_las_anuladas_no_aparecen(worker, canal, enviar, est, pool):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lab.anular_labor(conn, est["dron"])
    assert preguntar(worker, canal, enviar, est["tel_dueno"], FUMIGO) == (
        "Últimas pulverizaciones en La Loma:\n"
        "- 20/11/2026, Lote 3: Pulverización con mosquito, 10 ha. Servicio propio. Glifosato 66%: 2 l/ha.")


@pytest.mark.parametrize("costos", [False, True])
def test_el_encargado_consulta_igual_y_sin_importes(worker, canal, admin, enviar, est, costos):
    if costos:
        admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    for texto in (ARRANCO, FUMIGO, LOTE5):
        assert preguntar(worker, canal, enviar, est["tel_encargado"], texto) == \
            preguntar(worker, canal, enviar, est["tel_dueno"], texto)
        assert "$" not in canal.ultimo().texto


def test_aislamiento_otro_establecimiento_no_ve_los_lotes(worker, canal, enviar, admin, est):
    otro = crear_establecimiento(admin, "Bot lotes vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    assert preguntar(worker, canal, enviar, tel, ARRANCO) == \
        "No encontré «lote 3 de La Loma» entre tus lotes ni tus campos. Tus lotes: Lote 1."


def test_mismos_datos_que_el_endpoint(worker, canal, admin, pool, enviar, est):
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app) as cliente:
        r = cliente.get(f"/api/lotes/{est['loma5']}/historial", params={"desde": "2026-12-01"},
                        headers=con_cuenta(admin, est["dueno"]))
    assert r.status_code == 200, r.text
    panel = [(x["tipo"], date.fromisoformat(x["fecha"])) for x in r.json()["cargas"]]
    assert panel == [("lluvia", date(2026, 12, 1)), ("labor", date(2026, 12, 1))]
    lineas = preguntar(worker, canal, enviar, est["tel_dueno"], LOTE5).split("\n")[1:]
    assert [(("lluvia" if "llovieron" in l else "labor"), date(2026, 12, 1)) for l in lineas] == panel
    assert all(l.startswith("- 1/12/2026") for l in lineas)


def test_la_ayuda_nombra_las_consultas_por_lote():
    assert "qué se hizo" in textos.AYUDA and "qué se hizo" in consultas.NO_DISPONIBLE


def test_el_modelo_puede_elegir_la_consulta_por_lote():
    """El esquema ofrece la consulta y las mismas preguntas y tipos de labor que entiende el sistema (RB-17)."""
    from micampo.bot import consulta_lote, prompts
    props = prompts.ESQUEMA_CONSULTA["properties"]
    assert "historial" in props["consulta"]["enum"]
    assert set(props["pregunta"]["anyOf"][0]["enum"]) == set(consulta_lote.PREGUNTAS)
    assert set(props["tipo_labor"]["anyOf"][0]["enum"]) == set(consulta_lote.TIPOS)
    assert {"lote", "campo", "pregunta", "tipo_labor"} <= set(prompts.ESQUEMA_CONSULTA["required"])
