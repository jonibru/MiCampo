"""Calculadora de margen, «¿Cuánto me deja?» (mejoras de diciembre, punto 2; D3 y D8; RB-18, RN-23, RN-29).

- Una por lote y campaña: cultivo, campaña y ha salen del ciclo en curso.
- El precio y el flete y comisión son del grano: se cambian en un lote y valen para todos.
- Lo gastado sale de las labores, o va a mano si el lote no tiene todo cargado. Si después de guardar se cargan labores, se
  avisa, porque «falta gastar» puede estar contado dos veces.
- La guarda solo el dueño; la ve quien ve todo.
"""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import ordenes as ord_
from micampo.operaciones import productos as p
from micampo.operaciones import proyecciones as op
from micampo.operaciones import valores as val

HOY = date(2026, 12, 23)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def labor(conn, lote, tipo, ha, precio=None, cultivo=None, **kw):
    if precio:
        kw.update(contratado=True, precio_ha_declarado=precio)
    return lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=date(2026, 12, 1), ha=ha,
                                                     cultivo_id=cultivo, **kw))


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Las 80 (80 ha) y Lote 5 (50 ha) con soja 2026/27; Molino (110 ha) con girasol; Bajo, en preparación; Monte, sin nada.
    En Las 80 van gastados US$ 84,65 por ha."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Calculadora")
    admin.execute("update lote set nombre = 'Las 80', ha_limpias = 80 where id = %s", (e["lote"],))
    for nombre in ("Soja", "Girasol"):
        e[nombre] = admin.execute("select id from cultivo where nombre = %s", (nombre,)).fetchone()[0]
    with como(pool, e) as conn:
        for clave, ha in (("Lote 5", "50"), ("Molino", "110"), ("Bajo", "20"), ("Monte", "10")):
            e[clave] = c.crear_lote(conn, e["campo"], clave, ha)
        labor(conn, e["lote"], "siembra", "80", "84.65", e["Soja"])
        labor(conn, e["Lote 5"], "siembra", "50", "60", e["Soja"])
        labor(conn, e["Molino"], "siembra", "110", "40", e["Girasol"])
        labor(conn, e["Bajo"], "disco", "20", "10")
    return e


EJEMPLO = dict(malo="1500", normal="2200", bueno="2800", precio="300", flete="55", falta_gastar="120", cosecha="45",
               campo="alquilado_kg", alquiler="400")


def ver(pool, e, lote="lote", quien="dueno"):
    with como(pool, e, quien) as conn:
        return op.calculadora(conn, e[lote])


def guardar(pool, e, lote="lote", quien="dueno", **cambios):
    with como(pool, e, quien) as conn:
        ciclo = c.obtener_lote(conn, e[lote]).ciclo
        datos = {"ciclo_id": ciclo and ciclo.id, **EJEMPLO, **cambios}
        op.guardar(conn, e[lote], op.preparar(**datos), HOY)
    return ver(pool, e, lote)


def por_ha(calc):
    return [str(x.por_ha) for x in calc.resultado.escenarios]


def habilitar(admin, e, visibilidad):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, e["est"]))


# Mirar ----------------------------------------------------------------------------------------------------------------

def test_sin_guardar_trae_lo_que_ya_se_sabe(pool, est):
    x = ver(pool, est)
    assert (x.lote, x.campo, x.ciclo, x.cultivo, x.campana_anio, x.ha) == ("Las 80", "Campo", "Soja 2026/27", "Soja", 2026, 80)
    assert (x.gastado_ha, x.incompletas) == (D("84.65"), 0)
    assert (x.precio_t, x.flete_t, x.guardada, x.resultado, x.cargado_despues) == (None, None, None, None, None)


def test_el_ejemplo_del_diseno(pool, est):
    x = guardar(pool, est)
    assert [(s.rinde, s.por_ha, s.del_lote) for s in x.resultado.escenarios] == [
        (1500, D("19.85"), 1588), (2200, D("191.35"), 15308), (2800, D("338.35"), 27068)]
    assert x.resultado.para_no_perder == 1419
    assert (x.precio_t, x.flete_t, x.cargado_despues) == (300, 55, None)
    g = x.guardada
    assert (g.falta_gastar_ha, g.gastos_a_mano_ha, g.cosecha_ha, g.campo, g.alquiler) == (120, None, 45, "alquilado_kg", 400)


@pytest.mark.parametrize("campo, alquiler, normal", [("propio", None, "289.35"), ("alquilado_pct", "20", "181.55")])
def test_segun_como_es_el_campo(pool, est, campo, alquiler, normal):
    assert por_ha(guardar(pool, est, campo=campo, alquiler=alquiler))[1] == normal


@pytest.mark.parametrize("lote", ["Bajo", "Monte"])
def test_sin_cultivo_no_hay_calculadora(pool, est, lote):
    assert ver(pool, est, lote) is None


def test_un_ciclo_cerrado_ya_no_se_estima_y_el_que_sigue_empieza_de_cero(pool, est):
    guardar(pool, est)
    with como(pool, est) as conn:
        lab.cerrar_lote(conn, est["lote"], HOY, HOY)
    assert ver(pool, est) is None
    with como(pool, est) as conn:
        lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=est["lote"], tipo_labor="siembra", fecha=HOY, ha="80",
                                                  cultivo_id=est["Girasol"], contratado=True, precio_ha_declarado="10"))
    assert (ver(pool, est).cultivo, ver(pool, est).guardada) == ("Girasol", None)


def cerrados(pool, e):
    with como(pool, e) as conn:
        return op.calculadoras(conn).cerrados


def cerrar(pool, e, lote="lote", fecha=HOY):
    with como(pool, e) as conn:
        lab.cerrar_lote(conn, e[lote], fecha, HOY)


def test_la_cuenta_de_un_lote_cerrado_queda_con_el_precio_del_cierre(admin, pool, est):
    """Pedido del 24/12/2026: al cerrar el lote se perdía. Un precio posterior no la cambia."""
    antes = guardar(pool, est)
    guardar(pool, est, "Molino")
    admin.execute("update valor_referencia set vigente_desde = %s where establecimiento_id = %s", (date(2026, 12, 10), est["est"]))
    cerrar(pool, est, fecha=date(2026, 12, 20))
    guardar(pool, est, "Lote 5", precio="400", flete="70")                 # la misma soja, después del cierre
    [x] = cerrados(pool, est)
    assert (x.lote, x.ciclo, x.cerrado, x.precio_t, x.flete_t) == ("Las 80", "Soja 2026/27", date(2026, 12, 20), 300, 55)
    assert x.resultado == antes.resultado
    with como(pool, est) as conn:
        assert [l.lote for l in op.calculadoras(conn).lotes] == ["Molino", "Lote 5"]


def test_un_cierre_con_fecha_anterior_al_primer_precio_usa_ese(admin, pool, est):
    guardar(pool, est)
    admin.execute("update valor_referencia set vigente_desde = %s where establecimiento_id = %s", (date(2026, 12, 22), est["est"]))
    cerrar(pool, est, fecha=date(2026, 12, 20))
    assert (cerrados(pool, est)[0].precio_t, cerrados(pool, est)[0].flete_t) == (300, 55)


def test_un_lote_cerrado_sin_cuenta_guardada_no_aparece(pool, est):
    cerrar(pool, est)
    assert cerrados(pool, est) == []


def test_las_cerradas_de_otro_establecimiento_no_se_ven(admin, pool, est):
    otro = crear_establecimiento(admin, "Vecino con cuentas")
    guardar(pool, est)
    cerrar(pool, est)
    assert len(cerrados(pool, est)) == 1 and cerrados(pool, otro) == []


def test_la_lista_trae_los_lotes_con_cultivo_y_los_que_faltan(pool, est):
    guardar(pool, est)
    with como(pool, est) as conn:
        lista = op.calculadoras(conn)
    assert [(x.lote, x.cultivo, x.resultado and str(x.resultado.normal.por_ha)) for x in lista.lotes] == [
        ("Molino", "Girasol", None), ("Las 80", "Soja", "191.35"), ("Lote 5", "Soja", None)]
    assert [l.nombre for l in lista.sin_cultivo] == ["Bajo", "Monte"]


def test_un_campo_archivado_no_esta_en_la_lista(pool, est):
    with como(pool, est) as conn:
        otro = c.crear_campo(conn, "Viejo")
        c.crear_lote(conn, otro, "Lote viejo", "10")
        c.archivar_campo(conn, otro)
        assert "Lote viejo" not in [l.nombre for l in op.calculadoras(conn).sin_cultivo]


# El precio es del grano -----------------------------------------------------------------------------------------------

def test_el_precio_vale_para_todos_los_lotes_de_ese_grano(pool, est):
    guardar(pool, est)
    assert (ver(pool, est, "Lote 5").precio_t, ver(pool, est, "Molino").precio_t) == (300, None)
    guardar(pool, est, "Lote 5", precio="310", flete="65")                 # el neto queda igual
    x = ver(pool, est)
    assert (x.precio_t, x.flete_t, por_ha(x)[1]) == (310, 65, "191.35")
    guardar(pool, est, "Lote 5", precio="400", flete="55")
    assert por_ha(ver(pool, est))[1] == "371.35"                           # y Las 80 cambia sin tocarla


def test_guardar_con_el_mismo_precio_no_carga_otro_valor(pool, admin, est):
    def valores():
        return admin.execute("select concepto, valor, campana_anio from valor_referencia where establecimiento_id = %s "
                             "and cultivo_id is not null order by orden", (est["est"],)).fetchall()
    guardar(pool, est)
    assert valores() == [("precio_grano", 300, 2026), ("flete_comision", 55, 2026)]
    guardar(pool, est, normal="2300", precio="300,00")
    assert len(valores()) == 2
    guardar(pool, est, flete="50")
    assert valores()[2:] == [("flete_comision", 50, 2026)]


# Los gastos -----------------------------------------------------------------------------------------------------------

def test_los_gastos_a_mano_reemplazan_a_lo_cargado(pool, est):
    x = guardar(pool, est, "Molino", gastos_a_mano="204,65", falta_gastar=None)
    assert por_ha(x) == ["19.85", "191.35", "338.35"]
    with como(pool, est) as conn:
        labor(conn, est["Molino"], "disco", "110", "30")
    x = ver(pool, est, "Molino")
    assert (por_ha(x)[1], x.cargado_despues, x.gastado_ha) == ("191.35", None, 70)


def test_si_despues_se_cargan_labores_se_avisa_cuanto(pool, est):
    guardar(pool, est)
    with como(pool, est) as conn:
        labor(conn, est["lote"], "disco", "80", "30")
    x = ver(pool, est)
    assert (x.cargado_despues, por_ha(x)[1]) == (30, "161.35")             # cuenta lo nuevo y todavía lo que faltaba
    assert guardar(pool, est, falta_gastar="90").cargado_despues is None   # al revisarlo, se deja de avisar
    assert por_ha(ver(pool, est))[1] == "191.35"


def test_si_no_faltaba_gastar_nada_no_hay_nada_contado_dos_veces(pool, est):
    guardar(pool, est, falta_gastar="0")
    with como(pool, est) as conn:
        labor(conn, est["lote"], "disco", "80", "30")
    assert ver(pool, est).cargado_despues is None


def test_dice_cuantas_labores_tienen_el_costo_incompleto(pool, est):
    with como(pool, est) as conn:
        labor(conn, est["lote"], "disco", "80")                            # sin valor de referencia
    assert ver(pool, est).incompletas == 1


# Lo que no se puede guardar -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cambios, campo, mensaje", [
    ({"malo": "2300"}, "malo", "El rinde malo no puede ser más que el normal."),
    ({"bueno": "2100"}, "bueno", "El rinde bueno no puede ser menos que el normal."),
    ({"normal": ""}, "normal", "Falta el rinde normal."),
    ({"normal": "220000", "bueno": "280000"}, "normal", "El rinde normal es demasiado grande."),
    ({"precio": "0"}, "precio", "El precio de venta tiene que ser más que cero."),
    ({"precio": None}, "precio", "Falta el precio de venta."),
    ({"flete": None}, "flete", "Falta el flete y comisión. Si no pagás, poné 0."),
    ({"falta_gastar": None}, "falta_gastar", "Falta lo que queda por gastar. Si no queda nada, poné 0."),
    ({"cosecha": ""}, "cosecha", "Falta la cosecha. Si no cuesta nada, poné 0."),
    ({"cosecha": "-1"}, "cosecha", "La cosecha no puede ser negativa."),
    ({"campo": "prestado"}, "campo", "Elegí si el campo es propio o alquilado."),
    ({"alquiler": None}, "alquiler", "Falta el alquiler."),
    ({"campo": "alquilado_pct", "alquiler": "101"}, "alquiler", "El alquiler no puede pasar del 100 %."),
    ({"alquiler": "0"}, "alquiler", "El alquiler tiene que ser más que cero."),
])
def test_dice_que_dato_esta_mal(pool, est, cambios, campo, mensaje):
    with pytest.raises(ErrorValidacion) as e:
        guardar(pool, est, **cambios)
    assert (str(e.value), e.value.campo) == (mensaje, campo)
    assert ver(pool, est).precio_t is None                                 # y no quedó nada a medias


def test_un_rinde_malo_en_cero_vale(pool, est):
    assert por_ha(guardar(pool, est, malo="0"))[0] == "-347.65"            # se pierde todo, y el alquiler se paga igual


def test_si_el_lote_cambio_de_ciclo_no_se_guarda_en_el_nuevo(pool, est):
    otro = ver(pool, est, "Lote 5").ciclo_id
    with pytest.raises(ErrorValidacion, match="ya no es el que tiene el lote"):
        guardar(pool, est, ciclo_id=otro)
    with pytest.raises(ErrorValidacion, match="todavía no tiene cultivo"):
        guardar(pool, est, "Bajo", ciclo_id=otro)


# Permisos (RB-18) y aislamiento ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("visibilidad", ["sin_costos", "costos"])
def test_el_encargado_que_no_ve_todo_no_entra(pool, admin, est, visibilidad):
    habilitar(admin, est, visibilidad)
    guardar(pool, est)
    with pytest.raises(SinPermiso, match="ver los márgenes"):
        ver(pool, est, quien="encargado")
    with como(pool, est, "encargado") as conn, pytest.raises(SinPermiso, match="ver los márgenes"):
        op.calculadoras(conn)


def test_el_encargado_que_ve_todo_la_mira_y_no_la_guarda(pool, admin, est):
    habilitar(admin, est, "todo")
    guardar(pool, est)
    assert por_ha(ver(pool, est, quien="encargado"))[1] == "191.35"
    with pytest.raises(SinPermiso, match="Solo el dueño puede guardar"):
        guardar(pool, est, quien="encargado", normal="2300")


def test_no_se_ve_ni_se_guarda_la_de_otro_establecimiento(pool, admin, est):
    vecino = crear_establecimiento(admin, "Calculadora vecino")
    with como(pool, vecino) as conn:
        with pytest.raises(NoExiste):
            op.calculadora(conn, est["lote"])
        with pytest.raises(NoExiste):
            op.guardar(conn, est["lote"], op.preparar(ciclo_id=est["lote"], **EJEMPLO), HOY)


# Con qué se paga una orden del plaguero -------------------------------------------------------------------------------

def orden(pool, e, lote="lote", ha="80", precio="4"):
    with como(pool, e) as conn:
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd=precio)
        return ord_.cargar_orden(conn, ord_.preparar_orden(
            hoy=HOY, lote_id=e[lote], ha=ha, equipo="mosquito", tanque="3000", caldo="100",
            insumos=[ord_.preparar_insumo(0, glifo, None, "2,5")]))


def para_pagar(pool, e, orden_id, quien="dueno"):
    with como(pool, e, quien) as conn:
        return op.para_pagar(conn, ord_.obtener_orden(conn, orden_id), HOY)


def poner_mosquito(pool, e, valor="5"):
    with como(pool, e) as conn:
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", valor, "pulverizacion_mosquito")])


def test_una_orden_dice_cuantos_kilos_la_pagan(pool, est):
    """2,5 l × US$ 4 + US$ 5 del mosquito = US$ 15 por ha; a US$ 0,245 el kilo, 62 kg."""
    poner_mosquito(pool, est)
    o = orden(pool, est)
    assert para_pagar(pool, est, o) == op.ParaPagar(15, None, "Soja", ["el precio de venta de soja"])
    guardar(pool, est)
    assert para_pagar(pool, est, o) == op.ParaPagar(15, 62, "Soja", [])
    guardar(pool, est, campo="alquilado_pct", alquiler="20")               # de cada kilo de más queda el 80 %
    assert para_pagar(pool, est, o).kg_ha == 77


def test_una_orden_sin_algun_precio_dice_cual_falta(pool, est):
    guardar(pool, est)
    x = para_pagar(pool, est, orden(pool, est, precio=None))
    assert (x.costo_ha, x.kg_ha, x.falta) == (None, None, ["el precio de Glifosato", "el valor de referencia del mosquito"])


def test_una_orden_en_un_lote_sin_cultivo_no_dice_nada(pool, est):
    assert para_pagar(pool, est, orden(pool, est, "Bajo", "20")) is None


def test_quien_no_ve_todo_no_ve_con_que_se_paga(pool, admin, est):
    habilitar(admin, est, "costos")
    assert para_pagar(pool, est, orden(pool, est), quien="encargado") is None


def test_una_orden_hecha_ya_no_se_estima(pool, est):
    """Lo que costó de verdad está en su labor, y el lote puede tener ya otro cultivo."""
    guardar(pool, est)
    o = orden(pool, est)
    with como(pool, est) as conn:
        ord_.hacer_orden(conn, o, HOY)
    assert para_pagar(pool, est, o) is None


def test_una_orden_vieja_usa_el_valor_de_hoy(pool, admin, est):
    guardar(pool, est)
    poner_mosquito(pool, est, "5")
    admin.execute("update valor_referencia set vigente_desde = '2026-01-01' where establecimiento_id = %s", (est["est"],))
    o = orden(pool, est)
    admin.execute("update orden_trabajo set fecha = '2026-12-01' where id = %s", (o,))
    poner_mosquito(pool, est, "9")
    with como(pool, est) as conn:
        hoy = conn.execute("select (now() at time zone 'America/Argentina/Buenos_Aires')::date").fetchone()[0]
        assert op.para_pagar(conn, ord_.obtener_orden(conn, o), hoy).costo_ha == 19
