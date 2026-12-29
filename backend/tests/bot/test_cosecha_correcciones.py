"""Lo que encontró Joni al revisar las cosechas por WhatsApp (29/12/2026; RF-13, RN-10, RN-32, RB-07).

Corregir no puede cargar kilos de más ni cambiar lo que no se tocó. Las fracciones, «la misma» y el total se leen con todo el
mensaje.
"""
from datetime import date

import pytest
from bot.test_cosecha_bot import (con_salida, cosecha, decir, embolsar, est, granos, parte, precio_guardado,  # noqa: F401
                                  rinde, varias)
from micampo.db import transaccion
from micampo.operaciones import granos as op

MITAD = dict(cantidad=0.5, unidad="parte")
LOTE_3 = dict(fecha_dicha="hoy", lote="3", campo="Isleta")


@pytest.fixture
def corregir(decir, modelo):  # noqa: F811
    """Corrige la carga número n de las que lista el bot (la 1 es la última)."""
    def _corregir(texto, n, *partes, tipo="cosecha", **kw):
        modelo.elecciones[texto] = {"accion": "corregir", "cargas": [n]}
        if tipo == "cosecha":
            return decir(texto, cosecha(*partes, **kw), clasificar="modificar")
        return decir(texto, tipo=tipo, clasificar="modificar", **kw)
    return _corregir


@pytest.fixture
def revisar(admin, est):  # noqa: F811
    def _revisar():
        return admin.execute("select kg, revisar from movimiento_grano where establecimiento_id = %s and tipo = 'venta' "
                             "and anulada_en is null", (est["est"],)).fetchall()
    return _revisar


# 1. Corregir una cosecha repartiéndola ---------------------------------------------------------------------------------------

def t(n):
    return dict(cantidad=n, unidad="t")


def al_acopio_y_a_la_bolsa(acopio, bolsa):
    return parte("acopio", acopio="Unión", **t(acopio)), parte("silobolsa", silobolsa="Isleta-01", **t(bolsa))


def test_repartir_una_cosecha_con_grano_ya_vendido(con_salida, decir, granos, rinde, revisar):  # noqa: F811
    r = con_salida("fueron 40 al acopio y 60 a la isleta", *al_acopio_y_a_la_bolsa(40, 60))
    assert r.startswith("Entendí 2 cargas.") and "La silobolsa queda con 30 t." in r and "El lote lleva 100 t" in r
    assert "160" not in r
    decir("sí")
    assert rinde("Isleta/Lote 3") == (100000, 2000)
    assert granos()[:2] == ({"Isleta-01": 30000}, {"Unión": 40000})
    assert revisar() == [(30000, False)]


def test_repartir_una_cosecha_sin_salidas(decir, corregir, granos, rinde):  # noqa: F811
    decir("cosecha", cosecha(parte("silobolsa"), **LOTE_3, **t(100)))
    decir("sí")
    r = corregir("fueron 40 al acopio y 60 a la isleta", 1, *al_acopio_y_a_la_bolsa(40, 60))
    assert "El lote lleva 100 t" in r and "160" not in r
    decir("sí")
    assert rinde("Isleta/Lote 3") == (100000, 2000)
    assert granos()[:2] == ({"Isleta-01": 60000}, {"Unión": 40000})


def test_si_entre_todas_las_partes_no_alcanza_no_se_corrige_ninguna(con_salida, decir, canal, granos, rinde):  # noqa: F811
    r = con_salida("fueron 80 al acopio y 20 a la isleta", *al_acopio_y_a_la_bolsa(80, 20))
    assert r == ("De la Silobolsa Isleta-01 ya salieron 30 t (venta del jueves 3/12/2026), y con ese cambio no alcanza. Si lo que está "
                 "mal es esa salida, corregila primero.\nNo cambié nada: quedó como estaba.")
    assert not canal.ultimo().opciones
    decir("sí")
    assert rinde("Isleta/Lote 3") == (100000, 2000) and granos()[:2] == ({"Isleta-01": 70000}, {})


def test_si_sale_grano_antes_del_si_se_mira_de_nuevo(con_salida, decir, est, pool, granos, rinde):  # noqa: F811
    con_salida("fueron 40 al acopio y 60 a la isleta", *al_acopio_y_a_la_bolsa(40, 60))
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        bolsa, cultivo = conn.execute("select id, cultivo_id from silobolsa where anulada_en is null").fetchone()
        op.cargar_salida(conn, op.preparar_salida(hoy=date(2026, 12, 3), tipo="venta", fecha=date(2026, 12, 3), toneladas=50,
                                                  silobolsa_id=bolsa, cultivo_id=cultivo))
    assert decir("sí").endswith("No cambié nada: quedó como estaba.")
    assert rinde("Isleta/Lote 3") == (100000, 2000) and granos()[:2] == ({"Isleta-01": 20000}, {})


@pytest.mark.parametrize("saca, kg, lugares", [("la 1 no", 60000, ({"Isleta-01": 30000}, {})), ("la 2 no", None, None)])
def test_sacar_una_parte_no_deja_la_cosecha_vieja(con_salida, decir, granos, rinde, saca, kg, lugares):  # noqa: F811
    """Lo que queda sigue reemplazando a la cosecha: nunca se suma. Y si sin esa parte no alcanza, no se cambia nada."""
    con_salida("fueron 40 al acopio y 60 a la isleta", *al_acopio_y_a_la_bolsa(40, 60))
    r = decir(saca)
    if kg is None:
        assert r.endswith("No cambié nada: quedó como estaba.")
        assert rinde("Isleta/Lote 3") == (100000, 2000) and granos()[:2] == ({"Isleta-01": 70000}, {})
        return
    assert "Corrijo la cosecha que cargaste" in r and "El lote lleva 60 t" in r
    decir("sí")
    assert rinde("Isleta/Lote 3")[0] == kg and granos()[:2] == lugares


def test_cancelar_mientras_se_pregunta_un_dato_cancela_toda_la_correccion(decir, corregir, granos, rinde):  # noqa: F811
    decir("cosecha", cosecha(parte("silobolsa"), **LOTE_3, **t(100)))
    decir("sí")
    r = corregir("40 vendidas y 60 a la isleta", 1, parte("vendido", **t(40)), parte("silobolsa", silobolsa="Isleta-01", **t(60)))
    assert "¿A cuántos dólares la tonelada?" in r
    assert "Cosecha" not in decir("cancelar")
    decir("sí")
    assert rinde("Isleta/Lote 3") == (100000, 2000) and granos()[0] == {"Isleta-01": 100000}


def test_corregir_despues_una_de_las_partes_sigue_mirando_lo_que_salio(con_salida, decir, corregir, granos):  # noqa: F811
    con_salida("fueron 40 al acopio y 60 a la isleta", *al_acopio_y_a_la_bolsa(40, 60))
    decir("sí")
    r = corregir("a la isleta fueron 20", 1, **t(20))
    assert "ya salieron 30 t" in r and r.endswith("No cambié nada: quedó como estaba.")
    assert granos()[0] == {"Isleta-01": 30000}


# 2. Lo cargado queda en toneladas --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("dicho, cuanto", [(MITAD, 50000), (dict(todo=True), 100000)])
def test_corregir_el_precio_no_cambia_las_toneladas(decir, corregir, embolsar, admin, est, dicho, cuanto):  # noqa: F811
    bolsa = embolsar("Casa-01", "100")
    decir("vendí", tipo="venta", fecha_dicha="hoy", silobolsa="casa 1", precio=340, **dicho)
    decir("sí")
    embolsar("Casa-01", "20", lote="Isleta/Lote 2", silobolsa_id=bolsa)
    r = corregir("fue a 350", 1, tipo="venta", precio=350)
    assert f"Venta: {cuanto // 1000} t" in r and "US$ 350" in r
    decir("sí")
    assert precio_guardado(admin, est) == [(cuanto, 350)]


# 3. Dos mitades del mismo mensaje ---------------------------------------------------------------------------------------------

def test_la_mitad_y_la_otra_mitad_son_iguales(decir, modelo, embolsar, granos):  # noqa: F811
    embolsar("Casa-01", "100.001")
    m = dict(fecha_dicha="hoy", silobolsa="Casa-01", **MITAD)
    varias(modelo, "mitad vendida y mitad al acopio", ("venta", dict(precio=350, **m)), ("envio", dict(acopio_destino="Unión", **m)))
    r = decir("mitad vendida y mitad al acopio")
    assert "Venta: 50 t" in r and "Envío: 50,001 t" in r and "Ojo" not in r
    decir("sí")
    assert granos()[:2] == ({}, {"Unión": 50001})


def test_un_tercio_y_un_cuarto_son_de_lo_que_habia(decir, modelo, embolsar, granos):  # noqa: F811
    embolsar("Casa-01", "120")
    m = dict(fecha_dicha="hoy", silobolsa="Casa-01", unidad="parte")
    varias(modelo, "un tercio y un cuarto", ("venta", dict(precio=350, cantidad=0.33, **m)),
           ("envio", dict(acopio_destino="Unión", cantidad=0.25, **m)))
    r = decir("un tercio y un cuarto")
    assert "Venta: 40 t" in r and "Envío: 30 t" in r and "quedan 50 t" in r


def test_la_mitad_de_dos_bolsas_no_se_mezcla(decir, modelo, embolsar):  # noqa: F811
    embolsar("Casa-01", "100")
    embolsar("Casa-02", "60", lote="Isleta/Lote 2")
    ventas = [("venta", dict(fecha_dicha="hoy", silobolsa=b, precio=350, **MITAD)) for b in ("Casa-01", "Casa-02")]
    varias(modelo, "la mitad de cada una", *ventas)
    r = decir("la mitad de cada una")
    assert "Venta: 50 t" in r and "Venta: 30 t" in r


# 4. Un acopio en negativo ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("queda, negativo", [(50, True), (90, False)])
def test_bajar_una_cosecha_de_acopio_ya_vendida(decir, corregir, granos, revisar, queda, negativo):  # noqa: F811
    decir("cosecha", cosecha(parte("acopio", acopio="Unión"), **LOTE_3, **t(100)))
    decir("sí")
    decir("vendí 80", tipo="venta", fecha_dicha="hoy", acopio="Unión", precio=340, **t(80))
    decir("sí")
    r = corregir("eran menos", 2, **t(queda))
    assert ("Ojo: de Unión ya salió más de lo que entra con este cambio. Queda en -30 t. Revisalo." in r) is negativo
    assert decir("sí").startswith("Listo, corregí la cosecha")
    assert granos()[1] == {"Unión": (queda - 80) * 1000}
    assert revisar() == [(80000, negativo)]


def test_repartir_una_cosecha_de_acopio_avisa_una_vez(decir, corregir, granos, revisar):  # noqa: F811
    decir("cosecha", cosecha(parte("acopio", acopio="Unión"), **LOTE_3, **t(100)))
    decir("sí")
    decir("vendí 80", tipo="venta", fecha_dicha="hoy", acopio="Unión", precio=340, **t(80))
    decir("sí")
    r = corregir("60 a la unión y 40 a una bolsa", 2, parte("acopio", acopio="Unión", **t(60)),
                 parte("silobolsa", silobolsa_nueva=True, **t(40)))
    assert r.count("Queda en -20 t") == 1
    assert decir("sí").startswith("Listo, cargué las 2:")    # el aviso ya se había mostrado: no se pregunta de nuevo
    assert granos()[1] == {"Unión": -20000} and revisar() == [(80000, True)]


# 5. «A la misma», del mismo mensaje -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("primera, nombre, queda", [(dict(silobolsa="Casa-02", silobolsa_nueva=True), "Casa-02", 90000),
                                                    (dict(silobolsa_nueva=True), "Isleta-01", 90000),
                                                    (dict(silobolsa="Casa-03"), "Casa-03", 95000)])
def test_la_misma_es_la_que_se_nombro_en_el_mensaje(decir, modelo, embolsar, granos, primera, nombre, queda):  # noqa: F811
    embolsar("Casa-03", "5", lote="Isleta/Lote 2")
    embolsar("Casa-01", "10")
    varias(modelo, "60 y 30 a la misma",
           ("cosecha", cosecha(parte("silobolsa", **primera), **t(60), **LOTE_3)),
           ("cosecha", cosecha(parte("silobolsa", silobolsa="la misma"), **t(30), **LOTE_3)))
    r = decir("60 y 30 a la misma")
    assert r.count(f"a la Silobolsa {nombre}") == 2 and "a la Silobolsa Casa-01" not in r
    assert "El lote lleva 70 t" in r and "El lote lleva 100 t" in r
    assert decir("sí").startswith("Listo, cargué las 2:")
    assert granos()[0][nombre] == queda and granos()[0]["Casa-01"] == 10000


# 6. Corregir el total -----------------------------------------------------------------------------------------------------------------

def test_corregir_el_total_reparte_de_nuevo(decir, granos):  # noqa: F811
    r = decir("5000 mitad y mitad", cosecha(parte("silobolsa", **MITAD), parte("silobolsa", **MITAD), **LOTE_3, **t(5000)))
    assert r == "5.000 t en 50 ha es demasiado. ¿Son 5.000 kilos (5 t)?"
    r = decir("eran 200 en total", cosecha(accion="responde", **t(200)))
    assert r.count("Cosecha: 100 t") == 2
    decir("sí")
    assert granos()[0] == {"Isleta-01": 100000, "Isleta-02": 100000}


def test_si_eran_kilos_tambien_se_reparte(decir):  # noqa: F811
    decir("90000 mitad y mitad", cosecha(parte("silobolsa", **MITAD), parte("silobolsa", **MITAD), **LOTE_3, **t(90000)))
    assert decir("sí").count("Cosecha: 45 t") == 2


@pytest.mark.parametrize("partes, espera", [
    ([parte("silobolsa", **MITAD), parte("acopio", acopio="Unión", **MITAD)], ["Cosecha: 60 t", "Cosecha: 60 t"]),
    ([parte("silobolsa", **t(30)), parte("acopio", acopio="Unión")], ["Cosecha: 30 t", "Cosecha: 90 t"]),
    ([parte("silobolsa", **t(30)), parte("acopio", acopio="Unión", **t(70))], None)])
def test_corregir_el_total_cuando_ya_se_mostraron(decir, modelo, partes, espera):  # noqa: F811
    """Con las dos cargas a la vista, «eran 120 en total» es de las dos juntas, no de cada una."""
    decir("cosecha", cosecha(*partes, **LOTE_3, **t(100)))
    modelo.elecciones["eran 120 en total"] = {"accion": "corregir", "cargas": [1, 2]}
    r = decir("eran 120 en total", cosecha(**t(120)))
    if espera is None:                           # se habían dicho los kilos de las dos: no se inventa el reparto
        assert r.startswith("Decime cuál y qué cambia.")
        return
    for una in set(espera):
        assert r.count(una) == espera.count(una)


def test_corregir_una_parte_y_despues_el_total_se_pregunta(decir, modelo):  # noqa: F811
    decir("cosecha", cosecha(parte("silobolsa", **MITAD), parte("acopio", acopio="Unión", **MITAD), **LOTE_3, **t(100)))
    modelo.extracciones["fueron 40"] = cosecha(**t(40))
    assert "Cosecha: 40 t" in decir("la 1 fueron 40")
    modelo.elecciones["eran 120 en total"] = {"accion": "corregir", "cargas": [2, 1]}
    assert decir("eran 120 en total", cosecha(**t(120))).startswith("Decime cuál y qué cambia.")


# 7. Un precio en algo que no es una venta -----------------------------------------------------------------------------------------------

NO_VA = "El precio no va en un envío: no lo anoto. Cuando lo vendas, decime cuánto y a qué precio."


def test_un_precio_en_un_envio_se_contesta(decir, embolsar, granos):  # noqa: F811
    embolsar("Casa-01", "100")
    envio = dict(tipo="envio", fecha_dicha="hoy", silobolsa="casa 1", acopio_destino="Unión", **t(30))
    assert NO_VA not in decir("mandé 30", **envio)
    for texto in ("a 340 dólares", "a 340 la tonelada"):     # las dos veces que lo dice
        r = decir(texto, tipo="envio", precio=340, accion="responde")
        assert r.startswith("Envío: 30 t") and NO_VA in r
    assert NO_VA not in decir("fueron 28", tipo="envio", accion="responde", **t(28))
    decir("sí")
    assert granos()[:2] == ({"Casa-01": 72000}, {"Unión": 28000})


def test_el_precio_dicho_de_entrada_o_al_corregir_un_envio(decir, corregir, embolsar):  # noqa: F811
    embolsar("Casa-01", "100")
    r = decir("mandé 30 a 340", tipo="envio", fecha_dicha="hoy", silobolsa="casa 1", acopio_destino="Unión", precio=340, **t(30))
    assert NO_VA in r
    decir("sí")
    r = corregir("fue a 350", 1, tipo="envio", precio=350)
    assert NO_VA in r and "Con eso no cambia nada." in r
