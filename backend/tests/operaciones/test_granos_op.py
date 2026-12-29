"""Cosecha y granos: cargar, repartir, vender, vaciar, anular, rinde y margen (RF-14, RF-16, RF-30, RN-20, RN-32, RN-33)."""
import random
import uuid
from datetime import date, timedelta
from decimal import Decimal as D
from fractions import Fraction

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones import campos as c
from micampo.operaciones import granos as g
from micampo.operaciones import historial as h
from micampo.operaciones import silobolsas as s

HOY = date(2026, 12, 28)
SIEMBRA = date(2026, 8, 10)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


def sembrar(admin, e, lote, cultivo="girasol", ha=100, inicio=SIEMBRA, anio=2026):
    return admin.execute(
        "insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, estado) "
        "values (%s, %s, %s, %s, %s, %s, 'abierto') returning id", (e["est"], lote, e[cultivo], anio, ha, inicio)).fetchone()[0]


@pytest.fixture
def est(admin, pool):
    e = crear_establecimiento(admin, "Granos op")
    e |= {n.lower(): i for i, n in admin.execute("select id, nombre from cultivo").fetchall()}
    with como(pool, e) as conn:
        e["lote2"] = c.crear_lote(conn, e["campo"], "Lote 2", "50")
        e["sin_sembrar"] = c.crear_lote(conn, e["campo"], "Lote 3", "50")
    e["ciclo"], e["ciclo2"] = sembrar(admin, e, e["lote"]), sembrar(admin, e, e["lote2"], ha=50)
    return e


def cosechar(conn, e, toneladas, destino="bolson", ciclo="ciclo", dia=20, **kw):
    if destino == "bolson" and "silobolsa_id" not in kw:
        kw.setdefault("nombre_nueva", "Casa-01")
    return g.cargar_cosecha(conn, g.preparar_cosecha(hoy=HOY, fecha=date(2026, 12, dia), ciclo_id=e[ciclo], toneladas=toneladas,
                                                     destino=destino, **kw))


def bolsa(conn, nombre="Casa-01"):
    return conn.execute("select id from silobolsa where nombre = %s and anulada_en is null", (nombre,)).fetchone()[0]


def sacar(conn, tipo, toneladas=None, dia=22, **kw):
    return g.cargar_salida(conn, g.preparar_salida(hoy=HOY, tipo=tipo, fecha=date(2026, 12, dia), toneladas=toneladas, **kw))


def referencias(admin, e, precio=400, flete=50, cosecha=60, modo="propio", kg_ha=None, pct=None):
    for concepto, valor in (("precio_grano", precio), ("flete_comision", flete)):
        admin.execute("insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor, vigente_desde, "
                      "creado_por) values (%s, %s, %s, 2026, %s, '2026-08-01', %s)", (e["est"], concepto, e["girasol"], valor, e["dueno"]))
    admin.execute("insert into referencia_cultivo (establecimiento_id, cultivo_id, rinde_malo, rinde_normal, rinde_bueno, "
                  "cosecha_usd_ha, gasto_total_usd_ha, vigente_desde, creado_por) values (%s, %s, 1300, 1900, 2500, %s, 300, "
                  "'2026-08-01', %s)", (e["est"], e["girasol"], cosecha, e["dueno"]))
    admin.execute("insert into alquiler_campo (establecimiento_id, campo_id, campana_anio, modo, kg_ha, pct, cultivo_id, creado_por) "
                  "values (%s, %s, 2026, %s, %s, %s, %s, %s)",
                  (e["est"], e["campo"], modo, kg_ha, pct, e["girasol"] if kg_ha else None, e["dueno"]))


# Cargar ---------------------------------------------------------------------------------------------------------------

def test_una_cosecha_a_tres_lugares(pool, est):
    """246 t: 180 a una silobolsa, 36 a la Unión Agrícola y 30 vendidas derecho del lote."""
    with como(pool, est, "encargado") as conn:
        acopio = g.acopio_por_nombre(conn, "Unión Agrícola")
        cosechar(conn, est, "180", humedad="10,5")
        cosechar(conn, est, "36", "acopio", acopio_id=acopio)
        cosechar(conn, est, "30", "directa", precio="350", comprador="Cargill")
        r, granos = g.resultado_ciclo(conn, est["ciclo"]), g.listar_granos(conn)
    assert (r.kg, r.rinde, r.vendido, r.guardado, r.margen, r.precio_promedio_t) == (246000, 2460, 30000, 216000, None, None)
    assert [(b.nombre, b.kg, [(x.lote, x.kg) for x in b.lotes]) for b in granos.silobolsas] == [
        ("Casa-01", 180000, [("Lote 1", 180000)])]
    assert [(a.acopio, a.cultivo, a.kg) for a in granos.acopios] == [("Unión Agrícola", "Girasol", 36000)]
    assert granos.sin_precio == []


def test_la_primera_cosecha_de_la_conexion_puede_ir_al_acopio(app_url, est):
    """Sin embolsar no hay precio de embolsado que buscar, y la base no tiene que pedirlo."""
    nueva = crear_pool(app_url)
    with como(nueva, est) as conn:
        cosechar(conn, est, "50", "acopio", acopio_id=g.acopio_por_nombre(conn, "Unión Agrícola"))
        assert g.rindes(conn, [est["ciclo"]])[est["ciclo"]][0] == 50000
    nueva.close()


def test_el_acopio_no_se_repite(pool, est):
    with como(pool, est) as conn:
        assert g.acopio_por_nombre(conn, "Unión Agrícola") == g.acopio_por_nombre(conn, " union  agricola ")
        assert [a.nombre for a in g.listar_acopios(conn)] == ["Unión Agrícola"]


def test_una_bolsa_de_varios_dias_y_dos_lotes_se_vende_en_proporcion(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "60")
        b = bolsa(conn)
        cosechar(conn, est, "40", ciclo="ciclo2", dia=21, silobolsa_id=b)
        sacar(conn, "venta", "50", silobolsa_id=b)
        uno, dos = g.resultado_ciclo(conn, est["ciclo"]), g.resultado_ciclo(conn, est["ciclo2"])
        granos = g.listar_granos(conn)
    assert (uno.vendido, uno.guardado, uno.rinde) == (30000, 30000, 600)
    assert (dos.vendido, dos.guardado, dos.rinde) == (20000, 20000, 800)
    assert [(x.lote, x.kg) for x in granos.silobolsas[0].lotes] == [("Lote 1", 30000), ("Lote 2", 20000)]
    assert [(x.de, x.kg, x.condicion) for x in granos.sin_precio] == [("Casa-01", 50000, 1)]


def test_una_carga_atrasada_cambia_el_reparto(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "60")
        sacar(conn, "venta", "50", silobolsa_id=bolsa(conn))
        cosechar(conn, est, "40", ciclo="ciclo2", dia=21, silobolsa_id=bolsa(conn))      # se cargó después de la venta
        assert g.resultado_ciclo(conn, est["ciclo2"]).vendido == 20000


def test_vaciar_saca_lo_que_sobra_y_no_toca_el_rinde(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        b = bolsa(conn)
        sacar(conn, "venta", "97", silobolsa_id=b)
        v = sacar(conn, "vaciado", silobolsa_id=b, dia=23)
        r = g.resultado_ciclo(conn, est["ciclo"])
        assert (r.rinde, r.guardado, r.vendido) == (1000, 0, 97000)
        assert g.obtener_movimiento(conn, v).kg == 3000
        assert g.listar_granos(conn).silobolsas == [] and s.listar_silobolsas(conn) == []
        assert s.obtener_silobolsa(conn, b).kg == 0
        for error, llamada in (("silobolsa_vacia", lambda: sacar(conn, "venta", "1", silobolsa_id=b, dia=24)),
                               ("silobolsa_vacia", lambda: sacar(conn, "vaciado", silobolsa_id=b, dia=23))):
            with pytest.raises(ErrorValidacion) as e, conn.transaction():
                llamada()
            assert e.value.codigo == error
        sacar(conn, "venta", "1", silobolsa_id=b, dia=23)       # una salida que faltaba anotar, de antes de vaciarla
        assert g.listar_granos(conn).silobolsas == []


def test_sale_mas_de_lo_que_hay_queda_en_negativo(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        sacar(conn, "venta", "103", silobolsa_id=bolsa(conn))
        assert g.listar_granos(conn).silobolsas[0].kg == -3000
        assert g.resultado_ciclo(conn, est["ciclo"]).kg == 100000


def test_envio_y_venta_desde_el_acopio_siguen_al_lote(pool, est):
    with como(pool, est) as conn:
        a = g.acopio_por_nombre(conn, "Unión Agrícola")
        cosechar(conn, est, "100")
        sacar(conn, "envio", "60", silobolsa_id=bolsa(conn), acopio_destino_id=a, camiones=2)
        sacar(conn, "venta", "20", acopio_id=a, cultivo_id=est["girasol"], precio="300", condicion=2, dia=23)
        r, granos = g.resultado_ciclo(conn, est["ciclo"]), g.listar_granos(conn)
    assert (r.vendido, r.guardado, r.precio_promedio_t) == (20000, 80000, 300)
    assert (granos.silobolsas[0].kg, granos.acopios[0].kg) == (40000, 40000)


def test_las_silobolsas_de_antes_suman_al_rinde_de_su_lote(pool, est):
    """La bolsa armada sin cosecha cuenta una vez, y se le puede sumar una cosecha."""
    with como(pool, est) as conn:
        vieja = s.cargar_silobolsa(conn, s.preparar_silobolsa(
            hoy=HOY, fecha=date(2026, 12, 18), nombre="Silobolsa 1", cultivo_id=est["girasol"], toneladas="80",
            lote_origen_id=est["lote"]))
        s.cargar_silobolsa(conn, s.preparar_silobolsa(hoy=HOY, fecha=date(2026, 12, 18), nombre="Silobolsa 2",
                                                      cultivo_id=est["girasol"], toneladas="50"))
        cosechar(conn, est, "20", ciclo="ciclo2", silobolsa_id=vieja)
        assert g.resultado_ciclo(conn, est["ciclo"]).rinde == 800
        una = next(x for x in g.listar_granos(conn).silobolsas if x.nombre == "Silobolsa 1")
        assert [(x.lote, x.kg) for x in una.lotes] == [("Lote 1", 80000), ("Lote 2", 20000)]
        sin_lote = next(x for x in g.listar_granos(conn).silobolsas if x.nombre == "Silobolsa 2")
        assert [(x.lote, x.kg) for x in sin_lote.lotes] == [(None, 50000)]
        assert s.obtener_silobolsa(conn, vieja).kg == 100000 and s.silobolsas_armadas(conn)[-1].kg in (80000, 50000)


def test_la_silobolsa_vacia_se_descuenta_y_vuelve_al_anular(admin, pool, est):
    p = admin.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, creado_por) values (%s, 'Silobolsa 9x75', "
                      "'silobolsa', 'unidad', %s) returning id", (est["est"], est["dueno"])).fetchone()[0]
    with como(pool, est) as conn:
        co = cosechar(conn, est, "100", vacia_id=p)
        assert s.silobolsas_vacias(conn)[0].stock == -1
        g.anular_cosecha(conn, co)
        assert s.silobolsas_vacias(conn)[0].stock == 0


def test_el_embolsado_va_al_costo_del_lote(admin, pool, est):
    admin.execute("insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor, vigente_desde, "
                  "creado_por) values (%s, 'embolsado', %s, 2026, 5, '2026-08-01', %s)", (est["est"], est["girasol"], est["dueno"]))
    with como(pool, est) as conn:
        id_ = cosechar(conn, est, "100")
        assert conn.execute("select costo_embolsado_usd from cosecha where id = %s", (id_,)).fetchone()[0] == 500


# Lo que no se puede ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"fecha": None}, "fecha", "Falta la fecha."),
    ({"fecha": date(2026, 12, 29)}, "fecha", "La fecha de la cosecha no puede ser futura."),
    ({"ciclo_id": None}, "lote_id", "Elegí el lote."),
    ({"toneladas": "0"}, "toneladas", "La cantidad tiene que ser más que cero."),
    ({"toneladas": "100000"}, "toneladas", "Son demasiadas toneladas para una sola carga. ¿No serán kilos?"),
    ({"destino": "puerto"}, "destino", "Decí a dónde fue el grano: silobolsa, acopio o vendido."),
    ({"destino": "bolson"}, "silobolsa", "Falta la silobolsa."),
    ({"destino": "acopio"}, "acopio_id", "Elegí el acopio."),
    ({"precio": "0"}, "precio", "El precio tiene que ser más que cero."),
    ({"condicion": 3}, "condicion", "La condición es 1 o 2."),
    ({"humedad": "100"}, "humedad", "La humedad tiene que ser menos de 100 %."),
])
def test_datos_invalidos_de_la_cosecha(cambio, campo, mensaje):
    datos = {"hoy": HOY, "fecha": date(2026, 12, 20), "ciclo_id": uuid.uuid4(), "toneladas": "10", "destino": "directa"}
    with pytest.raises(ErrorValidacion) as e:
        g.preparar_cosecha(**{**datos, **cambio})
    assert (e.value.campo, str(e.value)) == (campo, mensaje)


@pytest.mark.parametrize("cambio, campo", [
    ({"tipo": "regalo"}, "tipo"), ({"silobolsa_id": None}, "desde"), ({"acopio_id": uuid.uuid4()}, "desde"),
    ({"tipo": "envio"}, "acopio_destino_id"), ({"tipo": "alquiler"}, "campo_id"), ({"toneladas": None}, "toneladas"),
    ({"silobolsa_id": None, "acopio_id": uuid.uuid4()}, "cultivo_id"), ({"camiones": 0}, "camiones"),
    ({"tipo": "vaciado", "silobolsa_id": None, "acopio_id": uuid.uuid4()}, "desde")])
def test_datos_invalidos_de_una_salida(cambio, campo):
    datos = {"hoy": HOY, "tipo": "venta", "fecha": date(2026, 12, 20), "toneladas": "10", "silobolsa_id": uuid.uuid4()}
    with pytest.raises(ErrorValidacion) as e:
        g.preparar_salida(**{**datos, **cambio})
    assert e.value.campo == campo


def test_la_cosecha_va_en_un_lote_sembrado(admin, pool, est):
    with como(pool, est) as conn:
        with pytest.raises(ErrorValidacion) as e:
            g.ciclo_para_cosechar(conn, est["sin_sembrar"], HOY)
        assert e.value.codigo == "ciclo_sin_siembra"
        with pytest.raises(ErrorValidacion, match="sembrado con girasol"):
            g.ciclo_para_cosechar(conn, est["lote"], HOY, est["soja"])
        with pytest.raises(ErrorValidacion):
            g.ciclo_para_cosechar(conn, est["lote"], SIEMBRA - timedelta(days=1))
    admin.execute("update ciclo set estado = 'cerrado', fecha_cierre = '2026-12-22' where id = %s", (est["ciclo"],))
    soja = sembrar(admin, est, est["lote"], "soja", inicio=date(2026, 12, 23))
    with como(pool, est) as conn:                            # el girasol ya se cerró y encima se sembró soja
        assert g.ciclo_para_cosechar(conn, est["lote"], HOY).id == soja
        assert g.ciclo_para_cosechar(conn, est["lote"], HOY, est["girasol"]).id == est["ciclo"]
        cosechar(conn, est, "10")


def test_no_se_mezclan_granos_ni_se_saca_antes_de_armarla(admin, pool, est):
    est["soja_"] = sembrar(admin, est, est["sin_sembrar"], "soja", ha=50)
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        for mensaje, llamada in (("no se le mezcla otro grano", lambda: cosechar(conn, est, "10", ciclo="soja_", silobolsa_id=bolsa(conn))),
                                 ("no pudo salir grano antes", lambda: sacar(conn, "venta", "1", dia=19, silobolsa_id=bolsa(conn))),
                                 ("Ya hay una silobolsa con ese nombre", lambda: cosechar(conn, est, "10"))):
            with pytest.raises(ErrorValidacion, match=mensaje), conn.transaction():
                llamada()


def test_lo_de_otro_establecimiento_no_existe(admin, pool, est):
    otro = crear_establecimiento(admin, "Ajeno")
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        ajena = bolsa(conn)
    with como(pool, otro) as conn:
        assert g.listar_granos(conn) == g.Granos([], [], [])
        with pytest.raises(NoExiste):
            sacar(conn, "venta", "1", silobolsa_id=ajena)
        with pytest.raises((NoExiste, ErrorValidacion)), conn.transaction():
            cosechar(conn, {**otro, "ciclo": est["ciclo"]}, "1", "directa")


# Anular y completar ---------------------------------------------------------------------------------------------------

def test_anular_la_cosecha_anula_la_bolsa_si_no_queda_nada(pool, est):
    with como(pool, est) as conn:
        primera = cosechar(conn, est, "60")
        b = bolsa(conn)
        segunda = cosechar(conn, est, "40", ciclo="ciclo2", silobolsa_id=b)
        g.anular_cosecha(conn, primera)
        assert s.obtener_silobolsa(conn, b).kg == 40000 and g.resultado_ciclo(conn, est["ciclo"]) is None
        venta = sacar(conn, "venta", "10", silobolsa_id=b)
        with pytest.raises(ErrorValidacion, match="ya salió grano"), conn.transaction():
            g.anular_cosecha(conn, segunda)
        with pytest.raises(ErrorValidacion, match="primero hay que anularlas"), conn.transaction():
            s.anular_silobolsa(conn, b)
        g.anular_movimiento(conn, venta)
        g.anular_movimiento(conn, g.movimiento_de_cosecha(conn, segunda))
        with pytest.raises(NoExiste):
            s.obtener_silobolsa(conn, b)
        cosechar(conn, est, "10")                            # el nombre quedó libre
        with pytest.raises(NoExiste):
            g.anular_cosecha(conn, segunda)


def test_deshacer_el_vaciado_devuelve_los_kilos(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        g.anular_salida(conn, sacar(conn, "vaciado", silobolsa_id=bolsa(conn)))
        assert g.listar_granos(conn).silobolsas[0].kg == 100000


def test_el_precio_se_completa_despues(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "30", "directa")
        venta = g.listar_granos(conn).sin_precio[0]
        g.poner_precio(conn, venta.id, "352,5")
        assert g.listar_granos(conn).sin_precio == [] and g.resultado_ciclo(conn, est["ciclo"]).precio_promedio_t == D("352.5")
        with pytest.raises(ErrorValidacion, match="Falta el precio"):
            g.poner_precio(conn, venta.id, None)
        cosechar(conn, est, "10")
        with pytest.raises(NoExiste):                        # no está vendido
            g.poner_precio(conn, conn.execute("select id from movimiento_grano where hacia = 'bolson'").fetchone()[0], "1")
    with como(pool, est, "encargado") as conn, pytest.raises(SinPermiso):
        g.poner_precio(conn, venta.id, "100")


def test_el_encargado_no_ve_precios_y_anula_solo_lo_suyo(pool, est):
    with como(pool, est) as conn:
        id_ = cosechar(conn, est, "30", "directa", precio="350")
    with como(pool, est, "encargado") as conn:
        m = g.listar_movimientos(conn)[0]
        assert (m.precio_t, m.vendido, m.puede_anular, m.kg) == (None, True, False, 30000)
        with pytest.raises(SinPermiso):
            g.anular_cosecha(conn, id_)


def test_el_historial_muestra_cada_kilo_una_vez(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100", lote_silobolsa_id=est["lote"])
        sacar(conn, "venta", "20", silobolsa_id=bolsa(conn))
        s.cargar_silobolsa(conn, s.preparar_silobolsa(hoy=HOY, fecha=date(2026, 12, 21), nombre="Silobolsa 1",
                                                      cultivo_id=est["girasol"], toneladas="80", lote_id=est["lote"]))
        rango = (date(2026, 12, 1), HOY)
        assert [x.tipo for x in h.historial(conn, [est["lote"]], *rango)] == ["silobolsa", "grano"]
        assert [(x.tipo, x.carga.kg) for x in h.buscar_cargas(conn, *rango).cargas] == [
            ("grano", 20000), ("silobolsa", 80000), ("grano", 100000)]
        assert [x.tipo for x in h.buscar_cargas(conn, *rango, lote_id=est["lote"]).cargas] == ["silobolsa", "grano"]


# Nombres --------------------------------------------------------------------------------------------------------------

def test_los_nombres_siguen_el_lugar(pool, est):
    with como(pool, est) as conn:
        assert g.nombre_para_cosecha(conn, None) == "Casa-01"
        cosechar(conn, est, "10", nombre_nueva="Isleta-01")
        cosechar(conn, est, "10", nombre_nueva="Isleta-07")
        assert g.nombre_para_cosecha(conn, "Campo Isleta") == "Isleta-08"
        assert g.nombre_para_cosecha(conn, "Isleta", ("Isleta-08",)) == "Isleta-09"
        sacar(conn, "vaciado", silobolsa_id=bolsa(conn, "Isleta-07"))
        assert g.nombre_para_cosecha(conn, "isleta") == "isleta-08"


# Margen ---------------------------------------------------------------------------------------------------------------

def test_el_margen_usa_el_precio_real_y_el_de_referencia(admin, pool, est):
    referencias(admin, est)
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        cosechar(conn, est, "50", "directa", precio="350")
        cosechar(conn, est, "50", "directa", precio="300", condicion=2)
        r = g.resultado_ciclo(conn, est["ciclo"])
    m = r.margen
    # 100 t a 400 de referencia, 50 a 350 y 50 a 300; el flete, sin las 50 de condición 2; la cosecha, 60 por ha.
    assert (m.entra, m.flete, m.alquiler, m.cosecha, m.queda, m.estimado) == (72500, 7500, 0, 6000, 59000, True)
    assert (r.precio_promedio_t, r.margen_ha, r.faltan) == (325, 590, [])


@pytest.mark.parametrize("alquiler, paga", [({"modo": "alquilado_pct", "pct": 20}, 7000), ({"modo": "alquilado_kg", "kg_ha": 200}, 7000)])
@pytest.mark.parametrize("en_grano", [True, False])
def test_el_alquiler_se_descuenta_una_vez(admin, pool, est, alquiler, paga, en_grano):
    """100 t a US$ 350 limpios: pagar el alquiler con 20 t del bolsón da lo mismo que pagarlo en plata."""
    referencias(admin, est, precio=350, flete=0, cosecha=0, **alquiler)
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        if en_grano:
            sacar(conn, "alquiler", "20", silobolsa_id=bolsa(conn), campo_id=est["campo"])
        r = g.resultado_ciclo(conn, est["ciclo"])
    assert (r.margen.entra, r.margen.alquiler, r.margen.queda, r.rinde) == (35000, paga, 28000, 1000)
    assert r.guardado == (80000 if en_grano else 100000)


def test_dos_cosechas_en_la_campana_pagan_un_solo_alquiler(admin, pool, est):
    """200 kg por ha en 100 ha son 20 t, US$ 7.000 en la campaña: la mitad a cada cultivo (decisión del dueño del 29/12/2026)."""
    referencias(admin, est, precio=350, flete=0, cosecha=0, modo="alquilado_kg", kg_ha=200)
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        assert g.resultado_ciclo(conn, est["ciclo"]).margen.alquiler == 7000
    admin.execute("insert into ciclo (establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio, fecha_cierre, estado) "
                  "select establecimiento_id, lote_id, cultivo_id, campana_anio, ha_limpias, fecha_inicio - 60, fecha_inicio - 1, 'cerrado' "
                  "from ciclo where id = %s", (est["ciclo"],))
    with como(pool, est) as conn:
        m = g.resultado_ciclo(conn, est["ciclo"]).margen
    assert (m.entra, m.alquiler, m.queda) == (35000, 3500, 31500)


def test_sin_datos_no_se_inventa_un_margen(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        r = g.resultado_ciclo(conn, est["ciclo"])
    assert r.margen is None and {"precio", "alquiler"} <= set(r.faltan)


# Lo que encontró Joni el 28/12/2026 ------------------------------------------------------------------------------------

def test_el_dia_del_cierre_la_cosecha_es_del_ciclo_que_cierra(admin, pool, est):
    """RN-02: se cierra el girasol el 20/12 y ese día se siembra soja. Vale también para las bolsas armadas sin cosecha."""
    admin.execute("update ciclo set estado = 'cerrado', fecha_cierre = '2026-12-20' where id = %s", (est["ciclo"],))
    soja = sembrar(admin, est, est["lote"], "soja", inicio=date(2026, 12, 20))
    with como(pool, est) as conn:
        assert g.ciclo_para_cosechar(conn, est["lote"], date(2026, 12, 20)).id == est["ciclo"]
        assert g.ciclo_para_cosechar(conn, est["lote"], date(2026, 12, 19)).id == est["ciclo"]
        assert g.ciclo_para_cosechar(conn, est["lote"], date(2026, 12, 21)).id == soja
        assert g.ciclo_para_cosechar(conn, est["lote"], date(2026, 12, 20), est["soja"]).id == soja
    # Dos girasoles seguidos en el mismo lote: la bolsa vieja de ese día también es del que cierra.
    admin.execute("update ciclo set cultivo_id = %s where id = %s", (est["girasol"], soja))
    with como(pool, est) as conn:
        s.cargar_silobolsa(conn, s.preparar_silobolsa(hoy=HOY, fecha=date(2026, 12, 20), nombre="Vieja", cultivo_id=est["girasol"],
                                                      toneladas="80", lote_origen_id=est["lote"]))
        assert g.resultado_ciclo(conn, est["ciclo"]).kg == 80000 and g.resultado_ciclo(conn, soja) is None


def test_el_envio_llega_al_acopio_antes_de_la_venta_del_mismo_dia(admin, pool, est):
    """100 t del lote 1 en bolsa y 20 del 2 en el acopio: venta de 60 a US$ 300 y, cargado después, el envío de 60."""
    referencias(admin, est, precio=400, flete=0, cosecha=0)
    with como(pool, est) as conn:
        a = g.acopio_por_nombre(conn, "Unión Agrícola")
        cosechar(conn, est, "100")
        cosechar(conn, est, "20", "acopio", ciclo="ciclo2", acopio_id=a)
        sacar(conn, "venta", "60", acopio_id=a, cultivo_id=est["girasol"], precio="300")
        sacar(conn, "envio", "60", silobolsa_id=bolsa(conn), acopio_destino_id=a)
        uno, dos = g.resultado_ciclo(conn, est["ciclo"]), g.resultado_ciclo(conn, est["ciclo2"])
        assert (uno.vendido, uno.guardado, dos.vendido, dos.guardado) == (45000, 55000, 15000, 5000)
        assert uno.margen.entra + dos.margen.entra == 42000
        assert g.listar_granos(conn).acopios[0].faltante == 0


def test_lo_que_sale_de_mas_queda_aparte_y_para_revisar(pool, est):
    """-10 t, entran 60 de otro lote y se venden 25: son de ese lote, y el faltante no se le carga a ninguno."""
    with como(pool, est) as conn:
        a = g.acopio_por_nombre(conn, "Unión Agrícola")
        cosechar(conn, est, "100", "acopio", acopio_id=a)
        de_mas = sacar(conn, "venta", "110", acopio_id=a, cultivo_id=est["girasol"], dia=21)
        assert g.obtener_movimiento(conn, de_mas).revisar
        cosechar(conn, est, "60", "acopio", ciclo="ciclo2", dia=22, acopio_id=a)
        bien = sacar(conn, "venta", "25", acopio_id=a, cultivo_id=est["girasol"], dia=23)
        assert not g.obtener_movimiento(conn, bien).revisar
        uno, dos = g.resultado_ciclo(conn, est["ciclo"]), g.resultado_ciclo(conn, est["ciclo2"])
        en = g.listar_granos(conn).acopios[0]
    assert (uno.vendido, uno.guardado, dos.vendido, dos.guardado) == (100000, 0, 25000, 35000)
    assert (en.kg, en.faltante) == (25000, 10000)


def test_el_faltante_se_ve_aunque_despues_haya_entrado_lo_mismo(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        sacar(conn, "venta", "110", silobolsa_id=bolsa(conn), dia=21)
        cosechar(conn, est, "10", dia=22, silobolsa_id=bolsa(conn))
        b = g.listar_granos(conn).silobolsas[0]
    assert (b.kg, b.faltante, [x.kg for x in b.lotes]) == (0, 10000, [10000])


def test_anular_lo_que_ya_se_uso_marca_la_salida(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "60")
        otra = cosechar(conn, est, "40", dia=21, silobolsa_id=bolsa(conn))
        venta = sacar(conn, "venta", "90", silobolsa_id=bolsa(conn))
        assert not g.obtener_movimiento(conn, venta).revisar
        g.anular_cosecha(conn, otra)
        assert g.obtener_movimiento(conn, venta).revisar


def test_vaciada_no_se_anula_lo_de_antes_y_lo_atrasado_corrige_lo_que_sobraba(pool, est):
    """De 100 t se venden 97 y se vacía: anular la venta dejaba 0 t guardadas y solo 3 en el historial."""
    with como(pool, est) as conn:
        co = cosechar(conn, est, "100")
        b = bolsa(conn)
        venta = sacar(conn, "venta", "97", silobolsa_id=b)
        vacio = sacar(conn, "vaciado", silobolsa_id=b, dia=23)
        for anular in (lambda: g.anular_salida(conn, venta), lambda: g.anular_cosecha(conn, co)):
            with pytest.raises(ErrorValidacion) as e, conn.transaction():
                anular()
            assert (e.value.codigo, str(e.value)) == (
                "silobolsa_vaciada", "La silobolsa «Casa-01» ya se dio por vacía: primero hay que deshacer eso.")
        sacar(conn, "venta", "1", silobolsa_id=b, dia=23)
        assert g.obtener_movimiento(conn, vacio).kg == 2000
        cosechar(conn, est, "5", dia=21, silobolsa_id=b)
        assert g.obtener_movimiento(conn, vacio).kg == 7000
        r = g.resultado_ciclo(conn, est["ciclo"])
        assert r.kg == r.vendido + 7000
        g.anular_salida(conn, vacio)
        g.anular_salida(conn, venta)
        assert g.listar_granos(conn).silobolsas[0].kg == 104000


def test_una_silobolsa_lleva_hasta_500_t(pool, est):
    with como(pool, est) as conn:
        with pytest.raises(ErrorValidacion) as e:
            cosechar(conn, est, "600")
        assert (e.value.campo, e.value.codigo) == ("toneladas", "parecen_kilos")
        cosechar(conn, est, "300")
        cosechar(conn, est, "200", dia=21, silobolsa_id=bolsa(conn))
        with pytest.raises(ErrorValidacion) as e, conn.transaction():
            cosechar(conn, est, "1.5", dia=21, silobolsa_id=bolsa(conn))
        assert (e.value.campo, str(e.value)) == (
            "silobolsa", "Con esto, a la Silobolsa Casa-01 le habrían entrado 501,5 t. ¿No será otra?")
        cosechar(conn, est, "600", "acopio", acopio_id=g.acopio_por_nombre(conn, "Unión Agrícola"))


def embolsado(admin, est, valor, anio=2026, cultivo="girasol"):
    admin.execute("insert into valor_referencia (establecimiento_id, concepto, cultivo_id, campana_anio, valor, vigente_desde, "
                  "creado_por) values (%s, 'embolsado', %s, %s, %s, '2026-08-01', %s)", (est["est"], est[cultivo], anio, valor, est["dueno"]))


def test_el_precio_de_embolsar_que_llega_despues_completa_lo_que_faltaba(admin, pool, est):
    with como(pool, est) as conn:
        id_ = cosechar(conn, est, "100")
        en_acopio = cosechar(conn, est, "10", "acopio", acopio_id=g.acopio_por_nombre(conn, "Unión Agrícola"))
    costo = "select costo_embolsado_usd from cosecha where id = %s"
    embolsado(admin, est, 9, anio=2025)
    embolsado(admin, est, 9, cultivo="soja")
    assert admin.execute(costo, (id_,)).fetchone()[0] is None
    embolsado(admin, est, 5)
    assert admin.execute(costo, (id_,)).fetchone()[0] == 500 and admin.execute(costo, (en_acopio,)).fetchone()[0] is None
    embolsado(admin, est, 8)                     # RN-10: el que ya tiene costo no cambia
    assert admin.execute(costo, (id_,)).fetchone()[0] == 500


def armar_vieja(conn, est, lote="lote", toneladas="80", nombre="Silobolsa 1", dia=18):
    return s.cargar_silobolsa(conn, s.preparar_silobolsa(
        hoy=HOY, fecha=date(2026, 12, dia), nombre=nombre, cultivo_id=est["girasol"], toneladas=toneladas,
        lote_origen_id=est[lote] if lote else None))


def parecida(conn, est, toneladas="80", destino="bolson", dia=20, ciclo="ciclo", **kw):
    if destino == "bolson" and "silobolsa_id" not in kw:
        kw["nombre_nueva"] = "Otra"
    return g.cosecha_parecida(conn, g.preparar_cosecha(hoy=HOY, fecha=date(2026, 12, dia), ciclo_id=est[ciclo], toneladas=toneladas,
                                                       destino=destino, **kw))


@pytest.mark.parametrize("lote", ["lote", None])
def test_los_kilos_viejos_de_una_bolsa_se_unen_con_la_cosecha(admin, pool, est, lote):
    embolsado(admin, est, 5)
    with como(pool, est) as conn:
        b = armar_vieja(conn, est, lote)
        p = parecida(conn, est, silobolsa_id=b)
        assert (p.armada, p.silobolsa, p.kg, p.fecha) == (True, "Silobolsa 1", 80000, date(2026, 12, 18))
        co = cosechar(conn, est, "80", silobolsa_id=b, unir=True, humedad="10")
        r = g.resultado_ciclo(conn, est["ciclo"])
        assert (r.kg, r.rinde) == (80000, 800)
        assert s.obtener_silobolsa(conn, b).kg == 80000 and s.silobolsas_armadas(conn) == []
        m = g.obtener_movimiento(conn, g.movimiento_de_cosecha(conn, co))
        assert (m.fecha, m.humedad_pct) == (date(2026, 12, 18), 10)
        assert conn.execute("select costo_embolsado_usd from cosecha where id = %s", (co,)).fetchone()[0] == 400
        with pytest.raises(ErrorValidacion) as e, conn.transaction():
            cosechar(conn, est, "80", silobolsa_id=b, unir=True)
        assert e.value.codigo == "sin_que_unir"
        for _ in range(2):                       # al anular vuelve a estar como antes, y se puede volver a unir
            g.anular_cosecha(conn, co)
            assert s.obtener_silobolsa(conn, b).kg == 80000 and len(s.silobolsas_armadas(conn)) == 1
            assert len(s.listar_silobolsas(conn)) == 1
            co = cosechar(conn, est, "80", silobolsa_id=b, unir=True)


def test_unir_con_ventas_y_vaciado_no_cambia_los_kilos(pool, est):
    with como(pool, est) as conn:
        b = armar_vieja(conn, est)
        venta = sacar(conn, "venta", "70", silobolsa_id=b)
        vacio = sacar(conn, "vaciado", silobolsa_id=b, dia=23)
        co = cosechar(conn, est, "80", silobolsa_id=b, unir=True)
        assert (g.obtener_movimiento(conn, vacio).kg, g.obtener_movimiento(conn, venta).revisar) == (10000, False)
        g.anular_salida(conn, vacio)
        g.anular_cosecha(conn, co)
        assert not g.obtener_movimiento(conn, venta).revisar and s.obtener_silobolsa(conn, b).kg == 10000


def test_que_se_parece_a_algo_ya_cargado(pool, est):
    with como(pool, est) as conn:
        b, a = armar_vieja(conn, est), g.acopio_por_nombre(conn, "Unión Agrícola")
        assert parecida(conn, est, toneladas="81", silobolsa_id=b) is None
        assert parecida(conn, est, ciclo="ciclo2", silobolsa_id=b) is None                  # se sabe que es de otro lote
        assert parecida(conn, est) is None and parecida(conn, est, dia=18).silobolsa_id == b   # con otro nombre, ese día
        assert parecida(conn, est, destino="acopio", acopio_id=a) is None
        cosechar(conn, est, "80", "acopio", acopio_id=a)
        p = parecida(conn, est, destino="acopio", acopio_id=a)
        assert (p.armada, p.acopio) == (False, "Unión Agrícola")
        assert parecida(conn, est, destino="acopio", acopio_id=a, dia=21) is None
        assert parecida(conn, est, destino="acopio", acopio_id=g.acopio_por_nombre(conn, "Otro")) is None


def test_el_precio_ya_puesto_lo_cambia_solo_quien_ve_todo(admin, pool, est):
    with como(pool, est, "encargado") as conn:
        g.poner_precio(conn, (m := g.movimiento_de_cosecha(conn, cosechar(conn, est, "30", "directa"))), "350")
        with pytest.raises(SinPermiso, match="ya tiene precio"), conn.transaction():
            g.poner_precio(conn, m, "300")
        g.poner_precio(conn, m, "350")           # el mismo: no cambia nada
    admin.execute("update establecimiento set visibilidad_encargado = 'todo' where id = %s", (est["est"],))
    with como(pool, est, "encargado") as conn:
        g.poner_precio(conn, m, "300")
        assert g.obtener_movimiento(conn, m).precio_t == 300


# Los datos que pide el diseño y faltaban --------------------------------------------------------------------------------

def test_venta_en_pesos_con_humedad_y_datos_del_camion(admin, pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        b = bolsa(conn)
        v = sacar(conn, "venta", "30", silobolsa_id=b, precio="450000", moneda="ARS", tipo_cambio="1500", humedad="11,5",
                  camion=g.preparar_camion("AB 123 CD", "10101", "45000", "15000"))
        m = g.obtener_movimiento(conn, v)
        assert (m.precio_t, m.precio_dicho_t, m.precio_moneda, m.precio_tipo_cambio, m.humedad_pct) == (300, 450000, "ARS", 1500, D("11.5"))
        assert (m.camiones, m.carta_porte, m.kg_brutos, m.tara_kg) == (1, "10101", 45000, 15000) and "123" in m.patente
        assert not g.carta_de_porte_repetida(conn, v)
        otra = sacar(conn, "envio", "30", silobolsa_id=b, acopio_destino_id=g.acopio_por_nombre(conn, "Unión Agrícola"),
                     camion=g.preparar_camion(carta_porte="10101"))
        assert g.carta_de_porte_repetida(conn, otra)
        g.poner_precio(conn, v, "310")           # y se puede corregir en dólares
        m = g.obtener_movimiento(conn, v)
        assert (m.precio_t, m.precio_dicho_t, m.precio_moneda) == (310, None, "USD")
        directa = g.movimiento_de_cosecha(conn, cosechar(conn, est, "10", "directa", precio="300000", moneda="ARS", tipo_cambio="1000"))
        assert g.obtener_movimiento(conn, directa).precio_t == 300


def test_consumo_y_perdidas_salen_del_stock_y_no_son_ingreso(admin, pool, est):
    referencias(admin, est, precio=400, flete=0, cosecha=0)
    with como(pool, est) as conn:
        cosechar(conn, est, "100")
        id_ = sacar(conn, "ajuste", "10", silobolsa_id=bolsa(conn), motivo="se mojó")
        r = g.resultado_ciclo(conn, est["ciclo"])
        assert (r.rinde, r.guardado, r.vendido, r.margen.entra) == (1000, 90000, 0, 36000)
        assert g.que_fue(g.obtener_movimiento(conn, id_)) == "Salida de 10 t de girasol de la Silobolsa Casa-01, sin venta: se mojó"
        g.anular_salida(conn, id_)
        assert g.resultado_ciclo(conn, est["ciclo"]).guardado == 100000


@pytest.mark.parametrize("cambio, campo", [
    ({"kg_brutos": "100", "tara_kg": "100"}, "tara_kg"), ({"patente": "x" * 21}, "patente"), ({"carta_porte": "x" * 41}, "carta_porte")])
def test_datos_invalidos_del_camion(cambio, campo):
    with pytest.raises(ErrorValidacion) as e:
        g.preparar_camion(**cambio)
    assert e.value.campo == campo


# El reparto, con campañas al azar -------------------------------------------------------------------------------------

@pytest.mark.parametrize("semilla", range(60))
def test_nunca_se_pierde_ni_se_duplica_un_kilo(semilla):
    r = random.Random(semilla)
    grano, ciclos, bolsas, acopio = uuid.uuid4(), [uuid.uuid4() for _ in range(3)], [uuid.uuid4() for _ in range(3)], uuid.uuid4()
    movimientos = []
    for dia in range(r.randint(5, 40)):
        b, kg = r.choice(bolsas), D(r.randint(1, 9000000)) / 100
        tipo = r.choice(["cosecha", "cosecha", "cosecha", "envio", "venta", "alquiler", "ajuste", "vaciado"])
        desde, hacia = {"cosecha": (None, r.choice(["bolson", "bolson", "acopio", "vendido"])), "envio": ("bolson", "acopio"),
                        "venta": (r.choice(["bolson", "acopio"]), "vendido"), "alquiler": ("bolson", None),
                         "ajuste": (r.choice(["bolson", "acopio"]), None), "vaciado": ("bolson", None)}[tipo]
        en_bolsa = "bolson" in (desde, hacia)
        movimientos.append(g.Movimiento(uuid.uuid4(), grano, SIEMBRA + timedelta(days=dia), kg, tipo, desde, hacia,
                                        acopio if "acopio" in (desde, hacia) else None, b if en_bolsa else None, None,
                                        1 if hacia == "vendido" else None, None, r.choice(ciclos) if tipo == "cosecha" else None, None))
    e = g.recorrer(movimientos)
    assert sum((c.cosechado for c in e.ciclos.values()), Fraction(0)) == sum(m.kg for m in movimientos if m.tipo == "cosecha")
    for c, d in e.ciclos.items():
        assert d.cosechado == d.guardado + d.alquiler + d.ajustado + sum(p.kg for p in d.vendido)
        if c is not None:                        # a un lote nunca le tocan kilos negativos ni más de los que puso
            assert min([d.guardado, d.alquiler, d.ajustado, *(p.kg for p in d.vendido)]) >= 0
    for partes in e.lugares.values():
        assert all(kg >= 0 for kg in partes.values())


# Campañas -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def otra_campana(admin, est):
    """El girasol del año pasado, en el lote que hoy no tiene siembra."""
    est["ciclo_2025"] = sembrar(admin, est, est["sin_sembrar"], ha=50, inicio=date(2025, 7, 20), anio=2025)
    return est


def totales(conn):
    return [(g.nombre_del_grano(t.cultivo, t.anio), t.en_silobolsas / 1000, t.en_acopios / 1000, t.silobolsas)
            for t in g.listar_granos(conn).totales]


def test_lo_guardado_no_suma_campanas_distintas(pool, otra_campana):
    est = otra_campana
    with como(pool, est) as conn:
        cosechar(conn, est, "80", ciclo="ciclo_2025", nombre_nueva="Casa-01")
        cosechar(conn, est, "80", nombre_nueva="Casa-02")
        a = g.acopio_por_nombre(conn, "Unión Agrícola")
        cosechar(conn, est, "30", "acopio", ciclo="ciclo_2025", acopio_id=a)
        assert not g.listar_granos(conn, est["soja"]).varias_campanas
        assert totales(conn) == [("Girasol 2026/27", 80, 0, 1), ("Girasol 2025/26", 80, 30, 1)]
        cosechar(conn, est, "10", "acopio", acopio_id=a)
        granos = g.listar_granos(conn)
        assert granos.varias_campanas
        assert [(c.anio, c.kg) for c in granos.acopios[0].campanas] == [(2026, 10000), (2025, 30000)]
        sacar(conn, "venta", "20", acopio_id=a, cultivo_id=est["girasol"])      # se reparte según lo que hay de cada una
        assert totales(conn) == [("Girasol 2026/27", 80, 5, 1), ("Girasol 2025/26", 80, 15, 1)]


def test_una_silobolsa_no_mezcla_campanas(pool, otra_campana):
    est = otra_campana
    with como(pool, est) as conn:
        cosechar(conn, est, "80", ciclo="ciclo_2025")
        casa = bolsa(conn)
        with pytest.raises(ErrorValidacion, match="^La Silobolsa Casa-01 tiene girasol 2025/26. Elegí otra o una nueva.$") as e:
            cosechar(conn, est, "40", silobolsa_id=casa)
        assert (e.value.campo, e.value.codigo) == ("silobolsa", "silobolsa_otra_campana")
        cosechar(conn, est, "20", ciclo="ciclo_2025", silobolsa_id=casa)        # la suya, sí
        assert totales(conn) == [("Girasol 2025/26", 100, 0, 1)]


def test_sin_lote_de_origen_queda_sin_campana_y_no_frena(pool, est):
    with como(pool, est) as conn:
        armar_vieja(conn, est, lote=None)
        assert totales(conn) == [("Girasol sin campaña anotada", 80, 0, 1)]
        cosechar(conn, est, "40", silobolsa_id=bolsa(conn, "Silobolsa 1"))
        assert totales(conn) == [("Girasol 2026/27", 40, 0, 1), ("Girasol sin campaña anotada", 80, 0, 1)]


def test_lo_que_sale_de_mas_se_descuenta_de_su_campana(pool, est):
    with como(pool, est) as conn:
        cosechar(conn, est, "10")
        sacar(conn, "venta", "15", silobolsa_id=bolsa(conn))
        assert totales(conn) == [("Girasol 2026/27", -5, 0, 1)]
        assert sum(t.kg for t in g.listar_granos(conn).totales) == g.listar_granos(conn).silobolsas[0].kg


def test_el_comprador_y_la_condicion_los_ve_quien_ve_todo(admin, pool, est):
    """RB-18. El encargado ve los kilos vendidos, también de lo que cargó él."""
    with como(pool, est, "encargado") as conn:
        id_ = g.movimiento_de_cosecha(conn, cosechar(conn, est, "30", "directa", condicion=2, comprador="Molino"))

    def ve():
        with como(pool, est, "encargado") as conn:
            m, venta = g.obtener_movimiento(conn, id_), g.listar_granos(conn).sin_precio[0]
            assert m.vendido and m.kg == venta.kg == 30000
            assert (m.comprador, m.condicion) == (venta.comprador, venta.condicion)
            return m.comprador, m.condicion, g.que_fue(m)
    for visibilidad in ("sin_costos", "costos"):
        admin.execute("update establecimiento set visibilidad_encargado = %s where id = %s", (visibilidad, est["est"]))
        assert ve() == (None, None, "Cosecha de 30 t de girasol, vendidas")
    admin.execute("update establecimiento set visibilidad_encargado = 'todo' where id = %s", (est["est"],))
    assert ve() == ("Molino", 2, "Cosecha de 30 t de girasol, vendidas a Molino")
    with como(pool, est) as conn:
        assert g.obtener_movimiento(conn, id_).condicion == 2
