"""El bot interpreta cada respuesta con la pregunta que hizo, corta las vueltas sin avance y responde una ayuda fija.

RB-05, RB-07 a RB-09, RB-22, RB-26, RB-27 (ayuda con texto fijo); HU-02. Diseño en
docs/superpowers/specs/2026-12-14-interprete-respuestas-design.md.
"""
import json
from datetime import date

import pytest
from micampo.bot import textos
from micampo.db import transaccion
from micampo.operaciones import productos as prod

from micampo.bot.cargas.labor import Labor
from micampo.bot.worker import Worker

from bot.test_labor_bot import PULVERIZACION, est, extraccion, labores  # noqa: F401 - est es fixture

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

HOY = date(2026, 12, 3)


def como(pool, e):
    return transaccion(pool, e["dueno"], e["est"], "panel")


def conversar(worker, canal, enviar, tel, *mensajes):
    for m in mensajes:
        enviar(tel, m)
        worker.procesar_todo()
    return canal.ultimo()


@pytest.fixture(autouse=True)
def _frases(modelo):
    modelo.extracciones[PULVERIZACION] = extraccion(
        lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer", ha=50,
        insumos=[{"producto": "glifosato", "dosis_ha": 2, "cantidad": None, "unidad": "l"}])


@pytest.fixture
def con_lista(pool, est):
    """Labor con «glifosato» y dos concentraciones: el bot pregunta cuál, con la lista numerada."""
    with como(pool, est) as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
    return est


def test_el_modelo_recibe_la_pregunta_con_la_lista(worker, canal, enviar, con_lista, modelo):
    conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, "ese que te dije")
    assert modelo.preguntas[-1] == ("«glifosato»: ¿cuál?\n1. Glifosato 48% (US$ 4 por litro)\n"
                                    "2. Glifosato 66% (US$ 6 por litro)")


def test_elige_la_opcion_que_entendio_el_modelo(worker, canal, admin, enviar, con_lista, modelo):
    texto = "el que es más fuerte, ese"
    modelo.interpretaciones[texto] = {"opcion": 2}
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, texto)
    assert "- Glifosato 66%: 2 l/ha (100 l en total)." in r.texto and r.texto.endswith("¿La cargo? Si algo está mal, decime qué cambia.")
    assert r.texto.count("\n- ") == 1                         # el elegido no se suma como otro insumo
    conversar(worker, canal, enviar, con_lista["tel_dueno"], "Sí")
    assert len(labores(admin, con_lista)) == 1


@pytest.mark.parametrize("pregunta", ["¿Cuántas ha se trabajaron?", None])
def test_un_numero_suelto_no_es_una_opcion_si_la_pregunta_no_tiene_lista(pregunta):
    """«¿Cuántas ha?»: la «opción 1» que entendió el modelo no puede convertirse en 1 ha."""
    b = {"espera": "dato", "campo": "ha", "pregunta": pregunta}
    assert Worker._opcion_elegida(b, Labor(), {"ha": None}, {"opcion": 1}, HOY) is None


def test_la_opcion_solo_cuenta_si_es_un_numero():
    b = {"espera": "dato", "campo": "lote", "pregunta": "¿En qué lote?\n1. Lote 1\n2. Lote 2"}
    datos = {"opciones_lote": [{"id": "a", "nombre": "Lote 1"}, {"id": "b", "nombre": "Lote 2"}]}
    assert Worker._opcion_elegida(b, Labor(), datos, {"opcion": True}, HOY) is None
    assert Worker._opcion_elegida(b, Labor(), datos, {"opcion": None}, HOY) is None
    assert Worker._opcion_elegida(b, Labor(), datos, {"opcion": 2}, HOY)["lote_id"] == "b"


def test_cancelar_dicho_con_otras_palabras(worker, canal, admin, enviar, con_lista, modelo):
    texto = "no, olvidate, después la cargo yo"
    modelo.interpretaciones[texto] = {"accion": "cancelar"}
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, texto)
    assert r.texto == textos.CANCELADO
    assert labores(admin, con_lista) == []


def test_dos_respuestas_sin_avance_dan_la_salida(worker, canal, admin, enviar, con_lista):
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, "qué se yo")
    assert r.texto.startswith("No entendí «qué se yo». «glifosato»: ¿cuál?")
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], "eh, ni idea")
    assert r.texto.startswith("Sigo sin entenderte. Tengo esto:\nLabor: ")
    assert "Me falta: «glifosato»: ¿cuál?\n1. Glifosato 48%" in r.texto
    assert r.texto.endswith("Respondé solo eso, o Cancelar y la cargás desde el panel.")
    assert r.opciones == ["Cancelar"]
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], "2")   # se puede seguir respondiendo
    assert "- Glifosato 66%: 2 l/ha (100 l en total)." in r.texto
    estado = admin.execute("select estado from mensaje_bot where usuario_id = %s order by creado_en limit 1",
                           (con_lista["dueno"],)).fetchone()[0]
    assert estado == "esperando_confirmacion"


def test_un_dato_que_avanza_vuelve_a_contar_desde_cero(worker, canal, enviar, con_lista):
    conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, "qué se yo", "2")
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], "mmm")
    # Primera vez en la confirmación, no la salida; repite qué se confirma (nota del 17/12/2026).
    assert r.texto.startswith("No entendí «mmm». Tengo esto:\nLabor: Pulverización")
    assert r.texto.endswith("si no la querés, Cancelar.")


def test_la_ayuda_en_medio_de_una_pregunta(worker, canal, enviar, con_lista, modelo):
    texto = "¿y qué te tengo que decir?"
    modelo.interpretaciones[texto] = {"accion": "ayuda"}
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, texto)
    assert r.texto.startswith(textos.AYUDA_PREGUNTA + " «glifosato»: ¿cuál?")


def test_la_opcion_fuera_de_rango_no_rompe(worker, canal, enviar, con_lista, modelo):
    modelo.interpretaciones["la novena"] = {"opcion": 9}
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION, "la novena")
    assert r.texto.startswith("No entendí «la novena». «glifosato»: ¿cuál?")


def test_el_modelo_no_confirma(worker, canal, admin, enviar, est, modelo):
    """En la confirmación, solo el «Sí» por reglas carga. Dos respuestas que no cambian nada dan la salida con los
    tres botones; nada se guarda."""
    conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "re bien todo eso che")
    assert r.texto.startswith("No entendí «re bien todo eso che». Tengo esto:\nLabor: Pulverización")
    # «joya joya» ya es un Sí por reglas (decisión del 15/12/2026: el sí repetido o con muletillas).
    r = conversar(worker, canal, enviar, est["tel_dueno"], "a ver qué onda")
    assert r.texto.startswith("Sigo sin entenderte. Tengo esto:\nLabor: Pulverización")
    assert r.opciones == ["Sí", "Corregir", "Cancelar"]
    assert labores(admin, est) == []
    conversar(worker, canal, enviar, est["tel_dueno"], "y bueno")
    assert modelo.preguntas[-1].startswith("Labor: Pulverización")   # la confirmación, no el «no te entendí»


def test_un_borrador_sin_pregunta_guardada_sigue_andando(worker, canal, admin, enviar, con_lista):
    """Los borradores guardados antes de este cambio no tienen «pregunta» ni «intentos»."""
    conversar(worker, canal, enviar, con_lista["tel_dueno"], PULVERIZACION)
    admin.execute("update mensaje_bot set borrador = borrador - 'pregunta' - 'intentos' "
                  "where usuario_id = %s and estado = 'esperando_confirmacion'", (con_lista["dueno"],))
    r = conversar(worker, canal, enviar, con_lista["tel_dueno"], "2")
    assert "- Glifosato 66%" in r.texto
    borrador = admin.execute("select borrador from mensaje_bot where usuario_id = %s and "
                             "estado = 'esperando_confirmacion'", (con_lista["dueno"],)).fetchone()[0]
    assert borrador["pregunta"].startswith("Labor: ")


def test_la_ayuda_responde_lo_que_hace_el_bot(worker, canal, admin, enviar, est, modelo):
    m = enviar(est["tel_dueno"], "¿Qué puedo cargar?")
    worker.procesar_todo()
    assert canal.ultimo().texto == textos.ayuda("Establecimiento de prueba", None)
    assert [x[0] for x in modelo.llamadas] == ["clasificar"]      # una sola llamada al modelo
    assert admin.execute("select estado from mensaje_bot where id = %s", (m,)).fetchone()[0] == "consulta_respondida"
    paso = admin.execute("select detalle from evento_bot where mensaje_id = %s and paso = 'borrador'",
                         (m,)).fetchone()[0]
    assert (json.loads(paso) if isinstance(paso, str) else paso) == {"intencion": "ayuda"}
