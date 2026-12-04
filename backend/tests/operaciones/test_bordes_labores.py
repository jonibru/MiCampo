"""Casos borde de las operaciones de labores, productos, valores y campos (tester).

Prioridades: plata (costos, pesos, redondeos), aislamiento y permisos (RNF-16, RB-18), pérdida o duplicación de datos
(revisar sin escribir, anulación). Los que fallan por un error real van con xfail(strict=True) y el motivo.
"""
import re
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from db.helpers import codigo_libre, crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones import valores as v

HOY = date(2026, 12, 4)
# Palabras que delatan un mensaje técnico o en inglés que llegó a la persona.
_TECNICO = re.compile(r"\b(violates|constraint|null value|column|relation|syntax|overflow|division|numeric|"
                      r"invalid|error|exception|row|table|key|duplicate|permission|denied|psycopg|sql)\b", re.I)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()

@pytest.fixture
def catalogo(admin):
    """Crea productos del catálogo (global) y los desactiva al terminar, para no ensuciar otras búsquedas."""
    creados = []

    def crear(nombre, precio=6):
        cod = codigo_libre(admin, "herbicida")
        creados.append(admin.execute(
            "insert into catalogo_producto (codigo, nombre, categoria, unidad, precio_referencia_usd) "
            "values (%s, %s, 'herbicida', 'l', %s) returning id", (cod, f"{nombre} {cod}", precio)).fetchone()[0])
        return creados[-1]
    yield crear
    if creados:
        admin.execute("update catalogo_producto set activo = false where id = any(%s)", (creados,))


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Bordes labores")


@pytest.fixture
def otro(admin):
    return crear_establecimiento(admin, "Bordes otro")


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def cultivo(admin, nombre):
    return admin.execute("select id from cultivo where nombre = %s", (nombre,)).fetchone()[0]


def producto(pool, e, nombre="Glifosato", precio="4", **kw):
    with como(pool, e) as conn:
        return p.crear_producto(conn, nombre=nombre, categoria=kw.pop("categoria", "herbicida"),
                                unidad=kw.pop("unidad", "l"), precio_usd=precio, **kw)


def valor(pool, e, concepto, val, tipo=None):
    with como(pool, e) as conn:
        v.cargar_valores(conn, [v.ValorNuevo(concepto, val, tipo)])


def datos(e, tipo="pulverizacion_mosquito", ha="50", fecha=date(2026, 12, 2), insumos=(), **kw):
    return lab.preparar_labor(hoy=HOY, lote_id=e["lote"], tipo_labor=tipo, fecha=fecha, ha=ha,
                              insumos=list(insumos), **kw)


def insumo(producto_id=None, dosis="2", unidad="l", n=0, catalogo_id=None, cantidad=None):
    return lab.preparar_insumo(n, producto_id, catalogo_id, unidad, None if cantidad else dosis, cantidad)


def stock(admin, prod):
    return admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s "
                         "and anulada_en is null", (prod,)).fetchone()[0]


def huella_del_establecimiento(admin, est_id):
    """Cuántas filas tiene el establecimiento en cada tabla que toca una labor."""
    tablas = ("labor", "labor_insumo", "carpida", "ciclo", "producto", "movimiento_stock", "auditoria")
    return {t: admin.execute(f"select count(*) from {t} where establecimiento_id = %s", (est_id,)).fetchone()[0]
            for t in tablas}


def sin_texto_tecnico(mensaje: str):
    assert not _TECNICO.search(mensaje), mensaje
    assert mensaje[:1].isupper() and mensaje.endswith((".", "?")), mensaje


# Revisar no escribe nada (revisar_labor con punto de guardado) --------------------------------------------------

def test_revisar_no_deja_ninguna_fila_ni_auditoria(pool, admin, est, catalogo):
    """Revisión con ciclo nuevo, producto del catálogo copiado, temporales y stock: nada queda escrito."""
    cat = catalogo("Bordes cat")
    valor(pool, est, "pago_hora_temporal", "4")
    antes = huella_del_establecimiento(admin, est["est"])
    with como(pool, est) as conn:
        r = lab.revisar_labor(conn, datos(est, "carpida", insumos=[insumo(catalogo_id=cat)],
                                          temporales=lab.preparar_temporales(2, "1", "8")))
    assert r.labor.ciclo_nuevo and r.labor.insumos[0].catalogo_id == cat
    assert huella_del_establecimiento(admin, est["est"]) == antes


def test_revisar_y_despues_guardar_en_la_misma_transaccion(pool, admin, est, catalogo):
    """Lo que hace el bot: revisar y, tras el Sí, guardar. Un solo ciclo, una sola copia del producto."""
    cat = catalogo("Bordes cat 2")
    d = datos(est, insumos=[insumo(catalogo_id=cat)])
    with como(pool, est) as conn:
        r1 = lab.revisar_labor(conn, d)
        r2 = lab.revisar_labor(conn, d)
        g = lab.guardar_labor(conn, d)
    assert r1.labor.ciclo_nuevo and r2.labor.ciclo_nuevo and g.labor.ciclo_nuevo
    assert r1.labor.costos == r2.labor.costos == g.labor.costos
    assert r1.avisos == g.avisos
    assert admin.execute("select count(*) from ciclo where lote_id = %s", (est["lote"],)).fetchone()[0] == 1
    assert admin.execute("select count(*) from producto where establecimiento_id = %s and catalogo_id = %s",
                         (est["est"], cat)).fetchone()[0] == 1


def test_una_revision_rechazada_no_rompe_la_transaccion(pool, est):
    """Si la base rechaza la revisión (segundo insumo inválido), la transacción sigue usable para otra carga."""
    prod = producto(pool, est)
    malo = datos(est, insumos=[insumo(prod), insumo(prod, unidad="kg", n=1)])
    with como(pool, est) as conn:
        with pytest.raises(ErrorValidacion, match="se carga en l, no en kg"):
            lab.revisar_labor(conn, malo)
        g = lab.guardar_labor(conn, datos(est, insumos=[insumo(prod)]))
    assert g.labor.insumos[0].stock_despues == Decimal("-100.000")
    assert g.labor.ciclo_nuevo


def test_revisar_no_deja_trabado_el_lote_para_otra_transaccion(pool, est):
    """La revisión toma el lote con FOR UPDATE dentro del punto de guardado: al deshacerlo, se suelta."""
    with como(pool, est) as a:
        lab.revisar_labor(a, datos(est, "disco"))
        with como(pool, est, "encargado") as b:
            b.execute("set local lock_timeout = '2s'")
            l = lab.guardar_labor(b, datos(est, "disco")).labor
    assert l.ciclo_nuevo


# Plata: semillas, pesos, total vs por ha, temporales --------------------------------------------------------------

def test_semilla_en_kg_se_pasa_a_bolsas_y_se_devuelve_al_anular(pool, admin, est):
    """RN-13: 80 kg/ha × 50 ha = 4000 kg = 100 bolsas de 40 kg a US$ 30 = US$ 3000. Anular devuelve el stock y
    deja el ciclo en preparación (RN-02)."""
    soja = cultivo(admin, "Soja")
    sem = producto(pool, est, "Semilla bordes", precio="30", categoria="semilla", unidad="bolsa", cultivo_id=soja,
                   kg_por_bolsa="40")
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "siembra", cultivo_id=soja,
                                          insumos=[insumo(sem, "80", "kg")])).labor
    i = l.insumos[0]
    assert (i.dosis_ha, i.unidad, i.cantidad_producto, i.costo_usd) == (Decimal("80"), "kg", Decimal("100"),
                                                                        Decimal("3000.00"))
    assert stock(admin, sem) == Decimal("-100")
    assert l.ciclo_estado == "abierto" and l.cultivo == "Soja"
    with como(pool, est) as conn:
        lab.anular_labor(conn, l.id, "otro lote")
        lote = c.obtener_lote(conn, est["lote"])
    assert stock(admin, sem) == 0
    assert (lote.ciclo.estado, lote.ciclo.cultivo_id) == ("en_preparacion", None)


def test_semilla_en_semillas_por_ha(pool, admin, est):
    """RN-13: maíz a 80.000 semillas/ha, 80.000 semillas por bolsa → 1 bolsa/ha."""
    maiz = cultivo(admin, "Maíz")
    sem = producto(pool, est, "Maíz bordes", precio="200", categoria="semilla", unidad="bolsa", cultivo_id=maiz,
                   kg_por_bolsa="20", semillas_por_bolsa="80000")
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "siembra", cultivo_id=maiz,
                                          insumos=[insumo(sem, "80000", "semilla")])).labor
    assert l.insumos[0].cantidad_producto == Decimal("50") and l.insumos[0].costo_usd == Decimal("10000.00")


def test_semilla_con_peso_raro_redondea_a_3_decimales(pool, admin, est):
    soja = cultivo(admin, "Soja")
    sem = producto(pool, est, "Semilla rara", precio="7", categoria="semilla", unidad="bolsa", cultivo_id=soja,
                   kg_por_bolsa="33.33")
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "siembra", cultivo_id=soja,
                                          insumos=[insumo(sem, unidad="kg", cantidad="1000")])).labor
    i = l.insumos[0]
    assert i.cantidad_producto == Decimal("30.003")            # 1000 / 33,33
    assert i.dosis_ha == Decimal("20.0000")                    # en kg, como se cargó
    assert i.costo_usd == Decimal("210.02")                    # 30,003 × 7
    assert stock(admin, sem) == Decimal("-30.003")


def test_dos_siembras_anular_una_deja_el_ciclo_abierto(pool, admin, est):
    soja = cultivo(admin, "Soja")
    with como(pool, est) as conn:
        a = lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=soja, ha="30", fecha=date(2026, 12, 1)))
        lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=soja, ha="20"))
        lab.anular_labor(conn, a)
        assert c.obtener_lote(conn, est["lote"]).ciclo.estado == "abierto"


@pytest.mark.parametrize("real, servicio, total_ha, precio_ha", [
    ({"precio_ha_declarado": "1200", "tipo_cambio": "1000"}, Decimal("60.00"), Decimal("1.20"), Decimal("1.2")),
    ({"costo_declarado": "60000", "tipo_cambio": "1200"}, Decimal("50.00"), Decimal("1.00"), None),
    ({"costo_declarado": "100", "moneda": "USD"}, Decimal("100.00"), Decimal("2.00"), None),
    ({"precio_ha_declarado": "0.3333", "moneda": "USD"}, Decimal("16.67"), Decimal("0.33"), Decimal("0.3333")),
])
def test_costo_real_en_pesos_y_dolares(pool, est, real, servicio, total_ha, precio_ha):
    """RN-01 y RF-10: costo real contratado, por ha o total, en pesos con tipo de cambio manual."""
    real = {"moneda": "ARS", **real}
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "disco", contratado=True, **real)).labor
    assert l.costos.costo_servicio_usd == servicio and l.costos.costo_total_ha_usd == total_ha
    assert l.costos.precio_servicio_ha_usd == precio_ha
    assert l.costo_real.moneda == real["moneda"]
    importe = real.get("precio_ha_declarado") or real.get("costo_declarado")
    assert l.costo_real.importe == Decimal(importe)
    if real["moneda"] == "ARS":
        assert l.costo_real.tipo_cambio == Decimal(real["tipo_cambio"])


def test_costo_total_que_no_divide_exacto(pool, est):
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "disco", ha="3", contratado=True, costo_declarado="100")).labor
    assert (l.costos.costo_total_usd, l.costos.costo_total_ha_usd) == (Decimal("100.00"), Decimal("33.33"))


def test_pesos_con_tipo_de_cambio_automatico(pool, admin, est):
    """RN-01: sin tipo de cambio dicho, el vigente a la fecha de la labor, con su fuente."""
    tc = admin.execute("insert into tipo_cambio (fecha_hora, valor, fuente) values "
                       "('2026-12-01 15:00-03', 1250, 'automatico') returning id").fetchone()[0]
    try:
        with como(pool, est) as conn:
            l = lab.guardar_labor(conn, datos(est, "disco", contratado=True, moneda="ARS",
                                              costo_declarado="125000")).labor
        assert l.costos.costo_servicio_usd == Decimal("100.00") and l.costo_real.tipo_cambio == Decimal("1250")
        assert admin.execute("select tipo_cambio_fuente from labor where id = %s", (l.id,)).fetchone()[0] == \
            "automatico"
    finally:
        admin.execute("delete from tipo_cambio where id = %s", (tc,))


@pytest.mark.xfail(strict=True, reason="BUG: el mensaje de la base no dice ': cargalo en la labor.' como el contrato")
def test_pesos_sin_tipo_de_cambio_mensaje_del_contrato(pool, est):
    with pytest.raises(ErrorValidacion) as e:
        with como(pool, est) as conn:
            lab.cargar_labor(conn, datos(est, "disco", contratado=True, moneda="ARS", costo_declarado="1000",
                                         fecha=date(1999, 3, 2)))
    assert str(e.value) == "No hay tipo de cambio cargado para el 02/03/1999: cargalo en la labor."


def test_carpida_temporales_con_valores_dichos_y_pago_cero(pool, est):
    """RN-17: personas × días × horas × pago. Con pago 0 el costo es 0 y no queda incompleto."""
    with como(pool, est) as conn:
        l = lab.guardar_labor(conn, datos(est, "carpida", temporales=lab.preparar_temporales(3, "2,5", "7.5",
                                                                                              "3.3333"))).labor
        cero = lab.guardar_labor(conn, datos(est, "carpida",
                                             temporales=lab.preparar_temporales(1, "1", "8", "0"))).labor
    assert l.temporales.costo_usd == Decimal("187.50")         # 3 × 2,5 × 7,5 × 3,3333 = 187,498…
    assert l.costos.costo_total_usd == Decimal("187.50") and not l.costos.costo_incompleto
    assert cero.costos.costo_total_usd == 0 and not cero.costos.costo_incompleto


def test_valor_de_referencia_cargado_hoy_completa_la_carpida_de_ayer(pool, est):
    """RN-10 (excepción): la labor de ayer sin pago por hora toma el valor que se carga hoy."""
    with como(pool, est) as conn:
        labor = lab.cargar_labor(conn, datos(est, "carpida", fecha=date(2026, 12, 3),
                                             temporales=lab.preparar_temporales(2, "1", "8")))
    valor(pool, est, "pago_hora_temporal", "5")
    with como(pool, est) as conn:
        l = lab.obtener_labor(conn, labor)
    assert l.temporales.costo_usd == Decimal("80.00") and not l.costos.costo_incompleto
    valor(pool, est, "pago_hora_temporal", "50")                # un cambio posterior no altera lo fijado
    with como(pool, est) as conn:
        assert lab.obtener_labor(conn, labor).costos.costo_total_usd == Decimal("80.00")


def test_dos_valores_del_mismo_concepto_en_un_pedido_rige_el_ultimo(pool, est):
    with como(pool, est) as conn:
        v.cargar_valores(conn, [v.ValorNuevo("servicio_labor", "10", "disco"),
                                v.ValorNuevo("servicio_labor", "12", "disco")])
        l = lab.guardar_labor(conn, datos(est, "disco")).labor
    assert l.costos.precio_servicio_ha_usd == Decimal("12")


# Números extremos: nada tiene que reventar con un error de la base sin traducir -----------------------------------

def _carga_controlada(pool, e, **kw):
    """Corre una carga y devuelve el ErrorValidacion; cualquier otro error (psycopg) hace fallar el test."""
    with pytest.raises(ErrorValidacion) as err:
        with como(pool, e) as conn:
            lab.guardar_labor(conn, datos(e, **kw))
    sin_texto_tecnico(str(err.value))
    return err.value


@pytest.mark.parametrize("tc", ["0.00001", "1e-1001"])
def test_tipo_de_cambio_casi_cero(pool, est, tc):
    """Se redondea a 0 en numeric(14,4): la base lo rechaza con un mensaje claro (no divide por cero)."""
    e = _carga_controlada(pool, est, tipo="disco", contratado=True, moneda="ARS", precio_ha_declarado="100",
                          tipo_cambio=tc)
    assert str(e) == "El tipo de cambio tiene que ser mayor que cero."


@pytest.mark.xfail(strict=True, reason="BUG (menor): el rechazo de la base por tipo de cambio que redondea a 0 llega "
                                       "sin campo; el panel no puede marcar costo_real.tipo_cambio")
def test_tipo_de_cambio_casi_cero_marca_el_campo(pool, est):
    e = _carga_controlada(pool, est, tipo="disco", contratado=True, moneda="ARS", precio_ha_declarado="100",
                          tipo_cambio="0.00001")
    assert e.campo == "costo_real.tipo_cambio"


@pytest.mark.xfail(strict=True, reason="BUG (menor): días de temporales que redondean a 0 (\"0.001\") dan "
                                       "'Algún dato no es válido.' sin campo")
def test_dias_que_redondean_a_cero(pool, est):
    e = _carga_controlada(pool, est, tipo="carpida", temporales=lab.preparar_temporales(1, "0.001"))
    assert e.campo == "temporales.dias" and str(e) != "Algún dato no es válido."


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: precio por ha en pesos con tipo de cambio chico desborda precio_servicio_ha_usd "
                          "numeric(14,4) (error 500)")
def test_precio_en_pesos_que_desborda_en_dolares(pool, est):
    _carga_controlada(pool, est, tipo="disco", contratado=True, moneda="ARS", precio_ha_declarado="9999999999",
                      tipo_cambio="0.5")


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: dosis aceptada (<= 9.999.999.999) × ha desborda cantidad_producto numeric(14,3) "
                          "(error 500)")
def test_dosis_gigante(pool, est):
    prod = producto(pool, est)
    _carga_controlada(pool, est, insumos=[insumo(prod, "9999999999")])


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: temporales aceptados (100.000 personas, 9999 días, pago grande) desbordan "
                          "carpida.costo_usd numeric(16,2) (error 500)")
def test_temporales_gigantes(pool, est):
    _carga_controlada(pool, est, tipo="carpida",
                      temporales=lab.preparar_temporales(100000, "9999", "24", "9999999999"))


@pytest.mark.parametrize("campo, texto", [("ha", "1e-1001"), ("ha", "0.004"), ("ha", "-0"), ("ha", "NaN"),
                                          ("ha", "sNaN"), ("ha", "Infinity"), ("ha", "1e400"), ("ha", "1,2,3"),
                                          ("ha", "   "), ("ha", "1.5e1"), ("ha", "10000000000")])
def test_ha_raras(est, campo, texto):
    try:
        d = datos(est, ha=texto)
    except ErrorValidacion as e:
        sin_texto_tecnico(str(e))
        assert e.campo == "ha"
    else:                                                       # 1.5e1 = 15: válido
        assert d.ha == Decimal("15.00")


def test_dosis_con_exponente_minimo(pool, est):
    prod = producto(pool, est)
    e = _carga_controlada(pool, est, insumos=[insumo(prod, "1e-1001")])
    assert str(e) == "La cantidad es demasiado chica."


def test_dosis_que_redondea_a_cero(pool, est):
    prod = producto(pool, est)
    e = _carga_controlada(pool, est, insumos=[insumo(prod, "0.00001")])
    assert e.codigo is None


# RB-18: el encargado sin costos no recibe importes; con costos, sí -----------------------------------------------

def _todo_con_costos(pool, admin, e):
    prod = producto(pool, e, precio="4")
    valor(pool, e, "pulverizacion", "10", "pulverizacion_mosquito")
    return prod


def test_encargado_sin_costos_en_revisar_guardar_listar_y_temporales(pool, admin, est):
    prod = _todo_con_costos(pool, admin, est)
    with como(pool, est, "encargado") as conn:
        r = lab.revisar_labor(conn, datos(est, insumos=[insumo(prod)]))
        g = lab.guardar_labor(conn, datos(est, "disco", contratado=True, costo_declarado="100")).labor
        t = lab.guardar_labor(conn, datos(est, "carpida", temporales=lab.preparar_temporales(1, "1", "8", "9"))).labor
        lista = lab.listar_labores(conn, date(2026, 1, 1), HOY)
        busq = p.buscar_productos(conn, "glifosato")
    for l in [r.labor, g, t, *lista]:
        assert l.costos is None and l.costo_real is None
        assert all(i.costo_usd is None and i.precio_unitario_usd is None for i in l.insumos)
        if l.temporales:
            assert l.temporales.pago_hora is None and l.temporales.costo_usd is None
    assert busq and all(b.precio_usd is None for b in busq)
    assert not any("US$" in a or "$" in a for a in r.avisos)


def test_encargado_con_costos_los_ve(pool, admin, est):
    prod = _todo_con_costos(pool, admin, est)
    admin.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (est["est"],))
    with como(pool, est, "encargado") as conn:
        r = lab.revisar_labor(conn, datos(est, insumos=[insumo(prod)]))
        t = lab.guardar_labor(conn, datos(est, "carpida", temporales=lab.preparar_temporales(1, "1", "8", "9"))).labor
        busq = p.buscar_productos(conn, "glifosato")
    assert r.labor.costos.costo_total_usd == Decimal("900.00")
    assert r.labor.insumos[0].precio_unitario_usd == Decimal("4")
    assert t.temporales.pago_hora == Decimal("9") and t.temporales.costo_usd == Decimal("72.00")
    assert busq[0].precio_usd == Decimal("4")


# RNF-16: aislamiento ----------------------------------------------------------------------------------------------

def test_no_se_usa_el_producto_ni_se_fija_el_precio_de_otro(pool, admin, est, otro):
    ajeno = producto(pool, otro, "Ajeno pendiente", precio=None)
    with pytest.raises(NoExiste):
        with como(pool, est) as conn:
            p.fijar_precio_pendiente(conn, ajeno, "1")
    with como(pool, est) as conn:
        assert all(r.producto_id != ajeno for r in p.buscar_productos(conn, "Ajeno pendiente"))
    with pytest.raises(NoExiste, match="El lote no existe"):
        with como(pool, est) as conn:
            lab.cerrar_lote(conn, otro["lote"], HOY, HOY)
    assert admin.execute("select precio_promedio_usd from producto where id = %s", (ajeno,)).fetchone()[0] is None


def test_valores_de_referencia_no_cruzan(pool, est, otro):
    valor(pool, otro, "servicio_labor", "99", "disco")
    with como(pool, est) as conn:
        assert {t.codigo: x.valor for t, x in v.valores_vigentes(conn, HOY).servicios}["disco"] is None
        l = lab.guardar_labor(conn, datos(est, "disco")).labor
    assert l.costos.costo_incompleto and l.costos.precio_servicio_ha_usd is None


def test_dosis_rara_no_mira_otro_establecimiento(pool, admin, est, otro, catalogo):
    """RB-29: el promedio es de los productos del establecimiento (el del catálogo copiado es otro id)."""
    cat = catalogo("Bordes rara")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=otro["lote"], tipo_labor="disco",
                                                  fecha=date(2026, 12, 2), ha="50",
                                                  insumos=[insumo(catalogo_id=cat, dosis="1")]))
    with como(pool, est) as conn:
        r = lab.revisar_labor(conn, datos(est, "disco", insumos=[insumo(catalogo_id=cat, dosis="50")]))
    assert not any("/ha de" in a for a in r.avisos)


# Permisos ---------------------------------------------------------------------------------------------------------

def test_encargado_no_fija_precio_y_el_mensaje_es_el_del_contrato(pool, est):
    prod = producto(pool, est, "Pendiente bordes", precio=None)
    with pytest.raises(SinPermiso) as e:
        with como(pool, est, "encargado") as conn:
            p.fijar_precio_pendiente(conn, prod, "3")
    assert str(e.value).startswith("Solo el dueño puede fijar el precio de un producto")


@pytest.mark.xfail(strict=True, reason="BUG: los mensajes de SinPermiso que vienen de la base no llevan punto final "
                                       "(contrato: 'Solo el dueño puede fijar el precio de un producto.')")
def test_mensaje_de_sin_permiso_con_punto_final(pool, est):
    prod = producto(pool, est, "Pendiente punto", precio=None)
    with pytest.raises(SinPermiso) as e:
        with como(pool, est, "encargado") as conn:
            p.fijar_precio_pendiente(conn, prod, "3")
    assert str(e.value) == "Solo el dueño puede fijar el precio de un producto."


def test_encargado_no_anula_lo_del_dueno_aunque_sea_su_siembra(pool, admin, est):
    soja = cultivo(admin, "Soja")
    with como(pool, est) as conn:
        labor = lab.cargar_labor(conn, datos(est, "siembra", cultivo_id=soja))
    with pytest.raises(SinPermiso):
        with como(pool, est, "encargado") as conn:
            lab.anular_labor(conn, labor)
    with como(pool, est) as conn:
        assert c.obtener_lote(conn, est["lote"]).ciclo.estado == "abierto"


# Productos y lotes: números que la columna no admite --------------------------------------------------------------

@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: precio_usd sin máximo desborda producto.precio_inicial_usd numeric(14,4) (500)")
def test_producto_con_precio_gigante(pool, est):
    with pytest.raises(ErrorValidacion):
        producto(pool, est, "Precio gigante", precio="1e20")


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: kg_por_bolsa sin máximo desborda numeric(8,2) (500)")
def test_semilla_con_kg_por_bolsa_gigante(pool, admin, est):
    with pytest.raises(ErrorValidacion):
        producto(pool, est, "Kg gigante", precio="1", categoria="semilla", unidad="bolsa",
                 cultivo_id=cultivo(admin, "Soja"), kg_por_bolsa="1000000")


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: semillas_por_bolsa sin máximo desborda integer (500)")
def test_semilla_con_semillas_por_bolsa_gigante(pool, admin, est):
    with pytest.raises(ErrorValidacion):
        producto(pool, est, "Semillas gigante", precio="1", categoria="semilla", unidad="bolsa",
                 cultivo_id=cultivo(admin, "Maíz"), kg_por_bolsa="20", semillas_por_bolsa="3000000000")


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: fijar_precio_pendiente sin máximo desborda numeric(14,4) (500)")
def test_fijar_precio_pendiente_gigante(pool, est):
    prod = producto(pool, est, "Pendiente gigante", precio=None)
    with pytest.raises(ErrorValidacion):
        with como(pool, est) as conn:
            p.fijar_precio_pendiente(conn, prod, "1e20")


@pytest.mark.xfail(strict=True, raises=psycopg.errors.NumericValueOutOfRange,
                   reason="BUG: ha limpias + ha de monte al máximo desbordan lote.ha_totales numeric(12,2) (500)")
def test_lote_con_ha_totales_que_desbordan(pool, est):
    with pytest.raises(ErrorValidacion):
        with como(pool, est) as conn:
            c.crear_lote(conn, est["campo"], "Enorme", "9999999999.99", "9999999999.99")


def test_kg_por_bolsa_que_redondea_a_cero(pool, admin, est):
    with pytest.raises(ErrorValidacion) as e:
        producto(pool, est, "Kg cero", precio="1", categoria="semilla", unidad="bolsa",
                 cultivo_id=cultivo(admin, "Soja"), kg_por_bolsa="0.001")
    sin_texto_tecnico(str(e.value))


@pytest.mark.xfail(strict=True, reason="BUG: app.buscar_productos no tiene umbral de similitud: un texto que no se "
                                       "parece a nada devuelve igual los primeros productos (similitud 0)")
def test_buscar_un_texto_que_no_se_parece_a_nada(pool, est):
    producto(pool, est, "Glifosato")
    with como(pool, est) as conn:
        assert p.buscar_productos(conn, "qwxz") == []
