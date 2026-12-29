"""Calculadora de margen, «¿Cuánto me deja?» (mejoras de diciembre, punto 2; D3 y D8; RB-18, RN-23, RN-29).

- Una por lote y campaña: cultivo, campaña y ha salen del ciclo en curso.
- Con los datos del lote no se escribe nada: sale de las referencias del cultivo, el alquiler del campo y las labores. Si falta
  algo no hay margen, y se dice qué falta (26/12/2026).
- Hecha a mano: su precio y su flete valen solo para esa cuenta (26/12/2026).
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
from micampo.operaciones import referencias as ref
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
        op.guardar(conn, e[lote], op.preparar(**datos))
    return ver(pool, e, lote)


def por_ha(calc):
    return [str(x.por_ha) for x in calc.estimacion.resultado.escenarios]


REFERENCIAS = dict(precio="300", flete="55", malo="1500", normal="2200", bueno="2800", cosecha="45", gasto_total="204.65")


def referencias(pool, e, cultivo="Soja", **cambios):
    """Con lo ya gastado en Las 80 y el campo a 400 kg de soja da lo mismo que EJEMPLO."""
    with como(pool, e) as conn:
        ref.guardar_referencia(conn, e[cultivo], hoy=HOY, **{**REFERENCIAS, **cambios})


def alquiler(pool, e, modo="alquilado_kg", pago="400", cultivo="Soja", campana=2026):
    with como(pool, e) as conn:
        ref.guardar_alquiler(conn, e["campo"], campana_anio=campana, modo=modo, alquiler=pago, cultivo_id=e[cultivo])


def habilitar(admin, e, visibilidad):
    admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, e["est"]))


# Mirar ----------------------------------------------------------------------------------------------------------------

def test_sin_guardar_trae_lo_que_ya_se_sabe(pool, est):
    x = ver(pool, est)
    assert (x.lote, x.campo, x.ciclo, x.cultivo, x.campana_anio, x.ha) == ("Las 80", "Campo", "Soja 2026/27", "Soja", 2026, 80)
    assert (x.gastado_ha, x.incompletas) == (D("84.65"), 0)
    assert (x.datos.precio_t, x.datos.flete_t, x.datos.cosecha_ha, x.datos.normal) == (None, 56, 60, 2200)
    assert (x.guardada, x.estimacion, x.cargado_despues) == (None, None, None)
    assert x.faltan == ["precio", "gasto_total", "alquiler"]


def test_el_ejemplo_del_diseno(pool, est):
    x = guardar(pool, est)
    assert [(s.rinde, s.por_ha, s.del_lote) for s in x.a_mano.resultado.escenarios] == [
        (1500, D("19.85"), 1588), (2200, D("191.35"), 15308), (2800, D("338.35"), 27068)]
    assert x.a_mano.resultado.para_no_perder == 1419
    g = x.guardada
    assert (g.precio_t, g.flete_t, x.cargado_despues) == (300, 55, None)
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


def test_la_cuenta_a_mano_de_un_lote_cerrado_queda(pool, est):
    """Pedido del 24/12/2026: al cerrar el lote se perdía."""
    antes = guardar(pool, est)
    cerrar(pool, est, fecha=date(2026, 12, 20))
    referencias(pool, est, precio="400")
    [x] = cerrados(pool, est)
    assert (x.lote, x.ciclo, x.cerrado, x.a_mano) == ("Las 80", "Soja 2026/27", date(2026, 12, 20), antes.a_mano)


def test_la_de_los_datos_de_un_lote_cerrado_queda_con_los_valores_del_cierre(admin, pool, est):
    referencias(pool, est)
    alquiler(pool, est)
    for tabla in ("valor_referencia", "referencia_cultivo"):
        admin.execute(f"update {tabla} set vigente_desde = '2026-12-10' where establecimiento_id = %s", (est["est"],))
    cerrar(pool, est, fecha=date(2026, 12, 20))
    referencias(pool, est, precio="400", flete="70", normal="2500", cosecha="90")
    [x] = cerrados(pool, est)
    assert (x.datos.precio_t, x.datos.flete_t, x.datos.normal, x.datos.cosecha_ha) == (300, 55, 2200, 45)
    assert (x.falta_gastar_ha, por_ha(x)[1]) == (0, "311.35")              # cerrado, ya no falta gastar los US$ 120
    assert ver(pool, est, "Lote 5").datos.precio_t == 400


def test_un_cierre_con_fecha_anterior_al_primer_precio_usa_ese(admin, pool, est):
    referencias(pool, est)
    alquiler(pool, est)
    admin.execute("update valor_referencia set vigente_desde = '2026-12-22' where establecimiento_id = %s", (est["est"],))
    cerrar(pool, est, fecha=date(2026, 12, 20))
    assert (cerrados(pool, est)[0].datos.precio_t, cerrados(pool, est)[0].datos.flete_t) == (300, 55)


def test_un_lote_cerrado_sin_ninguna_cuenta_no_aparece(pool, est):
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
    assert [(x.lote, x.cultivo, x.estimacion and por_ha(x)[1]) for x in lista.lotes] == [
        ("Molino", "Girasol", None), ("Las 80", "Soja", "191.35"), ("Lote 5", "Soja", None)]
    assert [l.nombre for l in lista.sin_cultivo] == ["Bajo", "Monte"]


def test_un_campo_archivado_no_esta_en_la_lista(pool, est):
    with como(pool, est) as conn:
        otro = c.crear_campo(conn, "Viejo")
        c.crear_lote(conn, otro, "Lote viejo", "10")
        c.archivar_campo(conn, otro)
        assert "Lote viejo" not in [l.nombre for l in op.calculadoras(conn).sin_cultivo]


# Con los datos del lote -----------------------------------------------------------------------------------------------

def test_sin_escribir_nada_en_el_lote(pool, est):
    referencias(pool, est)
    alquiler(pool, est)
    x = ver(pool, est)
    assert (x.faltan, x.falta_gastar_ha, x.guardada, x.estimacion.a_mano) == ([], 120, None, False)
    assert (por_ha(x), x.con_datos.resultado.para_no_perder) == (["19.85", "191.35", "338.35"], 1419)
    assert por_ha(ver(pool, est, "Lote 5"))[1] == "191.35"                 # con las mismas referencias
    assert ver(pool, est, "Molino").estimacion is None                     # el girasol tiene las suyas


def test_lo_que_falta_gastar_baja_solo_con_cada_labor(pool, est):
    referencias(pool, est)
    alquiler(pool, est)
    for gasto, falta, normal in (("30", 90, "191.35"), ("100", 0, "181.35")):  # al pasarse del total, cuenta lo gastado
        with como(pool, est) as conn:
            labor(conn, est["lote"], "disco", "80", gasto)
        x = ver(pool, est)
        assert (x.falta_gastar_ha, por_ha(x)[1]) == (falta, normal)


@pytest.mark.parametrize("falta, clave", [
    ("precio", "precio"), ("flete", "flete"), ("rindes", "rindes"), ("cosecha", "cosecha"), ("gasto_total", "gasto_total"),
    ("alquiler", "alquiler")])
def test_si_falta_un_dato_no_hay_margen_y_dice_cual(admin, pool, est, falta, clave):
    """Con Cebada, sin nada predeterminado: no tiene rindes, y la cosecha y el flete se le sacan para probarlo."""
    est["Cebada"] = admin.execute("select id from cultivo where nombre = 'Cebada'").fetchone()[0]
    admin.execute("update cultivo set cosecha_usd_ha = null, flete_comision_usd_t = null where nombre = 'Cebada'")
    try:
        with como(pool, est) as conn:
            est["Nuevo"] = c.crear_lote(conn, est["campo"], "Nuevo", "10")
            labor(conn, est["Nuevo"], "siembra", "10", "10", est["Cebada"])
        sin = {k: None for k in (("malo", "normal", "bueno") if falta == "rindes" else (falta,)) if k in REFERENCIAS}
        referencias(pool, est, "Cebada", **sin)
        if falta != "alquiler":
            alquiler(pool, est, "propio")
        x = ver(pool, est, "Nuevo")
        assert (x.faltan, x.estimacion) == ([clave], None)
    finally:
        admin.execute("update cultivo set cosecha_usd_ha = 60, flete_comision_usd_t = 56 where nombre = 'Cebada'")


@pytest.mark.parametrize("modo, pago, normal", [("propio", None, "289.35"), ("alquilado_pct", "20", "181.55")])
def test_segun_como_se_tiene_el_campo(pool, est, modo, pago, normal):
    referencias(pool, est)
    alquiler(pool, est, modo, pago)
    assert por_ha(ver(pool, est))[1] == normal


def test_el_alquiler_en_otro_grano_se_pasa_a_dolares_sin_flete(pool, est):
    referencias(pool, est)
    alquiler(pool, est, pago="250", cultivo="Girasol")
    x = ver(pool, est)
    assert (x.faltan, x.alquiler_usd_ha, x.estimacion) == (["precio_alquiler"], None, None)
    referencias(pool, est, "Girasol", precio="400")
    x = ver(pool, est)
    assert (x.faltan, x.alquiler_usd_ha, por_ha(x)[1]) == ([], 100, "189.35")   # 289,35 del campo propio menos 100


def test_el_alquiler_es_el_de_la_campana_del_lote(pool, est):
    referencias(pool, est)
    alquiler(pool, est, campana=2025)
    assert ver(pool, est).faltan == ["alquiler"]


def otro_cultivo(admin, e, ha=80, campana=2026, cultivo="Girasol"):
    """Un ciclo ya cerrado en Las 80, antes de la soja que está en curso."""
    return admin.execute(
        "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, fecha_cierre, estado) "
        "values (%s, %s, %s, %s, %s, '2026-06-01', '2026-06-02', 'cerrado') returning id",
        (e["est"], e["lote"], e[cultivo], campana, ha)).fetchone()[0]


def test_dos_cultivos_en_la_campana_se_reparten_el_alquiler(admin, pool, est):
    """El alquiler en kilos se paga una vez por campaña: va en partes iguales a cada cultivo (decisión del dueño del 29/12/2026)."""
    referencias(pool, est)
    alquiler(pool, est)
    assert (ver(pool, est).datos.alquiler, por_ha(ver(pool, est))[1]) == (400, "191.35")
    ciclo = otro_cultivo(admin, est)
    x = ver(pool, est)
    assert (x.datos.alquiler, por_ha(x)[1]) == (200, "240.35")               # 200 kg a US$ 245 la tonelada menos: US$ 49 más
    with como(pool, est) as conn:
        assert op.calculadora_del_ciclo(conn, ciclo).datos.alquiler == 200
        assert [a.alquiler for a in ref.alquileres(conn)] == [400]           # el del campo no cambia


def test_el_alquiler_repartido_suma_el_del_lote_aunque_cambien_las_ha(admin, pool, est):
    alquiler(pool, est)
    ciclo = otro_cultivo(admin, est, ha=50)
    with como(pool, est) as conn:
        soja, girasol = op.calculadora(conn, est["lote"]), op.calculadora_del_ciclo(conn, ciclo)
    assert soja.datos.alquiler * soja.ha == girasol.datos.alquiler * girasol.ha == 16000       # 400 kg en 80 ha son 32.000


def test_lo_que_no_se_reparte(admin, pool, est):
    """El de otra campaña no cuenta, y el porcentaje ya sale de lo que dio cada cultivo."""
    alquiler(pool, est)
    otro_cultivo(admin, est, campana=2025)
    assert ver(pool, est).datos.alquiler == 400
    alquiler(pool, est, "alquilado_pct", "20")
    otro_cultivo(admin, est)
    assert ver(pool, est).datos.alquiler == 20


# Hecha a mano ---------------------------------------------------------------------------------------------------------

def test_lo_que_se_pone_a_mano_vale_solo_para_esa_cuenta(pool, admin, est):
    referencias(pool, est, precio="310", flete="65")
    guardar(pool, est, precio="400", flete="0")
    assert [ver(pool, est, l).datos.precio_t for l in ("lote", "Lote 5")] == [310, 310]
    assert admin.execute("select count(*) from valor_referencia where establecimiento_id = %s and cultivo_id is not null",
                         (est["est"],)).fetchone()[0] == 2                 # los dos de las referencias
    a_mano = por_ha(ver(pool, est))
    referencias(pool, est, precio="100")
    assert por_ha(ver(pool, est)) == a_mano


def test_una_de_antes_sin_precio_propio_sigue_con_el_del_grano(pool, admin, est):
    referencias(pool, est)
    guardar(pool, est, precio="999")
    admin.execute("update proyeccion set precio_usd_t = null, flete_comision_usd_t = null where establecimiento_id = %s", (est["est"],))
    assert por_ha(ver(pool, est))[1] == "191.35"


def test_con_los_datos_completos_se_muestra_esa_y_no_la_hecha_a_mano(pool, est):
    guardar(pool, est, normal="2500")
    assert (ver(pool, est).estimacion.a_mano, por_ha(ver(pool, est))[1]) == (True, "264.85")
    referencias(pool, est)
    alquiler(pool, est)
    x = ver(pool, est)
    assert (x.estimacion.a_mano, por_ha(x)[1], x.a_mano.normal) == (False, "191.35", 2500)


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
    ({"malo": "2300"}, "malo", "El rinde bajo no puede ser más que el normal."),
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
    assert ver(pool, est).guardada is None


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
            op.guardar(conn, est["lote"], op.preparar(ciclo_id=est["lote"], **EJEMPLO))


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
    referencias(pool, est)
    assert para_pagar(pool, est, o) == op.ParaPagar(15, 62, "Soja", [])
    guardar(pool, est, campo="alquilado_pct", alquiler="20")               # de cada kilo de más queda el 80 %
    assert para_pagar(pool, est, o).kg_ha == 77
    alquiler(pool, est, "propio")                                          # lo que dice el campo manda
    assert para_pagar(pool, est, o).kg_ha == 62


def test_una_orden_sin_algun_precio_dice_cual_falta(pool, est):
    referencias(pool, est)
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
    referencias(pool, est)
    poner_mosquito(pool, est, "5")
    admin.execute("update valor_referencia set vigente_desde = '2026-01-01' where establecimiento_id = %s", (est["est"],))
    o = orden(pool, est)
    admin.execute("update orden_trabajo set fecha = '2026-12-01' where id = %s", (o,))
    poner_mosquito(pool, est, "9")
    with como(pool, est) as conn:
        hoy = conn.execute("select (now() at time zone 'America/Argentina/Buenos_Aires')::date").fetchone()[0]
        assert op.para_pagar(conn, ord_.obtener_orden(conn, o), hoy).costo_ha == 19
