"""Textos fijos del bot (RNF-11: cortos y en español rioplatense). No los genera el modelo."""
import re
import unicodedata

NO_REGISTRADO = ("Este número no está registrado en Mi Campo. Pedile al dueño del establecimiento que te invite "
                 "desde el panel.")
SIN_ESTABLECIMIENTO = "Tu número no está asociado a ningún establecimiento activo de Mi Campo."
# RB-27 (texto del diseño). Por ahora se responde cada vez; responder una sola vez es para después.
FUERA_DE_TEMA = ("No te puedo responder eso. Solo cargo datos y respondo consultas sobre tus lotes, labores, stock, "
                 "lluvias, costos y ventas.")
AUDIO_NO_DISPONIBLE = "Todavía no puedo escuchar audios. Mandámelo por escrito, por favor."
AUDIO_SIN_TEXTO = "No entendí nada en el audio. ¿Me lo mandás de nuevo o por escrito?"
AUDIO_LARGO = "El audio es muy largo. Mandámelo en partes de hasta 3 minutos, o por escrito."
PILOTO_2 = ("Las cosechas, los envíos y las ventas todavía no se pueden cargar. Guardé tu mensaje para cargarlo "
            "cuando esté disponible.")
NO_DISPONIBLE = "Todavía no puedo cargar {que} por acá. Cargalo desde el panel."
NADA_PENDIENTE = "No tengo ninguna carga esperando confirmación."
CANCELADO = "Listo, no la cargué."
PEDIR_CORRECCION = "Decime el dato correcto. Por ejemplo: {ejemplo}."
NO_ENTENDI = "No te entendí. Respondé Sí, Corregir o Cancelar."
CORREGIR_O_CANCELAR = "¿Querés corregir algo o cancelar la carga?"
VENCIDO = "La carga anterior ({resumen}) se venció sin confirmar y no la guardé."
ERROR = "Tuve un problema y no cargué nada. Probá de nuevo en un rato."
CONFIRMAR_DESHACER = "Tu última carga fue:\n{resumen}.\n¿La anulo?"
DESHACER_CANCELADO = "Listo, no anulé nada."
NADA_PARA_DESHACER = "No encontré ninguna carga tuya hecha por acá para deshacer."
YA_DESHECHA = "Tu última carga ({resumen}) ya está anulada."
NO_SE_PUEDE_DESHACER = "No puedo anular tu última carga ({resumen}). {motivo}"
DESHACER_VENCIDO = "Se venció el pedido para deshacer ({resumen}) y no anulé nada."
DESHACER_CON_PENDIENTE = ("Tengo una carga esperando que la confirmes. Si no la querés, respondé Cancelar; "
                          "después podés deshacer la anterior.")
SI_O_CANCELAR = "No te entendí. Respondé Sí o Cancelar."
# Otra carga o una consulta mientras se espera la respuesta de una carga (RB-22; decisión del 15/12/2026).
OTRA_CARGA_EN_ESPERA = "Eso parece otra carga: la anoto y la vemos apenas terminemos con esta."
SIGO_ESPERANDO = "Sigo esperando tu respuesta."
EN_PAUSA = ("El bot está en pausa por un rato y no estoy cargando nada. Tus mensajes quedan guardados; cuando "
            "vuelva, mandá de nuevo lo que quieras cargar.")
LIMITE_DIARIO = ("Llegaste al límite de {n} mensajes de hoy. Mañana seguimos; lo que mandes hasta entonces no lo "
                 "voy a cargar.")
VARIAS_EN_COLA = "Tengo {n} cargas tuyas. La primera:"
# Dos respuestas seguidas sin avance: lo que hay, lo que falta y la salida, en vez de repetir la misma pregunta.
SIN_AVANCE_DATO = ("Sigo sin entenderte. Tengo esto:\n{resumen}.\nMe falta: {pregunta}\n"
                   "Respondé solo eso, o Cancelar y la cargás desde el panel.")
SIN_AVANCE_CONFIRMACION = ("Sigo sin entenderte. Tengo esto:\n{resumen}.\n"
                           "Si está bien, Sí. Si hay que cambiar algo, Corregir. Si no la querés, Cancelar.")
AYUDA_PREGUNTA = "Para seguir con la carga necesito este dato. Si no la querés, respondé Cancelar."
AYUDA = ("Mandame un audio o un texto con lo que pasó y lo cargo. Antes de guardar te muestro lo que entendí para "
         "que lo confirmes.\n"
         "- Lluvias: «llovieron 20 mm ayer».\n"
         "- Labores (siembra, pulverización, fertilización, carpidor, disco, rastra, rolo, carpida u otra): "
         "«ayer fumigamos el lote 3 con 2 litros de glifosato por hectárea».\n"
         "- Compras de productos: «compré 200 litros de glifosato a 4,5 dólares».\n"
         "- Gasoil: «trajeron 5000 litros a 2050 pesos el litro».\n"
         "También te cuento:\n"
         "- Cuánto llovió: «¿cuánto llovió este mes?».\n"
         "- El stock y los repuestos: «¿cuánto glifosato me queda?», «¿qué repuestos hay para el John Deere?», «pasame "
         "los productos que tengo».\n"
         "- Cuánto gasoil se cargó: «¿cuánto gasoil se cargó este año?».\n"
         "- Qué se hizo en un lote o un campo: «¿qué se hizo en el lote 5 este mes?», «¿cuándo arrancó la siembra en "
         "el lote 3?», «¿cuándo se fumigó en La Loma?».\n"
         "- Tus lotes: «pasame los lotes con soja», «¿qué lotes están en preparación?».\n"
         "- Cuánto se lleva gastado en un lote, una campaña o el establecimiento: «¿cuánto se va gastando en el lote "
         "3?», «¿cuánto llevo gastado en la soja 26/27?», «costos de este mes», «comparame con el año pasado».\n"
         "- Quién cargó algo: «¿quién cargó la pulverización de hoy del lote frente?».\n"
         "Para anular lo último que cargaste: «deshacer».")

NOMBRES_TIPO = {"compra": "compras", "labor": "labores", "otra_carga": "eso", "lluvia": "lluvias",
                "combustible": "gasoil",
                "cosecha": "cosechas", "envio": "envíos", "venta": "ventas"}


def normalizar(texto: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", sin_acentos)).strip()


_SI = {"si", "s", "dale", "ok", "okey", "oka", "confirmo", "confirmar", "correcto", "esta bien", "cargala",
       "si cargala", "perfecto", "de una", "si dale", "dale si", "si confirmo", "si correcto", "joya", "listo"}
_CANCELAR = {"cancelar", "cancela", "cancelala", "no la cargues", "no cargues", "no cargues nada", "dejalo",
             "deja", "anula", "olvidalo", "no no", "no gracias"}
_CORREGIR = {"corregir", "corrijo", "corregi", "corrige", "corregila", "cambiar", "editar", "modificar",
             "quiero corregir", "hay que corregir", "esta mal"}
_NO = {"no", "nop", "negativo"}


# Muletillas de los audios: no cambian lo que se responde («eh, sí», «bueno, dale»).
_RELLENO = {"eh", "ehh", "ehm", "em", "mm", "mmm", "ah", "este", "bueno", "che", "y", "pues", "entonces", "igual",
            "nomas", "noma", "ya", "vos", "bien"}
# Un Sí puede ser solo estas palabras, en cualquier orden y repetidas («sisi cargalo», «si si dale cargala»), con al
# menos una de _AFIRMA. Cualquier otra palabra (un número, un lote, «pero») ya no es solo un Sí: lo lee el modelo.
_AFIRMA = {"si", "sii", "sisi", "dale", "ok", "okey", "oka", "okas", "confirmo", "confirmado", "correcto", "perfecto",
           "joya", "listo", "cargala", "cargalo", "cargalas", "cargalos", "mandala", "mandalo", "metele", "exacto",
           "genial", "buenisimo", "guardala", "guardalo", "hacelo", "hacela", "va"}
_SOLO_SI = _AFIRMA | {"de", "una", "esta", "todo", "asi", "es", "eso", "carga", "cargar", "confirmar", "confirma"}
# Lo mismo para cancelar («no no, dejalo», «eh, no, cancelala»).
_CANCELA = {"cancelar", "cancela", "cancelala", "cancelalo", "dejalo", "dejala", "deja", "anula", "anulala",
            "olvidalo", "olvidala", "olvidate", "cargues"}
_SOLO_CANCELAR = _CANCELA | {"no", "la", "lo", "nada", "gracias", "mejor"}
_NIEGA = {"no", "nop", "nunca", "pero", "cancela", "cancelar", "cancelala", "espera", "corregir", "corregi", "mal"}


def _palabras(texto: str) -> list[str]:
    """Normalizado, sin muletillas y sin repetir la misma palabra seguida («sí, sí» es «sí»)."""
    palabras = [p for p in normalizar(texto).split() if p not in _RELLENO]
    return [p for i, p in enumerate(palabras) if i == 0 or p != palabras[i - 1]]


def interpretar_respuesta(texto: str | None) -> str | None:
    """Respuesta a una confirmación, con reglas fijas: 'si', 'cancelar', 'corregir', 'no' o None (otra cosa)."""
    if not texto:
        return None
    palabras = _palabras(texto)
    for t in dict.fromkeys((normalizar(texto), " ".join(palabras))):
        for valor, frases in (("si", _SI), ("cancelar", _CANCELAR), ("corregir", _CORREGIR), ("no", _NO)):
            if t in frases:
                return valor
    if palabras and set(palabras) <= _SOLO_SI and _AFIRMA & set(palabras):
        return "si"
    if palabras and set(palabras) <= _SOLO_CANCELAR and _CANCELA & set(palabras):
        return "cancelar"
    return None


def afirma(texto: str | None) -> bool:
    """Si el mensaje tiene una palabra de sí y ninguna de no. El modelo puede entender un Sí que las reglas no
    («Eh, sí, sí, Carlos»), pero solo se ejecuta si además pasa esta regla fija (RB-07, RB-09)."""
    palabras = set(_palabras(texto or ""))
    return bool(palabras & _AFIRMA) and not palabras & _NIEGA
