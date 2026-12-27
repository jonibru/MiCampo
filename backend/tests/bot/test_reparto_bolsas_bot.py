"""Un total en bolsas dicho por el bot para varios lotes descuenta exactamente ese total (RF-08, RN-13, RN-14, RN-32).

El reparto es el del panel: bolsas enteras según las ha de cada lote. Con la dosis redondeada para arriba lote por lote,
270 bolsas en 120 y 103 ha descontaban 271 (146 + 125).
"""
import json
from datetime import date
from decimal import Decimal as D

import pytest
from bot.test_varios_lotes_bot import decir, extraccion  # noqa: F401  (decir es un fixture)
from db.helpers import crear_establecimiento
from micampo.bot.cargas.labor import Labor
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import productos as prod
from micampo.operaciones import valores as val

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1200)
    e = crear_establecimiento(admin, "Bot reparto de bolsas")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    admin.execute("delete from lote where id = %s", (e["lote"],))
    admin.execute("delete from campo where id = %s", (e["campo"],))
    e["soja"] = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        campo = c.crear_campo(conn, "Campo Sanchez")
        for nombre, ha in [("Lote 1", 120), ("Lote 2", 103), ("Lote 3", 50)]:
            e[nombre] = c.crear_lote(conn, campo, nombre, str(ha))
        val.cargar_valores(conn, [val.ValorNuevo("servicio_labor", "45", "siembra")])
        for nombre, kg in (("Zafiro", "40"), ("Topacio", "30")):
            e[nombre] = prod.crear_producto(conn, nombre=nombre, categoria="semilla", unidad="bolsa", precio_usd="10",
                                            cultivo_id=e["soja"], kg_por_bolsa=kg, semillas_por_bolsa="1000")
    return e


def siembra(cantidad=270, unidad="bolsa", lote="1 y 2", producto="Zafiro", **kw):
    return dict(lote=lote, campo="Sánchez", tipo="siembra", cultivo="soja", fecha_dicha="hoy",
                insumos=[{"producto": producto, "cantidad": cantidad, "unidad": unidad}], **kw)


def bolsas(admin, est):
    """Las bolsas que descontó cada lote, de las labores vigentes."""
    return {f[0]: f[1] for f in admin.execute(
        "select o.nombre, sum(i.cantidad_producto) from labor l join lote o on o.id = l.lote_id "
        "join labor_insumo i on i.labor_id = l.id where l.establecimiento_id = %s and l.anulada_en is null group by 1",
        (est["est"],)).fetchall()}


def stock(admin, est, producto="Zafiro"):
    return admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s and anulada_en is null",
                         (est[producto],)).fetchone()[0]


def test_270_bolsas_en_120_y_103_ha_descuentan_270(decir, admin, est):
    r = decir("270 bolsas entre el 1 y el 2", **siembra())
    assert r == "Son 2 lotes, 223 ha en total. ¿Reparto parejo 270 bolsas de Zafiro (1,2108 por ha)? Respondé Sí o No."
    r = decir("Sí")
    assert "en 2 lotes, 223 ha en total" in r and r.count("- Zafiro: 1,2108 bolsas/ha.") == 1      # un solo bloque
    assert "US$ 12.735 en total" in r                       # 223 ha a 45 y 270 bolsas a 10
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)} and stock(admin, est) == -270


@pytest.mark.parametrize("cantidad, unidad", [(10800, "kg"), (10800000, "g"), (270000, "semilla"), (10790, "kg")])
def test_dicho_en_kilos_o_semillas_son_las_mismas_bolsas(decir, admin, est, cantidad, unidad):
    decir("entre el 1 y el 2", **siembra(cantidad, unidad))
    decir("Sí")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)} and stock(admin, est) == -270


def test_una_semilla_nueva_tambien_se_reparte_entera(decir, admin, est):
    pedido = siembra()
    pedido["insumos"][0] |= {"producto": "Qwxzyk", "categoria": "semilla", "kg_por_bolsa": 40}
    decir("270 bolsas de una nueva", **pedido)
    decir("Sí")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)}


def test_deshacer_un_lote_devuelve_justo_lo_suyo(decir, admin, est):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    decir("Sí")
    decir("deshacer")
    decir("Sí")
    assert stock(admin, est) == -sum(bolsas(admin, est).values()) and stock(admin, est) in (-145, -125)


def test_modificar_un_lote_ya_cargado_no_suma_una_bolsa(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    decir("Sí")
    texto = "la siembra del 1 fue ayer"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    assert "Corrijo la labor" in decir(texto, fecha_dicha="ayer")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)} and stock(admin, est) == -270


def test_corregir_todos_antes_de_confirmar_mantiene_el_total(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    modelo.elecciones["fue ayer, me confundí"] = {"accion": "corregir", "cargas": []}
    assert "en 2 lotes, 223 ha" in decir("fue ayer, me confundí", fecha_dicha="ayer")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)}


def test_si_cambian_las_ha_de_un_lote_se_reparte_de_nuevo_el_mismo_total(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    modelo.extracciones["fueron 60"] = extraccion(ha=60)
    r = decir("la 2 fueron 60")
    assert "180 ha en total" in r and "- Zafiro: 1,5 bolsas/ha." in r
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(180), "Lote 2": D(90)}


def test_las_ha_dichas_que_no_son_las_de_los_lotes(decir, admin, est):
    """Las ha de cada lote se preguntan después del reparto: vale el total, repartido con las que se contesten."""
    decir("270 bolsas, 180 ha entre los dos", **siembra(ha=180))
    decir("Sí")
    decir("100")
    assert "180 ha en total" in decir("80")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(150), "Lote 2": D(120)}


def test_sacar_un_lote_saca_sus_bolsas(decir, admin, est):
    decir("273 bolsas entre los 3", **siembra(273, lote="1, 2 y 3"))
    decir("Sí")
    decir("la 2 no")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(120), "Lote 3": D(50)}


def test_lo_dicho_de_un_solo_lote_no_se_reparte(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    modelo.extracciones["llevó 100 bolsas en total"] = extraccion(
        insumos=[{"producto": "Zafiro", "cantidad": 100, "unidad": "bolsa"}])
    decir("la 2 llevó 100 bolsas en total")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(100)}


def test_una_dosis_por_ha_reemplaza_al_reparto(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    modelo.elecciones["fue 1 bolsa por ha"] = {"accion": "corregir", "cargas": []}
    decir("fue 1 bolsa por ha", insumos=[{"producto": "Zafiro", "dosis_ha": 1, "unidad": "bolsa"}])
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(120), "Lote 2": D(103)}


def test_menos_bolsas_que_lotes_se_pregunta(decir, admin, est):
    decir("1 bolsa entre el 1 y el 2", **siembra(1))
    r = decir("Sí")
    assert r.startswith("No alcanza para los 2 lotes: las bolsas van enteras.")
    assert "- Zafiro: 1 bolsas/ha." in decir("1 bolsa por ha")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(120), "Lote 2": D(103)}


def test_un_solo_lote_sigue_igual(decir, admin, est):
    decir("145 bolsas en el 1", **siembra(145, lote="1"))
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145)}


# Bordes de la revisión del 26/12/2026 -------------------------------------------------------------------------------

def como_antes(admin, est, dosis="1.2108", reparto=True):
    """Deja el borrador que se está confirmando como lo guardaba el bot antes del 26/12/2026: solo la dosis redondeada."""
    id_, b = admin.execute("select id, borrador from mensaje_bot where establecimiento_id = %s "
                           "and estado = 'esperando_confirmacion'", (est["est"],)).fetchone()
    for carga in b["cargas"]:
        carga["datos"].pop("reparto_entero", None)
        carga["datos"]["reparto"] = reparto
        for i in carga["datos"].get("insumos") or []:
            i.update(dosis_ha=dosis, cantidad=None)
            i.pop("repartido", None)
            i.pop("partes", None)
    admin.execute("update mensaje_bot set borrador = %s where id = %s", (json.dumps(b), id_))


@pytest.mark.parametrize("respuesta", ["Sí", "la 2 no", "la 2 fue ayer"])
def test_un_borrador_ya_separado_con_la_cuenta_vieja_no_se_carga(decir, admin, est, respuesta):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    como_antes(admin, est)
    r = decir(respuesta)
    assert "No la cargué" in r and ("Tu último mensaje tampoco" in r) == (respuesta != "Sí")
    assert bolsas(admin, est) == {} and stock(admin, est) == 0
    decir("270 bolsas entre el 1 y el 2", **siembra())       # la manda de nuevo
    decir("Sí")
    decir("Sí")
    assert stock(admin, est) == -270


def test_un_borrador_viejo_sin_separar_tampoco(decir, admin, est):
    """Dijo que sí al reparto y después se le preguntó otra cosa: la dosis ya estaba redondeada."""
    decir("270 bolsas entre el 1 y el 2", **siembra())
    id_, b = admin.execute("select id, borrador from mensaje_bot where establecimiento_id = %s "
                           "and estado = 'esperando_confirmacion'", (est["est"],)).fetchone()
    b["cargas"][0]["datos"].update(reparto=True, fecha=None, fecha_dicha=None)
    b["campo"] = "fecha"
    admin.execute("update mensaje_bot set borrador = %s where id = %s", (json.dumps(b), id_))
    como_antes(admin, est)
    assert "No la cargué" in decir("hoy")
    assert stock(admin, est) == 0


def test_un_borrador_viejo_se_puede_cancelar(decir, admin, est):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    como_antes(admin, est)
    assert "No la cargué" not in decir("Cancelar")
    assert stock(admin, est) == 0


def test_lo_demas_del_mensaje_viejo_sigue(decir, canal, admin, est, modelo):
    texto = "270 bolsas entre el 1 y el 2, y llovió 20 mm"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", texto),
                                                            FragmentoCarga("lluvia", "llovió 20 mm hoy en el Lote 1")])
    decir(texto, **siembra())
    decir("Sí")
    como_antes(admin, est)
    r = decir("Sí")
    assert "20 mm" in r and any("No la cargué" in t for t in canal.textos()) and stock(admin, est) == 0


def test_corregir_un_lote_cargado_con_la_cuenta_vieja_no_se_frena(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    decir("Sí")
    admin.execute("update mensaje_bot set estado = 'esperando_confirmacion' where establecimiento_id = %s "
                  "and jsonb_array_length(borrador -> 'cargas') = 2", (est["est"],))
    como_antes(admin, est)
    admin.execute("update mensaje_bot set estado = 'ejecutado' where establecimiento_id = %s", (est["est"],))
    texto = "la siembra del 1 fue ayer"
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    assert "Corrijo la labor" in decir(texto, fecha_dicha="ayer")
    assert decir("Sí").startswith("Listo, corregí")


@pytest.mark.parametrize("kg", [40.004, 39.996, 40.0])
def test_el_peso_de_una_semilla_nueva_va_con_los_decimales_de_la_base(decir, admin, est, kg):
    pedido = siembra(10800, "kg")
    pedido["insumos"][0] |= {"producto": "Qwxzyk", "categoria": "semilla", "kg_por_bolsa": kg}
    decir("10800 kilos de una nueva", **pedido)
    decir("Sí")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)}


def test_si_con_las_ha_nuevas_no_alcanza_se_pregunta_lote_por_lote(decir, admin, est, modelo):
    decir("2 bolsas entre el 1 y el 2", **siembra(2))
    decir("Sí")
    modelo.extracciones["fueron 1"] = extraccion(ha=1)
    r = decir("la 2 fueron 1")
    assert r.startswith("Carga 1 de 2. No alcanza para los 2 lotes con esas ha: las bolsas van enteras. En Lote 1:")
    assert "¿Cuánto Zafiro se usó?" in r and stock(admin, est) == 0
    r = decir("2 bolsas en total")
    assert r.startswith("Carga 2 de 2.") and "En Lote 2:" in r
    decir("1 bolsa en total")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(2), "Lote 2": D(1)}


def nombrando_el_lote(admin, est, cuales):
    """Lo que hacía el bot de antes al corregir la fecha nombrando el lote: se pierde `reparto` y queda la dosis."""
    id_, b = admin.execute("select id, borrador from mensaje_bot where establecimiento_id = %s "
                           "and estado = 'esperando_confirmacion'", (est["est"],)).fetchone()
    for n in cuales:
        datos, _ = Labor().corregir(b["cargas"][n]["datos"], extraccion(lote=str(n + 1), campo="Sánchez", fecha_dicha="ayer"),
                                    date.fromisoformat(b["referencia"]))
        assert datos["reparto"] is None and datos["insumos"][0]["dosis_ha"] == "1.2108"
        b["cargas"][n]["datos"] = datos
    admin.execute("update mensaje_bot set borrador = %s where id = %s", (json.dumps(b), id_))


@pytest.mark.parametrize("cuales", [[0], [1], [0, 1]])
@pytest.mark.parametrize("respuesta", ["Sí", "la 1 fue ayer"])
def test_un_borrador_viejo_que_perdio_el_reparto_tampoco_se_carga(decir, admin, est, cuales, respuesta):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    como_antes(admin, est)
    nombrando_el_lote(admin, est, cuales)
    assert "No la cargué" in decir(respuesta)
    assert bolsas(admin, est) == {} and stock(admin, est) == 0


def test_un_borrador_viejo_con_la_dosis_dicha_por_ha_se_carga(decir, admin, est):
    pedido = siembra()
    pedido["insumos"][0] |= {"cantidad": None, "dosis_ha": 1}
    decir("1 bolsa por ha en el 1 y el 2", **pedido)
    como_antes(admin, est, dosis="1", reparto=None)
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(120), "Lote 2": D(103)}


def test_un_borrador_viejo_que_no_quiso_el_reparto_se_carga(decir, admin, est):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("No")
    decir("1 bolsa por ha")
    como_antes(admin, est, dosis="1", reparto=False)
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(120), "Lote 2": D(103)}


def test_con_la_cuenta_nueva_corregir_nombrando_los_lotes_mantiene_el_total(decir, admin, est, modelo):
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("Sí")
    for n in (1, 2):
        modelo.extracciones[f"es el lote {n} y fue ayer"] = extraccion(lote=str(n), campo="Sánchez", fecha_dicha="ayer")
        decir(f"la {n} es el lote {n} y fue ayer")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(145), "Lote 2": D(125)}


def test_con_la_cuenta_nueva_no_quiso_el_reparto_y_corrige_el_lote(decir, admin, est, modelo):
    """La dosis la dijo la persona: que se haya preguntado por el reparto no la vuelve vieja."""
    decir("270 bolsas entre el 1 y el 2", **siembra())
    decir("No")
    decir("1 bolsa por ha")
    modelo.extracciones["es el lote 3"] = extraccion(lote="3", campo="Sánchez")
    decir("la 2 es el lote 3")
    decir("Sí")
    assert bolsas(admin, est) == {"Lote 1": D(120), "Lote 3": D(50)}
