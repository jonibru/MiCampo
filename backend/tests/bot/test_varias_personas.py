"""Varias personas escribiendo a la vez (22/12/2026): el bot atiende hasta HILOS mensajes en paralelo.

Los de una misma persona siguen de a uno y en orden (RB-22); nada se carga dos veces (RB-02) ni cruza de un
establecimiento a otro (RNF-16); el stock compartido suma bien (RN-32) y cada carga es completa o nada (RNF-01).
"""
import threading
import time
from datetime import timedelta
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento, nuevo_telefono
from micampo.bot.modelo import Clasificacion, FragmentoCarga
from micampo.bot.worker import HILOS, Worker
from micampo.db import crear_pool, transaccion
from micampo.operaciones import productos as prod
from micampo.operaciones import valores as val

pytestmark = pytest.mark.usefixtures("catalogo_limpio")


@pytest.fixture
def pool(app_url):
    """Con las mismas conexiones que en producción."""
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture
def prender(worker):
    """Prende los hilos del worker; al terminar el test los apaga y comprueba que cierren."""
    aviso, parar, hilos = threading.Event(), threading.Event(), []

    def _prender():
        hilos.extend(worker.arrancar(aviso, parar))
        return aviso
    yield _prender
    parar.set()
    aviso.set()
    for h in hilos:
        h.join(timeout=15)
    assert not any(h.is_alive() for h in hilos)


def esperar(condicion, segundos=15):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return
        time.sleep(0.05)
    raise AssertionError("no pasó lo esperado a tiempo")


def persona(admin, nombre):
    e = crear_establecimiento(admin, nombre)
    e["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e["dueno"],)).fetchone()[0]
    return e


def estado(admin, mensaje):
    return admin.execute("select estado from mensaje_bot where id = %s", (mensaje,)).fetchone()[0]


def lluvias(admin, e):
    return [(int(mm), por) for mm, por in admin.execute(
        "select mm, creado_por from lluvia where establecimiento_id = %s and anulada_en is null", (e["est"],))]


class ModeloLento:
    """Envuelve al modelo falso: anota cuántos mensajes se clasifican a la vez y, si hay barrera, los hace esperar
    hasta que estén todos (si el bot fuera de a uno, nunca llegarían)."""

    def __init__(self, modelo, barrera=None, demora=0.0):
        self._modelo, self._barrera, self._demora = modelo, barrera, demora
        self._candado = threading.Lock()
        self.en_curso, self.maximo, self.textos = 0, 0, []

    def __getattr__(self, nombre):
        return getattr(self._modelo, nombre)

    def clasificar(self, texto, contexto=None):
        with self._candado:
            self.en_curso += 1
            self.maximo = max(self.maximo, self.en_curso)
            self.textos.append(texto)
        try:
            if self._barrera is not None:
                self._barrera.wait(timeout=10)
            time.sleep(self._demora)
            return self._modelo.clasificar(texto, contexto=contexto)
        finally:
            with self._candado:
                self.en_curso -= 1


def test_atiende_a_varias_personas_a_la_vez(worker, canal, admin, enviar, prender):
    worker.modelo = ModeloLento(worker.modelo, threading.Barrier(HILOS))
    gente = [persona(admin, f"Est {i}") for i in range(HILOS)]
    for i, e in enumerate(gente):
        enviar(e["tel"], f"ayer llovieron {20 + i} mm")
    prender()
    esperar(lambda: len(canal.enviados) == HILOS)
    for i, e in enumerate(gente):
        assert [f"{20 + i} mm" in t for t in canal.textos(e["tel"])] == [True]     # a cada uno, lo suyo


def test_cinco_establecimientos_a_la_vez_no_se_cruzan(worker, canal, admin, enviar, prender):
    """RNF-16: cinco cargas confirmadas juntas, cada una en su establecimiento y a nombre de quien la mandó."""
    worker.modelo = ModeloLento(worker.modelo, demora=0.1)
    gente = [persona(admin, f"Cruce {i}") for i in range(5)]
    aviso = prender()
    for i, e in enumerate(gente):
        enviar(e["tel"], f"ayer llovieron {30 + i} mm")
    aviso.set()
    esperar(lambda: all(len(canal.textos(e["tel"])) == 1 for e in gente))
    for e in gente:
        enviar(e["tel"], "Sí")
    aviso.set()
    esperar(lambda: all(len(canal.textos(e["tel"])) == 2 for e in gente))
    assert [lluvias(admin, e) for e in gente] == [[(30 + i, e["dueno"])] for i, e in enumerate(gente)]


def test_los_mensajes_de_una_misma_persona_van_de_a_uno_y_en_orden(worker, canal, admin, enviar, prender, reloj):
    """RB-22: aunque haya hilos libres. El segundo espera a que se resuelva la carga del primero."""
    worker.modelo = ModeloLento(worker.modelo, demora=0.3)
    e = persona(admin, "En orden")
    primero = enviar(e["tel"], "ayer llovieron 11 mm", enviado_en=reloj() - timedelta(seconds=20))
    segundo = enviar(e["tel"], "hoy llovieron 22 mm", enviado_en=reloj() - timedelta(seconds=10))
    aviso = prender()
    esperar(lambda: estado(admin, primero) == "esperando_confirmacion" and estado(admin, segundo) == "en_espera")
    esperar(lambda: canal.textos(e["tel"]) and "11 mm" in canal.textos(e["tel"])[-1])
    assert worker.modelo.maximo == 1 and not any("22 mm" in t for t in canal.textos(e["tel"]))
    enviar(e["tel"], "Sí")
    aviso.set()
    esperar(lambda: estado(admin, segundo) == "esperando_confirmacion")
    assert lluvias(admin, e) == [(11, e["dueno"])]
    esperar(lambda: "22 mm" in canal.textos(e["tel"])[-1])
    assert worker.modelo.maximo == 1


def test_dos_si_juntos_cargan_una_sola_vez(worker, canal, admin, enviar, prender):
    """RB-02."""
    e = persona(admin, "Dos si")
    aviso = prender()
    enviar(e["tel"], "ayer llovieron 15 mm")
    aviso.set()
    esperar(lambda: len(canal.textos(e["tel"])) == 1)
    respuestas = [enviar(e["tel"], "Sí"), enviar(e["tel"], "Sí")]
    aviso.set()
    esperar(lambda: all(estado(admin, r) in ("ejecutado", "rechazado") for r in respuestas))
    assert lluvias(admin, e) == [(15, e["dueno"])]


def test_una_persona_con_error_no_frena_a_las_demas(worker, canal, admin, enviar, prender):
    mala, buena = persona(admin, "Mala"), persona(admin, "Buena")
    original = worker.modelo.clasificar

    def clasificar(texto, contexto=None):
        if "99 mm" in texto:
            raise RuntimeError("falla del modelo")
        return original(texto, contexto=contexto)
    worker.modelo.clasificar = clasificar
    enviar(mala["tel"], "ayer llovieron 99 mm")
    enviar(buena["tel"], "ayer llovieron 12 mm")
    prender()
    esperar(lambda: len(canal.enviados) == 2)
    assert "12 mm" in canal.textos(buena["tel"])[0] and "12 mm" not in canal.textos(mala["tel"])[0]


def test_el_mantenimiento_lo_hace_un_solo_hilo(worker, prender):
    quienes = []
    worker.liberar_trabados = lambda *a: quienes.append(threading.current_thread().name)
    prender()
    esperar(lambda: quienes)
    time.sleep(0.5)
    assert len(quienes) == 1


def test_al_apagar_no_toma_mensajes_nuevos(worker, admin, enviar):
    """Los que quedan en la cola los toma el servicio nuevo; el que está en curso termina."""
    worker.modelo = ModeloLento(worker.modelo, demora=0.5)
    gente = [persona(admin, f"Apagado {i}") for i in range(HILOS + 2)]
    mensajes = [enviar(e["tel"], "ayer llovieron 10 mm") for e in gente]
    aviso, parar = threading.Event(), threading.Event()
    hilos = worker.arrancar(aviso, parar)
    esperar(lambda: worker.modelo.en_curso == HILOS)
    parar.set()
    aviso.set()
    for h in hilos:
        h.join(timeout=10)
    estados = [estado(admin, m) for m in mensajes]
    assert estados.count("esperando_confirmacion") == HILOS and estados.count("recibido") == 2


# Datos compartidos: varias personas del mismo establecimiento ---------------------------------------------------------

def extraccion(**kw):
    return {"lote": None, "campo": None, "tipo": None, "equipo": None, "fecha_dicha": None, "ha": None,
            "cultivo": None, "distancia_surcos_cm": None, "contratado": None, "descripcion": None, "costo": None,
            "temporales": None, "insumos": [], "insumos_quitar": [], **kw}


@pytest.fixture
def campo(admin, pool, dolar_actual):
    """Un establecimiento con cuatro dueños, dos lotes y glifosato."""
    dolar_actual(1200)
    e = crear_establecimiento(admin, "Compartido")
    e["lote2"] = admin.execute(
        "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias, ha_monte) values (%s, %s, 'Lote 2', 100, 0) "
        "returning id", (e["est"], e["campo"])).fetchone()[0]
    e["gente"] = []
    for i in range(4):
        tel = nuevo_telefono()
        u = admin.execute("insert into usuario (nombre, telefono_whatsapp) values (%s, %s) returning id",
                          (f"Socio {i}", tel)).fetchone()[0]
        admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'dueno')",
                      (u, e["est"]))
        e["gente"].append(tel)
    with transaccion(pool, e["dueno"], e["est"], "panel") as conn:
        val.cargar_valores(conn, [val.ValorNuevo("pulverizacion", "10", "pulverizacion_mosquito")])
        e["glifo"] = prod.crear_producto(conn, nombre="Glifosato", categoria="herbicida", unidad="l", precio_usd="4",
                                         concentracion_pct="48")
    return e


def pulverizar(modelo, texto, *lotes, litros=2):
    """Lo que entiende el modelo: una labor por lote."""
    partes = [f"{texto} [{lote}]" for lote in lotes]
    modelo.clasificaciones[texto] = Clasificacion("carga", [FragmentoCarga("labor", p) for p in partes])
    for parte, lote in zip(partes, lotes, strict=True):
        modelo.extracciones[parte] = extraccion(
            lote=lote, tipo="pulverizacion", fecha_dicha="ayer", ha=10,
            insumos=[{"producto": "glifosato", "dosis_ha": litros, "cantidad": None, "unidad": "l"}])


def labores(admin, e):
    return admin.execute("select count(*) from labor where establecimiento_id = %s and anulada_en is null",
                         (e["est"],)).fetchone()[0]


def stock(admin, e):
    return admin.execute("select coalesce(sum(cantidad), 0) from movimiento_stock where producto_id = %s",
                         (e["glifo"],)).fetchone()[0]


def test_cuatro_personas_descuentan_el_mismo_producto_a_la_vez(worker, canal, modelo, admin, enviar, prender, campo):
    """RN-32, RN-02: mismo lote y mismo producto. Un solo ciclo y el stock es la suma de las cuatro."""
    aviso = prender()
    for i, tel in enumerate(campo["gente"]):
        pulverizar(modelo, f"pulvericé {i}", "lote 1", litros=i + 1)
        enviar(tel, f"pulvericé {i}")
    aviso.set()
    esperar(lambda: all(len(canal.textos(t)) == 1 for t in campo["gente"]))
    for tel in campo["gente"]:
        enviar(tel, "Sí")
    aviso.set()
    # A una sola, la primera que lo dejó en negativo, se le ofrece cargar la compra (D6).
    esperar(lambda: sorted(len(canal.textos(t)) for t in campo["gente"]) == [2, 2, 2, 3])
    assert labores(admin, campo) == 4 and stock(admin, campo) == Decimal("-100")
    assert admin.execute("select count(*) from ciclo where lote_id = %s", (campo["lote"],)).fetchone()[0] == 1


def test_los_mismos_lotes_en_orden_inverso_no_se_traban(worker, canal, modelo, admin, enviar, prender, campo,
                                                        monkeypatch):
    """Una persona carga los lotes 1 y 2 y otra los lotes 2 y 1, y las dos dicen Sí a la vez. Cada Sí es una sola
    transacción (RNF-01): sin un orden, cada una espera el lote que tiene la otra y la base corta a una."""
    una, otra = campo["gente"][:2]
    pulverizar(modelo, "pulvericé 1 y 2", "lote 1", "lote 2")
    pulverizar(modelo, "pulvericé 2 y 1", "lote 2", "lote 1")
    aviso = prender()
    enviar(una, "pulvericé 1 y 2")
    enviar(otra, "pulvericé 2 y 1")
    aviso.set()
    esperar(lambda: len(canal.textos(una)) == 1 and len(canal.textos(otra)) == 1)

    juntas, original = threading.Barrier(2), Worker._ejecutar_carga

    def ejecutar_carga(self, conn, c, mensaje_id, i, carga, hoy):
        registro = original(self, conn, c, mensaje_id, i, carga, hoy)
        try:
            juntas.wait(timeout=1.5)       # las dos ya tienen su primer lote (con un orden, la otra todavía no entró)
        except threading.BrokenBarrierError:
            pass
        return registro
    monkeypatch.setattr(Worker, "_ejecutar_carga", ejecutar_carga)
    enviar(una, "Sí")
    enviar(otra, "Sí")
    aviso.set()
    esperar(lambda: sorted([len(canal.textos(una)), len(canal.textos(otra))]) == [2, 3])      # a una, el aviso de compra (D6)
    assert labores(admin, campo) == 4, canal.textos(una)[-1] + " | " + canal.textos(otra)[-1]
    assert stock(admin, campo) == Decimal("-80")
