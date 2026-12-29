"""La lluvia de cada lote según sus zonas (RF-35, RF-38; pedido del 29/12/2026)."""
from datetime import date
from decimal import Decimal as D

import pytest
from db.helpers import crear_establecimiento
from micampo.db import crear_pool, transaccion
from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso
from micampo.operaciones.campos import (archivar_campo, crear_campo, crear_lote, editar_lote, listar_campos, obtener_campo,
                                        obtener_lote)
from micampo.operaciones.historial import buscar_cargas, historial, zonas_de_lotes
from micampo.operaciones.lluvias import anular_lluvia, cargar_lluvia, lluvia_de_zonas, resumen_lluvia
from micampo.operaciones.puntos_lluvia import archivar_punto, crear_punto, fijar_campos

HOY = date(2026, 12, 22)
AYER = date(2026, 12, 21)


@pytest.fixture(scope="module")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def est(admin):
    return crear_establecimiento(admin, "Zonas op")


@pytest.fixture
def paso(pool, est):
    """Cada paso en su propia transacción: la hora de carga cambia, como en la vida real."""
    def _paso(hacer, rol="dueno"):
        with transaccion(pool, est[rol], est["est"], "panel") as c:
            return hacer(c)
    return _paso


@pytest.fixture
def x(paso):
    """Dos zonas y tres campos: uno de Casa (con un lote en Rivas), otro entre las dos y otro sin zona."""
    ids = {n: paso(lambda c, n=n: crear_punto(c, n)) for n in ("Casa", "Rivas")}
    ids |= {n: paso(lambda c, n=n: crear_campo(c, n)) for n in ("La Loma", "El Medio", "Suelto")}
    for campo, lote in (("La Loma", "L1"), ("La Loma", "L2"), ("El Medio", "M"), ("Suelto", "S")):
        ids[lote] = paso(lambda c: crear_lote(c, ids[campo], lote, "10"))
    paso(lambda c: fijar_campos(c, ids["Casa"], [ids["La Loma"], ids["El Medio"]]))
    paso(lambda c: fijar_campos(c, ids["Rivas"], [ids["El Medio"]]))
    paso(lambda c: editar_lote(c, ids["L2"], zonas=[ids["Rivas"]]))
    return ids


def lluvia(paso, x, lote, desde=AYER, hasta=HOY):
    def leer(c):
        [zonas] = zonas_de_lotes(c, [x[lote]]).values()
        return lluvia_de_zonas(c, desde, hasta, [zonas])[zonas]
    return paso(leer)


def mm(paso, x, *lotes):
    return [sum((d.mm for d in lluvia(paso, x, l)), D(0)) for l in lotes]


def cargar(paso, x, zona, valor, fecha=HOY):
    return paso(lambda c: cargar_lluvia(c, fecha, valor, HOY, x[zona] if zona else None))


def test_cada_lote_cuenta_la_lluvia_de_su_zona(paso, x):
    cargar(paso, x, "Casa", "20")
    cargar(paso, x, "Rivas", "40")
    assert mm(paso, x, "L1", "L2", "M", "S") == [D(20), D(40), D(30), D(30)]
    assert paso(lambda c: resumen_lluvia(c, HOY, HOY).total_mm) == D(30)            # la del establecimiento no cambia


def test_la_general_suma_en_todos(paso, x):
    cargar(paso, x, None, "5")
    assert mm(paso, x, "L1", "L2", "M", "S") == [D(5)] * 4
    cargar(paso, x, "Casa", "20")
    assert mm(paso, x, "L1", "L2", "M", "S") == [D(25), D(5), D(15), D(15)]


def test_la_zona_sin_medicion_cuenta_como_cero_y_se_avisa(paso, x):
    cargar(paso, x, "Rivas", "40")
    [d] = lluvia(paso, x, "L1")
    assert (d.mm, d.zonas, d.sin_medir) == (D(0), ("Casa",), ("Casa",))
    [d] = lluvia(paso, x, "M")
    assert (d.mm, d.sin_medir) == (D(20), ("Casa",))
    [d] = lluvia(paso, x, "S")
    assert (d.mm, d.zonas, d.sin_medir) == (D(20), (), ())


def test_antes_de_que_exista_la_zona_vale_el_promedio_de_todas(paso, x):
    cargar(paso, x, "Casa", "20", AYER)
    x["Molino"] = paso(lambda c: crear_punto(c, "Molino"))
    paso(lambda c: editar_lote(c, x["L2"], zonas=[x["Molino"]]))
    cargar(paso, x, "Casa", "30")
    ayer, hoy = lluvia(paso, x, "L2")
    assert (ayer.mm, ayer.zonas, ayer.sin_medir) == (D(10), (), ())                 # (20 + 0) / 2: Casa y Rivas
    assert (hoy.mm, hoy.zonas, hoy.sin_medir) == (D(0), ("Molino",), ("Molino",))


def test_con_la_zona_archivada_los_dias_viejos_quedan_y_los_nuevos_van_por_el_promedio(paso, x):
    cargar(paso, x, "Casa", "20", AYER)
    paso(lambda c: archivar_punto(c, x["Casa"]))
    cargar(paso, x, "Rivas", "40")
    assert [d.mm for d in lluvia(paso, x, "L1")] == [D(20), D(40)]
    # Entre las dos, de acá en más cuenta la que queda en uso.
    assert [d.mm for d in lluvia(paso, x, "M")] == [D(10), D(40)]


def test_anular_saca_la_lluvia_del_lote(paso, x):
    casa = cargar(paso, x, "Casa", "20")
    cargar(paso, x, "Rivas", "40")
    paso(lambda c: anular_lluvia(c, casa))
    assert mm(paso, x, "L1", "L2") == [D(0), D(40)]


def test_el_historial_del_lote_trae_solo_sus_lluvias(paso, x):
    ids = {z: cargar(paso, x, z, "20") for z in ("Casa", "Rivas", None)}

    def del_historial(lotes, **k):
        return {e.id for e in paso(lambda c: historial(c, [x[l] for l in lotes], AYER, HOY, **k)) if e.tipo == "lluvia"}

    def del_filtro(lote, **k):
        p = paso(lambda c: buscar_cargas(c, AYER, HOY, lote_id=x[lote], **k))
        assert p.total == len(p.cargas)
        return {q.carga.id for q in p.cargas}
    for leer in (lambda l: del_historial([l]), del_filtro):
        assert leer("L1") == {ids["Casa"], ids[None]}
        assert leer("L2") == {ids["Rivas"], ids[None]}
        assert leer("M") == leer("S") == set(ids.values())
    assert del_historial(["L1", "L2"]) == set(ids.values())
    assert del_historial(["L1"], todas_las_lluvias=True) == set(ids.values())
    paso(lambda c: anular_lluvia(c, ids["Casa"]))
    assert del_filtro("L1", anuladas="solo") == {ids["Casa"]} and del_filtro("L2", anuladas="solo") == set()
    assert paso(lambda c: buscar_cargas(c, AYER, HOY).total) == 2                   # sin lote, todas las vigentes


def test_las_zonas_que_valen_para_cada_lote(paso, x):
    def ver(lote):
        l = paso(lambda c: obtener_lote(c, x[lote]))
        return [z.nombre for z in l.zonas], l.zonas_propias
    assert [ver(l) for l in ("L1", "L2", "M", "S")] == [
        (["Casa"], False), (["Rivas"], True), (["Casa", "Rivas"], False), ([], False)]
    paso(lambda c: editar_lote(c, x["L2"], zonas=[]))                                # vuelve a la del campo
    assert ver("L2") == (["Casa"], False)
    paso(lambda c: editar_lote(c, x["L2"], nombre="Otro"))
    assert ver("L2") == (["Casa"], False)


def test_sacar_una_zona_deja_la_otra(paso, x):
    paso(lambda c: fijar_campos(c, x["Casa"], []))
    zonas = {c.nombre: [z.nombre for z in c.zonas] for c in paso(listar_campos) if c.id in x.values()}
    assert zonas == {"La Loma": [], "El Medio": ["Rivas"], "Suelto": []}


def test_no_mas_de_dos_zonas_por_campo_y_no_cambia_ninguno(paso, x):
    molino = paso(lambda c: crear_punto(c, "Molino"))
    with pytest.raises(ErrorValidacion, match="El Medio ya tiene dos zonas: Casa y Rivas"):
        paso(lambda c: fijar_campos(c, molino, [x["Suelto"], x["El Medio"]]))
    assert paso(lambda c: obtener_campo(c, x["Suelto"])).zonas == ()
    with pytest.raises(ErrorValidacion, match="hasta 2"):
        paso(lambda c: editar_lote(c, x["L1"], zonas=[molino, x["Casa"], x["Rivas"]]))
    with pytest.raises(ErrorValidacion, match="dos veces"):
        paso(lambda c: editar_lote(c, x["L1"], zonas=[molino, molino]))


def test_una_zona_archivada_no_se_elige_pero_se_puede_sacar(paso, x):
    paso(lambda c: archivar_punto(c, x["Rivas"]))
    with pytest.raises(ErrorValidacion, match="archivada"):
        paso(lambda c: editar_lote(c, x["L1"], zonas=[x["Rivas"]]))
    with pytest.raises(ErrorValidacion, match="archivada"):
        paso(lambda c: fijar_campos(c, x["Rivas"], [x["El Medio"], x["Suelto"]]))
    paso(lambda c: editar_lote(c, x["L2"], zonas=[x["Rivas"], x["Casa"]]))           # ya la tenía
    paso(lambda c: fijar_campos(c, x["Rivas"], []))
    assert [z.nombre for z in paso(lambda c: obtener_campo(c, x["El Medio"])).zonas] == ["Casa"]


def test_un_campo_archivado_conserva_su_zona(paso, x, admin):
    paso(lambda c: archivar_campo(c, x["El Medio"]))
    paso(lambda c: fijar_campos(c, x["Casa"], [x["La Loma"]]))
    assert [z.nombre for z in paso(lambda c: obtener_campo(c, x["El Medio"])).zonas] == ["Casa", "Rivas"]
    with pytest.raises(ErrorValidacion, match="archivado"):
        paso(lambda c: fijar_campos(c, x["Casa"], [x["La Loma"], x["El Medio"]]))


def test_el_encargado_no_cambia_las_zonas(paso, x):
    with pytest.raises(SinPermiso, match="Solo el dueño"):
        paso(lambda c: fijar_campos(c, x["Casa"], [x["Suelto"]]), "encargado")
    with pytest.raises(SinPermiso, match="Solo el dueño"):
        paso(lambda c: editar_lote(c, x["L1"], zonas=[x["Rivas"]]), "encargado")


def test_no_se_cruzan_dos_establecimientos(paso, x, pool, admin):
    otro = crear_establecimiento(admin, "Zonas op vecino")

    def vecino(hacer):
        with transaccion(pool, otro["dueno"], otro["est"], "panel") as c:
            return hacer(c)
    suyo, zona = vecino(lambda c: crear_campo(c, "Ajeno")), vecino(lambda c: crear_punto(c, "Casa"))
    with pytest.raises(ErrorValidacion, match="no existe"):
        paso(lambda c: fijar_campos(c, x["Casa"], [suyo]))
    with pytest.raises(NoExiste):
        paso(lambda c: fijar_campos(c, zona, []))
    with pytest.raises(ErrorValidacion, match="no existe"):
        paso(lambda c: editar_lote(c, x["L1"], zonas=[zona]))
    cargar(paso, x, "Casa", "20")
    grupo = frozenset([x["Casa"]])
    assert vecino(lambda c: lluvia_de_zonas(c, AYER, HOY, [grupo])) == {grupo: []}
