"""Compras de gasoil por el bot: borrador, confirmación, lo que falta, corrección, permisos por rol e idempotencia.

RF-45, RN-01, RN-11, RN-16; RB-02, RB-07, RB-08, RB-09, RB-18, RB-25; HU-02, HU-04, HU-08.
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
                              "Total: $ 10.250.000 (US$ 8.541,67).\nEl precio queda como nota: no suma a los costos.\n¿La cargo? Si algo está mal, decime qué cambia.")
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
    assert texto == "Gasoil: 5.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.\nEl precio queda como nota: no suma a los costos.\n¿La cargo? Si algo está mal, decime qué cambia."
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
    """RB-08: faltan los litros. El precio es opcional: no se pregunta (decisión del 21/12/2026)."""
    tel = est["tel_dueno"]
    enviar(tel, "ayer trajeron gasoil")
    worker.procesar_todo()
    assert canal.ultimo().texto == "¿Cuántos litros de gasoil?"
    enviar(tel, "5.000 litros")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 5.000 litros el miércoles 2/12/2026.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(tel, "dale")
    worker.procesar_todo()
    assert cargas(admin, est)[0][:6] == (date(2026, 12, 2), Decimal("5000.00"), "ARS", None, None, None)


def test_con_el_total_de_la_factura(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["5000 litros de gasoil, total 10.250.000"] = {"litros": 5000, "total": 10250000}
    enviar(est["tel_dueno"], "5000 litros de gasoil, total 10.250.000")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 5.000 litros el jueves 3/12/2026.\n"
                                    "Total de la factura: $ 10.250.000.\nEn dólares: US$ 8.541,67.\n"
                                    "El precio queda como nota: no suma a los costos.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(est["tel_dueno"], "dale")
    worker.procesar_todo()
    assert cargas(admin, est)[0][3:6] == (None, Decimal("10250000.00"), Decimal("8541.67"))


@pytest.mark.parametrize("respuesta, esperado", [
    ("a 1,30 dólares el litro", "Gasoil: 3.000 litros el jueves 3/12/2026.\nPrecio: US$ 1,3 el litro."),
    ("total 10.250.000", "Gasoil: 3.000 litros el jueves 3/12/2026.\nTotal de la factura: $ 10.250.000."),
    ("sin precio", "Gasoil: 3.000 litros el jueves 3/12/2026.\n¿La cargo?"),
])
def test_un_precio_invalido_se_pregunta_y_se_puede_dejar_sin_precio(worker, canal, enviar, est, modelo, respuesta,
                                                                   esperado):
    modelo.extracciones["3000 litros de gasoil a 0 pesos"] = {"litros": 3000, "precio_litro": 0}
    enviar(est["tel_dueno"], "3000 litros de gasoil a 0 pesos")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("El precio por litro tiene que ser más que cero. ¿A cuánto el litro?")
    enviar(est["tel_dueno"], respuesta)
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith(esperado)


def test_en_dolares(worker, canal, admin, enviar, est):
    enviar(est["tel_dueno"], "300 litros de gasoil a 1,25 dólares")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 300 litros el jueves 3/12/2026.\nPrecio: US$ 1,25 el litro.\n"
                                    "Total: US$ 375.\nEl precio queda como nota: no suma a los costos.\n¿La cargo? Si algo está mal, decime qué cambia.")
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


# ---- Sin precio: no se pregunta ni se inventa (decisión del 21/12/2026) ---------------------------------------------

SIN_PRECIO = "trajeron 3000 litros de gasoil"


def cargar(worker, enviar, tel, frase):
    enviar(tel, frase)
    worker.procesar_todo()
    enviar(tel, "si")
    worker.procesar_todo()


@pytest.mark.parametrize("rol", ["dueno", "encargado"])
def test_sin_precio_se_carga_directo_aunque_haya_un_precio_anterior(worker, canal, admin, enviar, est, rol):
    cargar(worker, enviar, est["tel_dueno"], FRASE)
    enviar(est["tel_" + rol], SIN_PRECIO)
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Gasoil: 3.000 litros el jueves 3/12/2026.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(est["tel_" + rol], "si")
    worker.procesar_todo()
    assert cargas(admin, est)[-1][1:7] == (Decimal("3000.00"), "ARS", None, None, None, est[rol])


def test_agregar_el_precio_al_corregir_y_sacarlo(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones.update({"a 2100 el litro": {"precio_litro": 2100}, "sacale el precio": {"precio_litro": 2100}})
    tel = est["tel_dueno"]
    for texto in (SIN_PRECIO, "Corregir", "a 2100 el litro"):
        enviar(tel, texto)
        worker.procesar_todo()
    assert "Precio: $ 2.100 el litro.\nTotal: $ 6.300.000 (US$ 5.250)." in canal.ultimo().texto
    for texto in ("Corregir", "sacale el precio"):
        enviar(tel, texto)
        worker.procesar_todo()
    assert "recio" not in canal.ultimo().texto and "Total" not in canal.ultimo().texto
    enviar(tel, "si")
    worker.procesar_todo()
    assert cargas(admin, est)[-1][2:6] == ("ARS", None, None, None)
