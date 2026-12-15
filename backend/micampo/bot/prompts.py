"""Prompts y esquemas fijos del clasificador y de los extractores.

Cambiar un prompt o un esquema obliga a subir VERSION_PROMPT: cada mensaje guarda la versión con la que se
procesó, para comparar antes y después (Parte 2, observabilidad).
"""
from micampo.bot import consulta_gasto, consulta_listas, consulta_lote
from micampo.bot.modelo import TIPOS_CARGA

VERSION_PROMPT = "2026-12-15.1"

CONTEXTO = """

A veces, antes del mensaje, te llega un contexto que arma el sistema: la fecha de hoy, la campaña actual, los
campos con sus lotes (y qué tienen sembrado o si están en preparación), los cultivos y la charla reciente con esta
persona. No es parte del mensaje: usalo solo para entenderlo.
- Si el mensaje sigue la charla ("¿y en el lote 5?", "el del molino", "¿y el año pasado?"), completá lo que falta
  con lo que se habló antes, sin inventar nada que no se haya dicho.
- Si nombra un lote o un campo a medias o con otras palabras ("el lote del molino de la casa"), usá el nombre como
  figura en el contexto ("molino", campo "Casa"). Si no podés saber cuál es, dejalo como lo dijo.
- Nunca saques del contexto números ni datos que la persona no dijo (precios, mm, litros, dosis)."""

CLASIFICADOR = """\
Sos el clasificador de mensajes de Mi Campo, un sistema de gestión agropecuaria de Argentina. Te llega un mensaje
de WhatsApp de un productor o de su encargado (escrito o transcripto de un audio), en español rioplatense.

Devolvé:
- intencion:
  - "carga": la persona informa algo que pasó, para registrarlo (una lluvia, una compra de productos, una labor en
    un lote, una compra de gasoil, una cosecha, un envío de grano, una venta de grano).
  - "consulta": la persona pregunta por sus datos (lluvias, stock, labores, compras, costos, gastos, ventas, la
    lista de sus lotes o productos, quién cargó algo). También lo que sigue a una consulta reciente de la charla
    ("¿y en el lote 5?", "el lote molino del campo Casa").
  - "ayuda": la persona pregunta qué puede hacer con el bot o cómo usarlo ("¿qué puedo cargar?", "¿qué labores
    entendés?", "¿qué labores puedo cargar?", "ayuda", "¿cómo te mando una compra?").
  - "otro": cualquier otra cosa (saludos, el pronóstico, charla, preguntas generales).
- cargas: solo si es "carga", una entrada por cada carga distinta del mensaje, en el orden en que se dijeron.
  Cada una con su tipo y el fragmento del mensaje que le corresponde, copiado tal cual, sin resumir ni corregir.
  Si no es "carga", la lista va vacía.

Tipos de carga:
- lluvia: cuánto llovió (mm).
- compra: compra de productos o insumos (herbicidas, semillas, fertilizantes, repuestos).
- labor: trabajo en un lote (siembra, pulverización, fertilización, carpida, disco, rastra, rolo, otra). Aplicación,
  fumigación y pulverización son la misma labor ("aplicamos", "fumigamos", "pulverizamos").
- combustible: compra o descarga de gasoil ("trajeron 5000 litros de gasoil"). No es una compra de productos.
- cosecha: kilos cosechados de un lote.
- envio: grano mandado del bolsón a un acopio.
- venta: venta de grano.
- otra_carga: algo para registrar que no es ninguno de los anteriores.

No inventes datos ni completes lo que no se dijo.""" + CONTEXTO

ESQUEMA_CLASIFICACION = {
    "type": "object",
    "properties": {
        "intencion": {"type": "string", "enum": ["carga", "consulta", "ayuda", "otro"]},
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
- gasoil: cuándo o cuánto gasoil se cargó ("¿cuándo se cargó gasoil?", "¿cuánto gasoil se cargó este año?"). Usa
  el período; si no lo dice, null. El gasoil no tiene stock: "¿cuánto gasoil queda?" es stock con producto "gasoil".
- stock: cuánto hay o queda de un producto ("¿cuánto glifosato me queda?", "¿qué stock hay de Roundup?"). Poné en producto el nombre o la marca tal como lo dijo, sin "stock" ni "cuánto".
- repuestos: qué repuestos hay, o cuántos, de una máquina, un modelo o un tipo ("¿qué repuestos hay para el John
  Deere?", "¿cuántos filtros de aceite tengo?"). Poné en producto la máquina, el modelo o el tipo; null si no
  nombra ninguno ("¿qué repuestos tengo?").
- historial: qué se hizo en un lote o un campo. Poné en lote el lote como lo dice ("lote 3", "el bajo", "Sánchez")
  y en campo el campo si lo nombra ("de La Loma"); si nombra un solo lugar y no sabés si es lote o campo, ponelo en
  lote. Si dice "este lote" o "ese lote" sin que el contexto aclare cuál, poné "este" en lote. Ninguno de los dos si
  no nombra ningún lugar o habla de todo ("en el campo", "en el establecimiento"). En pregunta:
  - cuando_arranco: cuándo empezó una labor ("¿cuándo arrancó la siembra en el lote 3?").
  - ultimas: cuándo se hizo una labor por última vez ("¿cuándo se fumigó en La Loma?", "¿qué se aplicó en el lote
    5?").
  - que_se_hizo: todo lo que se hizo en un período ("¿qué se hizo en el lote 5 este mes?").
  En tipo_labor, la labor si la nombra: siembra, pulverizacion (aplicación, fumigación o pulverización, con
  mosquito, dron o avión: "aplicamos", "fumigamos", "pulverizamos", "¿cuándo se fumigó?"), fertilizacion, carpidor, disco, rastra_cadena, rolo_picador, carpida (a mano), otra. null si no nombra
  ninguna. El período, como en lluvia, solo si lo dice; si no, null.
- gasto: cuánto se gastó o se lleva gastado ("¿cuánto se va gastando en el lote 3?", "¿cuánto llevo gastado en la
  campaña de soja 26/27?", "¿cuánto se gastó en el lote 3 el año pasado?", "¿cuánto me costó el maíz?"). Poné lote y
  campo como en historial (ninguno si no nombra ninguno). En cultivo, el grano si lo dice ("soja", "maíz"); si no,
  null. En campana: actual ("este año", "esta campaña"), anterior ("el año pasado", "la campaña pasada") o anio
  ("la 26/27", "la campaña 2025/26", "en 2025": poné en anio el año en que empieza, con cuatro cifras: 2026 para la
  26/27); null si no la dice. Sin lote, campo ni cultivo es el gasto de todo el establecimiento ("costos totales del
  establecimiento esta campaña"). Si pregunta por un período y no por una campaña ("este mes", "en noviembre", "esta
  semana"), poné el período como en lluvia y campana en null. Si quiere comparar con otra campaña ("comparame con
  el año pasado", "¿gasté más que en la 25/26?"), poné comparar: anterior (la campaña anterior) o anio (una campaña
  nombrada, con su año de inicio en anio_comparar); si no compara, null.
- lotes: la lista de sus lotes, con o sin filtro ("pasame los lotes con soja", "¿qué lotes están en preparación?",
  "¿qué lotes no tienen nada?", "los lotes de La Loma"). En estado_ciclo: en_preparacion, abierto (con un cultivo
  en curso) o sin_ciclo; null si no filtra por eso. En cultivo, el grano si lo nombra; en campo, el campo.
- productos: la lista de sus productos o insumos, con su stock ("mandame los productos que tenés", "¿qué
  herbicidas tengo?"). En producto, la categoría o el nombre por el que filtra ("herbicidas", "glifosato"); null si
  pide todos.
- quien_cargo: quién cargó algo ("¿quién cargó la pulverización de hoy del lote frente?", "¿quién anotó la lluvia
  de ayer?"). En tipo_carga: labor, lluvia, compra, gasoil o desmonte; null si no se sabe. En
  tipo_labor, la labor como en historial; lote y campo como en historial; en producto, el producto si lo nombra;
  el período si lo dice ("de hoy", "de ayer").
- no_disponible: cualquier otra consulta (compras, ventas, márgenes, el pronóstico).

Períodos (para lluvia, gasoil, historial, gasto y quien_cargo):
- hoy, ayer, esta_semana, semana_pasada, este_mes, mes_pasado, este_anio.
- ultimos_dias: "los últimos N días"; poné N en dias.
- mes: un mes nombrado ("en octubre"); poné el número de mes en mes y el año en anio solo si lo dice.
- anio: un año nombrado ("en 2025"); poné el año en anio.
Si es lluvia y no dice el período, usá este_mes. Los campos que no correspondan van en null o se omiten (producto
se usa en stock, repuestos, productos y quien_cargo; lote y campo, en historial, gasto, lotes y quien_cargo;
pregunta, solo en historial; tipo_labor, en historial y quien_cargo; cultivo, en gasto y lotes; campana, comparar
y anio_comparar, solo en gasto; estado_ciclo, solo en lotes; tipo_carga, solo en quien_cargo; anio, en el período
o en la campaña).""" + CONTEXTO

ESQUEMA_CONSULTA = {
    "type": "object",
    "properties": {
        "consulta": {"type": "string", "enum": ["lluvia", "stock", "repuestos", "gasoil", "historial", "gasto",
                                                   "lotes", "productos", "quien_cargo", "no_disponible"]},
        "producto": {"type": ["string", "null"]},
        "lote": {"type": ["string", "null"]},
        "campo": {"type": ["string", "null"]},
        "pregunta": {"anyOf": [{"type": "string", "enum": list(consulta_lote.PREGUNTAS)}, {"type": "null"}]},
        "tipo_labor": {"anyOf": [{"type": "string", "enum": list(consulta_lote.TIPOS)}, {"type": "null"}]},
        "periodo": {"anyOf": [
            {"type": "string", "enum": ["hoy", "ayer", "esta_semana", "semana_pasada", "ultimos_dias", "este_mes",
                                        "mes_pasado", "mes", "este_anio", "anio"]},
            {"type": "null"},
        ]},
        "mes": {"type": ["integer", "null"]},
        "anio": {"type": ["integer", "null"]},
        "dias": {"type": ["integer", "null"]},
        "cultivo": {"type": ["string", "null"]},
        "campana": {"anyOf": [{"type": "string", "enum": list(consulta_gasto.CAMPANAS)}, {"type": "null"}]},
        # Opcionales sin unión (la API limita las uniones): si el modelo no los usa, los omite y valen None.
        "comparar": {"type": "string", "enum": list(consulta_gasto.COMPARAR)},
        "anio_comparar": {"type": "integer"},
        "estado_ciclo": {"type": "string", "enum": list(consulta_listas.ESTADOS)},
        "tipo_carga": {"type": "string", "enum": list(consulta_listas.TIPOS_CARGA)},
    },
    "required": ["consulta", "producto", "lote", "campo", "pregunta", "tipo_labor", "periodo", "mes", "anio",
                 "dias", "cultivo", "campana"],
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

_FECHA = """
- fecha_dicha: las palabras con que la persona dice el día, copiadas tal cual ("ayer", "el martes", "el 3",
  "el 2/12"). null si no dice el día. No calcules ni conviertas fechas."""

_NUMEROS = """
Los números van como número: "cinco mil" es 5000, "dos mil cincuenta" es 2050, "5.000" es 5000 y "12,5" es 12.5.
Lo que no se dice va en null: no inventes datos ni completes con valores típicos."""

_MONEDA = {"anyOf": [{"type": "string", "enum": ["ARS", "USD"]}, {"type": "null"}]}
_NUMERO = {"type": ["number", "null"]}
_TEXTO = {"type": ["string", "null"]}


def _objeto(propiedades: dict, opcionales: tuple[str, ...] = ()) -> dict:
    """Objeto cerrado. Los datos 'opcionales' el modelo los omite cuando no se dicen (no van en null): la API de
    Anthropic acepta hasta 16 parámetros con unión (tipo o null) por pedido, y el esquema de labores los pasaba.
    ModeloClaude.extraer devuelve esos datos omitidos como None, igual que los que sí van en null."""
    return {"type": "object", "properties": propiedades,
            "required": [k for k in propiedades if k not in opcionales], "additionalProperties": False}


_INSUMO = _objeto({
    "producto": {"type": "string"},
    "dosis_ha": {"type": "number"},
    "cantidad": {"type": "number"},
    "unidad": {"type": "string", "enum": ["l", "cc", "kg", "g", "bolsa", "semilla"]},
    "categoria": {"type": "string", "enum": ["herbicida", "insecticida", "fungicida", "coadyuvante",
                                             "fertilizante", "semilla", "otro"]},
    "kg_por_bolsa": {"type": "number"},
}, opcionales=("dosis_ha", "cantidad", "unidad", "categoria", "kg_por_bolsa"))

EXTRACTORES["labor"] = (
    """\
Extraé los datos de una labor hecha en un lote (un trabajo de campo), de un mensaje de WhatsApp en español
rioplatense.

- lote: el lote como lo nombra la persona, sin el campo ("lote 4", "el bajo", "la 7"). Los números, en cifras.
  null si no lo dice.
- campo: el campo o establecimiento del lote, si lo nombra ("de La Loma"). null si no.
- tipo: siembra, pulverizacion, fertilizacion, carpidor (implemento), disco, rastra_cadena, rolo_picador,
  carpida (carpida manual, a mano, con temporales o con la gente) u otra (cualquier otro trabajo). null si no se
  entiende cuál. Aplicación, fumigación y pulverización son lo mismo: pulverizacion ("fumigué", "pulvericé",
  "aplicamos", "fumigamos", "pulverizamos", "hicimos una aplicación", "la fumigación"). "Pasé el carpidor" es
  carpidor; "carpimos a mano" es carpida.
- equipo: solo en pulverizacion, y solo si se dice: mosquito, dron o avion. null si no se dice.
- ha: las hectáreas trabajadas. null si no se dicen.
- todo_el_lote: true si dice que se trabajó todo el lote ("todo el lote", "el lote entero") sin decir las ha;
  false si no.
- cultivo: en una siembra, lo que se sembró ("soja", "maíz"). null si no se dice.
- contratado: true si dice que el servicio fue contratado ("vino el contratista", "contraté", "lo hizo Pérez");
  false si dice que lo hicieron con equipo propio; null si no dice nada de eso.
- personal_propio: en una carpida u otra, true si la hizo la gente propia (empleados, "los muchachos"); null si no.
- descripcion: en "otra", qué se hizo, en pocas palabras. null en las demás.
- costo: lo que costó el servicio, si se dice: importe, por ("ha" si es por hectárea, "total" si es el total) y
  moneda (ARS si dice pesos, USD si dice dólares, null si no dice). null si no se dice ningún costo.
- temporales: en una carpida u otra con temporales: personas, dias y pago_dia (lo que se paga por día a cada
  persona) y su moneda. null si no hay temporales.
- insumos: cada producto usado, con producto (el nombre como lo dice, con la concentración si la dice:
  "glifosato 66"), y la dosis por hectárea (dosis_ha) o la cantidad total usada (cantidad), una de las dos, y la
  unidad (l, cc, kg, g, bolsa o semilla para semillas por ha). Además, la categoría del producto si se dice o si el
  nombre la deja clara ("glifosato" es herbicida, "urea" es fertilizante, la semilla de una siembra es semilla), o
  null; y en semillas, los kg por bolsa si se dicen. Lista vacía si no se nombra ningún producto.
- insumos_quitar: solo en una corrección, los productos que la persona dice que no se usaron. Lista vacía si no.

Dentro de insumos, costo y temporales, un dato que no se dice no se escribe (se omite); no va en null.""" +
    _FECHA + _NUMEROS + _CORRECCION + """
En una corrección, en insumos va solo el producto que cambia, con lo que cambia.""",
    _objeto({
        "lote": _TEXTO, "campo": _TEXTO,
        "tipo": {"anyOf": [{"type": "string", "enum": ["siembra", "pulverizacion", "fertilizacion", "carpidor",
                                                        "disco", "rastra_cadena", "rolo_picador", "carpida",
                                                        "otra"]}, {"type": "null"}]},
        "equipo": {"anyOf": [{"type": "string", "enum": ["mosquito", "dron", "avion"]}, {"type": "null"}]},
        "fecha_dicha": _TEXTO, "ha": _NUMERO, "todo_el_lote": {"type": "boolean"}, "cultivo": _TEXTO,
        "contratado": {"type": ["boolean", "null"]}, "personal_propio": {"type": ["boolean", "null"]},
        "descripcion": _TEXTO,
        "costo": {"anyOf": [_objeto({"importe": {"type": "number"},
                                     "por": {"type": "string", "enum": ["ha", "total"]},
                                     "moneda": {"type": "string", "enum": ["ARS", "USD"]}},
                                    opcionales=("moneda",)), {"type": "null"}]},
        "temporales": {"anyOf": [_objeto({"personas": {"type": "integer"}, "dias": {"type": "number"},
                                          "pago_dia": {"type": "number"},
                                          "moneda": {"type": "string", "enum": ["ARS", "USD"]}},
                                         opcionales=("personas", "dias", "pago_dia", "moneda")),
                                 {"type": "null"}]},
        "insumos": {"type": "array", "items": _INSUMO},
        "insumos_quitar": {"type": "array", "items": {"type": "string"}},
    }),
)

EXTRACTORES["combustible"] = (
    """\
Extraé los datos de una compra de gasoil de un mensaje de WhatsApp en español rioplatense ("hoy trajeron 5000
litros de gasoil a 2050 pesos el litro").

- litros: los litros de gasoil. null si no se dicen.
- precio_litro: el precio por litro, si se dice. null si no.
- total: el importe total (de la factura), solo si se dice el total y no el precio por litro. null si no.
- moneda: ARS si dice pesos, USD si dice dólares, null si no dice.""" + _FECHA + _NUMEROS + _CORRECCION,
    _objeto({"litros": _NUMERO, "precio_litro": _NUMERO, "total": _NUMERO, "moneda": _MONEDA,
             "fecha_dicha": _TEXTO}),
)

_ITEM_COMPRA = _objeto({
    "producto": {"type": "string"},
    "cantidad": {"type": "number"},
    "unidad": {"type": "string", "enum": ["l", "cc", "kg", "g", "t", "bolsa"]},
    "precio": {"type": "number"},
    "precio_por": {"type": "string", "enum": ["unidad", "total"]},
    "categoria": {"type": "string", "enum": ["herbicida", "insecticida", "fungicida", "coadyuvante",
                                             "fertilizante", "semilla", "otro"]},
    "cultivo": {"type": "string"},
    "kg_por_bolsa": {"type": "number"},
}, opcionales=("cantidad", "unidad", "precio", "precio_por", "categoria", "cultivo", "kg_por_bolsa"))

EXTRACTORES["compra"] = (
    """\
Extraé los datos de una compra de productos o insumos (herbicidas, insecticidas, fungicidas, coadyuvantes,
fertilizantes, semillas) de un mensaje de WhatsApp en español rioplatense ("compré 200 litros de glifosato a 4,5
dólares el litro"). El gasoil no es una compra de productos.

- items: cada producto comprado, con producto (el nombre como lo dice, con la concentración si la dice:
  "glifosato 66"), la cantidad y su unidad (l, cc, kg, g, t para toneladas, o bolsa), y el precio si se dice:
  precio y precio_por ("unidad" si es por litro, kilo o bolsa; "total" si es lo que costó todo ese producto).
  Además, la categoría del producto si se dice o si el nombre la deja clara ("glifosato" es herbicida, "urea" es
  fertilizante), o se omite; en semillas, el cultivo ("soja", "maíz") y los kg por bolsa si se dicen. Lista vacía
  si no se nombra ningún producto.
- moneda: ARS si dice pesos, USD si dice dólares, null si no dice. Una sola para toda la compra.
- proveedor: a quién o dónde se compró, si lo dice ("en la cooperativa", "a Agro Sur"). null si no.
- items_quitar: solo en una corrección, los productos que la persona dice que no compró. Lista vacía si no.

Dentro de items, un dato que no se dice no se escribe (se omite); no va en null.""" + _FECHA + _NUMEROS + _CORRECCION + """
En una corrección, en items va solo el producto que cambia, con lo que cambia.""",
    _objeto({
        "items": {"type": "array", "items": _ITEM_COMPRA},
        "moneda": _MONEDA, "proveedor": _TEXTO, "fecha_dicha": _TEXTO,
        "items_quitar": {"type": "array", "items": {"type": "string"}},
    }),
)


INTERPRETACION = """

Además te llega la pregunta que le hizo el bot a la persona: el mensaje es la respuesta a esa pregunta. Puede venir
de un audio transcripto, con palabras cambiadas o en otro orden; interpretalo por el sentido y por lo que se
preguntó. Devolvé también:
- accion: "responde" si contesta la pregunta o corrige algún dato; "confirmar" si la pregunta es si se carga y la
  persona dice que sí, que está bien, sin cambiar nada ("sí, sí", "dale, mandala nomás", aunque nombre a alguien o
  tenga muletillas); "cancelar" si no quiere hacer la carga ("dejá", "no la cargues", "olvidate"); "ayuda" si
  pregunta qué tiene que contestar, cómo, o de dónde sale un dato de la carga ("¿de dónde sacás ese costo?");
  "otra_cosa" si el mensaje no responde a la pregunta sino que es otra carga distinta (otra labor, otra lluvia,
  una compra) o una consulta ("¿cuánto llovió?"); "no_se_entiende" si no tiene que ver con nada de eso.
- opcion: si la pregunta trae una lista numerada y la persona elige una de esas opciones (por el número, en
  palabras, por el nombre completo o en parte, o describiéndola: "el del molino", "el de 66", "el primero"), el
  número de esa opción. Se omite si no elige ninguna o no está claro cuál.
Si además dice otros datos (un precio, una dosis, una fecha), van en sus campos como siempre."""


def con_interpretacion(esquema: dict) -> dict:
    """El esquema de una corrección con la pregunta del bot: suma "accion" (obligatoria) y "opcion" (se omite si no
    elige ninguna). No suma uniones: entra en los límites de la API igual que el original."""
    return {**esquema,
            "properties": {**esquema["properties"],
                           "accion": {"type": "string",
                                      "enum": ["responde", "confirmar", "cancelar", "ayuda", "otra_cosa",
                                               "no_se_entiende"]},
                           "opcion": {"type": "integer"}},
            "required": [*esquema["required"], "accion"]}
