"""Editar por WhatsApp una labor ya cargada, aunque sea vieja o se haya cargado en el panel, y aclarar que el costo se puede
cambiar si fue un servicio (pedido del 28/12/2026; RB-05, RB-09, RB-18, RN-09, RN-10)."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from bot.test_juntas_y_modificar_bot import PULVERIZACION, conversar, extraccion
from bot.test_juntas_y_modificar_bot import _frases, est  # noqa: F401
from db.helpers import labor_vieja_con_temporales
from micampo.bot import textos
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import labores as op
from micampo.operaciones import valores as val

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

ROLO = "El rolo picador del 5 de noviembre en el lote 1 fue con servicio, a 22 dólares la hectárea"
SERVICIO = extraccion(contratado=True, costo={"importe": 22, "por": "ha", "moneda": "USD"})


def cargar(pool, est, tipo="rolo_picador", dia=date(2026, 11, 5), quien="dueno", insumos=(), **kw):  # noqa: F811
    with transaccion(pool, est[quien], est["est"], "panel") as conn:
        return op.guardar_labor(conn, op.DatosLabor(est["lote"], tipo, dia, Decimal(80), insumos=list(insumos), **kw)).labor.id


@pytest.fixture
def rolo(pool, est):  # noqa: F811
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("servicio_labor", "15", "rolo_picador")])
    return cargar(pool, est)


def pedir(modelo, texto, que, cargas=(1,), accion="corregir"):
    modelo.clasificaciones[texto] = Clasificacion("modificar")
    modelo.elecciones[texto] = {"accion": accion, "cargas": list(cargas)}
    modelo.extracciones[texto] = que


def vigentes(admin, est):  # noqa: F811
    return admin.execute("select t.codigo, l.contratado, l.costo_total_usd, l.corrige_id, l.origen from labor l "
                         "join tipo_labor t on t.id = l.tipo_labor_id where l.establecimiento_id = %s and l.anulada_en is null "
                         "order by l.creado_en", (est["est"],)).fetchall()


def test_corrige_una_vieja_cargada_en_el_panel(worker, canal, admin, enviar, est, modelo, rolo):  # noqa: F811
    pedir(modelo, ROLO, SERVICIO)
    r = conversar(worker, canal, enviar, est["tel"], ROLO)
    assert r.texto == (
        "✏️ Corrijo la labor: Rolo picador en Lote 1 (Campo), 80 ha, el jueves 5/11/2026.\nCambia:\n"
        "- Cómo se hizo: Servicio propio → Servicio contratado\n"
        "- Costo del servicio por ha: US$ 15 → US$ 22\n"
        "- Costo total: US$ 1.200 → US$ 1.760\nLo demás queda igual.\n" + textos.CORRIJO).replace("Lote 1 (Campo)", r.texto.split(" en ", 1)[1].split(", 80 ha")[0])
    assert vigentes(admin, est) == [("rolo_picador", False, Decimal("1200.00"), None, "panel")]     # todavía nada
    r = conversar(worker, canal, enviar, est["tel"], "Sí")
    assert r.texto.startswith("Listo, corregí la labor: Rolo picador en ")
    assert vigentes(admin, est) == [("rolo_picador", True, Decimal("1760.00"), rolo, "bot")]


def test_solo_el_costo_de_una_con_servicio_propio(worker, canal, admin, enviar, est, modelo, rolo):  # noqa: F811
    texto = "corregí el rolo picador del lote 1, el costo era 25 la hectárea"
    pedir(modelo, texto, extraccion(costo={"importe": 25, "por": "ha", "moneda": "USD"}))
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "US$ 15 → US$ 25" in r.texto and "Cómo se hizo" not in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert vigentes(admin, est)[0][1:3] == (False, Decimal("2000.00"))


def test_si_hay_dos_pregunta_solo_entre_las_que_nombro(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    glifo = op.Insumo(est["glifo"], None, "l", Decimal(2))
    for dia in (1, 19):
        cargar(pool, est, "pulverizacion_mosquito", date(2026, 11, dia), insumos=[glifo])
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí")
    texto = "Me equivoqué en la fumigada del lote 1, fueron 3 litros de glifosato"
    pedir(modelo, texto, extraccion(insumos=[{"producto": "glifosato", "dosis_ha": 3, "unidad": "l"}]), cargas=())
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto.startswith("¿Cuál de estas labores querés corregir?\n1. ") and "Lluvia" not in r.texto
    assert "19/11/2026\n2. " in r.texto and "1/11/2026" in r.texto
    r = conversar(worker, canal, enviar, est["tel"], "2")
    assert "- Glifosato 48%: 2 l/ha → 3 l/ha\n" in r.texto and "1/11/2026" in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert admin.execute("select sum(cantidad) from movimiento_stock where producto_id = %s and anulada_en is null",
                         (est["glifo"],)).fetchone()[0] == -(160 + 240)


def test_el_encargado_solo_encuentra_las_suyas_y_no_ve_costos(worker, canal, admin, enviar, est, modelo, rolo, pool):  # noqa: F811
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (est["encargado"],)).fetchone()[0]
    pedir(modelo, ROLO, SERVICIO)
    assert conversar(worker, canal, enviar, tel, ROLO).texto == textos.NADA_PARA_MODIFICAR.format(dias=7)
    suya = cargar(pool, est, quien="encargado", contratado=True, precio_ha_declarado=Decimal(12))
    texto = "el rolo picador del lote 1 fueron 40 ha"
    pedir(modelo, texto, extraccion(ha=40))
    r = conversar(worker, canal, enviar, tel, texto)
    assert "- Hectáreas: 80 ha → 40 ha\n" in r.texto and "US$" not in r.texto
    conversar(worker, canal, enviar, tel, "Sí")
    assert vigentes(admin, est)[-1][1:4] == (True, Decimal("480.00"), suya)          # el costo que había dicho sigue


def test_la_siembra_del_panel_no_pierde_sus_notas(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    cargar(pool, est, "siembra", cultivo_id=soja, notas="Curada con inoculante")
    texto = "editá la siembra del lote 1, fueron 60 hectáreas"
    pedir(modelo, texto, extraccion(ha=60))
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "80 ha → 60 ha" in r.texto and "Notas" not in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert admin.execute("select ha, notas, c.estado from labor l join ciclo c on c.id = l.ciclo_id where anulada_en is null "
                         "and l.establecimiento_id = %s", (est["est"],)).fetchall() == [(60, "Curada con inoculante", "abierto")]


@pytest.mark.parametrize("texto, cuantas", [
    ("cambiá la labor del lote 1", 1), ("el rolo picador era de otro día", 1), ("el disco del lote 1", 0), ("cambiá las 1", 0),
    ("me equivoqué en algo", 0), ("el rolo desterronador del lote 1", 0)])
def test_que_labores_nombra(pool, est, rolo, texto, cuantas):  # noqa: F811
    from micampo.bot.cargas.labor import Labor
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        assert len(Labor().nombradas(conn, texto, date(2026, 12, 3))) == cuantas


def test_al_cargar_aclara_que_pudo_ser_un_servicio(worker, canal, admin, enviar, est, modelo):  # noqa: F811
    r = conversar(worker, canal, enviar, est["tel"], PULVERIZACION)
    assert r.texto.endswith(textos.SI_FUE_SERVICIO + "\n" + textos.LA_CARGO)
    texto = "fue servicio, 22 dólares la hectárea"
    modelo.interpretaciones[texto] = {"accion": "corregir"}
    modelo.extracciones[texto] = SERVICIO
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "Servicio contratado: US$ 22 por ha." in r.texto and textos.SI_FUE_SERVICIO not in r.texto


# El precio al corregir (dueño, 28/12/2026) ----------------------------------------------------------------------------

def referencia(pool, est, tipo, valor):  # noqa: F811
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("servicio_labor", valor, tipo)])


def test_corregir_la_fecha_de_una_recien_cargada_no_cambia_el_precio(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    """Es el camino de las cargas de la semana (PR 179)."""
    conversar(worker, canal, enviar, est["tel"], PULVERIZACION, "Sí")                     # US$ 10 por ha
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", "30", "pulverizacion_mosquito")])
    texto = "me equivoqué, la fumigada fue el 1/12"
    pedir(modelo, texto, extraccion(fecha_dicha="1/12"))
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "- Fecha: 03/12/2026 → 01/12/2026\nLo demás queda igual." in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert vigentes(admin, est)[0][2] == Decimal("1800.00")                               # 100 ha x (10 + 2 l x 4)


def test_otro_tipo_va_con_la_referencia_actual_y_si_vuelve_sigue_el_suyo(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    referencia(pool, est, "disco", "9")
    cargar(pool, est, contratado=True, precio_ha_declarado=Decimal(22))
    texto, vuelve = "el rolo picador del lote 1 en realidad fue disco", "no, era rolo picador, pero 40 ha"
    pedir(modelo, texto, extraccion(tipo="disco"))
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "US$ 22 → US$ 9" in r.texto
    modelo.interpretaciones[vuelve] = {"accion": "corregir"}
    modelo.extracciones[vuelve] = extraccion(tipo="rolo_picador", ha=40)
    r = conversar(worker, canal, enviar, est["tel"], vuelve)
    assert "- Hectáreas: 80 ha → 40 ha\n" in r.texto and "por ha:" not in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert vigentes(admin, est)[0][:3] == ("rolo_picador", True, Decimal("880.00"))


# Qué se ofrece y qué se guarda ----------------------------------------------------------------------------------------

def test_la_lluvia_de_un_lote_no_ofrece_solo_labores(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí")
    cargar(pool, est, "disco")
    texto = "me equivoqué en la lluvia del lote 1, eran 30"
    pedir(modelo, texto, extraccion(), cargas=())
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "Lluvia: 12 mm" in r.texto and "Disco" not in r.texto
    # Si solo nombra el lote, puede ser cualquiera: van la reciente y la labor vieja.
    texto = "me equivoqué en lo del lote 1, eran 30"
    pedir(modelo, texto, extraccion(), cargas=())
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert r.texto.startswith("¿Cuál de estas cargas querés corregir?\n1. Lluvia") and "2. Labor: Disco" in r.texto


@pytest.mark.parametrize("texto, dias", [
    ("la pulverización del 1 de noviembre", [1]), ("la pulverización del 1/11 en el lote 1", [1]),
    ("la pulverización del primero de noviembre", [1]), ("la pulverización del 2/11/2026 eran 40 ha", [2]),
    ("la pulverización del 2 del 11", [2]), ("la pulverización del 3/8", None),
    ("la pulverización del lote 1 fue el 1/11", None), ("la pulverización del 1/11 no fue el 1/11, fue el 2/11", [1])])
def test_la_fecha_dicha_filtra_antes_de_cortar(pool, est, texto, dias):  # noqa: F811
    from micampo.bot.cargas.labor import MAX_NOMBRADAS, Labor
    for n in range(15):
        cargar(pool, est, "pulverizacion_mosquito", date(2026, 11, 1) + timedelta(days=n))
    with transaccion(pool, est["dueno"], est["est"], "bot") as conn:
        halladas = [l.fecha.day for l in Labor().nombradas(conn, texto, date(2026, 12, 3))]
    assert halladas == (dias or list(range(15, 15 - MAX_NOMBRADAS, -1)))


def test_al_encargado_no_se_le_dice_el_costo_de_los_temporales(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (est["encargado"],)).fetchone()[0]
    ciclo = admin.execute("select ciclo_id from labor where id = %s", (cargar(pool, est, "disco"),)).fetchone()[0]
    vieja = labor_vieja_con_temporales(admin, est, ciclo)
    admin.execute("update labor set creado_por = %s where id = %s", (est["encargado"], vieja))
    texto = "me equivoqué en la carpida del lote 1"
    pedir(modelo, texto, extraccion())
    r = conversar(worker, canal, enviar, tel, texto)
    assert "Carpida" in r.texto and r.texto.endswith(textos.NO_CAMBIA_NADA)
    assert "180" not in r.texto and "US$" not in r.texto and "Costo" not in r.texto


@pytest.mark.parametrize("que", [extraccion(), extraccion(ha=80)])
def test_una_correccion_sin_cambios_no_guarda_nada(worker, canal, admin, enviar, est, modelo, rolo, que):  # noqa: F811
    pedir(modelo, "corregí el rolo picador del lote 1", que)
    r = conversar(worker, canal, enviar, est["tel"], "corregí el rolo picador del lote 1")
    assert r.texto.endswith(textos.NO_CAMBIA_NADA) and r.opciones == ["Cancelar"]
    assert conversar(worker, canal, enviar, est["tel"], "Sí").texto == textos.NADA_CAMBIADO
    assert vigentes(admin, est) == [("rolo_picador", False, Decimal("1200.00"), None, "panel")]
    assert admin.execute("select count(*) from labor where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


def test_una_lluvia_sin_cambios_tampoco(worker, canal, admin, enviar, est, modelo):  # noqa: F811
    conversar(worker, canal, enviar, est["tel"], "llovieron 12 mm", "Sí")
    pedir(modelo, "corregí la lluvia de hoy", {})
    r = conversar(worker, canal, enviar, est["tel"], "corregí la lluvia de hoy")
    assert r.texto.endswith(textos.NO_CAMBIA_NADA)
    assert conversar(worker, canal, enviar, est["tel"], "Sí").texto == textos.NADA_CAMBIADO
    assert admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


# La revisión cruzada del 28/12/2026 -----------------------------------------------------------------------------------

def test_no_vuelve_un_costo_que_se_habia_descartado(worker, canal, admin, enviar, est, modelo):  # noqa: F811
    """Dijo US$ 9, contestó que fue propia (va la referencia, US$ 10) y la confirmó: decir después que fue contratada no
    trae los US$ 9."""
    modelo.extracciones[PULVERIZACION] = {**modelo.extracciones[PULVERIZACION], "costo": {"importe": 9, "por": "ha", "moneda": "USD"}}
    modelo.interpretaciones["fue propia"] = {"accion": "corregir"}
    modelo.extracciones["fue propia"] = extraccion(contratado=False)
    r = conversar(worker, canal, enviar, est["tel"], PULVERIZACION, "fue propia")
    assert "servicio US$ 1.000 (valor de referencia)" in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    antes = vigentes(admin, est)[0][2]
    texto = "me equivoqué, la fumigada fue contratada"
    pedir(modelo, texto, extraccion(contratado=True))
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "Servicio propio → Servicio contratado\nLo demás queda igual." in r.texto
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert vigentes(admin, est)[0][1:3] == (True, antes) and antes == Decimal("1800.00")


def test_despues_de_editar_el_calculado_sigue_sin_verse(worker, canal, admin, enviar, est, modelo, pool):  # noqa: F811
    """Al editar las ha se guarda como dicho: el encargado tampoco lo ve en las correcciones siguientes (RB-18)."""
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (est["encargado"],)).fetchone()[0]
    ciclo = admin.execute("select ciclo_id from labor where id = %s", (cargar(pool, est, "disco"),)).fetchone()[0]
    vieja = labor_vieja_con_temporales(admin, est, ciclo)
    admin.execute("update labor set creado_por = %s where id = %s", (est["encargado"], vieja))
    with transaccion(pool, est["encargado"], est["est"], "panel") as conn:
        op.editar_labor(conn, vieja, op.DatosLabor(est["lote"], "carpida", date(2026, 12, 1), Decimal(18)), mantener_costo=True)
    pedir(modelo, "me equivoqué en la carpida del lote 1", extraccion())
    pedir(modelo, "corregí la carpida del lote 1, fueron 15 ha", extraccion(ha=15))
    r = conversar(worker, canal, enviar, tel, "me equivoqué en la carpida del lote 1")
    assert "Carpida" in r.texto and r.texto.endswith(textos.NO_CAMBIA_NADA)
    conversar(worker, canal, enviar, tel, "Cancelar", "corregí la carpida del lote 1, fueron 15 ha", "Sí")
    assert [f[2] for f in vigentes(admin, est) if f[0] == "carpida"] == [Decimal("180.00")]
    dicho = "\n".join(canal.textos())
    assert "180" not in dicho and "US$" not in dicho and "Costo" not in dicho
