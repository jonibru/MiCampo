"""Editar por WhatsApp una labor ya cargada, aunque sea vieja o se haya cargado en el panel, y aclarar que el costo se puede
cambiar si fue un servicio (pedido del 28/12/2026; RB-05, RB-09, RB-18, RN-09, RN-10)."""
from datetime import date
from decimal import Decimal

import pytest
from bot.test_juntas_y_modificar_bot import PULVERIZACION, conversar, extraccion
from bot.test_juntas_y_modificar_bot import _frases, est  # noqa: F401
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
        "- Hecha con: Máquina propia → Servicio contratado\n"
        "- Costo del servicio por ha: US$ 15 → US$ 22\n"
        "- Costo total: US$ 1.200 → US$ 1.760\nLo demás queda igual.\n" + textos.CORRIJO).replace("Lote 1 (Campo)", r.texto.split(" en ", 1)[1].split(", 80 ha")[0])
    assert vigentes(admin, est) == [("rolo_picador", False, Decimal("1200.00"), None, "panel")]     # todavía nada
    r = conversar(worker, canal, enviar, est["tel"], "Sí")
    assert r.texto.startswith("Listo, corregí la labor: Rolo picador en ")
    assert vigentes(admin, est) == [("rolo_picador", True, Decimal("1760.00"), rolo, "bot")]


def test_solo_el_costo_de_una_con_maquina_propia(worker, canal, admin, enviar, est, modelo, rolo):  # noqa: F811
    texto = "corregí el rolo picador del lote 1, el costo era 25 la hectárea"
    pedir(modelo, texto, extraccion(costo={"importe": 25, "por": "ha", "moneda": "USD"}))
    r = conversar(worker, canal, enviar, est["tel"], texto)
    assert "US$ 15 → US$ 25" in r.texto and "Hecha con" not in r.texto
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
    assert "Contratada: US$ 22 por ha." in r.texto and textos.SI_FUE_SERVICIO not in r.texto
