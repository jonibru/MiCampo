"""Listas y quién cargó (pedido y logs del 15/12/2026; RB-17, RB-18, RF-38).

- «Pasame la lista de lotes en preparación para ver cuál siembro», «¿qué lotes tengo con soja?».
- «Mandame los productos que tengo», «¿qué herbicidas tengo?»: con stock y sin precios.
- «¿Quién cargó la pulverización de hoy del lote frente?»: solo el dueño (RF-38).
"""
import re
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot import consultas
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones import campos as c
from micampo.operaciones import labores as lab
from micampo.operaciones import productos as p
from micampo.operaciones.autoria import SOLO_DUENO

HOY = date(2026, 12, 3)


def labor(conn, lote, tipo, fecha, ha, **kw):
    return lab.cargar_labor(conn, lab.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor=tipo, fecha=fecha, ha=ha,
                                                     **kw))


@pytest.fixture
def est(admin, pool, dolar_actual):
    """Campo Casa: Lote frente (77 ha, pulverizado hoy por el encargado) y Lote molino (110 ha, soja sembrada).
    Campo Sanchez: Lote 1 (100 ha, sin ciclo) y Lote 2 (70 ha, pulverizado con glifosato: en preparación)."""
    dolar_actual(1000)
    e = crear_establecimiento(admin, "Bot listas")
    for rol in ("dueno", "encargado"):
        e["tel_" + rol] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e[rol],)).fetchone()[0]
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        c.renombrar_campo(conn, e["campo"], "Campo Sanchez")
        e["lote2"] = c.crear_lote(conn, e["campo"], "Lote 2", "70")
        casa = c.crear_campo(conn, "Campo Casa")
        e["frente"] = c.crear_lote(conn, casa, "Lote frente", "77")
        e["molino"] = c.crear_lote(conn, casa, "Lote molino", "110")
        glifo = p.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4")
        p.crear_producto(conn, nombre="Urea", categoria="fertilizante", unidad="kg", precio_usd="1")
        labor(conn, e["molino"], "siembra", date(2026, 12, 1), "110", cultivo_id=soja)
        labor(conn, e["lote2"], "pulverizacion_mosquito", date(2026, 12, 2), "70",
              insumos=[lab.preparar_insumo(0, glifo, None, "l", "2")])
    with transaccion(pool, e["encargado"], e["est"], "panel") as conn:
        e["pulv_frente"] = labor(conn, e["frente"], "pulverizacion_mosquito", HOY, "77")
    return e


def preguntar(worker, canal, enviar, modelo, tel, texto, eleccion):
    modelo.consultas[texto] = eleccion
    modelo.clasificaciones[texto] = Clasificacion("consulta")
    enviar(tel, texto)
    worker.procesar_todo()
    return canal.ultimo().texto


# Lotes ----------------------------------------------------------------------------------------------------------

def test_lista_de_lotes_en_preparacion(worker, canal, enviar, modelo, est):
    texto = preguntar(worker, canal, enviar, modelo, est["tel_encargado"],
                      "Pasame la lista de lotes en preparación para ver cuál siembro después.",
                      {"consulta": "lotes", "estado_ciclo": "en_preparacion"})
    assert texto == ("Lotes en preparación: 2, 147 ha.\n"
                     "- Lote frente (Campo Casa): en preparación, 77 ha\n"
                     "- Lote 2 (Campo Sanchez): en preparación, 70 ha")


def test_lista_de_lotes_con_soja(worker, canal, enviar, modelo, est):
    texto = preguntar(worker, canal, enviar, modelo, est["tel_dueno"], "¿qué lotes tengo con soja?",
                      {"consulta": "lotes", "cultivo": "soja"})
    assert texto == "Lotes con Soja: 1, 110 ha.\n- Lote molino (Campo Casa): Soja 2026/27, en curso, 110 ha"


def test_todos_los_lotes_de_un_campo(worker, canal, enviar, modelo, est):
    texto = preguntar(worker, canal, enviar, modelo, est["tel_dueno"], "¿qué lotes hay en Sanchez?",
                      {"consulta": "lotes", "campo": "Sanchez"})
    assert texto == ("Tus lotes: 2, 170 ha.\n"
                     "- Lote 1 (Campo Sanchez): sin ciclo, 100 ha\n"
                     "- Lote 2 (Campo Sanchez): en preparación, 70 ha")


def test_ningun_lote_con_ese_filtro(worker, canal, enviar, modelo, est):
    assert preguntar(worker, canal, enviar, modelo, est["tel_dueno"], "¿qué lotes tengo con maíz?",
                     {"consulta": "lotes", "cultivo": "maíz"}) == "No hay lotes con Maíz."


# Productos ------------------------------------------------------------------------------------------------------

def test_lista_de_productos_con_stock_y_sin_precios(worker, canal, enviar, modelo, est):
    texto = preguntar(worker, canal, enviar, modelo, est["tel_encargado"],
                      "mandame los productos que tenes en catalogo", {"consulta": "productos"})
    assert texto == ("Tus productos: 2.\n"
                     "- Glifosato: -140 l (en negativo, revisalo)\n"
                     "- Urea: 0 kg")
    assert "US$" not in texto


def test_productos_de_una_categoria(worker, canal, enviar, modelo, est):
    assert preguntar(worker, canal, enviar, modelo, est["tel_dueno"], "¿qué herbicidas tengo?",
                     {"consulta": "productos", "producto": "herbicidas"}) == \
        "Tus herbicidas: 1.\n- Glifosato: -140 l (en negativo, revisalo)"


# Quién cargó ----------------------------------------------------------------------------------------------------

QUIEN = "¿Quién cargó la pulverización de hoy del lote frente?"
QUIEN_ELIGE = {"consulta": "quien_cargo", "tipo_labor": "pulverizacion", "lote": "lote frente", "periodo": "hoy"}


def test_quien_cargo_la_pulverizacion_de_hoy(worker, canal, enviar, modelo, est):
    texto = preguntar(worker, canal, enviar, modelo, est["tel_dueno"], QUIEN, QUIEN_ELIGE)
    assert re.fullmatch(r"Pulverización con mosquito del 3/12/2026 en el Lote frente \(Campo Casa\): la cargó "
                        r"Encargado desde el panel, el \d+/\d+ a las \d\d:\d\d\.", texto), texto


def test_quien_cargo_varias_lista_las_ultimas(worker, canal, enviar, modelo, est):
    texto = preguntar(worker, canal, enviar, modelo, est["tel_dueno"], "¿quién cargó las pulverizaciones?",
                      {"consulta": "quien_cargo", "tipo_labor": "pulverizacion"})
    lineas = texto.split("\n")
    assert lineas[0] == "Encontré 2 cargas en los últimos 60 días; las últimas:"
    assert lineas[1].startswith("- Pulverización con mosquito del 3/12/2026 en el Lote frente (Campo Casa): la "
                                "cargó Encargado")
    assert lineas[2].startswith("- Pulverización con mosquito del 2/12/2026 en el Lote 2 (Campo Sanchez): la "
                                "cargó Dueño")


def test_quien_cargo_sin_coincidencias(worker, canal, enviar, modelo, est):
    assert preguntar(worker, canal, enviar, modelo, est["tel_dueno"], "¿quién cargó la siembra del lote 1?",
                     {"consulta": "quien_cargo", "tipo_labor": "siembra", "lote": "lote 1"}) == \
        "No encontré cargas así en el Lote 1 (Campo Sanchez) en los últimos 60 días."


def test_quien_cargo_lo_ve_solo_el_dueno(worker, canal, enviar, modelo, est, admin):
    """RF-38: ni el encargado con todo habilitado."""
    admin.execute("update establecimiento set visibilidad_encargado = 'todo' where id = %s", (est["est"],))
    assert preguntar(worker, canal, enviar, modelo, est["tel_encargado"], QUIEN, QUIEN_ELIGE) == SOLO_DUENO


def test_aislamiento_otro_establecimiento(worker, canal, enviar, modelo, est, admin):
    otro = crear_establecimiento(admin, "Bot listas vecino")
    tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (otro["dueno"],)).fetchone()[0]
    assert preguntar(worker, canal, enviar, modelo, tel, "¿quién cargó las pulverizaciones?",
                     {"consulta": "quien_cargo", "tipo_labor": "pulverizacion"}) == \
        "No encontré cargas así en los últimos 60 días."
    assert "Glifosato" not in preguntar(worker, canal, enviar, modelo, tel, "productos", {"consulta": "productos"})


def test_la_ayuda_y_el_no_disponible_nombran_las_consultas_nuevas():
    for frase in ("lotes", "productos", "quién cargó"):
        assert frase in consultas.NO_DISPONIBLE
