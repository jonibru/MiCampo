"""Pedidos del 21/12/2026: varios lotes en un mensaje («el lote 4 y 5 de Sánchez», «todo el campo de Kusmac»), notas de
la siembra, «misma dosis que el lote 5», un campo con un solo lote y las labores de un mismo mensaje.

RB-05, RB-08, RB-09, RB-18, RN-02, RN-09, RN-13; RF-08; RNF-01, RNF-16.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento, labor_vieja_con_temporales
from micampo.bot.cargas.labor import Labor, _campos_llamados
from micampo.bot.formato import formatear
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as prod
from micampo.operaciones import valores as val
from micampo.operaciones.ordenes import DatosOrden, InsumoOrden, cargar_orden

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

GLIFO = {"producto": "glifosato", "dosis_ha": 2, "unidad": "l"}


def extraccion(**kw):
    return {"lote": None, "campo": None, "tipo": None, "equipo": None, "fecha_dicha": None, "ha": None, "cultivo": None,
            "distancia_surcos_cm": None, "contratado": None, "descripcion": None, "costo": None, "temporales": None,
            "insumos": [], "insumos_quitar": [], **kw}


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1200)
    e = crear_establecimiento(admin, "Bot varios lotes")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    admin.execute("delete from lote where id = %s", (e["lote"],))
    admin.execute("delete from campo where id = %s", (e["campo"],))
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        for campo, lotes in {"Campo Sanchez": [("Lote 3", 30), ("Lote 4", 100), ("Lote 5", 50)],
                             "Kusmac": [("Lote 4", 40), ("Cloris viejo", 75)], "Bambi": [("Las 110", 110)]}.items():
            id_campo = c.crear_campo(conn, campo)
            for nombre, ha in lotes:
                e[f"{campo}/{nombre}"] = c.crear_lote(conn, id_campo, nombre, str(ha))
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", "10", "pulverizacion_mosquito"),
                                  val.ValorNuevo("servicio_labor", "45", "siembra")])
        e["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4",
                                         concentracion_pct="48")
    return e


@pytest.fixture
def decir(worker, canal, enviar, est, modelo):
    """Un mensaje con lo que extrae el modelo (si es una labor o una corrección). Devuelve la respuesta del bot."""
    def _decir(texto, quien="dueno", **extraido):
        if extraido:
            modelo.extracciones[texto] = extraccion(**extraido)
            modelo.clasificaciones.setdefault(texto, Clasificacion("carga", [FragmentoCarga("labor", texto)]))
        enviar(est["tel_" + quien], texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _decir


def labores(admin, est):
    return admin.execute(
        "select t.codigo, k.nombre, o.nombre, l.ha, l.costo_total_usd from labor l join tipo_labor t on t.id = l.tipo_labor_id "
        "join lote o on o.id = l.lote_id join campo k on k.id = o.campo_id "
        "where l.establecimiento_id = %s and l.anulada_en is null order by k.nombre, o.nombre", (est["est"],)).fetchall()


def lotes_de(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        return [(l, k.nombre) for k in c.listar_campos(conn) for l in k.lotes]


# Qué lotes son, con reglas fijas ---------------------------------------------------------------------------------

S3, S4, S5 = (f"Campo Sanchez/Lote {n}" for n in (3, 4, 5))
K4, CLORIS, BAMBI = "Kusmac/Lote 4", "Kusmac/Cloris viejo", "Bambi/Las 110"


@pytest.mark.parametrize("dicho, campo, esperados", [
    ("lote 4 y 5", "Sánchez", {S4, S5}),
    ("4 y 5 de Sánchez", None, {S4, S5}),
    ("lotes 3, 4 y 5", "sanchez", {S3, S4, S5}),
    ("Lote 4 y lote 5", "Campo Sanchez", {S4, S5}),
    ("lote 4 de Sánchez y lote 5 de Sánchez", None, {S4, S5}),
    ("del 3 al 5", "Sánchez", {S3, S4, S5}),
    ("4 de Kusmac y 5 de Sánchez", None, {K4, S5}),
    ("Cloris viejo y Las 110", None, {CLORIS, BAMBI}),
    ("todos menos el 4", "Sánchez", {S3, S5}),
    ("todo Sánchez menos el 3 y el 4", None, {S5}),
    ("4 y 4", "Sánchez", {S4}),
])
def test_los_lotes_dichos_juntos(pool, est, dicho, campo, esperados):
    lotes, sin_lote = Labor._varios_lotes(lotes_de(pool, est), dicho, campo)
    assert sin_lote is None and {l.id for l in lotes} == {est[k] for k in esperados}


@pytest.mark.parametrize("dicho, campo, sin_lote", [
    ("4 y 9", "Sánchez", "9"), ("del 3 al 7", "Sánchez", "6"),
    ("4 y 5", None, "4"),                                   # hay un 4 en dos campos: no se adivina
    ("todos menos el 9", "Sánchez", "el 9"),
])
def test_si_un_lote_no_se_sabe_no_se_carga_el_resto_en_silencio(pool, est, dicho, campo, sin_lote):
    assert Labor._varios_lotes(lotes_de(pool, est), dicho, campo) == ([], sin_lote)


def test_un_nombre_con_y_no_se_parte(pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        campo = next(k.id for k in c.listar_campos(conn) if k.nombre == "Bambi")
        c.crear_lote(conn, campo, "Pozo y tanque", "10")
    assert [l.nombre for l in Labor._buscar_lote(lotes_de(pool, est), "pozo y tanque", None)] == ["Pozo y tanque"]
    assert Labor._varios_lotes(lotes_de(pool, est), "rosa y negro", None) == ([], None)


@pytest.mark.parametrize("dicho", ["Kuzmac", "kusmac", "el campo de Cusmac", "Kusmacs"])
def test_un_campo_escrito_como_suena(dicho):
    assert _campos_llamados(["Kusmac", "Campo Sanchez", "Bambi"], dicho) == ["Kusmac"]


# Varios lotes, una sola confirmación ------------------------------------------------------------------------------

def test_dos_lotes_en_un_mensaje(decir, admin, est):
    r = decir("ayer sembré soja lote 4 y 5 de Sánchez", lote="lote 4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja",
              fecha_dicha="ayer", distancia_surcos_cm=52, semillas_metro=11)
    assert r.startswith(
        "Entendí 2 cargas. Revisalas:\n\n"
        "Labor: Siembra de Soja en 2 lotes, 150 ha en total, el miércoles 2/12/2026.\n"
        "1. Lote 4 (Campo Sanchez): 100 ha, US$ 4.500.\n"
        "2. Lote 5 (Campo Sanchez): 50 ha, US$ 2.250.\n"
        "Servicio propio.\n"
        "Ciclo: Soja 2026/27.\n"
        "Costo: US$ 6.750 en total (US$ 45 por ha).\n"
        "Ojo: va sin semilla. Decime cuál y cuántos kilos o bolsas por ha.\n"
        "Notas: a 52 cm entre surcos, 11 semillas por metro.\n\n"
        "Si fue un servicio contratado, decime cuánto te cobraron y lo cambio.\n\n¿Las cargo?")
    assert labores(admin, est) == []
    assert decir("Sí").startswith("Listo, cargué las 2:")
    assert labores(admin, est) == [("siembra", "Campo Sanchez", "Lote 4", Decimal(100), Decimal(4500)),
                                   ("siembra", "Campo Sanchez", "Lote 5", Decimal(50), Decimal(2250))]
    assert admin.execute("select distinct notas, distancia_surcos_cm from labor where establecimiento_id = %s",
                         (est["est"],)).fetchall() == [("11 semillas por metro", Decimal("52.0"))]


@pytest.mark.parametrize("extraido", [{"todo_el_campo": True, "campo": "Kuzmac"},
                                      {"todo_el_campo": True, "lote": "Kuzmac"},
                                      {"lote": "todos los lotes", "campo": "Kuzmac", "todo_el_campo": True}])
def test_todo_el_campo(decir, admin, est, extraido):
    r = decir("sembré todo el campo de kuzmac", tipo="siembra", cultivo="soja", fecha_dicha="hoy", **extraido)
    assert "en 2 lotes, 115 ha en total" in r
    decir("Sí")
    assert [f[1:4] for f in labores(admin, est)] == [("Kusmac", "Cloris viejo", Decimal(75)), ("Kusmac", "Lote 4", Decimal(40))]


@pytest.fixture
def con_hectareas(pool, est):
    """Kusmac con lotes que se llaman por sus hectáreas."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        campo = next(k.id for k in c.listar_campos(conn) if k.nombre == "Kusmac")
        for nombre, ha in (("Lote las 31", "31"), ("Lote las 38", "37"), ("Cloris nuevo", "35")):
            c.crear_lote(conn, campo, nombre, ha)


def test_un_lote_dicho_por_sus_hectareas_no_se_saltea(decir, admin, est, con_hectareas):
    """Logs del 28/12/2026: el modelo dejó afuera «31 ha», que es el lote Las 31."""
    r = decir("Se está pulverizando en lote Kusmac, 31 ha, Cloris viejo, Cloris nuevo y 38 ha.", tipo="pulverizacion",
              campo="Kusmac", lote="Cloris viejo, Cloris nuevo y las 38", fecha_dicha="hoy", insumos=[GLIFO])
    assert "en 4 lotes, 178 ha en total" in r and "Lote las 31 (Kusmac): 31 ha" in r
    decir("Sí")
    assert [f[2] for f in labores(admin, est)] == ["Cloris nuevo", "Cloris viejo", "Lote las 31", "Lote las 38"]


@pytest.mark.parametrize("texto, lote, ha", [
    ("hoy fumigué Cloris viejo y Cloris nuevo de Kusmac, 110 ha", "Cloris viejo y Cloris nuevo", None),   # las dos juntas
    ("hoy fumigué Cloris viejo y Cloris nuevo de Kusmac, 31 ha", "Cloris viejo y Cloris nuevo", 31),      # son las ha
    ("hoy fumigué Cloris viejo y Cloris nuevo de Kusmac, menos las 31 ha", "Cloris viejo y Cloris nuevo", None),
])
def test_las_hectareas_que_no_nombran_otro_lote_no_lo_agregan(decir, est, con_hectareas, texto, lote, ha):
    r = decir(texto, tipo="pulverizacion", campo="Kusmac", lote=lote, ha=ha, fecha_dicha="hoy", insumos=[GLIFO])
    assert "Las 31" not in r and "las 31" not in r


def test_un_lote_numerado_de_la_enumeracion_no_se_saltea(decir, est, con_hectareas):
    """Prueba con el modelo real del 28/12/2026: tomó Las 31 y Las 38, y dejó afuera «Lote 4»."""
    r = decir("Se está realizando labor de rolo picador en lote Kusmac, 31 ha, Lote 4 y 38 ha.", tipo="rolo_picador",
              campo="Kusmac", lote="las 31 y las 38", fecha_dicha="hoy")
    assert "en 3 lotes, 108 ha en total" in r and "Lote 4 (Kusmac): 40 ha" in r


@pytest.mark.parametrize("texto", ["hoy fumigué las 31 y las 38 de Kusmac, misma dosis que el lote 4",
                                   "hoy fumigué las 31 y las 38 de Kusmac, menos el lote 4"])
def test_un_lote_numerado_que_no_se_enumera_no_se_agrega(decir, est, con_hectareas, texto):
    r = decir(texto, tipo="pulverizacion", campo="Kusmac", lote="las 31 y las 38", fecha_dicha="hoy", insumos=[GLIFO])
    assert "en 2 lotes" in r and "Lote 4" not in r


def test_todo_el_campo_sin_saber_cual_se_pregunta(decir, admin, est):
    r = decir("sembré soja en todo el campo", tipo="siembra", cultivo="soja", fecha_dicha="hoy", todo_el_campo=True)
    assert r == "¿En todo qué campo fue? Bambi, Campo Sanchez, Kusmac."
    assert "No encontré el campo «Aranda»" in decir("Aranda")
    assert "en 3 lotes, 180 ha en total" in decir("Sánchez")


def test_lo_que_falta_se_pregunta_una_sola_vez(decir, admin, est):
    r = decir("pulvericé el 4 y el 5 de Sánchez con glifosato", lote="4 y 5", campo="Sánchez", tipo="pulverizacion",
              fecha_dicha="hoy", insumos=[{"producto": "glifosato"}])
    assert r.startswith("¿Cuánto Glifosato 48% se usó?")
    r = decir("2 litros por ha")
    assert "- Glifosato 48%: 2 l/ha." in r and r.count("Glifosato") == 1
    decir("Sí")
    assert admin.execute("select sum(cantidad) from movimiento_stock where producto_id = %s", (est["glifo"],)
                         ).fetchone()[0] == Decimal(-300)


def test_si_un_lote_no_se_encuentra_se_pregunta_y_no_se_carga_nada(decir, admin, est):
    r = decir("sembré soja en el 4 y el 9 de Sánchez", lote="4 y 9", campo="Sánchez", tipo="siembra", cultivo="soja",
              fecha_dicha="hoy")
    assert r.startswith("De los lotes que dijiste, no sé cuál es «9».")
    assert "en 2 lotes, 150 ha" in decir("el 4 y el 5", lote="4 y 5", campo="Sánchez")


def test_un_total_para_varios_lotes_no_se_reparte_sin_preguntar(decir, admin, est):
    pedido = dict(lote="4 y 5", campo="Sánchez", tipo="pulverizacion", fecha_dicha="hoy",
                  insumos=[{"producto": "glifosato", "cantidad": 300, "unidad": "l"}])
    r = decir("300 litros de glifosato entre el 4 y el 5", **pedido)
    assert r == "Son 2 lotes, 150 ha en total. ¿Reparto parejo 300 l de Glifosato 48% (2 por ha)? Respondé Sí o No."
    assert decir("No").startswith("Son 2 lotes: decime cuánto fue por ha")
    assert "3 l/ha" in decir("3 litros por ha")
    decir("Cancelar")
    decir("300 litros de glifosato entre el 4 y el 5", **pedido)
    assert "2 l/ha" in decir("Sí")
    assert labores(admin, est) == []                        # ese Sí contestó el reparto, no confirmó


def test_dosis_distintas_en_cada_lote_no_se_suman(decir, admin, est):
    r = decir("2 litros en el 4 y 3 en el 5", lote="4 y 5", campo="Sánchez", tipo="pulverizacion", fecha_dicha="hoy",
              insumos=[GLIFO, {**GLIFO, "dosis_ha": 3}])
    assert r.startswith("Nombraste Glifosato 48% más de una vez y son 2 lotes: no sé cuánto va en cada uno.")


@pytest.mark.parametrize("ha, pregunta", [(150, None), (120, "Dijiste 120 ha y son varios lotes. En Lote 4 (Campo Sanchez):")])
def test_las_ha_dichas_para_varios_lotes(decir, admin, est, ha, pregunta):
    r = decir("sembré 4 y 5", lote="4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy", ha=ha)
    if pregunta:
        assert pregunta in r and r.startswith("Carga 1 de 2.")
        assert "En Lote 5 (Campo Sanchez):" in decir("80")
        r = decir("todo")
        assert "130 ha en total" in r and "1. Lote 4 (Campo Sanchez): 80 ha" in r
    else:
        assert "150 ha en total" in r


def test_una_resiembra_en_varios_lotes_pregunta_las_ha_de_cada_uno(decir, est):
    r = decir("resembré el 4 y el 5", lote="4 y 5", campo="Sánchez", tipo="resiembra", cultivo="soja", fecha_dicha="hoy")
    assert r.startswith("Carga 1 de 2. ¿Cuántas ha se resembraron? Lote 4 (Campo Sanchez) tiene 100")
    assert r != decir("20") and "Resiembra de Soja en 2 lotes, 30 ha en total" in decir("10")


def test_el_cultivo_abierto_se_pregunta_por_lote(decir, admin, est):
    """RN-02: el sí de «¿terminaste de cosechar?» vale para ese lote, no para los otros."""
    decir("sembré girasol en el 5", lote="5", campo="Sánchez", tipo="siembra", cultivo="girasol", fecha_dicha="ayer")
    decir("Sí")
    r = decir("sembré soja en 4 y 5", lote="4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy")
    assert r.startswith("Carga 2 de 2.") and "¿Terminaste de cosechar?" in r
    r = decir("Sí")
    assert r.count("Labor: ") == 2 and r.count("Antes cierro el ciclo de Girasol") == 1      # distintas: cada una completa


def test_una_correccion_sin_decir_cual_vale_para_todos_y_se_lee_una_vez(decir, admin, est, modelo):
    decir("sembré 4 y 5", lote="4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy")
    modelo.elecciones["fue ayer, me confundí"] = {"accion": "corregir", "cargas": []}
    antes = len(modelo.llamadas)
    r = decir("fue ayer, me confundí", fecha_dicha="ayer")
    assert "en 2 lotes, 150 ha en total, el miércoles 2/12/2026" in r
    assert [x[0] for x in modelo.llamadas[antes:]] == ["elegir_cargas", "extraer"]


def test_las_ha_sin_decir_de_que_lote_se_preguntan(decir, est, modelo):
    decir("sembré 4 y 5", lote="4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy")
    modelo.elecciones["eran 40 hectáreas"] = {"accion": "corregir", "cargas": []}
    assert decir("eran 40 hectáreas", ha=40).startswith("Decime cuál y qué cambia.")
    r = decir("la 2 fueron 40", ha=40)
    modelo.extracciones["fueron 40"] = extraccion(ha=40)
    r = decir("la 2 fueron 40")
    assert "140 ha en total" in r and "2. Lote 5 (Campo Sanchez): 40 ha" in r


def test_se_puede_sacar_un_lote(decir, admin, est):
    decir("sembré 3, 4 y 5", lote="3, 4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy")
    assert "en 2 lotes, 80 ha en total" in decir("la 2 no")
    decir("Sí")
    assert [f[2] for f in labores(admin, est)] == ["Lote 3", "Lote 5"]


def test_un_producto_nuevo_en_varios_lotes_se_crea_una_sola_vez(decir, canal, admin, est):
    r = decir("pulvericé 4 y 5 con Zurdazo", lote="4 y 5", campo="Sánchez", tipo="pulverizacion", fecha_dicha="hoy",
              insumos=[{"producto": "Zurdazo", "dosis_ha": 1, "unidad": "l", "categoria": "herbicida"}])
    assert "Producto nuevo" in r
    assert decir("Sí") == "Zurdazo quedó en −150 l. ¿Cargamos la compra?"            # D6
    assert canal.textos()[-2].startswith("Listo, cargué las 2:")
    assert admin.execute("select count(*) from producto where establecimiento_id = %s and nombre = 'Zurdazo'",
                         (est["est"],)).fetchone()[0] == 1


def test_el_encargado_no_ve_costos_en_varios_lotes(decir, est):
    r = decir("sembré 4 y 5", "encargado", lote="4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy")
    assert "en 2 lotes, 150 ha" in r and "US$" not in r


def test_corregir_una_labor_cargada_a_dos_lotes(decir, admin, est, modelo):
    decir("sembré el 4", lote="4", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy")
    decir("Sí")
    modelo.elecciones["me equivoqué, fue en el 4 y el 5"] = {"accion": "corregir", "cargas": [1]}
    modelo.clasificaciones["me equivoqué, fue en el 4 y el 5"] = Clasificacion("modificar")
    r = decir("me equivoqué, fue en el 4 y el 5", lote="4 y 5", campo="Sánchez")
    assert "Lote 4 (Campo Sanchez), 100 ha, el jueves 3/12/2026. Queda como estaba." in r and "Lote 5 (Campo Sanchez), 50 ha" in r
    decir("Sí")
    assert [f[2] for f in labores(admin, est)] == ["Lote 4", "Lote 5"]


def test_el_formato_de_whatsapp_de_varios_lotes(decir, est):
    r = formatear(decir("sembré 4 y 5", lote="4 y 5", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy",
                        semillas_metro=11))
    assert "🌱 *Labor:* Siembra de Soja en 2 lotes" in r and "\n1. Lote 4" in r and "*Notas:* 11 semillas" in r


def test_los_lotes_de_otro_establecimiento_no_se_tocan(decir, admin, est):
    """RNF-16: «todo el campo de Aranda» no encuentra el campo Aranda de otro."""
    otro = crear_establecimiento(admin, "Otro")
    admin.execute("update campo set nombre = 'Aranda' where id = %s", (otro["campo"],))
    r = decir("sembré todo Aranda", tipo="siembra", cultivo="soja", fecha_dicha="hoy", todo_el_campo=True, campo="Aranda")
    assert r == "No encontré el campo «Aranda». ¿En todo qué campo fue? Bambi, Campo Sanchez, Kusmac."


# El lote dicho con el nombre del campo («lote Bambi») -------------------------------------------------------------

@pytest.mark.parametrize("extraido", [{"lote": "lote Bambi"}, {"lote": "Bambi", "campo": "Bambi"}, {"campo": "Bambi"}])
def test_un_campo_con_un_solo_lote(decir, est, extraido):
    r = decir("se sembró lote Bambi", tipo="siembra", cultivo="soja", fecha_dicha="hoy", **extraido)
    assert r.startswith("Labor: Siembra de Soja en Las 110 (Bambi), 110 ha")


def test_un_campo_con_varios_lotes_pregunta_solo_los_suyos(decir, est):
    r = decir("se sembró el lote Kusmac", tipo="siembra", cultivo="soja", fecha_dicha="hoy", lote="lote Kusmac")
    assert r == "¿En qué lote?\n1. Cloris viejo (Kusmac)\n2. Lote 4 (Kusmac)"


# «Misma dosis que el lote 5» ---------------------------------------------------------------------------------------

@pytest.fixture
def fumigado(decir, est):
    decir("pulvericé el 5", lote="5", campo="Sánchez", tipo="pulverizacion", fecha_dicha="ayer", insumos=[GLIFO])
    decir("Sí")


@pytest.mark.parametrize("igual", ["lote 5", "lote 5 de Sánchez", "anterior", "la última"])
def test_misma_dosis_que_otro_lote(decir, admin, est, fumigado, igual):
    r = decir("pulvericé el 4, misma dosis que el lote 5", lote="4", campo="Sánchez", tipo="pulverizacion",
              fecha_dicha="hoy", igual_que=igual)
    assert "Copié los productos y las dosis de: Pulverización con mosquito en Lote 5 (Campo Sanchez), del miércoles" in r
    assert "- Glifosato 48%: 2 l/ha." in r


def test_misma_dosis_con_un_cambio(decir, est, fumigado):
    r = decir("el 4 igual que el 5 pero con 3 litros", lote="4", campo="Sánchez", fecha_dicha="hoy", igual_que="lote 5",
              insumos=[{**GLIFO, "dosis_ha": 3}])
    assert "Pulverización" in r and "- Glifosato 48%: 3 l/ha." in r and r.count("Glifosato") == 1


def test_misma_dosis_sin_de_donde_copiar_se_pregunta(decir, admin, est):
    pedido = dict(lote="4", campo="Sánchez", tipo="pulverizacion", fecha_dicha="hoy", igual_que="lote 5")
    r = decir("el 4 igual que el 5", **pedido)
    assert r == ("No encontré una labor así con productos para copiar. ¿Qué productos se usaron y con qué dosis? Si no "
                 "llevó ninguno, decime «ninguno».")
    r = decir("ninguno")
    assert "Ojo: va sin productos." in r
    decir("Cancelar")
    decir("el 4 igual que el 5", **pedido)
    assert "Glifosato 48%: 2 l/ha" in decir("2 litros de glifosato", insumos=[GLIFO])


def test_misma_dosis_no_copia_una_labor_anulada_ni_de_otro_tipo(decir, admin, est, pool, fumigado):
    r = decir("fertilicé el 4 igual que el 5", lote="4", campo="Sánchez", tipo="fertilizacion", fecha_dicha="hoy",
              igual_que="lote 5")
    assert r.startswith("No encontré una labor así")
    decir("Cancelar")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        lab.anular_labor(conn, admin.execute("select id from labor where establecimiento_id = %s", (est["est"],)
                                             ).fetchone()[0], "prueba")
    assert decir("el 4 igual que el 5", lote="4", campo="Sánchez", tipo="pulverizacion", fecha_dicha="hoy",
                 igual_que="lote 5").startswith("No encontré una labor así")


# Las labores de un mismo mensaje -----------------------------------------------------------------------------------

def test_la_segunda_labor_toma_el_lote_el_dia_y_los_productos_de_la_primera(decir, est, modelo):
    texto = "ayer pulvericé el 5 de Sánchez con glifosato; pasé el disco; y el 4 con lo mismo"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", f) for f in ("uno", "dos", "tres")])
    modelo.extracciones.update({
        "uno": extraccion(lote="5", campo="Sánchez", tipo="pulverizacion", fecha_dicha="ayer", insumos=[GLIFO]),
        "dos": extraccion(tipo="disco"),
        "tres": extraccion(lote="4", campo="Sánchez", tipo="pulverizacion", igual_que="lote 5")})
    r = decir(texto)
    assert "2. Labor: Disco desencontrado en Lote 5 (Campo Sanchez), 50 ha, el miércoles 2/12/2026." in r
    assert "3. Labor: Pulverización con mosquito en Lote 4 (Campo Sanchez), 100 ha, el miércoles 2/12/2026." in r
    assert "- Glifosato 48%: 2 l/ha." in r


# Notas de la siembra ------------------------------------------------------------------------------------------------

def test_las_semillas_por_metro_se_corrigen_y_se_sacan(decir, admin, est):
    siembra = dict(lote="4", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy", semillas_metro=11)
    assert "\nNotas: 11 semillas por metro.\n" in decir("sembré el 4, 11 plantas por metro", **siembra)
    assert "\nNotas: 12,5 semillas por metro.\n" in decir("eran 12 y medio", semillas_metro=12.5)
    assert "Notas" not in decir("sacá las semillas por metro", semillas_metro=0)


@pytest.mark.parametrize("extraido", [{"semillas_metro": None}, {"semillas_metro": 400000}])
def test_sin_semillas_por_metro_no_se_pregunta(decir, admin, est, extraido):
    assert "Notas" not in decir("sembré el 4", lote="4", campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy",
                                **extraido)
    decir("Sí")
    assert admin.execute("select notas from labor where establecimiento_id = %s", (est["est"],)).fetchall() == [(None,)]


# Corregir una ya cargada a varios lotes: el suyo conserva su precio (revisión del 28/12/2026) -----------------------------

def ya_cargada(pool, est, lote, tipo, ha, quien="dueno", **kw):
    with transaccion(pool, est[quien], est["est"], "panel") as conn:
        return lab.guardar_labor(conn, lab.DatosLabor(est[lote], tipo, date(2026, 12, 1), Decimal(ha), **kw)).labor.id


def corregir(modelo, texto, **extraido):
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = extraccion(todo_el_lote=True, **extraido)
    return texto


def referencia(pool, est, tipo, valor):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("servicio_labor", valor, tipo)])


@pytest.mark.parametrize("ha", [50, 30])
def test_al_sumar_un_lote_el_original_conserva_su_precio(decir, admin, est, modelo, pool, ha):
    referencia(pool, est, "disco", "4")
    suya = ya_cargada(pool, est, S5, "disco", ha)
    referencia(pool, est, "disco", "15")
    texto = corregir(modelo, "corregí el disco del lote 5, fue en los lotes 4 y 5 enteros", lote="4 y 5", campo="Sánchez")
    r = decir(texto)
    assert "Lote 4" in r and "US$ 1.500" in r
    decir("Sí")
    assert [f[2:] for f in labores(admin, est)] == [("Lote 4", 100, 1500), ("Lote 5", 50, 200)]
    vigentes = dict(admin.execute("select lote_id, corrige_id from labor where establecimiento_id = %s and anulada_en is null",
                                  (est["est"],)).fetchall())
    # Si quedó igual, sigue vigente la misma; si no, la reemplaza la de su lote. La agregada es nueva.
    assert vigentes == {est[S4]: None, est[S5]: None if ha == 50 else suya}
    assert (admin.execute("select anulada_en is null from labor where id = %s", (suya,)).fetchone()[0]) == (ha == 50)


def test_si_paso_a_otros_lotes_el_costo_dicho_va_por_ha(decir, admin, est, modelo, pool):
    referencia(pool, est, "disco", "15")
    suya = ya_cargada(pool, est, S3, "disco", 30, contratado=True, costo_declarado=Decimal(660))        # US$ 22 por ha
    decir(corregir(modelo, "corregí el disco del lote 3, fue en los lotes 4 y 5 enteros", lote="4 y 5", campo="Sánchez"))
    decir("Sí")
    assert [f[2:] for f in labores(admin, est)] == [("Lote 4", 100, 2200), ("Lote 5", 50, 1100)]
    assert admin.execute("select count(*) from labor where corrige_id = %s", (suya,)).fetchone()[0] == 1


def test_el_costo_dicho_al_sumar_un_lote_va_en_los_dos(decir, admin, est, modelo, pool):
    referencia(pool, est, "disco", "4")
    ya_cargada(pool, est, S5, "disco", 50)
    decir(corregir(modelo, "el disco del lote 5 fue en el 4 y 5 enteros, contratado a 20", lote="4 y 5", campo="Sánchez",
                   contratado=True, costo={"importe": 20, "por": "ha", "moneda": "USD"}))
    decir("Sí")
    assert [f[2:] for f in labores(admin, est)] == [("Lote 4", 100, 2000), ("Lote 5", 50, 1000)]


def test_al_encargado_no_se_le_reparte_un_costo_que_no_dijo(decir, admin, est, modelo, pool, canal):
    """Carpida con temporales (US$ 180) del lote 4, corregida a los lotes 4 y 5: ni pregunta ni muestra el importe (RB-18)."""
    referencia(pool, est, "carpida", "6")
    ciclo = admin.execute("select ciclo_id from labor where id = %s", (ya_cargada(pool, est, S4, "disco", 100),)).fetchone()[0]
    vieja = labor_vieja_con_temporales(admin, est, ciclo, lote=est[S4])
    admin.execute("update labor set creado_por = %s where id = %s", (est["encargado"], vieja))
    r = decir(corregir(modelo, "la carpida del lote 4 fue en los lotes 4 y 5 completos", lote="4 y 5", campo="Sánchez"), "encargado")
    assert "Reparto" not in r and "Lote 5" in r
    decir("Sí", "encargado")
    assert [f[2:] for f in labores(admin, est) if f[0] == "carpida"] == [("Lote 4", 100, 180), ("Lote 5", 50, 300)]
    dicho = "\n".join(canal.textos())
    assert "180" not in dicho and "US$" not in dicho


def test_una_orden_cumplida_sigue_en_la_de_su_lote(decir, admin, est, modelo, pool):
    """Al sumar un lote, la orden de trabajo queda en la labor de su lote, no en la agregada."""
    glifo = [lab.Insumo(est["glifo"], None, "l", Decimal(2))]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        orden = cargar_orden(conn, DatosOrden(date(2026, 12, 1), est[S5], Decimal(50), "mosquito", Decimal(3000),
                                              Decimal(80), [InsumoOrden(est["glifo"], None, Decimal(2))]))
    suya = ya_cargada(pool, est, S5, "pulverizacion_mosquito", 50, insumos=glifo, orden_id=orden)
    decir(corregir(modelo, "la fumigada del lote 5 fue en los lotes 4 y 5 enteros", lote="4 y 5", campo="Sánchez"))
    decir("Sí")
    assert admin.execute("select lote_id from labor where orden_id = %s and anulada_en is null", (orden,)).fetchall() == [(est[S5],)]
    assert admin.execute("select anulada_en from labor where id = %s", (suya,)).fetchone()[0] is None
