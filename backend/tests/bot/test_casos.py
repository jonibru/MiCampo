"""Banco de casos del bot: conversaciones reales que salieron mal (o bien), con lo que el bot tendría que hacer.

Es el "entrenamiento" del bot (decisión del 17/12/2026): no se reentrena el modelo; cada problema que aparece en los
registros se convierte en un caso, y cada cambio de prompt, de esquema o de reglas se mide contra todos los casos.
Un cambio que arregla uno y rompe otro se ve antes de subirlo.

Los casos están en tests/bot/casos/*.toml (formato en casos/LEEME.md). Hay dos modos:

- Siempre (CI): se revisa que cada caso esté bien escrito y se prueba el evaluador con el modelo falso.
- Con el modelo de verdad, solo a pedido, porque llama a Claude (cuesta centavos) y su respuesta no es fija:

      MICAMPO_EVAL=1 pytest tests/bot/test_casos.py -v

  Necesita ANTHROPIC_API_KEY (backend/.env) y la base local. Corre cada caso con el worker real, sin WhatsApp ni
  transcripción (los audios van como su texto transcripto), sobre un establecimiento armado como el del piloto y con
  el catálogo base cargado. Los casos con estado = "falla_conocida" se esperan rojos hasta que se arreglen: se
  marcan xfail. Si uno pasa, el resumen lo muestra como XPASS (con -rX) sin poner la corrida en rojo, porque el
  modelo no responde siempre igual: cuando pasa varias veces seguidas, se cambia a "pasa". Para ver por qué fallan:

      MICAMPO_EVAL=1 MICAMPO_EVAL_DETALLE=1 pytest tests/bot/test_casos.py -k "precio" -v

Para comparar modelos (17/12/2026): MICAMPO_EVAL_MODELO elige uno de modelo_claude.PRECIOS (por defecto, el del
bot) y MICAMPO_EVAL_SALIDA=archivo.jsonl anota por caso si pasó, sus fallas, el costo y la demora del modelo:

      MICAMPO_EVAL=1 MICAMPO_EVAL_MODELO=claude-sonnet-5-5 MICAMPO_EVAL_SALIDA=sonnet.jsonl pytest tests/bot/test_casos.py
"""
import json
import os
import pathlib
import tomllib
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from db.helpers import crear_establecimiento
from micampo import catalogo
from micampo.bot.textos import normalizar
from micampo.db import transaccion
from micampo.operaciones import granos, labores, productos, referencias

CARPETA = pathlib.Path(__file__).parent / "casos"
CSV_CATALOGO = pathlib.Path(__file__).resolve().parents[3] / "supabase" / "catalogo" / "catalogo_base.csv"
EVAL = os.environ.get("MICAMPO_EVAL") == "1"
# Con MICAMPO_EVAL_DETALLE=1, las fallas conocidas corren como cualquier caso: se ve por qué fallan.
DETALLE = os.environ.get("MICAMPO_EVAL_DETALLE") == "1"

CAUSAS = {"transcripcion", "clasificador", "extractor", "esquema", "regla", "texto", "flujo", "alcance", "catalogo",
          "ninguna"}
ESTADOS = {"pasa", "falla_conocida"}
TABLAS = {"lluvia": "lluvia", "labor": "labor", "compra": "compra", "combustible": "combustible",
          "silobolsa": "silobolsa", "cosecha": "cosecha"}
CLAVES_CASO = {"nombre", "origen", "causa", "estado", "nota", "turnos", "resultado", "productos", "lotes", "siembras",
              "referencias", "alquileres", "aplicaciones", "cosechas", "salidas"}
CLAVES_TURNO = {"persona", "contiene", "no_contiene"}
CLAVES_RESULTADO = {"cargadas", "productos_creados", "silobolsas", "acopios", "sin_precio", "lotes"}
CLAVES_LOTE = {"t", "rinde", "vendido", "queda"}
HOY = date(2026, 12, 3)                          # el jueves de los casos

# Como ESTANCIA VICTORIA en el piloto (17/12/2026): campos y lotes con sus ha limpias.
ESCENARIO = {"Campo Casa": [("Lote molino", 110), ("Lote frente", 77)],
             "Campo Sanchez": [("Lote 1", 50), ("Lote 2", 70), ("Lote 3", 80)],
             "Belgrano": [("Las 80", 80)]}


def cargar_casos() -> list[tuple[str, dict]]:
    return [(ruta.stem, tomllib.loads(ruta.read_text(encoding="utf-8"))) for ruta in sorted(CARPETA.glob("*.toml"))]


def problemas_de_formato(caso: dict) -> list[str]:
    """Lo que está mal escrito en un caso (vacío si está bien)."""
    p = [f"clave desconocida: {k}" for k in set(caso) - CLAVES_CASO]
    for clave in ("nombre", "origen"):
        if not isinstance(caso.get(clave), str) or not caso[clave].strip():
            p.append(f"falta {clave}")
    if caso.get("causa") not in CAUSAS:
        p.append(f"causa tiene que ser una de {sorted(CAUSAS)}")
    if caso.get("estado", "pasa") not in ESTADOS:
        p.append(f"estado tiene que ser uno de {sorted(ESTADOS)}")
    turnos = caso.get("turnos")
    if not isinstance(turnos, list) or not turnos:
        p.append("falta al menos un turno")
        turnos = []
    for i, t in enumerate(turnos, 1):
        p += [f"turno {i}: clave desconocida: {k}" for k in set(t) - CLAVES_TURNO]
        persona = t.get("persona")
        mensajes = persona if isinstance(persona, list) else [persona]
        if not mensajes or not all(isinstance(m, str) and m.strip() for m in mensajes):
            p.append(f"turno {i}: persona tiene que ser un texto o una lista de textos")
        for clave in ("contiene", "no_contiene"):
            if not all(isinstance(x, str) and x.strip() for x in t.get(clave, [])):
                p.append(f"turno {i}: {clave} tiene que ser una lista de textos")
    for i, l in enumerate(caso.get("lotes", []), 1):
        if set(l) != {"campo", "nombre", "ha"} or l["campo"] not in ESCENARIO:
            p.append(f"lote {i}: lleva campo (uno de {sorted(ESCENARIO)}), nombre y ha")
    for i, s in enumerate(caso.get("siembras", []), 1):
        if not {"campo", "lote", "cultivo"} <= set(s) <= {"campo", "lote", "cultivo", "gasto_ha", "variedad"} or s["campo"] not in ESCENARIO:
            p.append(f"siembra {i}: lleva campo (uno de {sorted(ESCENARIO)}), lote y cultivo (y gasto_ha y variedad)")
    for i, r in enumerate(caso.get("referencias", []), 1):
        if set(r) - {"gasto_total"} != {"cultivo", "precio", "flete", "cosecha"}:
            p.append(f"referencia {i}: lleva cultivo, precio, flete y cosecha (y gasto_total)")
    for i, a in enumerate(caso.get("alquileres", []), 1):
        if not {"campo", "modo"} <= set(a) <= {"campo", "modo", "alquiler", "cultivo"} or a["campo"] not in ESCENARIO:
            p.append(f"alquiler {i}: lleva campo (uno de {sorted(ESCENARIO)}), modo y alquiler (y cultivo, si es en kilos)")
    sembrados = {(s.get("campo"), s.get("lote")) for s in caso.get("siembras", [])}
    for i, a in enumerate(caso.get("aplicaciones", []), 1):
        if set(a) != {"campo", "lote", "producto", "dosis"} or (a["campo"], a["lote"]) not in sembrados:
            p.append(f"aplicación {i}: lleva campo y lote (uno sembrado), producto (uno de los del caso) y dosis")
    for i, c in enumerate(caso.get("cosechas", []), 1):
        base, vendida = set(c) - {"humedad"}, {"precio", "comprador"}
        if not (base in ({"campo", "lote", "t", "silobolsa"}, {"campo", "lote", "t", "acopio"})
                or {"campo", "lote", "t", "vendida"} <= base <= {"campo", "lote", "t", "vendida"} | vendida) \
                or (c["campo"], c["lote"]) not in sembrados:
            p.append(f"cosecha {i}: lleva campo y lote (uno sembrado), t y silobolsa, acopio o vendida (y humedad)")
    for i, x in enumerate(caso.get("salidas", []), 1):
        if x.get("tipo") not in granos.SALIDAS or ("silobolsa" in x) == ("acopio" in x):
            p.append(f"salida {i}: lleva tipo (uno de {granos.SALIDAS}), t y silobolsa o acopio")
    resultado = caso.get("resultado", {})
    p += [f"resultado: clave desconocida: {k}" for k in set(resultado) - CLAVES_RESULTADO]
    p += [f"resultado.lotes: {lote} lleva alguno de {sorted(CLAVES_LOTE)}" for lote, que in resultado.get("lotes", {}).items()
          if not que or not set(que) <= CLAVES_LOTE or lote.count("/") != 1]
    p += [f"resultado.cargadas: tipo desconocido: {k}" for k in set(resultado.get("cargadas", {})) - set(TABLAS)]
    return p


def armar_establecimiento(admin, caso: dict, pool=None) -> dict:
    """Un establecimiento con los campos y lotes del piloto y los productos propios que pida el caso."""
    est = crear_establecimiento(admin, f"Caso {uuid.uuid4().hex[:6]}")
    admin.execute("delete from lote where id = %s", (est["lote"],))          # el de prueba confundiría ("Lote 1")
    admin.execute("delete from campo where id = %s", (est["campo"],))
    for campo, lotes in ESCENARIO.items():
        campo_id = admin.execute("insert into campo (establecimiento_id, nombre) values (%s, %s) returning id",
                                 (est["est"], campo)).fetchone()[0]
        for lote, ha in lotes:
            admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) values (%s, %s, %s, %s)",
                          (est["est"], campo_id, lote, ha))
    for l in caso.get("lotes", []):                  # además de los del escenario, en un campo que ya está
        admin.execute("insert into lote (establecimiento_id, campo_id, nombre, ha_limpias) "
                      "select establecimiento_id, id, %s, %s from campo where establecimiento_id = %s and nombre = %s",
                      (l["nombre"], l["ha"], est["est"], l["campo"]))
    for s in caso.get("siembras", []):               # lo que está sembrado, para poder cosecharlo
        if "variedad" in s:                          # con su labor de siembra, en _cargar_lo_previo
            continue
        assert admin.execute(
            "insert into ciclo (establecimiento_id, lote_id, cultivo_id, estado, campana_anio, fecha_inicio, ha_limpias) "
            "select l.establecimiento_id, l.id, k.id, 'abierto', 2026, '2026-07-20', l.ha_limpias from lote l "
            "join campo c on c.id = l.campo_id join cultivo k on k.nombre = %s "
            "where l.establecimiento_id = %s and c.nombre = %s and l.nombre = %s",
            (s["cultivo"], est["est"], s["campo"], s["lote"])).rowcount == 1, f"no se pudo sembrar: {s}"
    for p in caso.get("productos", []):
        admin.execute("insert into producto (establecimiento_id, nombre, categoria, unidad, creado_por) "
                      "values (%s, %s, %s, %s, %s)", (est["est"], p["nombre"], p["categoria"], p["unidad"],
                                                      est["dueno"]))
    if pool is not None:
        _cargar_lo_previo(pool, est, caso)
    est["tel"] = admin.execute("select telefono_whatsapp from usuario where id = %s", (est["dueno"],)).fetchone()[0]
    return est


def _ciclo(conn, campo: str, lote: str):
    return conn.execute("select c.id, l.id, c.ha_limpias from ciclo c join lote l on l.id = c.lote_id join campo k on k.id = l.campo_id "
                        "where c.establecimiento_id = app.establecimiento_id() and k.nombre = %s and l.nombre = %s",
                        (campo, lote)).fetchone()


def _cargar_lo_previo(pool, est: dict, caso: dict) -> None:
    """Los precios, los alquileres, lo gastado y el grano que ya estaba, con las operaciones del panel."""
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        cultivos = dict(conn.execute("select nombre, id from cultivo").fetchall())
        for r in caso.get("referencias", []):
            referencias.guardar_referencia(conn, cultivos[r["cultivo"]], hoy=HOY, precio=str(r["precio"]), flete=str(r["flete"]),
                                           cosecha=str(r["cosecha"]),
                                           gasto_total=str(r["gasto_total"]) if "gasto_total" in r else None)
        for a in caso.get("alquileres", []):
            campo = conn.execute("select id from campo where establecimiento_id = app.establecimiento_id() and nombre = %s",
                                 (a["campo"],)).fetchone()[0]
            referencias.guardar_alquiler(conn, campo, campana_anio=2026, modo=a["modo"],
                                         alquiler=str(a["alquiler"]) if "alquiler" in a else None,
                                         cultivo_id=cultivos[a["cultivo"]] if "cultivo" in a else None)
        semillas = {}
        for s in caso.get("siembras", []):       # con variedad, la siembra es una labor con su semilla
            if "variedad" in s:
                if s["variedad"] not in semillas:
                    semillas[s["variedad"]] = productos.crear_producto(
                        conn, nombre=f"{s['cultivo']} {s['variedad']}", categoria="semilla", unidad="bolsa", precio_usd="100",
                        cultivo_id=cultivos[s["cultivo"]], variedad=s["variedad"], kg_por_bolsa="20")
                lote, ha = conn.execute("select l.id, l.ha_limpias from lote l join campo c on c.id = l.campo_id where "
                                        "c.establecimiento_id = app.establecimiento_id() and c.nombre = %s and l.nombre = %s",
                                        (s["campo"], s["lote"])).fetchone()
                labores.cargar_labor(conn, labores.preparar_labor(
                    hoy=HOY, lote_id=lote, tipo_labor="siembra", fecha=date(2026, 7, 20), ha=str(ha), cultivo_id=cultivos[s["cultivo"]],
                    contratado=True, precio_ha_declarado="40",
                    insumos=[labores.Insumo(semillas[s["variedad"]], None, "bolsa", dosis_ha=Decimal("0.25"))]))
        for a in caso.get("aplicaciones", []):
            _, lote, ha = _ciclo(conn, a["campo"], a["lote"])
            producto, unidad = conn.execute("select id, unidad from producto where establecimiento_id = app.establecimiento_id() "
                                            "and nombre = %s", (a["producto"],)).fetchone()
            labores.cargar_labor(conn, labores.preparar_labor(
                hoy=HOY, lote_id=lote, tipo_labor="pulverizacion_mosquito", fecha=date(2026, 10, 5), ha=str(ha), contratado=True,
                precio_ha_declarado="8", insumos=[labores.Insumo(producto, None, unidad, dosis_ha=Decimal(str(a["dosis"])))]))
        for s in caso.get("siembras", []):       # lo gastado, en una sola labor contratada
            if "gasto_ha" in s:
                _, lote, ha = _ciclo(conn, s["campo"], s["lote"])
                labores.cargar_labor(conn, labores.preparar_labor(hoy=HOY, lote_id=lote, tipo_labor="disco", fecha=date(2026, 8, 1),
                                                                  ha=str(ha), contratado=True, precio_ha_declarado=str(s["gasto_ha"])))
        for c in caso.get("cosechas", []):
            kw = {"hoy": HOY, "fecha": HOY - timedelta(days=2), "ciclo_id": _ciclo(conn, c["campo"], c["lote"])[0], "toneladas": str(c["t"]),
                  "humedad": str(c["humedad"]) if "humedad" in c else None}
            if c.get("vendida"):
                kw |= {"destino": "directa", "precio": str(c["precio"]) if "precio" in c else None, "comprador": c.get("comprador")}
            elif "acopio" in c:
                kw |= {"destino": "acopio", "acopio_id": granos.acopio_por_nombre(conn, c["acopio"])}
            else:
                bolsa = conn.execute("select id from silobolsa where establecimiento_id = app.establecimiento_id() and nombre = %s",
                                     (c["silobolsa"],)).fetchone()
                kw |= {"destino": "bolson", "silobolsa_id": bolsa and bolsa[0], "nombre_nueva": None if bolsa else c["silobolsa"]}
            granos.cargar_cosecha(conn, granos.preparar_cosecha(**kw))
        for x in caso.get("salidas", []):
            kw = {"hoy": HOY, "tipo": x["tipo"], "fecha": HOY - timedelta(days=1), "toneladas": str(x["t"]) if "t" in x else None,
                  "precio": str(x["precio"]) if "precio" in x else None, "comprador": x.get("comprador"), "motivo": x.get("motivo")}
            if "silobolsa" in x:
                kw["silobolsa_id"] = conn.execute("select id from silobolsa where establecimiento_id = app.establecimiento_id() "
                                                  "and nombre = %s", (x["silobolsa"],)).fetchone()[0]
            else:
                kw |= {"acopio_id": granos.acopio_por_nombre(conn, x["acopio"]), "cultivo_id": cultivos[x["cultivo"]]}
            if x["tipo"] == "envio":
                kw["acopio_destino_id"] = granos.acopio_por_nombre(conn, x["a"])
            if x["tipo"] == "alquiler":
                kw["campo_id"] = conn.execute("select id from campo where establecimiento_id = app.establecimiento_id() and nombre = %s",
                                              (x["campo"],)).fetchone()[0]
            granos.cargar_salida(conn, granos.preparar_salida(**kw))


def fallas_del_grano(pool, est: dict, resultado: dict) -> list[str]:
    """Cómo quedaron el stock de granos, los rindes y los márgenes, contra lo que dice el caso. En toneladas y US$ enteros."""
    esperado = {k: resultado[k] for k in ("silobolsas", "acopios", "sin_precio", "lotes") if k in resultado}
    if not esperado:
        return []
    hay = {}
    with transaccion(pool, est["dueno"], est["est"], "panel") as conn:
        g = granos.listar_granos(conn)
        hay["silobolsas"] = {b.nombre: float(b.kg / 1000) for b in g.silobolsas if b.kg}
        hay["acopios"] = {a.acopio: float(a.kg / 1000) for a in g.acopios if a.kg}
        hay["sin_precio"] = float(sum((s.kg for s in g.sin_precio), Decimal(0)) / 1000)
        hay["lotes"] = {}
        for lote, que in esperado.get("lotes", {}).items():
            r = granos.resultado_ciclo(conn, _ciclo(conn, *lote.split("/"))[0])
            todo = {"t": 0.0, "rinde": 0.0, "vendido": 0.0, "queda": None} if r is None else {
                "t": float(r.kg / 1000), "rinde": float(r.rinde), "vendido": float(r.vendido / 1000),
                "queda": None if r.margen is None else float(round(r.margen.queda))}
            hay["lotes"][lote] = {k: todo[k] for k in que}
    return [f"{k}: quedó {hay[k]}, se esperaba {v}" for k, v in esperado.items() if hay[k] != v]


def _tiene(textos: str, buscado: str) -> bool:
    return normalizar(buscado) in normalizar(textos)


def correr_caso(caso: dict, worker, canal, enviar, reloj, admin, est, pool=None) -> list[str]:
    """Conversa turno por turno y devuelve todo lo que no salió como dice el caso (vacío si salió bien). No corta en
    la primera falla: se ve el caso entero."""
    fallas = []
    for i, turno in enumerate(caso["turnos"], 1):
        antes = len(canal.enviados)
        persona = turno["persona"]
        for texto in persona if isinstance(persona, list) else [persona]:   # una lista llega junta, sin esperar
            enviar(est["tel"], texto)
            reloj.avanzar(seconds=2)
        worker.procesar_todo()
        reloj.avanzar(seconds=30)
        respuesta = "\n".join(e.texto for e in canal.enviados[antes:])
        for buscado in turno.get("contiene", []):
            if not _tiene(respuesta, buscado):
                fallas.append(f"turno {i}: falta «{buscado}» en:\n{respuesta or '(sin respuesta)'}")
        for buscado in turno.get("no_contiene", []):
            if _tiene(respuesta, buscado):
                fallas.append(f"turno {i}: no tendría que decir «{buscado}»:\n{respuesta}")
    resultado = caso.get("resultado", {})
    for tipo, esperadas in resultado.get("cargadas", {}).items():
        hechas = admin.execute(f"select count(*) from {TABLAS[tipo]} where establecimiento_id = %s "
                               "and anulada_en is null", (est["est"],)).fetchone()[0]
        if hechas != esperadas:
            fallas.append(f"cargadas: {tipo} {hechas}, se esperaban {esperadas}")
    if "productos_creados" in resultado:
        propios = {p["nombre"] for p in caso.get("productos", [])}
        creados = sorted(n for (n,) in admin.execute(
            "select nombre from producto where establecimiento_id = %s", (est["est"],)).fetchall() if n not in propios)
        if creados != sorted(resultado["productos_creados"]):
            fallas.append(f"productos creados: {creados}, se esperaban {sorted(resultado['productos_creados'])}")
    if pool is not None:
        fallas += fallas_del_grano(pool, est, resultado)
    return fallas


def test_un_lote_de_mas_en_un_caso(admin):
    caso = {"lotes": [{"campo": "Campo Casa", "nombre": "Monte", "ha": 80}]}
    est = armar_establecimiento(admin, caso)
    assert admin.execute("select c.nombre, l.ha_limpias from lote l join campo c on c.id = l.campo_id "
                         "where l.establecimiento_id = %s and l.nombre = 'Monte'", (est["est"],)).fetchall() == [
        ("Campo Casa", 80)]
    assert "lote 1: lleva campo" in " ".join(problemas_de_formato({"lotes": [{"campo": "Otro", "nombre": "x", "ha": 1}]}))


def test_un_lote_sembrado_en_un_caso(admin):
    est = armar_establecimiento(admin, {"siembras": [{"campo": "Campo Sanchez", "lote": "Lote 3", "cultivo": "Girasol"}]})
    assert admin.execute("select l.nombre, c.ha_limpias, c.estado from ciclo c join lote l on l.id = c.lote_id "
                         "where c.establecimiento_id = %s", (est["est"],)).fetchall() == [("Lote 3", 80, "abierto")]
    assert "siembra 1: lleva campo" in " ".join(problemas_de_formato({"siembras": [{"campo": "Otro"}]}))


def test_un_caso_con_precios_y_grano_guardado(admin, pool, dolar_actual):
    dolar_actual(1000)
    caso = {"siembras": [{"campo": "Campo Sanchez", "lote": "Lote 1", "cultivo": "Girasol", "gasto_ha": 100}],
            "referencias": [{"cultivo": "Girasol", "precio": 350, "flete": 50, "cosecha": 60}],
            "alquileres": [{"campo": "Campo Sanchez", "modo": "alquilado_pct", "alquiler": 20}],
            "cosechas": [{"campo": "Campo Sanchez", "lote": "Lote 1", "t": 60, "silobolsa": "Casa-01"},
                         {"campo": "Campo Sanchez", "lote": "Lote 1", "t": 30, "silobolsa": "Casa-01"},
                         {"campo": "Campo Sanchez", "lote": "Lote 1", "t": 10, "acopio": "Unión"}]}
    assert problemas_de_formato({"nombre": "x", "origen": "x", "causa": "ninguna", "turnos": [{"persona": "x"}], **caso}) == []
    est = armar_establecimiento(admin, caso, pool)
    bien = {"silobolsas": {"Casa-01": 90}, "acopios": {"Unión": 10}, "sin_precio": 0,
            "lotes": {"Campo Sanchez/Lote 1": {"t": 100, "rinde": 2000, "vendido": 0, "queda": 16000}}}     # 100 × 300 × 0,8 − 50 × 160
    assert fallas_del_grano(pool, est, bien) == []
    assert fallas_del_grano(pool, est, {"acopios": {"Unión": 5}}) == ["acopios: quedó {'Unión': 10.0}, se esperaba {'Unión': 5}"]


# Siempre -----------------------------------------------------------------------------------------------------------

CASOS = cargar_casos()


def test_hay_casos():
    assert CASOS, "la carpeta casos/ está vacía"


@pytest.mark.parametrize("nombre,caso", CASOS, ids=[n for n, _ in CASOS])
def test_el_caso_esta_bien_escrito(nombre, caso):
    assert problemas_de_formato(caso) == []


def test_un_caso_mal_escrito_se_detecta():
    caso = {"nombre": "x", "origen": "", "causa": "otra", "turnos": [{"persona": "", "dice": ["a"]}],
            "resultado": {"cargadas": {"riego": 1}}}
    assert problemas_de_formato(caso) == [
        "falta origen", "causa tiene que ser una de " + str(sorted(CAUSAS)),
        "turno 1: clave desconocida: dice", "turno 1: persona tiene que ser un texto o una lista de textos",
        "resultado.cargadas: tipo desconocido: riego"]


def test_el_evaluador_con_el_modelo_falso(worker, canal, enviar, reloj, admin):
    """El evaluador mismo, sin Claude: una lluvia que sale bien y otra que no dice lo que el caso espera."""
    bien = {"nombre": "lluvia", "origen": "test", "causa": "ninguna",
            "turnos": [{"persona": "anoche llovieron 23 mm", "contiene": ["Lluvia: 23 mm"]},
                       {"persona": "Sí", "contiene": ["Listo, cargué"], "no_contiene": ["No te entendí"]}],
            "resultado": {"cargadas": {"lluvia": 1}, "productos_creados": []}}
    est = armar_establecimiento(admin, bien)
    assert correr_caso(bien, worker, canal, enviar, reloj, admin, est) == []
    mal = {**bien, "turnos": [{"persona": "llovieron 5 mm", "contiene": ["50 mm"]}],
           "resultado": {"cargadas": {"lluvia": 1}}}
    est = armar_establecimiento(admin, mal)
    fallas = correr_caso(mal, worker, canal, enviar, reloj, admin, est)
    assert fallas[0].startswith("turno 1: falta «50 mm» en:\nLluvia: 5 mm")
    assert fallas[1] == "cargadas: lluvia 0, se esperaban 1"


def test_el_escenario_es_el_del_piloto(admin):
    est = armar_establecimiento(admin, {"productos": [{"nombre": "Zqpropio", "categoria": "herbicida", "unidad": "l"}]})
    lotes = admin.execute("select c.nombre, l.nombre from lote l join campo c on c.id = l.campo_id "
                          "where l.establecimiento_id = %s order by 1, 2", (est["est"],)).fetchall()
    assert lotes == sorted((c, l) for c, ls in ESCENARIO.items() for l, _ in ls)
    assert admin.execute("select nombre from producto where establecimiento_id = %s", (est["est"],)).fetchall() == [
        ("Zqpropio",)]


# Con el modelo de verdad (MICAMPO_EVAL=1) ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def catalogo_base(admin):
    """El catálogo base del piloto (el CSV de la planilla). Al terminar se saca, para no mezclarse con otros tests."""
    antes = {f[0] for f in admin.execute("select id from catalogo_producto").fetchall()}
    with admin.transaction():
        catalogo.importar(admin, catalogo.leer_csv(CSV_CATALOGO), aplicar=True)
    yield
    nuevos = [f[0] for f in admin.execute("select id from catalogo_producto").fetchall() if f[0] not in antes]
    admin.execute("update producto set catalogo_id = null where catalogo_id = any(%s)", (nuevos,))
    admin.execute("delete from catalogo_producto where id = any(%s)", (nuevos,))


@pytest.fixture(scope="module")
def claude():
    from micampo.bot.modelo_claude import ModeloClaude
    from micampo.config import cargar_env_local
    cargar_env_local()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("falta ANTHROPIC_API_KEY (backend/.env)")
    from micampo.bot.modelo_claude import MODELO
    return ModeloClaude(os.environ["ANTHROPIC_API_KEY"], modelo=os.environ.get("MICAMPO_EVAL_MODELO") or MODELO)


def _parametros():
    return [pytest.param(caso, id=nombre, marks=[pytest.mark.xfail(reason=caso.get("nota", "falla conocida"),
                                                                    strict=False)]
                         if caso.get("estado") == "falla_conocida" and not DETALLE else [])
            for nombre, caso in CASOS]


@pytest.mark.skipif(not EVAL, reason="llama a Claude: correr con MICAMPO_EVAL=1")
@pytest.mark.parametrize("caso", _parametros())
def test_caso_con_claude(caso, pool, canal, reloj, admin, enviar, catalogo_base, claude, dolar_actual):
    from micampo.bot.worker import Worker
    dolar_actual(1000)
    est = armar_establecimiento(admin, caso, pool)
    reloj.avanzar(seconds=1)
    fallas = correr_caso(caso, Worker(pool, canal, claude, reloj), canal, enviar, reloj, admin, est, pool)
    if os.environ.get("MICAMPO_EVAL_SALIDA"):
        costo, demora, mensajes = admin.execute(
            "select coalesce(sum(costo_usd), 0), coalesce(sum(duracion_ms), 0), count(*) from mensaje_bot "
            "where establecimiento_id = %s", (est["est"],)).fetchone()
        with open(os.environ["MICAMPO_EVAL_SALIDA"], "a", encoding="utf-8") as salida:
            salida.write(json.dumps({"caso": caso["nombre"], "modelo": claude.version_modelos, "paso": not fallas,
                                     "fallas": fallas, "costo_usd": str(costo), "modelo_ms": demora,
                                     "mensajes": mensajes}, ensure_ascii=False) + "\n")
    assert not fallas, f"{caso['nombre']}\n\n" + "\n\n".join(fallas)


def test_los_mensajes_del_caso_no_se_demoran():
    """Los turnos avanzan el reloj de a segundos: una conversación larga no llega a los 30 minutos que descartan un
    mensaje demorado (micampo.bot.worker.EDAD_MAXIMA)."""
    mas_largo = max(len(c["turnos"]) for _, c in CASOS)
    assert timedelta(seconds=40 * mas_largo) < timedelta(minutes=30)
