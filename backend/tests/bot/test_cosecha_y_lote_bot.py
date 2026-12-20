"""Log del 18/12/2026 (Establecimiento Zago): la cosecha se avisa y se guarda siempre, nunca como labor «otra»
(RB-24), y «el campo de Montes» es el lote Monte cuando no hay un campo así (RB-08, RN-09)."""
import pytest
from bot.test_labor_bot import conversar as _conversar
from bot.test_labor_bot import extraccion, labores
from db.helpers import crear_establecimiento
from micampo.bot import textos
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


def mensaje(admin, est, texto):
    return admin.execute("select estado, borrador from mensaje_bot where establecimiento_id = %s and texto = %s",
                         (est["est"], texto)).fetchone()


def lote_de(admin, est):
    return [f[0] for f in admin.execute("select lote_id from labor where establecimiento_id = %s", (est["est"],))]


@pytest.mark.parametrize("descripcion, es", [
    ("cosecha de girasol", True), ("Cosechamos soja", True), ("se cosechó el girasol", True), ("la trilla", True),
    ("trillamos", True), ("arreglo de la cosechadora", False), ("cosechadora rota", False),
    ("limpieza después de la cosecha", False), ("picado de rastrojo", False), (None, False)])
def test_que_es_una_cosecha(descripcion, es):
    assert es_cosecha({"tipo": "otra", "descripcion": descripcion}) is es
    assert es_cosecha({"tipo": "disco", "descripcion": descripcion}) is False


def test_labor_y_cosecha_juntas(worker, canal, modelo, admin, enviar, est):
    modelo.clasificaciones[ROLO] = Clasificacion("carga", [FragmentoCarga("labor", "rolo"),
                                                          FragmentoCarga("cosecha", "cosecha")])
    modelo.extracciones["rolo"] = extraccion(campo="Montes", tipo="rolo_picador", ha=30)
    conversar(worker, canal, enviar, est["tel"], ROLO)
    aviso, pregunta = canal.textos(est["tel"])[-2:]
    assert textos.PILOTO_2 in aviso
    assert "Rolo picador en Monte, 30 ha" in pregunta
    assert "Listo, cargué" in conversar(worker, canal, enviar, est["tel"], "Sí")
    assert lote_de(admin, est) == [est["monte"]]
    estado, borrador = mensaje(admin, est, ROLO)
    assert estado == "ejecutado" and borrador["omitidas"] == ["cosecha"]


def test_si_se_cancela_la_labor_la_cosecha_sigue_guardada(worker, canal, modelo, admin, enviar, est):
    modelo.clasificaciones[ROLO] = Clasificacion("carga", [FragmentoCarga("labor", "rolo"),
                                                          FragmentoCarga("cosecha", "cosecha")])
    modelo.extracciones["rolo"] = extraccion(campo="Montes", tipo="rolo_picador", ha=30)
    conversar(worker, canal, enviar, est["tel"], ROLO, "cancelar")
    assert mensaje(admin, est, ROLO)[0] == "pendiente_piloto2"
    assert labores(admin, est) == []


def test_cosecha_extraida_como_labor_otra(worker, canal, modelo, admin, enviar, est):
    texto = "hicimos una labor de cosecha en Monte"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", texto)])
    modelo.extracciones[texto] = extraccion(lote="Monte", tipo="otra", descripcion="cosecha de girasol")
    assert textos.PILOTO_2 in conversar(worker, canal, enviar, est["tel"], texto)
    assert mensaje(admin, est, texto)[0] == "pendiente_piloto2"


def test_contestar_que_la_labor_fue_una_cosecha(worker, canal, modelo, admin, enviar, est):
    modelo.extracciones["una labor en Monte"] = extraccion(lote="Monte", ha=30)
    modelo.extracciones["fue cosecha de girasol"] = extraccion(tipo="otra", descripcion="cosecha de girasol")
    assert "¿Qué labor fue?" in conversar(worker, canal, enviar, est["tel"], "una labor en Monte")
    assert conversar(worker, canal, enviar, est["tel"], "fue cosecha de girasol") == textos.PILOTO_2
    assert mensaje(admin, est, "una labor en Monte")[0] == "pendiente_piloto2"
    assert labores(admin, est) == []
    # No quedó nada pendiente: el mensaje siguiente es nuevo.
    assert conversar(worker, canal, enviar, est["tel"], "Sí") == textos.NADA_PENDIENTE


def test_cosecha_apartada_sigue_la_otra_carga(worker, canal, modelo, admin, enviar, est):
    texto = "dos labores"
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", "a"), FragmentoCarga("labor", "b")])
    modelo.extracciones["a"] = extraccion(lote="Monte", ha=30)
    modelo.extracciones["b"] = extraccion(lote="Monte", tipo="rolo_picador", ha=20)
    modelo.extracciones["cosecha"] = extraccion(tipo="otra", descripcion="cosecha")
    assert "¿Qué labor fue?" in conversar(worker, canal, enviar, est["tel"], texto)
    assert "Rolo picador en Monte, 20 ha" in conversar(worker, canal, enviar, est["tel"], "cosecha")
    assert textos.PILOTO_2 in canal.textos(est["tel"])[-2]
    conversar(worker, canal, enviar, est["tel"], "Sí")
    assert len(labores(admin, est)) == 1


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
