"""Órdenes de trabajo para el plaguero: armarlas, el texto para reenviar, marcarlas como hechas (que carga la labor por la
operación de siempre) y el tanque y el caldo de cada equipo (mejoras de diciembre, punto B; RN-09, RN-32, RNF-01, RB-18)."""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import labores as lab
from micampo.operaciones import ordenes as op
from micampo.operaciones import productos as p

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

HOY = date(2026, 12, 23)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


@pytest.fixture
def est(admin, pool):
    e = crear_establecimiento(admin, "Órdenes op")
    admin.execute("update lote set nombre = 'Las 80', ha_limpias = 80 where id = %s", (e["lote"],))
    admin.execute("update campo set nombre = 'Belgrano' where id = %s", (e["campo"],))
    with como(pool, e) as conn:
        for clave, nombre, categoria, unidad in (("glifosato", "Glifosato 66%", "herbicida", "l"),
                                                 ("sulfentrazone", "Sulfentrazone", "herbicida", "l"),
                                                 ("aceite", "Aceite metilado", "coadyuvante", "l"),
                                                 ("sal", "Sulfato", "coadyuvante", "kg")):
            e[clave] = p.crear_producto(conn, nombre=nombre, categoria=categoria, unidad=unidad, precio_usd="4")
    return e


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def datos(e, productos=(("glifosato", "2,5"), ("sulfentrazone", "1"), ("aceite", "1")), **kw):
    base = dict(hoy=HOY, lote_id=e["lote"], ha="80", equipo="mosquito", tanque="3000", caldo="100")
    return op.preparar_orden(**{**base, **kw}, insumos=[
        op.preparar_insumo(n, e[clave], None, dosis) for n, (clave, dosis) in enumerate(productos)])


def guardar(pool, e, quien="dueno", **kw):
    with como(pool, e, quien) as conn:
        return op.obtener_orden(conn, op.cargar_orden(conn, datos(e, **kw)))


def ver(pool, e, orden_id, quien="dueno"):
    with como(pool, e, quien) as conn:
        return op.obtener_orden(conn, orden_id)


def hacer(pool, e, orden_id, quien="dueno", **kw):
    with como(pool, e, quien) as conn:
        return op.hacer_orden(conn, orden_id, HOY, **kw)


# Armarla ----------------------------------------------------------------------------------------------------------

def test_el_ejemplo_del_diseno(pool, est):
    o = guardar(pool, est)
    assert (o.numero, o.nombre, o.lote, o.campo, o.ha, o.equipo, o.tanque_l, o.caldo_l_ha, o.fecha, o.estado) == (
        1, "Orden 001", "Las 80", "Belgrano", 80, "mosquito", 3000, 100, HOY, "pendiente")
    t = o.tachadas
    assert (t.llenas, t.ha_llena, t.ha_ultima) == (2, 30, 20)
    assert [(i.producto, i.unidad, i.dosis_ha) for i in o.insumos] == [
        ("Glifosato 66%", "l", D("2.5")), ("Sulfentrazone", "l", 1), ("Aceite metilado", "l", 1)]
    assert [(f.llena, f.ultima) for f in t.productos] == [(75, 50), (30, 20), (30, 20)]
    assert (t.agua.llena, t.agua.ultima) == (2865, 1910)


def test_el_texto_para_whatsapp_es_el_de_la_pantalla(pool, est):
    assert op.texto_whatsapp(guardar(pool, est)) == """\
*Orden de pulverización*
Belgrano, Las 80: 80 ha
2 tachadas de 30 ha y 1 de 20 ha. Caldo: 100 l/ha

*Tachada llena*
Glifosato 66%: 75 l
Sulfentrazone: 30 l
Aceite metilado: 30 l
Agua: 2.865 l

*Última tachada*
Glifosato 66%: 50 l
Sulfentrazone: 20 l
Aceite metilado: 20 l
Agua: 1.910 l"""


@pytest.mark.parametrize("ha, resumen, titulo", [("60", "2 tachadas de 30 ha", "*En cada tachada*"),
                                                 ("20", "1 tachada de 20 ha", "*En la tachada*"),
                                                 ("30", "1 tachada de 30 ha", "*En la tachada*")])
def test_con_una_sola_clase_de_tachada_el_texto_no_habla_de_llena_ni_de_ultima(pool, est, ha, resumen, titulo):
    texto = op.texto_whatsapp(guardar(pool, est, ha=ha))
    assert resumen in texto and titulo in texto
    assert "llena" not in texto and "ltima" not in texto


def test_sin_ha_van_las_limpias_y_mas_que_las_limpias_no_se_puede(pool, est):
    assert guardar(pool, est, ha=None).ha == 80
    with pytest.raises(ErrorValidacion, match="El lote tiene 80 ha limpias") as e:
        guardar(pool, est, ha="81")
    assert (e.value.campo, e.value.codigo) == ("ha", "ha_de_mas")


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"lote_id": None}, "lote_id", "Falta el lote."),
    ({"ha": "0"}, "ha", "Las ha tienen que ser más que cero."),
    ({"ha": "0.001"}, "ha", "Las ha tienen que ser más que cero."),
    ({"equipo": None}, "equipo", "Elegí con qué se aplica."),
    ({"equipo": "avion"}, "equipo", "Elegí con qué se aplica."),
    ({"tanque": None}, "tanque", "Falta el tanque."),
    ({"tanque": "0"}, "tanque", "El tanque tiene que ser más que cero."),
    ({"tanque": "mil"}, "tanque", "El tanque tiene que ser un número."),
    ({"caldo": ""}, "caldo", "Falta el caldo."),
    ({"caldo": "0,001"}, "caldo", "El caldo tiene que ser más que cero."),
    ({"productos": ()}, "insumos", "Agregá al menos un producto."),
    ({"productos": (("glifosato", None),)}, "insumos.0.dosis_ha", "Falta la dosis por ha."),
    ({"productos": (("glifosato", "0"),)}, "insumos.0.dosis_ha", "La dosis por ha tiene que ser más que cero."),
    ({"productos": (("glifosato", "2"), ("glifosato", "1"))}, "insumos.1.producto_id", "Ese producto ya está en la orden."),
    ({"productos": (("glifosato", "120"),)}, "caldo",
     "Los productos suman 120 litros por ha y el caldo es de 100. Revisá las dosis o el caldo."),
])
def test_lo_que_no_vale(pool, est, cambio, campo, mensaje):
    with pytest.raises(ErrorValidacion) as e:
        guardar(pool, est, **cambio)
    assert (e.value.campo, str(e.value)) == (campo, mensaje)
    with como(pool, est) as conn:
        assert op.listar_ordenes(conn) == []


def test_no_entran_mas_de_doce_productos(pool, est):
    """La orden tiene que entrar en una hoja."""
    with como(pool, est) as conn:
        for n in range(13):
            est[f"p{n}"] = p.crear_producto(conn, nombre=f"Producto {n}", categoria="herbicida", unidad="l")
    guardar(pool, est, productos=[(f"p{n}", "1") for n in range(12)])
    with pytest.raises(ErrorValidacion, match="Una orden lleva hasta 12 productos"):
        guardar(pool, est, productos=[(f"p{n}", "1") for n in range(13)])


def test_un_producto_del_catalogo_se_copia_al_establecimiento(pool, admin, est):
    cat = admin.execute(
        "insert into catalogo_producto (codigo, nombre, categoria, unidad) values (%s, 'Atrazina de prueba', 'herbicida', "
        "'l') returning id", (codigo_libre(admin, "herbicida"),)).fetchone()[0]
    with como(pool, est) as conn:
        o = op.obtener_orden(conn, op.cargar_orden(conn, op.preparar_orden(
            hoy=HOY, lote_id=est["lote"], ha="80", equipo="mosquito", tanque="3000", caldo="100",
            insumos=[op.preparar_insumo(0, None, cat, "1")])))
        assert conn.execute("select catalogo_id from producto where id = %s", (o.insumos[0].producto_id,)).fetchone()[0] == cat


def test_una_semilla_no_va_en_la_orden(pool, admin, est):
    maiz = admin.execute("select id from cultivo where nombre = 'Maíz'").fetchone()[0]
    with como(pool, est) as conn:
        est["semilla"] = p.crear_producto(conn, nombre="DK", categoria="semilla", unidad="bolsa", cultivo_id=maiz,
                                          kg_por_bolsa="20")
    with pytest.raises(ErrorValidacion, match="En una orden van productos en litros o en kilos") as e:
        guardar(pool, est, productos=(("glifosato", "1"), ("semilla", "1")))
    assert e.value.campo == "insumos.1.producto_id"


def test_el_lote_de_otro_no_existe(pool, admin, est):
    otro = crear_establecimiento(admin, "Órdenes op vecino")
    with pytest.raises(NoExiste, match="El lote no existe"):
        guardar(pool, {**est, "lote": otro["lote"]})
    o = guardar(pool, est)
    with pytest.raises(NoExiste, match="La orden no existe o ya está anulada"):
        ver(pool, otro, o.id)


# Tanque y caldo de cada equipo --------------------------------------------------------------------------------------

def equipos(pool, e, quien="dueno"):
    with como(pool, e, quien) as conn:
        return {k: (v.tanque_l, v.caldo_l_ha) for k, v in op.equipos(conn).items()}


def test_lo_primero_que_pone_el_dueno_en_una_orden_queda_guardado(pool, est):
    assert equipos(pool, est) == {}
    guardar(pool, est, tanque="3000", caldo="100")
    guardar(pool, est, tanque="2000", caldo="80")               # solo para esa orden
    assert equipos(pool, est, "encargado") == {"mosquito": (3000, 100)}
    guardar(pool, est, equipo="dron", tanque="40", caldo="10")
    assert equipos(pool, est) == {"mosquito": (3000, 100), "dron": (40, 10)}


def test_lo_que_pone_el_encargado_vale_solo_para_su_orden(pool, est):
    assert guardar(pool, est, "encargado").tanque_l == 3000
    assert equipos(pool, est) == {}


def test_con_las_tachadas_dichas_usa_lo_cargado_si_entra(pool, est):
    con = lambda *t, **kw: guardar(pool, est, **{"tanque": None, "caldo": None, "tachadas": list(t), **kw})
    o = con((2, "40"))
    assert (o.tanque_l, o.caldo_l_ha, o.tachadas_ha, o.tachadas.agua) == (None, None, [40, 40], None)
    assert equipos(pool, est) == {}                             # nada que recordar
    with como(pool, est) as conn:
        op.guardar_equipo(conn, "mosquito", "3000", "100")
    o = con((4, "20"))
    assert (o.tanque_l, o.caldo_l_ha, o.tachadas.caldo_ha) == (3000, 100, 100)
    o = con((2, "40"))                                          # 100 l/ha no entran: el tanque lleno
    assert (o.tanque_l, o.caldo_l_ha, o.tachadas.caldo_ha, o.tachadas.agua.llena) == (3000, None, 75, 2820)
    assert con((2, "40"), tanque="4000").tachadas.caldo_ha == 100
    with como(pool, est) as conn:
        op.guardar_equipo(conn, "mosquito", "1000", "50")
    assert ver(pool, est, o.id).tachadas.caldo_ha == 75         # la orden ya hecha no cambia


def test_el_dueno_cambia_el_tanque_y_las_ordenes_viejas_no_cambian(pool, est):
    o = guardar(pool, est)
    with como(pool, est) as conn:
        op.guardar_equipo(conn, "mosquito", "2500", "80")
    assert equipos(pool, est) == {"mosquito": (2500, 80)}
    assert ver(pool, est, o.id).tanque_l == 3000


def test_el_encargado_no_cambia_el_tanque(pool, est):
    with pytest.raises(SinPermiso, match="Solo el dueño puede cambiar el tanque y el caldo"):
        with como(pool, est, "encargado") as conn:
            op.guardar_equipo(conn, "mosquito", "2500", "80")


# Hecha --------------------------------------------------------------------------------------------------------------

def test_marcarla_como_hecha_carga_la_labor_de_siempre(pool, admin, est):
    o = guardar(pool, est)
    r = hacer(pool, est, o.id)
    assert (r.labor.tipo_labor, r.labor.fecha, r.labor.ha, r.labor.lote_id, r.labor.contratado) == (
        "pulverizacion_mosquito", HOY, 80, est["lote"], False)
    assert [(i.producto, i.cantidad_producto, i.stock_despues) for i in r.labor.insumos] == [
        ("Glifosato 66%", 200, -200), ("Sulfentrazone", 80, -80), ("Aceite metilado", 80, -80)]
    assert "Ojo: el stock de Aceite metilado queda en -80 l." in r.avisos
    o = ver(pool, est, o.id)
    assert (o.estado, o.labor_id, o.labor_fecha) == ("hecha", r.labor.id, HOY)


def test_se_corrigen_la_fecha_las_ha_y_las_dosis(pool, est):
    o = guardar(pool, est)
    r = hacer(pool, est, o.id, fecha=date(2026, 12, 22), ha="75", dosis={est["aceite"]: "0,8"})
    assert (r.labor.fecha, r.labor.ha) == (date(2026, 12, 22), 75)
    assert [i.dosis_ha for i in r.labor.insumos] == [D("2.5"), 1, D("0.8")]
    assert ver(pool, est, o.id).ha == 80                         # la orden queda como se dio


def test_el_dron_va_como_contratado_y_acepta_lo_que_costo(pool, est):
    o = guardar(pool, est, equipo="dron", tanque="40", caldo="10")
    r = hacer(pool, est, o.id, moneda="USD", precio_ha="9")
    assert (r.labor.tipo_labor, r.labor.contratado) == ("pulverizacion_dron", True)
    assert r.labor.costos.costo_servicio_usd == 720


def test_revisar_no_guarda_nada(pool, est):
    o = guardar(pool, est)
    with como(pool, est) as conn:
        r = op.revisar_hecha(conn, o.id, HOY)
        assert r.labor.insumos[0].stock_despues == -200
    assert ver(pool, est, o.id).estado == "pendiente"


def test_anular_la_labor_la_devuelve_a_pendiente(pool, est):
    o = guardar(pool, est)
    r = hacer(pool, est, o.id)
    with como(pool, est) as conn:
        lab.anular_labor(conn, r.labor.id)
    o = ver(pool, est, o.id)
    assert (o.estado, o.labor_id) == ("pendiente", None)
    assert hacer(pool, est, o.id).labor.insumos[0].stock_despues == -200


def test_no_se_hace_dos_veces(pool, est):
    o = guardar(pool, est)
    hacer(pool, est, o.id)
    with pytest.raises(ErrorValidacion, match="La orden ya está hecha") as e:
        hacer(pool, est, o.id)
    assert e.value.codigo == "orden_hecha"
    with como(pool, est) as conn:
        assert conn.execute("select count(*) from labor").fetchone()[0] == 1


def test_si_la_labor_no_se_puede_cargar_la_orden_sigue_pendiente(pool, est):
    o = guardar(pool, est)
    for mal, mensaje in (({"ha": "90"}, "80 ha limpias"), ({"fecha": date(2026, 12, 24)}, "no puede ser futura")):
        with pytest.raises(ErrorValidacion, match=mensaje):
            hacer(pool, est, o.id, **mal)
    assert ver(pool, est, o.id).estado == "pendiente"


def test_el_encargado_marca_la_del_dueno_y_no_ve_costos(pool, est):
    o = guardar(pool, est)
    r = hacer(pool, est, o.id, "encargado")
    assert r.labor.costos is None
    assert ver(pool, est, o.id, "encargado").estado == "hecha"


# Anular y listar ------------------------------------------------------------------------------------------------------

def anular(pool, e, orden_id, quien="dueno"):
    with como(pool, e, quien) as conn:
        op.anular_orden(conn, orden_id, "me equivoqué")


def test_anular(pool, est):
    o = guardar(pool, est)
    anular(pool, est, o.id)
    for accion in (lambda: anular(pool, est, o.id), lambda: ver(pool, est, o.id), lambda: hacer(pool, est, o.id)):
        with pytest.raises(NoExiste, match="La orden no existe o ya está anulada"):
            accion()


def test_una_hecha_no_se_anula(pool, est):
    o = guardar(pool, est)
    hacer(pool, est, o.id)
    with pytest.raises(ErrorValidacion, match="La orden ya está hecha: anulá primero la labor"):
        anular(pool, est, o.id)


def test_el_encargado_anula_solo_las_suyas(pool, est):
    ajena, propia = guardar(pool, est), guardar(pool, est, "encargado")
    assert not ver(pool, est, ajena.id, "encargado").puede_anular and ver(pool, est, propia.id, "encargado").puede_anular
    with pytest.raises(SinPermiso, match="Solo podés anular las órdenes que cargaste vos"):
        anular(pool, est, ajena.id, "encargado")
    anular(pool, est, propia.id, "encargado")


def test_la_lista_va_con_las_pendientes_primero(pool, est):
    a, b, c, d = (guardar(pool, est) for _ in range(4))
    hacer(pool, est, a.id)
    anular(pool, est, c.id)
    with como(pool, est, "encargado") as conn:
        assert [(o.numero, o.estado) for o in op.listar_ordenes(conn)] == [
            (4, "pendiente"), (2, "pendiente"), (1, "hecha")]
        assert [o.numero for o in op.listar_ordenes(conn, solo_pendientes=True)] == [4, 2]


# Cuánto va en cada tachada (Maxi, 31/12/2026) ---------------------------------------------------------------------
def test_por_tachada_guarda_la_dosis_que_resulta_y_la_labor_lleva_el_total_justo(pool, est):
    insumos = [op.preparar_insumo(0, est["glifosato"], None, "2"),
               op.preparar_insumo(1, est["sal"], None, por_tachada="1", envase="bolsa", envase_trae="25")]
    d = op.preparar_orden(hoy=HOY, lote_id=est["lote"], ha="80", equipo="mosquito", tanque="3000", caldo="100", insumos=insumos)
    with como(pool, est) as conn:
        assert op.lo_que_trae(conn, est["sal"], "bolsa") is None
        o = op.obtener_orden(conn, op.cargar_orden(conn, d))
        assert op.lo_que_trae(conn, est["sal"], "bolsa") == 25
    sal = o.insumos[1]
    assert (sal.por_tachada, sal.dosis_ha, sal.envases) == (25, D("0.9375"), "1 bolsa")
    assert (o.tachadas.productos[1].partes, o.tachadas.productos[1].total) == ((25, 25), 75)
    assert "Sulfato: 25 kg (1 bolsa)" in op.texto_whatsapp(o)
    hacer(pool, est, o.id)
    with como(pool, est) as conn:
        assert conn.execute("select cantidad from labor_insumo where producto_id = %s", (est["sal"],)).fetchone()[0] == 75
