"""Modelo de lenguaje con Claude (Anthropic). Desde el 17/12/2026, Claude Sonnet 5.5: en el banco de casos acertó más
que Haiku 5.5 (Parte 2, sección 6) con la misma demora. Se puede elegir otro de PRECIOS con MICAMPO_MODELO.

Respaldo automático (fallbacks "default"): si el modelo se niega a responder por sus filtros de seguridad, la API
reintenta en el mismo pedido con el modelo de respaldo que recomienda Anthropic. En un modelo sin respaldo, el pedido
corre igual que siempre.

Salida en JSON con esquema fijo (structured outputs): la respuesta siempre valida contra el esquema.

Caché de las instrucciones (pedido del 21/12/2026): cada llamada manda las mismas instrucciones largas y un mensaje corto.
Las instrucciones quedan guardadas del lado de Anthropic por 5 minutos desde el último uso, para todos los usuarios; leerlas
de ahí cuesta la veinteava parte. El mensaje, el contexto y el borrador van aparte: no se guardan.
"""
import json
import time
from decimal import Decimal

import anthropic

from micampo.bot import prompts
from micampo.bot.cargas.comun import a_texto
from micampo.bot.modelo import Clasificacion, ErrorModelo, FragmentoCarga, Uso

MODELO = "claude-sonnet-5-5"
# US$ por millón de tokens de entrada y de salida de cada modelo (precios de lista). Solo para las métricas.
PRECIOS = {"claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
           "claude-sonnet-5-5": (Decimal("2"), Decimal("10"))}
# Lo que se paga por escribir y por leer la caché de 5 minutos, sobre el precio de entrada.
CACHE_ESCRIBIR, CACHE_LEER = Decimal("1.25"), {"claude-sonnet-5-5": Decimal("0.05")}
CACHE_LEER_OTROS = Decimal("0.1")
# Un intento del respaldo con un modelo que no está en PRECIOS se cuenta al precio más alto de los posibles.
PRECIO_RESPALDO = (Decimal("5"), Decimal("25"))
BETA_RESPALDO = "server-side-fallback-2026-07-01"
MAX_TOKENS_DOCUMENTO, ESPERA_DOCUMENTO = 16_000, 90.0
PRECIO_ENTRADA, PRECIO_SALIDA = PRECIOS[MODELO]


def completar_omitidos(esquema: dict, valor):
    """Los datos opcionales que el modelo omitió vuelven como None: el resto del sistema ve la misma forma de
    siempre (un dato que no se dijo es None), vaya el dato en null o se omita (ver prompts._objeto)."""
    rama = next((r for r in esquema.get("anyOf", [esquema]) if r.get("type") != "null"), esquema)
    if isinstance(valor, dict):
        for nombre, sub in rama.get("properties", {}).items():
            if nombre not in valor:
                valor[nombre] = None
            else:
                completar_omitidos(sub, valor[nombre])
    elif isinstance(valor, list) and "items" in rama:
        for item in valor:
            completar_omitidos(rama["items"], item)
    return valor


def motivo_error_api(e: anthropic.APIError) -> tuple[str, int | None]:
    """El motivo corto de un error de la API (el tipo que informa Anthropic) y el estado HTTP. Sin el cuerpo entero:
    va a la base (micampo.bot.errores)."""
    estado = getattr(e, "status_code", None)
    cuerpo = getattr(e, "body", None)
    error = cuerpo.get("error") if isinstance(cuerpo, dict) else None
    tipo = error.get("type") if isinstance(error, dict) else None
    motivo = type(e).__name__ + (f" ({tipo})" if isinstance(tipo, str) else "")
    return motivo, estado if isinstance(estado, int) else None


def con_contexto(contexto: str | None, contenido: str) -> str:
    """El contexto del sistema va antes y separado: el modelo lo usa para entender, pero no es parte del mensaje."""
    if not contexto:
        return contenido
    return f"Contexto (lo arma el sistema; no es parte del mensaje):\n{contexto}\n\n{contenido}"


class ModeloClaude:
    version_prompt = prompts.VERSION_PROMPT

    def __init__(self, api_key: str | None = None, modelo: str = MODELO, timeout: float = 20.0):
        if modelo not in PRECIOS:
            raise ValueError(f"modelo sin precio cargado: {modelo}")
        self._precio_entrada, self._precio_salida = PRECIOS[modelo]
        self._cliente = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self._modelo = modelo
        self.version_modelos = modelo

    def _llamar(self, sistema: str, contenido: str | list[dict], esquema: dict, max_tokens: int = 4096,
                cliente: anthropic.Anthropic | None = None) -> tuple[dict, Uso]:
        inicio = time.monotonic()
        try:
            respuesta = (cliente or self._cliente).beta.messages.create(
                model=self._modelo,
                betas=[BETA_RESPALDO],
                fallbacks="default",
                max_tokens=max_tokens,   # el razonamiento de Sonnet también cuenta
                system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": contenido}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": esquema}},
            )
        except anthropic.APIError as e:
            raise ErrorModelo(*motivo_error_api(e)) from e
        if respuesta.stop_reason != "end_turn":
            raise ErrorModelo(f"respuesta sin terminar: {respuesta.stop_reason}")
        texto = next((b.text for b in respuesta.content if b.type == "text"), None)
        if texto is None:
            raise ErrorModelo("respuesta sin texto")
        try:
            datos = json.loads(texto, parse_float=Decimal)   # importes exactos, sin coma flotante
        except json.JSONDecodeError as e:
            raise ErrorModelo("respuesta que no es JSON") from e
        entrada, salida, costo = self._consumo(respuesta.usage)
        uso = Uso("anthropic", respuesta.model or self._modelo, entrada, salida, costo,
                  int((time.monotonic() - inicio) * 1000))
        return datos, uso

    def _consumo(self, usage) -> tuple[int, int, Decimal]:
        """Tokens y costo del pedido. Con respaldo, usage.iterations trae cada intento (el que se negó y el que
        respondió), cada uno al precio de su modelo; sin él, usage es el único intento. Los tokens de entrada son todos,
        también los que se guardaron o se leyeron de la caché, que input_tokens no cuenta."""
        entradas, salidas, costo = 0, 0, Decimal(0)
        for intento in getattr(usage, "iterations", None) or [usage]:
            modelo = getattr(intento, "model", None) or self._modelo
            precio_entrada, precio_salida = PRECIOS.get(modelo, PRECIO_RESPALDO)
            escritos = getattr(intento, "cache_creation_input_tokens", None) or 0
            leidos = getattr(intento, "cache_read_input_tokens", None) or 0
            costo += (precio_entrada * (intento.input_tokens + CACHE_ESCRIBIR * escritos
                                        + CACHE_LEER.get(modelo, CACHE_LEER_OTROS) * leidos)
                      + precio_salida * intento.output_tokens)
            entradas += intento.input_tokens + escritos + leidos
            salidas += intento.output_tokens
        return entradas, salidas, costo / Decimal(1_000_000)

    def leer_documento(self, sistema: str, contenido: list[dict], esquema: dict) -> tuple[dict, Uso]:
        """Una factura larga tarda y ocupa bastante más que un mensaje: 50 renglones son unos 8.000 tokens."""
        return self._llamar(sistema, contenido, esquema, MAX_TOKENS_DOCUMENTO,
                            self._cliente.with_options(timeout=ESPERA_DOCUMENTO, max_retries=1))

    def clasificar(self, texto: str, contexto: str | None = None) -> tuple[Clasificacion, Uso]:
        contenido = con_contexto(contexto, f"Mensaje:\n{texto}") if contexto else texto
        datos, uso = self._llamar(prompts.CLASIFICADOR, contenido, prompts.ESQUEMA_CLASIFICACION)
        cargas = [FragmentoCarga(c["tipo"], c["fragmento"]) for c in datos["cargas"]] if datos["intencion"] == "carga" else []
        return Clasificacion(datos["intencion"], cargas), uso

    def elegir_consulta(self, texto: str, contexto: str | None = None) -> tuple[dict, Uso]:
        contenido = con_contexto(contexto, f"Consulta:\n{texto}") if contexto else texto
        datos, uso = self._llamar(prompts.SELECTOR_CONSULTA, contenido, prompts.ESQUEMA_CONSULTA)
        datos = {k: a_texto(v) if isinstance(v, Decimal) else v for k, v in datos.items()}    # la elección se guarda como JSON
        return completar_omitidos(prompts.ESQUEMA_CONSULTA, datos), uso

    def elegir_cargas(self, texto: str, cargas: list[str], modo: str,
                      contexto: str | None = None) -> tuple[dict, Uso]:
        sistema, esquema = ((prompts.ELEGIR_PENDIENTES, prompts.ESQUEMA_ELEGIR_PENDIENTES) if modo == "pendientes"
                            else (prompts.ELEGIR_CARGADAS, prompts.ESQUEMA_ELEGIR_CARGADAS))
        lista = "\n\n".join(f"{k}. {c}" for k, c in enumerate(cargas, 1))
        contenido = f"Cargas:\n{lista}\n\nMensaje:\n{texto}"
        if contexto:
            sistema += prompts.CONTEXTO
            contenido = con_contexto(contexto, contenido)
        return self._llamar(sistema, contenido, esquema)

    def extraer(self, tipo: str, texto: str, actual: dict | None = None,
                pregunta: str | None = None, contexto: str | None = None) -> tuple[dict, Uso]:
        if tipo not in prompts.EXTRACTORES:
            raise ValueError(f"no hay extractor para {tipo}")
        sistema, esquema = prompts.EXTRACTORES[tipo]
        if actual is None:
            contenido = texto
        else:
            borrador = json.dumps(actual, ensure_ascii=False, sort_keys=True)
            contenido = f"Borrador actual:\n{borrador}\n\nCorrección:\n{texto}"
            if pregunta:
                # La misma llamada de la corrección, con la pregunta: interpreta la respuesta en su contexto.
                sistema, esquema = sistema + prompts.INTERPRETACION, prompts.con_interpretacion(esquema)
                contenido = f"Pregunta del bot:\n{pregunta}\n\nBorrador actual:\n{borrador}\n\nRespuesta:\n{texto}"
        if contexto:
            sistema += prompts.CONTEXTO
            contenido = con_contexto(contexto, contenido if actual is not None else f"Mensaje:\n{texto}")
        datos, uso = self._llamar(sistema, contenido, esquema)
        return completar_omitidos(esquema, datos), uso
