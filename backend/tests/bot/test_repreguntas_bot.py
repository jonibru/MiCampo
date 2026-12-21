"""Menos idas y vueltas (análisis de repreguntas del 17/12/2026, docs/guia-bot.md).

- Lo que no se entiende se cita: la persona ve qué escuchó el bot.
- Una respuesta que descarta opciones de una lista, sin alcanzar para elegir una, achica la lista en vez de dar
  «No te entendí»; los números de la lista achicada valen, también los que entiende el modelo.
- La confirmación invita a decir directamente qué cambia, sin pasar por el botón Corregir (RB-08, HU-02).
"""
import pytest
from micampo.bot import textos
from micampo.db import transaccion
from micampo.operaciones import productos as prod

from bot.test_labor_bot import PULVERIZACION, est, extraccion, labores  # noqa: F401 - est es fixture

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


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
def tres_glifosatos(pool, est):
    """«glifosato»: ¿cuál? con tres opciones, dos de ellas de 66%."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="6",
                            concentracion_pct="66")
        prod.crear_producto(conn, nombre="Glifosato Premium", categoria="herbicida", unidad="l", precio_usd="7",
                            concentracion_pct="66")
    return est


def _insumo(admin, e):
    return admin.execute(
        "select p.nombre, p.concentracion_pct from labor l join labor_insumo i on i.labor_id = l.id "
        "join producto p on p.id = i.producto_id where l.establecimiento_id = %s", (e["est"],)).fetchone()


def test_la_respuesta_que_descarta_opciones_achica_la_lista(worker, canal, enviar, tres_glifosatos):
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], PULVERIZACION)
    assert r.texto.count("\n") == 3                                # las tres opciones
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "el de 66")
    lineas = r.texto.split("\n")
    assert lineas[0] == "Entendí «el de 66», pero hay 2 que coinciden. ¿Cuál?"
    assert [x[:3] for x in lineas[1:]] == ["1. ", "2. "]          # numeradas de nuevo
    assert all("66%" in x for x in lineas[1:]) and not any("48%" in x for x in lineas[1:])


def test_el_numero_de_la_lista_achicada_elige_la_opcion_correcta(worker, canal, admin, enviar, tres_glifosatos):
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], PULVERIZACION, "el de 66")
    segunda = r.texto.split("\n")[2][3:]
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "2")
    assert r.texto.endswith(textos.LA_CARGO)
    elegido = segunda.split(" (")[0]
    assert f"- {elegido}: 2 l/ha" in r.texto
    conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "Sí")
    nombre, pct = _insumo(admin, tres_glifosatos)
    assert f"{nombre} {pct.normalize():f}%" == elegido


def test_la_opcion_que_entiende_el_modelo_tambien_es_de_la_lista_achicada(worker, canal, admin, enviar,
                                                                         tres_glifosatos, modelo):
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], PULVERIZACION, "el de 66")
    primera = r.texto.split("\n")[1][3:].split(" (")[0]
    modelo.interpretaciones["el primero de esos"] = {"opcion": 1}
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "el primero de esos")
    assert f"- {primera}: 2 l/ha" in r.texto


def test_una_opcion_fuera_de_la_lista_achicada_no_elige(worker, canal, enviar, tres_glifosatos, modelo):
    conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], PULVERIZACION, "el de 66")
    modelo.interpretaciones["el tercero"] = {"opcion": 3}
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "el tercero")
    assert "Me falta:" in r.texto or r.texto.startswith("No entendí")
    assert "- Glifosato" not in r.texto


def test_lo_que_no_achica_la_lista_se_cita(worker, canal, enviar, tres_glifosatos):
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], PULVERIZACION, "qué se yo")
    assert r.texto.startswith("No entendí «qué se yo». «glifosato»: ¿cuál?\n1. ")
    assert r.texto.count("\n") == 3                                # la lista entera


def test_achicar_cuenta_como_avance(worker, canal, enviar, tres_glifosatos):
    """Después de achicar, la próxima respuesta que no se entiende repite la pregunta; no da la salida."""
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], PULVERIZACION, "el de 66", "mmm")
    assert r.texto.startswith("No entendí «mmm».")
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "ni idea")
    assert r.texto.startswith("Sigo sin entenderte.")
    assert "Me falta: Entendí «el de 66», pero hay 2" in r.texto
    r = conversar(worker, canal, enviar, tres_glifosatos["tel_dueno"], "1")      # se puede seguir respondiendo
    assert r.texto.endswith(textos.LA_CARGO)


def test_la_confirmacion_invita_a_corregir_directo(worker, canal, admin, enviar, est, modelo):
    r = conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    assert r.texto.endswith("¿La cargo? Si algo está mal, decime qué cambia.")
    assert r.opciones == ["Sí", "Corregir", "Cancelar"]                     # el botón sigue
    modelo.extracciones["fueron 40 ha"] = {"ha": 40}
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fueron 40 ha")
    assert ", 40 ha," in r.texto and r.texto.endswith(textos.LA_CARGO)
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert len(labores(admin, est)) == 1


def test_en_la_confirmacion_lo_que_no_se_entiende_se_cita(worker, canal, enviar, est):
    conversar(worker, canal, enviar, est["tel_dueno"], PULVERIZACION)
    r = conversar(worker, canal, enviar, est["tel_dueno"], "¿De dónde sacás ese costo?")
    assert r.texto.startswith("No entendí «¿De dónde sacás ese costo?». Tengo esto:\n\nLabor: Pulverización")
    assert r.texto.endswith(".\n\nSi está bien, respondé Sí; si algo está mal, decime qué cambia; si no la querés, "
                            "Cancelar.")
    assert r.opciones == ["Sí", "Corregir", "Cancelar"]


@pytest.mark.parametrize(("texto", "citado"), [
    ("mmm", "mmm"),
    ("  Eh,   no sé.  ", "Eh, no sé"),
    ("Hoy aplicamos Glifosato con el mosquito en el Lote del molino del Campo Casa",
     "Hoy aplicamos Glifosato con el mosquito en el Lote…"),
    ("x" * 80, "x" * 50 + "…"),
    (None, ""),
])
def test_citar(texto, citado):
    assert textos.citar(texto) == citado


def test_ninguno_crearlo_nuevo_queda_en_la_lista_achicada():
    from micampo.bot.worker import Worker
    b = {"pregunta": "«glifo»: ¿cuál?\n1. Glifosato 66% (US$ 5,3 por litro)\n2. Glifosato 79% (US$ 7,1 por kilo)\n"
                     "3. Glufosinato (US$ 8 por litro)\n4. Ninguno, crearlo nuevo"}
    texto = Worker._achicar_lista(None, b, "Glifosato")
    assert texto == ("Entendí «Glifosato», pero hay 2 que coinciden. ¿Cuál?\n1. Glifosato 66% (US$ 5,3 por litro)\n"
                     "2. Glifosato 79% (US$ 7,1 por kilo)\n3. Ninguno, crearlo nuevo")
    assert b["mapa"] == [1, 2, 4]
    assert Worker._numero_original(b, "3") == "4"
    assert Worker._numero_original(b, "la cuarta") == "0"           # fuera de la lista achicada


def test_lo_que_no_distingue_no_achica():
    from micampo.bot.worker import Worker
    b = {"pregunta": "¿En qué lote?\n1. Lote 1\n2. Lote 2"}
    assert Worker._achicar_lista(None, b, "el lote") is None          # deja todas
    assert Worker._achicar_lista(None, b, "el del molino") is None    # no deja ninguna
    assert "mapa" not in b
