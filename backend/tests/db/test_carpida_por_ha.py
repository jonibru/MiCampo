"""Migración 20261217120000_carpida_por_ha.sql sobre datos viejos (RN-10, RN-17, RF-27; decisión del 17/12/2026).

Arma una base con las migraciones anteriores, carga carpidas y labores "otra" con temporales y con personal propio,
y un pago por día de referencia; aplica la migración y verifica que:
- los costos guardados y el detalle de los temporales no cambian, tampoco después de recálculos permitidos (un valor
  de referencia nuevo de la carpida, el precio de un insumo que faltaba);
- el pago por día queda archivado, sin borrarse;
- una carpida nueva en el mismo establecimiento ya se costea por ha.
"""
import uuid

import psycopg
import pytest
from base_prueba import ADMIN_URL, MIGRACIONES, STUB, conninfo
from helpers import crear_establecimiento, ctx, uno
from psycopg.conninfo import conninfo_to_dict

MIGRACION = "20261217120000_carpida_por_ha.sql"
COSTOS = ("precio_servicio_ha_usd", "valor_referencia_id", "costo_servicio_usd", "costo_insumos_usd",
          "costo_total_usd", "costo_total_ha_usd", "costo_incompleto")


@pytest.fixture(scope="module")
def base_vieja():
    """Una base con todas las migraciones anteriores a la de carpida por ha. Devuelve el nombre."""
    nombre = f"micampo_test_carpida_{uuid.uuid4().hex[:8]}"
    servidor = conninfo(conninfo_to_dict(ADMIN_URL).get("dbname", "postgres"))
    with psycopg.connect(servidor, autocommit=True) as c:
        c.execute(f'create database "{nombre}"')
    try:
        with psycopg.connect(conninfo(nombre), autocommit=True) as admin:
            admin.execute(STUB.read_text(encoding="utf-8"))
            for archivo in MIGRACIONES:
                if archivo.name >= MIGRACION:
                    break
                admin.execute(archivo.read_text(encoding="utf-8"))
        yield nombre
    finally:
        with psycopg.connect(servidor, autocommit=True) as c:
            c.execute(f'drop database "{nombre}" with (force)')


def _labor(conn, m, codigo, ha=20, **extra):
    cols = ["establecimiento_id", "lote_id", "tipo_labor_id", "fecha", "ha", *extra]
    vals = [m["est"], m["lote"], uno(conn, "select id from tipo_labor where codigo = %s", codigo), "2026-11-20", ha,
            *extra.values()]
    return uno(conn, f"insert into labor ({', '.join(cols)}) values ({', '.join(['%s'] * len(vals))}) returning id",
               *vals)


def _temporales(conn, m, labor_id, personas, dias, pago=None):
    conn.execute("insert into carpida (establecimiento_id, labor_id, personas, dias, pago_dia) "
                 "values (%s, %s, %s, %s, %s)", (m["est"], labor_id, personas, dias, pago))


def _costos(conn, ids):
    return {f[0]: f[1:] for f in conn.execute(
        f"select id, {', '.join(COSTOS)} from labor where id = any(%s)", (list(ids),)).fetchall()}


def _detalle(conn):
    return sorted(conn.execute("select labor_id, personas, dias, pago_dia, pago_dia_usd, costo_usd "
                               "from carpida").fetchall())


def test_las_labores_viejas_con_temporales_conservan_su_costo_y_su_detalle(base_vieja):
    with psycopg.connect(conninfo(base_vieja)) as admin:
        a = crear_establecimiento(admin, "Con referencia")
        b = crear_establecimiento(admin, "Sin referencia")
        ctx(admin, a["dueno"], a["est"])
        ref = uno(admin, "insert into valor_referencia (establecimiento_id, concepto, valor) "
                         "values (%s, 'pago_dia_temporal', 20) returning id", a["est"])
        sin_precio = uno(admin, "insert into producto (establecimiento_id, nombre, categoria, unidad) "
                                "values (%s, 'Herbicida sin precio', 'herbicida', 'l') returning id", a["est"])
        con_ref = _labor(admin, a, "carpida")
        _temporales(admin, a, con_ref, 3, 2)                                   # 3 × 2 × 20 = 120
        con_pago = _labor(admin, a, "carpida")
        _temporales(admin, a, con_pago, 3, 2, 30)                              # 3 × 2 × 30 = 180
        admin.execute("insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                      "values (%s, %s, %s, 1, 'l')", (a["est"], con_pago, sin_precio))
        propia = _labor(admin, a, "carpida", personal_propio=True)              # servicio en cero
        otra = _labor(admin, a, "otra", ha=10, descripcion="pisar algodón")
        _temporales(admin, a, otra, 2, 1, 10)                                  # 20
        otra_propia = _labor(admin, a, "otra", ha=10, descripcion="juntar semillas", personal_propio=True)
        ctx(admin, b["dueno"], b["est"])
        incompleta = _labor(admin, b, "carpida")
        _temporales(admin, b, incompleta, 2, 1)                                # sin pago: incompleta
        admin.commit()

        viejas = (con_ref, con_pago, propia, otra, otra_propia, incompleta)
        antes, detalle_antes = _costos(admin, viejas), _detalle(admin)
        assert [antes[i][2] for i in viejas] == [120, 180, 0, 20, 0, None]

    with psycopg.connect(conninfo(base_vieja), autocommit=True) as admin:
        admin.execute((MIGRACIONES[0].parent / MIGRACION).read_text(encoding="utf-8"))

    with psycopg.connect(conninfo(base_vieja)) as admin:
        assert _costos(admin, viejas) == antes
        assert _detalle(admin) == detalle_antes
        # el pago por día queda, archivado
        assert admin.execute("select concepto, valor, archivado_en is not null from valor_referencia where id = %s",
                             (ref,)).fetchone() == ("pago_dia_temporal", 20, True)
        assert dict(admin.execute("select codigo, costeo from tipo_labor where codigo in ('carpida', 'otra')")
                    .fetchall()) == {"carpida": "por_ha", "otra": "costo_dicho"}

        # recálculos permitidos: un valor de la carpida nuevo y el precio que faltaba
        ctx(admin, a["dueno"], a["est"])
        carpida = uno(admin, "select id from tipo_labor where codigo = 'carpida'")
        admin.execute("insert into valor_referencia (establecimiento_id, concepto, tipo_labor_id, valor) "
                      "values (%s, 'servicio_labor', %s, 50)", (a["est"], carpida))
        admin.execute("select app.fijar_precio_pendiente(%s, 6)", (sin_precio,))
        despues = _costos(admin, viejas)
        for i in (con_ref, propia, otra, otra_propia):
            assert despues[i] == antes[i]
        assert despues[con_pago][2] == 180                                    # el servicio no cambia
        assert (despues[con_pago][3], despues[con_pago][4], despues[con_pago][6]) == (120, 300, False)
        ctx(admin, b["dueno"], b["est"])
        admin.execute("insert into valor_referencia (establecimiento_id, concepto, tipo_labor_id, valor) "
                      "values (%s, 'servicio_labor', %s, 50)", (b["est"], carpida))
        assert _costos(admin, [incompleta])[incompleta] == antes[incompleta]   # sigue incompleta: no se mezcla
        assert _detalle(admin) == detalle_antes

        # una carpida nueva en el mismo establecimiento ya va por ha
        ctx(admin, a["dueno"], a["est"])
        nueva = _labor(admin, a, "carpida")
        assert _costos(admin, [nueva])[nueva][2] == 1000                       # 20 ha × 50
        # y una vieja se anula como cualquier labor (RN-09)
        admin.execute("update labor set anulada_en = now(), anulada_por = %s where id = %s", (a["dueno"], con_ref))
        admin.rollback()
