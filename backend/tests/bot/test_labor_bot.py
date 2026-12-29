"""Labores por el bot: borrador, lote y productos por nombre, lo que falta, reglas de la base como preguntas,
permisos por rol, corrección e idempotencia.

HU-01, HU-02, HU-04, HU-08, HU-20, HU-21; RF-08 a RF-10, RF-27; RN-02, RN-11, RN-13, RN-17, RN-34;
RB-02, RB-06 a RB-09, RB-18, RB-23, RB-25, RB-26, RB-29; RNF-16.
"""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as prod
from micampo.operaciones import valores as val

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

HOY = date(2026, 12, 3)


def como(pool, est, quien="dueno"):
    return transaccion(pool, est[quien], est["est"], "panel")


def cultivo(admin, nombre):
    return admin.execute("select id from cultivo where nombre = %s", (nombre,)).fetchone()[0]


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1200)
    datos = crear_establecimiento(admin, "Bot labores")
    for rol in ("dueno", "encargado"):
        datos["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                            (datos[rol],)).fetchone()[0]
    with como(pool, datos) as conn:
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", "10", "pulverizacion_mosquito"),
                                  val.ValorNuevo("pulverizacion", "12", "pulverizacion_dron"),
                                  val.ValorNuevo("servicio_labor", "45", "siembra")])
        datos["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l",
                                             precio_usd="4", concentracion_pct="48")
    return datos


def extraccion(**kw):
    base = {"lote": None, "campo": None, "tipo": None, "equipo": None, "fecha_dicha": None, "ha": None,
            "cultivo": None, "distancia_surcos_cm": None, "contratado": None, "descripcion": None, "costo": None,
            "temporales": None, "insumos": [], "insumos_quitar": []}
    return {**base, **kw}


PULVERIZACION = "ayer pulvericé el lote 1, 50 ha, con 2 litros de glifosato"


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.extracciones.update({
        PULVERIZACION: extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer", ha=50,
                                  insumos=[{"producto": "glifosato", "dosis_ha": 2, "cantidad": None, "unidad": "l"}]),
    })


def labores(admin, est):
    return admin.execute(
        "select l.fecha, t.codigo, l.ha, l.contratado, l.creado_por, l.origen, l.mensaje_id, l.costo_total_usd "
        "from labor l join tipo_labor t on t.id = l.tipo_labor_id "
        "where l.establecimiento_id = %s and l.anulada_en is null order by l.creado_en", (est["est"],)).fetchall()


def stock(admin, producto):
    return admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s",
                         (producto,)).fetchone()[0]


def conversar(worker, canal, enviar, tel, *mensajes):
    """Manda cada mensaje, procesa y devuelve la última respuesta del bot."""
    for m in mensajes:
        enviar(tel, m)
        worker.procesar_todo()
    return canal.ultimo()


# HU-01: carga completa -------------------------------------------------------------------------------------------

def test_hu01_el_bot_repite_todo_y_nada_se_guarda_hasta_el_si(worker, canal, admin, enviar, est):
    """Lote, labor (con el equipo, RN-11), insumos y cantidades; al confirmar, la labor queda en el ciclo de su fecha,
    con el stock descontado y el costo guardado."""
    m = enviar(est["tel_dueno"], PULVERIZACION)
    worker.procesar_todo()
    pregunta = canal.ultimo()
    assert pregunta.texto == (
        "Labor: Pulverización con mosquito en Lote 1, 50 ha, el miércoles 2/12/2026.\nServicio propio.\n"
        "- Glifosato 48%: 2 l/ha.\n"
        "Ciclo: en preparación, sin cultivo.\n"
        "Costo: US$ 900 (US$ 18 por ha): servicio US$ 500 (valor de referencia) + insumos US$ 400.\n"
        "Si fue un servicio contratado, decime cuánto te cobraron y lo cambio.\n"
        "¿La cargo? Si algo está mal, decime qué cambia.")
    assert pregunta.opciones == ["Sí", "Corregir", "Cancelar"]
    assert labores(admin, est) == [] and stock(admin, est["glifo"]) == 0

    enviar(est["tel_dueno"], "Sí")
    worker.procesar_todo()
    assert canal.textos()[-2:] == ["Listo, cargué la labor: Pulverización con mosquito en Lote 1, 50 ha, "
                                   "el miércoles 2/12/2026.",
                                   "Glifosato 48% quedó en −100 l. ¿Cargamos la compra?"]        # D6 (23/12/2026)
    assert labores(admin, est) == [(date(2026, 12, 2), "pulverizacion_mosquito", Decimal("50.00"), False,
                                    est["dueno"], "bot", m, Decimal("900.00"))]
    assert stock(admin, est["glifo"]) == Decimal("-100")
    assert admin.execute("select count(*) from auditoria where tabla = 'labor' and mensaje_id = %s",
                         (m,)).fetchone()[0] >= 1


def test_hu01_hu08_el_encargado_sin_costos_ve_cantidades_nunca_costos(worker, canal, admin, enviar, est):
    texto = conversar(worker, canal, enviar, est["tel_encargado"], PULVERIZACION).texto
    assert "- Glifosato 48%: 2 l/ha." in texto
    assert "US$" not in texto and "Costo" not in texto
    conversar(worker, canal, enviar, est["tel_encargado"], "si")
    assert labores(admin, est)[0][4] == est["encargado"]


def test_el_encargado_con_costos_ve_el_costo(worker, canal, admin, enviar, est):
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    assert "Costo: US$ 900 (US$ 18 por ha): servicio US$ 500 (valor de referencia) + insumos US$ 400." in conversar(worker, canal, enviar, est["tel_encargado"],
                                                           PULVERIZACION).texto


def test_hu04_el_mismo_mensaje_dos_veces_genera_una_sola_labor(worker, canal, admin, enviar, est):
    tel = est["tel_dueno"]
    for _ in range(2):
        enviar(tel, PULVERIZACION, id_canal=f"wamid.labor-{est['est']}")
    worker.procesar_todo()
    for _ in range(2):
        enviar(tel, "si", id_canal=f"wamid.labor-si-{est['est']}")
    worker.procesar_todo()
    assert len(labores(admin, est)) == 1 and stock(admin, est["glifo"]) == Decimal("-100")


# RB-08: pregunta solo lo que falta ---------------------------------------------------------------------------------

def test_sin_ha_dichas_se_asume_todo_el_lote_y_se_puede_corregir(worker, canal, admin, enviar, est, modelo):
    """Decisión del 8/12/2026: si no se dicen las ha, se toma todo el lote (casi siempre es así)."""
    modelo.extracciones["pasé el disco en el lote 1"] = extraccion(lote="lote 1", tipo="disco")
    modelo.extracciones["fueron 80 ha"] = extraccion(ha=80)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "pasé el disco en el lote 1")
    assert "¿Cuántas ha" not in r.texto
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1, 100 ha, el jueves 3/12/2026.")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fueron 80 ha")
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1, 80 ha, el jueves 3/12/2026.")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert labores(admin, est)[0][2] == Decimal("80")             # la columna ha


def test_pregunta_el_tipo_de_labor(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["hice una labor en el lote 1, 10 ha"] = extraccion(lote="lote 1", ha=10)
    modelo.extracciones["fue rolo"] = extraccion(tipo="rolo_picador")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "hice una labor en el lote 1, 10 ha")
    assert r.texto.startswith("¿Qué labor fue?")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fue rolo")
    assert r.texto.startswith("Labor: Rolo picador en Lote 1, 10 ha")


def test_pregunta_la_dosis_de_un_insumo(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["fumigué el lote 1, 50 ha, con glifosato"] = extraccion(
        lote="lote 1", tipo="pulverizacion", ha=50, insumos=[{"producto": "glifosato"}])
    modelo.extracciones["800 cc por ha"] = extraccion(insumos=[{"producto": "glifosato", "dosis_ha": 800,
                                                                "unidad": "cc"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fumigué el lote 1, 50 ha, con glifosato")
    assert r.texto == "¿Cuánto Glifosato 48% se usó? Decime la dosis por ha o el total, en litros."
    r = conversar(worker, canal, enviar, est["tel_dueno"], "800 cc por ha")
    assert "- Glifosato 48%: 0,8 l/ha." in r.texto      # los cc se pasan a litros


# Lote y productos por nombre (RB-06, RB-26) -------------------------------------------------------------------------

def test_lote_con_el_mismo_nombre_en_dos_campos_se_elige_de_una_lista(worker, canal, admin, enviar, est):
    otro_campo = admin.execute("insert into campo (establecimiento_id, nombre) values (%s, 'La Loma') returning id",
                               (est["est"],)).fetchone()[0]
    otro = admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) "
                         "values (%s, %s, 'Lote 1', 60) returning id", (est["est"], otro_campo)).fetchone()[0]
    r = conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    assert r.texto == "¿En qué lote?\n1. Lote 1 (Campo)\n2. Lote 1 (La Loma)"
    r = conversar(worker, canal, enviar, est["tel_dueno"], "2")
    assert r.texto.startswith("Labor: Pulverización con mosquito en Lote 1 (La Loma), 50 ha")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert admin.execute("select lote_id from labor where establecimiento_id = %s", (est["est"],)).fetchone()[0] == otro


def test_lote_que_no_existe(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["disco en el lote 9, 10 ha"] = extraccion(lote="lote 9", tipo="disco", ha=10)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "disco en el lote 9, 10 ha")
    assert r.texto == "No encontré el lote «lote 9». ¿En qué lote?\n1. Lote 1"
    r = conversar(worker, canal, enviar, est["tel_dueno"], "1")
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1, 10 ha")


def test_rnf16_no_se_encuentran_lotes_ni_productos_de_otro_establecimiento(worker, canal, admin, pool, enviar, est,
                                                                          modelo):
    otro = crear_establecimiento(admin, "Ajeno")
    admin.execute("update lote set nombre = 'Lote Ajeno' where id = %s", (otro["lote"],))
    with como(pool, otro) as conn:
        prod.crear_producto(conn, nombre="Herbicida Ajeno Xq", categoria="herbicida", unidad="l", precio_usd="3")
    modelo.extracciones["disco en el lote ajeno"] = extraccion(lote="lote ajeno", tipo="disco", ha=10)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "disco en el lote ajeno")
    assert r.texto.startswith("No encontré el lote «lote ajeno».")
    conversar(worker, canal, enviar, est["tel_dueno"], "Cancelar")
    modelo.extracciones["fumigué el lote 1, 10 ha, 2 l de herbicida ajeno xq"] = extraccion(
        lote="lote 1", tipo="pulverizacion", ha=10,
        insumos=[{"producto": "herbicida ajeno xq", "dosis_ha": 2, "unidad": "l"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fumigué el lote 1, 10 ha, 2 l de herbicida ajeno xq")
    # El producto del otro establecimiento no aparece: se ofrece crear uno nuevo en este (RB-28).
    assert r.texto.startswith("«Herbicida ajeno xq» no está entre tus productos ni en el catálogo: lo agrego como "
                              "nuevo. ¿Qué es?\n1. Herbicida")


def test_rb26_varias_concentraciones_lista_numerada_con_precio(worker, canal, admin, pool, enviar, est):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    r = conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    assert r.texto == ("«glifosato»: ¿cuál?\n1. Glifosato 48% (US$ 4 por litro)\n"
                       "2. Glifosato 66% (US$ 6 por litro)")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "2")
    assert "- Glifosato 66%: 2 l/ha." in r.texto       # la elección se ve en la confirmación


@pytest.mark.parametrize("respuesta", ["Dos.", "la segunda", "Glifosato 66%", "Glifosato, 66 por ciento.",
                                       "el 66"])
def test_rb26_se_elige_con_el_numero_en_palabras_o_el_nombre(worker, canal, pool, enviar, est, modelo, respuesta):
    """Desde un audio la respuesta llega como «Dos.» o con el nombre: no puede quedar trabada en la lista."""
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    llamadas = len(modelo.llamadas)
    r = conversar(worker, canal, enviar, est["tel_dueno"], respuesta)
    assert len(modelo.llamadas) == llamadas                       # reglas fijas, sin el modelo
    assert "- Glifosato 66%: 2 l/ha." in r.texto


def test_rb26_el_nombre_que_entiende_el_modelo_elige_la_opcion_y_no_suma_otro_insumo(
        worker, canal, admin, pool, enviar, est, modelo):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    texto = "ese que compramos la semana pasada, el sesenta y seis"
    modelo.extracciones[texto] = extraccion(insumos=[{"producto": "Glifosato 66%", "dosis_ha": None,
                                                      "cantidad": None, "unidad": None}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "- Glifosato 66%: 2 l/ha." in r.texto
    assert r.texto.count("\n- ") == 1                             # un solo insumo
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert admin.execute("select count(*) from labor_insumo i join labor l on l.id = i.labor_id "
                         "where l.establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


def test_rb26_el_encargado_sin_costos_ve_la_lista_sin_precios(worker, canal, admin, pool, enviar, est):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    r = conversar(worker, canal, enviar, est["tel_encargado"], PULVERIZACION)
    assert r.texto == "«glifosato»: ¿cuál?\n1. Glifosato 48%\n2. Glifosato 66%"


def test_rb19_producto_del_catalogo_se_usa_y_se_agrega_al_cargar(worker, canal, admin, enviar, est, modelo):
    s = uuid.uuid4().hex[:6]
    nombre = f"Zqcatalogo{s}"
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                        "values (%s, %s, 'herbicida', 'l', 5) returning id",
                        (codigo_libre(admin, "herbicida"), nombre)).fetchone()[0]
    texto = f"pulvericé el lote 1, 10 ha, 1 litro de {nombre.lower()}"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10,
                                            insumos=[{"producto": nombre.lower(), "dosis_ha": 1, "unidad": "l"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert f"- {nombre}: 1 l/ha." in r.texto
    assert admin.execute("select count(*) from producto where catalogo_id = %s", (cat,)).fetchone()[0] == 0
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert admin.execute("select count(*) from producto where catalogo_id = %s and establecimiento_id = %s",
                         (cat, est["est"])).fetchone()[0] == 1


def _marca_en_kilos(admin):
    """Como «Roundup Control Max» en el catálogo: un alias de un glifosato granulado, en kilos."""
    s = uuid.uuid4().hex[:6]
    nombre, marca = f"Zqgranulado{s}", f"zqmarca{s}"
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd, alias) "
                  "values (%s, %s, 'herbicida', 'kg', 7, %s)", (codigo_libre(admin, "herbicida"), nombre,
                                                                   [f"{marca} control max"]))
    return nombre, marca


def test_una_marca_dicha_en_litros_que_va_en_kilos_se_pregunta_en_kilos(worker, canal, admin, enviar, est, modelo):
    """13/12: «2,5 litros de Roundup» y el Roundup (glifosato granulado) va en kilos. Antes se bloqueaba la carga;
    ahora se pregunta la dosis en su unidad, una vez, y la respuesta corta no pasa por el modelo."""
    nombre, marca = _marca_en_kilos(admin)
    texto = f"pulvericé el lote 1, 10 ha, 2,5 litros por ha de {marca}"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10, insumos=[
        {"producto": marca, "dosis_ha": 2.5, "unidad": "l", "categoria": "herbicida"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == (f"{nombre} se carga en kilos. ¿Cuánto {nombre} se usó? Decime la dosis por ha o el total, "
                       f"en kilos.")
    llamadas = len(modelo.llamadas)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "eh, 2,5 kilos por hectárea")
    assert len(modelo.llamadas) == llamadas
    assert f"- {marca.capitalize()} (equivale a {nombre}): 2,5 kg/ha." in r.texto


def test_rb28_no_te_dije_eso_no_vuelve_a_proponer_el_mismo_y_conserva_la_dosis(worker, canal, admin, enviar, est,
                                                                              modelo):
    nombre, marca = _marca_en_kilos(admin)
    texto = f"pulvericé el lote 1, 10 ha, 2 kilos por ha de {marca}"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10, insumos=[
        {"producto": marca, "dosis_ha": 2, "unidad": "kg", "categoria": "herbicida"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    # Elegido por el alias: se muestra lo que dijo para que se vea qué se tomó por qué.
    assert f"- {marca.capitalize()} (equivale a {nombre}): 2 kg/ha." in r.texto
    rechazo = f"no te dije {nombre.lower()}, te dije {marca}"
    modelo.extracciones[rechazo] = extraccion(insumos=[{"producto": marca, "dosis_ha": None, "cantidad": None,
                                                        "unidad": None}], insumos_quitar=[nombre.lower()])
    conversar(worker, canal, enviar, est["tel_dueno"], "Corregir")
    r = conversar(worker, canal, enviar, est["tel_dueno"], rechazo)
    assert f"- {marca.capitalize()}: 2 kg/ha. Producto nuevo: herbicida, en kilos" in r.texto
    assert nombre not in r.texto


def test_el_lote_dicho_con_el_campo_adentro(worker, canal, admin, enviar, est, modelo):
    """13/12: «el lote de Sánchez 1» es el Lote 1 del Campo Sánchez."""
    campo = admin.execute("insert into campo (establecimiento_id, nombre) values (%s, 'Campo Sánchez') returning id",
                          (est["est"],)).fetchone()[0]
    admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias, ha_monte) "
                  "values (%s, %s, 'Lote 1', 50, 0)", (est["est"], campo))
    texto = "disco en el lote de sánchez 1, 20 ha"
    modelo.extracciones[texto] = extraccion(lote="Sánchez 1", tipo="disco", ha=20)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1 (Campo Sánchez), 20 ha")


# Reglas de la base como preguntas -----------------------------------------------------------------------------------

def test_rn34_mas_ha_que_las_limpias_se_vuelve_a_preguntar(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["disco en el lote 1, 150 ha"] = extraccion(lote="lote 1", tipo="disco", ha=150)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "disco en el lote 1, 150 ha")
    assert r.texto.endswith("¿Cuántas ha se trabajaron? Lote 1 tiene 100 ha limpias: si fue todo, decime «todo».")
    assert "150" in r.texto
    r = conversar(worker, canal, enviar, est["tel_dueno"], "100")
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1, 100 ha")


@pytest.mark.parametrize("quien", ["dueno", "encargado"])
def test_rn11_fumigar_con_dron_se_carga_sin_preguntar(worker, canal, admin, enviar, est, modelo, quien):
    """Decidido el 15/12/2026: el establecimiento no tiene dron cargado como propio y no se lo pregunta. La
    confirmación muestra el equipo."""
    modelo.extracciones["fumigué con dron el lote 1, 20 ha"] = extraccion(
        lote="lote 1", tipo="pulverizacion", equipo="dron", ha=20)
    r = conversar(worker, canal, enviar, est["tel_" + quien], "fumigué con dron el lote 1, 20 ha")
    assert r.texto.startswith("Labor: Pulverización con dron en Lote 1, 20 ha, el jueves 3/12/2026.\nServicio propio.\nCiclo:")
    assert r.opciones == ["Sí", "Corregir", "Cancelar"] and labores(admin, est) == []
    conversar(worker, canal, enviar, est["tel_" + quien], "Sí")
    assert labores(admin, est)[0][1:4] == ("pulverizacion_dron", Decimal("20.00"), False)


def test_costo_contratado_dicho_se_repite_tambien_al_encargado(worker, canal, admin, enviar, est, modelo):
    """RN-11: con "contraté", el costo real. El encargado sin costos ve lo que dijo (decisión del 6/12/2026), no el
    costo calculado."""
    texto = "vino el contratista al lote 1, disco 40 ha a 20 dólares la ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="disco", ha=40, contratado=True,
                                            costo={"importe": 20, "por": "ha", "moneda": "USD"})
    r = conversar(worker, canal, enviar, est["tel_encargado"], texto)
    assert r.texto == ("Labor: Disco desencontrado en Lote 1, 40 ha, el jueves 3/12/2026.\nServicio contratado: US$ 20 por ha.\n"
                       "Ciclo: en preparación, sin cultivo.\n¿La cargo? Si algo está mal, decime qué cambia.")


def test_hu20_rb23_labor_en_un_ciclo_cerrado(worker, canal, admin, pool, enviar, est, modelo):
    """Se avisa que el ciclo está cerrado y que solo el dueño lo reabre; se pregunta otra fecha."""
    with como(pool, est) as conn:
        lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=est["lote"], tipo_labor="siembra",
                                                  fecha=date(2026, 11, 1), ha="100",
                                                  cultivo_id=cultivo(admin, "Maíz")))
        lab.cerrar_lote(conn, est["lote"], date(2026, 11, 20), HOY)
    modelo.extracciones["el 10/11 pasé el disco en el lote 1, 10 ha"] = extraccion(
        lote="lote 1", tipo="disco", ha=10, fecha_dicha="10/11")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "el 10/11 pasé el disco en el lote 1, 10 ha")
    assert r.texto.startswith("La labor del 10/11/2026 cae en el ciclo de Maíz")
    assert "solo el dueño puede reabrirlo" in r.texto and r.texto.endswith("¿Qué día fue la labor? (por ejemplo: "
                                                                          "hoy, ayer, el martes o 2/12)")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "hoy")
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1, 10 ha, el jueves 3/12/2026.")


def test_rn02_siembra_con_otro_cultivo_abierto_pregunta_y_cierra_el_lote(worker, canal, admin, pool, enviar, est,
                                                                          modelo):
    with como(pool, est) as conn:
        lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=est["lote"], tipo_labor="siembra",
                                                  fecha=date(2026, 9, 1), ha="100",
                                                  cultivo_id=cultivo(admin, "Maíz")))
    texto = "hoy sembré soja en el lote 1, 100 ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", cultivo="soja", ha=100,
                                            fecha_dicha="hoy")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("El lote tiene abierto el ciclo de Maíz")
    assert r.texto.endswith("¿Terminaste de cosechar? Si me decís que sí, cierro el lote el jueves 3/12/2026 y "
                            "cargo la siembra.")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert r.texto.startswith("Labor: Siembra de Soja en Lote 1, 100 ha, el jueves 3/12/2026.")
    assert "Antes cierro el ciclo de Maíz" in r.texto
    assert admin.execute("select count(*) from ciclo where lote_id = %s and estado = 'cerrado'",
                         (est["lote"],)).fetchone()[0] == 0             # nada se cierra antes del Sí
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    ciclos = admin.execute("select cu.nombre, c.estado, c.fecha_cierre from ciclo c join cultivo cu "
                           "on cu.id = c.cultivo_id where c.lote_id = %s order by c.fecha_inicio",
                           (est["lote"],)).fetchall()
    assert ciclos == [("Maíz", "cerrado", HOY), ("Soja", "abierto", None)]


def test_rn02_si_no_termino_de_cosechar_no_se_carga(worker, canal, admin, pool, enviar, est, modelo):
    with como(pool, est) as conn:
        lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=est["lote"], tipo_labor="siembra",
                                                  fecha=date(2026, 9, 1), ha="100",
                                                  cultivo_id=cultivo(admin, "Maíz")))
    texto = "hoy sembré soja en el lote 1, 100 ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", cultivo="soja", ha=100)
    conversar(worker, canal, enviar, est["tel_dueno"], texto)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "no")
    assert r.texto.endswith("Corregí el dato o cancelá la carga.")
    assert len(labores(admin, est)) == 1


# Siembra y semillas (RN-13) -------------------------------------------------------------------------------------

def test_siembra_el_cultivo_sale_de_la_semilla_y_se_ven_kg_y_bolsas(worker, canal, admin, pool, enviar, est, modelo):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="DM 46i20", categoria="semilla", unidad="bolsa", precio_usd="30",
                            cultivo_id=cultivo(admin, "Soja"), kg_por_bolsa="40")
    texto = "sembré el lote 1, 100 ha, 70 kilos por ha de dm 46i20"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", ha=100,
                                            insumos=[{"producto": "dm 46i20", "dosis_ha": 70, "unidad": "kg"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("Labor: Siembra de Soja en Lote 1, 100 ha, el jueves 3/12/2026.\nServicio propio.\n"
                              "- DM 46i20: 70 kg/ha.\n")


@pytest.mark.parametrize("dicho, nombre", [("vicia", "Vicia"), ("trébol", "Trébol"), ("trebol", "Trébol")])
def test_siembra_de_vicia_y_trebol(worker, canal, admin, enviar, est, modelo, dicho, nombre):
    """Pedido del 28/12/2026: se reconocen como los demás, también sin tilde."""
    texto = f"sembré {dicho} en el lote 1, 100 ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", cultivo=dicho, ha=100)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith(f"Labor: Siembra de {nombre} en Lote 1, 100 ha, ")
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert admin.execute("select k.nombre from labor l join cultivo k on k.id = l.cultivo_id where l.establecimiento_id = %s",
                         (est["est"],)).fetchall() == [(nombre,)]


# Distancia entre surcos (pedido del 17/12/2026): opcional, solo en la siembra -------------------------------------

SIEMBRA = "ayer sembramos soja en el lote 1, 100 ha, a 52"


def siembra(modelo, distancia=52, texto=SIEMBRA, **kw):
    modelo.extracciones[texto] = extraccion(**{"lote": "lote 1", "tipo": "siembra", "cultivo": "soja", "ha": 100,
                                               "fecha_dicha": "ayer", "distancia_surcos_cm": distancia, **kw})
    return texto


def distancias(admin, est):
    return [f[0] for f in admin.execute("select distancia_surcos_cm from labor where establecimiento_id = %s "
                                        "and anulada_en is null", (est["est"],)).fetchall()]


@pytest.mark.parametrize("dicha, texto, guardada", [(52, "52", "52.0"), (Decimal("17.5"), "17,5", "17.5")])
def test_surcos_lo_dicho_se_ve_en_la_confirmacion_y_se_guarda(worker, canal, admin, enviar, est, modelo, dicha, texto,
                                                              guardada):
    r = conversar(worker, canal, enviar, est["tel_dueno"], siembra(modelo, dicha))
    resumen = "Siembra de Soja en Lote 1, 100 ha, el miércoles 2/12/2026."
    # Las notas van al final, justo antes de la pregunta: primero la variedad, las cantidades y el costo.
    assert r.texto.startswith(f"Labor: {resumen}\nServicio propio.\nCiclo: Soja 2026/27.\n")
    assert f"\nNotas: a {texto} cm entre surcos.\nSi fue un servicio" in r.texto
    assert distancias(admin, est) == []
    assert conversar(worker, canal, enviar, est["tel_dueno"], "Sí").texto == f"Listo, cargué la labor: {resumen}"
    assert distancias(admin, est) == [Decimal(guardada)]


def test_surcos_si_no_se_dice_no_se_pregunta_ni_se_nombra(worker, canal, admin, enviar, est, modelo):
    r = conversar(worker, canal, enviar, est["tel_dueno"], siembra(modelo, None))
    assert r.texto.startswith("Labor: Siembra de Soja en Lote 1, 100 ha, el miércoles 2/12/2026.\n")
    assert r.texto.endswith("¿La cargo? Si algo está mal, decime qué cambia.") and "surcos" not in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert distancias(admin, est) == [None]


@pytest.mark.parametrize("correccion, notas, guardada", [(38, "Notas: a 38 cm entre surcos.\n", Decimal("38.0")),
                                                         (0, "", None)])
def test_surcos_se_corrige_o_se_saca(worker, canal, admin, enviar, est, modelo, correccion, notas, guardada):
    modelo.extracciones["la distancia está mal"] = extraccion(distancia_surcos_cm=correccion)
    r = conversar(worker, canal, enviar, est["tel_dueno"], siembra(modelo), "la distancia está mal")
    assert r.texto.startswith(f"Labor: Siembra de Soja en Lote 1, 100 ha, el miércoles 2/12/2026.\nServicio propio.\nCiclo: Soja 2026/27.\n")
    assert f"\n{notas}Si fue un servicio" in r.texto and ("Notas:" in r.texto) == bool(notas)
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert distancias(admin, est) == [guardada]


def test_surcos_corregir_otro_dato_no_la_borra(worker, canal, enviar, est, modelo):
    modelo.extracciones["fueron 40 ha"] = extraccion(ha=40)
    r = conversar(worker, canal, enviar, est["tel_dueno"], siembra(modelo), "fueron 40 ha")
    assert "40 ha, el" in r.texto and "Notas: a 52 cm entre surcos." in r.texto


@pytest.mark.parametrize("dicha", [Decimal("0.52"), Decimal("14.9"), Decimal("100.1"), 5200, -52])
@pytest.mark.parametrize("respuesta, guardada", [("52 cm", Decimal("52.0")), ("a 17,5", Decimal("17.5")),
                                                 ("no sé", None)])
def test_surcos_un_valor_absurdo_se_pregunta_y_no_traba_la_carga(worker, canal, admin, enviar, est, modelo, dicha,
                                                                 respuesta, guardada):
    r = conversar(worker, canal, enviar, est["tel_dueno"], siembra(modelo, dicha))
    assert r.texto == ("La distancia entre surcos va de 15 a 100 cm. ¿A cuántos cm entre surcos? Si no sabés, decime "
                       "«no sé» y va sin ese dato.")
    r = conversar(worker, canal, enviar, est["tel_dueno"], respuesta)
    assert r.texto.startswith("Labor: Siembra de Soja") and "¿La cargo?" in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert distancias(admin, est) == [guardada]


def test_surcos_fuera_de_la_siembra_no_se_anota_y_se_avisa(worker, canal, admin, enviar, est, modelo):
    texto = siembra(modelo, tipo="fertilizacion", cultivo=None, texto="fertilizamos el lote 1 a 52")
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("Labor: Fertilización en Lote 1, 100 ha, el miércoles 2/12/2026.\nServicio propio.\n"
                              "La distancia entre surcos va solo en la siembra: no la anoto.\n")
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert distancias(admin, est) == [None]


def test_surcos_el_encargado_tambien_la_carga_y_la_ve(worker, canal, admin, enviar, est, modelo):
    r = conversar(worker, canal, enviar, est["tel_encargado"], siembra(modelo))
    assert "a 52 cm entre surcos" in r.texto and "US$" not in r.texto
    conversar(worker, canal, enviar, est["tel_encargado"], "Sí")
    assert distancias(admin, est) == [Decimal("52.0")]


# Carpida manual y "otra" (decisión del 17/12/2026): el bot no calcula con temporales ----------------------------

CARPIDA = "carpimos a mano el lote 1, 20 ha, 3 temporales 2 días a 15000 pesos"
SIN_CALCULO = "No calculo el costo con los temporales."
PREGUNTA_COSTO = ("¿Cuánto costó? Decime el importe, si es por ha o total, y si es en pesos o dólares. Si no sabés, "
                  "decime «no sé» y queda con costo incompleto.")


def precio_carpida(pool, est, valor="8"):
    with como(pool, est) as conn:
        val.cargar_valores(conn, [val.ValorNuevo("servicio_labor", valor, "carpida")])


def carpida_de(admin, est):
    return admin.execute("select costo_servicio_usd, costo_incompleto, precio_ha_declarado, costo_declarado, "
                         "moneda from labor l join tipo_labor t on t.id = l.tipo_labor_id "
                         "where l.establecimiento_id = %s and t.codigo = 'carpida'", (est["est"],)).fetchall()


def test_carpida_con_temporales_usa_el_precio_por_ha_de_referencia(worker, canal, admin, pool, enviar, est, modelo):
    precio_carpida(pool, est)
    modelo.extracciones[CARPIDA] = extraccion(lote="lote 1", tipo="carpida", ha=20, temporales=True)
    r = conversar(worker, canal, enviar, est["tel_encargado"], CARPIDA)
    assert r.texto.startswith("Labor: Carpida manual en Lote 1, 20 ha, el jueves 3/12/2026.\n"
                              "Temporales: no calculo con eso; va el precio por ha de referencia de la carpida. Si "
                              "sabés cuánto costó, decímelo.\n")
    assert "US$" not in r.texto and "15.000" not in r.texto              # RB-18: el encargado no ve costos
    conversar(worker, canal, enviar, est["tel_encargado"], "si")
    assert carpida_de(admin, est) == [(Decimal("160.00"), False, None, None, "USD")]    # 20 ha × US$ 8
    assert admin.execute("select count(*) from carpida where establecimiento_id = %s",
                         (est["est"],)).fetchone()[0] == 0


def test_el_dueno_ve_que_el_costo_sale_del_valor_de_referencia(worker, canal, pool, enviar, est, modelo):
    precio_carpida(pool, est)
    modelo.extracciones[CARPIDA] = extraccion(lote="lote 1", tipo="carpida", ha=20, temporales=True)
    r = conversar(worker, canal, enviar, est["tel_dueno"], CARPIDA)
    assert "Costo: US$ 160 (US$ 8 por ha): servicio US$ 160 (valor de referencia)." in r.texto


def test_carpida_con_temporales_sin_referencia_pregunta_el_costo(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones[CARPIDA] = extraccion(lote="lote 1", tipo="carpida", ha=20, temporales=True)
    modelo.extracciones["120 mil pesos en total"] = extraccion(costo={"importe": 120000, "por": "total",
                                                                      "moneda": "ARS"})
    r = conversar(worker, canal, enviar, est["tel_encargado"], CARPIDA)
    assert r.texto == f"{SIN_CALCULO} {PREGUNTA_COSTO}"
    r = conversar(worker, canal, enviar, est["tel_encargado"], "120 mil pesos en total")
    assert "Costo: $ 120.000 en total." in r.texto and "Temporales" not in r.texto
    conversar(worker, canal, enviar, est["tel_encargado"], "si")
    costo, incompleto, por_ha, total, moneda = carpida_de(admin, est)[0]
    assert (incompleto, por_ha, total, moneda) == (False, None, Decimal("120000.00"), "ARS")
    assert costo == round(Decimal(120000) / 1200, 2)                     # con el dólar actual (RN-16)


@pytest.mark.parametrize("no_se", ["no sé", "No se.", "ni idea"])
def test_carpida_sin_costo_y_sin_referencia_queda_incompleta(worker, canal, admin, enviar, est, modelo, no_se):
    modelo.extracciones[CARPIDA] = extraccion(lote="lote 1", tipo="carpida", ha=20, temporales=True)
    conversar(worker, canal, enviar, est["tel_dueno"], CARPIDA)
    r = conversar(worker, canal, enviar, est["tel_dueno"], no_se)
    assert ("No hay precio de referencia para Carpida manual: la labor queda con costo incompleto hasta que se "
            "cargue.") in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert carpida_de(admin, est) == [(None, True, None, None, "USD")]


def test_carpida_sin_temporales_ni_referencia_no_pregunta(worker, canal, admin, enviar, est, modelo):
    """Como cualquier labor por ha: sin precio queda incompleta, con el aviso; no se pregunta nada."""
    texto = "carpimos a mano el lote 1, 20 ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="carpida", ha=20)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.endswith("No hay precio de referencia para Carpida manual: la labor queda con costo incompleto "
                            "hasta que se cargue.\n¿La cargo? Si algo está mal, decime qué cambia.")


def test_carpida_con_costo_dicho_no_pide_contratada(worker, canal, admin, pool, enviar, est, modelo):
    precio_carpida(pool, est)
    texto = "carpimos a mano el lote 1, 20 ha, 3 temporales, nos salió 10 dólares la hectárea"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="carpida", ha=20, temporales=True,
                                            costo={"importe": 10, "por": "ha", "moneda": "USD"})
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "Costo: US$ 10 por ha." in r.texto and "Temporales" not in r.texto
    assert "servicio US$ 200 (lo que dijiste)" in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert carpida_de(admin, est) == [(Decimal("200.00"), False, Decimal("10.0000"), None, "USD")]


def test_otra_con_temporales_pregunta_el_costo(worker, canal, enviar, est, modelo):
    texto = "otra labor en el lote 1, 5 ha, juntar palos, 2 temporales un día"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="otra", ha=5, descripcion="juntar palos",
                                            temporales=True)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == f"{SIN_CALCULO} {PREGUNTA_COSTO}"


def test_un_borrador_viejo_con_temporales_no_calcula_nada(worker, canal, admin, pool, enviar, est, modelo):
    """Un borrador de antes del 17/12 trae los números de los temporales: cuentan solo como mención."""
    precio_carpida(pool, est)
    modelo.extracciones[CARPIDA] = extraccion(lote="lote 1", tipo="carpida", ha=20,
                                              temporales={"personas": 3, "dias": 2, "pago_dia": 15000})
    r = conversar(worker, canal, enviar, est["tel_dueno"], CARPIDA)
    assert "Temporales: no calculo con eso" in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert carpida_de(admin, est)[0][0] == Decimal("160.00")


def test_otra_pide_que_se_hizo(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["hicimos otra labor en el lote 1, 5 ha"] = extraccion(lote="lote 1", tipo="otra", ha=5)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "hicimos otra labor en el lote 1, 5 ha")
    assert r.texto == "¿Qué se hizo? Contámelo en pocas palabras."
    r = conversar(worker, canal, enviar, est["tel_dueno"], "arreglo de alambrado")
    assert "Qué se hizo: arreglo de alambrado." in r.texto
    assert "La labor queda con costo incompleto: falta el costo de lo que se hizo." in r.texto


# HU-02: corregir sin repetir todo ------------------------------------------------------------------------------------

def test_hu02_corregir_la_dosis_de_un_insumo(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["eran 3 litros de glifosato"] = extraccion(
        insumos=[{"producto": "glifosato", "dosis_ha": 3, "cantidad": None, "unidad": "l"}])
    conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "Corregir")
    assert r.texto.startswith("Decime el dato correcto.")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "eran 3 litros de glifosato")
    assert r.texto.startswith("Labor: Pulverización con mosquito en Lote 1, 50 ha, el miércoles 2/12/2026.\nServicio propio.\n"
                              "- Glifosato 48%: 3 l/ha.")
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert stock(admin, est["glifo"]) == Decimal("-150")


def test_hu02_corregir_el_lote_vuelve_a_buscarlo(worker, canal, admin, enviar, est, modelo):
    admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Lote 2', 80)",
                  (est["est"], est["campo"]))
    modelo.extracciones["era el lote 2"] = extraccion(lote="lote 2")
    conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "era el lote 2")
    assert r.texto.startswith("Labor: Pulverización con mosquito en Lote 2, 50 ha")


# HU-21: varias cargas en un mensaje ----------------------------------------------------------------------------------

def test_hu21_lluvia_y_labor_en_un_mensaje_se_confirman_juntas(worker, canal, admin, enviar, est, modelo):
    texto = "llovieron 20 mm y después pulvericé el lote 1"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("lluvia", "llovieron 20 mm"),
                                                            FragmentoCarga("labor", PULVERIZACION)])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith("Entendí 2 cargas. Revisalas:\n\n1. Lluvia: 20 mm")
    assert "\n\n2. Labor: Pulverización con mosquito en Lote 1" in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí, cargar todas")
    assert canal.textos()[-2].startswith("Listo, cargué las 2:\n- Lluvia: 20 mm")      # el último es el aviso de compra (D6)
    assert len(labores(admin, est)) == 1


# RB-28, HU-13: un producto que no está en ningún lado se crea en la misma carga ------------------------------------

def producto_creado(admin, est, nombre):
    return admin.execute("select categoria, unidad, precio_promedio_usd, cultivo_id, kg_por_bolsa from producto "
                         "where establecimiento_id = %s and nombre = %s", (est["est"], nombre)).fetchone()


def test_hu13_producto_nuevo_con_categoria_y_unidad_deducidas(worker, canal, admin, enviar, est, modelo):
    """La confirmación muestra el producto como queda guardado; el Sí crea los dos en una sola transacción y el
    producto queda sin precio, pendiente para el dueño (RN-30)."""
    texto = "pulvericé el lote 1, 10 ha, 0,2 litros de zqengeo"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10, insumos=[
        {"producto": "zqengeo", "dosis_ha": 0.2, "unidad": "l", "categoria": "insecticida"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert ("- Zqengeo: 0,2 l/ha. Producto nuevo: insecticida, en litros, sin precio (queda pendiente "
            "para el dueño).") in r.texto
    assert "Zqengeo no tiene precio: la labor queda con costo incompleto hasta que el dueño lo cargue." in r.texto
    assert producto_creado(admin, est, "Zqengeo") is None                 # nada se crea antes del Sí
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert producto_creado(admin, est, "Zqengeo") == ("insecticida", "l", None, None, None)
    assert len(labores(admin, est)) == 1


def test_hu13_el_encargado_tambien_crea_el_producto_sin_precio(worker, canal, admin, enviar, est, modelo):
    texto = "fertilización en el lote 1, 10 ha, 100 kilos de zqfosfato"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="fertilizacion", ha=10, insumos=[
        {"producto": "zqfosfato", "dosis_ha": 100, "unidad": "kg", "categoria": "fertilizante"}])
    conversar(worker, canal, enviar, est["tel_encargado"], texto, "si")
    assert producto_creado(admin, est, "Zqfosfato") == ("fertilizante", "kg", None, None, None)


def test_rb28_categoria_y_unidad_que_no_se_deducen_se_preguntan_con_lista(worker, canal, admin, enviar, est, modelo):
    texto = "pulvericé el lote 1, 10 ha, 2 de zqcosa"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10, insumos=[
        {"producto": "zqcosa", "dosis_ha": 2}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == ("«Zqcosa» no está entre tus productos ni en el catálogo: lo agrego como nuevo. ¿Qué es?\n"
                       "1. Herbicida\n2. Insecticida\n3. Fungicida\n4. Coadyuvante\n5. Fertilizante\n6. Semilla\n"
                       "7. Otro")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "3")
    assert r.texto == "¿«Zqcosa» se mide en litros o en kilos?\n1. Litros\n2. Kilos"
    r = conversar(worker, canal, enviar, est["tel_dueno"], "kilos")
    assert "- Zqcosa: 2 kg/ha. Producto nuevo: fungicida, en kilos" in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert producto_creado(admin, est, "Zqcosa")[:2] == ("fungicida", "kg")


def test_rb28_parecidos_sin_uno_exacto_ofrecen_crearlo_nuevo(worker, canal, admin, pool, enviar, est, modelo):
    with como(pool, est) as conn:
        for concentracion in ("50", "90"):
            prod.crear_producto(conn, nombre="Zqbtrzina", categoria="herbicida", unidad="l", precio_usd="5",
                                concentracion_pct=concentracion)
    texto = "pulvericé el lote 1, 10 ha, 1 litro de zqbtrz"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10, insumos=[
        {"producto": "zqbtrz", "dosis_ha": 1, "unidad": "l", "categoria": "herbicida"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == ("«zqbtrz»: ¿cuál?\n1. Zqbtrzina 50% (US$ 5 por litro)\n2. Zqbtrzina 90% (US$ 5 por litro)\n"
                       "3. Ninguno, crearlo nuevo")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "3")
    assert "- Zqbtrz: 1 l/ha. Producto nuevo: herbicida, en litros" in r.texto


def test_rb26_con_varios_exactos_no_se_ofrece_crear(worker, canal, admin, pool, enviar, est):
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    assert "Ninguno" not in conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION).texto


def test_rb28_semilla_nueva_toma_el_cultivo_y_el_peso_tipico_del_catalogo(worker, canal, admin, enviar, est, modelo):
    algodon = cultivo(admin, "Algodón")
    s = uuid.uuid4().hex[:6]
    for kg in ("25", "25", "20"):
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, cultivo_id, kg_por_bolsa) "
                      "values (%s, %s, 'semilla', 'bolsa', %s, %s)",
                      (codigo_libre(admin, "semilla"), f"Algodon {s} {uuid.uuid4().hex[:4]}", algodon, kg))
    texto = "sembré algodón en el lote 1, 50 ha, 10 kilos por ha de zqfibra"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", cultivo="algodón", ha=50, insumos=[
        {"producto": "zqfibra", "dosis_ha": 10, "unidad": "kg", "categoria": "semilla"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert ("- Zqfibra: 10 kg/ha. Producto nuevo: semilla de Algodón, en bolsas de 25 kg, el "
            "peso típico de Algodón, sin precio (queda pendiente para el dueño).") in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "si")
    assert producto_creado(admin, est, "Zqfibra") == ("semilla", "bolsa", None, algodon, Decimal("25.00"))


def test_rb28_semilla_nueva_no_pregunta_los_kg_por_bolsa(worker, canal, admin, enviar, est, modelo):
    """Decisión del 6/12/2026: el peso por bolsa sale del catálogo y no se pregunta (gasta mensajes). Si el catálogo
    no tiene el del cultivo, se avisa; se puede corregir diciendo el peso."""
    texto = "sembré cebada en el lote 1, 50 ha, 100 kilos por ha de zqcervecera"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="siembra", cultivo="cebada", ha=50, insumos=[
        {"producto": "zqcervecera", "dosis_ha": 100, "unidad": "kg", "categoria": "semilla"}])
    modelo.extracciones["la bolsa trae 50 kg"] = extraccion(insumos=[{"producto": "zqcervecera",
                                                                       "kg_por_bolsa": 50}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto == ("El catálogo no tiene el peso típico de la bolsa de Cebada. Corregí el dato o cancelá la "
                       "carga.")
    assert "¿Cuántos kg" not in r.texto
    r = conversar(worker, canal, enviar, est["tel_dueno"], "la bolsa trae 50 kg")
    assert "100 kg/ha. Producto nuevo: semilla de Cebada, en bolsas de 50 kg, sin precio" in r.texto


def test_sin_ha_en_otro_lote_toma_las_ha_del_lote_elegido(worker, canal, admin, enviar, est, modelo):
    """Si no se dicen las ha y se corrige el lote, se toman las del lote nuevo."""
    admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Lote 2', 60)",
                  (est["est"], est["campo"]))
    modelo.extracciones["pasé el rolo en el lote 1"] = extraccion(lote="lote 1", tipo="rolo_picador")
    modelo.extracciones["era el lote 2"] = extraccion(lote="lote 2")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "pasé el rolo en el lote 1")
    assert r.texto.startswith("Labor: Rolo picador en Lote 1, 100 ha, el jueves 3/12/2026.")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "era el lote 2")
    assert r.texto.startswith("Labor: Rolo picador en Lote 2, 60 ha, el jueves 3/12/2026.")


def test_todo_el_lote_dicho_en_el_mensaje_toma_las_ha_limpias(worker, canal, admin, enviar, est, modelo):
    """Toma las ha limpias del lote elegido; si se corrige el lote, las del nuevo."""
    admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, 'Lote 2', 80)",
                  (est["est"], est["campo"]))
    modelo.extracciones["pasé el disco en todo el lote 1"] = extraccion(lote="lote 1", tipo="disco",
                                                                        todo_el_lote=True)
    modelo.extracciones["era el lote 2"] = extraccion(lote="lote 2")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "pasé el disco en todo el lote 1")
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 1, 100 ha,")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "era el lote 2")
    assert r.texto.startswith("Labor: Disco desencontrado en Lote 2, 80 ha,")


def test_rb19_el_catalogo_se_avisa_con_precio_solo_a_quien_ve_costos(worker, canal, admin, enviar, est, modelo):
    s = uuid.uuid4().hex[:6]
    nombre = f"Zqmetsulfuron{s}"
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                  "values (%s, %s, 'herbicida', 'kg', 80)", (codigo_libre(admin, "herbicida"), nombre))
    texto = f"pulvericé el lote 1, 10 ha, 0,01 kilos de {nombre.lower()}"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", ha=10, insumos=[
        {"producto": nombre.lower(), "dosis_ha": 0.01, "unidad": "kg"}])
    assert "Lo agrego del catálogo a US$ 80 por kilo." in conversar(worker, canal, enviar, est["tel_dueno"],
                                                                     texto).texto
    conversar(worker, canal, enviar, est["tel_dueno"], "Cancelar")
    r = conversar(worker, canal, enviar, est["tel_encargado"], texto)
    assert "Lo agrego del catálogo." in r.texto and "US$" not in r.texto


# De dónde sale el costo (logs del 15/12/2026: "¿de dónde sacás ese costo?") --------------------------------------

@pytest.mark.parametrize("texto, extraido, costo", [
    ("ayer pulvericé el lote 1, 50 ha, con 2 litros de glifosato, me cobraron 12 dólares la hectárea",
     extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer", ha=50, contratado=True,
                costo={"importe": 12, "por": "ha", "moneda": "USD"},
                insumos=[{"producto": "glifosato", "dosis_ha": 2, "cantidad": None, "unidad": "l"}]),
     "Costo: US$ 1.000 (US$ 20 por ha): servicio US$ 600 (lo que dijiste) + insumos US$ 400."),
    ("ayer pulvericé el lote 1, 50 ha, sin productos",
     extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer", ha=50),
     "Costo: US$ 500 (US$ 10 por ha): servicio US$ 500 (valor de referencia)."),
    ("ayer carpimos a mano el lote 1, 50 ha, 3 personas 2 días, nos salió 600 dólares",
     extraccion(lote="lote 1", tipo="carpida", fecha_dicha="ayer", ha=50, temporales=True,
                costo={"importe": 600, "por": "total", "moneda": "USD"}),
     "Costo: US$ 600 (US$ 12 por ha): servicio US$ 600 (lo que dijiste)."),
])
def test_la_confirmacion_dice_de_donde_sale_el_costo(worker, canal, enviar, est, modelo, texto, extraido, costo):
    modelo.extracciones[texto] = extraido
    assert costo in conversar(worker, canal, enviar, est["tel_dueno"], texto).texto


def test_el_encargado_sin_costos_tampoco_ve_de_donde_sale(worker, canal, enviar, est):
    texto = conversar(worker, canal, enviar, est["tel_encargado"], PULVERIZACION).texto
    assert "servicio" not in texto and "valor de referencia" not in texto


# «glifo» son los glifosatos (logs del 15/12/2026: también ofrecía Glufosinato) -----------------------------------

@pytest.fixture
def glifos(admin):
    ids = [admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, concentracion_pct, "
                         "precio_referencia_usd, alias) values (%s, %s, 'herbicida', 'l', %s, 6, %s) returning id",
                         (codigo_libre(admin, "herbicida"), nombre, pct, alias)).fetchone()[0]
           for nombre, pct, alias in (("Glifosato", 69, ["glifo 69"]), ("Glufosinato", None, ["Liberty", "glufo"]))]
    yield
    admin.execute("update producto set catalogo_id = null where catalogo_id = any(%s)", (ids,))
    admin.execute("delete from catalogo_producto where id = any(%s)", (ids,))


def test_glifo_ofrece_solo_los_glifosatos(worker, canal, enviar, est, modelo, glifos):
    texto = "hoy aplicamos glifo, 1,5 litros por hectárea en el lote 1, 50 ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="hoy", ha=50, insumos=[
        {"producto": "glifo", "dosis_ha": 1.5, "unidad": "l"}])
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", texto)])
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto).texto
    assert r.startswith("«glifo»: ¿cuál?\n1. Glifosato ") and "Glifosato 69%" in r and "Glifosato 48%" in r
    assert "Glufosinato" not in r


def test_un_nombre_mal_dicho_sigue_ofreciendo_los_parecidos(worker, canal, enviar, est, modelo, glifos):
    """Si lo dicho no es el comienzo de ningún nombre ni alias, no se filtra: se ofrecen los parecidos."""
    texto = "hoy aplicamos glufosinatto, 2 litros por hectárea en el lote 1, 50 ha"
    modelo.extracciones[texto] = extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="hoy", ha=50, insumos=[
        {"producto": "glufosinatto", "dosis_ha": 2, "unidad": "l"}])
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", texto)])
    assert "Glufosinato" in conversar(worker, canal, enviar, est["tel_dueno"], texto).texto


# Resiembra, labores nuevas y stock negativo (pedidos del 20/12/2026) -----------------------------------------------

RESIEMBRA = "ayer resembramos soja en el lote 1"


def resiembras(admin, est):
    return admin.execute("select t.codigo, l.resiembra, l.ha from labor l join tipo_labor t on t.id = l.tipo_labor_id "
                         "where l.establecimiento_id = %s and l.anulada_en is null", (est["est"],)).fetchall()


def test_resiembra_se_nombra_asi_y_pregunta_las_ha(worker, canal, admin, enviar, est, modelo):
    """Suele ser de una parte del lote: sin ha dichas no se asume todo."""
    texto = siembra(modelo, None, RESIEMBRA, tipo="resiembra", ha=None)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert "¿Cuántas ha se resembraron?" in r.texto
    r = conversar(worker, canal, enviar, est["tel_dueno"], "30")
    assert r.texto.startswith("Labor: Resiembra de Soja en Lote 1, 30 ha, el miércoles 2/12/2026.")
    assert "US$ 1.350" in r.texto                                                  # al precio de la siembra: 45 por ha
    r = conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert r.texto.startswith("Listo, cargué la labor: Resiembra de Soja en Lote 1, 30 ha")
    assert resiembras(admin, est) == [("siembra", True, Decimal("30.00"))]


def test_resiembra_de_todo_el_lote(worker, canal, admin, enviar, est, modelo):
    texto = siembra(modelo, None, RESIEMBRA, tipo="resiembra", ha=None)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto, "todo")
    assert r.texto.startswith("Labor: Resiembra de Soja en Lote 1, 100 ha")


def test_una_siembra_se_corrige_a_resiembra(worker, canal, admin, enviar, est, modelo):
    modelo.extracciones["fue una resiembra"] = extraccion(tipo="resiembra")
    r = conversar(worker, canal, enviar, est["tel_dueno"], siembra(modelo, None), "fue una resiembra")
    assert r.texto.startswith("Labor: Resiembra de Soja en Lote 1, 100 ha")
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert resiembras(admin, est) == [("siembra", True, Decimal("100.00"))]


@pytest.mark.parametrize("dicho, nombre, codigo", [
    ({"tipo": "pulverizacion", "equipo": "selectiva"}, "Pulverización selectiva", "pulverizacion_selectiva"),
    ({"tipo": "rolo_desterronador"}, "Rolo desterronador", "rolo_desterronador"),
    ({"tipo": "disco"}, "Disco desencontrado", "disco")])
def test_labores_nuevas(worker, canal, admin, enviar, est, modelo, dicho, nombre, codigo):
    texto = f"hicimos {nombre} en el lote 1"
    modelo.extracciones[texto] = extraccion(lote="lote 1", fecha_dicha="ayer", ha=50, **dicho)
    r = conversar(worker, canal, enviar, est["tel_dueno"], texto)
    assert r.texto.startswith(f"Labor: {nombre} en Lote 1, 50 ha")
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert resiembras(admin, est) == [(codigo, False, Decimal("50.00"))]


def test_el_stock_negativo_no_se_avisa_por_whatsapp(worker, canal, admin, enviar, est):
    """RN-32: se permite y queda marcado en el panel; el bot no lo nombra, ni al preguntar ni al cargar."""
    for mensaje in (PULVERIZACION, "Sí"):
        assert "stock" not in conversar(worker, canal, enviar, est["tel_dueno"], mensaje).texto
    assert stock(admin, est["glifo"]) == Decimal("-100")
