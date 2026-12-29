"""Esquemas de salida del modelo: tienen que entrar en los límites de la API de Anthropic (RB-04, RNF-19).

La API rechaza con 400 un esquema con más de 16 parámetros con unión (tipo o null, anyOf) o más de 24 opcionales
(los que no están en 'required'). Pasó con el de labores (22 uniones): el bot respondía "tuve un problema". Los
tests con un modelo simulado no lo ven, por eso se cuentan acá.

Además hay un límite sin número en la documentación ("Schema is too complex"): cada opcional de un mismo objeto casi
duplica lo que la API tiene que armar. Medido el 23/12/2026 con el de silobolsas: con 10 en un objeto lo acepta, con 12
lo rechaza.
"""
import json
from decimal import Decimal

import pytest

from micampo.bot import prompts
from micampo.bot.modelo import Uso
from micampo.bot.modelo_claude import ModeloClaude, completar_omitidos

MAX_UNIONES = 16
MAX_OPCIONALES = 24
MAX_OPCIONALES_POR_OBJETO = 10

ESQUEMAS = {**{f"extractor {k}": e for k, (_, e) in prompts.EXTRACTORES.items()},
            **{f"corrección {k}": prompts.con_interpretacion(e) for k, (_, e) in prompts.EXTRACTORES.items()},
            "clasificador": prompts.ESQUEMA_CLASIFICACION, "consulta": prompts.ESQUEMA_CONSULTA}


def contar(esquema) -> tuple[int, int]:
    """(parámetros con unión, parámetros opcionales) de todo el esquema."""
    uniones = opcionales = 0

    def recorrer(x):
        nonlocal uniones, opcionales
        if isinstance(x, dict):
            if "anyOf" in x or isinstance(x.get("type"), list):
                uniones += 1
            if x.get("type") == "object":
                opcionales += len(x.get("properties", {})) - len(x.get("required", []))
            for v in x.values():
                recorrer(v)
        elif isinstance(x, list):
            for v in x:
                recorrer(v)

    recorrer(esquema)
    return uniones, opcionales


def objetos(esquema):
    """Cada objeto del esquema, también los de adentro."""
    if isinstance(esquema, dict):
        if esquema.get("type") == "object":
            yield esquema
        for v in esquema.values():
            yield from objetos(v)
    elif isinstance(esquema, list):
        for v in esquema:
            yield from objetos(v)


@pytest.mark.parametrize("nombre", ESQUEMAS)
def test_ningun_objeto_tiene_demasiados_opcionales_juntos(nombre):
    for objeto in objetos(ESQUEMAS[nombre]):
        opcionales = sorted(set(objeto["properties"]) - set(objeto["required"]))
        assert len(opcionales) <= MAX_OPCIONALES_POR_OBJETO, f"{nombre}: {len(opcionales)} opcionales juntos: {opcionales}"


@pytest.mark.parametrize("nombre", ESQUEMAS)
def test_cada_esquema_entra_en_los_limites_de_la_api(nombre):
    uniones, opcionales = contar(ESQUEMAS[nombre])
    assert uniones <= MAX_UNIONES, f"{nombre}: {uniones} parámetros con unión (máximo {MAX_UNIONES})"
    assert opcionales <= MAX_OPCIONALES, f"{nombre}: {opcionales} opcionales (máximo {MAX_OPCIONALES})"


def test_el_esquema_de_labores_deja_margen():
    uniones, opcionales = contar(prompts.EXTRACTORES["labor"][1])
    # 18/12/2026: la distancia entre surcos sumó una unión, y el producto de un insumo pasó a ser opcional.
    # 21/12/2026: igual_que sumó una unión, y semillas_metro, un opcional.
    assert (uniones, opcionales) == (13, 8)


def test_los_datos_opcionales_no_aceptan_null_ni_son_obligatorios():
    insumo = prompts.EXTRACTORES["labor"][1]["properties"]["insumos"]["items"]
    assert insumo["required"] == []                       # en una corrección puede no nombrarse el producto
    assert insumo["properties"]["dosis_ha"] == {"type": "number"}
    costo = next(r for r in prompts.EXTRACTORES["labor"][1]["properties"]["costo"]["anyOf"] if r["type"] == "object")
    assert costo["required"] == ["importe", "por"]


def test_un_dato_omitido_vuelve_como_none():
    esquema = prompts.EXTRACTORES["labor"][1]
    datos = {"lote": "1", "campo": "Sanchez", "tipo": "pulverizacion", "equipo": None, "fecha_dicha": "hoy",
             "ha": None, "todo_el_lote": False, "cultivo": None, "contratado": None,
             "descripcion": None, "temporales": None, "insumos_quitar": [],
             "costo": {"importe": Decimal("100"), "por": "ha"},
             "insumos": [{"producto": "glifosato 66", "dosis_ha": Decimal("2"), "unidad": "l"},
                         {"producto": "urea"}]}
    completar_omitidos(esquema, datos)
    assert datos["costo"]["moneda"] is None
    assert datos["insumos"][0] == {"producto": "glifosato 66", "dosis_ha": Decimal("2"), "cantidad": None,
                                   "unidad": "l", "categoria": None, "kg_por_bolsa": None}
    assert datos["insumos"][1] == {"producto": "urea", "dosis_ha": None, "cantidad": None, "unidad": None,
                                   "categoria": None, "kg_por_bolsa": None}
    # Lo que no cambia: lo que ya venía (incluso en null) queda igual.
    assert datos["lote"] == "1" and datos["equipo"] is None and datos["temporales"] is None


def test_temporales_es_solo_una_mencion_sin_numeros():
    """Decisión del 17/12/2026: el bot no calcula con temporales; el modelo solo dice si se habló de ellos."""
    propiedades = prompts.EXTRACTORES["labor"][1]["properties"]
    assert propiedades["temporales"] == {"type": ["boolean", "null"]}
    assert "personal_propio" not in propiedades


def test_extraer_devuelve_los_omitidos_como_none(monkeypatch):
    modelo = ModeloClaude(api_key="clave-de-prueba")
    uso = Uso("anthropic", "m", 1, 1, Decimal("0"), 1)
    crudo = {"lote": "1", "campo": None, "tipo": "pulverizacion", "equipo": None, "fecha_dicha": "hoy", "ha": None,
             "todo_el_lote": True, "cultivo": None, "contratado": None, "descripcion": None,
             "costo": None, "temporales": None, "insumos_quitar": [],
             "insumos": [{"producto": "glifosato 66", "dosis_ha": Decimal("2"), "unidad": "l"}]}
    monkeypatch.setattr(modelo, "_llamar", lambda sistema, contenido, esquema: (crudo, uso))
    datos, _ = modelo.extraer("labor", "hoy apliqué glifosato 66, 2 litros por ha en el lote 1")
    assert datos["insumos"][0]["cantidad"] is None and datos["insumos"][0]["categoria"] is None


def test_el_esquema_de_compras_deja_margen():
    uniones, opcionales = contar(prompts.EXTRACTORES["compra"][1])
    assert (uniones, opcionales) == (4, 7)               # 26/12/2026: el IVA sumó una unión
    item = prompts.EXTRACTORES["compra"][1]["properties"]["items"]["items"]
    assert item["required"] == ["producto"]


def test_la_version_del_prompt_cambia_con_el_esquema():
    assert prompts.VERSION_PROMPT not in ("2026-12-06.2", "2026-12-08.1")


def test_la_interpretacion_suma_accion_y_opcion_sin_tocar_el_original():
    original = prompts.EXTRACTORES["compra"][1]
    esquema = prompts.con_interpretacion(original)
    assert esquema["properties"]["accion"] == {"type": "string",
                                               "enum": ["responde", "confirmar", "cancelar", "ayuda",
                                                                        "otra_cosa", "no_se_entiende"]}
    assert esquema["properties"]["opcion"] == {"type": "integer"}
    assert "accion" in esquema["required"] and "opcion" not in esquema["required"]
    assert "accion" not in original["properties"] and "accion" not in original["required"]
    assert contar(esquema)[0] == contar(original)[0]          # no suma uniones


def test_una_opcion_omitida_vuelve_como_none():
    esquema = prompts.con_interpretacion(prompts.EXTRACTORES["lluvia"][1])
    datos = completar_omitidos(esquema, {"mm": None, "fecha_dicha": None, "accion": "cancelar"})
    assert datos["opcion"] is None and datos["accion"] == "cancelar"


def test_el_clasificador_reconoce_la_ayuda():
    assert "ayuda" in prompts.ESQUEMA_CLASIFICACION["properties"]["intencion"]["enum"]


# Pedido del 15/12/2026: consultas nuevas y contexto -------------------------------------------------------------

def test_las_consultas_nuevas_no_suman_uniones():
    esquema = prompts.ESQUEMA_CONSULTA
    assert {"lotes", "productos", "quien_cargo"} <= set(esquema["properties"]["consulta"]["enum"])
    assert contar(esquema) == (12, 9)            # precio (29/12/2026) suma una; el tope es 16 y 24
    for campo in ("medida", "agrupar", "orden"):                      # con «ninguno» en vez de null, para no sumar
        assert campo in esquema["required"] and "ninguno" in esquema["properties"][campo]["enum"]
    for campo in ("comparar", "anio_comparar", "estado_ciclo", "tipo_carga", "punto", "rinde", "rinde_unidad"):
        assert campo not in esquema["required"] and "anyOf" not in esquema["properties"][campo]


def test_la_eleccion_sin_los_campos_nuevos_los_trae_en_none(monkeypatch):
    modelo = ModeloClaude(api_key="clave-de-prueba")
    uso = Uso("anthropic", "m", 1, 1, Decimal("0"), 1)
    crudo = {k: None for k in prompts.ESQUEMA_CONSULTA["required"]} | {"consulta": "gasto"}
    monkeypatch.setattr(modelo, "_llamar", lambda sistema, contenido, esquema: (dict(crudo), uso))
    datos, _ = modelo.elegir_consulta("¿cuánto gasté?")
    assert datos["comparar"] is None and datos["anio_comparar"] is None
    assert datos["estado_ciclo"] is None and datos["tipo_carga"] is None


def test_la_eleccion_se_puede_guardar_en_la_traza(monkeypatch):
    """«¿y si rinde dos toneladas y media?»: el modelo manda 2.5, que se lee como Decimal y no entra en un JSON."""
    modelo = ModeloClaude(api_key="clave-de-prueba")
    crudo = {k: None for k in prompts.ESQUEMA_CONSULTA["required"]} | {"consulta": "margen", "rinde": Decimal("2.5"), "anio": 2026}
    monkeypatch.setattr(modelo, "_llamar", lambda *_: (crudo, Uso("anthropic", "m", 1, 1, Decimal("0"), 1)))
    datos, _ = modelo.elegir_consulta("¿y si rinde dos toneladas y media?")
    assert (datos["rinde"], datos["anio"]) == ("2.5", 2026)
    json.dumps(datos)


@pytest.mark.parametrize("llamada", ["clasificar", "elegir_consulta", "extraer", "corregir"])
def test_el_contexto_va_antes_del_mensaje_y_el_sistema_explica_como_usarlo(monkeypatch, llamada):
    modelo = ModeloClaude(api_key="clave-de-prueba")
    uso = Uso("anthropic", "m", 1, 1, Decimal("0"), 1)
    vistos = []

    def llamar(sistema, contenido, esquema):
        vistos.append((sistema, contenido))
        crudo = {k: None for k in esquema["required"]} | {"intencion": "otro", "cargas": [], "consulta": "lluvia",
                                                          "accion": "responde"}
        return crudo, uso

    monkeypatch.setattr(modelo, "_llamar", llamar)
    contexto = "Hoy es jueves 3/12/2026.\nCampo Casa: Lote molino (en preparación)."
    texto = "el lote del molino de la casa"
    if llamada == "clasificar":
        modelo.clasificar(texto, contexto=contexto)
    elif llamada == "elegir_consulta":
        modelo.elegir_consulta(texto, contexto=contexto)
    elif llamada == "extraer":
        modelo.extraer("lluvia", texto, contexto=contexto)
    else:
        modelo.extraer("lluvia", texto, actual={"mm": 10}, pregunta="¿La cargo?", contexto=contexto)
    sistema, contenido = vistos[0]
    assert sistema.endswith(prompts.CONTEXTO)
    assert contenido.startswith("Contexto (lo arma el sistema; no es parte del mensaje):\n" + contexto)
    assert contenido.endswith(texto)


def test_sin_contexto_el_mensaje_va_solo(monkeypatch):
    modelo = ModeloClaude(api_key="clave-de-prueba")
    uso = Uso("anthropic", "m", 1, 1, Decimal("0"), 1)
    vistos = []
    monkeypatch.setattr(modelo, "_llamar", lambda s, c, e: (vistos.append(c) or {"mm": 1, "fecha_dicha": None}, uso))
    modelo.extraer("lluvia", "llovieron 10")
    assert vistos == ["llovieron 10"]


# Sonnet 5.5 con respaldo automático (17/12/2026) ------------------------------------------------------------------

class _Respuesta:
    def __init__(self, usage, model="claude-sonnet-5-5", stop_reason="end_turn"):
        from types import SimpleNamespace
        self.usage, self.model, self.stop_reason = usage, model, stop_reason
        self.content = [SimpleNamespace(type="text", text='{"mm": 12.5, "fecha_dicha": null}')]


def _con_respuesta(monkeypatch, modelo, respuesta):
    pedidos = []

    def crear(**kwargs):
        pedidos.append(kwargs)
        return respuesta
    monkeypatch.setattr(modelo._cliente.beta.messages, "create", crear)
    return pedidos


def test_el_bot_usa_sonnet_con_respaldo_automatico(monkeypatch):
    from types import SimpleNamespace
    from micampo.bot.modelo_claude import BETA_RESPALDO, MODELO
    from micampo.config import Config
    assert MODELO == Config.modelo == "claude-sonnet-5-5"
    modelo = ModeloClaude(api_key="clave-de-prueba")
    pedidos = _con_respuesta(monkeypatch, modelo, _Respuesta(
        SimpleNamespace(input_tokens=1000, output_tokens=100, iterations=None)))
    datos, uso = modelo.extraer("lluvia", "llovieron 12 y medio")
    assert pedidos[0]["model"] == "claude-sonnet-5-5"
    assert pedidos[0]["fallbacks"] == "default" and pedidos[0]["betas"] == [BETA_RESPALDO]
    assert datos["mm"] == Decimal("12.5")
    assert uso.costo_usd == (Decimal("2") * 1000 + Decimal("10") * 100) / Decimal(1_000_000)


def test_con_respaldo_cada_intento_se_cobra_a_su_precio(monkeypatch):
    from types import SimpleNamespace as N
    modelo = ModeloClaude(api_key="clave-de-prueba")
    intentos = [N(model="claude-sonnet-5-5", input_tokens=1000, output_tokens=0),
                N(model="claude-opus-4-8", input_tokens=1000, output_tokens=100)]
    _con_respuesta(monkeypatch, modelo, _Respuesta(N(input_tokens=1000, output_tokens=100, iterations=intentos),
                                                   model="claude-opus-4-8"))
    _, uso = modelo.extraer("lluvia", "llovieron 12 y medio")
    assert uso.modelo == "claude-opus-4-8"
    assert (uso.tokens_entrada, uso.tokens_salida) == (2000, 100)
    assert uso.costo_usd == (Decimal("2") * 1000 + Decimal("5") * 1000 + Decimal("25") * 100) / Decimal(1_000_000)


def test_las_instrucciones_van_con_cache_y_el_mensaje_aparte(monkeypatch):
    """21/12/2026: lo que cambia en cada mensaje no va en la parte guardada; si no, nunca se reutilizaría."""
    from types import SimpleNamespace as N
    modelo = ModeloClaude(api_key="clave-de-prueba")
    pedidos = _con_respuesta(monkeypatch, modelo, _Respuesta(N(input_tokens=1, output_tokens=1, iterations=None)))
    for texto, contexto in (("llovieron 12", "Hoy es lunes."), ("llovieron 30", "Hoy es martes.")):
        modelo.extraer("lluvia", texto, contexto=contexto)
    (a,), (b,) = pedidos[0]["system"], pedidos[1]["system"]
    assert a == b and a["cache_control"] == {"type": "ephemeral"}
    assert "llovieron 12" not in a["text"] and "llovieron 12" in pedidos[0]["messages"][0]["content"]


@pytest.mark.parametrize("escritos, leidos, costo", [(4000, 0, "10000"), (0, 4000, "400"), (None, None, "0")])
def test_el_costo_cuenta_la_cache(monkeypatch, escritos, leidos, costo):
    from types import SimpleNamespace as N
    modelo = ModeloClaude(api_key="clave-de-prueba")
    _con_respuesta(monkeypatch, modelo, _Respuesta(N(
        input_tokens=500, output_tokens=100, cache_creation_input_tokens=escritos, cache_read_input_tokens=leidos,
        iterations=None)))
    _, uso = modelo.extraer("lluvia", "llovieron 12")
    assert uso.tokens_entrada == 500 + (escritos or 0) + (leidos or 0)
    assert uso.costo_usd == (Decimal(2) * 500 + Decimal(10) * 100 + Decimal(costo)) / Decimal(1_000_000)


def test_si_tambien_el_respaldo_se_niega_es_un_error_del_modelo(monkeypatch):
    from types import SimpleNamespace
    from micampo.bot.modelo import ErrorModelo
    modelo = ModeloClaude(api_key="clave-de-prueba")
    _con_respuesta(monkeypatch, modelo, _Respuesta(SimpleNamespace(input_tokens=1, output_tokens=0, iterations=None),
                                                   stop_reason="refusal"))
    with pytest.raises(ErrorModelo):
        modelo.extraer("lluvia", "llovieron 10")


def test_un_documento_va_con_mas_lugar_y_mas_tiempo(monkeypatch):
    from types import SimpleNamespace
    modelo, vistos = ModeloClaude(api_key="clave-de-prueba"), {}

    def con_opciones(**opciones):
        vistos.update(opciones)
        return modelo._cliente
    monkeypatch.setattr(modelo._cliente, "with_options", con_opciones)
    pedidos = _con_respuesta(monkeypatch, modelo, _Respuesta(SimpleNamespace(input_tokens=1, output_tokens=1, iterations=None)))
    contenido = [{"type": "document"}, {"type": "text", "text": "x"}]
    modelo.leer_documento("instrucciones", contenido, {"type": "object"})
    assert pedidos[0]["messages"] == [{"role": "user", "content": contenido}] and pedidos[0]["max_tokens"] == 16_000
    assert vistos == {"timeout": 90.0, "max_retries": 1}
