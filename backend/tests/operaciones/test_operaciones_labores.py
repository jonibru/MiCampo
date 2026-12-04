"""Operaciones de campos y lotes, valores de referencia, productos y labores.

RF-01, RF-03, RF-08 a RF-10, RF-13, RF-27, RF-34, RF-37; RN-02, RN-07, RN-10, RN-11, RN-12, RN-17, RN-29, RN-30,
RN-32, RN-34 a RN-36; RB-18, RB-29; RNF-01, RNF-16.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import codigo_libre, crear_establecimiento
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
    valor(pool, est, "pago_dia_temporal", "30", moneda="USD")
    with como(pool, est, "encargado") as conn:          # RB-18: el encargado ve los valores de referencia
        vig = v.valores_vigentes(conn, HOY)
    servicios = {t.codigo: x.valor for t, x in vig.servicios}
    assert servicios["siembra"] == Decimal("45") and servicios["pulverizacion_dron"] == Decimal("8.5")
    assert servicios["disco"] is None and "carpida" not in servicios
    t = vig.pago_dia_temporal
    assert (t.valor, t.moneda, t.valor_usd, t.tipo_cambio) == (30, "USD", 30, None)


def test_pago_por_dia_de_referencia_en_pesos_por_defecto(pool, est, dolar_hoy):
    """RN-01, RN-16: en pesos, la base guarda lo dicho y lo pasa a US$ con el tipo de cambio del día."""
    valor(pool, est, "pago_dia_temporal", "30000")
    with como(pool, est) as conn:
        t = v.valores_vigentes(conn, HOY).pago_dia_temporal
        l = lab.guardar_labor(conn, datos(est, "carpida", temporales=lab.preparar_temporales(2, "3"))).labor
    assert (t.valor, t.moneda, t.tipo_cambio, t.valor_usd) == (30000, "ARS", dolar_hoy, Decimal("25"))
    assert l.temporales.costo_usd == Decimal("150.00")         # 2 × 3 × 30.000 / 1200
    assert l.temporales.moneda == "USD" and l.temporales.pago_dia is None  # la labor no dijo nada en pesos


@pytest.mark.parametrize("concepto, val, tipo, error", [
    ("servicio_labor", "10", "carpida", "no tiene precio por ha"),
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
            v.cargar_valores(conn, [v.ValorNuevo("pago_dia_temporal", "5000")])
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
    ({"tipo": "pulverizacion_dron"}, "no tiene dron propio", "contratado", "equipo_no_propio"),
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


def test_siembra_con_otro_ciclo_abierto(pool, admin, est):
    """RN-02: con un ciclo abierto de otro cultivo, la siembra se rechaza con otro_ciclo_abierto."""
    maiz = admin.execute("select id from cultivo where nombre = 'Maíz'").fetchone()[0]
    with como(pool, est) as conn:
        lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=maiz, fecha=date(2026, 11, 1)))
    with pytest.raises(ErrorValidacion, match="hay que cerrarlo antes de sembrar") as e:
        with como(pool, est) as conn:
            lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=soja(admin)))
    assert e.value.codigo == "otro_ciclo_abierto"


def test_carpida_con_temporales_y_sin_forma_de_costeo(pool, est):
    """RN-17, RF-27: temporales con valores de referencia; sin nada, costo incompleto con aviso."""
    with como(pool, est) as conn:
        sin = lab.revisar_labor(conn, datos(est, "carpida"))
        sin_ref = lab.revisar_labor(conn, datos(est, "carpida", temporales=lab.preparar_temporales(3, "2")))
    assert sin.avisos == ["La labor queda con costo incompleto: no tiene temporales, costo ni personal propio."]
    assert "No hay pago por día de referencia" in sin_ref.avisos[0]
    valor(pool, est, "pago_dia_temporal", "32", moneda="USD")
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "carpida", temporales=lab.preparar_temporales(3, "2"))).labor
        propio = lab.guardar_labor(conn, datos(est, "carpida", personal_propio=True)).labor
    assert l.temporales.costo_usd == Decimal("192.00") and l.costos.costo_servicio_usd == Decimal("192.00")
    assert propio.costos.costo_servicio_usd == 0 and not propio.costos.costo_incompleto


def test_sin_valor_de_referencia_avisa_costo_incompleto(pool, est):
    with como(pool, est) as conn:
        r = lab.revisar_labor(conn, datos(est, "disco"))
    assert r.avisos == ["No hay precio de referencia para Disco: la labor queda con costo incompleto hasta que se "
                        "cargue."]


def test_temporales_y_costo_juntos_o_en_otra_labor(pool, est):
    with pytest.raises(ErrorValidacion, match="Va el costo o los temporales"):
        datos(est, "carpida", costo_declarado="5", temporales=lab.preparar_temporales(1, "1"))
    with pytest.raises(ErrorValidacion, match="Solo una carpida o una labor"):
        with como(pool, est) as conn:
            lab.cargar_labor(conn, datos(est, "disco", temporales=lab.preparar_temporales(1, "1")))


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


def test_temporales_en_pesos_se_guardan_en_dolares(pool, est, dolar_actual):
    """RN-01, RF-27: el pago por día dicho va en pesos por defecto; el costo, en US$ con el tipo de cambio actual.
    También se puede decir en US$."""
    dolar_actual(1000)
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "carpida",
                                          temporales=lab.preparar_temporales(2, "1", pago_dia="40000"))).labor
        u = lab.guardar_labor(conn, datos(est, "carpida",
                                          temporales=lab.preparar_temporales(2, "1", "30", "USD"))).labor
    t = l.temporales
    assert (t.pago_dia, t.moneda, t.tipo_cambio, t.costo_usd) == (Decimal("40000"), "ARS", Decimal("1000"),
                                                                   Decimal("80.00"))
    assert (u.temporales.pago_dia, u.temporales.moneda, u.temporales.costo_usd) == (Decimal("30"), "USD",
                                                                                     Decimal("60.00"))


def test_moneda_de_valores_y_temporales(pool, est):
    with pytest.raises(ErrorValidacion, match="Este valor va en US\\$") as e:
        valor(pool, est, "servicio_labor", "1000", "disco", "ARS")
    assert e.value.campo == "valores.0.moneda"
    with pytest.raises(ErrorValidacion, match="Elegí la moneda del valor"):
        valor(pool, est, "pago_dia_temporal", "10", moneda="EUR")
    with pytest.raises(ErrorValidacion, match="Elegí la moneda del pago") as e:
        lab.preparar_temporales(1, "1", "10", "EUR")
    assert e.value.campo == "temporales.moneda"
