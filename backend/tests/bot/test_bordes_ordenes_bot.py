"""Bordes de la orden del plaguero por WhatsApp: mensajes repetidos, "hecho" con cosas cambiadas y órdenes que cambiaron
por otro lado (mejoras de diciembre, punto B; RB-02, RB-07, RB-08, RB-18, RN-09)."""
import pytest
from bot.test_ordenes_bot import (HOY, PEDIDO, PRODUCTOS, como, comprar, decir, est, labores, ordenes,  # noqa: F401
                                  pedir, stock)
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.operaciones import campos as c
from micampo.operaciones import ordenes as op

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


def textos(enviados):
    return " | ".join(e.texto for e in enviados)


# Mensajes repetidos (RB-02) -------------------------------------------------------------------------------------------

def repetir(worker, enviar, est, texto):
    for _ in range(2):
        enviar(est["tel_dueno"], texto, id_canal="wamid.repetido-" + str(abs(hash(texto))))
        worker.procesar_todo()


def test_el_pedido_repetido_no_hace_dos_ordenes(worker, enviar, modelo, pool, est):
    modelo.clasificaciones[PEDIDO] = Clasificacion("carga", [FragmentoCarga("orden", PEDIDO)])
    modelo.extracciones[PEDIDO] = {"lote": "Las 80", "equipo": "mosquito", "insumos": PRODUCTOS}
    repetir(worker, enviar, est, PEDIDO)
    assert len(ordenes(pool, est)) == 1


def test_el_si_repetido_despues_de_hecho_no_carga_dos_labores(pedir, decir, worker, enviar, admin, est):
    pedir()
    decir("hecho")
    repetir(worker, enviar, est, "Sí")
    assert len(labores(admin, est)) == 1
    assert stock(admin, est["glifosato"]) == -200


def test_cancelar_el_hecho_deja_la_orden_pendiente(pedir, decir, admin, pool, est):
    pedir()
    decir("hecho")
    decir("Cancelar")
    assert labores(admin, est) == [] and ordenes(pool, est)[0].estado == "pendiente"
    assert "en Las 80, 80 ha" in decir("hecho")[0].texto


def test_un_numero_de_orden_que_no_existe_no_elige_la_unica_que_hay(pedir, decir, admin, est):
    pedir()
    [pregunta] = decir("hecha la orden 7")
    assert pregunta.texto.startswith("No encontré una orden pendiente") and "Orden 001" in pregunta.texto
    assert labores(admin, est) == []


# Lo que cambió por otro lado -------------------------------------------------------------------------------------------

def test_con_las_ha_del_lote_achicadas_las_pregunta(pedir, decir, admin, pool, est):
    pedir()
    admin.execute("update lote set ha_limpias = 70 where id = %s", (est["lote"],))
    [pregunta] = decir("hecho")
    assert "70" in pregunta.texto and pregunta.opciones != ["Sí", "Corregir", "Cancelar"]
    assert "70 ha" in decir("70")[0].texto
    decir("Sí")
    assert labores(admin, est)[0][2] == 70


def test_si_la_anulan_mientras_espera_el_si_no_carga_la_labor(pedir, decir, pool, admin, est):
    pedir()
    decir("hecho")
    with como(pool, est) as conn:
        op.anular_orden(conn, op.listar_ordenes(conn)[0].id)
    respuesta = textos(decir("Sí"))
    assert "anulada" in respuesta and labores(admin, est) == []


@pytest.mark.parametrize("pedido", ["deshacer", "corregir"])
def test_una_orden_ya_hecha_no_se_deshace_ni_se_rehace_sin_anular_la_labor(pedir, decir, modelo, pool, admin, est, pedido):
    pedir()
    with como(pool, est) as conn:
        op.hacer_orden(conn, op.listar_ordenes(conn)[0].id, HOY)
    if pedido == "deshacer":
        respuesta = textos(decir("deshacer"))
    else:
        texto = "me equivoqué, el glifosato era 3"
        modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
        modelo.extracciones[texto] = {"insumos": [{"producto": "glifosato", "dosis_ha": 3}]}
        respuesta = textos(decir(texto))
    assert "primero la labor" in respuesta
    assert [(o.nombre, o.estado, o.insumos[0].dosis_ha) for o in ordenes(pool, est)] == [("Orden 001", "hecha", 2.5)]
    assert len(labores(admin, est)) == 1


# "Hecho", pero con otro lote o con otro equipo ------------------------------------------------------------------------

@pytest.mark.parametrize("texto, extraido, aviso, vuelta", [
    ("no, fue en el molino", {"lote": "Molino", "ha": 45}, "otro lote", {"lote": "Las 80", "ha": 80}),
    ("no, fue con el dron", {"equipo": "dron"}, "otro equipo", {"equipo": "mosquito"}),
])
def test_otro_lote_u_otro_equipo_antes_del_si_no_carga_nada_y_se_puede_volver(pedir, decir, admin, est, texto, extraido,
                                                                             aviso, vuelta):
    pedir()
    decir("hecho")
    [respuesta] = decir(texto, carga="labor", **extraido)
    assert aviso in respuesta.texto and "cancelá la carga" in respuesta.texto
    assert labores(admin, est) == []
    [respuesta] = decir("era como decía la orden", carga="labor", **vuelta)
    assert respuesta.opciones == ["Sí", "Corregir", "Cancelar"], respuesta.texto


def test_corregir_el_lote_de_la_labor_ya_cargada_no_la_pierde(pedir, decir, modelo, admin, pool, est):
    pedir()
    decir("hecho")
    decir("Sí")
    texto = "me equivoqué, fue en el molino"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.extracciones[texto] = {"lote": "Molino", "ha": 45}
    respuesta = textos(decir(texto))
    assert "- Lote: Las 80" in respuesta and "La orden de trabajo de esta labor vuelve a quedar pendiente." in respuesta
    decir("cancelar")
    assert ordenes(pool, est)[0].estado == "hecha" and len(labores(admin, est)) == 1


def test_si_al_avisar_dice_otro_equipo_no_lo_ignora_en_silencio(pedir, decir, admin, est):
    pedir()
    [respuesta] = decir("hecha la orden, con el dron", carga="orden_hecha", equipo="dron")
    assert "La orden es para otro equipo." in respuesta.texto and respuesta.opciones != ["Sí", "Corregir", "Cancelar"]
    decir("Sí")
    assert labores(admin, est) == []


def test_si_al_avisar_dice_el_mismo_equipo_sigue_como_siempre(pedir, decir, est):
    pedir()
    [respuesta] = decir("hecha la orden, con el mosquito", carga="orden_hecha", equipo="mosquito")
    assert respuesta.opciones == ["Sí", "Corregir", "Cancelar"] and "con mosquito" in respuesta.texto


def test_un_campo_archivado_despues_de_la_orden_se_avisa(pedir, decir, pool, admin, est):
    """RF-01: el lote de la orden ya no está disponible; el bot lo dice y no carga nada."""
    pedir()
    with como(pool, est) as conn:
        c.archivar_campo(conn, est["campo"])
    respuesta = textos(decir("hecho"))
    assert "ya no está disponible" in respuesta and labores(admin, est) == []
