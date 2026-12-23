"""«Randap»: antes de crear un producto nuevo se ofrece el que suena igual (RB-28, RB-26). Nunca se elige solo.

Vale para labores y compras. La comparación está en tests/operaciones/test_parecido_consonantes.py.
"""
import pytest
from db.helpers import codigo_libre
from test_compra_bot import extraccion as compra
from test_compra_bot import item
from test_labor_bot import conversar, est, extraccion  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("catalogo_limpio")

LABOR = "hoy fumigué el lote 1 con randap, 2 kilos por ha"
COMPRA = "compré 20 kilos de randap"
PREGUNTA = ("«randap» no está entre tus productos ni en el catálogo. ¿Es Roundup (Glifosato 79%)?\n"
            "1. Sí, es ese\n2. Ninguno, crearlo nuevo")


@pytest.fixture(autouse=True)
def _roundup(admin, modelo):
    """El catálogo es global y los tests confirman: se carga una sola vez por módulo."""
    if not admin.execute("select 1 from catalogo_producto where 'Roundup Control Max' = any(alias)").fetchone():
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, concentracion_pct, alias, "
                      "precio_referencia_usd) values (%s, 'Glifosato', 'herbicida', 'kg', 79, "
                      "array['Roundup Control Max'], 7.1)", (codigo_libre(admin, "herbicida"),))
    modelo.extracciones[LABOR] = extraccion(lote="lote 1", tipo="pulverizacion", insumos=[
        {"producto": "randap", "dosis_ha": 2, "unidad": "kg", "categoria": "herbicida"}])
    modelo.extracciones[COMPRA] = compra(item("randap", cantidad=20, unidad="kg", categoria="herbicida"))


def productos(admin, est):  # noqa: F811
    return {n for (n,) in admin.execute("select nombre from producto where establecimiento_id = %s",
                                        (est["est"],)).fetchall()}


@pytest.mark.parametrize("frase", [LABOR, COMPRA])
def test_pregunta_antes_de_crear(worker, canal, admin, enviar, est, frase):  # noqa: F811
    r = conversar(worker, canal, enviar, est["tel_dueno"], frase)
    assert r.texto == PREGUNTA and r.opciones is None
    assert productos(admin, est) == {"Glifosato"}


@pytest.mark.parametrize("respuesta", ["Sí", "1", "Roundup", "dale"])
@pytest.mark.parametrize("frase, queda", [(LABOR, "- Randap (equivale a Glifosato 79%): 2 kg/ha"),
                                          (COMPRA, "20 kg de Randap (equivale a Glifosato 79%)")])
def test_con_el_si_usa_ese_producto(worker, canal, admin, enviar, est, frase, queda, respuesta):  # noqa: F811
    r = conversar(worker, canal, enviar, est["tel_dueno"], frase, respuesta)
    assert queda in r.texto and "roducto nuevo" not in r.texto
    assert r.opciones == ["Sí", "Corregir", "Cancelar"]                   # el Sí de la pregunta no confirmó la carga
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert canal.textos()[-2 if frase == LABOR else -1].startswith("Listo, cargué")      # la labor suma el aviso de compra (D6)
    assert productos(admin, est) == {"Glifosato"}                          # ninguno llamado Randap


@pytest.mark.parametrize("respuesta", ["No", "2", "Ninguno"])
@pytest.mark.parametrize("frase", [LABOR, COMPRA])
def test_con_el_no_lo_crea_nuevo(worker, canal, admin, enviar, est, frase, respuesta):  # noqa: F811
    r = conversar(worker, canal, enviar, est["tel_dueno"], frase, respuesta)
    assert "roducto nuevo: herbicida, en kilos" in r.texto
    conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert productos(admin, est) == {"Glifosato", "Randap"}


def test_cancelar_cancela(worker, canal, admin, enviar, est):  # noqa: F811
    conversar(worker, canal, enviar, est["tel_dueno"], LABOR, "cancelar")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "Sí")
    assert "cargué" not in r.texto and productos(admin, est) == {"Glifosato"}


def test_si_hay_varios_va_la_lista(worker, canal, admin, enviar, est, modelo):  # noqa: F811
    for pct in (10, 20):
        admin.execute("insert into catalogo_producto (codigo, nombre, categoria, unidad, concentracion_pct, alias) "
                      "values (%s, 'Zqvarios', 'herbicida', 'l', %s, array['Trombidal'])",
                      (codigo_libre(admin, "herbicida"), pct))
    modelo.extracciones["fumigué el lote 1 con trambidol"] = extraccion(lote="lote 1", tipo="pulverizacion", insumos=[
        {"producto": "trambidol", "dosis_ha": 1, "unidad": "l", "categoria": "herbicida"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fumigué el lote 1 con trambidol")
    assert r.texto == ("«trambidol» no está entre tus productos ni en el catálogo. ¿Es alguno de estos?\n"
                       "1. Trombidal (Zqvarios 10%)\n2. Trombidal (Zqvarios 20%)\n3. Ninguno, crearlo nuevo")
    r = conversar(worker, canal, enviar, est["tel_dueno"], "2")
    assert "- Trambidol (equivale a Zqvarios 20%): 1 l/ha" in r.texto


def test_lo_que_no_suena_a_nada_se_sigue_creando_directo(worker, canal, enviar, est, modelo):  # noqa: F811
    modelo.extracciones["fumigué el lote 1 con qwxzt"] = extraccion(lote="lote 1", tipo="pulverizacion", insumos=[
        {"producto": "qwxzt", "dosis_ha": 1, "unidad": "l", "categoria": "herbicida"}])
    r = conversar(worker, canal, enviar, est["tel_dueno"], "fumigué el lote 1 con qwxzt")
    assert "Producto nuevo: herbicida, en litros" in r.texto
