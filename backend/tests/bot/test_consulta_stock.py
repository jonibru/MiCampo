"""Consulta de stock por el bot: «¿cuánto glifosato queda?», «¿qué repuestos hay para el John Deere?»
(HU-12; RB-17, RB-18, RB-26, RB-32, RNF-16).

El modelo solo elige la consulta y el producto; el número sale de listar_productos, la operación de GET /api/productos.
"""
import uuid
from datetime import date, datetime

import pytest
from api.test_panel_lluvias import CLAVE, EMISOR, SECRETO, con_cuenta
from db.helpers import codigo_libre, crear_establecimiento
from fastapi.testclient import TestClient
from micampo.api import crear_app
from micampo.bot import consultas, textos
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.fechas import ZONA
from micampo.operaciones import productos as prod
from micampo.panel.auth import VerificadorTokens

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

STOCK_GLIFO = "¿qué stock hay de glifosato?"
STOCK_ROUNDUP = "¿cuánto roundup queda?"
STOCK_GASOIL = "¿cuánto gasoil queda?"
REPUESTOS_JD = "¿qué repuestos hay para el John Deere?"


def ajustar(admin, est, producto, cantidad):
    """Mueve el stock como un ajuste (alcanza para tener un stock conocido, positivo o negativo)."""
    admin.execute(
        "insert into movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo, motivo, creado_por, "
        "origen) values (%s, %s, %s, %s, 'ajuste', 'prueba', %s, 'panel')",
        (est["est"], producto, date(2026, 12, 1), cantidad, est["dueno"]))


@pytest.fixture
def est(admin, pool):
    datos = crear_establecimiento(admin, "Bot stock")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="66")
        datos["sal"] = prod.crear_producto(conn, nombre="Sal mineral", categoria="otro", unidad="kg", precio_usd="1")
        datos["filtro"] = prod.crear_producto(conn, nombre="Filtro de aceite", categoria="repuesto", unidad="unidad",
                                              precio_usd="30", tipo_repuesto="filtro", modelo="John Deere 5075")
        datos["cubierta"] = prod.crear_producto(conn, nombre="Cubierta trasera", categoria="repuesto",
                                                unidad="unidad", precio_usd="900", tipo_repuesto="cubierta",
                                                modelo="John Deere 5075", rodado="18.4-34")
        datos["otro_filtro"] = prod.crear_producto(conn, nombre="Filtro de aire", categoria="repuesto",
                                                   unidad="unidad", precio_usd="20", tipo_repuesto="filtro",
                                                   modelo="Massey 290")
    ajustar(admin, datos, datos["glifo"], 120)
    ajustar(admin, datos, datos["sal"], 1)
    ajustar(admin, datos, datos["filtro"], 4)
    ajustar(admin, datos, datos["cubierta"], 1)
    return datos


@pytest.fixture(autouse=True)
def _elecciones(modelo):
    modelo.consultas.update({
        STOCK_GLIFO: {"consulta": "stock", "producto": "glifosato"},
        STOCK_ROUNDUP: {"consulta": "stock", "producto": "roundup"},
        STOCK_GASOIL: {"consulta": "stock", "producto": "gasoil"},
        REPUESTOS_JD: {"consulta": "repuestos", "producto": "John Deere"},
    })


def preguntar(worker, canal, enviar, tel, texto):
    enviar(tel, texto)
    worker.procesar_todo()
    return canal.ultimo().texto


# Un producto ----------------------------------------------------------------------------------------------------

def test_stock_de_un_producto(worker, canal, admin, enviar, est, modelo):
    m = enviar(est["tel_dueno"], STOCK_GLIFO)
    worker.procesar_todo()
    assert canal.ultimo().texto == "Stock de Glifosato 66%: 120 l."
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "consulta_respondida"
    # El modelo solo eligió la consulta: ni extracción ni carga (RB-17).
    assert sorted(x[0] for x in modelo.llamadas) == ["clasificar", "elegir_consulta"]
    traza = admin.execute("select detalle from evento_bot where mensaje_id = %s and paso = 'ejecutado'", (m,)).fetchone()[0]
    assert traza["resultado"] == "uno" and traza["stock"] == "120.000"


def test_el_encargado_tambien_consulta_el_stock_y_no_ve_importes(worker, canal, enviar, est):
    """RB-18: el stock es cantidad, no costo: lo ven los dos roles y ninguna respuesta lleva importes."""
    for tel in (est["tel_dueno"], est["tel_encargado"]):
        texto = preguntar(worker, canal, enviar, tel, STOCK_GLIFO)
        assert texto == "Stock de Glifosato 66%: 120 l."
        assert "US$" not in texto and "$" not in texto


def test_el_encargado_con_costos_habilitados_tampoco_ve_importes_en_el_stock(worker, canal, admin, enviar, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert preguntar(worker, canal, enviar, est["tel_encargado"], STOCK_GLIFO) == "Stock de Glifosato 66%: 120 l."


def test_un_producto_sin_stock_dice_cero(worker, canal, admin, enviar, est):
    ajustar(admin, est, est["glifo"], -120)
    assert preguntar(worker, canal, enviar, est["tel_dueno"], STOCK_GLIFO) == "Stock de Glifosato 66%: 0 l."


def test_una_marca_se_muestra_como_equivalencia(worker, canal, admin, enviar, est, pool, modelo):
    s = uuid.uuid4().hex[:6]
    marca = f"zqmarca{s}"
    cod = codigo_libre(admin, "herbicida")
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd, alias) "
                  "values (%s, %s, 'herbicida', 'kg', 7, %s)", (cod, f"Zqgranulado{s}", [marca]))
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        catalogo_id = conn.execute("select id from catalogo_producto where codigo = %s", (cod,)).fetchone()[0]
        propio = prod.agregar_desde_catalogo(conn, catalogo_id)
    ajustar(admin, est, propio, 25)
    modelo_texto = f"¿cuánto {marca} queda?"
    modelo.consultas[modelo_texto] = {"consulta": "stock", "producto": marca}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], modelo_texto) == \
        f"Stock de {marca.capitalize()} (equivale a Zqgranulado{s}): 25 kg."


# Stock negativo (RB-32) -----------------------------------------------------------------------------------------

def test_stock_negativo_se_informa_y_se_avisa_que_hay_que_revisarlo(worker, canal, admin, enviar, est):
    ajustar(admin, est, est["glifo"], -130)
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], STOCK_GLIFO)
    assert texto == ("Stock de Glifosato 66%: -10 l. Está en negativo: conviene revisarlo "
                     "(puede faltar cargar una compra).")


# Varios candidatos y ninguno ------------------------------------------------------------------------------------

GLIFOS_CUAL = ("Tengo varios parecidos a «glifosato»:\n1. Glifosato 66%: 120 l\n2. Glifosato 79%: 5 kg\n"
               "¿Cuál? Respondé con el número o el nombre.")


@pytest.fixture
def dos_glifos(admin, pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        est["glifo79"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="kg",
                                             precio_usd="9", concentracion_pct="79")
    ajustar(admin, est, est["glifo79"], 5)
    return est


def test_varios_parecidos_se_listan_numerados_con_su_stock(worker, canal, admin, enviar, dos_glifos):
    m = enviar(dos_glifos["tel_dueno"], STOCK_GLIFO)
    worker.procesar_todo()
    assert canal.ultimo().texto == GLIFOS_CUAL
    borrador = admin.execute("select borrador from mensaje_bot where id = %s", (m,)).fetchone()[0]
    assert borrador["elegir"]["opciones"] == ["Glifosato 66%", "Glifosato 79%"]
    assert borrador["elegir"]["ids"] == [str(dos_glifos["glifo"]), str(dos_glifos["glifo79"])]


@pytest.mark.parametrize("respuesta, esperado", [
    ("2", "Stock de Glifosato 79%: 5 kg."), ("el dos", "Stock de Glifosato 79%: 5 kg."),
    ("la segunda", "Stock de Glifosato 79%: 5 kg."), ("Glifosato 79%", "Stock de Glifosato 79%: 5 kg."),
    ("el 79", "Stock de Glifosato 79%: 5 kg."), ("1", "Stock de Glifosato 66%: 120 l."),
    ("el de 66", "Stock de Glifosato 66%: 120 l."),
])
def test_se_elige_el_producto_por_numero_nombre_o_palabra(worker, canal, admin, enviar, dos_glifos, modelo,
                                                          respuesta, esperado):
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], STOCK_GLIFO)
    llamadas = len(modelo.llamadas)
    m = enviar(dos_glifos["tel_dueno"], respuesta)
    worker.procesar_todo()
    assert canal.ultimo().texto == esperado
    assert len(modelo.llamadas) == llamadas                   # la elección no pasa por el modelo (RB-17)
    estado, borrador = admin.execute("select estado, borrador from mensaje_bot where id = %s", (m,)).fetchone()
    assert estado == "consulta_respondida" and "respuesta_a" in borrador
    traza = admin.execute("select detalle from evento_bot where mensaje_id = %s and paso = 'borrador'", (m,)).fetchone()[0]
    assert traza["eleccion"]["producto"].startswith("id:") and traza["opcion"] in (1, 2)


def test_la_eleccion_da_el_mismo_numero_que_get_api_productos(worker, canal, admin, pool, enviar, dos_glifos):
    ajustar(admin, dos_glifos, dos_glifos["glifo79"], -7.25)
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app) as cliente:
        r = cliente.get("/api/productos", headers=con_cuenta(admin, dos_glifos["dueno"]))
    panel = {p["producto_id"]: p["stock"] for p in r.json()["productos"]}
    assert panel[str(dos_glifos["glifo79"])] == "-2.250"
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], STOCK_GLIFO)
    assert preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], "2") == (
        "Stock de Glifosato 79%: -2,25 kg. Está en negativo: conviene revisarlo (puede faltar cargar una compra).")


def test_el_encargado_elige_y_no_ve_importes(worker, canal, admin, enviar, dos_glifos):
    """RB-18: la lista y la elección son cantidades, también con los costos habilitados."""
    admin.execute("update establecimiento set visibilidad_encargado = 'todo' where id = %s", (dos_glifos["est"],))
    lista = preguntar(worker, canal, enviar, dos_glifos["tel_encargado"], STOCK_GLIFO)
    elegido = preguntar(worker, canal, enviar, dos_glifos["tel_encargado"], "2")
    assert (lista, elegido) == (GLIFOS_CUAL, "Stock de Glifosato 79%: 5 kg.")
    assert "$" not in lista + elegido


def test_un_mensaje_que_no_es_eleccion_sigue_su_camino(worker, canal, enviar, dos_glifos, modelo):
    """La lista no bloquea (RB-22): otra consulta o una carga se atienden como siempre."""
    tel = dos_glifos["tel_dueno"]
    preguntar(worker, canal, enviar, tel, STOCK_GLIFO)
    assert preguntar(worker, canal, enviar, tel, "¿cuánto llovió este mes?").startswith("No hay lluvias cargadas este mes")
    preguntar(worker, canal, enviar, tel, STOCK_GLIFO)
    enviar(tel, "llovieron 20 mm")
    worker.procesar_todo()
    assert canal.ultimo().opciones == ["Sí", "Corregir", "Cancelar"]    # la carga sigue: pide confirmación


def test_una_respuesta_que_no_es_ninguna_opcion_no_elige(worker, canal, enviar, dos_glifos, modelo):
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], STOCK_GLIFO)
    modelo.clasificaciones["el 3"] = Clasificacion("otro")
    assert preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], "el 3") == textos.FUERA_DE_TEMA


def test_la_eleccion_vale_una_sola_vez(worker, canal, enviar, dos_glifos, modelo):
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], STOCK_GLIFO)
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], "1")
    modelo.clasificaciones["2"] = Clasificacion("otro")
    assert preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], "2") == textos.FUERA_DE_TEMA


def test_la_lista_vence_a_los_30_minutos(worker, canal, admin, enviar, dos_glifos, modelo, reloj):
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], STOCK_GLIFO)
    reloj.avanzar(minutes=31)
    modelo.clasificaciones["2"] = Clasificacion("otro")
    assert preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], "2") == textos.FUERA_DE_TEMA


def test_con_una_carga_sin_confirmar_la_lista_no_queda_esperando(worker, canal, admin, enviar, dos_glifos, modelo):
    """Un borrador por vez (RB-22): con una carga esperando el «Sí», la lista va sin números y pide el nombre."""
    tel = dos_glifos["tel_dueno"]
    preguntar(worker, canal, enviar, tel, "llovieron 20 mm")
    modelo.interpretaciones[STOCK_GLIFO] = {"accion": "otra_cosa"}
    m = enviar(tel, STOCK_GLIFO)
    worker.procesar_todo()
    assert canal.textos(tel)[-2] == ("Tengo varios parecidos a «glifosato»:\n- Glifosato 66%: 120 l\n"
                                     "- Glifosato 79%: 5 kg\nSi querés uno solo, decime el nombre completo, por "
                                     "ejemplo «Glifosato 66%».")
    assert "elegir" not in admin.execute("select borrador from mensaje_bot where id = %s", (m,)).fetchone()[0]


def test_otro_establecimiento_no_elige_de_la_lista_ajena(worker, canal, admin, enviar, dos_glifos, modelo):
    otro = crear_establecimiento(admin, "Bot stock vecino eleccion")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], STOCK_GLIFO)
    modelo.clasificaciones["2"] = Clasificacion("otro")
    assert preguntar(worker, canal, enviar, tel, "2") == textos.FUERA_DE_TEMA


def test_un_id_de_otro_establecimiento_en_la_lista_no_muestra_su_stock(worker, canal, admin, enviar, dos_glifos,
                                                                      pool):
    """Aunque el borrador tuviera el id de un producto ajeno, el stock sale con RLS (RNF-16)."""
    otro = crear_establecimiento(admin, "Bot stock ajeno")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        ajeno = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4",
                                    concentracion_pct="48")
    ajustar(admin, otro, ajeno, 999)
    m = enviar(dos_glifos["tel_dueno"], STOCK_GLIFO)
    worker.procesar_todo()
    admin.execute("update mensaje_bot set borrador = jsonb_set(borrador, '{elegir,ids,1}', to_jsonb(%s::text)) "
                  "where id = %s", (str(ajeno), m))
    assert preguntar(worker, canal, enviar, dos_glifos["tel_dueno"], "2") == "Ese producto ya no está entre tus productos."


def test_un_producto_que_no_existe_se_dice(worker, canal, enviar, est, modelo):
    modelo.consultas["¿cuánto zzzqx queda?"] = {"consulta": "stock", "producto": "zzzqx"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuánto zzzqx queda?") == \
        "No encontré «zzzqx» entre tus productos."


def test_un_producto_solo_del_catalogo_no_es_un_producto_tuyo(worker, canal, admin, enviar, est, modelo):
    """Está en el catálogo, pero el establecimiento no lo tiene: no se inventa un stock."""
    s = uuid.uuid4().hex[:6]
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                  "values (%s, %s, 'herbicida', 'l', 3)", (codigo_libre(admin, "herbicida"), f"Zqsolocat{s}"))
    modelo.consultas["¿cuánto solo?"] = {"consulta": "stock", "producto": f"zqsolocat{s}"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuánto solo?") == \
        f"No encontré «zqsolocat{s}» entre tus productos."


def test_sin_producto_pide_el_producto(worker, canal, enviar, est, modelo):
    modelo.consultas["¿cuánto stock tengo?"] = {"consulta": "stock", "producto": None}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuánto stock tengo?") == consultas.NO_ENTENDI_PRODUCTO


def test_el_gasoil_no_es_stock(worker, canal, enviar, est, modelo):
    """No es un producto: se contesta con lo que queda a favor (RF-45, decisión del 23/12/2026; test_consulta_gasoil)."""
    modelo.clasificaciones[STOCK_GASOIL] = Clasificacion("consulta")
    assert preguntar(worker, canal, enviar, est["tel_dueno"], STOCK_GASOIL) == consultas.SIN_GASOIL


def test_un_repuesto_nombrado_como_producto_tambien_se_encuentra(worker, canal, enviar, est, modelo):
    modelo.consultas["¿cuántos filtros de aceite hay?"] = {"consulta": "stock", "producto": "filtros de aceite"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿cuántos filtros de aceite hay?") == \
        "Stock de los repuestos que coinciden con «filtros de aceite»:\n- Filtro de aceite (John Deere 5075): 4 unidades"


# Repuestos (HU-12) ----------------------------------------------------------------------------------------------

def test_repuestos_de_una_maquina(worker, canal, enviar, est):
    texto = preguntar(worker, canal, enviar, est["tel_dueno"], REPUESTOS_JD)
    assert texto == ("Stock de repuestos para «John Deere»:\n- Cubierta trasera (John Deere 5075, 18.4-34): 1 unidad\n"
                     "- Filtro de aceite (John Deere 5075): 4 unidades")


def test_repuestos_de_otra_maquina_no_mezcla(worker, canal, enviar, est, modelo):
    modelo.consultas["¿qué repuestos hay para el Massey?"] = {"consulta": "repuestos", "producto": "Massey"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿qué repuestos hay para el Massey?") == \
        "Stock de repuestos para «Massey»:\n- Filtro de aire (Massey 290): 0 unidades"


def test_repuestos_sin_coincidencia(worker, canal, enviar, est, modelo):
    modelo.consultas["¿qué repuestos hay para el Fiat?"] = {"consulta": "repuestos", "producto": "Fiat"}
    assert preguntar(worker, canal, enviar, est["tel_dueno"], "¿qué repuestos hay para el Fiat?") == \
        "No tengo repuestos cargados para «Fiat»."


def test_repuestos_sin_maquina_lista_todos(worker, canal, enviar, est, modelo):
    modelo.consultas["¿qué repuestos tengo?"] = {"consulta": "repuestos", "producto": None}
    texto = preguntar(worker, canal, enviar, est["tel_encargado"], "¿qué repuestos tengo?")
    assert texto.startswith("Stock de tus repuestos:\n") and texto.count("\n- ") == 3


def test_repuestos_en_negativo_se_marcan(worker, canal, admin, enviar, est):
    ajustar(admin, est, est["cubierta"], -3)
    assert "Cubierta trasera (John Deere 5075, 18.4-34): -2 unidades (en negativo, revisalo)" in \
        preguntar(worker, canal, enviar, est["tel_dueno"], REPUESTOS_JD)


# Aislamiento (RNF-16) y mismo número que el panel ---------------------------------------------------------------

def test_aislamiento_otro_establecimiento_no_ve_el_stock_ni_los_repuestos(worker, canal, admin, enviar, est):
    otro = crear_establecimiento(admin, "Bot stock vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    assert preguntar(worker, canal, enviar, tel, STOCK_GLIFO) == "No encontré «glifosato» entre tus productos."
    assert preguntar(worker, canal, enviar, tel, REPUESTOS_JD) == "No tengo repuestos cargados para «John Deere»."


def test_mismo_numero_que_get_api_productos(worker, canal, admin, pool, enviar, est):
    ajustar(admin, est, est["glifo"], -7.5)
    verificador = VerificadorTokens(secreto_hs256=SECRETO, clave_publica=CLAVE.public_key(), emisor=EMISOR)
    app = crear_app(pool, canal=None, modelo=None, secreto_app="x", verify_token="x", con_worker=False,
                    verificador=verificador, reloj=lambda: datetime(2026, 12, 3, 10, 0, tzinfo=ZONA))
    with TestClient(app) as cliente:
        r = cliente.get("/api/productos", headers=con_cuenta(admin, est["dueno"]))
    assert r.status_code == 200
    panel = {p["producto_id"]: p["stock"] for p in r.json()["productos"]}
    assert panel[str(est["glifo"])] == "112.500"
    assert preguntar(worker, canal, enviar, est["tel_dueno"], STOCK_GLIFO) == "Stock de Glifosato 66%: 112,5 l."
    assert panel[str(est["filtro"])] == "4.000" and panel[str(est["cubierta"])] == "1.000"


def test_la_ayuda_nombra_lo_que_se_puede_preguntar():
    for palabra in ("stock", "repuestos", "llovió", "gasoil"):
        assert palabra in textos.AYUDA and palabra in consultas.NO_DISPONIBLE
