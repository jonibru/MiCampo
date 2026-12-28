"""supabase/copiar_establecimiento.sql: la copia de un establecimiento para probar (28/12/2026). Se copia uno con cargas de
todo tipo y se compara lo que muestra la app en los dos."""
import re
from datetime import date
from pathlib import Path

import psycopg
import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import compras, gastos
from micampo.operaciones import granos as g
from micampo.operaciones import historial as h
from micampo.operaciones import labores as lab
from micampo.operaciones import lluvias
from operaciones.test_granos_op import cosechar, referencias, sacar

SCRIPT = Path(__file__).parents[3] / "supabase" / "copiar_establecimiento.sql"
HOY = date(2026, 12, 28)
D, H = date(2026, 7, 1), HOY


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


def script(origen, nuevo, persona):
    sql = SCRIPT.read_text(encoding="utf-8")
    for de, a in (("'La Victoria'", f"'{origen}'"), ("'Viento Norte-test'", f"'{nuevo}'"), ("'PONER-EL-EMAIL'", f"'{persona}'")):
        assert de in sql
        sql = sql.replace(de, a)
    return sql


@pytest.fixture
def original(admin, pool, request):
    """Un campo con de todo: siembra, fumigada, compra, lluvia, silobolsas, ventas y cargas anuladas."""
    nombre = f"Original {re.sub(r'[^a-z_]', '', request.node.name)}"
    admin.execute("update establecimiento set nombre = nombre || ' viejo' where nombre = %s", (nombre,))
    e = crear_establecimiento(admin, nombre)
    e |= {n.lower(): i for i, n in admin.execute("select id, nombre from cultivo").fetchall()}
    glifo, semilla = (admin.execute(
        "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_inicial_usd, precio_promedio_usd, cultivo_id, kg_por_bolsa, "
        "creado_por) values (%s, %s, %s, %s, 5, 5, %s, %s, %s) returning id", (e["est"], n, cat, u, cultivo, kg, e["dueno"])).fetchone()[0]
        for n, cat, u, cultivo, kg in (("Glifosato prueba", "herbicida", "l", None, None), ("NK prueba", "semilla", "bolsa", e["girasol"], 10)))
    referencias(admin, e)
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        compras.cargar_compra(conn, compras.preparar_compra(hoy=HOY, fecha=date(2026, 8, 1), moneda="USD", items=[
            compras.preparar_item(0, glifo, None, "200", "5"), compras.preparar_item(1, semilla, None, "60", "90")]))
        siembra = lab.preparar_labor(hoy=HOY, lote_id=e["lote"], tipo_labor="siembra", fecha=date(2026, 8, 10), ha="20", cultivo_id=e["girasol"],
                                     insumos=[lab.preparar_insumo(0, semilla, None, "bolsa", cantidad="10")])
        lab.cargar_labor(conn, siembra)
        fumigada = lab.preparar_labor(hoy=HOY, lote_id=e["lote"], tipo_labor="pulverizacion_mosquito", fecha=date(2026, 9, 1), ha="20",
                                      insumos=[lab.preparar_insumo(0, glifo, None, "l", dosis_ha="2")])
        repetida = lab.cargar_labor(conn, fumigada)
        lab.cargar_labor(conn, fumigada)
        lab.anular_labor(conn, repetida, "repetida")
        lluvias.cargar_lluvia(conn, date(2026, 10, 1), "25", HOY)
        e["ciclo"] = conn.execute("select id from ciclo where lote_id = %s and estado = 'abierto'", (e["lote"],)).fetchone()[0]
        cosechar(conn, e, "30")
        cosechar(conn, e, "12", destino="directa", precio="350", comprador="Molino")
        bolsa = conn.execute("select id from silobolsa where establecimiento_id = %s", (e["est"],)).fetchone()[0]
        sacar(conn, "venta", "10", silobolsa_id=bolsa, precio="360")
        sacar(conn, "envio", "5", silobolsa_id=bolsa, acopio_destino_id=g.acopio_por_nombre(conn, "Unión Agrícola"))
        g.anular_salida(conn, sacar(conn, "venta", "3", silobolsa_id=bolsa))
    admin.execute("update usuario set email = %s where id = %s", (f"{e['dueno']}@prueba.com", e["dueno"]))
    e["nombre"], e["email"] = nombre, f"{e['dueno']}@prueba.com"
    return e


def lo_que_se_ve(pool, usuario, est):
    """Lo que muestra la app, sin los ids."""
    with transaccion(pool, usuario, est, "panel") as conn:
        granos = g.listar_granos(conn)
        ciclo = conn.execute("select id from ciclo where establecimiento_id = %s and campana_anio is not null", (est,)).fetchone()[0]
        r, gasto = g.resultado_ciclo(conn, ciclo), gastos.gasto_ciclos(conn, [ciclo])[0]
        return {
            "lotes": [(ca.nombre, lo.nombre, lo.ha_limpias, lo.ciclo and lo.ciclo.nombre) for ca in c.listar_campos(conn) for lo in ca.lotes],
            "stock": conn.execute("select p.nombre, s.stock, p.precio_promedio_usd from producto p left join stock_producto s on s.producto_id = p.id "
                                  "where p.establecimiento_id = %s order by 1", (est,)).fetchall(),
            "granos": [(s.nombre, s.kg, [(x.lote, x.kg) for x in s.lotes]) for s in granos.silobolsas] + [(a.acopio, a.kg) for a in granos.acopios],
            "resultado": (r.kg, r.rinde, r.vendido, r.precio_promedio_t, r.margen, r.faltan),
            "gasto": (gasto.total_usd, gasto.servicios_usd, gasto.insumos_usd, gasto.incompletas),
            # Cargados en el mismo instante, los ordena el id, que en la copia es otro.
            "movimientos": sorted((m.fecha, m.tipo, m.kg, str(m.precio_t)) for m in g.listar_movimientos(conn)),
            "historial": sorted((x.posicion.fecha, x.tipo, bool(x.anulacion)) for x in h.buscar_cargas(conn, D, H, anuladas="con", limite=100).cargas),
        }


def test_la_copia_muestra_lo_mismo_y_no_toca_el_original(admin, pool, original):
    antes = lo_que_se_ve(pool, original["dueno"], original["est"])
    assert antes["resultado"][4] is not None and antes["stock"][0][1] == 160      # hay algo que comparar
    admin.execute(script(original["nombre"], "Copia de prueba", original["email"]))
    copia = admin.execute("select id from establecimiento where nombre = 'Copia de prueba'").fetchone()[0]
    assert lo_que_se_ve(pool, original["dueno"], copia) == antes
    assert lo_que_se_ve(pool, original["dueno"], original["est"]) == antes
    # Entra solo quien se pidió, y los triggers quedan prendidos.
    assert admin.execute("select usuario_id, rol from membresia where establecimiento_id = %s", (copia,)).fetchall() == [(original["dueno"], "dueno")]
    assert admin.execute("show session_replication_role").fetchone()[0] == "origin"

    # Lo que se carga en la copia queda en la copia.
    with transaccion(pool, original["dueno"], copia, "panel") as conn:
        ciclo = conn.execute("select id from ciclo where establecimiento_id = %s and campana_anio is not null", (copia,)).fetchone()[0]
        cosechar(conn, {"ciclo": ciclo}, "7", nombre_nueva="Casa-02")
        assert conn.execute("select count(*) from silobolsa").fetchone()[0] == 2
    assert lo_que_se_ve(pool, original["dueno"], original["est"]) == antes

    with pytest.raises(psycopg.errors.RaiseException, match="la copia ya está hecha"):
        admin.execute(script(original["nombre"], "Copia de prueba", original["email"]))


@pytest.mark.parametrize("origen, persona, mensaje", [
    ("No existe", None, "un solo establecimiento"), (None, "nadie@prueba.com", "No hay un solo usuario activo"),
])
def test_si_algo_no_cierra_no_queda_nada(admin, original, origen, persona, mensaje):
    antes = admin.execute("select count(*) from establecimiento").fetchone()
    with pytest.raises(psycopg.errors.RaiseException, match=mensaje):
        admin.execute(script(origen or original["nombre"], "Copia fallida", persona or original["email"]))
    assert admin.execute("select count(*) from establecimiento").fetchone() == antes
    assert admin.execute("show session_replication_role").fetchone()[0] == "origin"
