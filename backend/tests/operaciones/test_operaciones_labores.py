"""Operaciones de campos y lotes, valores de referencia, productos y labores.

RF-01, RF-03, RF-08 a RF-10, RF-13, RF-27, RF-34, RF-37; RN-02, RN-07, RN-10, RN-11, RN-12, RN-17, RN-29, RN-30,
RN-32, RN-34 a RN-36; RB-18, RB-29; RNF-01, RNF-16.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import codigo_libre, crear_establecimiento, labor_vieja_con_temporales
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones import valores as v

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

HOY = date(2026, 12, 4)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Labores")


@pytest.fixture
def otro(admin):
    return crear_establecimiento(admin, "Otro")


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def soja(admin):
    return admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]


def producto(pool, e, nombre="Glifosato", precio="4", **kw):
    with como(pool, e) as conn:
        return p.crear_producto(conn, nombre=nombre, categoria=kw.pop("categoria", "herbicida"),
                                unidad=kw.pop("unidad", "l"), precio_usd=precio, **kw)


def valor(pool, e, concepto, val, tipo=None, moneda=None):
    with como(pool, e) as conn:
        v.cargar_valores(conn, [v.ValorNuevo(concepto, val, tipo, moneda)])


@pytest.fixture
def dolar_hoy(admin):
    """Una cotización vigente hoy (la base toma la fecha real al cargar un valor de referencia)."""
    tc = admin.execute("insert into tipo_cambio (fecha_hora, valor, fuente) values (now() - interval '1 second', 1200, "
                       "'automatico') returning id").fetchone()[0]
    yield Decimal(1200)
    admin.execute("delete from tipo_cambio where id = %s", (tc,))


def datos(e, tipo="pulverizacion_mosquito", ha="50", fecha=date(2026, 12, 2), insumos=(), **kw):
    return lab.preparar_labor(hoy=HOY, lote_id=e["lote"], tipo_labor=tipo, fecha=fecha, ha=ha,
                              insumos=list(insumos), **kw)


def insumo(producto_id, dosis="2", unidad="l", n=0, **kw):
    return lab.preparar_insumo(n, producto_id, kw.get("catalogo_id"), unidad, dosis, kw.get("cantidad"))


# Campos y lotes (RF-01, RN-07, RN-12) ---------------------------------------------------------------------------

def test_el_dueno_crea_campos_y_lotes_y_los_lista_con_su_ciclo(pool, est):
    with como(pool, est) as conn:
        campo = c.crear_campo(conn, "  La Loma ")
        lote = c.crear_lote(conn, campo, "Lote 4", "120,5", None)
        lista = c.listar_campos(conn)
    loma = next(x for x in lista if x.id == campo)
    assert loma.nombre == "La Loma" and [l.id for l in loma.lotes] == [lote]
    l = loma.lotes[0]
    assert (l.ha_limpias, l.ha_monte, l.ha_totales, l.ciclo) == (Decimal("120.50"), 0, Decimal("120.50"), None)


@pytest.mark.parametrize("ha, error", [("-1", "no pueden ser negativas"), ("diez", "tienen que ser un número"),
                                       (None, "Faltan las ha limpias")])
def test_ha_del_lote_invalidas(pool, est, ha, error):
    with pytest.raises(ErrorValidacion, match=error):
        with como(pool, est) as conn:
            c.crear_lote(conn, est["campo"], "Lote X", ha)


def test_nombres_repetidos(pool, est):
    with pytest.raises(ErrorValidacion, match="Ya hay un lote con ese nombre en este campo"):
        with como(pool, est) as conn:
            c.crear_lote(conn, est["campo"], "Lote 1", "10")
    with pytest.raises(ErrorValidacion, match="Ya hay un campo con ese nombre"):
        with como(pool, est) as conn:
            c.crear_campo(conn, "Campo")


def test_el_encargado_ve_pero_no_cambia_campos_ni_lotes(pool, est):
    with como(pool, est, "encargado") as conn:
        assert [x.id for x in c.listar_campos(conn)] == [est["campo"]]
    for accion in (lambda conn: c.crear_campo(conn, "Nuevo"),
                   lambda conn: c.editar_lote(conn, est["lote"], nombre="Otro nombre"),
                   lambda conn: c.borrar_lote(conn, est["lote"])):
        with pytest.raises(SinPermiso, match="Solo el dueño puede crear, cambiar o borrar campos y lotes"):
            with como(pool, est, "encargado") as conn:
                accion(conn)


def test_no_se_borra_lo_que_esta_en_uso(pool, est):
    with como(pool, est) as conn:
        lab.cargar_labor(conn, datos(est, "disco"))
    with pytest.raises(ErrorValidacion, match="Este lote ya tiene cargas") as e:
        with como(pool, est) as conn:
            c.borrar_lote(conn, est["lote"])
    assert e.value.codigo == "en_uso"
    with pytest.raises(ErrorValidacion, match="Este campo tiene lotes"):
        with como(pool, est) as conn:
            c.borrar_campo(conn, est["campo"])


def test_borrar_lote_y_campo_sin_uso(pool, admin, est):
    with como(pool, est) as conn:
        campo = c.crear_campo(conn, "Vacío")
        lote = c.crear_lote(conn, campo, "L", "1")
        c.borrar_lote(conn, lote)
        c.borrar_campo(conn, campo)
    assert admin.execute("select count(*) from campo where id = %s", (campo,)).fetchone()[0] == 0


def test_corregir_ha_limpias_con_ciclo_abierto(pool, est):
    """Decisión del 4/12/2026: el ciclo abierto toma las ha nuevas; no se baja por debajo de una labor (RN-34)."""
    with como(pool, est) as conn:
        lab.cargar_labor(conn, datos(est, "disco", ha="80"))
        c.editar_lote(conn, est["lote"], ha_limpias="90")
        assert c.obtener_lote(conn, est["lote"]).ciclo.ha_limpias == Decimal("90.00")
    with pytest.raises(ErrorValidacion, match="Hay labores de 80 ha en este ciclo") as e:
        with como(pool, est) as conn:
            c.editar_lote(conn, est["lote"], ha_limpias="70")
    assert (e.value.campo, e.value.codigo) == ("ha_limpias", "ha_de_mas")


def test_aislamiento_de_campos_y_lotes(pool, est, otro):
    with como(pool, otro) as conn:
        assert est["campo"] not in [x.id for x in c.listar_campos(conn)]
    with pytest.raises(NoExiste):
        with como(pool, otro) as conn:
            c.editar_lote(conn, est["lote"], nombre="Mío")
    with pytest.raises(NoExiste, match="El campo no existe"):
        with como(pool, otro) as conn:
            c.crear_lote(conn, est["campo"], "Intruso", "1")


# Valores de referencia y equipos (RF-37, RN-11, RN-29) -----------------------------------------------------------

def test_valores_de_referencia_vigentes(pool, est):
    valor(pool, est, "servicio_labor", "45", "siembra")
    valor(pool, est, "pulverizacion", "8.5", "pulverizacion_dron")
    valor(pool, est, "servicio_labor", "12", "carpida")                 # por ha desde el 17/12/2026
    with como(pool, est, "encargado") as conn:          # RB-18: el encargado ve los valores de referencia
        vig = v.valores_vigentes(conn, HOY)
    servicios = {t.codigo: x.valor for t, x in vig.servicios}
    assert servicios["siembra"] == Decimal("45") and servicios["pulverizacion_dron"] == Decimal("8.5")
    assert servicios["carpida"] == Decimal("12") and servicios["disco"] is None
    assert "otra" not in servicios                                     # "otra" va solo con el costo dicho


def test_el_pago_por_dia_de_los_temporales_ya_no_se_carga(pool, est):
    with pytest.raises(ErrorValidacion, match="ya no se carga") as e:
        valor(pool, est, "pago_dia_temporal", "30000")
    assert e.value.campo == "valores.0.concepto"


@pytest.mark.parametrize("concepto, val, tipo, error", [
    ("servicio_labor", "10", "otra", "no tiene precio por ha"),
    ("horas_dia_temporal", "8", None, "no existe"),          # ya no existe (4/12/2026)
    ("pago_hora_temporal", "4", None, "no existe"),
    ("servicio_labor", "-1", "disco", "no puede ser negativo"),
    ("servicio_labor", "1", "inexistente", "no existe"),
])
def test_valores_invalidos(pool, est, concepto, val, tipo, error):
    with pytest.raises(ErrorValidacion, match=error):
        valor(pool, est, concepto, val, tipo)


def test_solo_el_dueno_cambia_valores_y_equipos(pool, est):
    with pytest.raises(SinPermiso, match="Solo el dueño puede cambiar los valores de referencia"):
        with como(pool, est, "encargado") as conn:
            v.cargar_valores(conn, [v.ValorNuevo("servicio_labor", "5", "carpida")])
    with pytest.raises(SinPermiso, match="equipos propios"):
        with como(pool, est, "encargado") as conn:
            v.fijar_equipos_propios(conn, ["dron"])
    with como(pool, est) as conn:
        assert v.fijar_equipos_propios(conn, ["dron", "mosquito"]) == ["mosquito", "dron"]
    with pytest.raises(ErrorValidacion, match="Ese equipo no existe"):
        with como(pool, est) as conn:
            v.fijar_equipos_propios(conn, ["tractor"])


# Productos (RF-03, RN-13, RN-30, RB-26) -------------------------------------------------------------------------

def test_producto_propio_sin_precio_queda_pendiente_y_el_encargado_no_ve_precios(pool, est):
    prod = producto(pool, est, "Glifo Premium", precio=None)
    with como(pool, est) as conn:
        r = p.buscar_productos(conn, "glifo premium")[0]
    assert (r.producto_id, r.origen, r.precio_pendiente, r.precio_usd) == (prod, "propio", True, None)
    producto(pool, est, "Atrazina", precio="7")
    with como(pool, est, "encargado") as conn:
        r = p.buscar_productos(conn, "atrazina")[0]
    assert r.precio_usd is None and not r.ve_costos


@pytest.mark.parametrize("kw, error", [
    ({"categoria": "semilla", "unidad": "kg"}, "La semilla va en bolsas"),
    ({"categoria": "semilla", "unidad": "bolsa"}, "Falta el cultivo"),
    ({"categoria": "herbicida", "unidad": "bolsa"}, "Solo las semillas"),
    ({"categoria": "", "unidad": "l"}, "Falta la categoría"),
])
def test_producto_invalido(pool, est, kw, error):
    with pytest.raises(ErrorValidacion, match=error):
        producto(pool, est, "X", **kw)


def test_semilla_sin_peso(pool, admin, est):
    with pytest.raises(ErrorValidacion, match="Falta el peso por bolsa"):
        producto(pool, est, "DM 46", categoria="semilla", unidad="bolsa", cultivo_id=soja(admin))


def test_busqueda_corta_y_sin_repuestos(pool, admin, est):
    cod = codigo_libre(admin, "repuesto")
    admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, tipo_repuesto, modelo) "
                  "values (%s, 'Filtro zzq', 'repuesto', 'unidad', 'filtro', 'ZZQ-1')", (cod,))
    with como(pool, est) as conn:
        assert p.buscar_productos(conn, "z") == []
        assert all(r.categoria != "repuesto" for r in p.buscar_productos(conn, "zzq"))
        con_categoria = p.buscar_productos(conn, "zzq", "repuesto")
        assert con_categoria[0].nombre.startswith("Filtro zzq")
        assert {r.categoria for r in con_categoria} == {"repuesto"}


def test_fijar_precio_pendiente_completa_la_labor(pool, est):
    """RN-10: la labor con costo incompleto toma el precio que fija el dueño."""
    prod = producto(pool, est, "Sin precio", precio=None)
    valor(pool, est, "pulverizacion", "10", "pulverizacion_mosquito")
    with como(pool, est) as conn:
        labor = lab.cargar_labor(conn, datos(est, insumos=[insumo(prod)]))
    with pytest.raises(SinPermiso):
        with como(pool, est, "encargado") as conn:
            p.fijar_precio_pendiente(conn, prod, "3")
    with como(pool, est) as conn:
        p.fijar_precio_pendiente(conn, prod, "3")
        l = lab.obtener_labor(conn, labor)
    assert not l.costos.costo_incompleto and l.costos.costo_insumos_usd == Decimal("300.00")
    with pytest.raises(ErrorValidacion, match="El producto ya tiene precio"):
        with como(pool, est) as conn:
            p.fijar_precio_pendiente(conn, prod, "3")


# Labores (RF-08 a RF-10) -----------------------------------------------------------------------------------------

def test_revisar_no_escribe_y_guardar_calcula_costos_stock_y_avisos(pool, admin, est):
    """HU-01: ciclo según la fecha, stock descontado, costo guardado; RN-32: stock negativo se avisa."""
    prod = producto(pool, est)
    valor(pool, est, "pulverizacion", "12", "pulverizacion_mosquito")
    d = datos(est, insumos=[insumo(prod, "2,5")])
    with como(pool, est) as conn:
        r = lab.revisar_labor(conn, d)
    assert admin.execute("select count(*) from labor where lote_id = %s", (est["lote"],)).fetchone()[0] == 0
    assert admin.execute("select count(*) from ciclo where lote_id = %s", (est["lote"],)).fetchone()[0] == 0
    assert r.labor.ciclo_nuevo and r.labor.ciclo_estado == "en_preparacion"
    assert r.avisos == ["Ojo: el stock de Glifosato queda en -125 l."]
    with como(pool, est) as conn:
        g = lab.guardar_labor(conn, d)
    for l in (r.labor, g.labor):
        assert l.costos.costo_servicio_usd == Decimal("600.00")
        assert l.costos.costo_insumos_usd == Decimal("500.00")
        assert l.costos.costo_total_ha_usd == Decimal("22.00") and not l.costos.costo_incompleto
        assert l.insumos[0].cantidad_producto == Decimal("125.000")
        assert l.insumos[0].stock_despues == Decimal("-125.000")
    assert g.avisos == r.avisos
    assert admin.execute("select origen, creado_por from labor where id = %s",
                         (g.labor.id,)).fetchone() == ("panel", est["dueno"])


def test_una_carga_que_falla_no_deja_nada(pool, admin, est):
    """RNF-01: si un insumo falla, no queda ni la labor ni el ciclo."""
    prod = producto(pool, est)
    with pytest.raises(ErrorValidacion, match="se carga en l, no en kg"):
        with como(pool, est) as conn:
            lab.cargar_labor(conn, datos(est, insumos=[insumo(prod, unidad="kg")]))
    assert admin.execute("select count(*) from ciclo where lote_id = %s", (est["lote"],)).fetchone()[0] == 0


def test_aviso_de_dosis_rara(pool, est):
    """RB-29: más de 5 veces el promedio de lo usado con ese producto."""
    prod = producto(pool, est)
    with como(pool, est) as conn:
        lab.cargar_labor(conn, datos(est, insumos=[insumo(prod, "2")]))
        r = lab.revisar_labor(conn, datos(est, insumos=[insumo(prod, "20")]))
        normal = lab.revisar_labor(conn, datos(est, insumos=[insumo(prod, "3")]))
    assert "¿20 l/ha de Glifosato? Lo usado hasta ahora es 2 l/ha en promedio." in r.avisos
    assert not any("/ha de" in a for a in normal.avisos)


def test_insumo_del_catalogo_se_copia_al_cargar(pool, admin, est):
    cod = codigo_libre(admin, "herbicida")
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                        "values (%s, 'Paraquat cat', 'herbicida', 'l', 6) returning id", (cod,)).fetchone()[0]
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, insumos=[lab.preparar_insumo(0, None, cat, "l", "1")])).labor
    assert l.insumos[0].catalogo_id == cat and l.insumos[0].costo_usd == Decimal("300.00")


@pytest.mark.parametrize("kw, mensaje, campo, codigo", [
    ({"ha": "101"}, "El lote tiene 100 ha limpias en este ciclo y la labor dice 101 ha", "ha", "ha_de_mas"),
    ({"tipo": "pulverizacion_dron", "precio_ha_declarado": "9"}, "solo si la labor fue contratada", None, None),
    ({"tipo": "siembra"}, "Falta el cultivo de la siembra", "cultivo_id", None),
    ({"tipo": "otra"}, "lleva una descripción", None, None),
    ({"tipo": "inexistente"}, "Ese tipo de labor no existe", "tipo", None),
    ({"fecha": date(2026, 12, 5)}, "no puede ser futura", "fecha", None),
    ({"ha": "0"}, "más que cero", "ha", None),
    ({"tipo": "disco", "costo_declarado": "100"}, "solo si la labor fue contratada", None, None),
])
def test_reglas_de_la_labor(pool, est, kw, mensaje, campo, codigo):
    with pytest.raises(ErrorValidacion, match=mensaje) as e:
        with como(pool, est) as conn:
            lab.cargar_labor(conn, datos(est, **kw))
    assert (e.value.campo, e.value.codigo) == (campo, codigo)


def test_pulverizacion_contratada_con_equipo_ajeno_y_costo_real(pool, est):
    """RF-10, RN-11: contratada, se puede usar dron y cargar el costo real por ha."""
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "pulverizacion_dron", contratado=True,
                                          precio_ha_declarado="9")).labor
    assert l.costos.costo_servicio_usd == Decimal("450.00")
    assert (l.costo_real.importe, l.costo_real.por, l.costo_real.moneda) == (Decimal("9"), "ha", "USD")


@pytest.mark.parametrize("tipo", ["pulverizacion_dron", "pulverizacion_avion"])
def test_pulverizacion_con_un_equipo_que_no_es_propio(pool, est, tipo):
    """RN-11 (decidido el 15/12/2026): se carga sin marcarla contratada; el equipo queda en el tipo."""
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, tipo)).labor
    assert (l.tipo_labor, l.contratado) == (tipo, False)


def test_siembra_con_otro_ciclo_abierto(pool, admin, est):
    """RN-02: con un ciclo abierto de otro cultivo, la siembra se rechaza con otro_ciclo_abierto."""
    maiz = admin.execute("select id from cultivo where nombre = 'Maíz'").fetchone()[0]
    with como(pool, est) as conn:
        lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=maiz, fecha=date(2026, 11, 1)))
    with pytest.raises(ErrorValidacion, match="hay que cerrarlo antes de sembrar") as e:
        with como(pool, est) as conn:
            lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=soja(admin)))
    assert e.value.codigo == "otro_ciclo_abierto"


def test_carpida_por_ha_con_referencia_costo_dicho_o_incompleta(pool, est, dolar_actual):
    """RN-17, RF-27 (17/12/2026): la carpida va con el precio por ha de referencia o con el costo dicho, sin exigir
    "contratada" (RF-10 no aplica). Sin ninguno, costo incompleto con el aviso de las labores por ha."""
    dolar_actual(1000)
    with como(pool, est) as conn:
        sin = lab.revisar_labor(conn, datos(est, "carpida", ha="20"))
    assert sin.avisos == ["No hay precio de referencia para Carpida manual: la labor queda con costo incompleto hasta "
                          "que se cargue."]
    assert sin.labor.costeo == "por_ha" and sin.labor.costos.costo_incompleto
    valor(pool, est, "servicio_labor", "15", "carpida")
    with como(pool, est, "encargado") as conn:
        ref = lab.guardar_labor(conn, datos(est, "carpida", ha="20")).labor
        dicho = lab.guardar_labor(conn, datos(est, "carpida", ha="20", moneda="ARS", costo_declarado="400000")).labor
    with como(pool, est) as conn:
        ref, dicho = lab.obtener_labor(conn, ref.id), lab.obtener_labor(conn, dicho.id)
    assert (ref.costos.precio_servicio_ha_usd, ref.costos.costo_servicio_usd) == (Decimal("15"), Decimal("300.00"))
    assert dicho.costos.costo_servicio_usd == Decimal("400.00") and not dicho.contratado
    assert (dicho.costo_real.importe, dicho.costo_real.por, dicho.costo_real.moneda) == (Decimal("400000.00"),
                                                                                          "total", "ARS")
    assert ref.temporales is None and not ref.personal_propio


def test_otra_solo_con_costo_dicho(pool, est):
    with como(pool, est) as conn:
        sin = lab.revisar_labor(conn, datos(est, "otra", ha="5", descripcion="juntar palos"))
        con = lab.revisar_labor(conn, datos(est, "otra", ha="5", descripcion="juntar palos", costo_declarado="90"))
    assert sin.avisos == ["La labor queda con costo incompleto: falta el costo de lo que se hizo."]
    assert sin.labor.costeo == "costo_dicho"
    assert con.avisos == [] and con.labor.costos.costo_servicio_usd == Decimal("90.00")


def test_sin_valor_de_referencia_avisa_costo_incompleto(pool, est):
    with como(pool, est) as conn:
        r = lab.revisar_labor(conn, datos(est, "disco"))
    assert r.avisos == ["No hay precio de referencia para Disco desencontrado: la labor queda con costo incompleto "
                        "hasta que se cargue."]


def test_ya_no_se_cargan_temporales_ni_personal_propio():
    """La operación ya no los recibe (decisión del 17/12/2026); el panel y el bot los rechazan antes."""
    for kw in ({"temporales": None}, {"personal_propio": True}):
        with pytest.raises(TypeError):
            lab.preparar_labor(hoy=HOY, lote_id=None, tipo_labor="carpida", fecha=HOY, ha="1", **kw)
    assert not hasattr(lab, "preparar_temporales")


def test_una_carpida_vieja_con_temporales_se_lee_con_su_costo(pool, admin, est):
    """RN-10: el detalle de los temporales y el costo guardado siguen visibles, solo para leer."""
    with como(pool, est) as conn:
        ciclo = lab.guardar_labor(conn, datos(est, "disco", ha="10")).labor.ciclo_id
    vieja = labor_vieja_con_temporales(admin, est, ciclo, personas=3, dias=2, pago_dia=30000, tipo_cambio=1000)
    with como(pool, est) as conn:
        l = lab.obtener_labor(conn, vieja)
        listada = next(x for x in lab.listar_labores(conn, date(2026, 11, 1), HOY) if x.id == vieja)
    t = l.temporales
    assert (t.personas, t.dias, t.pago_dia, t.moneda, t.tipo_cambio, t.costo_usd) == (
        3, Decimal("2.00"), Decimal("30000.0000"), "ARS", Decimal("1000.0000"), Decimal("180.00"))
    assert l.costos.costo_servicio_usd == Decimal("180.00") and listada.temporales == t
    with como(pool, est, "encargado") as conn:                         # RB-18: sin importes
        t = lab.obtener_labor(conn, vieja).temporales
    assert (t.personas, t.pago_dia, t.costo_usd) == (3, None, None)
    valor(pool, est, "servicio_labor", "50", "carpida")                 # un valor nuevo no la toca
    with como(pool, est) as conn:
        assert lab.obtener_labor(conn, vieja).costos.costo_servicio_usd == Decimal("180.00")
        lab.anular_labor(conn, vieja, "prueba")                         # se anula como cualquier labor


def test_el_encargado_sin_costos_no_recibe_importes(pool, est):
    """RB-18: por defecto el encargado no ve costos."""
    prod = producto(pool, est)
    with como(pool, est, "encargado") as conn:
        l = lab.guardar_labor(conn, datos(est, insumos=[insumo(prod)])).labor
    assert l.costos is None and l.costo_real is None
    assert l.insumos[0].costo_usd is None and l.insumos[0].precio_unitario_usd is None


def test_listar_y_anular(pool, admin, est):
    """RN-09, RN-35, RF-13: anular devuelve el stock; el encargado anula solo lo suyo."""
    prod = producto(pool, est)
    with como(pool, est) as conn:
        del_dueno = lab.cargar_labor(conn, datos(est, insumos=[insumo(prod)]))
    with como(pool, est, "encargado") as conn:
        del_encargado = lab.cargar_labor(conn, datos(est, "disco", fecha=date(2026, 12, 3)))
        lista = lab.listar_labores(conn, date(2026, 12, 1), HOY)
    assert [l.id for l in lista] == [del_encargado, del_dueno]
    assert [l.puede_anular for l in lista] == [True, False]
    with pytest.raises(SinPermiso, match="Solo podés anular las labores que cargaste vos"):
        with como(pool, est, "encargado") as conn:
            lab.anular_labor(conn, del_dueno)
    with como(pool, est) as conn:
        lab.anular_labor(conn, del_dueno, "  ")
    assert admin.execute("select stock from stock_producto where producto_id = %s", (prod,)).fetchone()[0] == 0
    with pytest.raises(NoExiste):
        with como(pool, est) as conn:
            lab.anular_labor(conn, del_dueno)


def test_cerrar_lote(pool, est):
    """RF-34: cerrar el lote; no con fecha futura; una labor del ciclo cerrado no se anula."""
    with como(pool, est, "encargado") as conn:
        lab.cargar_labor(conn, datos(est, "rolo_picador", fecha=date(2026, 11, 28)))
        labor = lab.cargar_labor(conn, datos(est, "disco"))
    with pytest.raises(ErrorValidacion, match="La fecha de cierre no puede ser futura"):
        with como(pool, est, "encargado") as conn:
            lab.cerrar_lote(conn, est["lote"], date(2026, 12, 5), HOY)
    with pytest.raises(ErrorValidacion, match="tiene labores hasta el 02/12/2026") as e:
        with como(pool, est, "encargado") as conn:
            lab.cerrar_lote(conn, est["lote"], date(2026, 12, 1), HOY)
    assert e.value.campo == "fecha"
    with como(pool, est, "encargado") as conn:
        lab.cerrar_lote(conn, est["lote"], HOY, HOY)
        assert c.obtener_lote(conn, est["lote"]).ciclo is None
    with pytest.raises(ErrorValidacion) as e:
        with como(pool, est) as conn:
            lab.anular_labor(conn, labor)
    assert e.value.codigo == "ciclo_cerrado"
    with pytest.raises(ErrorValidacion, match="no tiene un ciclo abierto"):
        with como(pool, est) as conn:
            lab.cerrar_lote(conn, est["lote"], HOY, HOY)


def test_aislamiento_de_labores(pool, est, otro):
    """RNF-16: un establecimiento no carga en lotes ni con productos de otro, ni ve sus labores."""
    prod = producto(pool, est)
    with como(pool, est) as conn:
        labor = lab.cargar_labor(conn, datos(est, "disco"))
    with pytest.raises(NoExiste, match="El lote no existe") as e:
        with como(pool, otro) as conn:
            lab.cargar_labor(conn, datos(est, "disco"))
    assert e.value.campo == "lote_id"
    with pytest.raises(NoExiste, match="El producto no existe"):
        with como(pool, otro) as conn:
            lab.cargar_labor(conn, datos(otro, insumos=[insumo(prod)]))
    with como(pool, otro) as conn:
        assert lab.listar_labores(conn, date(2026, 1, 1), HOY) == []
    with pytest.raises(NoExiste):
        with como(pool, otro) as conn:
            lab.anular_labor(conn, labor)


def test_concepto_que_no_corresponde_al_tipo(pool, est):
    with pytest.raises(ErrorValidacion, match="va como pulverización"):
        valor(pool, est, "servicio_labor", "5", "pulverizacion_mosquito")


def test_aviso_de_precio_raro(pool, est):
    """RB-29: más de 5 veces arriba o abajo del promedio del producto."""
    prod = producto(pool, est, precio="5.3")
    with como(pool, est) as conn:
        assert p.avisos_precio(conn, prod, "250") == ["¿US$ 250,00 por litro? El promedio es US$ 5,30."]
        assert p.avisos_precio(conn, prod, "1") == ["¿US$ 1,00 por litro? El promedio es US$ 5,30."]
        assert p.avisos_precio(conn, prod, "20") == []
    sin = producto(pool, est, "Sin precio", precio=None)
    with como(pool, est) as conn:
        assert p.avisos_precio(conn, sin, "1000") == []


def test_los_valores_van_en_dolares(pool, est):
    for moneda in ("ARS", "EUR"):
        with pytest.raises(ErrorValidacion, match="Este valor va en US\\$") as e:
            valor(pool, est, "servicio_labor", "1000", "carpida", moneda)
        assert e.value.campo == "valores.0.moneda"
    valor(pool, est, "servicio_labor", "10", "carpida", "USD")



# Distancia entre surcos (pedido del 17/12/2026): opcional, solo en la siembra ---------------------------------------

@pytest.mark.parametrize("dicha, queda", [(None, None), ("", None), ("52", "52.0"), ("17,5", "17.5"),
                                          ("52.55", "52.6"), ("15", "15.0"), ("100", "100.0")])
def test_surcos_dato_opcional_con_un_decimal(admin, pool, est, dicha, queda):
    d = datos(est, "siembra", cultivo_id=soja(admin), distancia_surcos_cm=dicha)
    with como(pool, est) as conn:
        assert lab.revisar_labor(conn, d).labor.distancia_surcos_cm == (queda and Decimal(queda))
        l = lab.guardar_labor(conn, d).labor
        assert lab.obtener_labor(conn, l.id).distancia_surcos_cm == (queda and Decimal(queda))


@pytest.mark.parametrize("dicha", ["0", "-52", "0.52", "5.2", "14.99", "100.01", "520", "1e30"])
def test_surcos_valores_absurdos(admin, est, dicha):
    with pytest.raises(ErrorValidacion) as e:
        datos(est, "siembra", cultivo_id=soja(admin), distancia_surcos_cm=dicha)
    assert (str(e.value), e.value.campo) == ("La distancia entre surcos va de 15 a 100 cm.", "distancia_surcos_cm")


@pytest.mark.parametrize("dicha", ["cincuenta", "NaN", "Infinity", True])
def test_surcos_lo_que_no_es_un_numero(admin, est, dicha):
    with pytest.raises(ErrorValidacion, match="La distancia entre surcos tiene que ser un número.") as e:
        datos(est, "siembra", cultivo_id=soja(admin), distancia_surcos_cm=dicha)
    assert e.value.campo == "distancia_surcos_cm"


@pytest.mark.parametrize("tipo", ["fertilizacion", "pulverizacion_mosquito", "disco", "carpida"])
def test_surcos_fuera_de_la_siembra_se_rechaza(est, tipo):
    with pytest.raises(ErrorValidacion, match="se indica solo en la siembra") as e:
        datos(est, tipo, distancia_surcos_cm="52")
    assert e.value.campo == "distancia_surcos_cm"


def test_surcos_no_cambia_costos_ni_stock(admin, pool, est):
    valor(pool, est, "servicio_labor", "45", "siembra")
    semilla = producto(pool, est, "DM 46i20", "30", categoria="semilla", unidad="bolsa", cultivo_id=soja(admin),
                       kg_por_bolsa="40")
    with como(pool, est) as conn:
        sin, con = (lab.revisar_labor(conn, datos(est, "siembra", cultivo_id=soja(admin), distancia_surcos_cm=x,
                                                  insumos=[insumo(semilla, "70", "kg")])) for x in (None, "52"))
    assert con.labor.costos == sin.labor.costos and con.labor.costos.costo_total_usd > 0
    assert con.labor.insumos == sin.labor.insumos and con.avisos == sin.avisos


# Resiembra (pedido del 20/12/2026) -----------------------------------------------------------------------------------

def test_la_resiembra_se_nombra_asi_y_cuesta_como_una_siembra(admin, pool, est):
    valor(pool, est, "servicio_labor", "45", "siembra")
    with como(pool, est) as conn:
        lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=soja(admin), ha="100", fecha=date(2026, 11, 20)))
        x = lab.obtener_labor(conn, lab.cargar_labor(
            conn, datos(est, "siembra", cultivo_id=soja(admin), ha="20", resiembra=True)))
        lista = lab.listar_labores(conn, date(2026, 11, 1), HOY)
    assert (x.tipo_labor, x.tipo_labor_nombre, x.resiembra) == ("siembra", "Resiembra", True)
    assert x.costos.costo_servicio_usd == Decimal("900.00")
    assert sorted(y.tipo_labor_nombre for y in lista) == ["Resiembra", "Siembra"]


def test_el_precio_que_le_falta_a_una_resiembra_es_el_de_la_siembra(admin, pool, est):
    with como(pool, est) as conn:
        r = lab.revisar_labor(conn, datos(est, "siembra", cultivo_id=soja(admin), ha="20", resiembra=True))
    assert any(a.startswith("No hay precio de referencia para Siembra:") for a in r.avisos)


@pytest.mark.parametrize("tipo", ["disco", "fertilizacion", "pulverizacion_mosquito"])
def test_la_resiembra_solo_va_en_la_siembra(est, tipo):
    with pytest.raises(ErrorValidacion, match="La resiembra se indica solo en la siembra") as e:
        datos(est, tipo, resiembra=True)
    assert e.value.campo == "resiembra"


@pytest.mark.parametrize("tipo, concepto, precio", [("pulverizacion_selectiva", "pulverizacion", "4.5"),
                                                    ("rolo_desterronador", "servicio_labor", "7"),
                                                    ("disco", "servicio_labor", "25")])
def test_las_labores_del_20_12_se_costean_por_ha(pool, est, tipo, concepto, precio):
    valor(pool, est, concepto, precio, tipo)
    with como(pool, est) as conn:
        x = lab.obtener_labor(conn, lab.cargar_labor(conn, datos(est, tipo, ha="10")))
    assert (x.costos.costo_servicio_usd, x.costos.costo_incompleto) == (Decimal(precio) * 10, False)


# Productos para elegir de la lista (pedido del 20/12/2026) -------------------------------------------------------------

def test_productos_para_elegir_sin_repetir_repuestos_ni_lo_de_otro_establecimiento(pool, admin, est, otro):
    cat = admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
                        "values (%s, 'Zeta de catálogo', 'fungicida', 'l', 5) returning id",
                        (codigo_libre(admin, "fungicida"),)).fetchone()[0]
    producto(pool, est, "Propio Uno")
    producto(pool, otro, "Ajeno")
    with como(pool, est) as conn:
        antes = p.productos_para_elegir(conn)
        lab.cargar_labor(conn, datos(est, insumos=[insumo(None, catalogo_id=cat)]))
        despues = p.productos_para_elegir(conn)
    nombres = [x.nombre for x in antes]
    assert "Propio Uno" in nombres and "Ajeno" not in nombres
    assert all(x.categoria != "repuesto" for x in antes)
    assert [(x.categoria, x.nombre) for x in antes if x.catalogo_id == cat] == [("fungicida", "Zeta de catálogo")]
    zetas = [x for x in despues if x.nombre == "Zeta de catálogo"]
    assert len(zetas) == 1 and zetas[0].producto_id is not None      # el que ya es del establecimiento, una sola vez
