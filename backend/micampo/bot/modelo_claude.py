"""Modelo de lenguaje con Claude (Anthropic). Diseño: Claude Haiku 5.5 (Parte 2, sección 6).

Salida en JSON con esquema fijo (structured outputs): la respuesta siempre valida contra el esquema.
"""
import json
import time
from decimal import Decimal

import anthropic

from micampo.bot import prompts
from micampo.bot.modelo import Clasificacion, ErrorModelo, FragmentoCarga, Uso

MODELO = "claude-haiku-5-5"
# US$ por millón de tokens de entrada y de salida (diseño, Parte 2, sección 6). Solo para las métricas.
PRECIO_ENTRADA = Decimal("0.10")
PRECIO_SALIDA = Decimal("0.50")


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
        self._cliente = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self._modelo = modelo
        self.version_modelos = modelo

    def _llamar(self, sistema: str, contenido: str, esquema: dict) -> tuple[dict, Uso]:
        inicio = time.monotonic()
        try:
            respuesta = self._cliente.messages.create(
                model=self._modelo,
                max_tokens=2048,
                system=sistema,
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
        entrada, salida = respuesta.usage.input_tokens, respuesta.usage.output_tokens
        uso = Uso("anthropic", self._modelo, entrada, salida,
                  (PRECIO_ENTRADA * entrada + PRECIO_SALIDA * salida) / Decimal(1_000_000),
                  int((time.monotonic() - inicio) * 1000))
        return datos, uso

    def clasificar(self, texto: str, contexto: str | None = None) -> tuple[Clasificacion, Uso]:
        contenido = con_contexto(contexto, f"Mensaje:\n{texto}") if contexto else texto
        datos, uso = self._llamar(prompts.CLASIFICADOR, contenido, prompts.ESQUEMA_CLASIFICACION)
        cargas = [FragmentoCarga(c["tipo"], c["fragmento"]) for c in datos["cargas"]] if datos["intencion"] == "carga" else []
        return Clasificacion(datos["intencion"], cargas), uso

    def elegir_consulta(self, texto: str, contexto: str | None = None) -> tuple[dict, Uso]:
        contenido = con_contexto(contexto, f"Consulta:\n{texto}") if contexto else texto
        datos, uso = self._llamar(prompts.SELECTOR_CONSULTA, contenido, prompts.ESQUEMA_CONSULTA)
        return completar_omitidos(prompts.ESQUEMA_CONSULTA, datos), uso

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
