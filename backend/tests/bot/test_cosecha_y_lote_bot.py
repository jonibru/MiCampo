"""Log del 18/12/2026 (Establecimiento Zago): la cosecha se carga como cosecha, nunca como labor «otra», y «el campo de Montes» es el lote Monte cuando no hay un campo así (RB-08, RN-09)."""
import pytest
from bot.test_cosecha_bot import cosecha, parte
from bot.test_labor_bot import conversar as _conversar
from bot.test_labor_bot import extraccion, labores
from db.helpers import crear_establecimiento
from micampo.bot.cargas.labor import es_cosecha
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.db import transaccion
from micampo.operaciones import campos as c

ROLO = "30 ha de rolo en el campo de Montes, después de la cosecha, que fueron 25 ha"


@pytest.fixture
def est(admin, pool):
    e = crear_establecimiento(admin, "Bot cosecha")
    e["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e["dueno"],)).fetchone()[0]
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        e["monte"] = c.crear_lote(conn, e["campo"], "Monte", "80")
    return e


def conversar(*args):
    return _conversar(*args).texto


def lote_de(admin, est):
    return [f[0] for f in admin.execute("select lote_id from labor where establecimiento_id = %s", (est["est"],))]


@pytest.mark.parametrize("descripcion, es", [
    ("cosecha de girasol", True), ("Cosechamos soja", True), ("se cosechó el girasol", True), ("la trilla", True),
    ("trillamos", True), ("arreglo de la cosechadora", False), ("cosechadora rota", False),
    ("limpieza después de la cosecha", False), ("picado de rastrojo", False), (None, False)])
def test_que_es_una_cosecha(descripcion, es):
    assert es_cosecha({"tipo": "otra", "descripcion": descripcion}) is es
    assert es_cosecha({"tipo": "disco", "descripcion": descripcion}) is False


def sembrar(admin, est):
    admin.execute("insert into ciclo (establecimiento_id, lote_id, cultivo_id, estado, campana_anio, fecha_inicio, ha_limpias) "
                  "select %s, %s, id, 'abierto', 2026, '2026-07-20', 80 from cultivo where nombre = 'Girasol'",
                  (est["est"], est["monte"]))


def cosechas(admin, est):
    return admin.execute("select kg from cosecha where establecimiento_id = %s and anulada_en is null", (est["est"],)).fetchall()


def test_labor_y_cosecha_juntas(worker, canal, modelo, admin, enviar, est):
    sembrar(admin, est)
    modelo.clasificaciones[ROLO] = Clasificacion("carga", [FragmentoCarga("labor", "rolo"),
                                                          FragmentoCarga("cosecha", "cosecha")])
    modelo.extracciones["rolo"] = extraccion(campo="Montes", tipo="rolo_picador", ha=30)
    modelo.extracciones["cosecha"] = cosecha(parte("acopio", acopio="Unión"), campo="Montes", cantidad=50, unidad="t")
    pregunta = conversar(worker, canal, enviar, est["tel"], ROLO)
    assert "Rolo picador en Monte, 30 ha" in pregunta and "Cosecha: 50 t de girasol de Monte" in pregunta
    assert "Listo, cargué las 2" in conversar(worker, canal, enviar, est["tel"], "Sí")
    assert lote_de(admin, est) == [est["monte"]] and cosechas(admin, est) == [(50000,)]


def test_cosecha_extraida_como_labor_otra(worker, canal, modelo, admin, enviar, est, monkeypatch):
    """El modelo la leyó como una labor «otra»: se vuelve a leer como cosecha."""
    sembrar(admin, est)
    texto = "hicimos una labor de cosecha en Monte"
    leer = modelo.extraer
    monkeypatch.setattr(modelo, "extraer", lambda tipo, *a, **kw: (
        (cosecha(lote="Monte"), modelo._uso()) if tipo == "cosecha" else leer(tipo, *a, **kw)))
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", texto)])
    modelo.extracciones[texto] = extraccion(lote="Monte", tipo="otra", descripcion="cosecha de girasol")
    assert conversar(worker, canal, enviar, est["tel"], texto) == "¿Cuántas toneladas salieron?"


def test_contestar_que_la_labor_fue_una_cosecha(worker, canal, modelo, admin, enviar, est):
    sembrar(admin, est)
    modelo.extracciones["una labor en Monte"] = extraccion(lote="Monte", ha=30)
    modelo.extracciones["fue cosecha de girasol"] = extraccion(tipo="otra", descripcion="cosecha de girasol")
    assert "¿Qué labor fue?" in conversar(worker, canal, enviar, est["tel"], "una labor en Monte")
    assert conversar(worker, canal, enviar, est["tel"], "fue cosecha de girasol") == "¿Cuántas toneladas salieron?"
    assert conversar(worker, canal, enviar, est["tel"], "50") == "¿A dónde fueron las 50 t de girasol?"
    assert "a la Silobolsa" in conversar(worker, canal, enviar, est["tel"], "En silobolsa")
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert labores(admin, est) == [] and cosechas(admin, est) == [(50000,)]


def test_una_labor_que_era_cosecha_no_frena_a_la_otra(worker, canal, modelo, admin, enviar, est):
    sembrar(admin, est)
    texto = "dos labores"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", "a"), FragmentoCarga("labor", "b")])
    modelo.extracciones["a"] = extraccion(lote="Monte", ha=30)
    modelo.extracciones["b"] = extraccion(lote="Monte", tipo="rolo_picador", ha=20)
    modelo.extracciones["cosecha"] = extraccion(tipo="otra", descripcion="cosecha")
    assert "¿Qué labor fue?" in conversar(worker, canal, enviar, est["tel"], texto)
    assert "¿Cuántas toneladas salieron?" in conversar(worker, canal, enviar, est["tel"], "cosecha")
    assert "Rolo picador en Monte, 20 ha" in conversar(worker, canal, enviar, est["tel"], "cancelar")
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert len(labores(admin, est)) == 1 and cosechas(admin, est) == []


def test_si_hay_un_campo_con_ese_nombre_se_pregunta_el_lote(worker, canal, modelo, pool, enviar, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        c.crear_campo(conn, "Campo Montes")
    modelo.extracciones["rolo en Montes"] = extraccion(campo="Montes", tipo="rolo_picador", ha=30)
    assert "¿En qué lote?" in conversar(worker, canal, enviar, est["tel"], "rolo en Montes")


def test_campo_que_coincide_con_varios_lotes(worker, canal, modelo, pool, enviar, est):
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        c.crear_lote(conn, est["campo"], "Monte chico", "20")
        c.crear_lote(conn, est["campo"], "Pinto 1", "20")
        c.crear_lote(conn, est["campo"], "Pinto 2", "20")
    modelo.extracciones["rolo en Pinto"] = extraccion(campo="Pinto", tipo="rolo_picador", ha=10)
    respuesta = conversar(worker, canal, enviar, est["tel"], "rolo en Pinto")
    assert "1. Pinto 1\n2. Pinto 2" in respuesta and "Monte" not in respuesta
