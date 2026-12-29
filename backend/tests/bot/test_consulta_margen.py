"""Consulta de margen en el bot: «¿cuánto me deja Las 80?», «¿y si rinde 2.500?», «¿con cuánto empato?» (mejoras de
diciembre, punto 2; RB-17, RB-18, HU-07, RNF-16). Usa lo guardado en la calculadora del panel; el modelo solo elige el lote y
el rinde para probar.
"""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import consulta_margen, consultas, prompts, textos
from micampo.bot.formato import formatear
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import granos
from micampo.operaciones import labores as lab
from micampo.operaciones import proyecciones as op
from micampo.operaciones import referencias as ref

HOY = date(2026, 12, 3)
ESTIMACION = "Es una estimación con la cuenta hecha a mano en el panel."
DONDE = "Se carga en el panel: Más, «Cuentas de rendimiento»."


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
        "Las 80, Soja 2026/27: con rinde normal (2.200 kg/ha) te deja US$ 15.308. Son US$ 191,35 por ha, el 29% de lo que entra.\n"
        "Ingreso: US$ 52.800\n"
        "- 176 t a US$ 300 la tonelada, el precio que pusiste en el panel\n"
        "Costos: US$ 37.492\n"
        "- Labores e insumos: US$ 16.372 (US$ 6.772 ya cargados y US$ 9.600 que faltan)\n"
        "- Alquiler: US$ 7.840\n"
        "- Cosecha: US$ 3.600\n"
        "- Flete y comisión: US$ 9.680\n"
        "Con otro rinde:\n"
        "- Bajo (1.500 kg/ha): te deja US$ 19,85 por ha\n"
        "- Bueno (2.800 kg/ha): te deja US$ 338,35 por ha\n"
        "Para no perder tenés que sacar 1.419 kg/ha.\n" + ESTIMACION)


@pytest.mark.parametrize("rinde, unidad", [(2500, None), (2500, "kg"), (25, "qq"), ("2.5", "t")])
def test_con_otro_rinde(preguntar, rinde, unidad):
    assert preguntar({"lote": "las 80", "rinde": rinde, "rinde_unidad": unidad}) == (
        "Las 80, Soja 2026/27: con 2.500 kg/ha te deja US$ 21.188. Son US$ 264,85 por ha, el 35% de lo que entra.\n"
        "Ingreso: US$ 60.000\n"
        "- 200 t a US$ 300 la tonelada, el precio que pusiste en el panel\n"
        "Costos: US$ 38.812\n"
        "- Labores e insumos: US$ 16.372 (US$ 6.772 ya cargados y US$ 9.600 que faltan)\n"
        "- Alquiler: US$ 7.840\n"
        "- Cosecha: US$ 3.600\n"
        "- Flete y comisión: US$ 11.000\n"
        "Para no perder tenés que sacar 1.419 kg/ha.\n" + ESTIMACION)


def test_si_se_pierde_lo_dice(preguntar):
    assert preguntar({"lote": "las 80", "rinde": 1000}).startswith(
        "Las 80, Soja 2026/27: con 1.000 kg/ha perdés US$ 8.212. Son US$ 102,65 por ha, el 34% de lo que entra.")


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
        "Ojo: 1 labor tiene el costo incompleto; puede dejar menos:\n"
        "- Rastra cadena del 1/12/2026: falta el valor de referencia de Rastra cadena.\n" + ESTIMACION)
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
    assert texto.startswith("El Lote 5, Soja 2026/27: con rinde normal (2.200 kg/ha) te deja US$ 9.568. Son US$ 191,35 por ha")
    assert "a US$ 300 la tonelada, el precio de referencia\n" in texto
    assert texto.endswith("Es una estimación con los datos del lote y los valores de referencia.")


def test_un_lote_sin_cultivo(preguntar):
    assert preguntar({"lote": "bajo"}) == "Bajo todavía no tiene cultivo: la cuenta se puede hacer después de cargar la siembra."


def test_si_no_se_sabe_que_lote_se_elige_de_una_lista(preguntar, enviar, worker, canal, est):
    """El rinde que se dijo sigue valiendo al elegir."""
    assert preguntar({"lote": "este", "rinde": "2.5", "rinde_unidad": "t"}).startswith("¿De qué lote?\n1. Bajo\n2. Las 80\n")
    enviar(est["tel_dueno"], "2")
    worker.procesar_todo()
    assert canal.ultimo().texto.startswith("Las 80, Soja 2026/27: con 2.500 kg/ha te deja US$ 21.188. Son US$ 264,85 por ha")


# Con lo cosechado ------------------------------------------------------------------------------------------------------

@pytest.fixture
def referencias(pool, est, admin):
    """Molino (110 ha de girasol): precio 350, flete 50, cosecha 60; propio, salvo que se diga otra cosa."""
    girasol = est["girasol"] = admin.execute("select id from cultivo where nombre = 'Girasol'").fetchone()[0]

    def _poner(modo="propio", alquiler=None):
        with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
            ref.guardar_referencia(conn, girasol, hoy=HOY, precio="350", flete="50", cosecha="60", gasto_total="200")
            ref.guardar_alquiler(conn, est["campo"], campana_anio=2026, modo=modo, alquiler=alquiler,
                                 cultivo_id=girasol if modo == "alquilado_kg" else None)
    return _poner


def cosechar(pool, e, toneladas, destino="bolson", **kw):
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        if destino == "bolson":
            kw.setdefault("nombre_nueva", f"Casa-{toneladas}")
        granos.cargar_cosecha(conn, granos.preparar_cosecha(hoy=HOY, fecha=HOY, ciclo_id=c.obtener_lote(conn, e["Molino"]).ciclo.id,
                                                            toneladas=toneladas, destino=destino, **kw))


def cerrar(pool, admin, e):
    admin.execute("update ciclo set estado = 'cerrado', fecha_cierre = %s where lote_id = %s and estado = 'abierto'", (HOY, e["Molino"]))


def test_un_lote_cosechado_usa_lo_que_salio(preguntar, pool, est, referencias):
    """Antes contestaba con el rinde normal, aunque la cosecha ya estuviera cargada (Maxi, 28/12/2026)."""
    referencias()
    cosechar(pool, est, "154")
    cosechar(pool, est, "66")
    assert preguntar({"lote": "molino"}) == (
        "Molino, Girasol 2026/27: con lo cosechado (220 t, 2.000 kg/ha) te deja US$ 55.000. Son US$ 500 por ha, el 71% de lo que "
        "entra.\n"
        "Ingreso: US$ 77.000\n"
        "- Sin vender, 220 t a US$ 350, el precio de referencia: US$ 77.000\n"
        "Costos: US$ 22.000\n"
        "- Labores e insumos: US$ 4.400\n"
        "- Cosecha: US$ 6.600\n"
        "- Flete y comisión: US$ 11.000\n"
        "Para no perder había que sacar 334 kg/ha.\n"
        "Ojo: falta el valor de referencia del embolsado; puede dejar menos.\n"
        "Todavía puede cambiar: si falta cosechar o cargar algún gasto, o cuando se venda lo que queda.")


def test_lo_vendido_va_a_su_precio(preguntar, pool, est, referencias):
    referencias("alquilado_pct", "20")
    cosechar(pool, est, "120")
    cosechar(pool, est, "100", "directa", precio="330")
    texto = preguntar({"lote": "molino"})
    assert ("Ingreso: US$ 75.000\n- Vendido, 100 t a US$ 330 la tonelada: US$ 33.000\n"
            "- Lo demás, 120 t a US$ 350, el precio de referencia: US$ 42.000\nCostos: US$ 34.800\n") in texto
    assert "- Alquiler: US$ 12.800\n" in texto and "te deja US$ 40.200. " in texto


def test_un_lote_que_rindio_mal_dice_que_se_pierde(preguntar, pool, est, referencias):
    referencias("alquilado_kg", "400")
    cosechar(pool, est, "44")
    texto = preguntar({"lote": "molino"})
    assert "con lo cosechado (44 t, 400 kg/ha) perdés US$ 11.000. Son US$ 100 por ha, el 71% de lo que entra." in texto
    assert "Para no perder había que sacar 734 kg/ha." in texto


def test_con_un_rinde_dicho_se_prueba_ese_aunque_ya_este_cosechado(preguntar, pool, est, referencias):
    referencias()
    cosechar(pool, est, "220")
    assert "con 1.500 kg/ha te deja" in preguntar({"lote": "molino", "rinde": 1500})


def test_cosechado_sin_los_datos_para_la_cuenta(preguntar, pool, est):
    cosechar(pool, est, "220")
    assert preguntar({"lote": "molino"}) == (
        "Todavía no se puede hacer la cuenta de Molino (Girasol 2026/27), que lleva 220 t cosechadas: falta el precio de venta y si el "
        f"campo es propio o alquilado. {DONDE}")
    guardar(pool, est, "Molino", campo="propio", alquiler=None)            # con la cuenta a mano, el rinde que dio
    assert "Molino, Girasol 2026/27: con lo cosechado, 2.000 kg/ha te deja" in preguntar({"lote": "molino"})
    assert "- Molino, Girasol 2026/27, lleva 220 t: US$" in preguntar({})


def test_despues_de_cerrar_el_ciclo_se_sigue_pudiendo_preguntar(preguntar, pool, est, referencias, admin):
    referencias()
    cosechar(pool, est, "220")
    cerrar(pool, admin, est)
    texto = preguntar({"lote": "molino"})
    assert texto.startswith("Molino, Girasol 2026/27: con lo cosechado (220 t, 2.000 kg/ha) te deja US$ 55.000.")
    assert texto.endswith("Todavía puede cambiar, cuando se venda lo que queda.")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:     # y con la soja ya sembrada, por su grano
        soja = conn.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
        lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=est["Molino"], tipo_labor="siembra", fecha=HOY, ha="110",
                                                  cultivo_id=soja))
    assert "Girasol 2026/27: con lo cosechado" in preguntar({"lote": "molino", "cultivo": "girasol"})
    assert "Soja 2026/27" in preguntar({"lote": "molino"})
    assert "- Molino, Girasol 2026/27, cosechado: US$ 55.000 (US$ 500 por ha), entran US$ 77.000 y cuesta US$ 22.000\n" in preguntar({})


def test_la_suma_de_los_renglones_da_el_total(preguntar, pool, est, referencias):
    """Sin centavos, lo que se pierde al redondear va en el renglón más grande."""
    referencias("alquilado_pct", "17.5")
    cosechar(pool, est, "77.777")
    cosechar(pool, est, "33.333", "directa", precio="333.33")
    texto = preguntar({"lote": "molino"})
    numero = lambda t: int(t.rsplit("US$ ", 1)[1].replace(".", ""))
    ingreso, costos = texto.split("Ingreso: ")[1].split("\nPara no")[0].split("\nCostos: ")
    totales = []
    for bloque in (ingreso, costos):
        total, *partes = bloque.split("\n")
        assert numero(total) == sum(numero(p) for p in partes)
        totales.append(numero(total))
    assert f"te deja US$ {totales[0] - totales[1]:,}".replace(",", ".") in texto


def test_formato_de_whatsapp(preguntar, pool, est, referencias):
    referencias()
    cosechar(pool, est, "220")
    texto = formatear(preguntar({"lote": "molino"}))
    assert texto.startswith("🌻 *Molino, Girasol 2026/27:* con lo cosechado")
    assert "\n\n*Ingreso:* US$ 77.000\n- Sin vender" in texto and "\n\n*Costos:* US$ 22.000\n- Labores" in texto
    assert formatear(preguntar({"lote": "las 80"})).startswith("🫘 *Las 80, Soja 2026/27:*")      # antes, la soja llevaba un girasol
    assert formatear(preguntar({})).startswith("💰 *Cuánto deja cada lote")


# Varios lotes ---------------------------------------------------------------------------------------------------------

def test_sin_lote_van_todos(preguntar):
    assert preguntar({}) == (
        "Cuánto deja cada lote, con rinde normal:\n"
        "- Molino, Girasol 2026/27: faltan datos\n"
        "- Las 80, Soja 2026/27: US$ 15.308 (US$ 191,35 por ha), entran US$ 52.800 y cuesta US$ 37.492; para no perder, 1.419 kg/ha, a mano\n"
        "- Lote 5, Soja 2026/27: faltan datos\n"
        f"Es una estimación.\nLos que faltan: {DONDE[0].lower()}{DONDE[1:]}")


def test_un_lote_a_medio_cosechar_dice_cuanto_lleva_y_lo_avisa_junto_al_total(preguntar, pool, est, referencias):
    """Con 30 t en 110 ha salía «cosechado» y hundía el total sin decir por qué (Joni, 29/12/2026)."""
    referencias()
    cosechar(pool, est, "30", "directa", precio="350")
    aviso = ("Ojo, es una estimación: el total toma solo lo cosechado hasta ahora en Molino, con todos los gastos (si falta "
             "cosechar, va a cambiar)")
    texto = preguntar({})
    assert "- Molino, Girasol 2026/27, lleva 30 t: perdés US$ 2.000 (" in texto and "cosechado:" not in texto
    total = next(x for x in texto.split("\n") if x.startswith("Total: "))
    assert f"{total}\n{aviso}" in texto
    assert "Ojo, es una estimación: la cuenta toma solo lo cosechado hasta ahora en Molino" in preguntar({"cultivo": "girasol"})


def test_cerrado_ya_no_dice_que_falta_cosechar(preguntar, pool, est, referencias, admin):
    referencias()
    cosechar(pool, est, "30", "directa", precio="350")
    cerrar(pool, admin, est)
    texto = preguntar({})
    assert "- Molino, Girasol 2026/27, cosechado: perdés US$ 2.000 (" in texto and "hasta ahora" not in texto


def test_un_lote_cerrado_sin_datos_no_desaparece_de_la_lista(preguntar, pool, est, admin):
    """Sin estimación, el panel no lo guarda entre las cuentas cerradas, pero la cosecha está (Joni, 29/12/2026)."""
    cosechar(pool, est, "220")
    cerrar(pool, admin, est)
    texto = preguntar({})
    assert "- Molino, Girasol 2026/27, cosechado: faltan datos (el precio de venta y si el campo es propio o alquilado)\n" in texto
    assert "Los que faltan: " in texto


def test_un_cerrado_todo_vendido_no_necesita_el_precio_de_referencia(preguntar, pool, est, admin):
    """La estimación pide el precio del grano; lo cosechado ya vendido, no."""
    girasol = admin.execute("select id from cultivo where nombre = 'Girasol'").fetchone()[0]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        ref.guardar_referencia(conn, girasol, hoy=HOY, flete="50", cosecha="60", gasto_total="200")
        ref.guardar_alquiler(conn, est["campo"], campana_anio=2026, modo="propio", alquiler=None, cultivo_id=None)
    cosechar(pool, est, "220", "directa", precio="350")
    cerrar(pool, admin, est)
    texto = preguntar({})
    assert "- Molino, Girasol 2026/27, cosechado: US$ 55.000 (" in texto and "En 2 lotes" in texto


def test_de_cada_grano_va_la_ultima_campana(preguntar, pool, est, referencias, admin):
    """El girasol cerrado es de la campaña anterior a la soja en curso, pero es el último girasol; el de antes no va."""
    referencias()
    cosechar(pool, est, "220")
    cerrar(pool, admin, est)
    admin.execute("update ciclo set campana_anio = 2025 where lote_id = %s and estado = 'cerrado'", (est["Molino"],))
    assert "- Molino, Girasol 2025/26, cosechado: " in preguntar({})
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        labor(conn, est["Bajo"], "siembra", "20", "40", cultivo_id=est["girasol"])
    texto = preguntar({})
    assert "Girasol 2026/27" in texto and "2025/26" not in texto


def test_con_ventas_con_precio_no_se_usa_la_cuenta_a_mano(preguntar, pool, est):
    """Vendido a 200, la cuenta a mano lo calculaba a 300 (Joni, 29/12/2026)."""
    guardar(pool, est, "Molino", campo="propio", alquiler=None)
    cosechar(pool, est, "220", "directa", precio="200")
    texto = preguntar({"lote": "molino"})
    assert texto.startswith("Todavía no se puede hacer la cuenta de Molino (Girasol 2026/27), que lleva 220 t cosechadas: falta ")
    assert "si el campo es propio o alquilado" in texto and "US$" not in texto
    linea = next(x for x in preguntar({}).split("\n") if x.startswith("- Molino"))
    assert linea.startswith("- Molino, Girasol 2026/27, lleva 220 t: faltan datos (") and "si el campo es propio o alquilado" in linea


def test_la_lista_avisa_los_costos_incompletos(preguntar, pool, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        labor(conn, est["lote"], "rastra_cadena", "80")
    aviso = "Ojo, es una estimación: hay costos incompletos en Las 80 (puede dejar menos)."
    assert aviso in preguntar({})
    guardar(pool, est, gastos_a_mano="204.65", falta_gastar=None)          # a mano no depende de lo cargado
    assert "Ojo" not in preguntar({})


def test_por_cultivo_o_por_campo(preguntar, pool, est):
    guardar(pool, est, "Lote 5", malo="1000", normal="1200", bueno="1300")
    assert preguntar({"cultivo": "soja"}) == (
        "Cuánto deja cada lote, con rinde normal:\n"
        "- Las 80, Soja 2026/27: US$ 15.308 (US$ 191,35 por ha), entran US$ 52.800 y cuesta US$ 37.492; para no perder, 1.419 kg/ha, a mano\n"
        "- Lote 5, Soja 2026/27: perdés US$ 1.450 (US$ 29 por ha), entran US$ 18.000 y cuesta US$ 19.450; para no perder, 1.319 kg/ha, a mano\n"
        "Total: US$ 13.858, el 20% de lo que entra. En 2 lotes entran US$ 70.800 y cuesta US$ 56.942.\nEs una estimación.")
    assert "Las 80, Soja 2026/27: US$ 21.188 (US$ 264,85 por ha)" in preguntar({"campo": "La Loma", "rinde": 2500})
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
