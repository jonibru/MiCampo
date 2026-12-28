"""Silobolsas: cargar, listar, sumar por grano, proponer el nombre y anular (RN-33, RN-09, RNF-16; D2 y D9)."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from herramientas.completar_silobolsas import completar, pendientes
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.granos import listar_granos
from micampo.operaciones import campos as c
from micampo.operaciones import silobolsas as s
from micampo.operaciones import gastos, productos, usos

HOY = date(2026, 12, 23)


@pytest.fixture(scope="module")
def pool(app_url):
    pl = crear_pool(app_url)
    yield pl
    pl.close()


def como(pool, e, quien="dueno"):
    return transaccion(pool, e[quien], e["est"], "panel")


@pytest.fixture
def est(admin):
    e = crear_establecimiento(admin, "Silobolsas op")
    e |= {n.lower(): i for i, n in admin.execute("select id, nombre from cultivo").fetchall()}
    return e


def datos(e, **kw):
    return {"hoy": HOY, "fecha": date(2026, 12, 20), "nombre": "Silobolsa 1", "cultivo_id": e["girasol"],
            "toneladas": "120", **kw}


def cargar(conn, e, **kw):
    return s.cargar_silobolsa(conn, s.preparar_silobolsa(**datos(e, **kw)))


def test_se_carga_en_toneladas_y_se_guarda_en_kilos(pool, est):
    with como(pool, est, "encargado") as conn:
        id_ = cargar(conn, est, nombre="  Silobolsa 1 ", toneladas="85,5", lote_id=est["lote"], variedad=" NK 3969 ",
                     humedad="10,54", lote_origen_id=est["lote"])
        x = s.obtener_silobolsa(conn, id_)
    assert (x.nombre, x.fecha, x.lote, x.campo, x.cultivo, x.variedad, x.humedad_pct, x.kg, x.lote_origen,
            x.campo_origen, x.origen, x.creado_por_nombre, x.puede_anular) == (
        "Silobolsa 1", date(2026, 12, 20), "Lote 1", "Campo", "Girasol", "NK 3969", Decimal("10.5"),
        Decimal("85500.00"), "Lote 1", "Campo", "panel", "Encargado", True)


def test_en_la_casa_y_solo_con_lo_obligatorio(pool, est):
    with como(pool, est) as conn:
        x = s.obtener_silobolsa(conn, cargar(conn, est, variedad="  ", humedad=" "))
    assert (x.lote_id, x.lote, x.campo, x.variedad, x.humedad_pct, x.lote_origen_id) == (None,) * 6


@pytest.mark.parametrize("cambio, campo, mensaje", [
    ({"fecha": None}, "fecha", "Falta la fecha."),
    ({"fecha": date(2026, 12, 24)}, "fecha", "La fecha de la silobolsa no puede ser futura."),
    ({"nombre": None}, "nombre", "Falta el nombre."),
    ({"nombre": "\u200b "}, "nombre", "Falta el nombre."),
    ({"nombre": "x" * 61}, "nombre", "El nombre no puede tener más de 60 letras."),
    ({"cultivo_id": None}, "cultivo_id", "Elegí el grano."),
    ({"toneladas": None}, "toneladas", "Falta la cantidad."),
    ({"toneladas": "0"}, "toneladas", "La cantidad tiene que ser más que cero."),
    ({"toneladas": "0.000001"}, "toneladas", "La cantidad tiene que ser más que cero."),
    ({"toneladas": "-3"}, "toneladas", "La cantidad no puede ser negativa."),
    ({"toneladas": "muchas"}, "toneladas", "La cantidad tiene que ser un número."),
    ({"toneladas": "NaN"}, "toneladas", "La cantidad tiene que ser un número."),
    ({"toneladas": "500.01"}, "toneladas", "Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?"),
    ({"variedad": "x" * 121}, "variedad", "La variedad no puede tener más de 120 letras."),
    ({"humedad": "-1"}, "humedad", "La humedad no puede ser negativa."),
    ({"humedad": "100"}, "humedad", "La humedad tiene que ser menos de 100 %."),
    ({"humedad": "99.96"}, "humedad", "La humedad tiene que ser menos de 100 %."),
    ({"humedad": "1e30"}, "humedad", "La humedad tiene que ser menos de 100 %."),
])
def test_datos_que_no_valen(est, cambio, campo, mensaje):
    with pytest.raises(ErrorValidacion) as e:
        s.preparar_silobolsa(**datos(est, **cambio))
    assert (e.value.campo, str(e.value)) == (campo, mensaje)
    assert e.value.codigo == ("parecen_kilos" if "kilos" in mensaje else None)


def test_justo_500_toneladas_y_hoy_valen(est):
    d = s.preparar_silobolsa(**datos(est, toneladas="500", fecha=HOY, humedad="0"))
    assert (d.kg, d.humedad_pct) == (Decimal("500000.00"), Decimal("0.0"))


def test_no_se_repite_el_nombre_y_al_anular_queda_libre(pool, est):
    with como(pool, est) as conn:
        primera = cargar(conn, est, nombre="Fondo")
    with pytest.raises(ErrorValidacion, match="Ya hay una silobolsa con ese nombre") as e, como(pool, est) as conn:
        cargar(conn, est, nombre="FONDO ")
    assert e.value.campo == "nombre"
    with como(pool, est) as conn:
        assert s.hay_silobolsa(conn, " fondo")
        s.anular_silobolsa(conn, primera, "error")
        assert not s.hay_silobolsa(conn, "Fondo")
        cargar(conn, est, nombre="Fondo")


def test_el_nombre_sugerido_es_el_primer_numero_libre(pool, est):
    with como(pool, est) as conn:
        assert s.nombre_sugerido(conn) == "Silobolsa 1"
        uno = cargar(conn, est, nombre="silobolsa 1")
        cargar(conn, est, nombre="La del fondo")
        cargar(conn, est, nombre="Silobolsa 3")
        cargar(conn, est, nombre="Silobolsa 2 bis")
        assert s.nombre_sugerido(conn) == "Silobolsa 2"
        assert s.nombre_sugerido(conn, ("Silobolsa 2",)) == "Silobolsa 4"
        s.anular_silobolsa(conn, uno)
        assert s.nombre_sugerido(conn) == "Silobolsa 1"


def test_lista_y_totales_por_grano(pool, est):
    with como(pool, est) as conn:
        a = cargar(conn, est, nombre="A", fecha=date(2026, 12, 1), toneladas="90")
        b = cargar(conn, est, nombre="B", fecha=date(2026, 12, 20), cultivo_id=est["soja"], toneladas="150")
        d = cargar(conn, est, nombre="D", fecha=date(2026, 12, 20), toneladas="120")
        s.anular_silobolsa(conn, cargar(conn, est, nombre="Z", toneladas="300"))
        lista = s.listar_silobolsas(conn)
        assert {x.id for x in lista[:2]} == {b, d} and lista[2].id == a
        assert [(t.cultivo, t.kg, t.silobolsas) for t in listar_granos(conn).totales] == [
            ("Girasol", Decimal("210000.00"), 2), ("Soja", Decimal("150000.00"), 1)]
        assert {x.id for x in s.listar_silobolsas(conn, est["girasol"])} == {a, d}
        assert s.listar_silobolsas(conn, est["trigo"] if "trigo" in est else uuid.uuid4()) == []


def test_anular_anula_tambien_los_kilos(pool, est, admin):
    with como(pool, est) as conn:
        id_ = cargar(conn, est)
        s.anular_silobolsa(conn, id_, "  repetida ")
    assert admin.execute("select motivo_anulacion, anulada_por from movimiento_grano where silobolsa_id = %s",
                         (id_,)).fetchall() == [("repetida", est["dueno"])]
    with como(pool, est) as conn:
        with pytest.raises(NoExiste, match="ya está anulada"):
            s.obtener_silobolsa(conn, id_)
        with pytest.raises(NoExiste, match="ya está anulada"):
            s.anular_silobolsa(conn, id_)
        assert [x.kg for x in s.silobolsas_por_id(conn, [id_])] == [Decimal("120000.00")]


def test_el_encargado_ve_todas_y_anula_solo_las_suyas(pool, est):
    with como(pool, est) as conn:
        id_ = cargar(conn, est)
    with como(pool, est, "encargado") as conn:
        assert s.obtener_silobolsa(conn, id_).puede_anular is False
    with pytest.raises(SinPermiso, match="Solo podés anular las silobolsas que cargaste vos."), \
            como(pool, est, "encargado") as conn:
        s.anular_silobolsa(conn, id_)


def test_no_se_borra_un_lote_con_silobolsas(pool, est):
    """RN-07."""
    with como(pool, est) as conn:
        lote = c.crear_lote(conn, est["campo"], "Lote 9", "10")
        cargar(conn, est, lote_origen_id=lote)
    with pytest.raises(ErrorValidacion, match="ya tiene cargas"), como(pool, est) as conn:
        c.borrar_lote(conn, lote)


@pytest.mark.parametrize("campo", ["lote_id", "lote_origen_id"])
def test_no_se_usa_un_lote_ni_se_ve_una_silobolsa_de_otro(pool, est, admin, campo):
    otro = crear_establecimiento(admin, "Silobolsas op vecino")
    with como(pool, est) as conn:
        id_ = cargar(conn, est)
    with pytest.raises(NoExiste, match="El lote no existe") as e, como(pool, otro) as conn:
        cargar(conn, est, **{campo: est["lote"]})
    assert e.value.campo == campo
    with como(pool, otro) as conn:
        assert s.listar_silobolsas(conn) == [] and s.silobolsas_por_id(conn, [id_]) == []
        assert s.nombre_sugerido(conn) == "Silobolsa 1"
        with pytest.raises(NoExiste):
            s.obtener_silobolsa(conn, id_)
        with pytest.raises(NoExiste):
            s.anular_silobolsa(conn, id_)


def test_un_cultivo_que_no_existe(pool, est):
    with pytest.raises(NoExiste, match="El cultivo no existe") as e, como(pool, est) as conn:
        cargar(conn, est, cultivo_id=uuid.uuid4())
    assert e.value.campo == "cultivo_id"


def vacia(conn, nombre="Vacía", precio="47.125"):
    return productos.crear_producto(conn, nombre=nombre, categoria="silobolsa", unidad="unidad", precio_usd=precio)


def test_completar_solo_las_revisadas_una_vez_y_anular_devuelve_la_vacia(admin, pool, est):
    with como(pool, est, "encargado") as conn:
        anterior = cargar(conn, est, fecha=date(2026, 4, 25))
        anulada = cargar(conn, est, nombre="Anulada")
        s.anular_silobolsa(conn, anulada)
        otra = cargar(conn, est, nombre="Ajena")
    with como(pool, est) as conn:
        producto = vacia(conn)
        vinculada = cargar(conn, est, nombre="Ya tiene uso", vacia_id=producto)
    ids = {anterior, anulada, vinculada}
    assert {f["id"] for f in pendientes(admin) if f["id"] in ids} == {anterior}
    assert completar(admin, ids) == [anterior]
    assert completar(admin, ids) == []
    assert admin.execute("select silobolsa_id, fecha, creado_por, origen, cantidad, revisar from movimiento_stock "
                         "where silobolsa_id in (%s, %s)", (anterior, otra)).fetchall() == [
        (anterior, date(2026, 4, 25), est["encargado"], "panel", -1, True)]
    with como(pool, est) as conn:
        assert s.silobolsas_vacias(conn)[0].stock == -2
        assert gastos.gasto_establecimiento(conn, 2025).total_usd == Decimal("47.13")
        assert gastos.gasto_establecimiento(conn, 2026).usos == 1
    with como(pool, est, "encargado") as conn:
        s.anular_silobolsa(conn, anterior)
    with como(pool, est) as conn:
        assert s.silobolsas_vacias(conn)[0].stock == -1
        assert gastos.gasto_establecimiento(conn, 2025).total_usd == 0
    assert completar(admin, ids) == []


@pytest.mark.parametrize("motivo", ["sin producto", "varios productos", "posible uso manual"])
def test_completar_lista_las_dudas_y_no_duplica_un_uso_ni_de_otra_fecha(admin, pool, est, motivo):
    with como(pool, est) as conn:
        bolsa = cargar(conn, est)
        if motivo != "sin producto":
            p = vacia(conn)
        if motivo == "varios productos":
            vacia(conn, "Otra vacía")
        if motivo == "posible uso manual":
            manual = usos.cargar_uso(conn, usos.preparar_uso(hoy=HOY, fecha=HOY, cantidad=2, producto_id=p))
    fila = next(f for f in pendientes(admin) if f["id"] == bolsa)
    assert fila["revisar"] == motivo
    if motivo == "posible uso manual":
        assert fila["usos"] == [manual]
    assert completar(admin, {bolsa}) == []
    with como(pool, est) as conn:
        assert s.obtener_silobolsa(conn, bolsa).vacia_id is None


def test_completar_sin_precio_deja_pendiente_el_importe(admin, pool, est):
    with como(pool, est) as conn:
        vacia(conn, precio=None)
        bolsa = cargar(conn, est)
    assert completar(admin, {bolsa}) == [bolsa]
    with como(pool, est) as conn:
        assert gastos.gasto_establecimiento(conn, 2026).usos_sin_precio == 1
