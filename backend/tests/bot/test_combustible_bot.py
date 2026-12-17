"""Compras de gasoil por el bot: borrador, confirmación, lo que falta, corrección, permisos por rol e idempotencia.

RF-45, RN-01, RN-15, RN-16; RB-02, RB-07, RB-08, RB-09, RB-18, RB-25; HU-02, HU-04, HU-08.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento


@pytest.fixture
def est(admin, dolar_actual):
    dolar_actual(1200)
    datos = crear_establecimiento(admin, "Bot gasoil")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    return datos


FRASE = "hoy trajeron 5000 litros de gasoil a 2050 pesos el litro"
EXTRAIDO = {"litros": 5000, "precio_litro": 2050, "total": None, "moneda": "ARS", "fecha_dicha": "hoy"}


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.extracciones.update({
        FRASE: EXTRAIDO,
        "ayer trajeron gasoil": {"litros": None, "precio_litro": None, "total": None, "moneda": None,
                                 "fecha_dicha": "ayer"},
        "trajeron 3000 litros de gasoil": {"litros": 3000, "fecha_dicha": None},
        "eran 4000 litros": {"litros": 4000},
        "300 litros de gasoil a 1,25 dólares": {"litros": 300, "precio_litro": 1.25, "moneda": "USD"},
    })


def cargas(admin, est):
    return admin.execute(
        "select fecha, litros, moneda, precio_litro, total, total_usd, creado_por, origen, mensaje_id "
        "from combustible where establecimiento_id = %s and anulada_en is null order by creado_en",
        (est["est"],)).fetchall()


def test_carga_completa_con_confirmacion_del_dueno(worker, canal, admin, enviar, est):
    """RF-45: el ejemplo del diseño. Nada se guarda hasta el Sí; el dueño ve el total en pesos y en US$."""
    m = enviar(est["tel_dueno"], FRASE)
    worker.procesar_todo()
    pregunta = canal.ultimo()
    assert pregunta.texto == ("Gasoil: 5.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.\n"
                              "Total: $ 10.250.000 (US$ 8.541,67).\n¿La cargo? Si algo está mal, decime qué cambia.")
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert cargas(admin, est) == []

    enviar(est["tel_dueno"], "Sí")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Listo, cargué el gasoil: 5.000 litros el jueves 3/12/2026."
    assert cargas(admin, est) == [(date(2026, 12, 3), Decimal("5000.00"), "ARS", Decimal("2050.0000"), None,
                                   Decimal("8541.67"), est["dueno"], "bot", m)]
    assert admin.execute("select count(*) from auditoria where tabla = 'combustible' and mensaje_id = %s",
                         (m,)).fetchone()[0] == 1


def test_el_encargado_sin_costos_ve_lo_que_dijo_y_nada_calculado(worker, canal, admin, enviar, est):
    """RB-18, HU-08: sin el total ni los US$. El precio que él mismo dijo sí se repite (decisión del 6/12/2026)."""
    enviar(est["tel_encargado"], FRASE)
    worker.procesar_todo()
    texto = canal.ultimo().texto
    assert texto == "Gasoil: 5.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.\n¿La cargo? Si algo está mal, decime qué cambia."
    assert "US$" not in texto and "Total" not in texto
    enviar(est["tel_encargado"], "si")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Listo, cargué el gasoil: 5.000 litros el jueves 3/12/2026."
    assert cargas(admin, est)[0][6] == est["encargado"]


def test_el_encargado_con_costos_ve_el_total(worker, canal, admin, enviar, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    enviar(est["tel_encargado"], FRASE)
    worker.procesar_todo()
    assert "Total: $ 10.250.000 (US$ 8.541,67)." in canal.ultimo().texto


def test_pregunta_solo_lo_que_falta(worker, canal, admin, enviar, est):
    """RB-08: falta litros y precio. Se responde con el número solo, sin pasar por el modelo."""
    tel = est["tel_dueno"]
    enviar(tel, "ayer trajeron gasoil")
    worker.procesar_todo()
    assert canal.ultimo().texto == "¿Cuántos litros de gasoil?"
    enviar(tel, "5.000 litros")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("¿A cuánto el litro?")
    enviar(tel, "total 10.250.000")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 5.000 litros el miércoles 2/12/2026.\n"
                                    "Total de la factura: $ 10.250.000.\nEn dólares: US$ 8.541,67.\n¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(tel, "dale")
    worker.procesar_todo()
    assert cargas(admin, est)[0][:5] == (date(2026, 12, 2), Decimal("5000.00"), "ARS", None, Decimal("10250000.00"))


def test_precio_por_litro_respondido_en_dolares(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    enviar(tel, "trajeron 3000 litros de gasoil")
    worker.procesar_todo()
    enviar(tel, "a 1,30 dólares el litro")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Gasoil: 3.000 litros el jueves 3/12/2026.\nPrecio: US$ 1,3 el litro.")


def test_en_dolares(worker, canal, admin, enviar, est):
    enviar(est["tel_dueno"], "300 litros de gasoil a 1,25 dólares")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 300 litros el jueves 3/12/2026.\nPrecio: US$ 1,25 el litro.\n"
                                    "Total: US$ 375.\n¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(est["tel_dueno"], "si")
    worker.procesar_todo()
    assert cargas(admin, est)[0][2:6] == ("USD", Decimal("1.2500"), None, Decimal("375.00"))


def test_corregir_un_dato(worker, canal, admin, enviar, est, modelo):
    """HU-02: con Corregir se pide el dato y se vuelve a confirmar, sin repetir todo."""
    tel = est["tel_dueno"]
    enviar(tel, FRASE)
    worker.procesar_todo()
    enviar(tel, "Corregir")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Decime el dato correcto. Por ejemplo: «fueron 4000 litros», «a 2100 el litro» "
                                    "o «fue ayer».")
    enviar(tel, "eran 4000 litros")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Gasoil: 4.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.")
    assert modelo.llamadas[-1][3]["litros"] == "5000"     # al modelo le llega el borrador actual
    enviar(tel, "si")
    worker.procesar_todo()
    assert cargas(admin, est)[0][1] == Decimal("4000.00")


def test_un_dato_invalido_se_vuelve_a_preguntar(worker, canal, admin, enviar, est, modelo):
    """Las reglas son las del panel (preparar_combustible): el mensaje es el mismo."""
    modelo.extracciones["0 litros de gasoil a 2000"] = {"litros": 0, "precio_litro": 2000}
    enviar(est["tel_dueno"], "0 litros de gasoil a 2000")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Los litros tienen que ser más que cero. ¿Cuántos litros de gasoil?"
    assert cargas(admin, est) == []


def test_el_mismo_mensaje_dos_veces_genera_una_sola_carga(worker, canal, admin, enviar, est):
    """HU-04 / RB-02."""
    tel = est["tel_dueno"]
    enviar(tel, FRASE, id_canal=f"wamid.gasoil-{est['est']}")
    enviar(tel, FRASE, id_canal=f"wamid.gasoil-{est['est']}")
    worker.procesar_todo()
    enviar(tel, "si", id_canal=f"wamid.gasoil-si-{est['est']}")
    enviar(tel, "si", id_canal=f"wamid.gasoil-si-{est['est']}")
    worker.procesar_todo()
    assert len(cargas(admin, est)) == 1


def test_cancelar_no_carga_nada(worker, canal, admin, enviar, est):
    enviar(est["tel_dueno"], FRASE)
    worker.procesar_todo()
    enviar(est["tel_dueno"], "Cancelar")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Listo, no la cargué."
    assert cargas(admin, est) == []


# ---- Sin precio: precio de referencia del gasoil (decisión del 13/12/2026) ------------------------------------------

SIN_PRECIO = "trajeron 3000 litros de gasoil"


def cargar(worker, enviar, tel, frase):
    enviar(tel, frase)
    worker.procesar_todo()
    enviar(tel, "si")
    worker.procesar_todo()


@pytest.fixture
def frases_anteriores(modelo):
    modelo.extracciones.update({
        "el 1/12 trajeron 1000 litros de gasoil a 1900": {"litros": 1000, "precio_litro": 1900, "moneda": "ARS",
                                                "fecha_dicha": "1/12"},
        "el 2/12 trajeron 1000 litros de gasoil a 2000": {"litros": 1000, "precio_litro": 2000, "moneda": "ARS",
                                                "fecha_dicha": "2/12"},
        "el 1/12 trajeron 1000 litros de gasoil a 2500": {"litros": 1000, "precio_litro": 2500, "moneda": "ARS",
                                                "fecha_dicha": "1/12"},
        "ayer 400 litros de gasoil, total 500 dólares": {"litros": 400, "total": 500, "moneda": "USD", "fecha_dicha": "ayer"},
        "a 2100 el litro": {"precio_litro": 2100},
        "eran 2500 litros": {"litros": 2500, "precio_litro": "2000.0000", "moneda": "ARS"},   # repite el borrador
    })


def test_sin_precio_se_valua_al_ultimo_precio_cargado(worker, canal, admin, enviar, est, frases_anteriores):
    """El dueño ve el precio de referencia y de qué carga sale, para corregirlo; se carga con ese precio."""
    tel = est["tel_dueno"]
    cargar(worker, enviar, tel, "el 1/12 trajeron 1000 litros de gasoil a 1900")
    cargar(worker, enviar, tel, "el 2/12 trajeron 1000 litros de gasoil a 2000")
    enviar(tel, SIN_PRECIO)
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 3.000 litros el jueves 3/12/2026.\n"
                                    "Precio: $ 2.000 el litro, el último cargado (del miércoles 2/12/2026).\n"
                                    "Total: $ 6.000.000 (US$ 5.000).\n¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(tel, "si")
    worker.procesar_todo()
    assert cargas(admin, est)[-1][1:5] == (Decimal("3000.00"), "ARS", Decimal("2000.0000"), None)


def test_el_encargado_sin_costos_no_ve_el_precio_de_referencia(worker, canal, admin, enviar, est,
                                                              frases_anteriores):
    """RB-18: el número no lo dijo él, así que no se le muestra; la carga igual se valúa."""
    cargar(worker, enviar, est["tel_dueno"], "el 2/12 trajeron 1000 litros de gasoil a 2000")
    enviar(est["tel_encargado"], SIN_PRECIO)
    worker.procesar_todo()
    texto = canal.ultimo().texto
    assert texto == "Gasoil: 3.000 litros el jueves 3/12/2026.\nPrecio: el último que se cargó.\n¿La cargo? Si algo está mal, decime qué cambia."
    enviar(est["tel_encargado"], "si")
    worker.procesar_todo()
    assert cargas(admin, est)[-1][3:7] == (Decimal("2000.0000"), None, Decimal("5000.00"), est["encargado"])


def test_sin_cargas_anteriores_pregunta_el_precio(worker, canal, admin, enviar, est):
    enviar(est["tel_dueno"], SIN_PRECIO)
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("¿A cuánto el litro?")


def test_el_orden_es_por_fecha_de_la_compra(worker, canal, admin, enviar, est, frases_anteriores):
    """Como en los productos: una factura vieja cargada tarde no pisa un precio más nuevo."""
    tel = est["tel_dueno"]
    cargar(worker, enviar, tel, "el 2/12 trajeron 1000 litros de gasoil a 2000")
    cargar(worker, enviar, tel, "el 1/12 trajeron 1000 litros de gasoil a 2500")
    enviar(tel, SIN_PRECIO)
    worker.procesar_todo()
    assert "Precio: $ 2.000 el litro" in canal.ultimo().texto


def test_una_carga_anulada_no_cuenta(worker, canal, admin, enviar, est, frases_anteriores):
    tel = est["tel_dueno"]
    cargar(worker, enviar, tel, "el 1/12 trajeron 1000 litros de gasoil a 1900")
    cargar(worker, enviar, tel, "el 2/12 trajeron 1000 litros de gasoil a 2000")
    admin.execute("update combustible set anulada_en = now(), anulada_por = %s, motivo_anulacion = 'error' "
                  "where establecimiento_id = %s and precio_litro = 2000", (est["dueno"], est["est"]))
    enviar(tel, SIN_PRECIO)
    worker.procesar_todo()
    assert "Precio: $ 1.900 el litro" in canal.ultimo().texto


def test_de_una_carga_con_total_sale_el_precio_por_litro_en_su_moneda(worker, canal, admin, enviar, est,
                                                                      frases_anteriores):
    tel = est["tel_dueno"]
    cargar(worker, enviar, tel, "ayer 400 litros de gasoil, total 500 dólares")
    enviar(tel, SIN_PRECIO)
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 3.000 litros el jueves 3/12/2026.\n"
                                    "Precio: US$ 1,25 el litro, el último cargado (del miércoles 2/12/2026).\n"
                                    "Total: US$ 3.750.\n¿La cargo? Si algo está mal, decime qué cambia.")


def test_corregir_el_precio_de_referencia(worker, canal, admin, enviar, est, frases_anteriores):
    """El precio dicho reemplaza al de referencia, en pesos aunque el de referencia estuviera en dólares."""
    tel = est["tel_dueno"]
    cargar(worker, enviar, tel, "ayer 400 litros de gasoil, total 500 dólares")
    enviar(tel, SIN_PRECIO)
    worker.procesar_todo()
    enviar(tel, "Corregir")
    worker.procesar_todo()
    enviar(tel, "a 2100 el litro")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 3.000 litros el jueves 3/12/2026.\nPrecio: $ 2.100 el litro.\n"
                                    "Total: $ 6.300.000 (US$ 5.250).\n¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(tel, "si")
    worker.procesar_todo()
    assert cargas(admin, est)[-1][2:5] == ("ARS", Decimal("2100.0000"), None)


def test_el_modelo_repite_el_precio_del_borrador_y_sigue_siendo_de_referencia(worker, canal, admin, enviar, est,
                                                                              frases_anteriores):
    """Si al corregir otro dato el modelo devuelve el mismo precio, no se toma como dicho por el encargado."""
    cargar(worker, enviar, est["tel_dueno"], "el 2/12 trajeron 1000 litros de gasoil a 2000")
    tel = est["tel_encargado"]
    enviar(tel, SIN_PRECIO)
    worker.procesar_todo()
    enviar(tel, "Corregir")
    worker.procesar_todo()
    enviar(tel, "eran 2500 litros")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 2.500 litros el jueves 3/12/2026.\nPrecio: el último que se cargó.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")


def test_el_precio_confirmado_no_cambia_si_entra_otra_compra(worker, canal, admin, enviar, est, frases_anteriores):
    """Lo que se muestra es lo que se carga: el precio queda fijo en el borrador hasta el Sí."""
    cargar(worker, enviar, est["tel_dueno"], "el 2/12 trajeron 1000 litros de gasoil a 2000")
    enviar(est["tel_encargado"], SIN_PRECIO)
    worker.procesar_todo()
    cargar(worker, enviar, est["tel_dueno"], FRASE)        # 2050, del 3/12
    enviar(est["tel_encargado"], "si")
    worker.procesar_todo()
    assert cargas(admin, est)[-1][3] == Decimal("2000.0000")


def test_no_usa_el_precio_de_otro_establecimiento(worker, canal, admin, enviar, est, frases_anteriores):
    """RNF-16: el gasoil de otro establecimiento no cuenta."""
    otro = crear_establecimiento(admin, "Bot gasoil otro")
    tel_otro = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    cargar(worker, enviar, tel_otro, "el 2/12 trajeron 1000 litros de gasoil a 2000")
    enviar(est["tel_dueno"], SIN_PRECIO)
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("¿A cuánto el litro?")
