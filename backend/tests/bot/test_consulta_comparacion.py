"""Lo que se le puede preguntar al bot sobre la cosecha: el detalle de cada lote, comparar lotes, variedades e insumos, ventas,
alquiler y resumen (pedido de Maxi del 29/12/2026; RB-17, RB-18). Acá la elección del modelo viene dada: se prueban los números.

Lo cosechado, para seguir las cuentas a mano:
  Lote 1 (Sánchez, 50 ha, ACA 861, cipermetrina): 110 t al 11%       -> 2.200 kg/ha
  Lote 2 (Sánchez, 70 ha, ACA 861): 60 t al 13,5% y 59 t al 12%      -> 1.700 kg/ha y 12,8%
  Lote 3 (Sánchez, 80 ha, SYN 3970, boro): 104 t vendidas a US$ 340  -> 1.300 kg/ha
  Las 80 (Belgrano, 80 ha, SYN 3970, cipermetrina): 90 t y 70 t vendidas sin precio -> 2.000 kg/ha
  Lote frente (Casa, 77 ha, soja): 169,4 t -> 2.200 kg/ha.  Lote molino (Casa, 110 ha, soja): sin cosechar
"""
import copy
from datetime import date
from decimal import Decimal

import pytest
from bot.test_casos import armar_establecimiento
from micampo.bot import consultas
from micampo.bot.consulta_comparacion import OTRAS_DIFERENCIAS, SIN_PERMISO_COSTOS, SIN_PERMISO_MARGEN
from micampo.bot.consulta_ventas import SIN_PERMISO, SOLO_KILOS
from micampo.db import transaccion
from micampo.operaciones import analisis

HOY = date(2026, 12, 3)
S, B, C = "Campo Sanchez", "Belgrano", "Campo Casa"


def _siembra(campo, lote, cultivo, variedad, gasto):
    return {"campo": campo, "lote": lote, "cultivo": cultivo, "variedad": variedad, "gasto_ha": gasto}


ESCENA = {
    "siembras": [_siembra(S, "Lote 1", "Girasol", "ACA 861", 60), _siembra(S, "Lote 2", "Girasol", "ACA 861", 60),
                 _siembra(S, "Lote 3", "Girasol", "SYN 3970", 90), _siembra(B, "Las 80", "Girasol", "SYN 3970", 60),
                 _siembra(C, "Lote frente", "Soja", "DM 60i62", 50), _siembra(C, "Lote molino", "Soja", "DM 75i75", 50)],
    "productos": [{"nombre": "Cipermetrina 25%", "categoria": "insecticida", "unidad": "l"},
                  {"nombre": "Boro", "categoria": "fertilizante", "unidad": "l"},
                  {"nombre": "Azufre", "categoria": "fertilizante", "unidad": "kg"}],
    "aplicaciones": [{"campo": S, "lote": "Lote 1", "producto": "Cipermetrina 25%", "dosis": 0.2},
                     {"campo": B, "lote": "Las 80", "producto": "Cipermetrina 25%", "dosis": 0.2},
                     {"campo": S, "lote": "Lote 3", "producto": "Boro", "dosis": 1}],
    "referencias": [{"cultivo": "Girasol", "precio": 350, "flete": 50, "cosecha": 60, "gasto_total": 200},
                    {"cultivo": "Soja", "precio": 300, "flete": 50, "cosecha": 60, "gasto_total": 250}],
    "alquileres": [{"campo": S, "modo": "alquilado_pct", "alquiler": 20}, {"campo": B, "modo": "propio"}, {"campo": C, "modo": "propio"}],
    "cosechas": [{"campo": S, "lote": "Lote 1", "t": 110, "silobolsa": "Sanchez-01", "humedad": 11},
                 {"campo": S, "lote": "Lote 2", "t": 60, "silobolsa": "Sanchez-01", "humedad": 13.5},
                 {"campo": S, "lote": "Lote 2", "t": 59, "acopio": "Unión Agrícola", "humedad": 12},
                 {"campo": S, "lote": "Lote 3", "t": 104, "vendida": True, "precio": 340, "comprador": "Molinos", "humedad": 10.5},
                 {"campo": B, "lote": "Las 80", "t": 90, "silobolsa": "Belgrano-01", "humedad": 11.5},
                 {"campo": B, "lote": "Las 80", "t": 70, "vendida": True, "comprador": "Cargill"},
                 {"campo": C, "lote": "Lote frente", "t": 169.4, "silobolsa": "Casa-01", "humedad": 14}],
    "salidas": [{"tipo": "venta", "silobolsa": "Sanchez-01", "t": 50, "precio": 355, "comprador": "Molinos"},
                {"tipo": "alquiler", "silobolsa": "Sanchez-01", "t": 20, "campo": S},
                {"tipo": "ajuste", "silobolsa": "Belgrano-01", "t": 2, "motivo": "consumo"}],
}


@pytest.fixture
def armar(admin, pool, dolar_actual):
    def _armar(**cambios):
        dolar_actual(1000)
        est = armar_establecimiento(admin, copy.deepcopy(ESCENA) | cambios, pool)

        def responder(consulta, quien="dueno", **eleccion):
            with transaccion(pool, est[quien], est["est"], "bot") as conn:
                return consultas.responder(conn, {"consulta": consulta, **eleccion}, HOY)[0]
        responder.est = est
        return responder
    return _armar


@pytest.fixture
def pedir(armar):
    return armar()


@pytest.fixture
def comparar(pedir):
    return lambda medida="rinde", agrupar="lote", **kw: pedir("comparacion", medida=medida, agrupar=agrupar, **kw)


# Un lote entero -------------------------------------------------------------------------------------------------------

def test_todo_lo_de_un_lote(pedir):
    """Cuántos kilos, a dónde fueron, con qué humedad y qué se vendió. La silobolsa se reparte según lo que puso cada lote."""
    assert pedir("rinde", lote="lote 2").split("\n") == [
        "Cosechado en el Lote 2 (Campo Sanchez), Girasol 2026/27: 119 t, 1.700 kg/ha en 70 ha.",
        "Humedad promedio: 12,8%",
        "A dónde fue:",
        "- 1/12: 60 t a la Silobolsa Sanchez-01, humedad 13,5%",
        "- 1/12: 59 t a Unión Agrícola, humedad 12%",
        "Cómo está hoy:",
        "- Vendido: 17,647 t",
        "- Sin vender: 94,294 t",
        "- Alquiler: 7,059 t"]


def test_lo_que_se_comieron_los_animales_aparece(pedir):
    r = pedir("rinde", lote="Las 80")
    assert "- 1/12: 70 t vendidas a Cargill" in r and "- Vendido: 70 t (70 t sin precio)" in r
    assert "- Sin vender: 88 t" in r and "- Consumo o pérdida: 2 t" in r


def test_el_encargado_ve_los_kilos_y_no_el_comprador_ni_el_precio(pedir):
    r = pedir("rinde", quien="encargado", lote="lote 3")
    assert "104 t, 1.300 kg/ha" in r and "Molinos" not in r and "340" not in r


# Comparar -------------------------------------------------------------------------------------------------------------

def test_cual_rindio_mas(comparar):
    assert comparar(cultivo="girasol").split("\n") == [
        "Rinde por lote, Girasol 2026/27:",
        "El que más rindió fue Lote 1 (Campo Sanchez), con 2.200 kg/ha.",
        "Promedio de todos: 1.761 kg/ha",       # 493 t en 280 ha, no el promedio de los cuatro rindes
        "- Lote 1 (Campo Sanchez): 2.200 kg/ha, 110 t en 50 ha",
        "- Las 80 (Belgrano): 2.000 kg/ha, 160 t en 80 ha",
        "- Lote 2 (Campo Sanchez): 1.700 kg/ha, 119 t en 70 ha",
        "- Lote 3 (Campo Sanchez): 1.300 kg/ha, 104 t en 80 ha",
        "Es con lo cosechado hasta ahora."]


def test_el_que_menos_y_en_quintales(comparar):
    r = comparar(cultivo="girasol", orden="menor", rinde_unidad="qq")
    assert "El que menos rindió fue Lote 3 (Campo Sanchez), con 13 qq/ha." in r and r.index("Lote 3") < r.index("Lote 1 ")


def test_no_mezcla_granos(comparar):
    """Dos granos van aparte: el rinde o los kilos de soja y girasol juntos no dicen nada."""
    r = comparar("kilos")
    assert "\nGirasol 2026/27:" in r and "\nSoja 2026/27:" in r and "En total: 493 t" in r and "662" not in r


def test_dos_lotes_o_dos_campos(comparar):
    r = comparar(lote="lote 1 y lote 2", cultivo="girasol")
    assert "Lote 1" in r and "Lote 2" in r and "Lote 3" not in r and "Las 80" not in r
    r = comparar(agrupar="campo", campo="Sánchez o Belgrano")
    assert "El campo que más rindió fue Belgrano, con 2.000 kg/ha." in r and "Campo Sanchez: 1.665 kg/ha" in r


def test_por_variedad(comparar):
    r = comparar(agrupar="variedad", cultivo="girasol")
    assert "La variedad que más rindió fue ACA 861, con 1.908 kg/ha." in r
    assert "- ACA 861: 1.908 kg/ha, 229 t en 120 ha (2 lotes: Lote 1 y Lote 2)" in r
    assert "- SYN 3970: 1.650 kg/ha, 264 t en 160 ha (2 lotes: Las 80 y Lote 3)" in r


@pytest.mark.parametrize("dicho", ["ACA 861", "el 861", "ACA"])
def test_una_variedad_como_se_la_nombre(comparar, dicho):
    r = comparar(agrupar="variedad", producto=dicho)
    assert "1.908 kg/ha" in r and "SYN" not in r


def test_una_variedad_que_no_esta(comparar):
    assert comparar(agrupar="variedad", producto="Paraíso 1000").startswith("No hay cosechas con la variedad «Paraíso 1000». Las que hay: ACA 861")


def test_sin_la_variedad_cargada(armar):
    siembras = [dict(s) for s in ESCENA["siembras"]]
    del siembras[2]["variedad"]
    r = armar(siembras=siembras)("comparacion", medida="rinde", agrupar="variedad", cultivo="girasol")
    assert "- Sin la variedad anotada: 1.300 kg/ha" in r and "cargá la semilla con su variedad en la siembra" in r
    assert "fue SYN 3970, con 2.000 kg/ha" in r


def test_con_y_sin_un_insumo(comparar):
    r = comparar(agrupar="insumo", producto="cipermetrina").split("\n")
    assert r[1] == "Con Cipermetrina 25% rindieron 590 kg/ha más (un 40%)."        # 2.077 contra 1.487
    assert "- Con Cipermetrina 25%: 2.077 kg/ha, 270 t en 130 ha (2 lotes: Las 80 y Lote 1)" in r
    assert "- Sin Cipermetrina 25%: 1.487 kg/ha, 223 t en 150 ha (2 lotes: Lote 2 y Lote 3)" in r
    assert OTRAS_DIFERENCIAS in r                # no es un ensayo
    assert not any("Soja" in x or "Lote frente" in x for x in r)     # la soja no tiene lotes de los dos lados


def test_una_variedad_contra_el_resto(pedir, admin):
    """«Los lotes con ACA 861, ¿rindieron más que los que no?», aunque la semilla se llame de otra manera."""
    admin.execute("update producto set nombre = 'Semilla propia' where establecimiento_id = %s and variedad = 'ACA 861'", (pedir.est["est"],))
    r = pedir("comparacion", medida="rinde", agrupar="insumo", producto="ACA 861")
    assert "Con ACA 861 rindieron 258 kg/ha más (un 16%)." in r and "(2 lotes: Las 80 y Lote 3)" in r


def test_un_lote_con_dos_cultivos_va_en_dos_renglones(comparar, admin, pedir):
    """Trigo y después soja en el mismo lote: cada uno con su plata, no la suma con el nombre de uno."""
    solos = [x for x in comparar("margen").split("\n") if x.startswith(("- Las 80 ", "- Lote frente"))]
    lote = "(select l.id from lote l join campo c on c.id = l.campo_id where l.establecimiento_id = %s and l.nombre = %s)"
    e = pedir.est["est"]
    admin.execute(f"update ciclo set estado = 'cerrado', fecha_cierre = '2026-12-02' where lote_id = {lote}", (e, "Las 80"))
    admin.execute(f"update ciclo set lote_id = {lote} where lote_id = {lote}", (e, "Las 80", e, "Lote frente"))
    r = comparar("margen")
    juntos = [x for x in r.split("\n") if x.startswith("- Las 80 ")]
    assert len(solos) == len(juntos) == 2 and {x.split(", ")[1].split(":")[0] for x in juntos} == {"Girasol 2026/27", "Soja 2026/27"}
    assert sorted(x.split(": ")[1] for x in juntos) == sorted(x.split(": ")[1] for x in solos)
    assert "El que más plata dejó fue Las 80 (Belgrano), Girasol 2026/27, con" in r and "Las 80 (Belgrano), Girasol 2026/27: " in comparar("gasto")


def test_un_insumo_que_rindio_menos_o_por_categoria(comparar):
    assert "Con Boro rindieron 645 kg/ha menos (un 33%)." in comparar(agrupar="insumo", producto="boro")
    assert "Con insecticidas rindieron 590 kg/ha más" in comparar(agrupar="insumo", producto="insecticida")


def test_un_insumo_que_no_llevo_ninguno_o_no_existe(comparar):
    assert "No hay con qué comparar: ningún lote llevó Azufre." in comparar(agrupar="insumo", producto="azufre", cultivo="girasol")
    assert comparar(agrupar="insumo", producto="kryptonita").startswith("No tengo cargado ningún producto «kryptonita»")
    assert "Decime con qué insumo" in comparar(agrupar="insumo")


def test_la_humedad_pesa_por_kilos(comparar):
    r = comparar("humedad", cultivo="girasol")
    assert "El que salió más húmedo fue Lote 2 (Campo Sanchez), con 12,8%." in r and "- Lote 3 (Campo Sanchez): 10,5%" in r


def test_sin_humedad_cargada_se_dice(armar):
    cosechas = [{k: v for k, v in c.items() if k != "humedad" or c["lote"] != "Lote 1"} for c in ESCENA["cosechas"]]
    r = armar(cosechas=cosechas)("comparacion", medida="humedad", agrupar="lote", cultivo="girasol")
    assert "No entra Lote 1 (Campo Sanchez): falta la humedad." in r


def test_los_margenes_son_los_de_siempre(pedir, comparar, pool):
    """El total, por ha y sobre los costos salen del mismo margen que ve el dueño en cada lote."""
    with transaccion(pool, pedir.est["dueno"], pedir.est["est"], "panel") as conn:
        filas = {f.lote: f for f in analisis.filas(conn, con_margen=True)}
    f = filas["Lote 3"]
    assert (f.queda, f.cuesta) == (f.resultado.margen.queda, f.resultado.margen.entra - f.resultado.margen.queda)
    assert "te deja US$ 6.288" in pedir("margen", lote="lote 3")
    assert "- Lote 3 (Campo Sanchez), Girasol 2026/27: US$ 6.288, US$ 79 por ha; entran US$ 35.360 y cuesta US$ 29.072" in comparar("margen")
    assert "- Lote 3 (Campo Sanchez): 22%, queda US$ 6.288 y costó US$ 29.072" in comparar("margen_pct", cultivo="girasol")


def test_quien_dejo_mas_plata_cambia_segun_como_se_mire(comparar):
    assert "El que más plata dejó fue Las 80 (Belgrano)" in comparar("margen")
    assert "El que más dejó por ha fue Las 80 (Belgrano)" in comparar("margen_ha")
    assert "El que menos plata dejó fue Lote 3 (Campo Sanchez)" in comparar("margen", orden="menor")


def test_con_distintas_hectareas_la_plata_va_por_ha(comparar):
    """Entre variedades, con y sin un insumo, o propios y alquilados, el total lo decide cuántas ha hay de cada lado."""
    assert comparar("margen", "variedad", cultivo="girasol").startswith("Margen por ha por variedad")
    assert "Los que más dejaron por ha fueron los propios" in comparar("margen", "tenencia")


def test_el_gasto_incluye_lo_que_falta_cosechar(comparar):
    r = comparar("gasto")
    assert "- Lote molino (Campo Casa), Soja 2026/27: US$ 12.700, US$ 115 por ha, US$ 2.800 en insumos" in r
    assert "Ojo: hay costos incompletos en" in r           # la cipermetrina y el boro no tienen precio


def test_los_permisos_del_encargado(pedir):
    def como_encargado(medida, agrupar="lote"):
        return pedir("comparacion", quien="encargado", medida=medida, agrupar=agrupar)
    assert "2.200 kg/ha" in como_encargado("rinde") and "12,8%" in como_encargado("humedad")
    assert como_encargado("margen") == como_encargado("costo_tonelada") == como_encargado("rinde", "tenencia") == SIN_PERMISO_MARGEN
    assert como_encargado("gasto") == SIN_PERMISO_COSTOS


def test_una_sola_campana_no_se_compara(comparar):
    assert "Es la única campaña con cosecha cargada" in comparar(agrupar="campana", cultivo="girasol")
    assert "Es la única campaña con cosecha cargada" in comparar(agrupar="campana")


def test_sin_ninguna_cosecha(armar):
    pedir = armar(cosechas=[], salidas=[])
    assert pedir("comparacion", medida="rinde", agrupar="lote").startswith("No hay ninguna cosecha cargada")
    assert pedir("ventas").startswith("No hay ventas") and pedir("resumen").startswith("Todavía no hay ninguna cosecha")


# Ventas, alquiler, resumen y precio -----------------------------------------------------------------------------------

def test_las_ventas(pedir):
    assert pedir("ventas").split("\n") == [
        "Vendido de girasol: 224 t, US$ 53.110.",                      # 50 a 355 y 104 a 340
        "Precio promedio: US$ 344,87 la tonelada, sobre 154 t",
        "Ventas:",
        "- 2/12: 50 t, de Sanchez-01, a Molinos, a US$ 355",
        "- 1/12: 70 t, de Las 80, a Cargill, sin precio",
        "- 1/12: 104 t, de Lote 3, a Molinos, a US$ 340",
        "Ojo: falta el precio de 1 venta (70 t); esa plata no está sumada."]
    assert pedir("ventas", proveedor="molinos").startswith("Vendido de girasol a Molinos: 154 t, US$ 53.110.")
    assert pedir("ventas", cultivo="soja") == "No hay ventas de soja cargadas."


def test_las_ventas_para_el_encargado(pedir):
    r = pedir("ventas", quien="encargado")
    assert "224 t" in r and SOLO_KILOS in r and not any(x in r for x in ("US$", "Molinos", "Cargill"))
    assert pedir("ventas", quien="encargado", proveedor="Molinos") == SOLO_KILOS


def test_el_alquiler_que_falta(pedir):
    r = pedir("alquiler", campo="Sánchez")
    assert "- Le toca: 66,6 t (20% de lo cosechado)\n- Entregado: 20 t\n- Falta: 46,6 t" in r      # el 20% de 333 t
    r = pedir("alquiler", quien="encargado", campo="Sánchez")
    assert "Entregado: 20 t" in r and "20%" not in r and "Falta" not in r


def test_el_alquiler_en_kilos_fijos(armar):
    pedir = armar(alquileres=[{"campo": S, "modo": "alquilado_kg", "alquiler": 300, "cultivo": "Girasol"}, *ESCENA["alquileres"][1:]])
    r = pedir("alquiler", campo="Sánchez")
    assert "- Le toca: 60 t (300 kilos por ha)\n- Entregado: 20 t\n- Falta: 40 t" in r             # 200 ha


def test_el_alquiler_en_kilos_fijos_es_uno_por_campana(armar, admin):
    """Dos cultivos en el mismo lote y la misma campaña pagan una sola vez (decisión del dueño del 29/12/2026)."""
    pedir = armar(alquileres=[{"campo": S, "modo": "alquilado_kg", "alquiler": 300, "cultivo": "Girasol"}, *ESCENA["alquileres"][1:]])
    lote = "(select l.id from lote l join campo c on c.id = l.campo_id where l.establecimiento_id = %s and l.nombre = %s)"
    e = pedir.est["est"]
    admin.execute(f"update ciclo set estado = 'cerrado', fecha_cierre = '2026-12-02' where lote_id = {lote}", (e, "Lote 1"))
    admin.execute(f"update ciclo set lote_id = {lote}, ha_limpias = 50 where lote_id = {lote}", (e, "Lote 1", e, "Lote frente"))
    assert "- Le toca: 60 t (300 kilos por ha)" in pedir("alquiler", campo="Sánchez")       # 200 ha, no 250


def test_el_resumen(pedir):
    r = pedir("resumen")
    assert "Girasol 2026/27:\n- Cosechado: 493 t en 280 de 280 ha sembradas (4 de 4 lotes)\n- Rinde promedio: 1.761 kg/ha" in r
    assert "- Cosechado: 169,4 t en 77 de 187 ha sembradas (1 de 2 lotes)" in r
    assert "- Sin cosecha cargada: Lote molino de Campo Casa (110 ha)" in r
    assert "US$" not in pedir("resumen", quien="encargado")


def test_el_precio_de_referencia(pedir):
    r = pedir("precio", cultivo="girasol")
    assert "- Girasol: US$ 350 la tonelada" in r and "no el de la pizarra" in r
    assert pedir("precio", quien="encargado", cultivo="girasol") == SIN_PERMISO


# Lo guardado y el precio que se dice ----------------------------------------------------------------------------------

def test_cuanta_plata_hay_guardada(pedir):
    r = pedir("silobolsas")
    assert "- Girasol: 247 t a US$ 350 son US$ 86.450\n- Soja: 169,4 t a US$ 300 son US$ 50.820\n- En total: US$ 137.270" in r
    assert "US$" not in pedir("silobolsas", quien="encargado")
    assert "- Girasol: 247 t a US$ 380 son US$ 93.860" in pedir("silobolsas", cultivo="girasol", precio=Decimal(380))


@pytest.mark.parametrize("dicho", ["Sanchez-01", "la bolsa Sánchez 1"])
def test_de_que_lote_es_una_silobolsa(pedir, dicho):
    assert pedir("silobolsas", producto=dicho).split("\n") == [
        "Silobolsa Sanchez-01: 100 t de girasol, en la casa", "Es de:",
        "- Lote 1 (Campo Sanchez): 64,706 t", "- Lote 2 (Campo Sanchez): 35,294 t",      # 110 y 60 de 170
        "Cuánto vale lo guardado:", "- Girasol: 100 t a US$ 350 son US$ 35.000",
        "Es sin descontar flete ni comisión, al precio de referencia."]


def test_lo_que_hay_en_un_acopio(pedir):
    r = pedir("silobolsas", producto="la Unión Agrícola")
    assert r.startswith("En Unión Agrícola hay 59 t de girasol sin vender.\n") and "- Girasol: 59 t a US$ 350 son US$ 20.650" in r
    assert pedir("silobolsas", quien="encargado", producto="la Unión Agrícola") == "En Unión Agrícola hay 59 t de girasol sin vender."


@pytest.mark.parametrize("lugar, vale", [("Sanchez-01", "- Girasol: 100 t a US$ 380 son US$ 38.000"),
                                         ("Unión Agrícola", "- Girasol: 59 t a US$ 380 son US$ 22.420")])
def test_cuanto_vale_lo_de_un_solo_lugar(pedir, lugar, vale):
    """«Si vendo la Sánchez-01 a 380, ¿cuánto me entra?»: solo lo de ahí."""
    r = pedir("silobolsas", producto=lugar, precio=Decimal(380))
    assert vale in r and "Soja" not in r and "En total" not in r
    assert "US$" not in pedir("silobolsas", quien="encargado", producto=lugar, precio=Decimal(380))


def test_un_precio_sin_decir_de_que_grano(pedir):
    """Con dos granos guardados no se le pone a la soja el precio del girasol: se pregunta, como en el margen."""
    assert pedir("silobolsas", precio=Decimal(380)).startswith("¿De qué grano es ese precio?")
    assert "- Soja: 169,4 t a US$ 380" in pedir("silobolsas", producto="Casa-01", precio=Decimal(380))      # ahí hay uno solo
    r = pedir("silobolsas", quien="encargado", precio=Decimal(380))
    assert r.startswith("Tenés 3 silobolsas") and "US$" not in r


def test_un_lugar_sin_grano_o_que_no_esta_se_dice(pedir, admin):
    r = pedir("silobolsas", producto="Acopio Los Pinos")
    assert r.startswith("No encontré grano guardado en «Acopio Los Pinos».\nTenés 3 silobolsas")
    assert pedir("silobolsas", producto="Casa-01", cultivo="girasol").startswith("No encontré girasol guardado en «Casa-01».")
    admin.execute("insert into acopio (establecimiento_id, nombre) values (%s, 'Los Pinos')", (pedir.est["est"],))
    assert pedir("silobolsas", producto="Acopio Los Pinos") == "En Los Pinos no hay grano anotado."


@pytest.mark.parametrize("dicho", ["silobolsas", "las bolsas", "girasol", "el grano guardado"])
def test_lo_que_no_nombra_un_lugar_no_se_busca(pedir, dicho):
    assert pedir("silobolsas", producto=dicho).startswith("Tenés 3 silobolsas")


def test_el_margen_con_el_precio_que_se_dice(pedir):
    """«Si vendo a 380, ¿cuánto me queda?»: el precio dicho va solo a lo que falta vender."""
    r = pedir("margen", lote="lote 1", precio=Decimal(380))
    assert "US$ 380" in r and "US$ 350" not in r and "US$ 355" in r        # lo ya vendido sigue a lo suyo
    assert "340" in pedir("margen", lote="lote 3", precio=Decimal(500)) and "500" not in pedir("margen", lote="lote 3", precio=Decimal(500))
    assert "US$ 500" in pedir("margen", lote="lote molino", precio=Decimal(500))


@pytest.mark.parametrize("medida", ["margen", "margen_ha", "margen_pct"])
def test_el_margen_por_lote_nombra_los_que_no_se_cosecharon(pedir, medida):
    """Caso 104: «los márgenes de todos los lotes» mostraba solo los cosechados, sin decir que faltaba uno."""
    r = pedir("comparacion", medida=medida, agrupar="lote", cultivo="soja")
    assert "Todavía sin cosechar: Lote molino" in r and "«¿cuánto me deja el lote 3?»" in r
    assert "sin cosechar" not in pedir("comparacion", medida=medida, agrupar="lote", cultivo="girasol")


def test_los_sin_cosechar_no_cambian_la_comparacion(pedir):
    """Se nombran, y nada más: no entran en la cuenta ni aparecen en el rinde, ni si se preguntó por otro lote."""
    con, sin = pedir("comparacion", medida="margen", agrupar="lote"), pedir("comparacion", medida="margen", agrupar="cultivo")
    assert con.count("Lote molino") == 1 and "Lote molino" not in sin
    assert "sin cosechar" not in pedir("comparacion", medida="rinde", agrupar="lote")
    assert "sin cosechar" not in pedir("comparacion", medida="margen", agrupar="lote", lote="lote frente")
