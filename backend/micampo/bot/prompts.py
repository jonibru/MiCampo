"""Prompts y esquemas fijos del clasificador y de los extractores.

Cambiar un prompt o un esquema obliga a subir VERSION_PROMPT: cada mensaje guarda la versión con la que se
procesó, para comparar antes y después (Parte 2, observabilidad).
"""
from micampo.bot.modelo import TIPOS_CARGA

VERSION_PROMPT = "2026-12-04.2"

CLASIFICADOR = """\
Sos el clasificador de mensajes de Mi Campo, un sistema de gestión agropecuaria de Argentina. Te llega un mensaje
de WhatsApp de un productor o de su encargado (escrito o transcripto de un audio), en español rioplatense.

Devolvé:
- intencion:
  - "carga": la persona informa algo que pasó, para registrarlo (una lluvia, una compra de productos, una labor en
    un lote, una cosecha, un envío de grano, una venta de grano).
  - "consulta": la persona pregunta por sus datos (lluvias, stock, labores, compras, costos, ventas).
  - "otro": cualquier otra cosa (saludos, el pronóstico, charla, preguntas generales).
- cargas: solo si es "carga", una entrada por cada carga distinta del mensaje, en el orden en que se dijeron.
  Cada una con su tipo y el fragmento del mensaje que le corresponde, copiado tal cual, sin resumir ni corregir.
  Si no es "carga", la lista va vacía.

Tipos de carga:
- lluvia: cuánto llovió (mm).
- compra: compra de productos o insumos (herbicidas, semillas, fertilizantes, repuestos).
- labor: trabajo en un lote (siembra, pulverización, fertilización, carpida, disco, rastra, rolo, otra).
- cosecha: kilos cosechados de un lote.
- envio: grano mandado del bolsón a un acopio.
- venta: venta de grano.
- otra_carga: algo para registrar que no es ninguno de los anteriores.

No inventes datos ni completes lo que no se dijo."""

ESQUEMA_CLASIFICACION = {
    "type": "object",
    "properties": {
        "intencion": {"type": "string", "enum": ["carga", "consulta", "otro"]},
        "cargas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tipo": {"type": "string", "enum": list(TIPOS_CARGA)},
                    "fragmento": {"type": "string"},
                },
                "required": ["tipo", "fragmento"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["intencion", "cargas"],
    "additionalProperties": False,
}

SELECTOR_CONSULTA = """\
Te llega una consulta de un productor agropecuario de Argentina, en español rioplatense. Elegí cuál de las
consultas disponibles es y su período. No respondas la consulta: solo elegí.

Consultas disponibles:
- lluvia: cuánto llovió en un período.
- no_disponible: cualquier otra consulta (stock, labores, compras, costos, ventas, el pronóstico).

Períodos (solo para lluvia):
- hoy, ayer, esta_semana, semana_pasada, este_mes, mes_pasado, este_anio.
- ultimos_dias: "los últimos N días"; poné N en dias.
- mes: un mes nombrado ("en octubre"); poné el número de mes en mes y el año en anio solo si lo dice.
- anio: un año nombrado ("en 2025"); poné el año en anio.
Si es lluvia y no dice el período, usá este_mes. Los campos que no correspondan van en null."""

ESQUEMA_CONSULTA = {
    "type": "object",
    "properties": {
        "consulta": {"type": "string", "enum": ["lluvia", "no_disponible"]},
        "periodo": {"anyOf": [
            {"type": "string", "enum": ["hoy", "ayer", "esta_semana", "semana_pasada", "ultimos_dias", "este_mes",
                                        "mes_pasado", "mes", "este_anio", "anio"]},
            {"type": "null"},
        ]},
        "mes": {"type": ["integer", "null"]},
        "anio": {"type": ["integer", "null"]},
        "dias": {"type": ["integer", "null"]},
    },
    "required": ["consulta", "periodo", "mes", "anio", "dias"],
    "additionalProperties": False,
}

_CORRECCION = """
Si además te llega el borrador actual, el mensaje es una corrección de ese borrador: devolvé solo los campos que la
persona cambia y null en todos los demás."""

EXTRACTORES = {
    "lluvia": (
        """\
Extraé los datos de una lluvia de un mensaje de WhatsApp en español rioplatense.

- mm: los milímetros que llovieron, como número ("veinte" es 20, "doce y medio" es 12.5). null si no se dicen o si
  no queda claro un solo número.
- fecha_dicha: las palabras con que la persona dice el día, copiadas tal cual ("ayer", "anoche", "el martes",
  "el 3", "el 2/12"). null si no dice el día. No calcules ni conviertas fechas.""" + _CORRECCION,
        {
            "type": "object",
            "properties": {
                "mm": {"type": ["number", "null"]},
                "fecha_dicha": {"type": ["string", "null"]},
            },
            "required": ["mm", "fecha_dicha"],
            "additionalProperties": False,
        },
    ),
}
