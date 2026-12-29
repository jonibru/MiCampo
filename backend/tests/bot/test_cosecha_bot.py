"""Cosecha y granos por WhatsApp (pedido de Maxi del 28/12/2026; RF-14, RF-16, RF-30, RF-41, RN-20, RN-32, RN-33).

RB-05, RB-07, RB-08, RB-10, RB-17, RB-18, RB-22; RNF-01. El reloj de los tests está en el jueves 3/12/2026.
"""
from datetime import date
from decimal import Decimal

import pytest
from bot.test_silobolsas_bot import armar
from micampo.bot import consulta_granos
from micampo.bot.cargas.granos import _buscar_bolsa, _nombre_nuevo
from micampo.bot.formato import formatear
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.bot.prompts import EXTRACTORES
from micampo.db import transaccion
from micampo.operaciones import compras, productos, silobolsas
from micampo.operaciones import granos as op

CLAVES = ("fecha_dicha", "lote", "campo", "grano", "cantidad", "unidad", "humedad")
SALIDA = ("fecha_dicha", "silobolsa", "acopio", "acopio_destino", "grano", "cantidad", "unidad", "todo", "precio", "precio_por",
          "en_pesos", "tipo_cambio", "condicion_2", "comprador", "camiones", "carta_porte", "patente", "humedad", "motivo", "campo")
PARTE = ("destino", "silobolsa", "silobolsa_nueva", "en_la_casa", "no_descontar_vacia", "acopio", "cantidad", "unidad", "precio", "precio_por",
         "en_pesos", "tipo_cambio", "condicion_2", "comprador")
SALIDAS = ("envio", "venta", "alquiler_grano", "ajuste_grano", "silobolsa_vacia")


def parte(destino="no_dice", **kw):
    assert set(kw) <= set(PARTE)
    return {**dict.fromkeys(PARTE), "destino": destino, **kw}


def cosecha(*partes, **kw):
    assert set(kw) <= {*CLAVES, "accion", "opcion"}
    return {**dict.fromkeys(CLAVES), "partes": list(partes), **kw}


@pytest.fixture
def est(admin, pool):
    """Girasol sembrado en dos lotes de Isleta y uno de la casa, de 50 ha cada uno; el Lote 9 no tiene siembra."""
    e = armar(admin, pool, "Bot cosecha y granos", {"Isleta": ["Lote 2", "Lote 3"], "La Loma": ["Molino", "Lote 9"]})
    e["ciclos"] = {}
    for lote in ("Isleta/Lote 2", "Isleta/Lote 3", "La Loma/Molino"):
        e["ciclos"][lote] = admin.execute(
            "insert into ciclo (establecimiento_id, lote_id, cultivo_id, estado, campana_anio, fecha_inicio, ha_limpias) "
            "values (%s, %s, %s, 'abierto', 2026, '2026-07-20', 50) returning id",
            (e["est"], e[lote], e["cultivos"]["Girasol"])).fetchone()[0]
    return e


@pytest.fixture
def decir(worker, canal, enviar, est, modelo):
    """Un mensaje con lo que extrae el modelo. Devuelve la respuesta del bot."""
    def _decir(texto, extraido=None, *, tipo="cosecha", quien="dueno", clasificar="carga", **kw):
        if tipo in SALIDAS:
            assert set(kw) <= {*SALIDA, "accion", "opcion"}
            extraido = {**dict.fromkeys(SALIDA), **kw}
        if extraido is not None:
            modelo.extracciones[texto] = extraido
            modelo.clasificaciones.setdefault(texto, Clasificacion(clasificar, [FragmentoCarga(tipo, texto)] if clasificar == "carga"
                                                                   else []))
        enviar(est["tel_" + quien], texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _decir


@pytest.fixture
def granos(pool, est):
    def _granos():
        with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
            g = op.listar_granos(conn)
            return ({b.nombre: b.kg for b in g.silobolsas}, {a.acopio: a.kg for a in g.acopios}, g.sin_precio)
    return _granos


@pytest.fixture
def rinde(pool, est):
    def _rinde(lote):
        with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
            r = op.resultado_ciclo(conn, est["ciclos"][lote])
            return r and (r.kg, r.rinde)
    return _rinde


@pytest.fixture
def embolsar(pool, est):
    """Una cosecha ya cargada desde el panel, en una silobolsa nueva o en una que está."""
    def _embolsar(nombre, toneladas, lote="Isleta/Lote 3", silobolsa_id=None):
        with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
            op.cargar_cosecha(conn, op.preparar_cosecha(
                hoy=date(2026, 12, 3), fecha=date(2026, 12, 1), ciclo_id=est["ciclos"][lote], toneladas=toneladas,
                destino="bolson", silobolsa_id=silobolsa_id, nombre_nueva=nombre))
            return conn.execute("select id from silobolsa where nombre = %s and anulada_en is null and "
                                "establecimiento_id = app.establecimiento_id()", (nombre,)).fetchone()[0]
    return _embolsar


HOY_100 = cosecha(fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t")


# La charla de punta a punta -------------------------------------------------------------------------------------------

def test_cosecha_a_una_silobolsa_nueva(decir, granos, rinde, canal):
    r = decir("hoy cosechamos 100 toneladas en el lote 3", HOY_100)
    assert r == "¿A dónde fueron las 100 t de girasol?"
    assert canal.ultimo().opciones == ["En silobolsa", "En un acopio", "Ya vendido"]
    r = decir("En silobolsa")                    # no hay ninguna abierta: es una nueva, con el nombre del campo
    assert r.split("\n") == [
        "Cosecha: 100 t de girasol de Lote 3 (Isleta) el jueves 3/12/2026, a la Silobolsa Isleta-01 (nueva).",
        "El lote lleva 100 t: 2.000 kg/ha en 50 ha.",
        "No hay silobolsas vacías cargadas. No se descuenta stock ni se suma gasto.", "¿La cargo? Si algo está mal, decime qué cambia."]
    assert decir("Sí") == ("Listo, cargué la cosecha: 100 t de girasol de Lote 3 (Isleta) el jueves 3/12/2026, a la Silobolsa "
                           "Isleta-01 (nueva).")
    assert granos()[0] == {"Isleta-01": 100000}
    assert rinde("Isleta/Lote 3") == (100000, 2000)


def test_al_otro_dia_se_sigue_llenando_la_misma(decir, granos, rinde, embolsar):
    embolsar("Isleta-01", "60")
    assert decir("hoy 40 del lote 2", cosecha(fecha_dicha="hoy", lote="2", campo="Isleta", cantidad=40, unidad="t")).startswith("¿A dónde")
    assert decir("en silobolsa") == "¿A qué silobolsa?\n1. Una nueva\n2. Isleta-01 (60 t)"
    r = decir("la isleta 1")
    assert "a la Silobolsa Isleta-01." in r and "La silobolsa queda con 100 t." in r
    assert "El lote lleva 40 t: 800 kg/ha" in r
    decir("sí")
    assert granos()[0] == {"Isleta-01": 100000}
    assert rinde("Isleta/Lote 2") == (40000, 800) and rinde("Isleta/Lote 3") == (60000, 1200)


def test_todo_en_un_mensaje(decir, granos, rinde):
    texto = "terminamos el lote 3, 246 toneladas: 180 al silobolsa, 36 a la Unión Agrícola y 30 al puerto"
    r = decir(texto, cosecha(
        parte("silobolsa", cantidad=180, unidad="t"), parte("acopio", acopio="Unión Agrícola", cantidad=36, unidad="t"),
        parte("vendido", comprador="puerto", cantidad=30, unidad="t"),
        fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=246, unidad="t"))
    assert r.startswith("Carga 3 de 3. ¿A cuántos dólares la tonelada?")
    r = decir("340")
    assert r.startswith("Entendí 3 cargas. Revisalas:")
    assert "1. Cosecha: 180 t de girasol de Lote 3 (Isleta) el jueves 3/12/2026, a la Silobolsa Isleta-01 (nueva).\nEl lote lleva 180 t" in r
    assert "2. Cosecha: 36 t de girasol de Lote 3 (Isleta) el jueves 3/12/2026, a Unión Agrícola (acopio nuevo).\nEl lote lleva 216 t" in r
    assert "vendidas a puerto.\nPrecio: US$ 340 la tonelada.\nEl lote lleva 246 t: 4.920 kg/ha en 50 ha." in r
    assert decir("sí").startswith("Listo, cargué las 3:")
    bolsas, acopios, sin_precio = granos()
    assert bolsas == {"Isleta-01": 180000} and acopios == {"Unión Agrícola": 36000} and not sin_precio
    assert rinde("Isleta/Lote 3") == (246000, 4920)


def test_el_resto_se_calcula_y_lo_que_no_suma_se_pregunta(decir):
    r = decir("100: 60 a la bolsa y el resto a la Unión", cosecha(
        parte("silobolsa", cantidad=60, unidad="t"), parte("acopio", acopio="Unión"), fecha_dicha="hoy", lote="3",
        campo="Isleta", cantidad=100, unidad="t"))
    assert "2. Cosecha: 40 t" in r
    decir("cancelar")
    r = decir("100: 60 y 30", cosecha(
        parte("silobolsa", cantidad=60, unidad="t"), parte("acopio", acopio="Unión", cantidad=30, unidad="t"),
        fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    assert r == "Las partes suman 90 t y dijiste 100 t. ¿Cuántas toneladas fueron a cada lugar?"
    r = decir("60 y 40", cosecha(parte("silobolsa", cantidad=60, unidad="t"), parte("acopio", acopio="Unión", cantidad=40, unidad="t"),
                                 accion="responde"))
    assert "1. Cosecha: 60 t" in r and "2. Cosecha: 40 t" in r


def test_dos_lotes_a_la_misma_bolsa_nueva(decir, modelo, granos, rinde):
    texto = "40 del lote 2 y 60 del 3, las dos a la Casa-01"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("cosecha", "a"), FragmentoCarga("cosecha", "b")])
    for clave, lote, t in (("a", "2", 40), ("b", "3", 60)):
        modelo.extracciones[clave] = cosecha(parte("silobolsa", silobolsa="Casa-01", en_la_casa=True), fecha_dicha="hoy",
                                             lote=lote, campo="Isleta", cantidad=t, unidad="t")
    r = decir(texto)
    assert r.count("Silobolsa Casa-01 (nueva)") == 1 and r.count("Silobolsa Casa-01") == 2
    decir("sí")
    assert granos()[0] == {"Casa-01": 100000}
    assert rinde("Isleta/Lote 2") == (40000, 800) and rinde("Isleta/Lote 3") == (60000, 1200)


def test_dos_bolsas_nuevas_no_llevan_el_mismo_nombre(decir, granos):
    r = decir("dos bolsas", cosecha(parte("silobolsa", silobolsa_nueva=True, cantidad=100, unidad="t"),
                                    parte("silobolsa", silobolsa_nueva=True, cantidad=80, unidad="t"),
                                    fecha_dicha="hoy", lote="3", campo="Isleta"))
    assert "Isleta-01 (nueva)" in r and "Isleta-02 (nueva)" in r
    decir("sí")
    assert granos()[0] == {"Isleta-01": 100000, "Isleta-02": 80000}


# Lo que falta o está mal ----------------------------------------------------------------------------------------------

def test_pregunta_de_a_un_dato(decir):
    assert decir("cosechamos", cosecha()).startswith("¿De qué lote salió?\n1. ")        # sin día, es de hoy (RB-25)
    assert decir("Molino") == "¿Cuántas toneladas salieron?"
    assert decir("95") == "¿A dónde fueron las 95 t de girasol?"
    assert decir("a un acopio") == "¿A qué acopio? Decime el nombre."
    assert "a Unión Agrícola (acopio nuevo)" in decir("a la Unión Agrícola")


def test_kilos_dichos_como_toneladas(decir):
    r = decir("100000 en el 3", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100000))
    assert r == "100.000 t en 50 ha es demasiado. ¿Son 100.000 kilos (100 t)?"
    assert decir("sí").startswith("Cosecha: 100 t de girasol")


def test_sin_siembra_no_se_puede(decir):
    r = decir("lote 9", cosecha(fecha_dicha="hoy", lote="9", cantidad=100, unidad="t"))
    assert "no tiene la siembra cargada" in r and "cargá la siembra" in r


def test_grano_que_no_es_el_sembrado(decir):
    r = decir("soja del 3", cosecha(fecha_dicha="hoy", lote="3", campo="Isleta", grano="soja", cantidad=100, unidad="t"))
    assert r.startswith("Lote 3 (Isleta) no tiene soja. Ese lote está sembrado con girasol.")


def test_nombre_que_ya_esta_en_una_bolsa_vacia(decir, embolsar, pool, est):
    id_ = embolsar("Isleta-01", "60")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        op.cargar_salida(conn, op.preparar_salida(hoy=date(2026, 12, 3), tipo="vaciado", fecha=date(2026, 12, 2), silobolsa_id=id_))
    r = decir("a la isleta 1", cosecha(parte("silobolsa", silobolsa="isleta 1"), fecha_dicha="hoy", lote="3", campo="Isleta",
                                       cantidad=50, unidad="t"))
    assert r == "Ya hay una silobolsa que se llama «Isleta-01». ¿A qué silobolsa?\n1. Una nueva"
    assert "Isleta-02 (nueva)" in decir("una nueva")


def test_si_otro_ocupa_el_nombre_antes_del_si_se_vuelve_a_mostrar(decir, embolsar, granos):
    assert "Isleta-01 (nueva)" in decir("cosecha a bolsa", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta",
                                                                  cantidad=100, unidad="t"))
    embolsar("Isleta-01", "20", lote="Isleta/Lote 2")
    r = decir("sí")
    assert "Isleta-02 (nueva)" in r
    decir("sí")
    assert granos()[0] == {"Isleta-01": 20000, "Isleta-02": 100000}


# Vendido --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("respuesta", ["después", "todavía no sé", "después te digo", "no"])
def test_vendido_sin_precio(decir, granos, respuesta):
    r = decir("camión", cosecha(parte("vendido", cantidad=30, unidad="t"), fecha_dicha="hoy", lote="3", campo="Isleta"))
    assert r == "¿A cuántos dólares la tonelada? Si todavía no lo sabés, decime «después»."
    assert "Precio: queda pendiente." in decir(respuesta)
    decir("sí")
    assert [(s.kg, s.condicion) for s in granos()[2]] == [(30000, 1)]


def test_precio_en_pesos_y_condicion_2(decir, admin, est, dolar_actual):
    dolar_actual(1000)
    r = decir("vendido", cosecha(parte("vendido", cantidad=30, unidad="t", precio=400000, precio_por="t", en_pesos=True,
                                       condicion_2=True), fecha_dicha="hoy", lote="3", campo="Isleta"))
    assert "Precio: $ 400.000 la tonelada (US$ 400, con el dólar a $ 1.000).\nCondición 2." in r
    decir("sí")
    assert admin.execute("select precio_bruto_t_usd, precio_moneda, precio_dicho_t, precio_tipo_cambio, condicion "
                         "from movimiento_grano where establecimiento_id = %s", (est["est"],)).fetchall() == [
        (400, "ARS", 400000, 1000, 2)]


@pytest.mark.parametrize("respuesta, precio", [
    ("$ 435.000", "Precio: $ 435.000 la tonelada (US$ 435,"), ("290.000 pesos", "Precio: $ 290.000 la tonelada (US$ 290,"),
    ("335,5", "Precio: US$ 335,5 la tonelada.")])
def test_el_precio_contestado_en_pesos_o_en_dolares(decir, dolar_actual, respuesta, precio):
    dolar_actual(1000)
    decir("vendido", cosecha(parte("vendido", cantidad=30, unidad="t"), fecha_dicha="hoy", lote="3", campo="Isleta"))
    assert precio in decir(respuesta)


def test_precio_en_pesos_con_su_dolar(decir, embolsar):
    embolsar("Casa-01", "100")
    r = decir("vendí", tipo="venta", fecha_dicha="hoy", cantidad=10, unidad="t", precio=450000, en_pesos=True, tipo_cambio=1500)
    assert "Precio: $ 450.000 la tonelada (US$ 300, con el dólar a $ 1.500)." in r


def test_al_encargado_que_no_ve_precios_no_se_le_pregunta(decir, granos):
    r = decir("camión", cosecha(parte("vendido", cantidad=30, unidad="t"), fecha_dicha="hoy", lote="3", campo="Isleta"),
              quien="encargado")
    assert r.startswith("Cosecha: 30 t") and "Precio: queda pendiente." in r
    decir("sí", quien="encargado")
    assert len(granos()[2]) == 1


# Corregir y deshacer --------------------------------------------------------------------------------------------------

def test_corregir_antes_del_si(decir, granos, embolsar):
    embolsar("Casa-01", "10")
    decir("cosecha", cosecha(parte("silobolsa", silobolsa_nueva=True), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    assert decir("fueron 95", cosecha(cantidad=95, unidad="t", accion="responde")).startswith("Cosecha: 95 t")
    r = decir("fue a la casa 1", cosecha(parte("no_dice", silobolsa="casa 1"), accion="responde"))
    assert "95 t" in r and "a la Silobolsa Casa-01." in r and "queda con 105 t" in r
    r = decir("era del molino", cosecha(lote="molino", accion="responde"))
    assert "de Molino" in r and "El lote lleva 95 t" in r
    decir("sí")
    assert granos()[0] == {"Casa-01": 105000}


def test_corregir_una_ya_cargada_no_la_cuenta_dos_veces(decir, modelo, granos, rinde):
    decir("cosecha", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    decir("sí")
    texto = "me equivoqué, la cosecha fueron 90"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = cosecha(cantidad=90, unidad="t")
    r = decir(texto)
    assert "Así queda:" in r and "Cosecha: 90 t" in r and "Isleta-01" in r and "lleva 90 t" in r
    assert decir("sí").startswith("Listo, corregí la cosecha: 90 t")
    assert granos()[0] == {"Isleta-01": 90000}
    assert rinde("Isleta/Lote 3") == (90000, 1800)


def test_deshacer(decir, granos, rinde):
    decir("cosecha", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    decir("sí")
    assert "100 t de girasol de Lote 3" in decir("deshacer")
    assert decir("sí").startswith("Listo, anulé la cosecha")
    assert granos()[0] == {} and rinde("Isleta/Lote 3") is None


def test_no_se_deshace_si_ya_salio_grano_de_la_bolsa(decir, est, pool, granos):
    decir("cosecha", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    decir("sí")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        bolsa = op.listar_granos(conn).silobolsas[0].id
        op.cargar_salida(conn, op.preparar_salida(hoy=date(2026, 12, 3), tipo="venta", fecha=date(2026, 12, 3), toneladas=10,
                                                  silobolsa_id=bolsa))
    assert decir("deshacer").startswith("No puedo anular tu última carga")
    assert granos()[0] == {"Isleta-01": 90000}


# Lo que sale del grano guardado ---------------------------------------------------------------------------------------

def test_envio_de_una_bolsa_a_un_acopio(decir, granos, embolsar):
    embolsar("Casa-01", "100")
    r = decir("mandé 30 de la casa 1 a la Unión", tipo="envio", fecha_dicha="hoy", silobolsa="casa 1", acopio_destino="Unión Agrícola",
              cantidad=30, unidad="t", camiones=2)
    assert r.split("\n")[:2] == ["Envío: 30 t de girasol de Casa-01 a Unión Agrícola (acopio nuevo), en 2 camiones, el jueves 3/12/2026.",
                                 "En Casa-01 quedan 70 t."]
    assert decir("sí").startswith("Listo, cargué el envío: 30 t")
    assert granos()[:2] == ({"Casa-01": 70000}, {"Unión Agrícola": 30000})


def test_venta_se_pregunta_de_donde_cuanto_y_a_cuanto(decir, granos, embolsar):
    embolsar("Casa-01", "100")
    embolsar("Isleta-01", "50")
    assert decir("vendí girasol", tipo="venta", fecha_dicha="hoy") == (
        "¿De dónde salió el grano?\n1. Casa-01 (girasol, 100 t)\n2. Isleta-01 (girasol, 50 t)")
    assert decir("la de isleta") == "¿Cuántas toneladas salieron? Si fue todo, decime «todo»."
    assert decir("todo").startswith("¿A cuántos dólares la tonelada?")
    r = decir("340 la tonelada")
    assert r.startswith("Venta: 50 t de girasol de Isleta-01, el jueves") and "En Isleta-01 quedan 0 t." in r
    decir("sí")
    assert granos()[0] == {"Casa-01": 100000}


def test_venta_de_mas_avisa_y_se_puede_cargar(decir, granos, embolsar):
    embolsar("Casa-01", "20")
    r = decir("vendí 25", tipo="venta", fecha_dicha="hoy", cantidad=25, unidad="t", precio=34, precio_por="qq")
    assert "Precio: US$ 340 la tonelada." in r and "Ojo: sale más de lo que hay anotado. Queda en -5 t." in r
    decir("sí")
    assert granos()[0] == {"Casa-01": -5000}


def test_alquiler_con_grano(decir, granos, embolsar, rinde):
    embolsar("Casa-01", "100")
    r = decir("a Isleta por el alquiler", tipo="alquiler_grano", fecha_dicha="hoy", silobolsa="Casa-01", cantidad=20, unidad="t",
              campo="Isleta")
    assert r.startswith("Alquiler: 20 t de girasol de Casa-01, por el alquiler de Isleta, el jueves")
    decir("sí")
    assert granos()[0] == {"Casa-01": 80000} and rinde("Isleta/Lote 3") == (100000, 2000)


def test_silobolsa_vacia_saca_lo_que_sobra_y_no_toca_el_rinde(decir, granos, embolsar, rinde):
    embolsar("Casa-01", "100")
    r = decir("se vació la casa 1", tipo="silobolsa_vacia", fecha_dicha="hoy", silobolsa="casa 1")
    assert r.split("\n")[:3] == ["Silobolsa vacía: Casa-01, de girasol, el jueves 3/12/2026.",
                                 "En los papeles quedaban 100 t: salen del stock.", "El rinde de los lotes no cambia."]
    decir("sí")
    assert granos()[0] == {} and rinde("Isleta/Lote 3") == (100000, 2000)


def test_consumo_o_perdida(decir, granos, embolsar, rinde):
    embolsar("Casa-01", "100")
    r = decir("para las vacas", tipo="ajuste_grano", fecha_dicha="hoy", silobolsa="Casa-01", cantidad=3, unidad="t", motivo="consumo")
    assert r.split("\n")[:2] == ["Salida sin venta: 3 t de girasol de Casa-01, por consumo, el jueves 3/12/2026.",
                                 "En Casa-01 quedan 97 t."]
    assert decir("sí").startswith("Listo, cargué la salida: 3 t")
    assert granos() == ({"Casa-01": 97000}, {}, []) and rinde("Isleta/Lote 3") == (100000, 2000)


def test_carta_de_porte_repetida_y_humedad(decir, embolsar):
    embolsar("Casa-01", "100")
    datos = dict(tipo="venta", fecha_dicha="hoy", cantidad=10, unidad="t", precio=300, carta_porte="123-456", patente="AB 123 CD",
                 humedad=10.5)
    r = decir("vendí 10", **datos)
    assert "Humedad: 10,5%.\nCarta de porte: 123-456.\nPatente: AB 123 CD.\nEn Casa-01 quedan 90 t." in r and "Ojo" not in r
    decir("sí")
    assert "Ojo: ya hay otra carga con esa carta de porte." in decir("vendí 10 más", **datos)


# Lo que se confirma es lo que se guarda (revisión de Joni del 28/12/2026) ------------------------------------------------

def varias(modelo, texto, *cargas):
    """Un mensaje con varias cargas: (tipo, lo que extrae el modelo)."""
    fragmentos = [FragmentoCarga(tipo, f"{texto} [{n}]") for n, (tipo, _) in enumerate(cargas)]
    modelo.clasificaciones[texto] = Clasificacion("carga", fragmentos)
    for f, (tipo, extraido) in zip(fragmentos, cargas):
        modelo.extracciones[f.fragmento] = {**dict.fromkeys(SALIDA), **extraido} if tipo in SALIDAS else extraido


def test_vender_todo_se_vuelve_a_mostrar_si_entro_mas(decir, canal, granos, embolsar):
    bolsa = embolsar("Casa-01", "100")
    r = decir("vendí todo", tipo="venta", fecha_dicha="hoy", todo=True, precio=350)
    assert r.startswith("Venta: 100 t")
    embolsar("Casa-01", "40", lote="Isleta/Lote 2", silobolsa_id=bolsa)
    assert decir("sí").startswith("Venta: 140 t")
    assert canal.enviados[-2].texto == "Mientras tanto se cargó otra cosa y cambiaron los números. Fijate de nuevo."
    assert granos()[0] == {"Casa-01": 140000}               # todavía no se vendió nada
    assert decir("sí").startswith("Listo, cargué la venta: 140 t")
    assert granos()[0] == {}


def test_si_cambia_lo_que_queda_se_vuelve_a_mostrar(decir, granos, embolsar):
    bolsa = embolsar("Casa-01", "100")
    assert "quedan 70 t" in decir("vendí 30", tipo="venta", fecha_dicha="hoy", cantidad=30, unidad="t", precio=350)
    embolsar("Casa-01", "40", lote="Isleta/Lote 2", silobolsa_id=bolsa)
    assert "quedan 110 t" in decir("sí")
    decir("sí")
    assert granos()[0] == {"Casa-01": 110000}


def test_enviar_una_parte_y_vender_el_resto(decir, modelo, granos, embolsar):
    embolsar("Casa-01", "100")
    varias(modelo, "mandé 30 y vendí el resto",
           ("envio", dict(fecha_dicha="hoy", silobolsa="Casa-01", acopio_destino="Unión", cantidad=30, unidad="t")),
           ("venta", dict(fecha_dicha="hoy", silobolsa="Casa-01", todo=True, precio=350)))
    r = decir("mandé 30 y vendí el resto")
    assert "Envío: 30 t" in r and "quedan 70 t" in r and "Venta: 70 t" in r and "quedan 0 t" in r and "Ojo" not in r
    assert decir("sí").startswith("Listo, cargué las 2:")
    assert granos()[:2] == ({}, {"Unión": 30000})


def test_embolsar_y_vender_de_la_nueva_en_el_mismo_mensaje(decir, modelo, granos):
    varias(modelo, "coseché 100 a una nueva y vendí 40 de esa",
           ("cosecha", cosecha(parte("silobolsa", silobolsa_nueva=True, cantidad=100, unidad="t"), fecha_dicha="hoy", lote="3",
                               campo="Isleta")),
           ("venta", dict(fecha_dicha="hoy", cantidad=40, unidad="t", precio=350)))
    r = decir("coseché 100 a una nueva y vendí 40 de esa")
    assert "Isleta-01 (nueva)" in r and "Venta: 40 t de girasol de Isleta-01" in r and "quedan 60 t" in r
    assert decir("sí").startswith("Listo, cargué las 2:")
    assert granos()[0] == {"Isleta-01": 60000}


def test_comprar_vacias_y_embolsar_en_el_mismo_mensaje(decir, modelo, admin, est, dolar_actual, granos):
    dolar_actual(1000)
    varias(modelo, "compré 10 silobolsas y embolsé",
           ("cosecha", cosecha(parte("silobolsa", silobolsa_nueva=True, cantidad=100, unidad="t"), fecha_dicha="hoy", lote="3",
                               campo="Isleta")),
           ("compra", {"items": [{"producto": "silobolsas", "cantidad": 10, "unidad": "unidad", "precio": 80, "precio_por": "unidad",
                                  "categoria": "silobolsa"}], "moneda": "USD", "iva": None, "proveedor": None,
                       "fecha_dicha": "hoy", "items_quitar": []}))
    r = decir("compré 10 silobolsas y embolsé")
    assert "Descuenta 1 vacía del stock" in r and "Gasto del establecimiento: US$ 80." in r
    assert decir("sí").startswith("Listo, cargué las 2:")
    assert admin.execute("select s.stock from stock_producto s join producto p on p.id = s.producto_id "
                         "where p.establecimiento_id = %s and p.categoria = 'silobolsa'", (est["est"],)).fetchall() == [(9,)]
    assert admin.execute("select count(*) from movimiento_stock where establecimiento_id = %s and tipo = 'uso' "
                         "and silobolsa_id is not null", (est["est"],)).fetchone() == (1,)


# Los mismos kilos dos veces ---------------------------------------------------------------------------------------------

@pytest.fixture
def armada(pool, est):
    """Una silobolsa cargada antes de que existiera la cosecha, con 80 t del Lote 3."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        return silobolsas.cargar_silobolsa(conn, silobolsas.preparar_silobolsa(
            hoy=date(2026, 12, 3), fecha=date(2026, 12, 2), nombre="Casa-01", cultivo_id=est["cultivos"]["Girasol"], toneladas="80",
            lote_origen_id=est["Isleta/Lote 3"]))


OCHENTA = cosecha(parte("silobolsa", silobolsa="Casa-01"), fecha_dicha="ayer", lote="3", campo="Isleta", cantidad=80, unidad="t")


def test_la_misma_que_ya_estaba_en_la_bolsa_se_une(decir, canal, armada, granos, rinde):
    r = decir("80 a la casa 1", OCHENTA)
    assert r == ("Ya hay 80 t de girasol en la Silobolsa Casa-01, del miércoles 2/12/2026. ¿Las 80 t de ahora son las mismas o es otra?")
    assert canal.ultimo().opciones == ["Es otra", "Es la misma"]
    r = decir("Es la misma")
    assert "no se suman de nuevo" in r and "La silobolsa queda con 80 t." in r and "lleva 80 t: 1.600 kg/ha" in r
    decir("sí")
    assert granos()[0] == {"Casa-01": 80000} and rinde("Isleta/Lote 3") == (80000, 1600)


def test_si_es_otra_se_suma(decir, armada, granos, rinde):
    decir("80 a la casa 1", OCHENTA)
    assert "La silobolsa queda con 160 t." in decir("es otra")
    decir("sí")
    assert granos()[0] == {"Casa-01": 160000} and rinde("Isleta/Lote 3") == (160000, 3200)


def test_corregir_y_deshacer_la_que_se_unio(decir, modelo, armada, granos, rinde):
    decir("80 a la casa 1", OCHENTA)
    decir("la misma")
    decir("sí")
    modelo.elecciones["fueron 85"] = {"accion": "corregir", "cargas": [1]}
    assert "queda con 85 t" in decir("fueron 85", cosecha(cantidad=85, unidad="t"), clasificar="modificar")
    decir("sí")
    assert granos()[0] == {"Casa-01": 85000} and rinde("Isleta/Lote 3") == (85000, 1700)
    decir("deshacer")
    decir("sí")
    assert granos()[0] == {"Casa-01": 80000}


def test_la_misma_cosecha_dos_veces(decir, canal, granos):
    texto = cosecha(parte("acopio", acopio="Unión"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=30, unidad="t")
    decir("30 a la unión", texto)
    decir("sí")
    assert decir("30 a la unión de nuevo", texto).startswith("Ya hay 30 t de girasol en Unión, del jueves 3/12/2026.")
    assert "Cancelá esta" in decir("la misma")
    decir("cancelar")
    assert granos()[1] == {"Unión": 30000}


def test_un_acopio_mal_transcripto_se_pregunta(decir, granos):
    """«Unidad agrícola» es la Unión Agrícola: antes ofrecía crear otro acopio (prueba a fondo del 28/12/2026)."""
    def a(acopio, t):
        return cosecha(parte("acopio", acopio=acopio), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=t, unidad="t")
    decir("30 a la unión", a("Unión Agrícola", 30))
    decir("sí")
    pregunta = "¿A qué acopio? Elegí uno o decime el nombre.\n1. Unión Agrícola\n2. Unidad agrícola (uno nuevo)"
    assert decir("40 a la unidad", a("unidad agrícola", 40)) == pregunta
    assert "a Unión Agrícola." in decir("1")
    decir("sí")
    decir("10 a la unidad", a("unidad agrícola", 10))
    assert "a Unidad agrícola (acopio nuevo)." in decir("2")
    decir("sí")
    assert "(acopio nuevo)" in decir("5 a otro", a("Cargill", 5))        # el que no se parece a ninguno, sin preguntar
    decir("sí")
    assert granos()[1] == {"Cargill": 5000, "Unidad agrícola": 10000, "Unión Agrícola": 70000}


APARTE = {"Unidad agrícola": 20000, "Unión Agrícola": 30000}
ES_UNO_NUEVO = ["uno nuevo", "un acopio nuevo", "es un acopio nuevo", "no", "No.", "No, ese no", "otro", "es otro", "no, otro",
                "no, es otro", "otro nuevo", "otro acopio", "ninguno"]


@pytest.mark.parametrize("contesta", ES_UNO_NUEVO)
def test_que_es_otro_acopio_no_es_un_nombre(decir, granos, contesta):
    """Contestar «no» creaba un acopio llamado «No» (revisión del 29/12/2026)."""
    def a(acopio, t):
        return cosecha(parte("acopio", acopio=acopio), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=t, unidad="t")
    decir("30 a la unión", a("Unión Agrícola", 30))
    decir("sí")
    decir("20 a la unidad", a("unidad agrícola", 20))
    assert "a Unidad agrícola (acopio nuevo)." in decir(contesta)
    decir("sí")
    assert granos()[1] == APARTE


@pytest.mark.parametrize("contesta", ["no", "otro", "un acopio nuevo", "no, es otro"])
@pytest.mark.parametrize("ya_hay", [True, False])
def test_uno_nuevo_sin_decir_cual_se_vuelve_a_preguntar(decir, granos, embolsar, ya_hay, contesta):
    """Sin un nombre dicho no hay cómo llamarlo: no se inventa."""
    embolsar("Casa-01", "100")
    if ya_hay:
        decir("mandé 30", tipo="envio", fecha_dicha="hoy", silobolsa="Casa-01", acopio_destino="Unión", cantidad=30, unidad="t")
        decir("sí")
    pregunta = decir("mandé 20", tipo="envio", fecha_dicha="hoy", silobolsa="Casa-01", cantidad=20, unidad="t")
    assert pregunta.startswith("¿A qué acopio?")
    r = decir(contesta)
    assert "¿A qué acopio?" in r and "(acopio nuevo)" not in r
    assert "a Cargill (acopio nuevo)" in decir("Cargill")


@pytest.mark.parametrize("contesta, queda", [("la unión agrícola", {"Unión Agrícola": 50000}), ("2", APARTE),
                                             *((x, APARTE) for x in ES_UNO_NUEVO)])
def test_un_envio_a_un_acopio_mal_transcripto(decir, granos, embolsar, contesta, queda):
    embolsar("Casa-01", "100")
    decir("mandé 30", tipo="envio", fecha_dicha="hoy", silobolsa="Casa-01", acopio_destino="Unión Agrícola", cantidad=30, unidad="t")
    decir("sí")
    r = decir("mandé 20", tipo="envio", fecha_dicha="hoy", silobolsa="Casa-01", acopio_destino="unidad agrícola", cantidad=20, unidad="t")
    assert "2. Unidad agrícola (uno nuevo)" in r
    decir(contesta)
    decir("sí")
    assert granos()[1] == queda


def test_mas_de_500_en_una_bolsa(decir, embolsar, granos):
    embolsar("Casa-01", "450")
    r = decir("60 más", cosecha(parte("silobolsa", silobolsa="Casa-01"), fecha_dicha="hoy", lote="2", campo="Isleta", cantidad=60,
                                unidad="t"))
    assert r.startswith("Con esto, a la Silobolsa Casa-01 le habrían entrado 510 t. ¿No será otra? ¿A qué silobolsa?")
    assert "(nueva)" in decir("una nueva")


# Corregir sin perder lo que se cargó después ------------------------------------------------------------------------------

def poner(pool, est, precio, quien="dueno"):
    with transaccion(pool, est[quien], est["est"], "panel") as conn:
        id_ = conn.execute("select id from movimiento_grano where hacia = 'vendido' and anulada_en is null").fetchone()[0]
        op.poner_precio(conn, id_, precio)


def precio_guardado(admin, est):
    return admin.execute("select kg, precio_bruto_t_usd from movimiento_grano where establecimiento_id = %s and hacia = 'vendido' "
                         "and anulada_en is null", (est["est"],)).fetchall()


@pytest.mark.parametrize("de_donde", ["bolsa", "lote"])
def test_corregir_la_cantidad_conserva_el_precio_del_panel(decir, modelo, admin, pool, est, embolsar, de_donde):
    if de_donde == "bolsa":
        embolsar("Casa-01", "100")
        decir("vendí 30", tipo="venta", fecha_dicha="hoy", cantidad=30, unidad="t")
    else:
        decir("30 al puerto", cosecha(parte("vendido"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=30, unidad="t"))
    decir("después")
    decir("sí")
    poner(pool, est, "350")
    modelo.elecciones["eran 28"] = {"accion": "corregir", "cargas": [1]}
    kw = dict(cantidad=28, unidad="t")
    r = (decir("eran 28", tipo="venta", clasificar="modificar", **kw) if de_donde == "bolsa" else
         decir("eran 28", cosecha(**kw), clasificar="modificar"))
    assert "Precio: US$ 350 la tonelada." in r
    decir("sí")
    assert precio_guardado(admin, est) == [(28000, 350)]


def test_corregir_el_precio_lo_cambia(decir, modelo, admin, pool, est, embolsar):
    embolsar("Casa-01", "100")
    decir("vendí 30", tipo="venta", fecha_dicha="hoy", cantidad=30, unidad="t", precio=340)
    decir("sí")
    poner(pool, est, "350")
    modelo.elecciones["fue a 345"] = {"accion": "corregir", "cargas": [1]}
    assert "Precio: US$ 345" in decir("fue a 345", tipo="venta", precio=345, clasificar="modificar")
    decir("sí")
    assert precio_guardado(admin, est) == [(30000, 345)]


def test_el_encargado_corrige_sin_ver_ni_cambiar_el_precio_del_dueno(decir, modelo, admin, pool, est, embolsar):
    embolsar("Casa-01", "100")
    decir("vendí 30", tipo="venta", fecha_dicha="hoy", cantidad=30, unidad="t", quien="encargado")
    decir("sí", quien="encargado")
    poner(pool, est, "350")
    modelo.elecciones["eran 28 a 300"] = {"accion": "corregir", "cargas": [1]}
    r = decir("eran 28 a 300", tipo="venta", cantidad=28, unidad="t", precio=300, quien="encargado", clasificar="modificar")
    assert "Precio: queda el que ya está puesto." in r and "350" not in r and "300" not in r
    decir("sí", quien="encargado")
    assert precio_guardado(admin, est) == [(28000, 350)]


# Corregir una cosecha cuando de esa silobolsa ya salió grano (prueba del 29/12/2026) --------------------------------------------

@pytest.fixture
def con_salida(decir, modelo):
    """100 t a la Isleta-01, que arma esa cosecha, y 30 ya vendidas."""
    decir("cosecha", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    decir("sí")
    decir("vendí 30", tipo="venta", fecha_dicha="hoy", cantidad=30, unidad="t", precio=340)
    decir("sí")

    def corregir(texto, *partes, **kw):
        modelo.elecciones[texto] = {"accion": "corregir", "cargas": [2]}
        return decir(texto, cosecha(*partes, **kw), clasificar="modificar")
    return corregir


def test_corregir_con_grano_ya_vendido(con_salida, decir, admin, est, granos, rinde):
    r = con_salida("la cosecha fueron 90", cantidad=90, unidad="t")
    assert "Cosecha: 90 t" in r and "La silobolsa queda con 60 t." in r and "lleva 90 t" in r
    r = decir("sí")
    assert r.startswith("Listo, corregí la cosecha: 90 t") and "(nueva)" not in r
    assert granos()[0] == {"Isleta-01": 60000} and rinde("Isleta/Lote 3") == (90000, 1800)
    assert admin.execute("select kg, revisar from movimiento_grano where establecimiento_id = %s and tipo = 'venta' and "
                         "anulada_en is null", (est["est"],)).fetchall() == [(30000, False)]


@pytest.mark.parametrize("cambio", ["menos", "otra_bolsa"])
def test_si_no_alcanza_para_lo_que_salio_no_queda_esperando(con_salida, decir, canal, granos, rinde, cambio):
    r = (con_salida("fueron 20", cantidad=20, unidad="t") if cambio == "menos" else
         con_salida("fue al acopio", parte("acopio", acopio="Unión")))
    assert r == ("De la Silobolsa Isleta-01 ya salieron 30 t (venta del jueves 3/12/2026), y con ese cambio no alcanza. Si lo que está "
                 "mal es esa salida, corregila primero.\nNo cambié nada: quedó como estaba.")
    assert not canal.ultimo().opciones
    assert granos()[0] == {"Isleta-01": 70000} and rinde("Isleta/Lote 3") == (100000, 2000)
    r = decir("hoy cosechamos 10", cosecha(parte("acopio", acopio="Unión"), fecha_dicha="hoy", lote="molino", cantidad=10, unidad="t"))
    assert r.startswith("Cosecha: 10 t")                     # lo que sigue no se lee como respuesta a la corrección


def test_corregir_dos_veces_aunque_se_deshaga_la_venta(con_salida, decir, modelo, admin, est, pool, granos):
    con_salida("fueron 90", cantidad=90, unidad="t")
    decir("sí")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        op.anular_salida(conn, conn.execute("select id from movimiento_grano where tipo = 'venta' and anulada_en is null").fetchone()[0])
    modelo.elecciones["fueron 95"] = {"accion": "corregir", "cargas": [1]}
    r = decir("fueron 95", cosecha(cantidad=95, unidad="t"), clasificar="modificar")
    assert "Cosecha: 95 t" in r and "Isleta-01" in r
    decir("sí")
    assert granos()[0] == {"Isleta-01": 95000}


def test_corregir_con_la_bolsa_ya_vacia_no_queda_esperando(con_salida, decir, modelo):
    decir("se vació", tipo="silobolsa_vacia", fecha_dicha="hoy", silobolsa="Isleta-01")
    decir("sí")
    modelo.elecciones["la cosecha fueron 90"] = {"accion": "corregir", "cargas": [3]}
    r = decir("la cosecha fueron 90", cosecha(cantidad=90, unidad="t"), clasificar="modificar")
    assert "ya se dio por vacía: primero hay que deshacer eso" in r and r.endswith("No cambié nada: quedó como estaba.")


# Fracciones, la misma bolsa y respuestas que no se entendían (prueba del 29/12/2026) ---------------------------------------

def test_la_mitad_y_la_mitad(decir, granos):
    r = decir("85 mitad y mitad", cosecha(parte("silobolsa", cantidad=0.5, unidad="parte"), parte("silobolsa", cantidad=0.5, unidad="parte"),
                                          fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=85, unidad="t"))
    assert "42,5 t" in r and "Isleta-01" in r and "Isleta-02" in r and "reparto" not in r
    decir("sí")
    assert granos()[0] == {"Isleta-01": 42500, "Isleta-02": 42500}


def test_tres_tercios_suman_justo(decir, granos):
    tercio = dict(cantidad=0.33, unidad="parte")
    decir("100 en tres", cosecha(*[parte("silobolsa", **tercio)] * 3, fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    decir("sí")
    assert sum(granos()[0].values()) == 100000 and len(granos()[0]) == 3


def test_los_kilos_de_un_camion_no_se_leen_como_miles(decir, granos):
    """30.125 kilos son 30,125 t: con tres decimales, el borrador se leía como treinta mil toneladas."""
    r = decir("camión de 30.125 kilos", cosecha(parte("acopio", acopio="Unión"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=30125,
                                                unidad="kg"))
    assert r.startswith("Cosecha: 30,125 t")
    decir("sí")
    assert granos()[1] == {"Unión": 30125}


def test_un_tercio_y_el_resto(decir):
    r = decir("90, un tercio al acopio", cosecha(parte("acopio", acopio="Unión", cantidad=0.333, unidad="parte"), parte("silobolsa"),
                                                 fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=90, unidad="t"))
    assert "Cosecha: 30 t" in r and "Cosecha: 60 t" in r


def test_la_mitad_sin_decir_la_otra(decir):
    r = decir("la mitad a la unión", cosecha(parte("acopio", acopio="Unión", cantidad=0.5, unidad="parte"), fecha_dicha="hoy", lote="3",
                                             campo="Isleta", cantidad=80, unidad="t"))
    assert "¿A dónde fueron las 40 t de girasol?" in r


def test_la_mitad_sin_el_total(decir):
    mitad = dict(cantidad=0.5, unidad="parte")
    decir("mitades", cosecha(parte("silobolsa", **mitad), parte("acopio", acopio="Unión", **mitad), fecha_dicha="hoy", lote="3", campo="Isleta"))
    r = decir("fueron 80", cosecha(cantidad=80, unidad="t", accion="responde"))
    assert r.count("40 t") >= 2


def test_vender_la_mitad_de_la_bolsa(decir, embolsar, granos):
    embolsar("Casa-01", "85")
    r = decir("vendí la mitad de la casa 1", tipo="venta", fecha_dicha="hoy", silobolsa="casa 1", cantidad=0.5, unidad="parte", precio=340)
    assert r.startswith("Venta: 42,5 t") and "En Casa-01 quedan 42,5 t." in r
    decir("sí")
    assert granos()[0] == {"Casa-01": 42500}


def test_se_contesta_la_mitad(decir, embolsar):
    embolsar("Casa-01", "80")
    assert "¿Cuántas toneladas salieron?" in decir("mandé a la unión", tipo="envio", fecha_dicha="hoy", acopio_destino="Unión")
    assert "40 t" in decir("la mitad")


def test_a_la_misma_bolsa(decir, embolsar, granos):
    embolsar("Casa-01", "10")
    embolsar("Casa-02", "20", lote="La Loma/Molino")
    r = decir("otras 30 a la misma", cosecha(parte("silobolsa", silobolsa="la misma bolsa"), fecha_dicha="hoy", lote="3", campo="Isleta",
                                             cantidad=30, unidad="t"))
    assert "a la Silobolsa Casa-01." in r and "queda con 40 t" in r


def test_a_la_misma_sin_saber_cual_se_pregunta(decir, embolsar):
    embolsar("Casa-01", "10")
    embolsar("Casa-02", "20")
    r = decir("a la misma", cosecha(parte("silobolsa", silobolsa="la misma"), fecha_dicha="hoy", lote="molino", cantidad=30, unidad="t"))
    assert "¿A qué silobolsa?" in r


def test_sin_vacias_se_avisa_una_vez_por_dia(decir):
    aviso = "No hay silobolsas vacías cargadas."
    decir("primera", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100, unidad="t"))
    assert aviso in decir("fueron 90", cosecha(cantidad=90, unidad="t", accion="responde"))
    assert "Listo" in decir("sí")
    assert aviso not in decir("segunda", cosecha(parte("silobolsa", silobolsa_nueva=True), fecha_dicha="hoy", lote="molino", cantidad=50,
                                                 unidad="t"))


@pytest.mark.parametrize("respuesta", ["sí", "no"])
def test_si_o_no_a_una_lista_pide_el_numero(decir, embolsar, respuesta):
    embolsar("Casa-01", "10")
    pregunta = decir("cosecha", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=30, unidad="t"))
    assert "\n1. " in pregunta
    assert decir(respuesta, cosecha(accion="cancelar")) == f"Contestame con el número de la lista. {pregunta}"


def test_repetir_un_dato_que_ya_esta_no_es_no_entendi(decir, embolsar):
    embolsar("Casa-01", "10")
    decir("cosecha", cosecha(parte("silobolsa", silobolsa="casa 1"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=30, unidad="t"))
    r = decir("son 30 toneladas", cosecha(cantidad=30, unidad="t", accion="responde"))
    assert r.startswith("Eso ya lo tengo así:") and "30 t" in r and "No entendí" not in r


def test_lo_que_no_se_puede_ofrece_cancelar(decir, canal):
    assert "no tiene la siembra cargada" in decir("del 9", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="9", campo="La Loma", cantidad=30,
                                                                    unidad="t"))
    assert canal.ultimo().opciones == ["Cancelar"]


def test_sin_grano_guardado(decir):
    assert "No tengo grano guardado para sacar." in decir("vendí", tipo="venta", fecha_dicha="hoy")


# Consultas ------------------------------------------------------------------------------------------------------------

def preguntar(decir, modelo, texto, **consulta):
    modelo.clasificaciones[texto] = Clasificacion("consulta")
    modelo.consultas[texto] = consulta
    return decir(texto)


def test_cuanto_rindio(decir, modelo, embolsar):
    assert preguntar(decir, modelo, "¿rindió?", consulta="rinde", lote="3", campo="Isleta").startswith("No hay ninguna cosecha cargada en")
    embolsar("Casa-01", "100")
    embolsar("Casa-02", "60", lote="Isleta/Lote 2")
    r = preguntar(decir, modelo, "¿cuánto rindió el 3?", consulta="rinde", lote="3", campo="Isleta")
    assert r.startswith("Cosechado en") and "100 t, 2.000 kg/ha en 50 ha." in r
    assert r.endswith("Cómo está hoy:\n- Sin vender: 100 t")
    r = preguntar(decir, modelo, "¿cuánto cosechamos?", consulta="rinde")
    assert r.startswith("Cosechado: 160 t en 2 lotes:\n- Lote 2 (Isleta), Girasol") and "60 t, 1.200 kg/ha" in r


def test_el_grano_guardado_incluye_los_acopios(decir, modelo, embolsar):
    embolsar("Casa-01", "100")
    decir("mandé 30", tipo="envio", fecha_dicha="hoy", acopio_destino="Unión Agrícola", cantidad=30, unidad="t")
    decir("sí")
    decir("vendí 10", tipo="venta", fecha_dicha="hoy", silobolsa="Casa-01", cantidad=10, unidad="t")
    decir("después")
    decir("sí")
    r = preguntar(decir, modelo, "¿qué hay guardado?", consulta="silobolsas")
    assert r.split("\n") == ["Tenés 1 silobolsa (60 t):", "- Silobolsa Casa-01: 60 t de girasol, en la casa", "En acopios:",
                             "- Unión Agrícola: 30 t de girasol", "Falta el precio de 1 venta (10 t).",
                             "Para saber cuánta plata es, falta el precio de referencia de girasol. " + consulta_granos.DONDE_PRECIO]


def test_historial_y_quien_cargo(decir, modelo):
    decir("cosecha", cosecha(parte("silobolsa"), fecha_dicha="hoy", lote="3", campo="Isleta", cantidad=100.5, unidad="t"))
    decir("sí")
    r = preguntar(decir, modelo, "¿qué se hizo?", consulta="historial", lote="3", campo="Isleta", pregunta="que_se_hizo", periodo="este_mes")
    assert "3/12/2026: Cosecha de 100,5 t de girasol a la Silobolsa Isleta-01." in r
    r = preguntar(decir, modelo, "¿quién la cargó?", consulta="quien_cargo", tipo_carga="grano")
    assert r.startswith("Cosecha de 100,5 t de girasol a la Silobolsa Isleta-01 del 3/12/2026 en")


# Piezas sueltas -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("dicho, cuales", [
    ("casa 1", [0]), ("la Casa-01", [0]), ("silobolsa casa 01", [0]), ("la 1", [0, 2]), ("la de isleta", [2]), ("la 7", []),
    ("silobolsa 3", [3]), ("la bolsa", []), ("isleta 2", [])])
def test_buscar_bolsa(dicho, cuales):
    assert _buscar_bolsa(dicho, ["Casa-01", "Casa-02", "Isleta-01", "Silobolsa 3"]) == cuales


@pytest.mark.parametrize("dicho, nombre", [("isleta 3", "Isleta-03"), ("la Casa-12", "Casa-12"), ("la 5", None),
                                           ("silobolsa del fondo", "Del fondo"), ("bolsa", None)])
def test_nombre_nuevo(dicho, nombre):
    assert _nombre_nuevo(dicho) == nombre


def test_formato():
    texto = ("Cosecha: 100 t de girasol de Lote 3 el jueves 3/12/2026, a la Silobolsa Isleta-01 (nueva).\n"
             "El lote lleva 100 t: 2.000 kg/ha en 50 ha.\n¿La cargo? Si algo está mal, decime qué cambia.")
    assert formatear(texto).startswith("🌻 *Cosecha:* 100 t")
    assert formatear("Silobolsa vacía: Casa-01, de girasol, el jueves 3/12/2026.\n¿La cargo?").startswith("🌾 *Silobolsa vacía:*")
    assert formatear("Listo, cargué la cosecha: 100 t de girasol.") == "✅ Listo, cargué la cosecha: 100 t de girasol. 🌻"


@pytest.mark.parametrize("grano, emoji", [("soja", "🫘"), ("girasol", "🌻"), ("maíz", "🌽"), ("sorgo", "🌾"), ("trigo", "🌾")])
def test_cada_grano_lleva_su_emoji(grano, emoji):
    """La soja salía con un girasol (Maxi, 28/12/2026)."""
    assert formatear(f"Cosecha: 100 t de {grano} de Lote 3, a Unión.\n¿La cargo?").startswith(f"{emoji} *Cosecha:*")
    assert formatear(f"Listo, cargué la cosecha: 100 t de {grano} de Lote 3.").endswith(emoji)
    assert formatear(f"Cosechado en el Lote 3, {grano.capitalize()} 2026/27: 100 t.\n- Vendido: 100 t").startswith(emoji)
    assert formatear("Cosechado: 60 t de girasol 2026/27, 80 t de soja 2026/27 en 2 lotes:\n- Lote 3").startswith("🌾")


@pytest.mark.parametrize("tipo", ["cosecha", *SALIDAS])
def test_los_esquemas_entran_en_los_limites_de_la_api(tipo):
    """La API acepta hasta 16 parámetros que pueden ir en null por pedido; una corrección suma otros dos campos."""
    def uniones(esquema):
        propias = isinstance(esquema.get("type"), list) or "anyOf" in esquema
        return propias + sum(uniones(p) for p in esquema.get("properties", {}).values()) + (
            uniones(esquema["items"]) if "items" in esquema else 0)
    assert uniones(EXTRACTORES[tipo][1]) <= 14


# La silobolsa vacía que se usa (RF-19) --------------------------------------------------------------------------------

@pytest.fixture
def vacias(admin, pool, est, dolar_actual):
    """Diez silobolsas vacías en stock, a US$ 80. Devuelve cuántas quedan cuando se la llama."""
    dolar_actual(1000)
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        p = productos.crear_producto(conn, nombre="Silobolsas", categoria="silobolsa", unidad="unidad")
        compras.cargar_compra(conn, compras.preparar_compra(hoy=date(2026, 12, 3), fecha=date(2026, 12, 1), moneda="USD",
                                                            items=[compras.preparar_item(0, p, None, "10", "80")]))
    return lambda: admin.execute("select stock from stock_producto where producto_id = %s", (p,)).fetchone()[0]


def test_la_bolsa_nueva_descuenta_una_vacia_con_su_gasto(decir, vacias):
    r = decir("60 a una bolsa nueva", cosecha(parte("silobolsa", silobolsa_nueva=True, cantidad=60, unidad="t"),
                                              fecha_dicha="hoy", lote="lote 3", campo="Isleta", grano="girasol"))
    assert "Descuenta 1 vacía del stock: Silobolsas." in r and "Gasto del establecimiento: US$ 80." in r
    decir("sí")
    assert vacias() == 9
    # Sumarle grano a la que ya está no gasta otra.
    r = decir("40 a la isleta 01", cosecha(parte("silobolsa", silobolsa="isleta 01", cantidad=40, unidad="t"),
                                           fecha_dicha="hoy", lote="lote 3", campo="Isleta", grano="girasol"))
    assert "vacía" not in r
    decir("sí")
    assert vacias() == 9


def test_se_puede_pedir_que_no_descuente_la_vacia(decir, vacias):
    r = decir("60 a una bolsa nueva que ya cargué", cosecha(
        parte("silobolsa", silobolsa_nueva=True, no_descontar_vacia=True, cantidad=60, unidad="t"),
        fecha_dicha="hoy", lote="lote 3", campo="Isleta", grano="girasol"))
    assert "Descuenta" not in r and "No hay silobolsas vacías" not in r
    decir("sí")
    assert vacias() == 10


# Campañas -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def vieja(admin, est, embolsar):
    """Una silobolsa con girasol del año pasado."""
    est["ciclos"]["viejo"] = admin.execute(
        "insert into ciclo (establecimiento_id, lote_id, cultivo_id, estado, campana_anio, fecha_inicio, ha_limpias) "
        "values (%s, %s, %s, 'abierto', 2025, '2025-07-20', 50) returning id",
        (est["est"], est["La Loma/Lote 9"], est["cultivos"]["Girasol"])).fetchone()[0]
    return embolsar("Isleta-01", "80", lote="viejo")


def test_no_ofrece_ni_usa_la_silobolsa_de_otra_campana(decir, granos, vieja):
    decir("hoy cosechamos 100 toneladas en el lote 3", HOY_100)
    assert "Isleta-02 (nueva)" in decir("En silobolsa")
    decir("No")
    r = decir("100 del lote 3 a la isleta 1", cosecha(parte("silobolsa", cantidad=100, unidad="t", silobolsa="isleta 1"),
                                                      fecha_dicha="hoy", lote="3", campo="Isleta"))
    assert "La Silobolsa Isleta-01 tiene girasol 2025/26. Elegí otra o una nueva." in r
    assert "Isleta-02 (nueva)" in decir("una nueva")
    decir("sí")
    assert granos()[0] == {"Isleta-01": 80000, "Isleta-02": 100000}


def test_las_consultas_separan_las_campanas(decir, modelo, pool, est, vieja, embolsar):
    embolsar("Casa-01", "60")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        acopio = op.acopio_por_nombre(conn, "Unión Agrícola")
        op.cargar_salida(conn, op.preparar_salida(hoy=date(2026, 12, 3), tipo="envio", fecha=date(2026, 12, 2), toneladas="20",
                                                  silobolsa_id=vieja, acopio_destino_id=acopio))
    r = preguntar(decir, modelo, "¿qué hay guardado?", consulta="silobolsas")
    assert r.startswith("Tenés 2 silobolsas (60 t de girasol 2026/27, 60 t de girasol 2025/26):\n")
    assert "- Isleta-01: 60 t de girasol 2025/26" in r.replace("Silobolsa ", "") and "- Unión Agrícola: 20 t de girasol 2025/26" in r
    r = preguntar(decir, modelo, "¿cuánto cosechamos?", consulta="rinde")
    assert "60 t de girasol 2026/27" in r.split("\n")[0] and "80 t de girasol 2025/26" in r.split("\n")[0]
