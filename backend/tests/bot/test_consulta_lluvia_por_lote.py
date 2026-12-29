"""«¿Cuánto llovió en La Loma?» y lo que se hizo en un lote, con la lluvia de sus zonas (RB-17, RF-35; 29/12/2026)."""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.db import transaccion
from micampo.operaciones.campos import crear_campo, crear_lote, editar_lote
from micampo.operaciones.labores import cargar_labor, preparar_labor
from micampo.operaciones.lluvias import cargar_lluvia
from micampo.operaciones.puntos_lluvia import crear_punto, fijar_campos

HOY = date(2026, 12, 3)


@pytest.fixture
def est(admin, pool):
    e = crear_establecimiento(admin, "Lluvia por lote")
    e["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (e["dueno"],)).fetchone()[0]

    def paso(hacer):
        with transaccion(pool, e["dueno"], e["est"], "panel") as c:
            return hacer(c)
    e |= {n: paso(lambda c, n=n: crear_punto(c, n)) for n in ("Casa", "Rivas")}
    e |= {n: paso(lambda c, n=n: crear_campo(c, n)) for n in ("La Loma", "El Medio", "Bajo Hondo")}
    for campo, lote in (("La Loma", "Norte"), ("La Loma", "Sur"), ("El Medio", "Chico"), ("Bajo Hondo", "Norte")):
        e[campo, lote] = paso(lambda c: crear_lote(c, e[campo], lote, "10"))
    paso(lambda c: fijar_campos(c, e["Casa"], [e["La Loma"], e["El Medio"]]))
    paso(lambda c: fijar_campos(c, e["Rivas"], [e["El Medio"]]))
    for dia, casa, rivas in ((1, "20", "40"), (2, None, "10")):
        for zona, mm in (("Casa", casa), ("Rivas", rivas)):
            if mm:
                paso(lambda c: cargar_lluvia(c, date(2026, 12, dia), mm, HOY, e[zona]))
    e["paso"] = paso
    return e


@pytest.fixture
def preguntar(worker, canal, enviar, est, modelo):
    def _preguntar(texto, **eleccion):
        if eleccion:
            modelo.consultas[texto] = {"consulta": "lluvia", "periodo": "este_mes", **eleccion}
        enviar(est["tel"], texto)
        worker.procesar_todo()
        return canal.ultimo().texto
    return _preguntar


def test_un_campo_con_su_zona(preguntar):
    assert preguntar("¿cuánto llovió en La Loma?", punto="La Loma") == (
        "Este mes (del 1/12 al 3/12) llovieron 20 mm en La Loma, en 1 día (zona Casa).\n"
        "Ojo: en Casa no hay medición del 2/12, y cuenta como 0.")


def test_un_campo_entre_dos_zonas(preguntar):
    assert preguntar("¿cuánto llovió en El Medio?", punto="El Medio") == (
        "Este mes (del 1/12 al 3/12) llovieron 35 mm en El Medio, en 2 días (promedio de Casa y Rivas):\n"
        "- 1/12: 30 mm\n- 2/12: 5 mm\nOjo: en Casa no hay medición del 2/12, y cuenta como 0.")


def test_un_campo_con_un_lote_en_otra_zona(preguntar, est):
    est["paso"](lambda c: editar_lote(c, est["La Loma", "Sur"], zonas=[est["Rivas"]]))
    assert preguntar("¿cuánto llovió en La Loma?", punto="La Loma") == (
        "Este mes (del 1/12 al 3/12), en La Loma depende del lote:\n- Norte (zona Casa): 20 mm\n- Sur (zona Rivas): 50 mm\n"
        "Ojo: en Casa no hay medición del 2/12, y cuenta como 0.")


def test_un_lote_sin_zona_dice_que_es_el_promedio(preguntar):
    assert preguntar("¿cuánto llovió en Bajo Hondo?", punto="Bajo Hondo").splitlines()[0] == (
        "Este mes (del 1/12 al 3/12) llovieron 35 mm en Bajo Hondo, en 2 días (promedio de todas las zonas):")


def test_si_hay_dos_lotes_con_ese_nombre_se_elige(preguntar):
    lista = preguntar("¿cuánto llovió en el norte?", punto="Norte")
    assert lista.startswith("Hay más de un «Norte»:\n1. ")
    numero = next(l[0] for l in lista.splitlines() if "La Loma" in l)
    assert "llovieron 20 mm en " in preguntar(numero)


def test_una_zona_sigue_siendo_la_zona(preguntar):
    for eleccion in ({"punto": "Rivas"}, {"lote": "Rivas"}):
        assert "llovieron 50 mm en Rivas en 2 días" in preguntar(f"¿cuánto llovió en Rivas? {eleccion}", **eleccion)


def test_un_lugar_que_no_existe(preguntar):
    assert preguntar("¿cuánto llovió en Marte?", punto="Marte") == (
        "No tengo un punto de lluvia «Marte». Los que hay: Casa, Rivas.")


def test_que_se_hizo_en_un_lote_muestra_su_lluvia(preguntar, est):
    def que(lote):
        return preguntar(f"¿qué hay hecho en {lote}?", consulta="historial", pregunta="que_se_hizo", lote=lote).splitlines()[1:]
    assert que("Sur") == ["- 1/12/2026: llovieron 20 mm (en Casa)."]
    assert que("Chico") == ["- 2/12/2026: llovieron 5 mm (promedio de Casa y Rivas; sin medición en Casa).",
                            "- 1/12/2026: llovieron 30 mm (promedio de Casa y Rivas)."]
    est["paso"](lambda c: editar_lote(c, est["La Loma", "Sur"], zonas=[est["Rivas"]]))
    assert que("La Loma") == ["- 2/12/2026: llovieron 10 mm (en Rivas).", "- 1/12/2026: llovieron 40 mm (en Rivas).",
                              "- 1/12/2026: llovieron 20 mm (en Casa)."]


def test_con_muchas_lluvias_el_renglon_sumado_es_el_de_su_zona(preguntar, est):
    for dia in range(10, 21):
        est["paso"](lambda c: cargar_lluvia(c, date(2026, 11, dia), "5", HOY, est["Casa"]))
    for lote in ("Sur", "Norte"):
        est["paso"](lambda c: cargar_labor(c, preparar_labor(hoy=HOY, lote_id=est["La Loma", lote], tipo_labor="disco",
                                                             fecha=date(2026, 11, 5), ha="10")))

    def lluvias(lote):
        texto = preguntar(f"¿qué hay hecho en {lote}?", consulta="historial", pregunta="que_se_hizo", lote=lote, periodo=None)
        assert "llovieron" not in texto and "- 5/11/2026" in texto
        return next(r for r in texto.splitlines() if "Lluvias" in r)
    assert lluvias("Sur") == "- Lluvias: 75 mm en 12 días."
    est["paso"](lambda c: editar_lote(c, est["La Loma", "Sur"], zonas=[est["Rivas"]]))
    assert lluvias("La Loma") == "- Lluvias: entre 50 y 75 mm, según el lote."
