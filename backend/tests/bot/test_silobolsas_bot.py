"""Silobolsas por WhatsApp: cargar, corregir, deshacer y consultar (23/12/2026; docs/mejoras-diciembre, punto A).

RN-33, RN-09, RF-43, RF-38; RB-02, RB-05, RB-07, RB-08, RB-10, RB-17, RB-18, RB-25; RNF-01, RNF-16. El reloj de los
tests está en el jueves 3/12/2026.
"""
from datetime import date
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo.bot.cargas.silobolsa import Silobolsa, a_toneladas, es_la_casa, nombre_dicho
from micampo.bot.formato import formatear
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import silobolsas as silo
from micampo.operaciones.valores import listar_cultivos

CLAVES = ("nombre", "en_la_casa", "lote", "campo", "grano", "variedad", "cantidad", "unidad", "cuantas",
          "cantidad_es_total", "humedad", "lote_origen", "campo_origen", "sin_lote_origen", "fecha_dicha", "stock_vacia")
GIRASOL = {"grano": "girasol", "cantidad": 120, "unidad": "t"}


def extraccion(**kw):
    assert set(kw) <= {*CLAVES, "accion", "opcion"}
    return {**dict.fromkeys(CLAVES), **kw}


def armar(admin, pool, nombre, campos):
    e = crear_establecimiento(admin, nombre)
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    admin.execute("delete from lote where id = %s", (e["lote"],))
    admin.execute("delete from campo where id = %s", (e["campo"],))
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        for campo, lotes in campos.items():
            id_campo = c.crear_campo(conn, campo)
            for lote in lotes:
                e[f"{campo}/{lote}"] = c.crear_lote(conn, id_campo, lote, "50")
        e["cultivos"] = {x.nombre: x.id for x in listar_cultivos(conn)}
    return e


@pytest.fixture
def est(admin, pool):
    return armar(admin, pool, "Bot silobolsas", {"Campo Casa": ["Molino"], "Sanchez": ["Lote 4", "Lote 5"],
                                                 "Kusmac": ["Lote 4"]})


@pytest.fixture
def decir(worker, canal, enviar, est, modelo):
    """Un mensaje con lo que extrae el modelo. Devuelve la respuesta del bot."""
    def _decir(texto, quien="dueno", **extraido):
        if extraido:
            modelo.extracciones[texto] = extraccion(**extraido)
            modelo.clasificaciones.setdefault(texto, Clasificacion("carga", [FragmentoCarga("silobolsa", texto)]))
        enviar(est["tel_" + quien], texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _decir


@pytest.fixture
def cargar(pool, est):
    """Una silobolsa ya cargada desde el panel."""
    def _cargar(nombre, toneladas="100", cultivo="Soja", lote=None, quien="dueno", fecha=date(2026, 12, 1)):
        with transaccion(pool, est[quien], est["est"], "panel") as conn:
            return silo.cargar_silobolsa(conn, silo.preparar_silobolsa(
                hoy=date(2026, 12, 3), fecha=fecha, nombre=nombre, cultivo_id=est["cultivos"][cultivo],
                toneladas=toneladas, lote_id=est[lote] if lote else None))
    return _cargar


def guardadas(admin, est, vigentes=True):
    return admin.execute(
        "select s.nombre, l.nombre, k.nombre, m.kg, s.fecha, s.variedad, s.humedad_pct, o.nombre, s.origen "
        "from silobolsa s join cultivo k on k.id = s.cultivo_id join movimiento_grano m on m.silobolsa_id = s.id "
        "left join lote l on l.id = s.lote_id left join lote o on o.id = s.lote_origen_id "
        "where s.establecimiento_id = %s and (s.anulada_en is null) = %s order by s.creado_en, s.nombre",
        (est["est"], vigentes)).fetchall()


# Lo que se dice, con reglas fijas ----------------------------------------------------------------------------------

@pytest.mark.parametrize("dicho, nombre", [
    ("silobolsa 3", "Silobolsa 3"), ("Silo bolsa número 3", "Silobolsa 3"), ("la 3", "Silobolsa 3"), ("3", "Silobolsa 3"),
    ("n° 07", "Silobolsa 7"), ("la del fondo", "La del fondo"), ("bolsa 12", "Silobolsa 12"),
    ("silobolsa", None), ("la bolsa", None), ("  ", None), (None, None),
])
def test_el_nombre_dicho(dicho, nombre):
    assert nombre_dicho(dicho) == nombre


@pytest.mark.parametrize("dicho, es", [
    ("casa", True), ("en la casa", True), ("En el casco.", True), ("las casas", True), ("campo casa", False),
    ("lote molino de la casa", False), ("", False), (None, False),
])
def test_la_casa(dicho, es):
    assert es_la_casa(dicho) is es


@pytest.mark.parametrize("cantidad, unidad, t", [
    (120, "t", "120"), (120, None, "120"), (120000, "kg", "120"), (1200, "qq", "120"), (85.5, "t", "85.5"),
    (500, "t", "500"), (None, "t", None),
])
def test_las_toneladas(cantidad, unidad, t):
    assert a_toneladas(cantidad, unidad) == t


# Cargar ------------------------------------------------------------------------------------------------------------

def test_carga_completa(admin, est, decir):
    texto = decir("Armamos la silobolsa 3 en el lote 5 con 120 toneladas de girasol, humedad 10 y medio", **GIRASOL,
                  nombre="silobolsa 3", lote="lote 5", humedad=10.5)
    assert texto == ("Silobolsa 3: 120 t de girasol en Lote 5 (Sanchez) el jueves 3/12/2026.\nHumedad: 10,5%.\n"
                     "Grano del lote: Lote 5 (Sanchez).\n"
                     "No hay silobolsas vacías cargadas. No se descuenta stock ni se suma gasto.\n"
                     "¿La cargo? Si algo está mal, decime qué cambia.")
    assert guardadas(admin, est) == []                                     # nada antes del «Sí» (RB-07)
    assert decir("Sí") == "Listo, cargué la silobolsa: Silobolsa 3, 120 t de girasol en Lote 5 (Sanchez) el jueves 3/12/2026."
    assert guardadas(admin, est) == [("Silobolsa 3", "Lote 5", "Girasol", Decimal("120000"), date(2026, 12, 3), None,
                                      Decimal("10.5"), "Lote 5", "bot")]


def test_queda_unida_a_su_mensaje_y_no_se_carga_dos_veces(admin, est, decir):
    decir("silobolsa lote 5", **GIRASOL, lote="5")
    decir("Sí")
    decir("Sí")
    assert len(guardadas(admin, est)) == 1
    assert admin.execute("select m.texto from silobolsa s join mensaje_bot m on m.id = s.mensaje_id "
                         "where s.establecimiento_id = %s", (est["est"],)).fetchone() == ("silobolsa lote 5",)


def test_se_pregunta_lo_que_falta_de_a_un_dato(admin, est, decir):
    texto = decir("armamos una silobolsa", fecha_dicha="ayer")
    assert texto.startswith("¿Dónde está la silobolsa?\n1. En la casa\n2. ")
    assert {x[3:] for x in texto.split("\n")[1:]} == {"En la casa", "Molino (Campo Casa)", "Lote 4 (Kusmac)",
                                                      "Lote 4 (Sanchez)", "Lote 5 (Sanchez)"}
    assert decir("en la casa") == "¿Qué grano tiene?"
    assert decir("sorgo") == "¿Cuántas toneladas tiene?"
    assert decir("son 150") == ("Silobolsa 1: 150 t de sorgo en la casa el miércoles 2/12/2026.\n"
                                "No hay silobolsas vacías cargadas. No se descuenta stock ni se suma gasto.\n"
                                "¿La cargo? Si algo está mal, decime qué cambia.")
    decir("dale")
    assert [f[:4] for f in guardadas(admin, est)] == [("Silobolsa 1", None, "Sorgo", Decimal("150000"))]


def test_el_lugar_se_elige_por_numero_o_por_nombre(est, decir):
    decir("una silobolsa", **GIRASOL)
    assert "en Lote 5 (Sanchez) el" in decir("en el lote 5")
    decir("cancelar")
    decir("otra silobolsa", **GIRASOL)
    assert "en la casa el" in decir("1")


def test_un_lote_que_esta_en_dos_campos_se_pregunta_sin_la_casa(est, decir):
    texto = decir("silobolsa en el 4", **GIRASOL, lote="lote 4")
    assert texto.startswith("¿Dónde está la silobolsa?\n1. ") and "En la casa" not in texto and "3. " not in texto
    assert "en Lote 4" in decir("el de Kusmac")


def test_un_lote_que_no_existe(est, decir):
    texto = decir("silobolsa en el 9", **GIRASOL, lote="lote 9")
    assert texto.startswith("No encontré el lote «lote 9». ¿Dónde está la silobolsa?\n1. En la casa\n")


def test_la_casa_no_es_el_campo_casa(admin, est, decir):
    assert "en la casa el" in decir("silobolsa en la casa", **GIRASOL, en_la_casa=True)
    decir("cancelar")
    assert "en la casa el" in decir("silobolsa casa", **GIRASOL, campo="casa")
    decir("cancelar")
    assert "en Molino (Campo Casa) el" in decir("en el lote molino de la casa", **GIRASOL, lote="molino", campo="Casa",
                                   en_la_casa=True)


def test_en_la_casa_no_se_pregunta_de_que_lote_es(admin, est, decir):
    texto = decir("silobolsa casa", **GIRASOL, en_la_casa=True)
    assert "Grano del lote" not in texto
    decir("Sí")
    assert guardadas(admin, est)[0][7] is None


def test_el_lote_del_grano_dicho(admin, est, decir):
    assert "Grano del lote: Lote 5 (Sanchez)." in decir("silobolsa casa del 5", **GIRASOL, en_la_casa=True, lote_origen="lote 5")
    decir("Sí")
    assert guardadas(admin, est)[0][1] is None and guardadas(admin, est)[0][7] == "Lote 5"


def test_el_lote_del_grano_que_no_se_encuentra_avisa_y_no_frena(admin, est, decir):
    texto = decir("silobolsa casa del 9", **GIRASOL, en_la_casa=True, lote_origen="lote 9")
    assert "Ojo: no encontré el lote «lote 9»" in texto and texto.endswith("decime qué cambia.")
    decir("Sí")
    assert guardadas(admin, est)[0][7] is None


def test_grano_de_varios_lotes_no_se_anota(admin, est, decir):
    assert "Grano del lote" not in decir("silobolsa 5, varios", **GIRASOL, lote="5", sin_lote_origen=True)
    decir("Sí")
    assert guardadas(admin, est)[0][1] == "Lote 5" and guardadas(admin, est)[0][7] is None


def test_cambiar_de_lote_cambia_el_origen_propuesto(est, decir):
    decir("silobolsa en el 5", **GIRASOL, lote="5")
    texto = decir("no, está en el molino", lote="molino")
    assert "en Molino (Campo Casa) el" in texto and "Grano del lote: Molino (Campo Casa)." in texto


@pytest.mark.parametrize("grano, cultivo", [("girasol alto oleico", "Girasol"), ("sorgo granífero", "Sorgo"),
                                            ("MAIZ", "Maíz")])
def test_el_grano_por_su_nombre(est, decir, grano, cultivo):
    assert f"100 t de {cultivo.lower()} " in decir("silobolsa", en_la_casa=True, grano=grano, cantidad=100)


def test_un_grano_desconocido(est, decir):
    texto = decir("silobolsa de colza", en_la_casa=True, grano="colza", cantidad=100)
    assert texto.startswith("No conozco el grano «colza». Puede ser ") and texto.endswith("¿Qué grano tiene?")


# Cantidad ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cantidad, unidad", [(120000, "kg"), (1200, "qq")])
def test_kilos_y_quintales_se_pasan_a_toneladas(est, decir, cantidad, unidad):
    assert "120 t de girasol" in decir("silobolsa", en_la_casa=True, grano="girasol", cantidad=cantidad, unidad=unidad)


def test_mas_de_500_toneladas_pregunta_si_eran_kilos(admin, est, decir):
    texto = decir("silobolsa de 120000", en_la_casa=True, grano="girasol", cantidad=120000)
    assert texto == "120.000 toneladas es mucho para una sola silobolsa. ¿Son 120.000 kilos (120 t)?"
    assert guardadas(admin, est) == []
    assert "120 t de girasol" in decir("Sí")
    assert guardadas(admin, est) == []                       # ese «Sí» era por los kilos, no por la carga
    decir("Sí")
    assert guardadas(admin, est)[0][3] == Decimal("120000")


def test_si_no_eran_kilos_se_preguntan_las_toneladas(est, decir):
    decir("silobolsa de 120000", en_la_casa=True, grano="girasol", cantidad=120000)
    assert decir("no") == "¿Cuántas toneladas tiene?"
    assert "180 t de girasol" in decir("180 toneladas")


def test_no_son_kilos_no_se_toma_como_un_si(est, decir):
    decir("silobolsa de 120000", en_la_casa=True, grano="girasol", cantidad=120000)
    assert "120 t de girasol" not in decir("no son kilos")


def test_600_toneladas_se_preguntan_de_nuevo(est, decir):
    texto = decir("silobolsa de 600", en_la_casa=True, grano="girasol", cantidad=600, unidad="t")
    assert texto == "600 toneladas es mucho para una sola silobolsa. ¿Cuántas toneladas tiene?"
    assert "160 t de girasol" in decir("160.000 kilos")


@pytest.mark.parametrize("cantidad", [0, -5])
def test_una_cantidad_que_no_vale(est, decir, cantidad):
    assert decir("silobolsa", en_la_casa=True, grano="soja", cantidad=cantidad).endswith("¿Cuántas toneladas tiene?")


# Nombre ------------------------------------------------------------------------------------------------------------

def test_sin_nombre_se_propone_el_que_sigue(est, decir, cargar):
    cargar("Silobolsa 1")
    cargar("Silobolsa 2")
    assert decir("silobolsa", **GIRASOL, en_la_casa=True).startswith("Silobolsa 3: ")


def test_un_nombre_que_ya_esta_se_pregunta(est, decir, cargar):
    cargar("silobolsa 3")
    texto = decir("la 3", **GIRASOL, en_la_casa=True, nombre="la 3")
    assert texto.startswith("Ya hay una silobolsa que se llama «Silobolsa 3». ¿Cómo se llama esta?")
    assert decir("la 5").startswith("Silobolsa 5: ")


def test_cualquier_nombre(est, decir, cargar):
    cargar("Silobolsa 3")
    decir("la 3", **GIRASOL, en_la_casa=True, nombre="3")
    assert decir("cualquiera").startswith("Silobolsa 1: ")


def test_un_nombre_propio(admin, est, decir):
    assert decir("la del fondo", **GIRASOL, en_la_casa=True, nombre="la del fondo").startswith(
        "Silobolsa La del fondo: 120 t")
    decir("Sí")
    assert guardadas(admin, est)[0][0] == "La del fondo"


def test_si_el_nombre_propuesto_se_ocupa_antes_del_si_se_vuelve_a_preguntar(admin, est, decir, cargar, canal):
    assert decir("silobolsa", **GIRASOL, en_la_casa=True).startswith("Silobolsa 1: ")
    cargar("Silobolsa 1", quien="encargado")
    assert decir("Sí").startswith("Silobolsa 2: 120 t")
    assert canal.textos()[-2] == "Mientras tanto se cargó otra Silobolsa 1: esta pasa a ser Silobolsa 2."
    assert [f[0] for f in guardadas(admin, est)] == ["Silobolsa 1"]        # no se guardó con un nombre que no se vio
    decir("Sí")
    assert [f[0] for f in guardadas(admin, est)] == ["Silobolsa 1", "Silobolsa 2"]


# Varias ------------------------------------------------------------------------------------------------------------

def test_dos_iguales_se_cargan_juntas(admin, est, decir):
    texto = decir("dos silobolsas de 120", **GIRASOL, lote="5", cuantas=2)
    assert "1. Silobolsa 1: 120 t" in texto and "2. Silobolsa 2: 120 t" in texto
    assert decir("Sí") == ("Listo, cargué las 2:\n- Silobolsa 1, 120 t de girasol en Lote 5 (Sanchez) el jueves 3/12/2026.\n"
                           "- Silobolsa 2, 120 t de girasol en Lote 5 (Sanchez) el jueves 3/12/2026.")
    assert [(f[0], f[3]) for f in guardadas(admin, est)] == [("Silobolsa 1", 120000), ("Silobolsa 2", 120000)]


def test_el_total_se_reparte(est, decir):
    texto = decir("200 toneladas en dos", grano="soja", cantidad=200, cuantas=2, cantidad_es_total=True, en_la_casa=True)
    assert texto.count("100 t de soja") == 2


def test_varias_sin_cantidad_pregunta_cada_una(est, decir):
    assert decir("dos silobolsas de soja", grano="soja", cuantas=2, en_la_casa=True) == \
        "¿Cuántas toneladas tiene cada una?"
    assert decir("110").count("110 t de soja") == 2


def test_demasiadas(est, decir):
    assert decir("cien silobolsas", **GIRASOL, cuantas=100, en_la_casa=True) == \
        "Puedo cargar hasta 20 silobolsas juntas. ¿Cuántas silobolsas cargo?"


def test_dos_distintas_con_el_mismo_numero(est, decir, modelo):
    texto = "la 3 de soja y la 3 de girasol"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("silobolsa", "a"),
                                                            FragmentoCarga("silobolsa", "b")])
    modelo.extracciones["a"] = extraccion(nombre="3", grano="soja", cantidad=100, en_la_casa=True)
    modelo.extracciones["b"] = extraccion(nombre="3", grano="girasol", cantidad=100, en_la_casa=True)
    assert "Ya hay una silobolsa que se llama «Silobolsa 3»" in decir(texto)
    texto = decir("la 4")
    assert "Silobolsa 3: 100 t de" in texto and "Silobolsa 4: 100 t de" in texto


def test_con_una_labor_en_el_mismo_mensaje_la_cosecha_se_avisa(est, decir, modelo, canal):
    texto = "cosechamos el 5 y armamos una silobolsa"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("cosecha", "cosechamos el 5"),
                                                            FragmentoCarga("silobolsa", "s")])
    modelo.extracciones["s"] = extraccion(**GIRASOL, lote="5")
    assert decir(texto).startswith("Silobolsa 1: 120 t de girasol en Lote 5 (Sanchez)")
    assert "Las cosechas" in canal.textos()[-2]


# Corregir, anular --------------------------------------------------------------------------------------------------

def test_corregir_antes_de_confirmar(est, decir):
    decir("silobolsa", **GIRASOL, lote="5", humedad=11, variedad="DK 4065")
    assert "110 t de girasol en Lote 5 (Sanchez)" in decir("son 110 toneladas", cantidad=110)
    assert "en la casa el" in decir("está en la casa", en_la_casa=True)
    assert "miércoles 2/12/2026" in decir("fue ayer", fecha_dicha="ayer")
    texto = decir("sacá la humedad", )
    assert "Humedad" not in texto and "Variedad: DK 4065." in texto


def test_deshacer_anula_la_silobolsa_y_sus_kilos(admin, est, decir):
    decir("silobolsa", **GIRASOL, lote="5")
    decir("Sí")
    assert "Silobolsa 1, 120 t de girasol en Lote 5 (Sanchez)" in decir("deshacer")
    decir("Sí")
    assert guardadas(admin, est) == [] and len(guardadas(admin, est, vigentes=False)) == 1
    assert admin.execute("select count(*) from movimiento_grano where establecimiento_id = %s and anulada_en is null",
                         (est["est"],)).fetchone()[0] == 0


def test_corregir_una_ya_cargada_conserva_el_nombre(admin, est, decir, modelo):
    decir("silobolsa", **GIRASOL, lote="5", nombre="3")
    decir("Sí")
    texto = "me equivoqué, la silobolsa era de 110"
    modelo.extracciones[texto] = extraccion(cantidad=110)
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    assert "Silobolsa 3: 110 t de girasol en Lote 5 (Sanchez)" in decir(texto)
    decir("Sí")
    assert [(f[0], f[3]) for f in guardadas(admin, est)] == [("Silobolsa 3", 110000)]


# Aislamiento y permisos ---------------------------------------------------------------------------------------------

def test_el_encargado_carga_y_consulta(admin, est, decir, modelo):
    decir("silobolsa", quien="encargado", **GIRASOL, lote="5")
    decir("Sí", quien="encargado")
    modelo.clasificaciones["¿qué silobolsas tengo?"] = Clasificacion("consulta")
    modelo.consultas["¿qué silobolsas tengo?"] = {"consulta": "silobolsas"}
    assert "Silobolsa 1: 120 t de girasol" in decir("¿qué silobolsas tengo?", quien="encargado")
    assert len(guardadas(admin, est)) == 1


def test_no_se_ven_los_lotes_ni_las_silobolsas_de_otro(admin, pool, est, decir, modelo):
    otro = armar(admin, pool, "Ajeno", {"Ajeno": ["Secreto"]})
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as conn:
        silo.cargar_silobolsa(conn, silo.preparar_silobolsa(
            hoy=date(2026, 12, 3), fecha=date(2026, 12, 1), nombre="Silobolsa 1", toneladas="99",
            cultivo_id=otro["cultivos"]["Soja"], lote_id=otro["Ajeno/Secreto"]))
    texto = decir("silobolsa en secreto", **GIRASOL, lote="Secreto")
    assert texto.startswith("No encontré el lote «Secreto»") and texto.count("Secreto") == 1
    decir("cancelar")
    assert decir("silobolsa", **GIRASOL, en_la_casa=True).startswith("Silobolsa 1: ")     # el nombre está libre acá
    decir("cancelar")
    modelo.clasificaciones["silobolsas?"] = Clasificacion("consulta")
    modelo.consultas["silobolsas?"] = {"consulta": "silobolsas"}
    assert decir("silobolsas?") == "No tenés silobolsas cargadas."


# Consultas ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def preguntar(decir, modelo):
    def _preguntar(texto, **eleccion):
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        modelo.consultas[texto] = eleccion
        return decir(texto)
    return _preguntar


def test_la_lista(est, cargar, preguntar):
    cargar("Silobolsa 1", "150", "Sorgo")
    cargar("Silobolsa 3", "120", "Girasol", "Sanchez/Lote 5", fecha=date(2026, 12, 2))
    assert preguntar("¿qué silobolsas tengo?", consulta="silobolsas") == (
        "Tenés 2 silobolsas (270 t):\n- Silobolsa 3: 120 t de girasol, en Lote 5 (Sanchez)\n- Silobolsa 1: 150 t de sorgo, en la casa")
    assert preguntar("¿cuánto girasol?", consulta="silobolsas", cultivo="girasol") == (
        "Girasol en silobolsas: 120 t en 1:\n- Silobolsa 3: 120 t, en Lote 5 (Sanchez)")
    assert preguntar("¿cuánto maíz?", consulta="silobolsas", cultivo="maíz") == "No tenés maíz en silobolsas."
    assert preguntar("¿cuánta colza?", consulta="silobolsas", cultivo="colza") == "No conozco el grano «colza»."


def test_una_sola(est, cargar, preguntar):
    cargar("Silobolsa 1", "150", "Sorgo")
    assert preguntar("¿silobolsas?", consulta="silobolsas").startswith("Tenés 1 silobolsa (150 t):")


def test_muchas_se_cortan(est, cargar, preguntar):
    for n in range(1, 13):
        cargar(f"Silobolsa {n}", "10")
    texto = preguntar("¿silobolsas?", consulta="silobolsas")
    assert texto.startswith("Tenés 12 silobolsas (120 t):") and texto.count("\n- ") == 10
    assert texto.endswith("Y 2 más en el panel.")


def test_que_se_hizo_en_el_lote_incluye_la_silobolsa(est, cargar, preguntar):
    cargar("Silobolsa 3", "120", "Girasol", "Sanchez/Lote 5")
    assert "- 1/12/2026: Silobolsa 3, 120 t de girasol." in preguntar(
        "¿qué se hizo en el 5?", consulta="historial", lote="lote 5", pregunta="que_se_hizo", periodo="este_mes")
    assert "- 1/12/2026, Lote 5: Silobolsa 3, 120 t de girasol." in preguntar(
        "¿qué se hizo en Sanchez?", consulta="historial", campo="Sanchez", pregunta="que_se_hizo", periodo="este_mes")


def test_quien_la_cargo(admin, est, cargar, preguntar, decir):
    cargar("Silobolsa 3", "120", "Girasol", "Sanchez/Lote 5", quien="encargado")
    texto = preguntar("¿quién cargó la silobolsa?", consulta="quien_cargo", tipo_carga="silobolsa")
    assert texto.startswith("Silobolsa 3 (120 t de girasol) del 1/12/2026 en el Lote 5 (Sanchez): la cargó ")
    assert "desde el panel" in texto


# Formato de WhatsApp -------------------------------------------------------------------------------------------------

def test_el_formato(est, decir):
    texto = formatear(decir("silobolsa", **GIRASOL, lote="5", nombre="3", humedad=10.5))
    assert texto == ("🌾 *Silobolsa 3:* 120 t de girasol en Lote 5 (Sanchez) el jueves 3/12/2026.\n\n*Humedad:* 10,5%.\n"
                     "*Grano del lote:* Lote 5 (Sanchez).\n\n"
                     "No hay silobolsas vacías cargadas. No se descuenta stock ni se suma gasto.\n\n"
                     "👉 *¿La cargo? Si algo está mal, decime qué cambia.*")
    assert formatear(decir("Sí")) == ("✅ Listo, cargué la silobolsa: Silobolsa 3, 120 t de girasol en Lote 5 (Sanchez) el "
                                      "jueves 3/12/2026. 🌾")


def test_el_formato_de_las_consultas_y_de_varias():
    assert formatear("Tenés 2 silobolsas (270 t):\n- Silobolsa 3: 120 t de girasol, en Lote 5 (Sanchez)").startswith(
        "🌾 *Tenés 2 silobolsas (270 t):*")
    assert formatear("Girasol en silobolsas: 120 t en 1:\n- Silobolsa 3: 120 t, en Lote 5 (Sanchez)").startswith(
        "🌾 *Girasol en silobolsas:* 120 t en 1:")
    assert "*1.* 🌾 *Silobolsa 1:* 120 t" in formatear("Entendí 2 cargas. Revisalas:\n\n1. Silobolsa 1: 120 t de soja.\n\n"
                                                       "2. Silobolsa 2: 120 t de soja.\n\n¿Las cargo?")


def test_el_resumen_de_un_borrador_incompleto():
    datos = Silobolsa().desde_extraccion(extraccion(grano="soja"), date(2026, 12, 3))
    assert Silobolsa().resumen(datos) == "Silobolsa, ? t de soja sin definir dónde el jueves 3/12/2026"


def test_la_ayuda_las_nombra(decir):
    assert decir("ayuda").count("Silobolsas") == 2


# La vacía que se descuenta (28/12/2026; RF-19, RN-15, RN-32, RB-07) -------------------------------------------------------

@pytest.fixture
def comprar(pool, est, dolar_actual):
    from micampo.operaciones import compras, productos
    dolar_actual(1000)

    def _comprar(nombre="Silobolsas", cantidad="4", precio="80"):
        with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
            p = productos.crear_producto(conn, nombre=nombre, categoria="silobolsa", unidad="unidad", sumar_si_existe=True)
            compras.cargar_compra(conn, compras.preparar_compra(
                hoy=date(2026, 12, 3), fecha=date(2026, 12, 1), moneda="USD",
                items=[compras.preparar_item(0, p, None, cantidad, precio)]))
        return p
    return _comprar


@pytest.fixture
def compra_y_arma(decir, modelo):
    """«Compré 10 silobolsas a 80 dólares y puse 1 en el lote 5»: dos cargas de un mensaje, en el orden pedido."""
    from bot.test_compra_bot import extraccion as de_compra
    from bot.test_compra_bot import item

    def _decir(*orden, producto="silobolsas"):
        texto = "compré 10 silobolsas y puse 1"
        modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga(t, t) for t in orden])
        modelo.extracciones["compra"] = de_compra(item(producto, cantidad=10, unidad="unidad", precio=80, precio_por="unidad",
                                                       categoria="silobolsa"), moneda="USD")
        modelo.extracciones["silobolsa"] = extraccion(**GIRASOL, lote="5")
        return decir(texto)
    return _decir


def stock_vacias(admin, est):
    return {n: int(s) for n, s in admin.execute(
        "select p.nombre, coalesce(s.stock, 0) from producto p left join stock_producto s on s.producto_id = p.id "
        "where p.establecimiento_id = %s and p.categoria = 'silobolsa'", (est["est"],)).fetchall()}


def usos(admin, est):
    return admin.execute("select count(*), sum(-cantidad * precio_unitario_usd) from movimiento_stock where "
                         "establecimiento_id = %s and tipo = 'uso' and anulada_en is null", (est["est"],)).fetchone()


def test_armar_descuenta_la_unica_que_hay_y_deshacer_la_devuelve(admin, est, decir, comprar):
    comprar()
    texto = decir("Tengo un silobolsa en el lote 5 con 120 toneladas de girasol", **GIRASOL, lote="5")
    assert "\nDescuenta 1 vacía del stock: Silobolsas.\nGasto del establecimiento: US$ 80." in texto
    assert stock_vacias(admin, est) == {"Silobolsas": 4}
    assert decir("Sí").startswith("Listo, cargué la silobolsa")
    decir("Sí")  # reintento
    assert stock_vacias(admin, est) == {"Silobolsas": 3} and usos(admin, est) == (1, 80)
    decir("deshacer")
    decir("Sí")
    assert stock_vacias(admin, est) == {"Silobolsas": 4} and usos(admin, est)[0] == 0


@pytest.mark.parametrize("orden", [("compra", "silobolsa"), ("silobolsa", "compra")])
def test_comprar_y_armar_en_el_mismo_mensaje(admin, est, compra_y_arma, decir, orden):
    """El caso del 27/12: la vacía recién comprada todavía no existe cuando se pregunta."""
    texto = compra_y_arma(*orden)
    if "Entendí 2 cargas" not in texto:                      # el producto nuevo se confirma primero
        texto = decir("Sí")
    assert "Descuenta 1 vacía del stock: " in texto and "Ojo" not in texto
    assert "Gasto del establecimiento: US$ 80." in texto
    assert decir("Sí").startswith("Listo, cargué las 2:")
    assert list(stock_vacias(admin, est).values()) == [9] and usos(admin, est) == (1, 80)


def test_comprar_mas_de_la_misma_y_armar(admin, est, compra_y_arma, decir, comprar):
    comprar()
    comprar("Silobolsa 6x60", "2")
    assert "¿Qué silobolsa vacía se usó?" in compra_y_arma("compra", "silobolsa")
    assert "Descuenta 1 vacía del stock: Silobolsas." in decir("2")
    decir("Sí")
    assert stock_vacias(admin, est) == {"Silobolsas": 13, "Silobolsa 6x60": 2}


def test_si_se_saca_la_compra_la_vacia_ya_no_sale_de_ahi(admin, est, compra_y_arma, decir):
    texto = compra_y_arma("compra", "silobolsa")
    if "Entendí 2 cargas" not in texto:
        decir("Sí")
    assert "Descuenta" not in decir("la 1 no")
    decir("Sí")
    assert len(guardadas(admin, est)) == 1 and stock_vacias(admin, est) == {}


def test_con_mas_de_una_clase_se_pregunta(admin, est, decir, comprar):
    comprar("Silobolsa 9x75")
    comprar("Silobolsa 6x60")
    assert decir("silobolsa", **GIRASOL, lote="5") == (
        "¿Qué silobolsa vacía se usó?\n1. Silobolsa 6x60\n2. Silobolsa 9x75\n3. Ninguna, no descontar")
    assert "Descuenta 1 vacía del stock: Silobolsa 9x75." in decir("2")
    decir("Sí")
    assert stock_vacias(admin, est) == {"Silobolsa 9x75": 3, "Silobolsa 6x60": 4}


def test_ninguna_no_descuenta(admin, est, decir, comprar):
    comprar("Silobolsa 9x75")
    comprar("Silobolsa 6x60")
    decir("silobolsa", **GIRASOL, lote="5")
    assert "Descuenta" not in decir("ninguna")
    decir("Sí")
    assert len(guardadas(admin, est)) == 1 and usos(admin, est)[0] == 0


def test_dos_armadas_avisan_el_negativo_en_la_que_falta(admin, est, decir, comprar):
    comprar(cantidad="1")
    texto = decir("dos silobolsas", **GIRASOL, lote="5", cuantas=2)
    assert texto.count("Descuenta 1 vacía del stock: Silobolsas.") == 2
    assert texto.count("Ojo: el stock de Silobolsas queda en -1 unidades. Revisalo.") == 1
    decir("Sí")
    assert stock_vacias(admin, est) == {"Silobolsas": -1}


def test_si_aparece_una_vacia_antes_del_si_se_vuelve_a_mostrar(admin, est, decir, comprar):
    """RB-07: no se descuenta algo que no se vio."""
    assert "Descuenta" not in decir("silobolsa", **GIRASOL, lote="5")
    comprar()
    assert "Descuenta 1 vacía del stock: Silobolsas." in decir("Sí")
    assert guardadas(admin, est) == []
    decir("Sí")
    assert stock_vacias(admin, est) == {"Silobolsas": 3}


def test_corregir_una_ya_cargada_no_descuenta_dos_veces(admin, est, decir, modelo, comprar):
    comprar()
    decir("silobolsa", **GIRASOL, lote="5")
    decir("Sí")
    texto = "me equivoqué, la silobolsa era de 110"
    modelo.extracciones[texto] = extraccion(cantidad=110)
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    assert "Descuenta 1 vacía del stock: Silobolsas." in decir(texto)
    decir("Sí")
    assert guardadas(admin, est)[0][3] == 110000 and stock_vacias(admin, est) == {"Silobolsas": 3}
    assert usos(admin, est) == (1, 80)


@pytest.mark.parametrize("aclaracion", ["no es de mi stock", "ya la cargué como usada"])
def test_no_descontar_desde_el_primer_mensaje(admin, est, decir, comprar, aclaracion):
    comprar()
    texto = decir(f"Tengo una silobolsa en la casa, {aclaracion}", **GIRASOL, en_la_casa=True, stock_vacia="no_descontar")
    assert "No se descuenta del stock" in texto and "US$" not in texto
    decir("Sí")
    assert len(guardadas(admin, est)) == 1 and stock_vacias(admin, est) == {"Silobolsas": 4}
    assert usos(admin, est)[0] == 0


def test_puede_aclarar_que_ya_la_desconto_al_confirmar(admin, est, decir, comprar):
    comprar()
    decir("silobolsa", **GIRASOL, lote="5")
    assert "No se descuenta del stock" in decir("ya la cargué como usada", stock_vacia="no_descontar")
    decir("Sí")
    assert len(guardadas(admin, est)) == 1 and usos(admin, est)[0] == 0


def test_sin_stock_ni_precio_se_avisa_y_se_completa_el_gasto_al_poner_precio(admin, pool, est, decir):
    from micampo.operaciones import gastos, productos
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        producto = productos.crear_producto(conn, nombre="Vacía", categoria="silobolsa", unidad="unidad")
    texto = decir("silobolsa", **GIRASOL, lote="5")
    assert "Sin precio" in texto and "queda en -1" in texto and "US$" not in texto
    decir("Sí")
    assert stock_vacias(admin, est) == {"Vacía": -1}
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        assert gastos.gasto_establecimiento(conn, 2026).usos_sin_precio == 1
        productos.fijar_precio_pendiente(conn, producto, "51.235")
        assert gastos.gasto_establecimiento(conn, 2026).total_usd == Decimal("51.24")


def test_si_cambia_el_importe_pide_otro_si(admin, pool, est, decir, comprar):
    from micampo.operaciones import productos
    producto = comprar()
    assert "US$ 80." in decir("silobolsa", **GIRASOL, lote="5")
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        productos.cambiar_precio(conn, producto, "61.50")
    assert "US$ 61,5." in decir("Sí")
    assert not guardadas(admin, est)
    decir("Sí")
    assert usos(admin, est) == (1, Decimal("61.5"))


def test_sin_permiso_de_costos_no_muestra_importes(admin, est, decir, comprar):
    comprar()
    texto = decir("silobolsa", quien="encargado", **GIRASOL, lote="5")
    assert "Descuenta 1 vacía" in texto and "US$" not in texto and "Sin precio" not in texto
    decir("Sí", quien="encargado")
    assert usos(admin, est) == (1, 80)


def test_corregir_un_armado_completado_recupera_su_vacia_aunque_ahora_haya_dos(admin, est, decir, modelo, comprar):
    from herramientas.completar_silobolsas import completar
    decir("silobolsa", **GIRASOL, lote="5")
    decir("Sí")
    bolsa = admin.execute("select id from silobolsa where establecimiento_id = %s", (est["est"],)).fetchone()[0]
    comprar()
    assert completar(admin, {bolsa}) == [bolsa]
    comprar("Otra vacía")
    texto = "me equivoqué, la silobolsa era de 110"
    modelo.extracciones[texto] = extraccion(cantidad=110)
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    assert "Descuenta 1 vacía del stock: Silobolsas." in decir(texto)
    decir("Sí")
    assert guardadas(admin, est)[0][3] == 110000
    assert stock_vacias(admin, est) == {"Silobolsas": 3, "Otra vacía": 4} and usos(admin, est) == (1, 80)


@pytest.mark.parametrize("completada", [False, True])
def test_una_correccion_que_no_cambia_nada_no_rehace_el_gasto(admin, pool, est, decir, modelo, comprar, completada):
    """El precio o el stock de la vacía cambiaron después: eso no es una corrección (RN-10)."""
    from herramientas.completar_silobolsas import completar
    from micampo.operaciones import productos
    if not completada:
        producto = comprar(cantidad="1")
    decir("silobolsa", **GIRASOL, lote="5")
    decir("Sí")
    antes = guardadas(admin, est)
    if completada:
        producto = comprar(cantidad="1")
        bolsa = admin.execute("select id from silobolsa where establecimiento_id = %s", (est["est"],)).fetchone()[0]
        assert completar(admin, {bolsa}) == [bolsa]
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        productos.cambiar_precio(conn, producto, "95")
    texto = "me equivoqué, la silobolsa era de 120"
    modelo.extracciones[texto] = extraccion(cantidad=120)
    modelo.elecciones[texto] = {"accion": "corregir", "cargas": [1]}
    assert "Con eso no cambia nada" in decir(texto)
    decir("Sí")
    assert guardadas(admin, est) == antes and usos(admin, est) == (1, 80)
    assert admin.execute("select count(*) from silobolsa where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


def test_el_gasto_se_muestra_redondeado_como_se_suma(admin, est, decir, comprar):
    comprar(precio="47.125")
    assert "Gasto del establecimiento: US$ 47,13." in decir("silobolsa", **GIRASOL, lote="5")
