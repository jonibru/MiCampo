"""Bordes de las órdenes para el plaguero: números extremos, dos personas a la vez, cambios entre que se arma y se hace,
permisos y aislamiento (mejoras de diciembre, punto B; RN-07, RN-09, RN-32, RB-18, RNF-01, RNF-16)."""
import io
import random
import threading
import time
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import ordenes as op
from micampo.operaciones import productos as p
from micampo.operaciones.orden_pdf import generar_pdf
from micampo.operaciones.tachadas import calcular
from operaciones.test_ordenes_op import HOY, anular, como, datos, est, guardar, hacer, pool, ver  # noqa: F401
from pypdf import PdfReader

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


# Cuentas ---------------------------------------------------------------------------------------------------------------

def test_las_tachadas_suman_el_total_con_muchos_datos():
    """Llenas × una llena + la última = total, salvo los redondeos (cada casillero se redondea por separado) y un resto
    menor a media centésima de ha, que no es otra tachada."""
    azar = random.Random(2312)
    for _ in range(20_000):
        ha = D(azar.randint(1, 500_000)) / 100
        tanque = D(azar.choice([10, 40, 600, 2000, 2500, 3000, 3200, azar.randint(1, 10_000)]))
        caldo = D(azar.choice([8, 10, 70, 80, 90, 100, 110, 130, azar.randint(1, 400)]))
        dosis = D(azar.randint(1, int(caldo * 5000))) / 10_000           # la mitad del caldo como mucho
        kilos = D(azar.randint(1, 50_000)) / 10_000
        t = calcular(ha, tanque, caldo, [("l", dosis), ("kg", kilos)])
        caso = (ha, tanque, caldo, dosis, kilos)
        assert t.llenas or t.ha_ultima is not None, caso
        for fila, por_ha, paso in ((t.productos[0], dosis, D("0.001")), (t.productos[1], kilos, D("0.001")),
                                   (t.agua, caldo - dosis, D("0.1"))):
            suma = t.llenas * (fila.llena or 0) + (fila.ultima or 0)
            margen = (t.llenas + 2) * paso / 2 + por_ha * D("0.005")
            assert abs(suma - fila.total) <= margen, caso
            assert min(fila.llena or 0, fila.ultima or 0, fila.total) >= 0, caso
            if fila.llena is not None and fila.ultima is not None:
                assert fila.ultima <= fila.llena, caso


def test_una_ultima_tachada_de_una_centesima_de_ha(pool, est):
    o = guardar(pool, est, ha="60.01")
    t = o.tachadas
    assert (t.llenas, t.ha_ultima, t.productos[0].ultima, t.agua.ultima) == (2, D("0.01"), D("0.025"), D("1.0"))
    assert "2 tachadas de 30 ha y 1 de 0,01 ha" in op.texto_whatsapp(o)


@pytest.mark.parametrize("cambio, campo", [
    ({"ha": "-1"}, "ha"), ({"ha": "NaN"}, "ha"), ({"tanque": "Infinity"}, "tanque"), ({"tanque": "1e20"}, "tanque"),
    ({"caldo": "-100"}, "caldo"), ({"productos": (("glifosato", "-2"),)}, "insumos.0.dosis_ha"),
    ({"productos": (("glifosato", "0,00001"),)}, "insumos.0.dosis_ha"),
    ({"productos": (("glifosato", "1,5,5"),)}, "insumos.0.dosis_ha"),
    ({"productos": (("glifosato", "100000000"),)}, "insumos.0.dosis_ha"),
])
def test_numeros_que_no_valen(pool, est, cambio, campo):
    with pytest.raises(ErrorValidacion) as e:
        guardar(pool, est, **cambio)
    assert e.value.campo == campo


def test_nombres_muy_largos_y_raros_entran_en_el_pdf_de_una_hoja(pool, est):
    with como(pool, est) as conn:
        for n in range(12):
            nombre = f"{n} " + ("Superglifosatoconcentradísimo™" * 4 if n % 2 else "Aceite metilado de soja ⚠ 🌱 " * 4)
            est[f"p{n}"] = p.crear_producto(conn, nombre=nombre[:110], categoria="herbicida", unidad="l")
        lote = c.crear_lote(conn, est["campo"], "El potrero del fondo, pasando el molino viejo " * 3, "80")
    o = guardar(pool, est, lote_id=lote, productos=[(f"p{n}", "1") for n in range(12)])
    pdf = PdfReader(io.BytesIO(generar_pdf(o)))
    assert len(pdf.pages) == 1
    assert "Firma del aplicador" in pdf.pages[0].extract_text()


# Cambios entre que se arma y se hace ---------------------------------------------------------------------------------

def test_con_las_ha_achicadas_no_se_carga_y_diciendo_las_ha_si(pool, admin, est):
    o = guardar(pool, est)
    admin.execute("update lote set ha_limpias = 70 where id = %s", (est["lote"],))
    with pytest.raises(ErrorValidacion) as e:
        hacer(pool, est, o.id)
    assert e.value.campo == "ha"
    assert ver(pool, est, o.id).estado == "pendiente"
    assert hacer(pool, est, o.id, ha="70").labor.ha == 70


def test_un_lote_con_una_orden_pendiente_no_se_borra_y_lo_dice(pool, est):
    with como(pool, est) as conn:
        lote = c.crear_lote(conn, est["campo"], "Nuevo", "80")
    guardar(pool, est, lote_id=lote)
    with pytest.raises(ErrorValidacion, match="no se puede borrar"):
        with como(pool, est) as conn:
            c.borrar_lote(conn, lote)


def test_anular_la_labor_y_volver_a_marcar_varias_veces_no_cambia_el_stock(pool, admin, est):
    o = guardar(pool, est)
    for _ in range(3):
        r = hacer(pool, est, o.id)
        with como(pool, est) as conn:
            lab.anular_labor(conn, r.labor.id)
    hacer(pool, est, o.id)
    assert admin.execute("select stock from stock_producto where producto_id = %s",
                         (est["glifosato"],)).fetchone()[0] == -200


# Dos personas a la vez ------------------------------------------------------------------------------------------------

def a_la_vez(pool, est, primero, segundo):
    """`segundo` arranca con la transacción de `primero` todavía abierta. Devuelve lo que le pasó a `segundo`."""
    resultado = []

    def correr():
        try:
            with como(pool, est, "encargado") as conn:
                segundo(conn)
            resultado.append(None)
        except Exception as e:                                           # noqa: BLE001
            resultado.append(e)
    with como(pool, est) as conn:
        primero(conn)
        hilo = threading.Thread(target=correr)
        hilo.start()
        time.sleep(0.5)                                                  # que llegue hasta el candado
    hilo.join(timeout=20)
    return resultado[0]


def cuantas_labores(admin, est):
    return admin.execute("select count(*) from labor where establecimiento_id = %s and anulada_en is null",
                         (est["est"],)).fetchone()[0]


def test_dos_marcan_como_hecha_a_la_vez_y_se_carga_una_sola(pool, admin, est):
    o = guardar(pool, est, "encargado")
    error = a_la_vez(pool, est, lambda conn: op.hacer_orden(conn, o.id, HOY), lambda conn: op.hacer_orden(conn, o.id, HOY))
    assert isinstance(error, ErrorValidacion) and str(error) == "La orden ya está hecha."
    assert cuantas_labores(admin, est) == 1


def test_anular_mientras_la_marcan_no_deja_una_labor_de_una_orden_anulada(pool, admin, est):
    o = guardar(pool, est, "encargado")
    error = a_la_vez(pool, est, lambda conn: op.hacer_orden(conn, o.id, HOY), lambda conn: op.anular_orden(conn, o.id))
    assert isinstance(error, ErrorValidacion) and "anulá primero la labor" in str(error)
    assert (ver(pool, est, o.id).estado, cuantas_labores(admin, est)) == ("hecha", 1)


def test_marcar_mientras_la_anulan_no_carga_nada(pool, admin, est):
    o = guardar(pool, est, "encargado")
    error = a_la_vez(pool, est, lambda conn: op.anular_orden(conn, o.id), lambda conn: op.hacer_orden(conn, o.id, HOY))
    assert isinstance(error, (ErrorValidacion, NoExiste)) and "anulada" in str(error)
    assert cuantas_labores(admin, est) == 0


def test_dos_ordenes_a_la_vez_no_toman_el_mismo_numero(pool, est):
    error = a_la_vez(pool, est, lambda conn: op.cargar_orden(conn, datos(est)),
                     lambda conn: op.cargar_orden(conn, datos(est)))
    assert error is None
    with como(pool, est) as conn:
        assert sorted(o.numero for o in op.listar_ordenes(conn)) == [1, 2]


# Permisos y aislamiento -----------------------------------------------------------------------------------------------

def test_el_encargado_no_ve_importes_en_los_avisos(pool, admin, est):
    with como(pool, est) as conn:
        est["sinprecio"] = p.crear_producto(conn, nombre="Sin precio", categoria="herbicida", unidad="l")
    o = guardar(pool, est, productos=(("glifosato", "1"), ("sinprecio", "1")), equipo="dron", tanque="40", caldo="10")
    avisos = " ".join(hacer(pool, est, o.id, "encargado").avisos)
    assert "US$" not in avisos and "$" not in avisos and "Sin precio" in avisos


def test_no_se_usa_el_producto_de_otro_establecimiento(pool, admin, est):
    otro = crear_establecimiento(admin, "Órdenes bordes vecino")
    ajeno = admin.execute("insert into producto (establecimiento_id, creado_por, nombre, categoria, unidad) values "
                          "(%s, %s, 'Ajeno', 'herbicida', 'l') returning id", (otro["est"], otro["dueno"])).fetchone()[0]
    with pytest.raises(NoExiste, match="El producto no existe"):
        guardar(pool, {**est, "ajeno": ajeno}, productos=(("ajeno", "1"),))
    o = guardar(pool, est)
    with pytest.raises(ErrorValidacion, match="no está en la orden"):
        hacer(pool, est, o.id, dosis={ajeno: "1"})
    with pytest.raises(NoExiste):
        hacer(pool, {**est, **otro}, o.id)
    with pytest.raises(NoExiste):
        anular(pool, {**est, **otro}, o.id)


def test_cada_establecimiento_numera_las_suyas(pool, admin, est):
    guardar(pool, est)
    otro = crear_establecimiento(admin, "Órdenes bordes otro número")
    otro["x"] = admin.execute("insert into producto (establecimiento_id, creado_por, nombre, categoria, unidad) values "
                              "(%s, %s, 'X', 'herbicida', 'l') returning id", (otro["est"], otro["dueno"])).fetchone()[0]
    assert guardar(pool, otro, productos=(("x", "1"),)).numero == 1
