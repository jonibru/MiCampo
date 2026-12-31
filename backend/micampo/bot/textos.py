"""Textos fijos del bot (RNF-11: cortos y en español rioplatense). No los genera el modelo."""
import re
import unicodedata
from datetime import datetime

from micampo.fechas import ZONA

NO_REGISTRADO = ("Este número no está registrado en Mi Campo. Pedile al dueño del establecimiento que te invite "
                 "desde el panel.")
# Activar el WhatsApp de una cuenta nueva (RF-23), según lo que responde app.verificar_telefono.
VERIFICACION = {
    "nada": NO_REGISTRADO,
    "verificado": ("Listo, tu WhatsApp quedó activado. Ya podés mandarme audios o mensajes. Por ejemplo: "
                   "«ayer llovieron 20 mm»."),
    "falta": ("Antes de empezar hay que activar este WhatsApp. Mandame el código de 6 números que te muestra el panel, "
              "en Inicio."),
    "incorrecto": "Ese no es el código. Fijate en el Inicio del panel y mandámelo de nuevo.",
    "vencido": "Ese código venció. Pedí uno nuevo en el Inicio del panel y mandámelo.",
    "bloqueado": "Fueron muchos intentos con ese código. Pedí uno nuevo en el Inicio del panel y mandámelo.",
}
SIN_ESTABLECIMIENTO = "Tu número no está asociado a ningún establecimiento activo de Mi Campo."
# RB-27 (texto del diseño). Por ahora se responde cada vez; responder una sola vez es para después.
FUERA_DE_TEMA = ("No te puedo responder eso. Solo cargo datos y respondo consultas sobre tus lotes, labores, stock, "
                 "lluvias, costos y ventas.")
# Un video o un archivo de un tipo que no se lee (informe del 28/12/2026): se dice qué mandar.
ARCHIVO_NO_SE_LEE = "Ese archivo no lo puedo leer. Mandame una foto o un PDF."
# La ubicación es de la zona de lluvia y la heredan sus campos (pedido del 30/12/2026; micampo/bot/zona_ubicacion.py).
UBICACION_DE_UNA = "¿La guardo en la zona {zona}? La usan sus campos para el pronóstico."
UBICACION_DE_CUAL = "¿De qué zona es esta ubicación? La usan sus campos para el pronóstico."
UBICACION_DEL_CAMPO = "La ubicación se guarda por zona, y {campo} {estan} en {zona}. ¿La guardo en la zona {zona}?"
UBICACION_CAMPO_VARIAS = "La ubicación se guarda por zona. Las de {campo} son estas:"
UBICACION_AMBIGUA = "Puede ser más de una zona. ¿En cuál guardo la ubicación?"
UBICACION_FALTA_EL_SI = "Todavía no la guardé: respondé solo «Sí» o «No»."
UBICACION_CAMPO_SIN_ZONA = ("{campo}: no tiene una zona asignada. Se la podés poner en el panel, en Zonas de lluvia. "
                            "¿De qué zona es esta ubicación?")
UBICACION_NO_ENTENDI = "No entendí de qué zona es la ubicación. Si no la querés guardar, respondé «cancelar»."
UBICACION_NO_GUARDADA = "Listo, no la guardé."
UBICACION_NO_SIRVE = "Esa ubicación no me sirve: tiene que ser un punto en la Argentina."
UBICACION_SOLO_DUENO = "La ubicación de una zona la carga solo el dueño."
UBICACION_SIN_ZONAS = ("Todavía no hay zonas de lluvia. Creá una en el panel, en Zonas de lluvia, elegí sus campos y después "
                       "mandame la ubicación.")
UBICACION_DESPUES = "La ubicación no la guardé: mandámela de nuevo cuando terminemos con esto."
AUDIO_NO_DISPONIBLE = "Todavía no puedo escuchar audios. Mandámelo por escrito, por favor."
AUDIO_SIN_TEXTO = "No entendí nada en el audio. ¿Me lo mandás de nuevo o por escrito?"
AUDIO_LARGO = "El audio es muy largo. Mandámelo en partes de hasta 3 minutos, o por escrito."
DOCUMENTO_NO_ES_FACTURA = ("Por ahora solo leo facturas de compra, y eso parece {que}. Si compraste algo, mandame la factura o "
                           "contámelo por audio o por texto.")
DOCUMENTO_NO_SE_LEE = "No la puedo leer bien. Sacale otra foto, derecha, con luz y que entre toda la hoja, o mandame el PDF."
DOCUMENTO_SIN_PRODUCTOS = "En esa factura no encontré productos para cargar."
DOCUMENTO_NOMBRES = {"nota_credito": "una nota de crédito", "nota_debito": "una nota de débito", "remito": "un remito",
                     "presupuesto": "un presupuesto", "recibo": "un recibo", "carta_de_porte": "una carta de porte",
                     "otro": "otra cosa"}
# Una factura que solo trae combustible: un mensaje solo, con lo que se leyó (informe del 28/12/2026).
DOCUMENTO_COMBUSTIBLE = "Leí {que}. El combustible no lo cargo desde la factura: mandámelo por audio o por texto."
# Por ErrorArchivo.motivo (micampo.lector.archivo).
DOCUMENTO_RECHAZADO = {
    "tamano": "El archivo es muy grande. Mandame una foto o un PDF más liviano.",
    "paginas": "El PDF tiene muchas páginas. Mandame solo la factura (hasta 10).",
    "clave": "El PDF tiene contraseña y no lo puedo abrir. Mandame una foto o uno sin contraseña.",
}
DOCUMENTO_ROTO = "No pude abrir el archivo. Mandámelo de nuevo, como foto o como PDF."
NO_DISPONIBLE = "Todavía no puedo cargar {que} por acá. Cargalo desde el panel."
NADA_PENDIENTE = "No tengo ninguna carga esperando confirmación."
CANCELADO = "Listo, no la cargué."
PEDIR_CORRECCION = "Decime el dato correcto. Por ejemplo: {ejemplo}."
# La confirmación invita a corregir diciendo el dato, sin pasar por el botón (análisis del 17/12/2026).
LA_CARGO = "¿La cargo? Si algo está mal, decime qué cambia."
# Lo que no se entendió se cita, así la persona ve qué escuchó el bot (un audio mal transcripto se nota enseguida).
# Repite lo que se confirma: si no, la persona no sabe qué tiene que estar bien (nota del 17/12/2026).
NO_ENTENDI = ("No entendí «{dicho}». Tengo esto:\n\n{resumen}.\n\nSi está bien, respondé Sí; si algo está mal, decime "
              "qué cambia; si no la querés, Cancelar.")
YA_LO_TENGO = ("Eso ya lo tengo así:\n\n{resumen}.\n\nSi está bien, respondé Sí; si algo está mal, decime qué cambia; si no la "
               "querés, Cancelar.")
CON_EL_NUMERO = "Contestame con el número de la lista."
NO_ENTENDI_DATO = "No entendí «{dicho}»."
# Una respuesta que descarta opciones de la lista pero no alcanza para elegir una («Glifosato» entre tres glifosatos).
QUEDAN = "Entendí «{dicho}», pero hay {n} que coinciden. ¿Cuál?"
# Contestó dudando («mm no sé, revisar, 1»): se toma lo que dijo y se avisa antes del Sí (informe del 28/12/2026).
AVISO_DUDA = "Ojo: contestaste con dudas («{dicho}»){tomado}: fijate que esté bien antes del Sí."
TOMADO_CON_DUDA = ". Tomé «{opcion}»"
CORREGIR_O_CANCELAR = "¿Querés corregir algo o cancelar la carga?"
VENCIDO = "La carga anterior ({resumen}) se venció sin confirmar y no la guardé."
# Un borrador de antes del 26/12/2026, con la cuenta que descontaba bolsas de más.
REPARTO_VIEJO = ("Cambié la forma de repartir las bolsas entre lotes, y esta carga ({resumen}) tenía la cuenta anterior, que podía "
                 "descontar de más. No la cargué: mandámela de nuevo, por favor.")
MENSAJE_NO_TOMADO = "Tu último mensaje tampoco lo tomé: si era otra cosa, repetímelo."
ERROR = "Tuve un problema y no cargué nada. Probá de nuevo en un rato."
CONFIRMAR_DESHACER = "Tu última carga fue:\n\n{resumen}.\n\n¿La anulo?"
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
SIN_AVANCE_DATO = ("Sigo sin entenderte. Tengo esto:\n\n{resumen}.\n\nMe falta: {pregunta}\n\n"
                   "Respondé solo eso, o Cancelar y la cargás desde el panel.")
SIN_AVANCE_CONFIRMACION = ("Sigo sin entenderte. Tengo esto:\n\n{resumen}.\n\n"
                           "Si está bien, Sí. Si hay que cambiar algo, Corregir. Si no la querés, Cancelar.")
AYUDA_PREGUNTA = "Para seguir con la carga necesito este dato. Si no la querés, respondé Cancelar."
SALUDO = "Hola {nombre} 👋"

# Varias cargas de un mensaje se confirman juntas (decisión del 17/12/2026: reemplaza "confirmar de a una" de RB-22 y
# HU-21 dentro de un mismo mensaje; los mensajes distintos siguen en cola, de a uno).
GRUPO_TITULO = "Entendí {n} cargas. Revisalas:"
CONFIRMAR_GRUPO = ("¿Las cargo? Sí carga las {n}. Si alguna está mal, decime cuál y qué cambia (por ejemplo: "
                   "«la 2 fue ayer»). Para sacar una: «la 2 no». Cancelar no carga ninguna.")
CARGADAS_GRUPO = "Listo, cargué las {n}:"
NINGUNA_CARGADA = "Listo, no cargué ninguna."
QUITADA = "Listo, saco la {k}."
PEDIR_CORRECCION_GRUPO = "Decime cuál y qué cambia. Por ejemplo: «la 2 fue ayer» o «la 1 fueron 30 mm»."
QUE_CAMBIA = "¿Qué cambia en la {k}? ({resumen})"
CORREGIR_O_CANCELAR_GRUPO = "¿Querés corregir alguna o cancelar todas?"
NO_ENTENDI_GRUPO = "No entendí «{dicho}». Te las repito:\n\n{grupo}"
# Corregir o anular por el bot una carga ya hecha (decisión del 17/12/2026: amplía RB-10 a las cargas recientes).
CORRIJO = "¿La corrijo así? Si algo está mal, decime qué cambia."
CORRECCION_DE = "✏️ Corrijo {nombre} que cargaste ({resumen}). Así queda:"
NO_CAMBIA_NADA = "Con eso no cambia nada. ¿Qué dato corrijo?"
CAMBIARON_LOS_NUMEROS = "Mientras tanto se cargó otra cosa y cambiaron los números. Fijate de nuevo."
QUEDA_IGUAL = "{resumen}. Queda como estaba."
# Una corrección que no se puede hacer no queda esperando respuesta (29/12/2026: había que adivinar que se salía con Cancelar).
QUEDO_COMO_ESTABA = "No cambié nada: quedó como estaba."
CORRIJO_LABOR = "✏️ Corrijo la labor: {resumen}.\nCambia:"
SI_FUE_SERVICIO = "Si fue un servicio contratado, decime cuánto te cobraron y lo cambio."
CORREGIDA = "Listo, corregí {nombre}: {resumen}."
CONFIRMAR_ANULAR = "Anulo esta carga:\n\n{resumen}.\n\n¿La anulo?"
NADA_PARA_MODIFICAR = ("No encontré cargas tuyas hechas por acá en los últimos {dias} días. Si es una labor, decime cuál "
                       "fue y en qué lote; para cambiar otra cosa, entrá al panel.")
NO_ENCUENTRO_LA_CARGA = ("No encuentro esa carga entre las que hiciste por acá en los últimos {dias} días. Decime qué fue, "
                         "el lote y el día, por ejemplo: «corregir la siembra del lote 2 del 21/12». Si no es una labor y es "
                         "más vieja o la cargaste en el panel, cambiala desde ahí.")
CUAL_LABOR = "¿Cuál de estas labores querés {que}?"
CUAL_CARGA = "¿Cuál de estas cargas querés {que}?"
CUAL_MODIFICAR = "¿Cuál de tus últimas cargas querés {que}?"
RESPONDE_NUMERO = "Respondé con el número."
MODIFICAR_VENCIDO = "Se venció la pregunta y no cambié nada."
NADA_CAMBIADO = "Listo, no cambié nada."
MODIFICAR_CON_PENDIENTE = ("Tengo una carga esperando que la confirmes. Terminemos con esta y después decime qué querés "
                           "cambiar de la anterior.")
# Un costo de servicio dicho en una labor que no fue contratada (logs del 17/12/2026: «fue con dron, 10 dólares»).
# Órdenes para el plaguero (23/12/2026; mejoras de diciembre, punto B). El texto de la orden va en un mensaje solo.
ORDEN_LISTA = "Reenviale ese mensaje al plaguero. Cuando termine, respondeme *hecho*."
ORDENES_LISTAS = "Reenviale esos mensajes al plaguero. Cuando termine, respondeme *hecho*."
ORDEN_TACHADAS = "Las tachadas salen de tu tanque y tu caldo. Si son otras, decime por ejemplo «2 de 55»."
ORDEN_REEMPLAZA = "Reemplaza a la {orden}, que quedó anulada."
ORDEN_TANQUE = "Para las próximas órdenes con {equipo} uso el mismo tanque y caldo."
ORDEN_POR_STOCK = "Puse {producto}, que es el que tiene stock. Si es otro, decime cuál."
ORDEN_CANCELADA = "Listo, no armé la orden."
ORDEN_DESPUES = "La orden la armo apenas terminemos con esto."
# La orden de una aplicación dicha o ya cargada (pedido del 26/12/2026).
ORDEN_O_HECHA = "¿Armo la orden de trabajo o ya se aplicó?"
LA_CARGO_Y_ORDEN = "¿La cargo como ya aplicada? La orden de trabajo te la armo después. Si algo está mal, decime qué cambia."
GRUPO_Y_ORDENES = "Las órdenes de trabajo te las armo después."
ORDEN_LISTA_HECHA = "Ese mensaje es para el plaguero. La aplicación ya está cargada, así que la {orden} figura como hecha."
ORDENES_LISTAS_HECHAS = ("Esos mensajes son para el plaguero. Las aplicaciones ya están cargadas, así que las órdenes figuran "
                         "como hechas.")
ORDEN_QUE_YA_TENIA = "Es la {orden}, que ya tenía esa aplicación."
ORDEN_OTRO_EQUIPO = "La orden de trabajo es para mosquito o dron, y esa aplicación fue con otro equipo."
PEDIR_ORDEN = "Armame la orden de la aplicación en {lote}"      # lo que dice el botón, si se toca más tarde
PEDIR_ORDENES = "Armame las órdenes de esas aplicaciones"
SOLO_LA_ORDEN = "Solo la orden"
ORDEN_QUE_CAMBIA = "¿Qué cambia en la orden? Decímelo completo, por ejemplo: «en la orden el glifosato era 3»."
ORDEN_HECHA = " La {orden} quedó hecha."
SIN_ORDENES = "No tenés ninguna orden pendiente."
NO_ENCONTRE_ORDEN = "No encontré la Orden {n:03d}."
QUE_PDF = "¿De qué orden? Decime el lote o el número, por ejemplo: «mandame el PDF de la orden 3»."
PDF_NO_SALIO = "No pude mandarte el PDF. Probá de nuevo en un rato o bajalo del panel."
# Aviso de compra (D6): un producto que pasó a negativo con una labor cargada por el bot.
QUEDO_NEGATIVO = "{producto} quedó en {stock}. ¿Cargamos la compra?"
QUEDARON_NEGATIVOS = "Quedaron en negativo:\n{lista}\n¿Cargamos la compra?"
COMPRA_DESPUES = "Dale. Cuando la tengas, mandámela."
_DESPUES = {"despues", "despues la cargo", "despues cargo la compra", "mas tarde", "luego", "ahora no", "no ahora no",
            "no despues", "mejor despues", "por ahora no"}
SI_CARGAR_COMPRA = "Sí, cargar la compra de {productos}"        # lo que dicen los botones del aviso, si se tocan más tarde
DESPUES_COMPRA = "Después cargo la compra"
COSTO_SIN_CONTRATAR = "Me dijiste lo que costó el servicio: ¿la labor fue contratada?"


def citar(texto: str | None, maximo: int = 50) -> str:
    """Lo que dijo la persona, en una línea y corto, para repetírselo: corta en una palabra y agrega «…»."""
    t = " ".join((texto or "").split()).strip(" .")
    if len(t) <= maximo:
        return t
    corto = t[:maximo]
    if t[maximo] != " " and " " in corto:              # no se corta una palabra por la mitad
        corto = corto.rsplit(" ", 1)[0]
    return corto.rstrip(" ,.;:") + "…"


# Cómo suena una duda al contestar. «No se» es duda solo si ahí termina la idea o sigue «cuál», «si», un número: «no se
# usó» es otra cosa. «Me parece bien» y «sin duda» no lo son.
_DUDA = re.compile(
    r"\bno (?:lo )?se\b(?=\s*(?:$|[.,;:!?…)-]|\d|(?:si|cual|cuanto|cuanta|que|bien|decirte|la verdad)\b))"
    r"|\bno (?:estoy|toy)(?: \w+)? segur[oa]\b|\bni idea\b|\bsupongo\b|\bdudo\b|\btengo (?:la )?dudas?\b|\bno me acuerdo\b"
    r"|\bcreo que\b|,\s*creo\b|\bme parece\b(?! (?:bien|perfecto|genial))|\bcapaz\b|\bquizas?\b|\btal vez\b"
    r"|(?<!no )\bpuede ser\b|\brevisar\w*|\breviso\b|\bchequ?e[ao]\w*|\ba confirmar\b")


def duda(texto: str | None) -> bool:
    """Si lo que contestó trae una duda."""
    return bool(_DUDA.search(sin_acentos(texto or "")))


def aviso_duda(dicho: str, opcion: str | None) -> str:
    """El aviso para la confirmación; con la opción que se tomó, si eligió una de una lista."""
    return AVISO_DUDA.format(dicho=citar(dicho), tomado=TOMADO_CON_DUDA.format(opcion=opcion) if opcion else "")


def no_entendi(texto: str | None, resumen: str) -> str:
    return NO_ENTENDI.format(dicho=citar(texto), resumen=resumen)


def saludar(nombre: str | None, texto: str) -> str:
    """El primer mensaje del día empieza con "Hola {nombre}", separado del resto por un renglón en blanco."""
    return f"{SALUDO.format(nombre=nombre)}\n\n{texto}" if nombre else texto


def _hasta(vence: datetime) -> str:
    hora = vence.astimezone(ZONA)
    return f"Si no me contestás antes de {'la' if hora.hour == 1 else 'las'} {hora:%H:%M},"


def recordar_carga(resumen: str, vence: datetime, falta: str | None = None, corrige: bool = False,
                   completa: bool = True) -> str:
    """Recordatorio de una carga sin confirmar (RB-22; texto aprobado el 25/12/2026). `falta`: lo que se le había pedido, si
    no era el Sí. `corrige`: cambia una ya hecha, que queda como estaba."""
    que = f"{'una corrección' if corrige else 'una carga'} sin {'confirmar' if completa else 'terminar'}"
    titulo = f"⏰ Te quedó {que}" + (". Así queda:" if corrige and completa else ":")
    pregunta = f"{falta}\n\n" if falta else "¿La corrijo? " if corrige else "¿La cargo? "
    return (f"{titulo}\n\n{resumen}.\n\n{pregunta}{_hasta(vence)} "
            f"{'queda como estaba' if corrige else 'no la guardo'}.")


def recordar_grupo(lineas: list[str], vence: datetime, falta: str | None = None) -> str:
    pregunta = f"{falta}\n\n" if falta else "¿Las cargo? "
    return (f"⏰ Te quedaron {len(lineas)} cargas sin confirmar:\n\n" + "\n".join(lineas)
            + f"\n\n{pregunta}{_hasta(vence)} no guardo ninguna.")


def recordar_anular(resumen: str, vence: datetime) -> str:
    return (f"⏰ Me pediste anular esta carga y falta tu Sí:\n\n{resumen}.\n\n¿La anulo? {_hasta(vence)} "
            "queda como está.")


def recordar_cual(pregunta: str, vence: datetime) -> str:
    return f"⏰ Me falta tu respuesta:\n\n{pregunta}\n\n{_hasta(vence)} no cambio nada."


def respuesta_a_la_compra(texto: str | None) -> str | None:
    """Lo que contestó al aviso de compra: 'si', 'despues' o None (otra cosa: se atiende como un mensaje nuevo)."""
    t = normalizar(texto or "")
    if t.startswith("si cargar la compra de "):
        return "si"
    accion = "no" if t in _DESPUES else interpretar_respuesta(texto)
    return {"si": "si", "no": "despues", "cancelar": "despues"}.get(accion)


def ayuda(establecimiento: str | None = None, panel_url: str | None = None) -> str:
    """Qué sabe hacer el bot (RB-26, RB-27): títulos en negrita (*así* en WhatsApp), un emoji por tipo y un renglón
    en blanco entre cada cosa. Cierra con el panel, si se sabe dónde está."""
    texto = ("*CARGAR DATOS* ✍️\n\n"
             "Mandame un audio o un texto con lo que pasó y lo cargo. Antes de guardar te muestro lo que entendí "
             "para que lo confirmes.\n\n"
             "🌧️ *Lluvias*\n«llovieron 20 mm ayer»\n\n"
             "🚜 *Labores* (siembra, resiembra, pulverización, fertilización, carpidor, disco, rastra, rolo, carpida u otra)\n"
             "«ayer fumigamos el lote 3 con 2 litros de glifosato por hectárea»\n\n"
             "🛒 *Compras de productos*\n«compré 200 litros de glifosato a 4,5 dólares», o mandame la foto o el PDF de "
             "la factura\n\n"
             "⛽ *Gasoil*\n«compré 5000 litros de gasoil», «hoy trajeron 2000 litros de gasoil»\n\n"
             "🌻 *Cosecha*\n«hoy cosechamos 100 toneladas en el lote 3». Te pregunto a dónde fueron: silobolsa, acopio o vendidas\n\n"
             "🌾 *Silobolsas y granos*\n«armamos una silobolsa en el lote 5 con 120 toneladas de girasol», «mandamos 30 toneladas de la "
             "Casa-01 a la Unión Agrícola», «vendí 60 toneladas de la Casa-01 a 340», «se vació la Casa-01»\n\n"
             "🧰 *Lo que se usó del stock* (silobolsas, repuestos y otros)\n«se usó 1 silobolsa», «cambié 2 filtros»\n\n"
             "📝 *Orden para el plaguero*\n«armame la orden para Las 80 con el mosquito: glifosato 2,5 y aceite 1, 2 tachadas de 40». Te digo "
             "qué va en cada tachada. Cuando termine, escribime «hecho» y cargo la labor.\n\n"
             "↩️ *Deshacer lo último*\nEscribime «deshacer» y anulo lo último que cargaste.\n\n"
             "*CONSULTAR INFORMACIÓN* 🔎\n\n"
             "🌧️ *Lluvias*\n«¿cuánto llovió este mes?»\n\n"
             "📦 *El stock y los repuestos*\n«¿cuánto glifosato me queda?», «¿qué repuestos hay para el John Deere?», "
             "«pasame los productos que tengo»\n\n"
             "⛽ *Gasoil*\n«¿cuánto gasoil tengo a favor?», «¿cuánto gasoil se compró este año?»\n\n"
             "🌾 *Silobolsas y granos*\n«¿qué silobolsas tengo?», «¿cuánto girasol tengo guardado?», «¿cuánto rindió el lote 3?»\n\n"
             "📋 *Qué se hizo en un lote o un campo*\n«¿qué se hizo en el lote 5 este mes?», «¿cuándo arrancó la "
             "siembra en el lote 3?», «¿cuándo se fumigó en La Loma?»\n\n"
             "🗺️ *Tus lotes*\n«pasame los lotes con soja», «¿qué lotes están en preparación?»\n\n"
             "💰 *Gastos*\n«¿cuánto se va gastando en el lote 3?», «¿cuánto llevo gastado en la soja 26/27?», "
             "«costos de este mes», «comparame con el año pasado»\n\n"
             "🛒 *Compras*\n«pasame las compras de la última semana», «¿a cuánto pagué el cletodim la última vez?»\n\n"
             "📈 *Cuánto te deja un lote*\n«¿cuánto me deja el lote 3?», «¿y si rinde 2.500 kilos?», «¿con cuánto empato?»\n\n"
             "🌦️ *Pronóstico y cuándo conviene pulverizar*\n«¿va a llover mañana?», «¿cuándo puedo fumigar Las 80?». Antes mandame la ubicación de la zona por acá.\n\n"
             "👤 *Quién cargó algo*\n«¿quién cargó la pulverización de hoy del lote frente?»")
    if panel_url:
        de = f" de {establecimiento}" if establecimiento else ""
        texto += f"\n\nPara revisar en detalle tenés el panel{de} en {panel_url}"
    return texto

AYUDA = ayuda()      # sin establecimiento ni panel: lo que tienen que decir los tests y las consultas

BIENVENIDA = ("¿En qué te ayudo? Mandame un audio o un texto con lo que quieras cargar, o preguntame lo que necesites. "
              "Escribí «ayuda» para ver todo lo que sé hacer.")
_SALUDOS = {"hola", "holis", "holaa", "holaaa", "ola", "buenas", "buen", "buenos", "dia", "dias", "tarde", "tardes",
            "noche", "noches", "hello", "hey", "ey", "que", "tal", "como", "andas", "estas", "va", "todo", "bien",
            "amigo", "amiga", "bot", "mi", "campo", "micampo", "gente", "buenisimas"}


def es_saludo(texto: str | None) -> bool:
    """Un mensaje que es solo un saludo («hola», «buenas tardes», «hola amigo»): se contesta sin llamar al modelo."""
    palabras = normalizar(texto or "").split()
    return bool(palabras) and len(palabras) <= 8 and set(palabras) <= _SALUDOS and bool(
        set(palabras) & {"hola", "holis", "holaa", "holaaa", "ola", "buenas", "buen", "buenos", "hello", "hey", "ey"})

NOMBRES_TIPO = {"compra": "compras", "labor": "labores", "otra_carga": "eso", "lluvia": "lluvias",
                "combustible": "gasoil", "silobolsa": "silobolsas", "uso": "usos",
                "cosecha": "cosechas", "envio": "envíos", "venta": "ventas",
                "alquiler_grano": "alquileres pagados con grano", "ajuste_grano": "consumos o pérdidas de grano",
                "silobolsa_vacia": "silobolsas vacías"}


def sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", sin_acentos(texto))).strip()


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
_SOLO_SI = _AFIRMA | {"de", "una", "esta", "todo", "asi", "es", "eso", "carga", "cargar", "confirmar", "confirma",
                      "todas", "todos", "las", "los", "estan",       # «Sí, cargar todas» (botón de varias cargas)
                      "gracias", "muchas"}                           # «sí, gracias»
# Lo mismo para cancelar («no no, dejalo», «eh, no, cancelala»).
_CANCELA = {"cancelar", "cancela", "cancelala", "cancelalo", "dejalo", "dejala", "deja", "anula", "anulala",
            "olvidalo", "olvidala", "olvidate", "cargues"}
_SOLO_CANCELAR = _CANCELA | {"no", "la", "lo", "nada", "gracias", "mejor", "todas", "todo", "ninguna", "las",
                              "el", "los", "modificacion", "modificaciones", "correccion", "correcciones", "cambio",
                              "cambios"}      # «cancelar modificación» (logs del 27/12/2026)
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


# Cortesías y ayuda, con reglas fijas y sin llamar al modelo (logs del 23 al 25/12/2026; RB-15, RB-27) -----------------

DE_NADA = "¡De nada!"
PULGAR = "👍"
_AGRADECE = {"gracias", "agradezco", "agradecido", "agradecida"}
_CON_GRACIAS = _AGRADECE | _SALUDOS | _AFIRMA | _RELLENO | {
    "muchas", "muchisimas", "mil", "te", "les", "se", "lo", "muy", "amable", "por", "barbaro", "impecable", "excelente"}
_DESPEDIDA = re.compile(r"(?:(?:bueno|listo|ok|dale) )*(?:chau(?: chau)?|adios|nos vemos|hasta (?:manana|luego|pronto))")
_EMOJIS_BIEN = set("👍👌🙏🙌💪👏🤝🫡✅❤😊🙂😀😃😄😁😉")
_VARIANTES = re.compile("[\ufe0f\u200d\U0001f3fb-\U0001f3ff\\s]")          # tonos de piel y selectores del emoji
_AYUDA = re.compile(
    r"(?:(?:hola|buenas|buen|buenos|dia|dias|tardes|noches|che|bot|y) )*"
    r"(?:ayuda(?:me)?|(?:necesito|quiero)(?: una)? ayuda|me ayudas|que haces|para que servis|para que sirve(?:s| esto)?"
    r"|(?:que|q)(?: mas| cosas| otras cosas)? (?:podes|puedes|sabes|puedo|se puede) (?:hacer|cargar|preguntar|preguntarte"
    r"|pedirte|consultar|mandarte)(?: (?:vos|aca|por aca|con vos|con esto))?"
    r"|como (?:funcionas?|te uso|se usa)(?: (?:esto|el bot))?)")


def cortesia(texto: str | None) -> str | None:
    """Lo que se contesta a un mensaje que es solo un agradecimiento, un pulgar o una despedida. None si dice algo más:
    «gracias, y ayer llovieron 20» lo lee el modelo."""
    t = normalizar(texto or "")
    if not t:
        emojis = _VARIANTES.sub("", texto or "")
        return PULGAR if emojis and set(emojis) <= _EMOJIS_BIEN else None
    palabras = set(t.split())
    if palabras & _AGRADECE and palabras <= _CON_GRACIAS:
        return DE_NADA
    return PULGAR if _DESPEDIDA.fullmatch(t) else None


def es_ayuda(texto: str | None) -> bool:
    """«¿Qué podés hacer?», «ayuda». Con algo más («ayuda con la compra») lo lee el modelo."""
    return bool(_AYUDA.fullmatch(normalizar(texto or "")))
