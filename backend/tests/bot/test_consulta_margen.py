"""Consulta de margen en el bot: «¿cuánto me deja Las 80?», «¿y si rinde 2.500?», «¿con cuánto empato?» (mejoras de
diciembre, punto 2; RB-17, RB-18, HU-07, RNF-16). Usa lo guardado en la calculadora del panel; el modelo solo elige el lote y
el rinde para probar.
"""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import consulta_margen, consultas, prompts, textos
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import proyecciones as op
from micampo.operaciones import referencias as ref

HOY = date(2026, 12, 3)
ESTIMACION = "Es una estimación con la cuenta hecha a mano en el panel."
DONDE = "Se carga en el panel: Más, «¿Cuánto me deja?»."


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Las 80 (soja, calculadora guardada), Lote 5 (soja, sin calcular), Molino (girasol, sin calcular) y Bajo (sin cultivo)."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot margen")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    admin.execute("update lote set nombre = 'Las 80', ha_limpias = 80 where id = %s", (e["lote"],))
    cultivos = dict(admin.execute("select nombre, id from cultivo").fetchall())
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        c.renombrar_campo(conn, e["campo"], "La Loma")
        for nombre, ha in (("Lote 5", "50"), ("Molino", "110"), ("Bajo", "20")):
            e[nombre] = c.crear_lote(conn, e["campo"], nombre, ha)
        for lote, ha, precio, cultivo in (("lote", "80", "84.65", "Soja"), ("Lote 5", "50", "60", "Soja"),
                                          ("Molino", "110", "40", "Girasol")):
            labor(conn, e[lote], "siembra", ha, precio, cultivo_id=cultivos[cultivo])
    guardar(pool, e)
    return e


def labor(conn, lote, tipo, ha, precio=None, **kw):
    if precio:
        kw.update(contratado=True, precio_ha_declarado=precio)
    lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=date(2026, 12, 1), ha=ha, **kw))


def guardar(pool, e, lote="lote", **cambios):
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        op.guardar(conn, e[lote], op.preparar(**{
            "ciclo_id": c.obtener_lote(conn, e[lote]).ciclo.id, "malo": "1500", "normal": "2200", "bueno": "2800",
            "precio": "300", "flete": "55", "falta_gastar": "120", "cosecha": "45", "campo": "alquilado_kg", "alquiler": "400",
            **cambios}))


@pytest.fixture
def preguntar(worker, canal, enviar, modelo, est):
    def _preguntar(eleccion, quien="tel_dueno", texto="¿cuánto me deja?"):
        modelo.consultas[texto] = {"consulta": "margen", **eleccion}
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        enviar(est[quien] if quien in est else quien, texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _preguntar


# Un lote --------------------------------------------------------------------------------------------------------------

def test_cuanto_deja_un_lote(preguntar):
    assert preguntar({"lote": "las 80"}) == (
        "Las 80, Soja 2026/27: con rinde normal (2.200 kg/ha) te deja US$ 191,35 por ha, US$ 15.308 en las 80 ha.\n"
        "- Con rinde malo (1.500 kg/ha) te deja US$ 19,85 por ha\n"
        "- Con rinde bueno (2.800 kg/ha) te deja US$ 338,35 por ha\n"
        "Para no perder tenés que sacar 1.419 kg/ha.\n" + ESTIMACION)


@pytest.mark.parametrize("rinde, unidad", [(2500, None), (2500, "kg"), (25, "qq"), ("2.5", "t")])
def test_con_otro_rinde(preguntar, rinde, unidad):
    assert preguntar({"lote": "las 80", "rinde": rinde, "rinde_unidad": unidad}) == (
        "Las 80, Soja 2026/27: con 2.500 kg/ha te deja US$ 264,85 por ha, US$ 21.188 en las 80 ha.\n"
        "Para no perder tenés que sacar 1.419 kg/ha.\n" + ESTIMACION)


def test_si_se_pierde_lo_dice(preguntar):
    assert preguntar({"lote": "las 80", "rinde": 1000}).startswith(
        "Las 80, Soja 2026/27: con 1.000 kg/ha perdés US$ 102,65 por ha, US$ 8.212 en las 80 ha.")


@pytest.mark.parametrize("rinde, unidad", [(25, None), (0, None), (-5, "qq"), (5000, "t"), ("mucho", None), (True, None)])
def test_un_rinde_que_no_se_entiende_se_pregunta(preguntar, rinde, unidad):
    """«si rinde 25» pueden ser quintales o cualquier cosa: no se adivina."""
    assert preguntar({"lote": "las 80", "rinde": rinde, "rinde_unidad": unidad}) == consulta_margen.NO_ENTENDI_RINDE


def test_si_no_hay_rinde_que_alcance(preguntar, pool, est):
    guardar(pool, est, flete="300")
    assert "Con ese precio y ese flete no hay rinde que alcance para no perder." in preguntar({"lote": "las 80"})


def test_avisa_lo_que_puede_cambiar_la_cuenta(preguntar, pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        labor(conn, est["lote"], "disco", "80", "30")
        labor(conn, est["lote"], "rastra_cadena", "80")
    assert preguntar({"lote": "las 80"}).endswith(
        "Ojo: desde que se guardó se cargaron US$ 30 por ha; fijate si lo que falta gastar sigue igual.\n"
        "Ojo: 1 labor tiene el costo incompleto; puede dejar menos.\n" + ESTIMACION)
    guardar(pool, est, gastos_a_mano="204.65", falta_gastar=None)          # a mano no depende de lo cargado
    assert "Ojo" not in preguntar({"lote": "las 80"})


def test_un_lote_sin_cuenta_dice_que_falta_y_donde_se_carga(preguntar):
    assert preguntar({"lote": "lote 5"}) == (
        "Todavía no se puede hacer la cuenta del Lote 5 (Soja 2026/27): falta el precio de venta, el gasto total por ha y si el "
        f"campo es propio o alquilado. {DONDE}")


def test_con_los_datos_del_lote_no_hace_falta_guardar_nada(preguntar, pool, est, admin):
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        ref.guardar_referencia(conn, soja, hoy=HOY, precio="300", flete="55", cosecha="45", gasto_total="204.65")
        ref.guardar_alquiler(conn, est["campo"], campana_anio=2026, modo="alquilado_kg", alquiler="400", cultivo_id=soja)
    texto = preguntar({"lote": "lote 5"})
    assert texto.startswith("El Lote 5, Soja 2026/27: con rinde normal (2.200 kg/ha) te deja US$ 191,35 por ha")
    assert texto.endswith("Es una estimación con los datos del lote y los valores de referencia.")


def test_un_lote_sin_cultivo(preguntar):
    assert preguntar({"lote": "bajo"}) == "Bajo todavía no tiene cultivo: la cuenta se puede hacer después de cargar la siembra."


def test_si_no_se_sabe_que_lote_se_elige_de_una_lista(preguntar, enviar, worker, canal, est):
    """El rinde que se dijo sigue valiendo al elegir."""
    assert preguntar({"lote": "este", "rinde": "2.5", "rinde_unidad": "t"}).startswith("¿De qué lote?\n1. Bajo\n2. Las 80\n")
    enviar(est["tel_dueno"], "2")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Las 80, Soja 2026/27: con 2.500 kg/ha te deja US$ 264,85 por ha")


# Varios lotes ---------------------------------------------------------------------------------------------------------

def test_sin_lote_van_todos(preguntar):
    assert preguntar({}) == (
        "Cuánto deja cada lote por ha, con rinde normal:\n"
        "- Molino, Girasol 2026/27: faltan datos\n"
        "- Las 80, Soja 2026/27: US$ 191,35 (para no perder, 1.419 kg/ha), a mano\n"
        "- Lote 5, Soja 2026/27: faltan datos\n"
        f"Los que faltan: {DONDE[0].lower()}{DONDE[1:]}\nEs una estimación.")


def test_por_cultivo_o_por_campo(preguntar, pool, est):
    guardar(pool, est, "Lote 5", malo="1000", normal="1200", bueno="1300")
    assert preguntar({"cultivo": "soja"}) == (
        "Cuánto deja cada lote por ha, con rinde normal:\n"
        "- Las 80, Soja 2026/27: US$ 191,35 (para no perder, 1.419 kg/ha), a mano\n"
        "- Lote 5, Soja 2026/27: perdés US$ 29 (para no perder, 1.319 kg/ha), a mano\nEs una estimación.")
    assert "Las 80, Soja 2026/27: US$ 264,85" in preguntar({"campo": "La Loma", "rinde": 2500})
    assert "arroz" in preguntar({"cultivo": "arroz"})


def test_nada_calculado(preguntar, admin, est):
    admin.execute("delete from proyeccion where establecimiento_id = %s", (est["est"],))
    assert preguntar({}) == f"Todavía no se puede hacer la cuenta de ningún lote: faltan datos. {DONDE}"


def test_nada_sembrado(preguntar):
    assert preguntar({"cultivo": "trigo"}) == "No hay lotes con trigo en curso."


def test_una_lista_larga_se_corta(preguntar, pool, est, admin):
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        for n in range(10, 20):
            labor(conn, c.crear_lote(conn, est["campo"], f"Lote {n}", "10"), "siembra", "10", "1", cultivo_id=soja)
    texto = preguntar({})
    assert texto.count("\n- ") == consulta_margen.MAX_LINEAS and "\nY 3 más en el panel.\n" in texto


# Permisos y aislamiento -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("visibilidad, ve", [("sin_costos", False), ("costos", False), ("todo", True)])
def test_el_encargado_solo_si_ve_todo(preguntar, admin, est, visibilidad, ve):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
    for eleccion in ({"lote": "las 80"}, {}, {"lote": "este"}):
        assert (preguntar(eleccion, "tel_encargado") != op.SIN_PERMISO) == ve


def test_no_se_llega_al_lote_de_otro_establecimiento(preguntar, admin):
    otro = crear_establecimiento(admin, "Bot margen vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    for eleccion in ({"lote": "las 80"}, {}):
        assert "191,35" not in preguntar(eleccion, tel)


# Esquema, prompt y ayuda ----------------------------------------------------------------------------------------------

def test_el_modelo_la_puede_elegir_y_la_ayuda_la_nombra():
    props = prompts.ESQUEMA_CONSULTA["properties"]
    assert "margen" in props["consulta"]["enum"] and "margen" in consultas.CONSULTAS
    assert props["rinde"] == {"type": "number"}                            # sin unión: se omite si no se dice
    assert set(props["rinde_unidad"]["enum"]) == set(consulta_margen.KG)
    assert "deja" in textos.AYUDA and "deja" in consultas.NO_DISPONIBLE
