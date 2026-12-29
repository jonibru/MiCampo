"""Una respuesta con dudas se toma igual y se avisa en la confirmación (informe de lectura de documentos del 28/12/2026).

RB-07, RB-08, RB-22.
"""
import facturas
import pytest
from db.helpers import crear_establecimiento
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.bot.worker import Worker
from micampo.db import transaccion
from micampo.operaciones import productos as prod

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

DUDA = "Mm no sé, revisar, 1"


@pytest.fixture
def est(admin, pool, dolar_actual):
    dolar_actual(1000)
    datos = crear_establecimiento(admin, "Bot dudas")
    datos["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (datos["dueno"],)).fetchone()[0]
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as conn:
        for nombre in ("Zqherbi 48%", "Zqherbi 30%"):
            prod.crear_producto(conn, nombre=nombre, categoria="herbicida", unidad="l", precio_usd="4")
    return datos


@pytest.fixture
def worker(pool, canal, modelo, reloj):
    canal.descargar_media = lambda media_id: (facturas.foto(facturas.enlace_qr()), "image/jpeg")
    modelo.documento = facturas.leida(facturas.renglon("Zqherbi"))
    return Worker(pool, canal, modelo, reloj)


@pytest.fixture
def decir(worker, enviar, canal, est):
    def _decir(texto=None, **kw):
        enviar(est["tel"], texto, **kw)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _decir


def factura(decir):
    pregunta = decir(tipo="documento", media_id="foto-1")
    assert pregunta.startswith("«Zqherbi»: ¿cuál?\n1. Zqherbi ")
    return pregunta.split("\n1. ")[1].split(" (US$")[0]           # el nombre de la primera opción


def aviso(dicho, tomado):
    return f"Ojo: contestaste con dudas («{dicho}»). Tomé «{tomado}»: fijate que esté bien antes del Sí."


def test_la_duda_con_la_eleccion_se_avisa_en_la_confirmacion(decir, modelo):
    primera = factura(decir)
    modelo.interpretaciones[DUDA] = {"opcion": 1}
    texto = decir(DUDA)
    assert aviso(DUDA, primera) in texto and texto.endswith("¿La cargo? Si algo está mal, decime qué cambia.")


def test_la_duda_en_un_mensaje_aparte_tambien(decir):
    primera = factura(decir)
    assert decir("Mm no se, revisar").startswith("No entendí «Mm no se, revisar».")
    assert aviso("Mm no se, revisar", primera) in decir("1")


@pytest.mark.parametrize("respuesta", ["1", "la primera"])
def test_sin_duda_no_hay_aviso(decir, respuesta):
    factura(decir)
    assert "dudas" not in decir(respuesta)


def test_un_dato_que_no_es_de_una_lista_avisa_sin_nombrar_opcion(decir, modelo):
    modelo.documento = facturas.leida(facturas.renglon("Zqherbi 48%", contenido=None, contenido_unidad=None))
    assert decir(tipo="documento", media_id="foto-2").startswith("¿Cuánto Zqherbi 48% compraste?")
    dicho = "creo que eran doscientos litros"
    modelo.extracciones[dicho] = {"items": [{"producto": "Zqherbi 48%", "cantidad": 200, "unidad": "l"}]}
    assert f"Ojo: contestaste con dudas («{dicho}»): fijate que esté bien antes del Sí." in decir(dicho)


def test_al_corregir_en_la_confirmacion_el_aviso_se_saca(decir, modelo):
    factura(decir)
    modelo.interpretaciones[DUDA] = {"opcion": 1}
    decir(DUDA)
    modelo.extracciones["eran 300 litros"] = {"items": [{"producto": "zqherbi", "cantidad": 300, "unidad": "l"}]}
    texto = decir("eran 300 litros")
    assert "300 l" in texto and "dudas" not in texto


def test_con_dudas_el_si_carga_normal(decir, modelo, admin, est):
    factura(decir)
    modelo.interpretaciones[DUDA] = {"opcion": 1}
    decir(DUDA)
    assert decir("Sí").startswith("Listo, cargué la compra")
    assert admin.execute("select count(*) from compra where establecimiento_id = %s", (est["est"],)).fetchone()[0] == 1


def test_una_consulta_en_el_medio_no_cuenta_como_duda(decir, modelo):
    factura(decir)
    consulta = "no sé cuánto llovió, cuánto fue?"
    modelo.interpretaciones[consulta] = {"accion": "otra_cosa"}
    assert "Sigo esperando tu respuesta." in decir(consulta) or "¿cuál?" in decir(consulta)
    assert "dudas" not in decir("1")


def test_con_varias_cargas_el_aviso_va_en_la_suya(decir, modelo):
    texto = "compré 200 litros de zqherbi y llovieron 20 mm"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("compra", "compré 200 litros de zqherbi"),
                                                            FragmentoCarga("lluvia", "llovieron 20 mm")])
    modelo.extracciones["compré 200 litros de zqherbi"] = {"items": [{"producto": "zqherbi", "cantidad": 200, "unidad": "l"}]}
    modelo.extracciones["llovieron 20 mm"] = {"mm": 20}
    assert "¿cuál?" in decir(texto)
    modelo.interpretaciones[DUDA] = {"opcion": 1}
    confirmacion = decir(DUDA)
    assert confirmacion.count("Ojo: contestaste con dudas") == 1
    assert confirmacion.index("1. Compra") < confirmacion.index("Ojo: contestaste") < confirmacion.index("2. Lluvia")


@pytest.mark.parametrize("intencion", ["carga", "modificar"])
def test_otro_mensaje_en_el_medio_no_cuenta_como_duda(decir, modelo, intencion):
    """Lo que no contesta la pregunta no es una duda sobre ella."""
    factura(decir)
    otro = "creo que llovieron 20 mm"
    modelo.clasificaciones[otro] = Clasificacion(intencion, [FragmentoCarga("lluvia", otro)] if intencion == "carga" else [])
    modelo.interpretaciones[otro] = {"accion": "otra_cosa"}
    decir(otro)
    assert "dudas" not in decir("1")
