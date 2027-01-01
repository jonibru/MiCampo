"""La orden del plaguero por WhatsApp: pedirla, el PDF, "hecho" y el aviso de compra (23/12/2026; docs/mejoras-diciembre,
punto B; decisiones D1 y D6).

RN-09, RN-30, RN-32; RB-02, RB-05, RB-07, RB-08, RB-10, RB-18, RB-22, RB-26, RB-28; RNF-01, RNF-16. El reloj de los tests
está en el jueves 3/12/2026.
"""
import io
import threading
import time
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.bot.cargas.orden import Orden, es_hecho, leer_tachadas, por_tachada_dicha
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import compras as com
from micampo.operaciones import ordenes as op
from micampo.operaciones import productos as p
from pypdf import PdfReader

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

HOY = date(2026, 12, 3)
PEDIDO = "Armame la orden para Las 80 con el mosquito: glifosato 2,5, sulfentrazone 1 y aceite 1"
PRODUCTOS = [{"producto": "glifosato", "dosis_ha": 2.5}, {"producto": "sulfentrazone", "dosis_ha": 1},
             {"producto": "aceite", "dosis_ha": 1}]
TEXTO = """\
*Orden de pulverización*
Belgrano, Las 80: 80 ha
2 tachadas de 30 ha y 1 de 20 ha. Caldo: 100 l/ha

*Tachada llena*
Glifosato 66%: 75 l
Sulfentrazone: 30 l
Aceite metilado: 30 l
Agua: 2.865 l

*Última tachada*
Glifosato 66%: 50 l
Sulfentrazone: 20 l
Aceite metilado: 20 l
Agua: 1.910 l"""
DICHAS = "Reenviale ese mensaje al plaguero. Cuando termine, respondeme *hecho*."
TACHADAS = "¿De cuántas ha es cada tachada? Por ejemplo: «2 de 55» o «2 de 50 y una de 10»."
SOLAS = "\n\nLas tachadas salen de tu tanque y tu caldo. Si son otras, decime por ejemplo «2 de 55»."
INSTRUCCIONES = DICHAS + SOLAS
CLAVES = ("lote", "campo", "todo_el_campo", "ha", "equipo", "tachadas", "tanque", "caldo", "insumos", "insumos_quitar",
          "accion", "opcion")


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


@pytest.fixture
def est(admin, pool):
    """El campo del ejemplo del diseño, con el tanque y el caldo del mosquito ya cargados por el dueño."""
    e = crear_establecimiento(admin, "Bot órdenes")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    admin.execute("update lote set nombre = 'Las 80', ha_limpias = 80 where id = %s", (e["lote"],))
    admin.execute("update campo set nombre = 'Belgrano' where id = %s", (e["campo"],))
    with como(pool, e) as conn:
        e["molino"] = c.crear_lote(conn, e["campo"], "Molino", "45")
        for clave, nombre, categoria, unidad in (("glifosato", "Glifosato 66%", "herbicida", "l"),
                                                 ("sulfentrazone", "Sulfentrazone", "herbicida", "l"),
                                                 ("aceite", "Aceite metilado", "coadyuvante", "l"),
                                                 ("sal", "Sulfato", "coadyuvante", "kg")):
            e[clave] = p.crear_producto(conn, nombre=nombre, categoria=categoria, unidad=unidad, precio_usd="4")
        op.guardar_equipo(conn, "mosquito", "3000", "100")
    return e


@pytest.fixture
def decir(worker, canal, enviar, est, modelo):
    """Un mensaje, con lo que extrae el modelo. Devuelve todo lo que mandó el bot en la respuesta."""
    def _decir(texto, quien="dueno", carga="orden", **extraido):
        if extraido:
            assert carga != "orden" or set(extraido) <= set(CLAVES)
            modelo.extracciones[texto] = extraido
            modelo.clasificaciones.setdefault(texto, Clasificacion("carga", [FragmentoCarga(carga, texto)]))
        antes = len(canal.enviados)
        enviar(est["tel_" + quien], texto)
        worker.procesar_todo()
        return canal.enviados[antes:]
    return _decir


@pytest.fixture
def pedir(decir):
    """El pedido del diseño; `cambios` pisa lo que extrae el modelo."""
    def _pedir(quien="dueno", texto=PEDIDO, **cambios):
        if texto == PEDIDO and any("por_tachada" in i for i in cambios.get("insumos") or []):
            texto += ", y por tachada lo otro"       # si no se dice, el bot no le cree al modelo
        return decir(texto, quien, **{"lote": "Las 80", "equipo": "mosquito", "insumos": PRODUCTOS, **cambios})
    return _pedir


@pytest.fixture
def comprar(pool, est):
    def _comprar(**cantidades):
        with como(pool, est) as conn:
            com.cargar_compra(conn, com.preparar_compra(hoy=HOY, fecha=HOY, moneda="USD", proveedor=None, items=[
                com.preparar_item(n, est[clave], None, cantidad, None)
                for n, (clave, cantidad) in enumerate(cantidades.items())]))
    return _comprar


def ordenes(pool, est, solo_pendientes=False):
    with como(pool, est) as conn:
        return op.listar_ordenes(conn, solo_pendientes)


def labores(admin, est):
    return admin.execute(
        "select l.fecha, t.codigo, l.ha, l.contratado, l.origen, l.orden_id from labor l "
        "join tipo_labor t on t.id = l.tipo_labor_id where l.establecimiento_id = %s and l.anulada_en is null "
        "order by l.creado_en", (est["est"],)).fetchall()


def stock(admin, producto):
    return admin.execute("select stock from stock_producto where producto_id = %s", (producto,)).fetchone()[0]


def estado(admin, est):
    """El estado del último mensaje de la persona."""
    return admin.execute("select estado from mensaje_bot where establecimiento_id = %s order by creado_en desc limit 1",
                         (est["est"],)).fetchone()[0]


# Pedirla -----------------------------------------------------------------------------------------------------------

def test_la_orden_se_guarda_sin_pedir_el_si_y_su_texto_llega_solo(pedir, pool, admin, est):
    orden, instrucciones = pedir()
    assert (orden.texto, orden.opciones) == (TEXTO, None)
    assert (instrucciones.texto, instrucciones.opciones) == (INSTRUCCIONES, ["Mandamela en PDF"])
    [o] = ordenes(pool, est)
    assert (o.nombre, o.lote, o.ha, o.equipo, o.tanque_l, o.caldo_l_ha, o.fecha, o.estado, o.origen, o.creado_por) == (
        "Orden 001", "Las 80", 80, "mosquito", 3000, 100, HOY, "pendiente", "bot", est["dueno"])
    assert labores(admin, est) == [] and stock(admin, est["glifosato"]) == 0
    assert estado(admin, est) == "ejecutado"


def test_el_saludo_del_dia_no_va_en_el_mensaje_para_reenviar(pedir, worker):
    worker.saludar = True
    orden, instrucciones = pedir()
    assert orden.texto == TEXTO
    assert instrucciones.texto.startswith("Hola ") and instrucciones.texto.endswith(INSTRUCCIONES)


def test_el_encargado_tambien_la_pide_y_no_tiene_importes(pedir, pool, est):
    enviados = pedir("encargado")
    assert enviados[0].texto == TEXTO and "US$" not in "".join(e.texto for e in enviados)
    assert ordenes(pool, est)[0].creado_por == est["encargado"]


def test_las_ha_el_tanque_y_el_caldo_dichos_valen_para_esa_orden(pedir, pool, est):
    assert "1 tachada de 40 ha y 1 de 20 ha. Caldo: 50 l/ha" in pedir(ha=60, tanque=2000, caldo=50)[0].texto
    assert "2 tachadas de 30 ha" in pedir(texto="otra igual")[0].texto       # la próxima vuelve a lo que cargó el dueño


def test_lo_que_falta_se_pregunta_de_a_uno(decir, pool, est):
    [pregunta] = decir("armame una orden", lote=None)
    assert pregunta.texto == "¿Para qué lote es?\n1. Las 80\n2. Molino"
    [pregunta] = decir("Las 80")                 # con qué se aplica no se pregunta: el mosquito
    assert pregunta.texto == "¿Qué productos lleva y con qué dosis por ha?"
    [pregunta] = decir("glifosato y aceite 1", insumos=[{"producto": "glifosato"}, {"producto": "aceite", "dosis_ha": 1}])
    assert pregunta.texto == "¿Qué dosis de Glifosato 66% por ha? Decímela en litros."
    orden, _ = decir("2,5")
    assert "Glifosato 66%: 75 l\nAceite metilado: 30 l\nAgua: 2.895 l" in orden.texto
    assert len(ordenes(pool, est)) == 1


def test_sin_tanque_ni_caldo_pregunta_las_tachadas_y_los_que_dice_el_dueno_quedan(pedir, decir, pool, est):
    """Nunca calcula con el ejemplo del casillero (3.000 y 100; dron, 40 y 10). De litros no pregunta (31/12/2026)."""
    [pregunta] = pedir(equipo="dron")
    assert pregunta.texto == TACHADAS
    orden, instrucciones = decir("tanque de 40 y 10 de caldo", tanque=40, caldo=10)
    assert "20 tachadas de 4 ha. Caldo: 10 l/ha" in orden.texto
    assert instrucciones.texto == DICHAS + "\n\nPara las próximas órdenes con dron uso el mismo tanque y caldo."
    with como(pool, est) as conn:
        assert op.equipos(conn)["dron"] == op.TanqueCaldo(D(40), D(10))
    assert len(pedir(texto="otra con el dron", equipo="dron")) == 2             # ya no los pregunta


@pytest.mark.parametrize("campo, texto, litros", [
    ("tanque", "El tanque del mosquito es de 3.000 litros.", "3000"),       # el audio del 23/12/2026
    ("tanque", "3000 el del mosquito", "3000"),
    ("tanque", "son 3.000 litros", "3000"),
    ("caldo", "60 litros de caldo por hectárea.", "60"),
    ("caldo", "60 por ha con el mosquito", None),                           # «con» no está: lo lee el modelo
    ("caldo", "el mosquito, 60 litros por ha", "60"),
])
def test_un_numero_con_el_nombre_del_dato_o_del_equipo_no_pasa_por_el_modelo(campo, texto, litros):
    datos = Orden().respuesta_directa({"equipo": "mosquito", "tanque": None, "caldo": None}, campo, texto, HOY)
    assert (datos and datos[campo]) == litros


@pytest.mark.parametrize("campo, texto", [
    ("tanque", "el del dron es de 40 litros"),                              # es de otro equipo
    ("tanque", "60 litros por hectárea"),                                   # es el caldo, no el tanque
    ("tanque", "el caldo es de 60"),
    ("caldo", "el tanque es de 3.000 litros"),
])
def test_un_numero_de_otro_dato_lo_lee_el_modelo(campo, texto):
    """Tomarlo como la respuesta daría mal las tachadas, y el tanque queda guardado para las próximas órdenes."""
    assert Orden().respuesta_directa({"equipo": "mosquito", "tanque": None, "caldo": None}, campo, texto, HOY) is None


def test_lo_que_pone_el_encargado_no_queda_para_las_proximas(pedir, decir, pool, est):
    pedir("encargado", equipo="dron")
    assert decir("tanque de 40 y 10 de caldo", "encargado", tanque=40, caldo=10)[1].texto == DICHAS
    with como(pool, est) as conn:
        assert "dron" not in op.equipos(conn)


# Las tachadas dichas por sus ha (31/12/2026) ---------------------------------------------------------------------------

def test_las_tachadas_dichas_mandan_y_el_caldo_sale_del_tanque(pedir, pool, est):
    """Con 100 l/ha no entran 40 ha en 3.000 l: va el tanque lleno."""
    orden, instrucciones = pedir(tachadas=[{"cantidad": 2, "ha": 40}])
    assert orden.texto == """\
*Orden de pulverización*
Belgrano, Las 80: 80 ha
2 tachadas de 40 ha. Caldo: 75 l/ha

*En cada tachada*
Glifosato 66%: 100 l
Sulfentrazone: 40 l
Aceite metilado: 40 l
Agua: 2.820 l"""
    assert instrucciones.texto == DICHAS
    [o] = ordenes(pool, est)
    assert (o.tachadas_ha, o.tanque_l, o.caldo_l_ha) == ([40, 40], 3000, None)


def test_si_el_caldo_de_siempre_entra_queda_ese(pedir):
    texto = pedir(tachadas=[{"cantidad": 3, "ha": 20}, {"cantidad": 2, "ha": 10}])[0].texto
    assert "3 tachadas de 20 ha y 2 de 10 ha. Caldo: 100 l/ha" in texto
    assert "*En cada tachada de 20 ha*\nGlifosato 66%: 50 l" in texto and "*En cada tachada de 10 ha*\nGlifosato 66%: 25 l" in texto


@pytest.mark.parametrize("respuesta, resumen", [
    ("2 de 40", "2 tachadas de 40 ha"), ("40", "2 tachadas de 40 ha"), ("dos iguales", "2 tachadas de 40 ha"),
    ("2 de 30 y una de 20", "2 tachadas de 30 ha y 1 de 20 ha"), ("tachadas de 50 ha", "1 tachada de 50 ha y 1 de 30 ha"),
    ("2 de 30 y el resto", "2 tachadas de 30 ha y 1 de 20 ha"),
])
def test_sin_tanque_cargado_alcanza_con_las_ha_y_no_se_habla_de_litros(pedir, decir, modelo, pool, est, respuesta, resumen):
    assert pedir(equipo="dron")[0].texto == TACHADAS
    modelo.llamadas.clear()
    orden, instrucciones = decir(respuesta)
    assert f"\n{resumen}\n" in orden.texto and "Agua: hasta completar" in orden.texto and "Caldo" not in orden.texto
    assert instrucciones.texto == DICHAS and modelo.llamadas == []
    with como(pool, est) as conn:
        assert "dron" not in op.equipos(conn)


@pytest.mark.parametrize("texto", ["2 de 55 con 100 litros de caldo", "el lote 4", "no sé", "2 55", "el glifosato 2,5 y 3 de aceite"])
def test_lo_que_no_es_solo_las_tachadas_lo_lee_el_modelo(texto):
    assert leer_tachadas(texto) is None


def test_si_no_suman_las_del_lote_se_pregunta(pedir, decir, pool, est):
    [pregunta] = pedir(tachadas=[{"cantidad": 2, "ha": 30}])
    assert pregunta.texto == "Las tachadas suman 60 ha y la orden es de 80. " + TACHADAS
    assert ordenes(pool, est) == []
    assert "2 tachadas de 40 ha" in decir("2 de 40")[0].texto


def test_o_se_corrigen_las_ha(pedir, decir):
    pedir(tachadas=[{"cantidad": 2, "ha": 30}])
    assert "Las 80: 60 ha\n2 tachadas de 30 ha" in decir("son 60 ha las que hago", ha=60)[0].texto


def test_un_caldo_dicho_que_no_entra_en_el_tanque_se_pregunta(pedir):
    [pregunta] = pedir(tachadas=[{"cantidad": 2, "ha": 40}], caldo=100)
    assert pregunta.texto == "En una tachada de 40 ha van 4.000 litros de caldo y el tanque es de 3.000. " + TACHADAS


def test_se_cambian_en_una_orden_ya_hecha(pedir, decir, modelo, pool, est):
    pedir()
    texto = "me equivoqué, son 2 tachadas de 40"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"tachadas": [{"cantidad": 2, "ha": 40}]}
    orden, instrucciones = decir(texto)
    assert "2 tachadas de 40 ha" in orden.texto
    assert instrucciones.texto == DICHAS + "\n\nReemplaza a la Orden 001, que quedó anulada."
    assert [o.nombre for o in ordenes(pool, est)] == ["Orden 002"]


def test_con_varios_lotes_valen_para_cada_uno(pedir):
    enviados = pedir(lote="Las 80 y Molino", tachadas=[{"ha": 40}])
    assert [e.texto.split("\n")[2].split(".")[0] for e in enviados[:2]] == ["2 tachadas de 40 ha", "1 tachada de 40 ha y 1 de 5 ha"]


# Cuánto va en cada tachada (31/12/2026) ---------------------------------------------------------------------------------

GLIFO = {"producto": "glifosato", "dosis_ha": 2.5}
SULFATO = {"producto": "sulfato", "por_tachada": 30, "unidad": "kg"}
FORMA = "30 kg de Sulfato: ¿por ha, por tachada o en total?"


def insumos_de(pool, est):
    return [(i.producto, i.dosis_ha, i.por_tachada, i.envases) for i in ordenes(pool, est)[0].insumos]


def test_lo_dicho_por_tachada_va_igual_en_cada_una(pedir, pool, est):
    texto = pedir(insumos=[GLIFO, SULFATO], tachadas=[{"cantidad": 1, "ha": 50}, {"cantidad": 1, "ha": 30}])[0].texto
    assert texto.count("\nSulfato: 30 kg\n") == 2 and "Glifosato 66%: 125 l" in texto and "Glifosato 66%: 75 l" in texto
    assert insumos_de(pool, est)[1] == ("Sulfato", D("0.75"), D(30), None)


def test_los_liquidos_por_tachada_descuentan_agua(pedir):
    texto = pedir(insumos=[{"producto": "aceite", "por_tachada": 500, "unidad": "cc"}], tachadas=[{"cantidad": 4, "ha": 20}])[0].texto
    assert "Aceite metilado: 0,5 l\nAgua: 1.999,5 l" in texto


def test_la_bolsa_se_pregunta_una_vez(pedir, decir, pool, est):
    bolsa = {"producto": "sulfato", "por_tachada": 1, "envase": "bolsa"}
    assert pedir(insumos=[GLIFO, bolsa])[0].texto == "¿De cuántos kilos es la bolsa de Sulfato?"
    assert "Sulfato: 25 kg (1 bolsa)" in decir("de 25 kilos")[0].texto
    assert insumos_de(pool, est)[1][2:] == (D(25), "1 bolsa")
    assert "Sulfato: 50 kg (2 bolsas)" in pedir(texto="otra, 2 bolsas por tanque", lote="Molino", insumos=[{**bolsa, "por_tachada": 2}])[0].texto
    dicha = pedir(texto="y otra más, una de 50 por tanque", lote="Molino", insumos=[{**bolsa, "envase_trae": 50}])[0].texto
    assert "Sulfato: 50 kg (1 bolsa)" in dicha


def test_los_bidones_dichos_con_lo_que_traen(pedir):
    texto = pedir(insumos=[{"producto": "aceite", "por_tachada": 2, "envase": "bidon", "envase_trae": 20}])[0].texto
    assert "Aceite metilado: 40 l (2 bidones)" in texto


def test_un_producto_nuevo_en_bidones_va_en_litros(pedir, decir, admin, est):
    nuevo = {"producto": "Corrector Zeta", "por_tachada": 2, "envase": "bidon", "categoria": "coadyuvante"}
    assert pedir(insumos=[nuevo])[0].texto.endswith("¿Lo agrego como coadyuvante, en litros?")
    assert decir("sí")[0].texto == "¿De cuántos litros es el bidón de Corrector Zeta?"
    assert "Corrector Zeta: 10 l (2 bidones)" in decir("5")[0].texto


@pytest.mark.parametrize("respuesta, esperado", [
    ("Por tachada", "Sulfato: 30 kg"), ("por tanque", "Sulfato: 30 kg"), ("2", "Sulfato: 30 kg"), ("En total", "Sulfato: 11,25 kg"),
    ("25 kilos por tachada", "Sulfato: 25 kg"), ("una bolsa de 20 kilos por tanque", "Sulfato: 20 kg (1 bolsa)"),
    ("Por ha", "Sulfato: 900 kg")])
def test_una_cantidad_que_no_puede_ser_por_ha_se_pregunta(pedir, decir, respuesta, esperado):
    [pregunta] = pedir(insumos=[GLIFO, {"producto": "sulfato", "dosis_ha": 30, "unidad": "kg"}], texto="glifosato 2,5 y 30 kilos de sulfato")
    assert (pregunta.texto, pregunta.opciones) == (FORMA, ["Por ha", "Por tachada", "En total"])
    assert f"{esperado}\n" in decir(respuesta)[0].texto


def test_dicha_por_ha_no_se_pregunta_y_vale_para_ese_producto(pedir):
    treinta = {"producto": "sulfato", "dosis_ha": 30, "unidad": "kg"}
    assert "Sulfato: 900 kg" in pedir(insumos=[treinta], texto="30 kilos por ha de sulfato")[0].texto
    [pregunta] = pedir(insumos=[GLIFO, treinta], texto="2,5 litros por ha de glifosato y 30 kilos de sulfato")
    assert pregunta.texto == FORMA


def test_una_bolsa_sin_decir_de_que_se_pregunta(pedir, decir):
    assert pedir(insumos=[{"producto": "sulfato", "dosis_ha": 1, "envase": "bolsa"}])[0].texto \
        == "1 bolsa de Sulfato: ¿por ha, por tachada o en total?"
    assert decir("Por tachada")[0].texto == "¿De cuántos kilos es la bolsa de Sulfato?"
    assert "Sulfato: 25 kg (1 bolsa)" in decir("25")[0].texto


@pytest.mark.parametrize("dicho, esperado", [
    ({"producto": "sulfato", "dosis_ha": 20, "unidad": "kg"}, "Sulfato: 20 kg\n"),        # sigue por tachada
    ({"producto": "sulfato", "por_tachada": 2, "envase": "bolsa", "envase_trae": 25}, "Sulfato: 50 kg (2 bolsas)")])
def test_se_corrige_en_una_orden_ya_hecha(pedir, decir, modelo, pool, est, dicho, esperado):
    pedir(insumos=[GLIFO, SULFATO])
    texto = "me equivoqué, el sulfato era otra cosa"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"insumos": [dicho]}
    assert esperado in decir(texto)[0].texto
    assert len(ordenes(pool, est)) == 1


def test_se_corrige_lo_que_trae_la_bolsa(pedir, decir, modelo):
    pedir(insumos=[{"producto": "sulfato", "por_tachada": 1, "envase": "bolsa", "envase_trae": 25}])
    modelo.elecciones["me equivoqué, la bolsa es de 50"] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones["me equivoqué, la bolsa es de 50"] = {"insumos": [{"envase": "bolsa", "envase_trae": 50}]}
    assert "Sulfato: 50 kg (1 bolsa)" in decir("me equivoqué, la bolsa es de 50")[0].texto


def test_hecho_descuenta_justo_lo_que_llevo(pedir, decir, admin, est):
    pedir(insumos=[SULFATO], tachadas=[{"cantidad": 7, "ha": None}])             # 210 kg en 80 ha: la dosis no es justa
    decir("hecho")
    decir("sí")
    assert stock(admin, est["sal"]) == -210


@pytest.mark.parametrize("texto, por, envase, trae, unidad", [
    ("30 kilos por tachada", "30", None, None, "kg"), ("Va 30 kg por tanque", None, None, None, None), ("500 cc x tanque", "500", None, None, "cc"),
    ("una bolsa por tanque", "1", "bolsa", None, None), ("media bolsa en cada tachada", "0.5", "bolsa", None, None),
    ("2 bidones de 20 litros por tancada", "2", "bidon", "20", None), ("2,5 litros por ha", None, None, None, None)])
def test_leer_lo_que_va_por_tachada(texto, por, envase, trae, unidad):
    leido = por_tachada_dicha(texto)
    assert (leido and (leido["por_tachada"], leido["envase"], leido["envase_trae"], leido["unidad"])) == (por and (por, envase, trae, unidad))


@pytest.mark.parametrize("dicho, leido, pregunta", [
    ("glifosato 2,5 litros por ha y 30 kilos de sulfato", {"cantidad": 30, "unidad": "kg"}, FORMA),
    ("glifosato 2,5 litros por ha y una bolsa de sulfato", {"cantidad": 1, "envase": "bolsa"},
     "1 bolsa de Sulfato: ¿por ha, por tachada o en total?"),
    ("glifosato 1 litro por ha y una bolsa de sulfato", {"dosis_ha": 1, "envase": "bolsa"},
     "1 bolsa de Sulfato: ¿por ha, por tachada o en total?"),
    ("en 2 tachadas de 40, glifosato 2,5 por ha y 30 kilos de sulfato", {"por_tachada": 30, "unidad": "kg"}, FORMA),
    ("con el tanque de 3000, glifosato 2,5 por ha y 30 kilos de sulfato", {"por_tachada": 30, "unidad": "kg"}, FORMA),
    ("glifosato 200 litros en total y 30 kilos de sulfato", {"cantidad": 30, "unidad": "kg"}, FORMA)])
def test_lo_que_el_modelo_supone_se_pregunta(pedir, pool, est, dicho, leido, pregunta):
    """Claude real dio «30 kilos de sulfato» como total y la orden salió con 15 por tachada (prueba del PR 225, 1/1/2027)."""
    assert pedir(texto=dicho, insumos=[GLIFO, {"producto": "sulfato", **leido}])[0].texto.startswith(pregunta)
    assert ordenes(pool, est) == []


@pytest.mark.parametrize("dicho", ["en cada tachada, 30 kilos de sulfato", "sulfato 30 kilos al tanque", "30 kilos de sulfato por cada tancada",
                                   "por tachada: 2 litros de aceite y 30 kilos de sulfato", "sulfato 30 kilos x tachada", "30 kilos/tachada de sulfato"])
def test_por_tachada_dicho_de_otra_forma_no_se_pregunta(pedir, dicho):
    assert "Sulfato: 30 kg" in pedir(texto=f"en 2 tachadas de 40, glifosato 2,5 por ha, {dicho}", insumos=[GLIFO, SULFATO])[0].texto


@pytest.mark.parametrize("dicho", ["60 kilos de sulfato en total", "en total 60 kilos de sulfato", "sulfato, 60 kilos en total"])
def test_el_total_dicho_no_se_pregunta(pedir, dicho):
    texto = pedir(texto=f"glifosato 2,5 por ha y {dicho}", tachadas=[{"cantidad": 2, "ha": 40}],
                  insumos=[GLIFO, {"producto": "sulfato", "cantidad": 60, "unidad": "kg"}])[0].texto
    assert "Sulfato: 30 kg" in texto


def test_sin_decir_con_que_va_el_mosquito(pedir, pool, est):
    pedir(equipo=None)
    assert ordenes(pool, est)[0].equipo == "mosquito"


def test_si_los_productos_no_entran_en_el_caldo_se_pregunta(pedir, decir, pool, est):
    [pregunta] = pedir(caldo=4)
    assert pregunta.texto == ("Los productos suman 4,5 litros por ha y el caldo es de 4. Revisá las dosis o el caldo. "
                              "¿Cuántos litros de caldo por ha?")
    assert ordenes(pool, est) == []
    assert decir("100")[0].texto == TEXTO


def test_mas_ha_que_las_limpias_se_pregunta(pedir, decir, est):
    [pregunta] = pedir(ha=90)
    assert pregunta.texto == "El lote tiene 80 ha limpias. ¿Cuántas ha son?"
    assert decir("80")[0].texto == TEXTO


def test_las_dosis_en_cc_y_en_gramos_se_pasan_a_litros_y_kilos(pedir, pool, est):
    pedir(insumos=[{"producto": "aceite", "dosis_ha": 500, "unidad": "cc"}, {"producto": "sulfato", "dosis_ha": 800, "unidad": "g"}])
    assert [(i.producto, i.dosis_ha, i.unidad) for i in ordenes(pool, est)[0].insumos] == [
        ("Aceite metilado", D("0.5"), "l"), ("Sulfato", D("0.8"), "kg")]


def test_un_producto_en_otra_unidad_se_pregunta(pedir, decir, est):
    [pregunta] = pedir(insumos=[{"producto": "sulfato", "dosis_ha": 2, "unidad": "l"}])
    assert pregunta.texto == "Sulfato se carga en kilos. ¿Qué dosis de Sulfato por ha? Decímela en kilos."
    assert "Sulfato: 60 kg" in decir("2 kilos")[0].texto


def test_un_total_dicho_se_pasa_a_dosis_por_ha(pedir, decir, pool, est):
    pedir(insumos=[{"producto": "glifosato"}])
    decir("200 litros en total")
    assert ordenes(pool, est)[0].insumos[0].dosis_ha == D("2.5")


def test_el_del_catalogo_se_agrega(pedir, admin, pool, est):
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad) values (%s, 'Zqcletodim', "
                  "'herbicida', 'l')", (codigo_libre(admin, "herbicida"),))
    assert "Zqcletodim: 30 l" in pedir(insumos=[{"producto": "zqcletodim", "dosis_ha": 1}])[0].texto


def test_uno_que_no_esta_en_ningun_lado_se_crea_solo_si_la_persona_lo_confirma(pedir, decir, admin, est):
    """La orden no pide el Sí: sin esta pregunta, un nombre mal escuchado quedaría como producto nuevo (RB-28)."""
    def creados():
        return admin.execute("select nombre, categoria, unidad from producto where establecimiento_id = %s "
                             "and nombre like 'Zq%%'", (est["est"],)).fetchall()
    [pregunta] = pedir(insumos=[{"producto": "zqraro", "dosis_ha": 1, "unidad": "l", "categoria": "herbicida"}])
    assert pregunta.texto == "«Zqraro» no está entre tus productos ni en el catálogo. ¿Lo agrego como herbicida, en litros?"
    assert pregunta.opciones == ["Sí", "No"] and creados() == []
    assert "Zqraro: 30 l" in decir("Sí")[0].texto
    assert creados() == [("Zqraro", "herbicida", "l")]


def test_si_no_era_nuevo_se_pregunta_el_nombre(pedir, decir, admin, est):
    pedir(insumos=[{"producto": "zqraro", "dosis_ha": 1, "unidad": "l", "categoria": "herbicida"}])
    [pregunta] = decir("No")
    assert pregunta.texto == "Decime el nombre del producto como figura en el envase, o cancelá la carga."
    assert "Aceite metilado: 30 l" in decir("aceite")[0].texto


def test_varios_lotes_son_una_orden_por_lote(pedir, pool, est):
    enviados = pedir(lote="Las 80 y Molino")
    assert [e.texto.split("\n")[1] for e in enviados[:2]] == ["Belgrano, Las 80: 80 ha", "Belgrano, Molino: 45 ha"]
    assert (enviados[2].texto, enviados[2].opciones) == (
        "Reenviale esos mensajes al plaguero. Cuando termine, respondeme *hecho*." + SOLAS, ["Mandamelas en PDF"])
    assert len(ordenes(pool, est)) == 2


def test_cancelar_mientras_falta_un_dato(pedir, decir, pool, est):
    pedir(insumos=[])
    assert decir("cancelar")[0].texto == "Listo, no armé la orden."
    assert ordenes(pool, est) == []


def test_con_otra_carga_en_el_mensaje_la_orden_va_despues_de_confirmarla(decir, modelo, pool, admin, est):
    texto = "ayer llovieron 20 mm y armame la orden"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("orden", PEDIDO),
                                                            FragmentoCarga("lluvia", "ayer llovieron 20 mm")])
    modelo.extracciones[PEDIDO] = {"lote": "Las 80", "equipo": "mosquito", "insumos": PRODUCTOS}
    aviso, lluvia = decir(texto)
    assert aviso.texto == "La orden la armo apenas terminemos con esto."
    assert lluvia.texto.startswith("Lluvia: 20 mm") and lluvia.opciones == ["Sí", "Corregir", "Cancelar"]
    assert ordenes(pool, est) == []
    hecha, orden, instrucciones = decir("Sí")
    assert hecha.texto.startswith("Listo, cargué la lluvia")
    assert (orden.texto, instrucciones.texto) == (TEXTO, INSTRUCCIONES)
    assert len(ordenes(pool, est)) == 1


def test_corregirla_anula_esa_y_hace_otra(pedir, decir, modelo, pool, est):
    pedir()
    texto = "me equivoqué, el glifosato era 3"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"insumos": [{"producto": "glifosato", "dosis_ha": 3}]}
    orden, instrucciones = decir(texto)
    assert "Glifosato 66%: 90 l" in orden.texto
    assert instrucciones.texto == INSTRUCCIONES + "\n\nReemplaza a la Orden 001, que quedó anulada."
    assert [(o.nombre, o.insumos[0].dosis_ha) for o in ordenes(pool, est)] == [("Orden 002", 3)]


def test_si_no_se_entiende_que_corregir_la_orden_queda_igual(pedir, decir, modelo, pool, est):
    pedir()
    texto = "me equivoqué en la orden"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    [respuesta] = decir(texto)
    assert respuesta.texto == "¿Qué cambia en la orden? Decímelo completo, por ejemplo: «en la orden el glifosato era 3»."
    assert [o.nombre for o in ordenes(pool, est)] == ["Orden 001"]


def test_deshacer_la_anula(pedir, decir, pool, est):
    pedir()
    assert "Orden: Las 80, 80 ha, con mosquito (Orden 001)" in decir("deshacer")[0].texto
    decir("Sí")
    assert ordenes(pool, est) == []


# El PDF -------------------------------------------------------------------------------------------------------------

def paginas(enviado):
    return PdfReader(io.BytesIO(enviado.documento[1])).pages[0].extract_text()


def test_mandamela_en_pdf_manda_el_archivo_solo(pedir, decir, admin, est):
    pedir()
    [archivo] = decir("Mandamela en PDF")
    assert archivo.documento[0] == "Orden 001.pdf" and archivo.documento[2] == "application/pdf" and archivo.texto == ""
    assert "Las 80" in paginas(archivo) and "2.865" in paginas(archivo)
    assert estado(admin, est) == "consulta_respondida"


def test_el_boton_manda_la_orden_de_ese_mensaje_aunque_haya_otra_despues(pedir, decir, canal, est):
    pedir()
    boton = canal.ultimo().botones[0]
    pedir(texto="otra para el molino", lote="Molino")
    assert boton.titulo == "Mandamela en PDF" and boton.id == "texto:Mandame el PDF de la orden 1"
    [archivo] = decir(boton.id.removeprefix("texto:"))
    assert archivo.documento[0] == "Orden 001.pdf"


def test_las_de_varios_lotes_van_en_un_archivo_cada_una(pedir, decir, canal, est):
    pedir(lote="Las 80 y Molino")
    boton = canal.ultimo().botones[0]
    assert boton.id == "texto:Mandame el PDF de las órdenes 1 y 2"
    assert [e.documento[0] for e in decir(boton.id.removeprefix("texto:"))] == ["Orden 001.pdf", "Orden 002.pdf"]
    assert len(decir("pasamelas en pdf")) == 2


def test_el_pdf_de_una_orden_por_el_lote(pedir, decir, est):
    pedir()
    pedir(texto="otra para el molino", lote="Molino")
    assert decir("mandame el pdf de Las 80")[0].documento[0] == "Orden 001.pdf"


def test_pedir_el_pdf_no_toca_la_carga_que_espera(pedir, decir, est):
    pedir()
    decir("ayer llovieron 20 mm")
    archivo, recordatorio = decir("Mandamela en PDF")
    assert archivo.documento[0] == "Orden 001.pdf"
    assert recordatorio.texto.startswith("Sigo esperando tu respuesta. Lluvia: 20 mm")
    assert recordatorio.opciones == ["Sí", "Corregir", "Cancelar"]
    assert decir("Sí")[0].texto.startswith("Listo, cargué la lluvia")


def test_sin_ordenes_no_hay_pdf(decir, est):
    assert decir("mandame el pdf")[0].texto == "No tenés ninguna orden pendiente."
    assert decir("mandame el pdf de la orden 7")[0].texto == "No encontré la Orden 007."


def test_mientras_prepara_el_pdf_muestra_escribiendo(pedir, decir, canal, admin, est):
    """Armarlo y subirlo lleva casi 3 segundos (23/12/2026)."""
    pedir()
    canal.escribiendo.clear()
    decir("Mandamela en PDF")
    assert canal.escribiendo == [admin.execute("select id_canal from mensaje_bot where establecimiento_id = %s "
                                               "order by creado_en desc limit 1", (est["est"],)).fetchone()[0]]
    canal.escribiendo.clear()
    decir("mandame el pdf de la orden 7")                    # no la encuentra: contesta en el momento
    assert canal.escribiendo == []


@pytest.mark.parametrize("sube", [True, False])
def test_el_pdf_se_sube_sin_esperar_a_escribiendo_y_se_manda_despues(pedir, decir, canal, monkeypatch, est, sube):
    pedir()
    pasos, subiendo = [], threading.Event()
    subir, mandar = canal.subir_documento, canal._mandado

    def aviso(id_canal):
        a_tiempo = subiendo.wait(timeout=5)
        time.sleep(0.4)                                      # el pedido a Meta termina después que la subida
        pasos.append("aviso" if a_tiempo else "la subida esperó al aviso")

    def subida(*a):
        subiendo.set()
        if not sube:
            raise RuntimeError("Meta no lo aceptó")
        return subir(*a)
    monkeypatch.setattr(canal, "mostrar_escribiendo", aviso)
    monkeypatch.setattr(canal, "subir_documento", subida)
    monkeypatch.setattr(canal, "_mandado", lambda e: (pasos.append("respuesta"), mandar(e)))
    [respuesta] = decir("Mandamela en PDF")
    assert pasos == ["aviso", "respuesta"] and bool(respuesta.documento) == sube


@pytest.mark.parametrize("paso", ["subir_documento", "enviar_documento"])
def test_si_el_archivo_no_sale_se_avisa(pedir, decir, canal, monkeypatch, est, paso):
    pedir()

    def falla(*a):
        raise RuntimeError("Meta no lo aceptó")
    monkeypatch.setattr(canal, paso, falla)
    assert decir("Mandamela en PDF")[0].texto == "No pude mandarte el PDF. Probá de nuevo en un rato o bajalo del panel."


# Hecho --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("texto", ["hecho", "Hecho.", "ya está hecho", "Listo, hecho", "ya terminó", "terminó el plaguero",
                                   "la orden ya está hecha", "hecha la orden 3", "Eh, ya está hecha"])
def test_se_reconoce_hecho(texto):
    assert es_hecho(texto)


@pytest.mark.parametrize("texto", ["listo", "sí", "no está hecho", "hecho, fueron 75 ha", "todavía no terminó",
                                   "hecha la siembra", "", None])
def test_no_todo_es_hecho(texto):
    assert not es_hecho(texto)


def test_hecho_muestra_la_labor_de_hoy_y_con_el_si_la_carga(pedir, decir, pool, admin, est, comprar):
    comprar(glifosato="500", sulfentrazone="500", aceite="500")
    pedir()
    [pregunta] = decir("Hecho")
    assert pregunta.texto.startswith("Labor: Pulverización con mosquito en Las 80, 80 ha, el jueves 3/12/2026.\n"
                                     "Con esto queda hecha la Orden 001.\nServicio propio.\n"
                                     "- Glifosato 66%: 2,5 l/ha.\n- Sulfentrazone: 1 l/ha.\n- Aceite metilado: 1 l/ha.\n")
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert labores(admin, est) == [] and ordenes(pool, est)[0].estado == "pendiente"

    [respuesta] = decir("Sí")
    assert respuesta.texto == ("Listo, cargué la labor: Pulverización con mosquito en Las 80, 80 ha, el jueves 3/12/2026. "
                               "La Orden 001 quedó hecha.")
    [o] = ordenes(pool, est)
    assert (o.estado, o.labor_fecha) == ("hecha", HOY)
    assert labores(admin, est) == [(HOY, "pulverizacion_mosquito", 80, False, "bot", o.id)]
    assert stock(admin, est["glifosato"]) == 300


def test_hecho_lo_dice_el_encargado_sin_ver_costos(pedir, decir, pool, est):
    pedir()
    [pregunta] = decir("hecho", "encargado")
    assert "US$" not in pregunta.texto and "Costo" not in pregunta.texto
    decir("Sí", "encargado")
    assert ordenes(pool, est)[0].estado == "hecha"


def test_antes_del_si_se_corrigen_las_ha_la_fecha_y_las_dosis(pedir, decir, admin, pool, est):
    pedir()
    decir("hecho")
    [pregunta] = decir("fueron 75 ha ayer, con 3 de glifosato", carga="labor", ha=75, fecha_dicha="ayer",
                       insumos=[{"producto": "glifosato", "dosis_ha": 3}])
    assert "75 ha, el miércoles 2/12/2026" in pregunta.texto and "- Glifosato 66%: 3 l/ha." in pregunta.texto
    assert "- Aceite metilado: 1 l/ha." in pregunta.texto
    decir("Sí")
    o = ordenes(pool, est)[0]
    assert labores(admin, est) == [(date(2026, 12, 2), "pulverizacion_mosquito", 75, False, "bot", o.id)]


def test_lo_que_dice_al_avisar_pisa_lo_de_la_orden(pedir, decir, pool, est):
    pedir()
    [pregunta] = decir("la orden de Las 80 se hizo ayer, 75 ha", carga="orden_hecha", lote="Las 80", ha=75,
                       fecha_dicha="ayer")
    assert "75 ha, el miércoles 2/12/2026" in pregunta.texto and "- Glifosato 66%: 2,5 l/ha." in pregunta.texto


def test_la_del_dron_va_como_contratada(pedir, decir, admin, est):
    pedir(equipo="dron", tanque=40, caldo=10)
    assert "Servicio contratado." in decir("hecho")[0].texto
    decir("Sí")
    assert labores(admin, est)[0][1:4] == ("pulverizacion_dron", 80, True)


def test_con_varias_pendientes_pregunta_cual(pedir, decir, pool, est):
    pedir()
    pedir(texto="otra para el molino", lote="Molino")
    [pregunta] = decir("hecho")
    assert pregunta.texto == ("¿Cuál se hizo?\n1. Molino, 45 ha, con mosquito (Orden 002)\n"
                              "2. Las 80, 80 ha, con mosquito (Orden 001)")
    assert "en Las 80, 80 ha" in decir("2")[0].texto
    decir("Sí")
    assert [(o.lote, o.estado) for o in ordenes(pool, est)] == [("Molino", "pendiente"), ("Las 80", "hecha")]


@pytest.mark.parametrize("respuesta", ["Las 80", "la de Las 80", "1"])
def test_cual_se_contesta_con_el_nombre_o_el_numero(pedir, decir, est, respuesta):
    pedir(texto="otra para el molino", lote="Molino")
    pedir()
    decir("hecho")
    assert "en Las 80, 80 ha" in decir(respuesta)[0].texto


@pytest.mark.parametrize("texto, extraido", [("la orden de Las 80 ya está hecha", {"lote": "Las 80"}),
                                             ("hecha la orden 1", {})])
def test_si_dice_cual_no_se_pregunta(pedir, decir, est, texto, extraido):
    pedir()
    pedir(texto="otra para el molino", lote="Molino")
    kw = {"carga": "orden_hecha", **extraido} if extraido else {}
    assert "en Las 80, 80 ha" in decir(texto, **kw)[0].texto


def test_un_lote_sin_orden_muestra_las_pendientes(pedir, decir, est):
    pedir()
    [pregunta] = decir("la orden del molino ya está hecha", carga="orden_hecha", lote="el molino")
    assert pregunta.texto == ("No encontré una orden pendiente para «el molino». ¿Cuál se hizo?\n"
                              "1. Las 80, 80 ha, con mosquito (Orden 001)")


def test_hecho_sin_ordenes_pendientes(decir, admin, est):
    assert decir("hecho")[0].texto == "No tenés ninguna orden pendiente."
    assert decir("ya se hizo la orden de Las 80", carga="orden_hecha", lote="Las 80")[0].texto == \
        "No tenés ninguna orden pendiente."
    assert labores(admin, est) == []


def test_la_carga_que_espera_confirmacion_va_primero(pedir, decir, pool, est):
    pedir()
    decir("ayer llovieron 20 mm")
    aviso, pregunta = decir("hecho")
    assert aviso.texto == "Eso parece otra carga: la anoto y la vemos apenas terminemos con esta."
    assert pregunta.texto.startswith("Lluvia: 20 mm")
    lluvia, labor = decir("Sí")
    assert lluvia.texto.startswith("Listo, cargué la lluvia") and "en Las 80, 80 ha" in labor.texto
    decir("Sí")
    assert ordenes(pool, est)[0].estado == "hecha"


def test_hecho_no_reemplaza_al_si(pedir, decir, admin, est):
    """El Sí es una respuesta explícita: "hecho" otra vez vuelve a mostrar lo que se confirma."""
    pedir()
    decir("hecho")
    assert decir("hecho")[0].texto.startswith("No entendí «hecho». Tengo esto:")
    assert labores(admin, est) == []


def test_si_la_marcaron_en_el_panel_mientras_tanto_no_se_carga_dos_veces(pedir, decir, pool, admin, est):
    pedir()
    decir("hecho")
    with como(pool, est) as conn:
        op.hacer_orden(conn, op.listar_ordenes(conn)[0].id, HOY)
    assert "La orden ya está hecha." in decir("Sí")[0].texto
    assert len(labores(admin, est)) == 1


def test_deshacer_la_labor_deja_la_orden_pendiente_otra_vez(pedir, decir, pool, est):
    pedir()
    decir("hecho")
    decir("Sí")
    decir("deshacer")
    decir("Sí")
    assert ordenes(pool, est)[0].estado == "pendiente"


def test_corregir_la_labor_ya_cargada_la_deja_unida_a_la_orden(pedir, decir, modelo, admin, pool, est):
    pedir()
    decir("hecho")
    decir("Sí")
    texto = "me equivoqué, fueron 70 ha"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"ha": 70}
    decir(texto)
    decir("Sí")
    o = ordenes(pool, est)[0]
    assert o.estado == "hecha" and labores(admin, est) == [(HOY, "pulverizacion_mosquito", 70, False, "bot", o.id)]


def test_nadie_marca_ni_ve_las_ordenes_de_otro_establecimiento(pedir, admin, enviar, worker, canal, est):
    pedir()
    otro = crear_establecimiento(admin, "Otro con bot")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    for texto in ("hecho", "mandame el pdf"):
        enviar(tel, texto)
        worker.procesar_todo()
        assert canal.ultimo().texto == "No tenés ninguna orden pendiente."


# El aviso de compra (D6) ----------------------------------------------------------------------------------------------

def test_d6_pregunta_por_lo_que_paso_a_negativo_y_abre_la_compra(pedir, decir, admin, est, comprar):
    comprar(glifosato="500", sulfentrazone="80")                 # el aceite, en 0; el sulfentrazone queda justo en 0
    pedir()
    decir("hecho")
    hecha, aviso = decir("Sí")
    assert hecha.texto.startswith("Listo, cargué la labor")
    assert (aviso.texto, aviso.opciones) == ("Aceite metilado quedó en −80 l. ¿Cargamos la compra?", ["Sí, cargar", "Después"])
    [pregunta] = decir("Sí, cargar")
    assert pregunta.texto == "¿Cuánto Aceite metilado compraste? Decime la cantidad en litros."
    [confirmacion] = decir("200 litros")
    assert confirmacion.texto.startswith("Compra: 200 l de Aceite metilado el jueves 3/12/2026.")
    assert decir("Sí")[0].texto.startswith("Listo, cargué la compra")
    assert stock(admin, est["aceite"]) == 120


def test_d6_es_para_cualquier_labor_cargada_por_el_bot(decir, est):
    decir("fumigué Las 80 con 1 litro de aceite", carga="labor", tipo="pulverizacion", lote="Las 80",
          insumos=[{"producto": "aceite", "dosis_ha": 1}])
    assert decir("Sí")[-1].texto == "Aceite metilado quedó en −80 l. ¿Cargamos la compra?"


def test_d6_no_avisa_si_ya_estaba_negativo_y_vuelve_a_avisar_si_una_compra_lo_repuso(pedir, decir, est, comprar):
    solo_aceite = {"insumos": [{"producto": "aceite", "dosis_ha": 1}]}

    def otra(texto):
        pedir(texto=texto, **solo_aceite)
        decir("hecho")
        return [e.texto for e in decir("Sí")][1:]
    assert otra("la primera") == ["Aceite metilado quedó en −80 l. ¿Cargamos la compra?"]
    assert otra("la segunda") == []                              # de −80 a −160
    comprar(aceite="170")                                        # queda en 10
    assert otra("la tercera") == ["Aceite metilado quedó en −70 l. ¿Cargamos la compra?"]


def test_d6_con_varios_productos(pedir, decir, est):
    pedir()
    decir("hecho")
    assert decir("Sí")[1].texto == ("Quedaron en negativo:\n- Aceite metilado: −80 l\n- Glifosato 66%: −200 l\n"
                                    "- Sulfentrazone: −80 l\n¿Cargamos la compra?")
    assert decir("dale")[0].texto.startswith("¿Cuánto Aceite metilado compraste?")
    assert decir("100")[0].texto.startswith("¿Cuánto Glifosato 66% compraste?")


def test_d6_despues_no_carga_nada(pedir, decir, canal, admin, est):
    pedir(insumos=[{"producto": "aceite", "dosis_ha": 1}])
    decir("hecho")
    decir("Sí")
    si, despues = canal.ultimo().botones
    assert (si.id, despues.id) == ("texto:Sí, cargar la compra de Aceite metilado", "texto:Después cargo la compra")
    assert decir("Después")[0].texto == "Dale. Cuando la tengas, mandámela."
    assert decir(despues.id.removeprefix("texto:"))[0].texto == "Dale. Cuando la tengas, mandámela."
    assert decir("sí")[0].texto == "No tengo ninguna carga esperando confirmación."     # la pregunta ya se contestó


def test_d6_el_boton_abre_la_compra(pedir, decir, canal, est):
    pedir(insumos=[{"producto": "aceite", "dosis_ha": 1}])
    decir("hecho")
    decir("Sí")
    boton = canal.ultimo().botones[0].id.removeprefix("texto:")
    assert decir(boton)[0].texto.startswith("¿Cuánto Aceite metilado compraste?")


def test_d6_no_bloquea_otra_cosa_se_atiende_normal(pedir, decir, est):
    pedir()
    decir("hecho")
    decir("Sí")
    assert decir("ayer llovieron 20 mm")[0].texto.startswith("Lluvia: 20 mm")


def test_d6_vence_a_los_30_minutos(pedir, decir, reloj, est):
    pedir()
    decir("hecho")
    decir("Sí")
    reloj.avanzar(minutes=31)
    assert decir("sí")[0].texto == "No tengo ninguna carga esperando confirmación."


def test_d6_no_se_pregunta_con_mensajes_en_cola(pedir, decir, enviar, worker, canal, reloj, est):
    pedir()
    decir("hecho")
    antes = len(canal.enviados)
    enviar(est["tel_dueno"], "Sí")
    enviar(est["tel_dueno"], "ayer llovieron 20 mm", enviado_en=reloj() + timedelta(seconds=1))
    worker.procesar_todo()
    assert not any("¿Cargamos la compra?" in e.texto for e in canal.enviados[antes:])


def test_d6_en_una_confirmacion_de_varias_cuenta_el_total(decir, modelo, admin, est, comprar):
    """Dos labores con el mismo producto: ninguna sola lo deja en negativo, las dos sí."""
    comprar(aceite="100")
    texto = "fumigué Las 80 y el Molino con aceite"
    decir(texto, carga="labor", tipo="pulverizacion", lote="Las 80 y Molino", insumos=[{"producto": "aceite", "dosis_ha": 1}])
    assert decir("Sí, cargar todas")[-1].texto == "Aceite metilado quedó en −25 l. ¿Cargamos la compra?"


def test_d6_el_encargado_tambien(pedir, decir, est):
    pedir(insumos=[{"producto": "aceite", "dosis_ha": 1}])
    decir("hecho", "encargado")
    assert decir("Sí", "encargado")[1].texto == "Aceite metilado quedó en −80 l. ¿Cargamos la compra?"


def test_d6_al_corregir_una_labor_cuenta_el_stock_de_antes_de_corregirla(decir, modelo, est, comprar):
    """Con 100 litros, 80 usados y corregidos a 160: pasa de 20 a −60. Corregir una que ya estaba en negativo no avisa."""
    comprar(aceite="100")
    decir("fumigué Las 80 con 1 litro de aceite", carga="labor", tipo="pulverizacion", lote="Las 80",
          insumos=[{"producto": "aceite", "dosis_ha": 1}])
    assert len(decir("Sí")) == 1

    def corregir(texto, dosis):
        modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
        modelo.extracciones[texto] = {"insumos": [{"producto": "aceite", "dosis_ha": dosis}]}
        decir(texto)
        return [e.texto for e in decir("Sí")][1:]
    assert corregir("me equivoqué, eran 2 litros", 2) == ["Aceite metilado quedó en −60 l. ¿Cargamos la compra?"]
    assert corregir("me equivoqué, eran 3 litros", 3) == []


def test_si_el_dueno_carga_el_tanque_en_el_panel_mientras_el_bot_lo_pregunta(pedir, decir, pool, admin, est):
    pedir(equipo="dron")
    with como(pool, est) as conn:
        op.guardar_equipo(conn, "dron", "40", "10")
    orden, _ = decir("ya lo cargué en el panel")
    assert "20 tachadas de 4 ha" in orden.texto
    assert estado(admin, est) == "ejecutado" and len(ordenes(pool, est)) == 1
    assert decir("ayer llovieron 20 mm")[0].texto.startswith("Lluvia: 20 mm")


def test_hecho_mientras_falta_un_dato_de_otra_orden(pedir, decir, pool, est):
    pedir()
    pedir(texto="otra, 2 bolsas por tanque", lote="Molino", insumos=[{"producto": "glifosato"}])
    aviso, pregunta = decir("hecho")
    assert aviso.texto.startswith("Eso parece otra carga") and pregunta.texto.startswith("¿Qué dosis de Glifosato 66% por ha?")
    enviados = decir("2,5")
    assert enviados[0].texto.startswith("*Orden de pulverización*\nBelgrano, Molino")
    assert enviados[-1].texto.startswith("¿Cuál se hizo?")
