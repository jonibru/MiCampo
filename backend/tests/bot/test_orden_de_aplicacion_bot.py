"""Orden de trabajo y aplicación ya hecha, más ágiles (pedido del 26/12/2026; RF-46, RB-07, RB-08, RB-10, RN-09, RN-32).

- «Ayer fumigamos» es una labor. «Vamos a fumigar» o «cargar una aplicación»: se pregunta si es la orden o ya se hizo.
- La orden de una aplicación recién dicha o cargada se pide sin repetir los datos, y no se carga dos veces.
"""
import pytest
from bot.test_ordenes_bot import (INSTRUCCIONES, PRODUCTOS, TEXTO, como, comprar, decir, est, estado,  # noqa: F401
                                  labores, ordenes, pedir, stock)
from micampo.bot.cargas.labor import momento_dicho
from micampo.bot.cargas.orden import confirma_y_pide, pide_orden, solo_la_orden
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.operaciones import labores as op_labores
from micampo.operaciones import ordenes as op

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

PREGUNTA = "¿Armo la orden de trabajo o ya se aplicó?"
BOTONES = ["Orden de trabajo", "Ya se aplicó", "Las dos cosas"]
AYER = "ayer fumigaron Las 80 con mosquito"
VAMOS = "vamos a fumigar Las 80 con mosquito"
POR_HA = [{**i, "unidad": "l"} for i in PRODUCTOS]
HECHA = "Ese mensaje es para el plaguero. La aplicación ya está cargada, así que la Orden 001 figura como hecha."


@pytest.fixture
def fumigar(decir, comprar):
    """Una aplicación, dicha como hecha ("labor") o sin aclarar ("aplicacion"). Con stock, para que no ofrezca la compra."""
    comprar(glifosato="900", sulfentrazone="900", aceite="900")

    def _fumigar(texto=AYER, carga="labor", quien="dueno", **cambios):
        return decir(texto, quien, carga, **{"lote": "Las 80", "tipo": "pulverizacion", "equipo": "mosquito",
                                             "insumos": POR_HA, **cambios})
    return _fumigar


# Las reglas fijas -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("texto, momento", [
    ("Orden de trabajo", "orden"), ("la orden", "orden"), ("no, todavía no se hizo", "orden"), ("es para el plaguero", "orden"),
    ("lo vamos a hacer mañana", "orden"), ("ya, haceme la orden", "orden"),
    ("Ya se aplicó", "hecha"), ("ya está hecha", "hecha"), ("ya", "hecha"), ("vamos a cargarla como hecha", "hecha"),
    ("Las dos cosas", "las_dos"), ("ya se hizo pero haceme la orden", "las_dos"),
    ("sí", None), ("fueron 40 ha", None), ("", None),
])
def test_lo_que_se_contesta(texto, momento):
    assert momento_dicho(texto) == momento


@pytest.mark.parametrize("texto, lugar", [
    ("haceme la orden", set()), ("Dale, armame también la orden de trabajo para el plaguero", set()),
    ("y la orden?", set()), ("Armame la orden de la aplicación en Las 80", {"80"}),
    ("armame la orden: glifosato 3", {"glifosato", "3"}),
    ("haceme otra orden", None), ("quiero una orden nueva", None), ("la fumigación fue ayer", None), ("", None), (None, None),
])
def test_un_pedido_de_la_orden_sin_datos(texto, lugar):
    assert pide_orden(texto) == lugar


def test_el_si_y_el_no_del_pedido():
    assert confirma_y_pide("Sí, y haceme la orden") and confirma_y_pide("cargala y armá la orden")
    assert not confirma_y_pide("haceme la orden") and not confirma_y_pide("no la cargues, haceme la orden")
    assert solo_la_orden("no, haceme la orden") and solo_la_orden("Solo la orden") and not solo_la_orden("haceme la orden")


# ¿Orden o ya hecha? ---------------------------------------------------------------------------------------------------

def test_lo_que_ya_se_hizo_no_pregunta(fumigar):
    [respuesta] = fumigar(fecha_dicha="ayer")
    assert respuesta.texto.startswith("Labor: Pulverización con mosquito en Las 80, 80 ha, el miércoles 2/12/2026.")
    assert respuesta.opciones == ["Sí", "Corregir", "Cancelar"]


def test_vamos_a_fumigar_pregunta_y_arma_la_orden_sin_repetir_los_datos(fumigar, decir, pool, admin, est):
    [pregunta] = fumigar(VAMOS, "aplicacion")
    assert (pregunta.texto, pregunta.opciones) == (PREGUNTA, BOTONES)
    orden, instrucciones = decir("Orden de trabajo")
    assert (orden.texto, instrucciones.texto) == (TEXTO, INSTRUCCIONES)
    assert ordenes(pool, est)[0].estado == "pendiente" and labores(admin, est) == []


def test_vamos_a_fumigar_que_ya_se_aplico(fumigar, decir, pool, admin, est):
    fumigar(VAMOS, "aplicacion")
    assert decir("Ya se aplicó")[0].texto.startswith("Labor: Pulverización con mosquito en Las 80")
    decir("Sí")
    assert len(labores(admin, est)) == 1 and ordenes(pool, est) == []


def test_las_dos_cosas(fumigar, decir, pool, admin, est):
    fumigar(VAMOS, "aplicacion")
    [pregunta] = decir("Las dos cosas")
    assert pregunta.texto.endswith("¿La cargo como ya aplicada? La orden de trabajo te la armo después. Si algo está mal, "
                                   "decime qué cambia.")
    assert pregunta.opciones == ["Sí", "Corregir", "Solo la orden"]
    listo, orden, instrucciones = decir("Sí")
    assert listo.texto.startswith("Listo, cargué la labor")
    assert (orden.texto, instrucciones.texto, instrucciones.opciones) == (TEXTO, HECHA, ["Mandamela en PDF"])
    [o] = ordenes(pool, est)
    assert o.estado == "hecha" and [l[5] for l in labores(admin, est)] == [o.id]
    assert stock(admin, est["glifosato"]) == 700


def test_un_si_a_la_pregunta_la_repite(fumigar, decir, est):
    fumigar(VAMOS, "aplicacion")
    [pregunta] = decir("Sí")
    assert (pregunta.texto, pregunta.opciones) == (PREGUNTA, BOTONES)


def test_el_dia_dicho_manda(fumigar, decir, est):
    assert fumigar("cargar la aplicación de ayer", "aplicacion", fecha_dicha="ayer")[0].texto.startswith("Labor:")
    decir("Cancelar")
    assert fumigar("mañana fumigamos", "labor", fecha_dicha="mañana")[0].texto == PREGUNTA
    decir("Cancelar")
    assert fumigar("fumigamos ayer a la mañana", "labor", fecha_dicha="ayer a la mañana")[0].texto.startswith("Labor:")


def test_la_orden_para_manana_no_pregunta_la_fecha(fumigar, decir, est):
    fumigar("mañana fumigamos", "aplicacion", fecha_dicha="mañana")
    assert decir("la orden")[0].texto == TEXTO


def test_misma_dosis_que_otro_lote_vale_para_la_orden(fumigar, decir, est):
    fumigar()
    decir("Sí")
    fumigar("vamos a fumigar el molino, lo mismo que en Las 80", "aplicacion", lote="Molino", insumos=[], igual_que="Las 80")
    assert "Molino: 45 ha" in (texto := decir("la orden")[0].texto) and "Glifosato 66%: 75 l" in texto


def test_fue_ayer_contesta_la_pregunta(fumigar, decir, est):
    fumigar(VAMOS, "aplicacion")
    assert "el miércoles 2/12/2026" in decir("fue ayer", carga="labor", fecha_dicha="ayer")[0].texto


def test_sin_decir_con_que_la_orden_va_con_mosquito(fumigar, decir, est):
    fumigar(VAMOS, "aplicacion", equipo=None)
    assert decir("la orden")[0].texto == TEXTO


def test_lo_dicho_por_tachada_no_se_pierde(fumigar, decir, modelo, est):
    texto = "vamos a fumigar Las 80 con 30 kilos de sulfato por tachada"
    fumigar(texto, "aplicacion", insumos=[{"producto": "sulfato", "por_tachada": 30, "unidad": "kg"}])
    assert decir("la orden")[0].texto.count("Sulfato: 30 kg\n") == 2


def test_un_numero_sin_decir_por_ha_es_la_dosis_de_la_orden(fumigar, decir, pool, est):
    fumigar(VAMOS, "aplicacion", insumos=[{"producto": "glifosato", "cantidad": 2.5}])
    assert "Glifosato 66%: 75 l" in decir("la orden")[0].texto
    assert ordenes(pool, est)[0].insumos[0].dosis_ha == 2.5


def test_el_tanque_y_el_caldo_dichos_no_se_pierden(fumigar, decir, est):
    fumigar("vamos a fumigar Las 80, tanque de 2000 y 50 de caldo", "aplicacion", tanque=2000, caldo=50)
    assert "2 tachadas de 40 ha. Caldo: 50 l/ha" in decir("la orden")[0].texto


def test_las_tachadas_dichas_no_se_pierden(fumigar, decir, est):
    fumigar("vamos a fumigar Las 80, en 2 tachadas de 40", "aplicacion", tachadas=[{"cantidad": 2, "ha": 40}])
    assert "2 tachadas de 40 ha. Caldo: 75 l/ha" in decir("la orden")[0].texto


def test_las_tachadas_dichas_al_pedir_la_orden_de_lo_cargado(fumigar, decir, est):
    fumigar()
    decir("Sí")
    assert "2 tachadas de 40 ha" in decir("necesitaría la orden de eso en 2 tachadas de 40", lote=None,
                                          tachadas=[{"cantidad": 2, "ha": 40}])[0].texto


def test_en_varios_lotes_es_una_orden_por_lote(fumigar, decir, pool, est):
    fumigar(VAMOS, "aplicacion", lote="Las 80 y Molino")
    assert len(decir("la orden")) == 3
    assert {o.lote for o in ordenes(pool, est)} == {"Las 80", "Molino"}


def test_con_otra_carga_en_el_mensaje_la_orden_queda_para_el_final(fumigar, decir, modelo, pool, est):
    texto = "ayer llovieron 20 mm y vamos a fumigar"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("aplicacion", VAMOS),
                                                            FragmentoCarga("lluvia", "ayer llovieron 20 mm")])
    modelo.extracciones[VAMOS] = {"lote": "Las 80", "tipo": "pulverizacion", "equipo": "mosquito", "insumos": POR_HA}
    assert decir(texto)[-1].texto == f"Carga 1 de 2. {PREGUNTA}"
    assert decir("la orden")[-1].texto.startswith("Lluvia: 20 mm")
    assert decir("Sí")[1].texto == TEXTO


# La orden mientras se confirma ----------------------------------------------------------------------------------------

def test_pedirla_antes_del_si(fumigar, decir, modelo, pool, admin, est):
    fumigar()
    modelo.llamadas.clear()
    [pregunta] = decir("haceme la orden de trabajo")
    assert pregunta.opciones == ["Sí", "Corregir", "Solo la orden"] and modelo.llamadas == []
    assert decir("Sí")[1].texto == TEXTO
    assert ordenes(pool, est)[0].estado == "hecha" and len(labores(admin, est)) == 1


def test_si_y_haceme_la_orden_en_un_solo_mensaje(fumigar, decir, pool, est):
    fumigar()
    assert [e.texto for e in decir("Sí, y haceme la orden")][1:] == [TEXTO, HECHA]


@pytest.mark.parametrize("texto", ["no, haceme la orden", "Solo la orden"])
def test_solo_la_orden_no_carga_la_aplicacion(fumigar, decir, pool, admin, est, texto):
    fumigar()
    assert [e.texto for e in decir(texto)] == [TEXTO, INSTRUCCIONES]
    assert labores(admin, est) == [] and ordenes(pool, est)[0].estado == "pendiente"


def test_cancelar_no_hace_ninguna_de_las_dos(fumigar, decir, pool, admin, est):
    fumigar()
    decir("haceme la orden")
    assert decir("Cancelar")[0].texto == "Listo, no la cargué."
    assert labores(admin, est) == [] and ordenes(pool, est) == []


def test_si_se_corrige_la_orden_sale_con_lo_corregido(fumigar, decir, est):
    fumigar()
    decir("haceme la orden")
    [pregunta] = decir("fueron 60 ha", carga="labor", ha=60)
    assert "60 ha" in pregunta.texto and pregunta.opciones == ["Sí", "Corregir", "Solo la orden"]
    assert "Las 80: 60 ha" in decir("Sí")[1].texto


def test_pedirla_mientras_falta_un_dato(fumigar, decir, est):
    fumigar(insumos=[{"producto": "glifosato"}])
    [pregunta] = decir("haceme la orden")
    assert pregunta.texto.startswith("La orden la armo apenas terminemos con esto. ¿Cuánto Glifosato 66% se usó?")
    decir("2,5 litros por ha")
    assert "Glifosato 66%: 75 l" in decir("Sí")[1].texto


def test_en_varios_lotes_a_la_vez(fumigar, decir, pool, admin, est):
    fumigar(lote="Las 80 y Molino")
    [pregunta] = decir("haceme la orden")
    assert "Las órdenes de trabajo te las armo después." in pregunta.texto
    assert len(decir("Sí")) == 4
    assert [o.estado for o in ordenes(pool, est)] == ["hecha", "hecha"] and len(labores(admin, est)) == 2


def test_dicho_todo_en_un_mensaje(fumigar, decir, modelo, pool, est):
    texto = f"{AYER}, haceme la orden"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", AYER), FragmentoCarga("orden", "haceme la orden")])
    modelo.extracciones[AYER] = {"lote": "Las 80", "tipo": "pulverizacion", "equipo": "mosquito", "insumos": POR_HA}
    assert decir(texto)[0].opciones == ["Sí", "Corregir", "Solo la orden"]
    assert decir("Sí")[1].texto == TEXTO


# La orden de una ya cargada -------------------------------------------------------------------------------------------

def test_al_cargarla_ofrece_la_orden_con_un_boton(fumigar, decir, canal, pool, admin, est):
    fumigar()
    [listo] = decir("Sí")
    assert listo.opciones == ["Armar la orden"]
    boton = canal.ultimo().botones[0].id.removeprefix("texto:")
    assert boton == "Armame la orden de la aplicación en Las 80"
    assert [e.texto for e in decir(boton)] == [TEXTO, HECHA]
    [o] = ordenes(pool, est)
    assert o.estado == "hecha" and [l[5] for l in labores(admin, est)] == [o.id]
    assert stock(admin, est["glifosato"]) == 700                            # no se descontó dos veces
    assert decir("hecho")[0].texto == "No tenés ninguna orden pendiente."


def test_pedirla_otra_vez_manda_la_misma(fumigar, decir, pool, est):
    fumigar()
    decir("Sí")
    decir("haceme la orden")
    orden, nota = decir("haceme la orden")
    assert (orden.texto, nota.texto) == (TEXTO, "Es la Orden 001, que ya tenía esa aplicación.")
    assert nota.opciones == ["Mandamela en PDF"] and len(ordenes(pool, est)) == 1


def test_despues_de_cancelarla_se_acuerda_de_los_datos(fumigar, decir, pool, est):
    fumigar()
    decir("Cancelar")
    assert [e.texto for e in decir("haceme la orden")] == [TEXTO, INSTRUCCIONES]


def test_si_el_modelo_la_lee_como_una_orden_sin_productos(fumigar, decir, est):
    """Con palabras que las reglas no conocen, igual se acuerda."""
    fumigar()
    decir("Sí")
    assert decir("necesitaría que me redactes la orden correspondiente", lote=None, tanque=2000, caldo=50)[0].texto.startswith(
        "*Orden de pulverización*\nBelgrano, Las 80: 80 ha\n2 tachadas de 40 ha")


DE_ESO = "Buenísimo, ahora necesitaría que me redactes la orden de trabajo de eso"


@pytest.mark.parametrize("copiado", [
    {"lote": "Las 80", "equipo": "mosquito", "insumos": POR_HA},
    {"lote": "Las 80", "campo": "Belgrano", "ha": 80, "insumos": PRODUCTOS},
    {"lote": "Las 80", "campo": "Belgrano"},
    {"lote": None, "insumos": [{"producto": "Glifosato 66%", "dosis_ha": 2500, "unidad": "cc"}, *PRODUCTOS[1:]]},
])
def test_si_el_modelo_copia_los_datos_de_la_charla_es_la_misma(fumigar, decir, pool, admin, est, copiado):
    """Caso 61, con Claude: la orden salía bien, pero pendiente, y con «hecho» se cargaba dos veces."""
    fumigar()
    decir("Sí")
    assert [e.texto for e in decir(DE_ESO, **copiado)] == [TEXTO, HECHA]
    assert ordenes(pool, est, solo_pendientes=True) == [] and len(labores(admin, est)) == 1


@pytest.mark.parametrize("otra", [
    {"insumos": [{**PRODUCTOS[0], "dosis_ha": 3}, *PRODUCTOS[1:]]},
    {"insumos": PRODUCTOS[:1]},
    {"insumos": PRODUCTOS, "ha": 40},
])
def test_con_otros_datos_es_otra_orden(fumigar, decir, pool, est, otra):
    fumigar()
    decir("Sí")
    assert decir("armame la orden para Las 80, con esto que te digo", lote="Las 80", equipo="mosquito", **otra)[-1].texto == INSTRUCCIONES
    assert len(ordenes(pool, est, solo_pendientes=True)) == 1


def test_dicho_todo_en_un_mensaje_y_con_los_productos_copiados(fumigar, decir, modelo, pool, admin, est):
    texto, pedido = "ayer fumigaron Las 80 y necesito la orden", "la orden de Las 80"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", AYER), FragmentoCarga("orden", pedido)])
    modelo.extracciones[pedido] = {"lote": "Las 80", "equipo": "mosquito", "insumos": PRODUCTOS}
    modelo.extracciones[AYER] = {"lote": "Las 80", "tipo": "pulverizacion", "equipo": "mosquito", "insumos": POR_HA}
    decir(texto)
    assert decir("Sí")[-1].texto == HECHA
    assert ordenes(pool, est, solo_pendientes=True) == [] and len(labores(admin, est)) == 1


def test_una_orden_para_otro_lote_no_toma_esos_datos(fumigar, decir, pool, est):
    fumigar()
    decir("Sí")
    assert decir("armame la orden para el molino", lote="Molino", equipo="mosquito")[0].texto == (
        "¿Qué productos lleva y con qué dosis por ha?")


def test_pasado_un_rato_una_orden_es_nueva(fumigar, decir, admin, est):
    fumigar()
    decir("Sí")
    admin.execute("update mensaje_bot set actualizado_en = now() - interval '2 hours' where establecimiento_id = %s", (est["est"],))
    assert decir("haceme una orden", lote=None)[0].texto.startswith("¿Para qué lote es?")
    decir("Cancelar")
    assert decir("Armame la orden de la aplicación en Las 80")[0].texto == TEXTO       # el botón vale todo el día


def test_con_avion_no_hay_orden(fumigar, decir, pool, est):
    fumigar(equipo="avion", contratado=True)
    assert decir("Sí")[0].opciones is None
    assert decir("haceme la orden")[0].texto == (
        "La orden de trabajo es para mosquito o dron, y esa aplicación fue con otro equipo.")


def test_la_de_una_siembra_no_se_ofrece(decir, est):
    decir("pasamos el disco en el molino", carga="labor", lote="Molino", tipo="disco")
    assert decir("Sí")[0].opciones is None


def test_la_compra_y_la_orden_se_ofrecen_juntas(decir, est):
    decir(AYER, carga="labor", lote="Las 80", tipo="pulverizacion", equipo="mosquito", insumos=POR_HA[:1])
    assert decir("Sí")[-1].opciones == ["Sí, cargar", "Después", "Armar la orden"]


def test_corregir_la_labor_no_la_separa_de_su_orden(fumigar, decir, modelo, pool, admin, est):
    """Si se separaran, la orden volvería a pendiente y «hecho» la cargaría otra vez."""
    fumigar()
    decir("Sí")
    decir("haceme la orden")
    texto = "me equivoqué, fueron 70 ha"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [2]}
    modelo.extracciones[texto] = {"ha": 70}
    decir(texto)
    decir("Sí")
    assert [(l[2], l[5]) for l in labores(admin, est)] == [(70, ordenes(pool, est)[0].id)]
    assert ordenes(pool, est)[0].estado == "hecha"


def test_deshacer_va_de_a_uno_primero_la_labor(fumigar, decir, pool, admin, est):
    fumigar()
    decir("Sí")
    decir("haceme la orden")
    assert "Pulverización con mosquito" in decir("deshacer")[0].texto
    decir("Sí")
    assert labores(admin, est) == [] and ordenes(pool, est)[0].estado == "pendiente"
    assert stock(admin, est["glifosato"]) == 900


def test_si_anulan_la_labor_en_el_medio_la_orden_queda_pendiente(fumigar, decir, pool, admin, est):
    with como(pool, est) as conn:
        assert "dron" not in op.equipos(conn)
    fumigar(equipo="dron", contratado=True)
    decir("Sí")
    assert decir("haceme la orden")[0].texto .startswith("¿De cuántas ha es cada tachada?")
    with como(pool, est) as conn:
        op_labores.anular_labor(conn, admin.execute("select id from labor where establecimiento_id = %s",
                                                    (est["est"],)).fetchone()[0])
    assert decir("2 iguales")[1].texto.startswith("Reenviale ese mensaje al plaguero")
    assert ordenes(pool, est)[0].estado == "pendiente"


def test_el_encargado_arma_la_de_su_aplicacion(fumigar, decir, pool, est):
    fumigar(quien="encargado")
    decir("Sí", "encargado")
    enviados = decir("haceme la orden", "encargado")
    assert enviados[0].texto == TEXTO and "US$" not in "".join(e.texto for e in enviados)
    assert ordenes(pool, est)[0].estado == "hecha"


def test_no_toma_la_aplicacion_de_otra_persona(fumigar, decir, est):
    fumigar()
    decir("Sí")
    assert decir("haceme la orden", "encargado", lote=None)[0].texto.startswith("¿Para qué lote es?")
