"""Qué se le puede ir pidiendo al modelo mientras clasifica el mensaje (pedido del 23/12/2026).

Un mensaje nuevo lleva dos llamadas al modelo, una atrás de la otra: clasificar (¿carga o consulta?, ¿de qué tipo?) y
leer los datos de ese tipo. Muchas veces el tipo se ve en las palabras («sembramos», «compré»), así que la segunda se pide
junto con la primera y la persona espera una sola.

Es solo una apuesta y no decide nada: el worker usa lo adelantado si la clasificación pide exactamente esa llamada, y si
no, lo descarta. El resultado es el mismo que sin adelantar; errarle cuesta una llamada de más. Con los mensajes del 10
al 23/12/2026 se aprovechaba en 57 de 118 y se descartaba en 26.
"""
import re

from micampo.bot.textos import normalizar

CONSULTA = "consulta"
# En orden: vale la primera que aparece. Con None no se adelanta nada. El texto va sin acentos ni signos; una pregunta
# empieza con "?".
PALABRAS: list[tuple[str | None, re.Pattern]] = [(tipo, re.compile(patron)) for tipo, patron in (
    (None, r"puedo|ayuda|entendes|\bcomo (te|se|hago|cargo)\b"),            # la ayuda no lleva otra llamada
    (None, r"equivoq|borra|cargaste|correg|anula|cancel|suspend|elimin"),   # cambiar algo ya cargado es otra llamada
    (CONSULTA, r"^\?|^(cuant|cuando|que|quien|mostrame|decime)"),
    (CONSULTA, r"\bva a llover\b|\bpronostico\b"),                          # sin signos: «quiero fumigar, va a llover mañana»
    ("cosecha", r"\b(cosech|trill)"),
    ("alquiler_grano", r"\balquiler"),                                      # «le entregué 20 toneladas a Sánchez por el alquiler»
    ("silobolsa_vacia", r"\b(se vacio|vaciamos|vacie|quedo vacia)\b"),
    ("venta", r"\b(vendi|vendimos|vendieron)\b"),
    ("ajuste_grano", r"\b(sacamos|saque|sacaron|perdimos|se perdieron|se pudrieron|se mojaron)\b.*\b(toneladas?|t|kilos|kg|quintal(es)?)\b"),
    ("envio", r"\b(mande|mandamos|llevamos|entregue|entregamos)\b.*\b(tonelada|t|kilos|kg|quintal|camion)"),
    (None, r"\bhech[ao]s?\b|\bpdf\b"),                                      # una orden hecha o su PDF van por otro lado
    ("orden", r"\bordene?s?\b|plaguer"),
    ("uso", r"^(se )?(uso|use|usamos|usaron|cambie|cambiamos|cambiaron)\b"),
    ("silobolsa", r"silo ?bolsa|embols"),
    ("combustible", r"gas ?oil|combustible|diesel"),
    ("labor", r"sembr|siembr|fumig|pulveriz|aplic|fertiliz|carpi|\b(disco|rastra|rolo)"),
    ("compra", r"\bcompr"),
    ("lluvia", r"llov|lluvia|milimetro|\bmm\b"),
)]


def adivinar(texto: str) -> str | None:
    """El tipo de carga, o "consulta", que sugieren las palabras del mensaje. None si no conviene apostar."""
    limpio = normalizar(texto)
    if "?" in texto or "¿" in texto:
        limpio = f"? {limpio}"
    return next((tipo for tipo, patron in PALABRAS if patron.search(limpio)), None)
