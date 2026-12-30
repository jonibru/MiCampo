"""Consultas por zona de extremo a extremo, con el selector simulado y Postgres descartable."""
from datetime import date

import pytest
from db.helpers import crear_establecimiento
from micampo.bot.consulta_lluvia import mensajes_por_zona
from micampo.bot.modelo import Clasificacion
from micampo.db import transaccion
from micampo.operaciones.campos import crear_campo, crear_lote, ubicar_campo
from micampo.operaciones.labores import cargar_labor, preparar_labor
from micampo.operaciones.lluvias import anular_lluvia, cargar_lluvia
from micampo.operaciones.puntos_lluvia import archivar_punto, crear_punto, fijar_campos
from micampo.operaciones.ubicacion import preparar_ubicacion

HOY = date(2026, 12, 3)


@pytest.fixture
def datos(admin, pool):
    e = crear_establecimiento(admin, "Lluvia por zona")
    with transaccion(pool, e["dueno"], e["est"], "panel") as c:
        zonas = {n: crear_punto(c, n) for n in ("Casa", "Bajo", "Estancia", "Archivada")}
        campo = crear_campo(c, "La Loma")
        ubicar_campo(c, campo, preparar_ubicacion("-34.123456", "-60.654321"))
        e["lote"] = crear_lote(c, campo, "Lote 3", "10")
        fijar_campos(c, zonas["Casa"], [campo])
        for fecha, mm, nombre in [(date(2026, 4, 30), "555", "Casa"), (date(2026, 11, 1), "2", "Casa"),
                                 (date(2026, 11, 30), "5", "Casa"), (date(2026, 12, 1), "7,5", "Casa"),
                                 (date(2026, 12, 1), "2,5", "Casa"), (date(2026, 12, 2), "0", "Bajo"),
                                 (date(2026, 12, 2), "123", "Archivada"), (HOY, "4", None)]:
            cargar_lluvia(c, fecha, mm, HOY, zonas.get(nombre))
        anular_lluvia(c, cargar_lluvia(c, HOY, "99", HOY, zonas["Estancia"]))
        archivar_punto(c, zonas["Archivada"])
    return e


@pytest.fixture
def preguntar(admin, worker, canal, enviar, datos, modelo):
    def consulta(texto, *, usuario=datos["dueno"], **eleccion):
        tel = admin.execute("select telefono_whatsapp from usuario where id = %s", (usuario,)).fetchone()[0]
        modelo.clasificaciones[texto] = Clasificacion("consulta")
        modelo.consultas[texto] = {"consulta": "lluvia_por_zona", **eleccion}
        mensaje = enviar(tel, texto)
        worker.procesar_todo()
        assert admin.execute("select estado from mensaje_bot where id = %s", (mensaje,)).fetchone()[0] == "consulta_respondida"
        return canal.ultimo().texto
    return consulta


@pytest.mark.parametrize("rol", ["dueno", "encargado"])
def test_total_por_zona_default_solo_lectura_y_sin_coordenadas(preguntar, datos, rol, admin, modelo):
    def lluvias():
        return admin.execute("select id, mm, anulada_en from lluvia where establecimiento_id = %s order by id",
                             (datos["est"],)).fetchall()
    antes = lluvias()
    texto = preguntar("¿Cuánto viene lloviendo en cada zona?", usuario=datos[rol])
    assert texto.splitlines() == [
        "Lluvia por zona este mes (del 1/12 al 3/12).",
        "- Casa: 14 mm (sin medición propia en 1 día en que midieron en otra zona)",
        "- Bajo: 4 mm (sin medición propia en 1 día en que midieron en otra zona)",
        "- Estancia: 4 mm (sin medición propia en 2 días en que midieron en otra zona)",
    ]
    assert lluvias() == antes
    assert sorted(nombre for nombre, _ in modelo.llamadas) == ["clasificar", "elegir_consulta"]
    for _, contexto in modelo.contextos:
        assert "La Loma" in contexto
        assert "-34.123456" not in contexto and "-60.654321" not in contexto


def test_ranking_mes_pasado_y_campana(preguntar):
    assert "Más lluvia medida: Casa (14 mm)." in preguntar(
        "¿En qué zona viene lloviendo más este mes?", periodo="este_mes", orden="mayor")
    mes_pasado = preguntar("¿Cuánto llovió por zona el mes pasado?", periodo="mes_pasado")
    assert "(del 1/11 al 30/11)" in mes_pasado and "- Casa: 7 mm" in mes_pasado
    campana = preguntar("¿En qué zona llovió menos esta campaña?", campana="actual", orden="menor")
    assert "en la campaña 2026/27 (del 1/5 al 3/12)" in campana
    assert "Menos lluvia medida: Bajo y Estancia (4 mm)." in campana and "- Casa: 21 mm" in campana


def test_aislamiento_y_empate(preguntar, admin, pool):
    otro = crear_establecimiento(admin, "Vecino")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as c:
        cargar_lluvia(c, HOY, "6", HOY, crear_punto(c, "Casa"))
        cargar_lluvia(c, HOY, "6", HOY, crear_punto(c, "Vecina"))
    texto = preguntar("¿En qué zona llovió más?", usuario=otro["dueno"], orden="mayor")
    assert "Más lluvia medida: Casa y Vecina (6 mm)." in texto
    assert "Bajo" not in texto and "Estancia" not in texto and "general" not in texto


def test_desde_primera_siembra_del_lote(preguntar, datos, admin, pool):
    pregunta = "¿Cuánto llovió por zona desde la siembra del lote 3?"
    assert "No hay una siembra cargada" in preguntar(pregunta, periodo="desde_siembra", lote="Lote 3")
    soja = admin.execute("select id from cultivo where nombre = 'Soja'").fetchone()[0]
    with transaccion(pool, datos["dueno"], datos["est"], "panel") as c:
        for fecha, resiembra in [(date(2026, 11, 30), False), (date(2026, 12, 2), True)]:
            cargar_labor(c, preparar_labor(hoy=HOY, lote_id=datos["lote"], tipo_labor="siembra",
                                           fecha=fecha, ha="10", cultivo_id=soja, resiembra=resiembra))
    texto = preguntar(pregunta, periodo="desde_siembra", lote="Lote 3")
    assert "desde la siembra del Lote 3" in texto
    assert "(del 30/11 al 3/12)" in texto and "- Casa: 19 mm" in texto


def test_periodo_sin_mediciones_pero_con_general(preguntar):
    texto = preguntar("¿Cuánto llovió por zona hoy?", periodo="hoy", orden="mayor")
    assert texto.splitlines()[1:] == [
        "Más lluvia medida: Bajo, Casa y Estancia (4 mm).",
        "- Bajo: 4 mm", "- Casa: 4 mm", "- Estancia: 4 mm",
    ]


def test_periodo_sin_general_distingue_cero_de_falta_de_registro(preguntar):
    texto = preguntar("¿En qué zona llovió menos ayer?", periodo="ayer", orden="menor")
    assert "Menos lluvia medida: Bajo (0 mm)." in texto
    assert "- Bajo: 0 mm" in texto
    assert "- Casa: sin registros" in texto and "- Estancia: sin registros" in texto


def test_lluvia_general_sin_zonas(preguntar, admin, pool):
    otro = crear_establecimiento(admin, "Sin zonas")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as c:
        cargar_lluvia(c, HOY, "8", HOY)
    texto = preguntar("¿Cuánto llovió por zona hoy?", usuario=otro["dueno"], periodo="hoy")
    assert texto.splitlines()[1:] == ["No hay zonas de lluvia en uso.", "Lluvia del establecimiento: 8 mm."]


def test_total_del_establecimiento_si_se_archivo_la_unica_zona(preguntar, admin, pool):
    otro = crear_establecimiento(admin, "Zona archivada")
    with transaccion(pool, otro["dueno"], otro["est"], "panel") as c:
        zona = crear_punto(c, "Casa")
        cargar_lluvia(c, HOY, "12", HOY, zona)
        cargar_lluvia(c, HOY, "8", HOY)
        archivar_punto(c, zona)
    texto = preguntar("¿Cuánto llovió por zona hoy?", usuario=otro["dueno"], periodo="hoy")
    assert texto.splitlines()[1:] == ["No hay zonas de lluvia en uso.", "Lluvia del establecimiento: 20 mm."]


def test_resumen_largo_se_envia_completo():
    resumen = "\n".join(f"- Zona {n}: 10 mm" for n in range(300))
    partes = mensajes_por_zona(resumen)
    assert len(partes) > 1
    assert all(len(p) <= 3500 for p in partes)
    assert "\n".join(partes) == resumen
