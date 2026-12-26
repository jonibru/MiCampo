"""Lo que se contesta sin llamar al modelo: gracias, un pulgar, un saludo y la ayuda (logs del 23 al 25/12/2026). RB-07,
RB-15, RB-27."""
import pytest
from bot.test_labor_bot import PULVERIZACION, _frases, conversar, est, labores  # noqa: F401
from micampo.bot import textos

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture
def decir(worker, canal, enviar, est):  # noqa: F811
    return lambda *mensajes: conversar(worker, canal, enviar, est["tel_dueno"], *mensajes).texto


@pytest.mark.parametrize("texto", ["gracias", "Muchas gracias!", "ok gracias", "Dale, gracias", "listo, muchas gracias",
                                   "genial gracias", "mil gracias che", "buen día, gracias", "Gracias 🙏", "te agradezco"])
def test_un_agradecimiento_se_contesta_sin_el_modelo(decir, modelo, texto):
    assert decir(texto) == textos.DE_NADA
    assert modelo.llamadas == []


@pytest.mark.parametrize("texto", ["👍", "👍🏻", "👌👌", "🙌", "❤️", "chau", "hasta mañana", "nos vemos"])
def test_un_pulgar_o_una_despedida_tambien(decir, modelo, texto):
    assert decir(texto) == textos.PULGAR
    assert modelo.llamadas == []


@pytest.mark.parametrize("texto", ["buen día", "Buenas noches", "hola, buen día, ¿cómo andás? todo bien?"])
def test_un_saludo_tambien(decir, modelo, texto):
    assert decir(texto) == textos.BIENVENIDA
    assert modelo.llamadas == []


@pytest.mark.parametrize("texto", ["que podes hacer", "¿Qué podés hacer?", "ayuda", "Hola, ¿qué puedo cargar?",
                                   "¿qué sabés hacer?", "¿cómo funciona esto?", "¿para qué servís?", "necesito ayuda"])
def test_la_ayuda_tambien(decir, modelo, texto):
    assert decir(texto) == textos.ayuda("Establecimiento de prueba", None)
    assert modelo.llamadas == []


@pytest.mark.parametrize("texto", ["gracias, y ayer llovieron 20 mm", "no", "👎", "?", "", None, "qué puedo cargar de gasoil",
                                   "chau glifosato", "gracias a la lluvia", "ayuda con la compra"])
def test_lo_que_dice_algo_mas_no_es_una_cortesia(texto):
    assert textos.cortesia(texto) is None and not textos.es_ayuda(texto)


@pytest.mark.parametrize("texto", ["gracias", "👍", "buen día"])
def test_con_una_carga_sin_confirmar_no_la_carga_ni_la_cancela(decir, modelo, admin, est, texto):  # noqa: F811
    decir(PULVERIZACION)
    llamadas = len(modelo.llamadas)
    r = decir(texto)
    assert "Labor: Pulverización" in r and len(modelo.llamadas) == llamadas
    assert labores(admin, est) == []
    decir("Sí")
    assert len(labores(admin, est)) == 1


def test_la_ayuda_con_una_carga_sin_confirmar_sigue_explicando_la_pregunta(decir, modelo):
    from bot.test_labor_bot import extraccion
    modelo.extracciones["fumigué el lote 1"] = extraccion(lote="lote 1", fecha_dicha="ayer")
    decir("fumigué el lote 1")
    llamadas = len(modelo.llamadas)
    assert decir("ayuda").startswith(textos.AYUDA_PREGUNTA + " ¿Qué labor fue?")
    assert len(modelo.llamadas) == llamadas


def test_un_si_con_gracias_sigue_cargando(decir, modelo, admin, est):  # noqa: F811
    decir(PULVERIZACION)
    modelo.interpretaciones["sí, gracias"] = {"accion": "confirmar"}
    decir("sí, gracias")
    assert len(labores(admin, est)) == 1


def test_con_varias_cargas_juntas_un_gracias_las_repite(decir, modelo, admin, est):  # noqa: F811
    from bot.test_labor_bot import extraccion
    from micampo.bot.modelo import Clasificacion, FragmentoCarga
    dos = "ayer fumigué y pasé el disco en el lote 1"
    modelo.clasificaciones[dos] = Clasificacion("carga", [FragmentoCarga("labor", "a"), FragmentoCarga("labor", "b")])
    modelo.extracciones.update(a=extraccion(lote="lote 1", tipo="pulverizacion", fecha_dicha="ayer"),
                               b=extraccion(lote="lote 1", tipo="disco", fecha_dicha="ayer"))
    assert decir(dos).startswith("Entendí 2 cargas")
    llamadas = len(modelo.llamadas)
    assert "Entendí 2 cargas" in decir("gracias") and len(modelo.llamadas) == llamadas
    assert labores(admin, est) == []


def test_dale_gracias_al_aviso_de_compra_abre_la_compra(decir, modelo):
    decir(PULVERIZACION)
    assert "¿Cargamos la compra?" in decir("Sí")
    assert decir("dale, gracias") != textos.DE_NADA
