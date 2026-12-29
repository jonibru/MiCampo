"""Gasoil por el bot, comprado y traído: borrador, confirmación, saldo a favor, lo que falta, corrección, permisos por
rol e idempotencia.

RF-45, RN-01, RN-11, RN-16, RN-32; RB-02, RB-07, RB-08, RB-09, RB-18, RB-25; HU-02, HU-04, HU-08.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot.cargas.combustible import Combustible, _movimiento_dicho
from micampo.bot.modelo import Clasificacion, FragmentoCarga


@pytest.fixture
def est(admin, dolar_actual):
    dolar_actual(1200)
    datos = crear_establecimiento(admin, "Bot gasoil")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    return datos


FRASE = "hoy compré 5000 litros de gasoil a 2050 pesos el litro"
EXTRAIDO = {"movimiento": "compra", "litros": 5000, "precio_litro": 2050, "total": None, "moneda": "ARS",
            "fecha_dicha": "hoy"}


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.extracciones.update({
        FRASE: EXTRAIDO,
        "ayer trajeron gasoil": {"movimiento": "entrega", "litros": None, "precio_litro": None, "total": None, "moneda": None,
                                 "fecha_dicha": "ayer"},
        "trajeron 3000 litros de gasoil": {"movimiento": "entrega", "litros": 3000, "fecha_dicha": None},
        "compré 3000 litros de gasoil": {"movimiento": "compra", "litros": 3000},
        "eran 4000 litros": {"litros": 4000},
        "compré 300 litros de gasoil a 1,25 dólares": {"movimiento": "compra", "litros": 300, "precio_litro": 1.25,
                                                       "moneda": "USD"},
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
    assert pregunta.texto == ("Compra de gasoil: 5.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.\n"
                              "Total: $ 10.250.000 (US$ 8.541,67).\nEl precio queda como nota: no suma a los costos.\n"
                              "Con esta compra tenés 5.000 l a favor.\n"
                              "¿La cargo? Si algo está mal, decime qué cambia.")
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert cargas(admin, est) == []

    enviar(est["tel_dueno"], "Sí")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Listo, cargué el gasoil: compra de 5.000 litros el jueves 3/12/2026."
    assert cargas(admin, est) == [(date(2026, 12, 3), Decimal("5000.00"), "ARS", Decimal("2050.0000"), None,
                                   Decimal("8541.67"), est["dueno"], "bot", m)]
    assert admin.execute("select count(*) from auditoria where tabla = 'combustible' and mensaje_id = %s",
                         (m,)).fetchone()[0] == 1


def test_el_encargado_sin_costos_ve_lo_que_dijo_y_nada_calculado(worker, canal, admin, enviar, est):
    """RB-18, HU-08: sin el total ni los US$. El precio que él mismo dijo sí se repite (decisión del 6/12/2026)."""
    enviar(est["tel_encargado"], FRASE)
    worker.procesar_todo()
    texto = canal.ultimo().texto
    assert texto == ("Compra de gasoil: 5.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.\n"
                     "El precio queda como nota: no suma a los costos.\nCon esta compra tenés 5.000 l a favor.\n"
                     "¿La cargo? Si algo está mal, decime qué cambia.")
    assert "US$" not in texto and "Total" not in texto
    enviar(est["tel_encargado"], "si")
    worker.procesar_todo()
    assert canal.ultimo().texto == "Listo, cargué el gasoil: compra de 5.000 litros el jueves 3/12/2026."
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
    assert canal.ultimo().texto == ("Gasoil que trajeron: 5.000 litros el miércoles 2/12/2026.\n"
                                    "Ojo: no tenías gasoil a favor. Fijate si falta cargar una compra.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(tel, "dale")
    worker.procesar_todo()
    assert cargas(admin, est)[0][:6] == (date(2026, 12, 2), Decimal("5000.00"), "ARS", None, None, None)


def test_con_el_total_de_la_factura(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["compré 5000 litros de gasoil, total 10.250.000"] = {"movimiento": "compra", "litros": 5000,
                                                                             "total": 10250000}
    enviar(est["tel_dueno"], "compré 5000 litros de gasoil, total 10.250.000")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Compra de gasoil: 5.000 litros el jueves 3/12/2026.\n"
                                    "Total de la factura: $ 10.250.000.\nEn dólares: US$ 8.541,67.\n"
                                    "El precio queda como nota: no suma a los costos.\n"
                                    "Con esta compra tenés 5.000 l a favor.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(est["tel_dueno"], "dale")
    worker.procesar_todo()
    assert cargas(admin, est)[0][3:6] == (None, Decimal("10250000.00"), Decimal("8541.67"))


@pytest.mark.parametrize("respuesta, esperado", [
    ("a 1,30 dólares el litro", "Compra de gasoil: 3.000 litros el jueves 3/12/2026.\nPrecio: US$ 1,3 el litro."),
    ("total 10.250.000", "Compra de gasoil: 3.000 litros el jueves 3/12/2026.\nTotal de la factura: $ 10.250.000."),
    ("sin precio", "Compra de gasoil: 3.000 litros el jueves 3/12/2026.\nCon esta compra tenés 3.000 l a favor.\n¿La cargo?"),
])
def test_un_precio_invalido_se_pregunta_y_se_puede_dejar_sin_precio(worker, canal, enviar, est, modelo, respuesta,
                                                                   esperado):
    modelo.extracciones["compré 3000 litros de gasoil a 0 pesos"] = {"movimiento": "compra", "litros": 3000,
                                                                     "precio_litro": 0}
    enviar(est["tel_dueno"], "compré 3000 litros de gasoil a 0 pesos")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("El precio por litro tiene que ser más que cero. ¿A cuánto el litro?")
    enviar(est["tel_dueno"], respuesta)
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith(esperado)


def test_en_dolares(worker, canal, admin, enviar, est):
    enviar(est["tel_dueno"], "compré 300 litros de gasoil a 1,25 dólares")
    worker.procesar_todo()
    assert canal.ultimo().texto == ("Compra de gasoil: 300 litros el jueves 3/12/2026.\nPrecio: US$ 1,25 el litro.\n"
                                    "Total: US$ 375.\nEl precio queda como nota: no suma a los costos.\n"
                                    "Con esta compra tenés 300 l a favor.\n"
                                    "¿La cargo? Si algo está mal, decime qué cambia.")
    enviar(est["tel_dueno"], "si")
    worker.procesar_todo()
    assert cargas(admin, est)[0][2:6] == ("USD", Decimal("1.2500"), None, Decimal("375.00"))


def test_rn01_cambiar_de_moneda_no_toca_el_precio_dicho(worker, canal, admin, enviar, est, modelo):
    """El gasoil no pasa importes de una moneda a otra: ir y volver deja el mismo número."""
    modelo.extracciones["era en pesos"] = {"moneda": "ARS"}
    modelo.extracciones["era en dólares"] = {"moneda": "USD"}
    for texto in ("compré 300 litros de gasoil a 1,25 dólares", *("era en pesos", "era en dólares") * 2):
        enviar(est["tel_dueno"], texto)
        worker.procesar_todo()
        assert ("Precio: $ 1,25 el litro" if texto == "era en pesos" else "Precio: US$ 1,25 el litro") in canal.ultimo().texto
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
    assert canal.ultimo().texto == ("Decime el dato correcto. Por ejemplo: «fueron 4000 litros», «no, me los "
                                    "trajeron» o «fue ayer».")
    enviar(tel, "eran 4000 litros")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith(
        "Compra de gasoil: 4.000 litros el jueves 3/12/2026.\nPrecio: $ 2.050 el litro.")
    assert modelo.llamadas[-1][3]["litros"] == "5000"     # al modelo le llega el borrador actual
    enviar(tel, "si")
    worker.procesar_todo()
    assert cargas(admin, est)[0][1] == Decimal("4000.00")


def test_un_dato_invalido_se_vuelve_a_preguntar(worker, canal, admin, enviar, est, modelo):
    """Las reglas son las del panel (preparar_combustible): el mensaje es el mismo."""
    modelo.extracciones["compré 0 litros de gasoil a 2000"] = {"movimiento": "compra", "litros": 0,
                                                               "precio_litro": 2000}
    enviar(est["tel_dueno"], "compré 0 litros de gasoil a 2000")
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

SIN_PRECIO = "compré 3000 litros de gasoil"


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
    assert canal.ultimo().texto == ("Compra de gasoil: 3.000 litros el jueves 3/12/2026.\n"
                                    "Con esta compra tenés 8.000 l a favor.\n"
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


# ---- Comprado y traído (decisión del 23/12/2026) ---------------------------------------------------------------------

LA_CARGO = "\n¿La cargo? Si algo está mal, decime qué cambia."
BOTONES = ["Los compré", "Me los trajeron", "Las dos cosas"]


def movimientos(admin, est):
    return [(tipo, int(litros)) for tipo, litros in admin.execute(
        "select tipo, litros from combustible where establecimiento_id = %s and anulada_en is null order by creado_en",
        (est["est"],)).fetchall()]


def decir(worker, canal, enviar, tel, *textos):
    for texto in textos:
        enviar(tel, texto)
        worker.procesar_todo()
    return canal.ultimo().texto


def test_compre_y_lo_van_trayendo(worker, canal, admin, enviar, est, modelo):
    """La cuenta completa: cada confirmación dice cuánto queda a favor, y si trajeron de más avisa y carga igual."""
    modelo.extracciones.update({f"trajeron {n} litros de gasoil": {"movimiento": "entrega", "litros": n}
                                for n in (1000, 2000, 2500, 100)})
    tel = est["tel_dueno"]
    assert "\nCon esta compra tenés 5.000 l a favor." in decir(worker, canal, enviar, tel, FRASE)
    decir(worker, canal, enviar, tel, "si")
    assert decir(worker, canal, enviar, tel, "trajeron 2000 litros de gasoil") == (
        "Gasoil que trajeron: 2.000 litros el jueves 3/12/2026.\nTe quedan 3.000 l a favor." + LA_CARGO)
    assert canal.ultimo().opciones == ["Sí", "Corregir", "Cancelar"]
    assert decir(worker, canal, enviar, tel, "si") == \
        "Listo, cargué el gasoil: trajeron 2.000 litros el jueves 3/12/2026."
    assert "\nNo te queda nada a favor." in decir(worker, canal, enviar, tel, "trajeron 3000 litros de gasoil")
    decir(worker, canal, enviar, tel, "Cancelar")
    decir(worker, canal, enviar, tel, "trajeron 1000 litros de gasoil", "si")
    assert "\nOjo: tenías 2.000 l a favor, son 500 l de más. Fijate si falta cargar una compra.\n" in decir(
        worker, canal, enviar, tel, "trajeron 2500 litros de gasoil")
    decir(worker, canal, enviar, tel, "si")
    assert "\nOjo: con esto ya son 600 l que trajeron de más. Fijate si falta cargar una compra.\n" in decir(
        worker, canal, enviar, tel, "trajeron 100 litros de gasoil")
    decir(worker, canal, enviar, tel, "si")
    assert movimientos(admin, est) == [("compra", 5000), ("entrega", 2000), ("entrega", 1000), ("entrega", 2500),
                                       ("entrega", 100)]
    modelo.extracciones["compré 500 litros de gasoil"] = {"movimiento": "compra", "litros": 500}
    assert "\nOjo: aun con esta compra, trajeron 100 l de más. Fijate si falta cargar otra.\n" in decir(
        worker, canal, enviar, tel, "compré 500 litros de gasoil")
    modelo.extracciones["eran 600"] = {"litros": 600}
    assert "\nCon esta compra no te queda nada a favor: ya te la trajeron toda.\n" in decir(
        worker, canal, enviar, tel, "eran 600")


def test_comprado_y_traido_en_el_momento(worker, canal, admin, enviar, est, modelo):
    """Una sola carga, con su precio: el saldo no se mueve."""
    frase = "compré 1000 litros de gasoil a 2000 y ya los trajeron"
    modelo.extracciones[frase] = {"movimiento": "compra_entregada", "litros": 1000, "precio_litro": 2000}
    tel = est["tel_dueno"]
    assert decir(worker, canal, enviar, tel, frase) == (
        "Gasoil comprado y traído: 1.000 litros el jueves 3/12/2026.\nPrecio: $ 2.000 el litro.\n"
        "Total: $ 2.000.000 (US$ 1.666,67).\nEl precio queda como nota: no suma a los costos." + LA_CARGO)
    decir(worker, canal, enviar, tel, "Cancelar", FRASE, "si")
    assert "\nSeguís con 5.000 l a favor.\n" in decir(worker, canal, enviar, tel, frase)
    assert decir(worker, canal, enviar, tel, "si") == \
        "Listo, cargué el gasoil: compra de 1.000 litros, ya traídos, el jueves 3/12/2026."
    assert movimientos(admin, est) == [("compra", 5000), ("compra_entregada", 1000)]


@pytest.mark.parametrize("respuesta, movimiento, titulo", [
    ("Los compré", "compra", "Compra de gasoil"), ("Me los trajeron", "entrega", "Gasoil que trajeron"),
    ("Las dos cosas", "compra_entregada", "Gasoil comprado y traído"),
    ("los compré y ya llegaron", "compra_entregada", "Gasoil comprado y traído"),
    ("los retiré yo", "entrega", "Gasoil que trajeron"),
])
def test_si_no_queda_claro_se_pregunta_con_botones(worker, canal, admin, enviar, est, modelo, respuesta, movimiento,
                                                    titulo):
    """RB-08: nunca se supone cuál fue. El botón llega como texto y no hace falta el modelo."""
    modelo.extracciones["anotá 3000 litros de gasoil"] = {"litros": 3000}
    tel = est["tel_dueno"]
    assert decir(worker, canal, enviar, tel, "anotá 3000 litros de gasoil") == "¿Los compraste o te los trajeron?"
    assert canal.ultimo().opciones == BOTONES
    llamadas = len(modelo.llamadas)
    assert decir(worker, canal, enviar, tel, respuesta).startswith(f"{titulo}: 3.000 litros el jueves 3/12/2026.\n")
    assert len(modelo.llamadas) == llamadas and canal.ultimo().opciones == ["Sí", "Corregir", "Cancelar"]
    decir(worker, canal, enviar, tel, "si")
    assert movimientos(admin, est) == [(movimiento, 3000)]


def test_una_respuesta_dudosa_la_lee_el_modelo(worker, canal, enviar, est, modelo):
    modelo.extracciones.update({"anotá 3000 litros de gasoil": {"litros": 3000},
                                "los compré pero todavía no los trajeron": {"movimiento": "compra"}})
    texto = decir(worker, canal, enviar, est["tel_dueno"], "anotá 3000 litros de gasoil",
                  "los compré pero todavía no los trajeron")
    assert texto.startswith("Compra de gasoil: 3.000 litros")
    assert modelo.preguntas[-1] == "¿Los compraste o te los trajeron?"


def test_si_no_se_entiende_se_repite_con_los_botones(worker, canal, enviar, est, modelo):
    modelo.extracciones["anotá 3000 litros de gasoil"] = {"litros": 3000}
    texto = decir(worker, canal, enviar, est["tel_dueno"], "anotá 3000 litros de gasoil", "pará que me fijo")
    assert texto == "No entendí «pará que me fijo». ¿Los compraste o te los trajeron?"
    assert canal.ultimo().opciones == BOTONES


def test_un_si_a_la_pregunta_no_confirma_nada(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["anotá 3000 litros de gasoil"] = {"litros": 3000}
    assert decir(worker, canal, enviar, est["tel_dueno"], "anotá 3000 litros de gasoil", "sí") == \
        "¿Los compraste o te los trajeron?"
    assert canal.ultimo().opciones == BOTONES and movimientos(admin, est) == []


TRAJERON_CON_PRECIO = "trajeron 3000 litros de gasoil a 2050"


@pytest.fixture
def con_precio(modelo):
    modelo.extracciones[TRAJERON_CON_PRECIO] = {"movimiento": "entrega", "litros": 3000, "precio_litro": 2050}


def test_trajeron_con_precio_pregunta_cual_fue(worker, canal, admin, enviar, est, con_precio):
    """El precio va con la compra: «trajeron 3000 a 2050» puede ser una compra que llegó en el momento."""
    tel = est["tel_dueno"]
    assert decir(worker, canal, enviar, tel, TRAJERON_CON_PRECIO) == (
        "Me dijiste un precio, y el precio va con la compra. ¿Los compraste o te los trajeron?")
    assert canal.ultimo().opciones == BOTONES
    assert "\nPrecio: $ 2.050 el litro.\n" in decir(worker, canal, enviar, tel, "Las dos cosas")
    decir(worker, canal, enviar, tel, "si")
    assert movimientos(admin, est) == [("compra_entregada", 3000)]


def test_trajeron_con_precio_y_solo_lo_trajeron(worker, canal, admin, enviar, est, con_precio):
    """El precio se saca y se dice; no se pierde en silencio."""
    tel = est["tel_dueno"]
    texto = decir(worker, canal, enviar, tel, TRAJERON_CON_PRECIO, "Me los trajeron")
    assert texto == ("Gasoil que trajeron: 3.000 litros el jueves 3/12/2026.\n"
                     "El precio se anota con la compra: acá no va.\n"
                     "Ojo: no tenías gasoil a favor. Fijate si falta cargar una compra." + LA_CARGO)
    decir(worker, canal, enviar, tel, "si")
    assert cargas(admin, est)[0][3:6] == (None, None, None)


def test_corregir_de_compra_a_entrega_y_al_reves(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones.update({"no, me los trajeron": {"movimiento": "entrega"},
                                "en realidad los compré, a 2000": {"movimiento": "compra", "precio_litro": 2000},
                                "fue a 2000 el litro": {"precio_litro": 2000}})
    tel = est["tel_dueno"]
    texto = decir(worker, canal, enviar, tel, FRASE, "no, me los trajeron")
    assert texto.startswith("Gasoil que trajeron: 5.000 litros") and SIN_EL_PRECIO in texto and "$" not in texto
    texto = decir(worker, canal, enviar, tel, "fue a 2000 el litro")
    assert texto.startswith("Me dijiste un precio") and canal.ultimo().opciones == BOTONES
    texto = decir(worker, canal, enviar, tel, "en realidad los compré, a 2000")
    assert texto.startswith("Compra de gasoil: 5.000 litros") and "Precio: $ 2.000 el litro." in texto
    assert SIN_EL_PRECIO not in texto
    decir(worker, canal, enviar, tel, "si")
    assert movimientos(admin, est) == [("compra", 5000)]


SIN_EL_PRECIO = "El precio se anota con la compra: acá no va."


def test_el_proveedor_queda_anotado(worker, canal, admin, enviar, est, modelo):
    frase = "compré 5000 litros de gasoil en la cooperativa"
    modelo.extracciones[frase] = {"movimiento": "compra", "litros": 5000, "proveedor": "la cooperativa"}
    assert "\nProveedor: la cooperativa.\n" in decir(worker, canal, enviar, est["tel_dueno"], frase)
    decir(worker, canal, enviar, est["tel_dueno"], "si")
    assert admin.execute("select proveedor from combustible where establecimiento_id = %s",
                         (est["est"],)).fetchone()[0] == "la cooperativa"


def test_compre_5000_y_ya_trajeron_2000_son_dos_cargas(worker, canal, admin, enviar, est, modelo):
    """El saldo va una sola vez, en la última y con las dos sumadas: antes de cargarlas, la entrega sola daría de más."""
    frase = "compré 5000 litros de gasoil y ya trajeron 2000"
    modelo.clasificaciones[frase] = Clasificacion("carga", [
        FragmentoCarga("combustible", "compré 5000 litros de gasoil"), FragmentoCarga("combustible", "ya trajeron 2000")])
    modelo.extracciones.update({"compré 5000 litros de gasoil": {"movimiento": "compra", "litros": 5000},
                                "ya trajeron 2000": {"movimiento": "entrega", "litros": 2000}})
    tel = est["tel_dueno"]
    texto = decir(worker, canal, enviar, tel, frase)
    assert ("1. Compra de gasoil: 5.000 litros el jueves 3/12/2026.\n\n"
            "2. Gasoil que trajeron: 2.000 litros el jueves 3/12/2026.\nTe quedan 3.000 l a favor.\n\n") in texto
    assert "Ojo" not in texto
    assert "\n\nTe quedan" not in decir(worker, canal, enviar, tel, "la 1 no")      # la entrega sola: ahora sí avisa
    assert "Ojo: no tenías gasoil a favor." in canal.ultimo().texto


@pytest.mark.parametrize("frase", ["Ayer compré, eh, 60.000 litros de gasoil, que me trajeron 15.000 nomás.",
                                   "ayer compré 60 mil litros de gasoil y ya me trajeron 15 mil"])
def test_la_entrega_dicha_con_la_compra_no_se_pierde(worker, canal, admin, enviar, est, modelo, frase):
    """Logs del 28/12/2026: el modelo leyó solo la compra y el saldo quedó con 15.000 litros de más."""
    modelo.extracciones[frase] = {"movimiento": "compra", "litros": 60000, "fecha_dicha": "ayer"}
    texto = decir(worker, canal, enviar, est["tel_dueno"], frase)
    assert "1. Compra de gasoil: 60.000 litros" in texto and "2. Gasoil que trajeron: 15.000 litros" in texto
    assert "Te quedan 45.000 l a favor." in texto
    decir(worker, canal, enviar, est["tel_dueno"], "si")
    assert movimientos(admin, est) == [("compra", 60000), ("entrega", 15000)]


@pytest.mark.parametrize("frase", ["compré 5000 litros de gasoil, todavía no me trajeron 2000",
                                   "compré 5000 litros de gasoil, trajeron 5000",
                                   "compré 5000 litros de gasoil, trajeron el 50%, trajeron 40% ayer",
                                   "compré 5000 litros de gasoil, trajeron 1000 el lunes y trajeron 500 ayer"])
def test_si_no_es_clara_la_entrega_no_se_adivina(worker, canal, enviar, est, modelo, frase):
    modelo.extracciones[frase] = {"movimiento": "compra", "litros": 5000}
    assert decir(worker, canal, enviar, est["tel_dueno"], frase).startswith("Compra de gasoil: 5.000 litros")


def test_dos_cargas_y_se_cargan_juntas(worker, canal, admin, enviar, est, modelo):
    frase = "trajeron 2000 litros de gasoil de los 5000 que compré"
    modelo.clasificaciones[frase] = Clasificacion("carga", [
        FragmentoCarga("combustible", "trajeron 2000"), FragmentoCarga("combustible", "compré 5000")])
    modelo.extracciones.update({"compré 5000": {"movimiento": "compra", "litros": 5000},
                                "trajeron 2000": {"movimiento": "entrega", "litros": 2000}})
    texto = decir(worker, canal, enviar, est["tel_dueno"], frase)
    assert "Con esta compra tenés 3.000 l a favor." in texto and "Ojo" not in texto
    decir(worker, canal, enviar, est["tel_dueno"], "si")
    assert movimientos(admin, est) == [("entrega", 2000), ("compra", 5000)]


def test_el_encargado_ve_los_litros_a_favor(worker, canal, enviar, est):
    """RB-18: el saldo son litros, no plata."""
    decir(worker, canal, enviar, est["tel_dueno"], FRASE, "si")
    texto = decir(worker, canal, enviar, est["tel_encargado"], "trajeron 3000 litros de gasoil")
    assert "Te quedan 2.000 l a favor." in texto and "$" not in texto


def test_el_saldo_no_cuenta_el_gasoil_de_otro_establecimiento(worker, canal, admin, enviar, est):
    """RNF-16."""
    otro = crear_establecimiento(admin, "Bot gasoil vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    decir(worker, canal, enviar, tel, FRASE, "si")
    assert "Ojo: no tenías gasoil a favor." in decir(worker, canal, enviar, est["tel_dueno"],
                                                     "trajeron 3000 litros de gasoil")


def test_una_carga_de_antes_sin_el_movimiento(worker, canal, admin, enviar, est, modelo):
    """Un borrador guardado antes del 23/12/2026 no dice si se compró o lo trajeron: el Sí no lo carga a ciegas."""
    m = enviar(est["tel_dueno"], FRASE)
    worker.procesar_todo()
    admin.execute("update mensaje_bot set borrador = borrador #- '{cargas,0,datos,movimiento}' where id = %s", (m,))
    assert decir(worker, canal, enviar, est["tel_dueno"], "si") == "¿Los compraste o te los trajeron?"
    assert movimientos(admin, est) == []
    assert Combustible().resumen({"litros": "5000", "fecha": "2026-12-03"}) == "5.000 litros el jueves 3/12/2026"
    decir(worker, canal, enviar, est["tel_dueno"], "Los compré", "si")
    assert movimientos(admin, est) == [("compra", 5000)]


@pytest.mark.parametrize("texto, esperado", [
    ("Los compré", "compra"), ("los compramos ayer", "compra"), ("Me los trajeron", "entrega"), ("llegó", "entrega"),
    ("los retiré", "entrega"), ("ya los descargaron", "entrega"), ("ambas", "compra_entregada"),
    ("las dos", "compra_entregada"), ("los dos mil los compré", "compra"),
    ("no los compré", None), ("compré 5000 y trajeron 2000", None), ("compré pero falta que traigan", None),
    ("trajeron una parte de lo que compré", None), ("no sé", None), ("", None),
])
def test_como_se_lee_la_respuesta(texto, esperado):
    assert _movimiento_dicho(texto) == esperado
