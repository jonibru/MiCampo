"""Prompts y esquemas fijos del clasificador y de los extractores.

Cambiar un prompt o un esquema obliga a subir VERSION_PROMPT: cada mensaje guarda la versión con la que se
procesó, para comparar antes y después (Parte 2, observabilidad).
"""
from micampo.bot import consulta_comparacion, consulta_gasto, consulta_listas, consulta_lote, consulta_margen
from micampo.bot.modelo import TIPOS_CARGA
from micampo.operaciones import analisis

VERSION_PROMPT = "2026-12-31.2"

CONTEXTO = """

A veces, antes del mensaje, te llega un contexto que arma el sistema: la fecha de hoy, la campaña actual, los
campos con sus lotes (y qué tienen sembrado o si están en preparación), los cultivos y la charla reciente con esta
persona. No es parte del mensaje: usalo solo para entenderlo.
- Si el mensaje sigue la charla ("¿y en el lote 5?", "el del molino", "¿y el año pasado?"), completá lo que falta
  con lo que se habló antes, sin inventar nada que no se haya dicho.
- Si nombra un lote o un campo a medias o con otras palabras ("el lote del molino de la casa"), usá el nombre como
  figura en el contexto ("molino", campo "Casa"). Si no podés saber cuál es, dejalo como lo dijo.
- Nunca saques del contexto números ni datos que la persona no dijo (precios, mm, litros, dosis). Tampoco la
  fecha: fecha_dicha sale solo de este mensaje, nunca de la charla ni de lo que respondió el bot."""

CLASIFICADOR = """\
Sos el clasificador de mensajes de Mi Campo, un sistema de gestión agropecuaria de Argentina. Te llega un mensaje
de WhatsApp de un productor o de su encargado (escrito o transcripto de un audio), en español rioplatense.

Devolvé:
- intencion:
  - "carga": la persona informa algo que pasó, para registrarlo (una lluvia, una compra de productos, una labor en
    un lote, gasoil que compró o que le trajeron, una silobolsa, algo que se usó del stock, una cosecha, grano que se mandó a un
    acopio, que se vendió o que se le entregó al dueño del campo, una silobolsa que quedó vacía), cuenta
    que va a fumigar un lote ("vamos a fumigar Las 80 con 2 litros de glifosato"), o avisa que
    quiere cargar algo, aunque todavía no dé los datos ("quiero cargar una siembra"). También si pide que le armes la orden de
    trabajo para el que aplica, o avisa que una orden ya se hizo.
  - "consulta": la persona pregunta por sus datos (lluvias, también por zona: "¿cuánto viene lloviendo en cada zona?",
    "¿en qué zona llovió más?", stock, labores, compras, costos, gastos, ventas, lo cosechado, el
    alquiler que entregó, las silobolsas y el grano guardado, la
    lista de sus lotes o productos, quién cargó algo) o cuánto le deja un lote o un cultivo, también con un rinde que supone
    ("¿cuánto gano si rinde 25?", "¿cuánto tengo que sacar para no perder?"), o pide comparar lotes, variedades o insumos ("ordename los
    lotes por rinde", "compará el lote 1 con el 2") o un resumen, o a
    cuánto está un grano ("¿a cuánto está la soja?"), o cuándo conviene o se puede fumigar según el tiempo ("¿cuándo puedo fumigar
    Las 80?", "¿se puede pulverizar mañana?", "¿cómo viene el viento para aplicar?"), o el pronóstico del
    tiempo: si va a llover, cuánto, el viento o la temperatura de hoy o de los próximos días ("¿va a llover mañana?", "¿cómo viene el
    tiempo para el campo?"). Los audios vienen sin signos: "va a llover mañana" y "quiero fumigar, va a llover mañana" también son
    consulta, porque no pasó ni da productos ni dosis. También lo que sigue a una consulta reciente de la charla
    ("¿y en el lote 5?", "el lote molino del campo Casa").
  - "modificar": la persona quiere cambiar o borrar algo que YA se cargó (la charla muestra "Listo, cargué…"): "me
    equivoqué, la fumigación fue con dron", "la lluvia de ayer eran 30 mm, no 20", "cargaste dos veces la
    fumigación, borrá una", "anulá la compra de glifosato". También si corrige una labor que da por cargada, aunque sea de
    hace tiempo: "el rolo picador del 5 de diciembre en Aranda fue con servicio, a 22 dólares", "cambiá la dosis de la
    fumigada del sábado en el lote 3, fueron 3 litros", "editá la siembra de Las 80". Y si cambia algo de una orden que el bot
    recién armó: "mejor hacela en 2 tachadas de 55". Contar algo que pasó, sin referirse a una carga ya hecha,
    es "carga".
  - "ayuda": la persona pregunta qué puede hacer con el bot o cómo usarlo ("¿qué puedo cargar?", "¿qué labores
    entendés?", "¿qué labores puedo cargar?", "ayuda", "¿cómo te mando una compra?").
  - "otro": cualquier otra cosa (saludos, el dólar, charla, preguntas generales).
- cargas: solo si es "carga", una entrada por cada carga distinta del mensaje, en el orden en que se dijeron. Lo
  que agrega datos a la misma carga (las hectáreas, la dosis, el precio) va en el mismo fragmento, no en otra
  carga. Si el día se dice una sola vez y vale para varias cargas, repetilo en el fragmento de cada una: "ayer cosechamos 80
  toneladas en el lote 3 y a la noche llovieron 22" son "ayer cosechamos 80 toneladas en el lote 3" y "ayer a la noche llovieron
  22". Dos lluvias de distinto día son dos cargas. Lo que llovió el mismo día en
  varios lugares ("en la casa llovió 15, en Rivas 20 y en la estancia 40") es una sola, con todos los lugares en el fragmento.
  Cada una con su tipo y el fragmento del mensaje que le corresponde, copiado tal cual, sin resumir ni corregir.
  Lo que confirma o da una instrucción sobre una carga de la que ya se habló no es una carga: en "sí, cargalo y
  agregá la cosecha de girasol" hay una sola, la cosecha.
  Si no es "carga", la lista va vacía.

Tipos de carga:
- lluvia: cuánto llovió (mm).
- compra: compra de productos o insumos (herbicidas, semillas, fertilizantes, silobolsas, repuestos) o de otra cosa
  para el campo ("compré 200 kilos de arena", "compré un paragolpes para la Hilux").
- labor: trabajo en un lote (siembra, resiembra, pulverización, fertilización, carpida, disco, rastra, rolo, otra). Aplicación,
  fumigación y pulverización son la misma labor ("aplicamos", "fumigamos", "pulverizamos"). La misma labor en varios lotes o en todo un campo ("sembré soja en el lote 4 y el 5", "sembramos todo el
  campo de Aranda") es una sola carga, con todos los lotes en el fragmento. Si dice algo distinto de cada lote (las
  hectáreas, la dosis, los productos), es una carga por lote, y en el fragmento de cada una repetí lo que vale para todas (qué se hizo, el día, el producto y su unidad):
  "ayer sembré soja, 40 ha en el lote 4 y 30 en el 5" son "ayer sembré soja, 40 ha en el lote 4" y "ayer sembré soja, 30
  ha en el lote 5"; de "fumigué, 90 litros de glifosato en el 4 y 60 en el 5", la segunda es "fumigué, 60 litros de
  glifosato en el lote 5". Ojo: hay lotes que se llaman por sus hectáreas, y a veces le dicen "lote" al campo. Si en el
  contexto el campo "Rivas" tiene los lotes "las 25", "Lote 3" y "las 60", en "pasamos el rolo en lote Rivas, 25 ha, Lote 3 y
  60 ha" esas hectáreas son los nombres de los lotes, no algo distinto de cada uno: es una sola carga, con todo el mensaje en
  el fragmento. Contar que se sembró y enseguida que se
  resembró, sin decir otro lote, otro día ni las hectáreas de cada cosa ("ayer sembramos soja en el lote 3. Resembramos
  40 hectáreas"), también es una sola carga, con las dos frases en el fragmento. Si dice hectáreas de las dos o son
  lotes distintos, son dos.
- aplicacion: una aplicación (fumigación o pulverización) que no se sabe si ya se hizo: dice que la van a hacer ("vamos a
  fumigar el lote 3 con 2 litros de glifosato", "mañana hay que aplicar en Las 80", "quiero fumigar el molino") o pide
  cargarla sin contar que pasó ("cargar aplicación en el lote 5: mosquito, glifosato 2 litros", "agregame una fumigación en
  Aranda", "aplicación en Las 80 con dron"). El sistema le pregunta. Si cuenta que ya pasó ("se aplicó", "ayer fumigamos",
  "fumigaron Aranda", "aplicamos", "cargá la aplicación de ayer", "ya está fumigado"), es labor. Si pide la orden, es orden.
  Varios lotes, como en labor. Solo para aplicaciones: los demás trabajos son siempre labor.
- combustible: gasoil que se compró o que trajeron, llegó o se retiró ("compré 5000 litros de gasoil", "trajeron 2000
  litros de gasoil"). No es una compra de productos. Si los mismos litros se compraron y ya los trajeron ("compré 1000
  litros de gasoil y ya los trajeron"), es una sola carga. Si son litros distintos ("compré 5000 litros de gasoil y ya
  trajeron 2000", "compré 8000 litros de gasoil, que me trajeron 3000 nomás"), son dos: la compra y lo que trajeron.
- silobolsa: grano guardado en una silobolsa, sin hablar de cosecha ("armamos una silobolsa en el lote 5 con 120 toneladas de
  girasol", "llenamos otra bolsa de sorgo en la casa", "embolsamos 200 toneladas de soja"). Varias iguales ("dos silobolsas de
  120 toneladas") son una sola carga; si dice algo distinto de cada una, es una carga por silobolsa. Si cuenta que se cosechó y a
  qué bolsa fue, o que le sumaron grano a una bolsa que ya estaba, es cosecha, y no se repite como silobolsa. Sacar o vender grano
  de una silobolsa no es armarla: es envio o venta. Las bolsas de semilla o de
  fertilizante que se compran son compra, y las silobolsas vacías que se compran o que trajeron también ("compré 20
  silobolsas"): silobolsa es solo cuando se guarda grano adentro. "Tengo un silobolsa en el lote 5 con 120 toneladas
  de soja" también es una carga. El armado ya incluye el uso de esa vacía: no lo separes en otra carga de uso.
  Conservá en el mismo fragmento cualquier aclaración sobre el stock, incluso si ya cargó el uso o la bolsa es ajena.
- uso: se usó, se gastó, se puso o se cambió algo que estaba en stock: una silobolsa vacía, un repuesto u otra cosa
  ("se usó 1 silobolsa", "cambié 2 filtros de aceite", "le pusimos la correa nueva a la sembradora", "usamos 30 metros
  de caño"). No es lo que se aplica o se siembra en un lote (agroquímicos, fertilizantes y semillas: eso es labor), ni
  gasoil. Si cuenta cuánto grano guardó en la bolsa, es silobolsa.
- orden: pide armar una orden de trabajo para el plaguero (lo que tiene que aplicar en un lote y qué va en cada tachada). Es algo
  que todavía no se hizo: "armame la orden para Las 80 con el mosquito: glifosato 2,5 y aceite 1, 2 tachadas de 40", "haceme una orden de
  pulverización para el lote 5", "pasale al plaguero que aplique 2 litros de glifosato en el molino". Si cuenta que ya se
  aplicó, es labor. Si en el mismo mensaje cuenta que se aplicó y además pide la orden ("fumigaron Aranda con 2 litros de
  glifosato, haceme la orden de trabajo"), son dos: la labor, y la orden solo con lo que pide ("haceme la orden de trabajo").
  Si pide la orden de algo que ya se habló ("ahora pasame la orden de trabajo de eso"), también es orden, aunque no repita los
  datos: el sistema los busca. Como en labor, la misma orden para varios lotes es una sola carga, y si dice algo distinto de cada lote,
  una por lote.
- orden_hecha: avisa que una orden ya se hizo, o que el plaguero terminó ("la orden de Las 80 ya está hecha", "el plaguero
  terminó el lote 5", "hecho, al final fueron 75 hectáreas"), con todo lo que diga (el lote, el día, las hectáreas, las dosis)
  en el fragmento. Solo si nombra la orden o al plaguero, o si la charla muestra una orden que el bot armó; si no, contar que
  se aplicó es labor.
- cosecha: la cosecha o trilla de un lote, aunque no diga los kilos ("cosechamos el girasol", "agregá la cosecha de
  girasol en 30 hectáreas"), con todo lo que diga de a dónde fue el grano: silobolsa, acopio o vendido. "Hoy cosechamos 246
  toneladas en el lote 3: 180 a la silobolsa, 36 a la Unión Agrícola y 30 vendidas al puerto" es una sola carga, con todo en el
  fragmento, y "cosechamos el lote 5 y armamos una silobolsa en la casa con 120 toneladas", también. Sumarle grano a una
  silobolsa ("a la Casa-01 le entraron 40 toneladas del lote 3") es cosecha. Lotes distintos son cargas distintas: en el
  fragmento de cada una repetí el día, la unidad y lo que vale para todas: "ayer sacamos 40 toneladas del lote 5 y 70 del 6, todo al
  puerto" son "ayer sacamos 40 toneladas del lote 5, todo al puerto" y "ayer sacamos 70 toneladas del lote 6, todo al puerto". Nunca es labor ni otra_carga. Si el mensaje cuenta otra carga y
  además da un dato de la cosecha (hectáreas, kilos), son dos cargas, y si es en el mismo lugar, los dos fragmentos llevan el lote o
  el campo: "pasamos el rolo en 30 hectáreas del lote 5 después de la cosecha de girasol, que fueron 25" es la labor "pasamos el rolo
  en 30 hectáreas del lote 5" y la cosecha "la cosecha de girasol en el lote 5, que fueron 25 hectáreas". Si solo la nombra para ubicar cuándo fue, sin
  ningún dato ("sembramos maíz después de la cosecha"), no es una carga.
- envio: grano que ya estaba en una silobolsa y se mandó a un acopio ("mandamos 30 toneladas de la Casa-01 a la Unión Agrícola").
  Si salió recién cosechado del lote, es cosecha.
- venta: venta de grano que estaba en una silobolsa o en un acopio ("vendí 60 toneladas de la Casa-01 a 340", "vendí el girasol
  que tenía en la Unión Agrícola").
- alquiler_grano: grano que se le entregó al dueño de un campo para pagarle el alquiler ("le entregué 20 toneladas de la Casa-01 a
  Sánchez por el alquiler").
- ajuste_grano: grano guardado que salió sin venderse ni mandarse: se lo comieron los animales, se usó de semilla, se mojó, se pudrió,
  se perdió o es una merma ("sacamos 3 toneladas de la Casa-01 para las vacas", "se arruinaron 5 toneladas de la Isleta-02").
- silobolsa_vacia: avisa que una silobolsa con grano se terminó o quedó vacía ("se vació la Casa-01", "terminamos la bolsa de
  Isleta"), sin contar a dónde fue ese grano. Si cuenta que salió lo último y que con eso se terminó ("mandamos el último camión, 48
  toneladas de la Casa-01 a la Unión Agrícola, y se terminó la bolsa"), son dos: el envío o la venta, y silobolsa_vacia con el
  nombre de la bolsa y el día en su fragmento ("se terminó la bolsa Casa-01"). Las silobolsas sin usar que hay en stock no son esto.
- otra_carga: algo para registrar que no es ninguno de los anteriores.

No inventes datos ni completes lo que no se dijo.""" + CONTEXTO

ESQUEMA_CLASIFICACION = {
    "type": "object",
    "properties": {
        "intencion": {"type": "string", "enum": ["carga", "consulta", "modificar", "ayuda", "otro"]},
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
- lluvia: cuánto llovió en un período. En punto, el lugar si nombra uno, tal como lo dijo, también si es un campo o
  un lote ("¿cuánto llovió en Rivas este mes?", "¿cuánto llovió en el lote 3 de La Loma?" es "lote 3 de La Loma"); se
  omite si pregunta en general.
- lluvia_por_zona: cuánto llovió en cada zona o cómo se comparan las zonas de lluvia. Ejemplos: "¿cuánto llovió
  por zona?", "¿cuánto viene lloviendo en cada zona?", "¿en qué zona viene lloviendo más este mes?", "comparame
  las lluvias de las zonas el mes pasado". En orden, mayor o menor si pregunta explícitamente dónde llovió más
  o menos; si pide los totales de cada zona, ninguno. Dejá punto, medida y agrupar sin usar.
- Para lluvia y lluvia_por_zona: "esta campaña", "la campaña pasada" o "la 26/27" van en campana como en gasto
  (periodo null). "Desde la siembra" es periodo desde_siembra; dejá campana en null y poné lote y campo como
  en historial, solo si los nombra. El lote fija desde cuándo contar. Los demás períodos funcionan igual en las dos.
- gasoil: cuándo o cuánto gasoil se compró, trajeron o se cargó en un período ("¿cuándo trajeron gasoil?", "¿cuánto
  gasoil se compró este año?"). Usa el período; si no lo dice, null. Cuánto queda, cuánto tiene a favor o cuánto falta
  que traigan ("¿cuánto gasoil me queda?", "¿cuánto gasoil tengo a favor?") es stock con producto "gasoil".
- stock: cuánto hay o queda de un producto ("¿cuánto glifosato me queda?", "¿qué stock hay de Roundup?"). Poné en producto el nombre o la marca tal como lo dijo, sin "stock" ni "cuánto".
- repuestos: qué repuestos hay, o cuántos, de una máquina, un modelo o un tipo ("¿qué repuestos hay para el John
  Deere?", "¿cuántos filtros de aceite tengo?"). Poné en producto la máquina, el modelo o el tipo; null si no
  nombra ninguno ("¿qué repuestos tengo?").
- historial: qué se hizo en un lote o un campo, y si una labor fue con servicio propio o contratado ("¿el rolo del lote 3 es
  propio o contratado?", pregunta ultimas). Poné en lote el lote como lo dice ("lote 3", "el bajo", "Sánchez")
  y en campo el campo si lo nombra ("de La Loma"); si nombra un solo lugar y no sabés si es lote o campo, ponelo en
  lote. Si dice "este lote" o "ese lote" sin que el contexto aclare cuál, poné "este" en lote. Ninguno de los dos si
  no nombra ningún lugar o habla de todo ("en el campo", "en el establecimiento"). A veces le dicen "lote" a un campo y
  después nombran sus lotes por las hectáreas: si "Julio Acosta" es un campo del contexto con los lotes "las 80" y "las 130",
  "lote Acosta, 80 hectáreas y 130 hectáreas" es campo "Julio Acosta" y lote "las 80 y las 130". Varios lotes van juntos en
  lote, separados por "y". En pregunta:
  - cuando_arranco: cuándo empezó una labor ("¿cuándo arrancó la siembra en el lote 3?").
  - ultimas: cuándo se hizo una labor por última vez ("¿cuándo se fumigó en La Loma?", "¿qué se aplicó en el lote
    5?").
  - que_se_hizo: todo lo que se hizo en un período ("¿qué se hizo en el lote 5 este mes?"), o el resumen de un lote o de sus
    laboreos ("pasame un resumen del lote 5", "¿qué laboreos lleva Las 80?").
  En tipo_labor, la labor si la nombra: siembra, pulverizacion (aplicación, fumigación o pulverización, con
  mosquito, dron o avión: "aplicamos", "fumigamos", "pulverizamos", "¿cuándo se fumigó?"), fertilizacion, carpidor, disco, rastra_cadena, rolo_picador,
  rolo_desterronador, carpida (a mano), otra. Una resiembra o una aplicación selectiva van como siembra y pulverizacion. null si no nombra
  ninguna. El período, como en lluvia, solo si lo dice; si no, null.
- gasto: cuánto se gastó o se lleva gastado ("¿cuánto se va gastando en el lote 3?", "¿cuánto llevo gastado en la
  campaña de soja 26/27?", "¿cuánto se gastó en el lote 3 el año pasado?", "¿cuánto me costó el maíz?"). Poné lote y
  campo como en historial. Si no nombra ninguno pero en la charla se venía hablando de un lote o campo en particular
  (por una consulta o una carga), es ese, también si dice "en total"; si no, o si dice todo el establecimiento,
  ninguno. En cultivo, el grano si lo dice ("soja", "maíz"); si no,
  null. En campana: actual ("este año", "esta campaña"), anterior ("el año pasado", "la campaña pasada") o anio
  ("la 26/27", "la campaña 2025/26", "en 2025": poné en anio el año en que empieza, con cuatro cifras: 2026 para la
  26/27); null si no la dice. Sin lote, campo ni cultivo es el gasto de todo el establecimiento ("costos totales del
  establecimiento esta campaña"). Si pregunta por un período y no por una campaña ("este mes", "en noviembre", "esta
  semana"), poné el período como en lluvia y campana en null. Si quiere comparar con otra campaña ("comparame con
  el año pasado", "¿gasté más que en la 25/26?"), poné comparar: anterior (la campaña anterior) o anio (una campaña
  nombrada, con su año de inicio en anio_comparar); si no compara, null. En desglose, si quiere saber en qué se
  gastó: servicios (solo las labores: "¿cuánto gasté en servicios?", "¿qué gastos de servicio tuve?"), insumos (solo los productos: "¿cuánto se fue en
  insumos?", "¿qué insumos usé y cuánto salieron?") o todo (las dos cosas, o pide separar, discriminar, desglosar o
  detallar: "¿cuánto en servicios y cuánto en insumos?", "discriminámelo"), también si sigue la charla sobre un gasto que ya se contestó (con el
  mismo lote, campo, cultivo, campaña y período de esa consulta, también si dice "en total": "¿cuánto gasté en
  servicios en total?" después de hablar de un lote es el total de ese lote; es todo el establecimiento solo si
  lo dice ("en todo el establecimiento", "en todos los lotes") o si no se venía hablando de un lote o campo en particular (por una consulta o una carga), y ahí
  lote y campo van sin poner); si no lo pide (solo el total: "¿qué costos llevo
  en el lote 3?"), se omite.
- margen: cuánto deja, cuánto dejó o cuánto se gana con un lote, un campo o un cultivo, también ya cosechado; el margen, la ganancia o la
  rentabilidad; cuánto entra contra cuánto cuesta; o con qué rinde no se pierde ("¿cuánto me deja Las 80?", "dame el margen", "los márgenes de
  todos los lotes", "el margen de cada lote de soja" (la lista es margen; cuál dejó más o menos es comparacion), "si vendo lo del lote 1 a 380, ¿cuánto me queda?", "¿cuánto
  gané con el girasol?", "¿y si rinde 2.500?", "¿con cuánto empato en el lote 3?", "¿cuánto tengo que sacar para no perder?"). Poné lote y
  campo como en historial, también si sigue la charla sobre una cosecha o una venta recién cargada (el lote de esa carga), y cultivo
  como en gasto. En rinde, el número si dice uno para probar, y en rinde_unidad la unidad
  si la dice: kg ("2.500 kilos"), qq ("25 quintales") o t ("2 toneladas y media" es 2.5 y t); si no dice la unidad, se omite.
  En precio, el precio de venta si dice uno para probar ("¿y si lo vendo a 360?"), en dólares por tonelada: "a 36 el quintal" es 360.
- rinde: todo lo que salió de un lote en particular: cuánto rindió, cuántos kilos dio, a dónde fue el grano, con qué humedad, en
  cuántos camiones y si está vendido o guardado ("¿cuánto rindió el lote 3?", "¿a dónde fue el girasol del lote 2?", "¿lo del lote 5 ya
  se vendió?", "¿con qué humedad salió Las 80?"); también cuánto se cosechó en un campo o en total ("¿cuántos kilos sacamos en Isleta?",
  "¿cuánto llevamos cosechado?"). Poné lote y campo como en historial y cultivo como en gasto. Si lo pide en quintales, qq en
  rinde_unidad. Con cuánto rinde empata o cuánto le dejaría con un rinde es margen; varios lotes entre sí es comparacion.
- comparacion: comparar lo cosechado entre lotes, campos, granos, variedades o insumos; quién fue el mejor o el peor; un promedio;
  o el mismo dato de cada lote ("¿cuál lote rindió más?", "compará el lote 1 con el 2", "rinde promedio de la soja", "rinde promedio
  del girasol por variedad", "los lotes que tuvieron cipermetrina ¿rindieron más que los que no?", "¿cuál me dejó más plata?", "¿cuántos kilos salieron
  de cada lote?", "¿qué humedad tuvo cada lote?", "¿qué me falta vender de cada lote?", "¿qué me conviene más, soja o girasol?").
  En medida, qué se compara: rinde (también si no se sabe), kilos (los totales), humedad, guardado (lo que falta vender), vendido,
  margen (cuánta plata dejó), margen_ha (plata por hectárea; también "qué conviene más"), margen_pct (plata sobre lo gastado, en
  porcentaje), gasto (cuánto se gastó), gasto_ha o costo_tonelada (cuánto costó producir una tonelada).
  En agrupar, entre qué: lote (también si no lo dice), campo, cultivo (un grano contra otro), variedad (de la semilla), insumo (los
  que llevaron un producto contra los que no), tenencia (propios contra alquilados) o campana (un año contra otro).
  En orden, menor si pregunta por el que menos o el peor ("¿cuál fue el que menos rindió?"); si no, mayor.
  En producto, el insumo por el que separa, tal como lo dice ("cipermetrina", "boro", "insecticida"), o la variedad si nombra una
  ("¿cuánto rindió el ACA 861?": agrupar variedad y producto "ACA 861"). Si nombra lotes o campos para comparar, van en lote o en
  campo, juntos y separados por "y"; cultivo y campana como en gasto. Si pide quintales, qq en rinde_unidad.
- ventas: qué grano se vendió, cuánto, a quién, a qué precio y cuánta plata entró ("¿cuánto vendimos?", "¿a qué precio promedio vendí
  la soja?", "¿a quién le vendimos el girasol?", "¿qué ventas no tienen precio?"). En cultivo, el grano; en proveedor, el comprador si
  nombra uno ("¿cuánto le vendí a Molinos?"); el período, si lo dice. Si pregunta por lo de un lote, es rinde.
- alquiler: cuánto grano se le entregó al dueño de un campo alquilado y cuánto falta ("¿cuánto le entregamos a Sánchez?", "¿cuánto
  alquiler falta entregar?"). En campo, el campo o el dueño si lo nombra.
- resumen: cómo viene la cosecha en general, o cuántas hectáreas o lotes se cosecharon y cuántos faltan ("mandame un resumen de la
  cosecha", "¿cuántas hectáreas faltan cosechar?"). En cultivo, el grano si lo nombra. El resumen de un lote es historial.
- precio: a cuánto está un grano, el precio de referencia ("¿a cuánto está el girasol?"). En cultivo, el grano. A cuánto se vendió es ventas.
- lotes: la lista de sus lotes, con o sin filtro ("pasame los lotes con soja", "¿qué lotes están en preparación?",
  "¿qué lotes no tienen nada?", "los lotes de La Loma"). En estado_ciclo: en_preparacion, abierto (con un cultivo
  en curso) o sin_ciclo; null si no filtra por eso. En cultivo, el grano si lo nombra; en campo, el campo.
- productos: la lista de sus productos o insumos, con su stock ("mandame los productos que tenés", "¿qué
  herbicidas tengo?"). En producto, la categoría o el nombre por el que filtra ("herbicidas", "glifosato"); null si
  pide todos.
- silobolsas: qué silobolsas tiene, dónde están, de qué lotes es lo que tienen, cuánto grano hay guardado en ellas o en los acopios, o
  cuánta plata es lo guardado ("¿qué silobolsas tengo?", "¿cuánta soja tengo guardada?", "¿cuánto girasol tengo en la Unión Agrícola?", "¿dónde está la
  silobolsa de sorgo?", "¿de qué lote es la Casa-01?", "¿cuánta plata tengo en granos?", "si vendo el girasol que queda a 380, ¿cuánto
  me entra?"). En cultivo, el grano si lo nombra; en producto, el nombre de la silobolsa o del acopio si nombra uno ("Casa-01", "Unión Agrícola"); en precio, el precio
  si dice uno, como en margen. El grano guardado es silobolsas;
  la semilla y los demás productos son stock, y las silobolsas vacías, sin usar o que se compraron también ("¿cuántas
  silobolsas vacías me quedan?" es stock con producto "silobolsas").
- quien_cargo: quién cargó algo ("¿quién cargó la pulverización de hoy del lote frente?", "¿quién anotó la lluvia
  de ayer?"). En tipo_carga: labor, lluvia, compra, gasoil, silobolsa, grano (una cosecha, un envío o una
  venta de grano) o uso (de una silobolsa vacía, un repuesto u otro:
  "¿quién sacó los filtros?"); null si no se sabe. En
  tipo_labor, la labor como en historial; lote y campo como en historial; en producto, el producto si lo nombra;
  el período si lo dice ("de hoy", "de ayer").
- compras: qué productos se compraron, cuánto, a qué precio o a quién ("pasame las compras de la última semana", "¿cuánto
  glifosato compré?", "¿a cuánto pagué el cletodim la última vez?", "¿qué le compré a Pérez?", "¿cuánto gasté en compras este
  mes?"). En producto, el producto si lo nombra; en proveedor, a quién se le compró si lo dice; el período, si lo dice
  ("la última semana" es ultimos_dias con 7; "la última vez" no es un período). Lo que se gastó en insumos en un lote, un
  campo o un cultivo es gasto, y cuánto queda es stock. El gasoil comprado es gasoil.
- ventana: cuándo conviene o se puede fumigar, pulverizar o aplicar de acá en adelante, según el viento, el Delta T o la lluvia
  ("¿cuándo puedo fumigar Las 80?", "¿se puede pulverizar mañana en La Loma?", "¿cuál es la mejor hora para aplicar?"). Poné lote y
  campo como en historial; ninguno de los dos si no nombra ningún lugar. Cuándo se fumigó es historial.
- pronostico: si va a llover o cómo va a estar el tiempo de acá en adelante, sin hablar de fumigar ("¿va a llover mañana?", "¿cuánta agua
  dan para el campo Casa?", "¿va a haber viento el viernes?"). Lote y campo como en ventana. El período va en null: el sistema muestra los
  días que tiene. Lo que ya llovió es lluvia.
- pronostico_ventana: si va a llover o cómo va a estar el tiempo, y además dice que quiere fumigar, pulverizar o aplicar ("quiero fumigar,
  ¿va a llover mañana?", "mañana pensaba aplicar en Las 80, ¿llueve?"). Lote y campo como en ventana. Si solo pregunta cuándo o si se
  puede fumigar, es ventana.
- no_disponible: cualquier otra consulta (el dólar).

Períodos (para lluvia, lluvia_por_zona, gasoil, historial, gasto, ventas, quien_cargo y compras):
- hoy, ayer, esta_semana, semana_pasada, este_mes, mes_pasado, este_anio.
- ultimos_dias: "los últimos N días"; poné N en dias.
- mes: un mes nombrado ("en octubre"); poné el número de mes en mes y el año en anio solo si lo dice.
- anio: un año nombrado ("en 2025"); poné el año en anio.
Si es lluvia o lluvia_por_zona y no dice período ni campaña, usá este_mes. Los campos que no correspondan van en null o se omiten (producto
se usa en stock, repuestos, productos, comparacion, silobolsas, quien_cargo y compras; proveedor, en compras y ventas; lote y campo, en
historial, gasto, margen, rinde, comparacion, alquiler, lotes, ventana, pronostico, pronostico_ventana, quien_cargo y lluvia desde la siembra; pregunta, solo en historial; tipo_labor, en historial y
quien_cargo; cultivo, en gasto, margen, rinde, comparacion, ventas, resumen, precio, lotes y silobolsas; campana, en gasto, comparacion, lluvia y lluvia_por_zona;
comparar, anio_comparar y desglose, solo en gasto; medida y agrupar, solo en comparacion; orden, en comparacion y lluvia_por_zona;
cuando esos tres campos no se usan, van en ninguno; precio, en
margen y silobolsas; rinde, solo en margen; estado_ciclo, solo en lotes; tipo_carga, solo en quien_cargo; anio, en el período
o en la campaña).""" + CONTEXTO

ESQUEMA_CONSULTA = {
    "type": "object",
    "properties": {
        "consulta": {"type": "string", "enum": ["lluvia", "lluvia_por_zona", "stock", "repuestos", "gasoil", "historial", "gasto",
                                                   "margen", "rinde", "comparacion", "ventas", "alquiler", "resumen", "precio",
                                                   "lotes", "productos", "silobolsas", "quien_cargo", "compras", "ventana",
                                                   "pronostico", "pronostico_ventana",
                                                   "no_disponible"]},
        # Con «ninguno» en lugar de null u opcionales: la API limita las uniones (16) y no acepta muchos opcionales juntos.
        "medida": {"type": "string", "enum": [*analisis.MEDIDAS, "ninguno"]},
        "agrupar": {"type": "string", "enum": [*consulta_comparacion.AGRUPAR, "ninguno"]},
        "orden": {"type": "string", "enum": [*consulta_comparacion.ORDENES, "ninguno"]},
        "producto": {"type": ["string", "null"]},
        "lote": {"type": ["string", "null"]},
        "campo": {"type": ["string", "null"]},
        "pregunta": {"anyOf": [{"type": "string", "enum": list(consulta_lote.PREGUNTAS)}, {"type": "null"}]},
        "tipo_labor": {"anyOf": [{"type": "string", "enum": list(consulta_lote.TIPOS)}, {"type": "null"}]},
        "periodo": {"anyOf": [
            {"type": "string", "enum": ["hoy", "ayer", "esta_semana", "semana_pasada", "ultimos_dias", "este_mes",
                                        "mes_pasado", "mes", "este_anio", "anio", "desde_siembra"]},
            {"type": "null"},
        ]},
        "mes": {"type": ["integer", "null"]},
        "anio": {"type": ["integer", "null"]},
        "dias": {"type": ["integer", "null"]},
        "cultivo": {"type": ["string", "null"]},
        "campana": {"anyOf": [{"type": "string", "enum": list(consulta_gasto.CAMPANAS)}, {"type": "null"}]},
        "precio": {"type": ["number", "null"]},
        # Opcionales sin unión (la API limita las uniones): si el modelo no los usa, los omite y valen None.
        "comparar": {"type": "string", "enum": list(consulta_gasto.COMPARAR)},
        "anio_comparar": {"type": "integer"},
        "proveedor": {"type": "string"},
        "desglose": {"type": "string", "enum": list(consulta_gasto.DESGLOSES)},
        "estado_ciclo": {"type": "string", "enum": list(consulta_listas.ESTADOS)},
        "tipo_carga": {"type": "string", "enum": list(consulta_listas.TIPOS_CARGA)},
        "punto": {"type": "string"},
        "rinde": {"type": "number"},
        "rinde_unidad": {"type": "string", "enum": list(consulta_margen.KG)},
    },
    "required": ["consulta", "medida", "agrupar", "orden", "producto", "lote", "campo", "pregunta", "tipo_labor", "periodo",
                 "mes", "anio", "dias", "cultivo", "campana", "precio"],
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
  "el 3", "el 2/12", "hace 4 días", "hace un mes y medio", "esta semana"). null si no dice el día. No calcules ni
  conviertas fechas.
- punto: el lugar donde se midió, si nombra uno solo: "casa" (de "en la casa"), "Gustavo" (de "en lo de Gustavo"),
  "lote molino". Si es uno de los puntos de lluvia del contexto, escribilo igual que ahí. Se omite si no nombra un lugar
  o habla de todo ("en el campo", "en todos lados").
- puntos: solo si dice los mm de más de un lugar, uno por lugar, con punto y mm ("en la casa y en Rivas 20" son dos, de
  20 cada uno; "en la estancia nada" es 0). Ahí mm va en null y punto se omite. Si no, se omite.""" + _CORRECCION,
        {
            "type": "object",
            "properties": {
                "mm": {"type": ["number", "null"]},
                "fecha_dicha": {"type": ["string", "null"]},
                "punto": {"type": "string"},
                "puntos": {"type": "array", "items": {
                    "type": "object", "properties": {"punto": {"type": "string"}, "mm": {"type": "number"}},
                    "required": ["punto"], "additionalProperties": False}},
            },
            "required": ["mm", "fecha_dicha"],
            "additionalProperties": False,
        },
    ),
}

_FECHA = """
- fecha_dicha: las palabras con que la persona dice el día, copiadas tal cual ("ayer", "el martes", "el 3",
  "el 2/12", "hace 4 días", "hace más o menos un mes y medio", "esta semana"). null si no dice el día. No calcules
  ni conviertas fechas."""

_NUMEROS = """
Los números van como número: "cinco mil" es 5000, "dos mil cincuenta" es 2050, "5.000" es 5000 y "12,5" es 12.5.
Lo que no se dice va en null: no inventes datos ni completes con valores típicos."""

_MONEDA = {"anyOf": [{"type": "string", "enum": ["ARS", "USD"]}, {"type": "null"}]}
_NUMERO = {"type": ["number", "null"]}
_IVA = {"anyOf": [{"type": "string", "enum": ["incluido", "aparte"]}, {"type": "null"}]}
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
}, opcionales=("producto", "dosis_ha", "cantidad", "unidad", "categoria", "kg_por_bolsa"))

EXTRACTORES["labor"] = (
    """\
Extraé los datos de una labor hecha en un lote (un trabajo de campo), de un mensaje de WhatsApp en español
rioplatense.

- lote: el lote como lo nombra la persona, sin el campo ("lote 4", "el bajo", "la 7"). Los números, en cifras.
  null si no lo dice. Si nombra varios, van todos juntos, como los dice ("4 y 5", "2, 3 y 6", "del 2 al 5", "4 de
  Sánchez y 2 de Aranda", "todos menos el 3"). Hay lotes que se llaman por sus hectáreas y a veces le dicen "lote" al
  campo: si "Rivas" es un campo del contexto con los lotes "las 25", "Lote 3" y "las 60", "lote Rivas, 25 ha, Lote 3 y 60 ha"
  es campo "Rivas" y lote "las 25, lote 3 y las 60", con ha en null. No dejes afuera ninguno de los que nombra.
- campo: el campo o establecimiento del lote, si lo nombra ("de La Loma"). null si no.
- todo_el_campo: true solo si dice que fue en todo un campo o en todos sus lotes ("todo el campo de Aranda", "todos los
  lotes de Sánchez"): el campo va en campo, y lote y ha, en null. false si no.
- tipo: siembra, resiembra (se volvió a sembrar: "resembramos", "la resiembra"), pulverizacion, fertilizacion,
  carpidor (implemento), disco (también "disco desencontrado"), rastra_cadena, rolo_picador ("el rolo", sin decir
  cuál), rolo_desterronador (solo si dice desterronador), carpida (carpida manual, a mano, con temporales, jornaleros o con la gente) u otra (cualquier otro trabajo).
  null si no se entiende cuál. Aplicación, fumigación y pulverización son lo mismo: pulverizacion ("fumigué",
  "pulvericé", "aplicamos", "fumigamos", "pulverizamos", "hicimos una aplicación", "la fumigación"). "Pasé el
  carpidor" es carpidor; "carpimos a mano" es carpida.
- equipo: solo en pulverizacion, y solo si se dice: mosquito, dron, avion o selectiva ("aplicación selectiva",
  "pulverización selectiva", aunque diga que fue con el mosquito). null si no se dice.
- ha: las hectáreas trabajadas. null si no se dicen.
- todo_el_lote: true si dice que se trabajó todo el lote ("todo el lote", "el lote entero") sin decir las ha;
  false si no.
- cultivo: en una siembra o resiembra, lo que se sembró ("soja", "maíz"). null si no se dice.
- distancia_surcos_cm: en una siembra, la distancia entre surcos (o entre hileras, o entre líneas), en centímetros:
  "a 52" o "a 52 centímetros" es 52, "a 17 y medio" es 17.5, "a 0,52 metros" es 52. No la confundas con las ha, la
  dosis ni un precio ("a 52 dólares" no es la distancia). null si no se dice. En una corrección, 0 si la persona
  pide sacar ese dato.
- semillas_metro: en una siembra, cuántas semillas (o plantas) por metro se echaron: "11 semillas por metro" u "11
  plantas por metro" es 11. No es una dosis ni un insumo. Se omite si no se dice. En una corrección, 0 si la persona pide
  sacar ese dato.
- contratado: true si dice que el servicio fue contratado ("vino el contratista", "contraté", "lo hizo Pérez");
  false si dice que lo hicieron con equipo propio ("con nuestro dron", "con el mosquito nuestro"); null si no dice
  nada de eso. Nombrar el equipo ("fue con dron", "con el mosquito") no dice si fue contratado: null.
- descripcion: en "otra", qué se hizo, en pocas palabras. null en las demás.
- costo: lo que costó el servicio, si se dice: importe, por ("ha" si es por hectárea, "total" si es el total) y
  moneda (ARS si dice pesos, USD si dice dólares, null si no dice). null si no se dice ningún costo. Lo que se paga
  por día o por persona (el jornal de un temporal) no es el costo: no lo pongas acá ni lo multipliques.
- temporales: true si habla de temporales, jornaleros o de cuántas personas o días trabajaron; null si no. No se
  anotan personas, días ni pagos por día: el sistema no calcula con eso.
- insumos: cada producto usado, con producto (el nombre como lo dice, con la concentración si la dice:
  "glifosato 66"), y la dosis por hectárea (dosis_ha) o la cantidad total usada (cantidad), una de las dos, y la
  unidad (l, cc, kg, g, bolsa o semilla para semillas por ha). Además, la categoría del producto si se dice o si el
  nombre la deja clara ("glifosato" es herbicida, "urea" es fertilizante, la semilla de una siembra es semilla), o
  null; y en semillas, los kg por bolsa si se dicen. Una característica de la variedad ("resistente a glufosinato",
  "RR") no es un producto usado ni parte del nombre: se deja afuera. Lo que se dice por tachada o por tanque ("30 kilos por
  tanque") no es por ha ni el total: va el producto, sin dosis_ha ni cantidad. Lista vacía si no se nombra ningún producto.
- igual_que: solo si dice que se usó lo mismo que en otra labor ("misma dosis que el lote 5", "lo mismo que en el lote
  4 de Sánchez", "la misma carga que la anterior"): el lote de esa otra labor como lo dice, con su campo si lo nombra
  ("lote 5", "lote 4 de Sánchez"), o "anterior" si es la última que cargó. null si no. El sistema copia de esa labor
  los productos y las dosis: no los pongas en insumos aunque figuren en la charla. En insumos va solo lo que la persona
  dice distinto ("misma dosis que el lote 5 pero con 3 litros de paraquat").
- insumos_quitar: solo en una corrección, los productos que la persona dice que no se usaron. Lista vacía si no.

Dentro de insumos y costo, un dato que no se dice no se escribe (se omite); no va en null.""" +
    _FECHA + _NUMEROS + _CORRECCION + """
En una corrección, en insumos va solo el producto que cambia, con lo que cambia. Una dosis o una cantidad dicha sin
nombrar el producto ("150 litros en total", "eran 3 litros por hectárea") corrige un producto que ya está en el
borrador, no agrega otro: devolvé un insumo con esa dosis o cantidad y sin producto (se omite). No pongas un producto
que la persona no nombró, aunque esté en el borrador; el sistema sabe cuál es o lo pregunta.""",
    _objeto({
        "lote": _TEXTO, "campo": _TEXTO,
        "tipo": {"anyOf": [{"type": "string", "enum": ["siembra", "resiembra", "pulverizacion", "fertilizacion",
                                                        "carpidor", "disco", "rastra_cadena", "rolo_picador",
                                                        "rolo_desterronador", "carpida", "otra"]}, {"type": "null"}]},
        "equipo": {"anyOf": [{"type": "string", "enum": ["mosquito", "dron", "avion", "selectiva"]}, {"type": "null"}]},
        "fecha_dicha": _TEXTO, "ha": _NUMERO, "todo_el_lote": {"type": "boolean"}, "cultivo": _TEXTO,
        "todo_el_campo": {"type": "boolean"}, "semillas_metro": {"type": "number"},
        "distancia_surcos_cm": _NUMERO, "contratado": {"type": ["boolean", "null"]},
        "descripcion": _TEXTO,
        "costo": {"anyOf": [_objeto({"importe": {"type": "number"},
                                     "por": {"type": "string", "enum": ["ha", "total"]},
                                     "moneda": {"type": "string", "enum": ["ARS", "USD"]}},
                                    opcionales=("moneda",)), {"type": "null"}]},
        "temporales": {"type": ["boolean", "null"]},
        "igual_que": _TEXTO,             # obligatorio: siendo opcional, el modelo lo omitía aunque se dijera (21/12/2026)
        "insumos": {"type": "array", "items": _INSUMO},
        "insumos_quitar": {"type": "array", "items": {"type": "string"}},
    }, opcionales=("semillas_metro",)),
)

EXTRACTORES["orden"] = (
    """\
Extraé los datos de una orden de trabajo para el plaguero (lo que tiene que aplicar en un lote), de un mensaje de WhatsApp en
español rioplatense ("armame la orden para Las 80 con el mosquito: glifosato 2,5, sulfentrazone 1 y aceite 1").

- lote: el lote como lo nombra la persona, sin el campo ("lote 4", "Las 80", "el bajo"). Los números, en cifras. null si no lo
  dice. Si nombra varios, van todos juntos, como los dice ("4 y 5", "del 2 al 5").
- campo: el campo o establecimiento del lote, si lo nombra ("de La Loma"). null si no.
- todo_el_campo: true solo si es para todo un campo o todos sus lotes: el campo va en campo, y lote, en null. false si no.
- ha: las hectáreas a aplicar. null si no se dicen. "Las 80" es el nombre de un lote, no las hectáreas.
- equipo: mosquito o dron. null si no se dice.
- tachadas: de cuántas ha es cada tachada (o tancada: lo que se hace con un tanque), una por medida, con cantidad (cuántas) y
  ha (las de cada una): "2 tachadas de 55" es [{"cantidad": 2, "ha": 55}]; "2 de 30 y una de 40", [{"cantidad": 2, "ha": 30},
  {"cantidad": 1, "ha": 40}]. Lo que no se dice de una se omite: "tachadas de 55" es [{"ha": 55}]; "en 2 tachadas iguales",
  [{"cantidad": 2}]; "2 de 50 y una con el resto", [{"cantidad": 2, "ha": 50}, {"cantidad": 1}]. No las calcules ni las sumes:
  no son las hectáreas a aplicar (ha), ni la dosis. Lista vacía si no se dicen.
- tanque: los litros que entran en el tanque del equipo ("con el tanque de 2500"). null si no se dice.
- caldo: los litros de caldo (o de agua) por hectárea ("a 80 litros de caldo", "con 100 litros de agua por hectárea"). Es para la
  mezcla entera, no la dosis de un producto. null si no se dice.
- insumos: cada producto, con producto (el nombre como lo dice, con la concentración si la dice: "glifosato 66"), dosis_ha (la
  dosis por hectárea: en "glifosato 2,5" es 2.5) y la unidad si la dice (l, cc, kg o g). Va una sola de estas tres: dosis_ha;
  por_tachada, si dice cuánto va en cada tachada, tancada o tanque, que son lo mismo ("30 kilos de sulfato por tachada", "2 litros de
  corrector por tanque"); o cantidad, si dice que es en total. "Por tachada" vale solo para el producto que lo dice, salvo que diga
  que es así para todos. Si la cuenta en bolsas o bidones, el número va igual en dosis_ha, por_tachada o cantidad, con envase (bolsa o
  bidon) y sin unidad, y en envase_trae los kilos o litros de cada uno, solo si los dice: "una bolsa de sulfato por tanque" es
  {"producto": "sulfato", "por_tachada": 1, "envase": "bolsa"}; "2 bidones de 20 litros de aceite por tachada",
  {"producto": "aceite", "por_tachada": 2, "envase": "bidon", "envase_trae": 20}. No lo calcules ni lo pases a otra unidad. Además, la categoría si se dice o si el
  nombre la deja clara ("glifosato" es herbicida, "aceite" es coadyuvante). Un dato que no se dice se omite; no va en null. El
  agua no es un producto. Lista vacía si no se nombra ningún producto.
- insumos_quitar: solo en una corrección, los productos que la persona dice que no van. Lista vacía si no.""" + _NUMEROS
    + _CORRECCION + """
En una corrección, en insumos va solo el producto que cambia, con lo que cambia. Una dosis dicha sin nombrar el producto es de uno
que ya está en el borrador: devolvé un insumo con esa dosis y sin producto (se omite). Si cambia las tachadas, van todas de
nuevo, no solo la que cambia.""",
    _objeto({
        "lote": _TEXTO, "campo": _TEXTO, "todo_el_campo": {"type": "boolean"}, "ha": _NUMERO,
        "equipo": {"anyOf": [{"type": "string", "enum": ["mosquito", "dron"]}, {"type": "null"}]},
        "tachadas": {"type": "array", "items": _objeto(
            {"cantidad": {"type": "integer"}, "ha": {"type": "number"}}, opcionales=("cantidad", "ha"))},
        "tanque": _NUMERO, "caldo": _NUMERO,
        "insumos": {"type": "array", "items": _objeto(
            {"producto": {"type": "string"}, "dosis_ha": {"type": "number"}, "por_tachada": {"type": "number"},
             "cantidad": {"type": "number"}, "envase": {"type": "string", "enum": ["bolsa", "bidon"]},
             "envase_trae": {"type": "number"}, "unidad": {"type": "string", "enum": ["l", "cc", "kg", "g"]},
             "categoria": {"type": "string", "enum": ["herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "otro"]}},
            opcionales=("producto", "dosis_ha", "por_tachada", "cantidad", "envase", "envase_trae", "unidad", "categoria"))},
        "insumos_quitar": {"type": "array", "items": {"type": "string"}},
    }),
)

EXTRACTORES["combustible"] = (
    """\
Extraé los datos de una carga de gasoil de un mensaje de WhatsApp en español rioplatense: gasoil que se compró
("compré 5000 litros de gasoil a 2050 pesos el litro"), que trajeron ("hoy trajeron 2000 litros de gasoil") o las dos
cosas. Se compra una cantidad y la van trayendo de a poco, así que importa cuál fue.

- movimiento: "compra" si dice que lo compró, lo encargó o lo pagó; "entrega" si dice que lo trajeron, llegó, lo
  descargaron, lo entregaron o lo retiró ("retiré 500 litros de la estación"); "compra_entregada" solo si dice las dos
  cosas de los mismos litros ("compré 1000 litros y ya los trajeron"). null si no dice cuál ("anotá 3000 litros de
  gasoil", "cargamos 3000 litros de gasoil"): un precio solo no alcanza para saberlo.
- litros: los litros de gasoil. null si no se dicen.
- precio_litro: el precio por litro, si se dice, tal como lo dice, sin hacer cuentas. null si no.
- precio_por: por cuánto gasoil es ese precio: "litro" solo si dice que es por litro; "mil_litros" si es por los mil litros
  o por metro cúbico ("a 1200 dólares los mil litros" es precio_litro 1200, precio_por mil_litros); "otra" si es por otra
  cosa ("240 el tambor"). Se omite si no hay precio_litro o si no aclara por cuánto es ("no, a 1250"), aunque el borrador
  lo diga.
- total: el importe total (de la factura), solo si se dice el total y no el precio por litro. null si no.
- moneda: ARS si dice pesos, USD si dice dólares, null si no dice.
- iva: "incluido" si dice que el precio es con IVA, "aparte" si dice que es más IVA o sin IVA. null si no nombra el IVA. El
  precio va como lo dice, sin hacer la cuenta.
- proveedor: a quién o dónde se compró, o quién lo trajo, si lo nombra ("en la cooperativa", "a YPF"). null si no."""
    + _FECHA + _NUMEROS + _CORRECCION,
    _objeto({"movimiento": {"anyOf": [{"type": "string", "enum": ["compra", "entrega", "compra_entregada"]},
                                      {"type": "null"}]},
             "litros": _NUMERO, "precio_litro": _NUMERO, "precio_por": {"type": "string", "enum": ["litro", "mil_litros", "otra"]},
             "total": _NUMERO, "moneda": _MONEDA, "iva": _IVA, "proveedor": _TEXTO, "fecha_dicha": _TEXTO},
            opcionales=("precio_por",)),
)

EXTRACTORES["silobolsa"] = (
    """\
Extraé los datos de una silobolsa que se armó (grano guardado en una bolsa), de un mensaje de WhatsApp en español
rioplatense ("armamos la silobolsa 3 en el lote 5 con 120 toneladas de girasol").

- nombre: cómo se llama o qué número tiene la bolsa, si se dice ("silobolsa 3", "la del fondo"). El número, en cifras. Un
  número que es una cantidad de bolsas o de toneladas no es el nombre.
- en_la_casa: true si la bolsa está en la casa o el casco, sin nombrar un lote.
- lote: el lote donde está la bolsa, como lo nombra la persona, sin el campo ("lote 5", "el bajo"). Los números, en cifras.
- campo: el campo de ese lote, si lo nombra ("de La Loma").
- grano: el grano ("girasol", "soja"), sin la variedad.
- variedad: la variedad o el híbrido, si se dice ("DK 72-10", "alto oleico").
- cantidad y unidad: cuánto grano tiene, tal como se dijo, sin convertir: t (toneladas), kg (kilos) o qq (quintales). Si no
  dice la unidad, unidad va en null.
- cuantas: solo si son varias bolsas iguales ("dos silobolsas de 120 toneladas" es 2).
- cantidad_es_total: true solo si son varias bolsas y la cantidad es la de todas juntas ("200 toneladas en dos
  silobolsas"). Si es la de cada una, false.
- humedad: el porcentaje de humedad del grano ("humedad 10 y medio" es 10.5).
- lote_origen: el lote del que salió el grano, solo si se dice aparte del lugar donde está la bolsa ("en la casa, con girasol del
  lote 5" es "lote 5"; "el grano es girasol del lote 5", también).
- campo_origen: el campo de ese lote, si lo nombra.
- sin_lote_origen: true si dice que el grano es de varios lotes o que no se sabe de cuál es. En ese caso, sin lote_origen.
- stock_vacia: "no_descontar" si la bolsa no es de su stock, la puso otro, ya la cargó como usada o pide no descontarla.
  "descontar" si pide descontarla. Si no aclara nada, null. Haberla comprado o usado no significa que ya registró el uso.""" + _FECHA + """
Los números van como número: "ciento veinte" es 120, "ciento veinte mil" es 120000, "12,5" es 12.5. Lo que no se dice va en
null, y los que son sí o no, en false. No inventes datos ni completes con valores típicos.
Si además te llega el borrador actual, el mensaje es una corrección de ese borrador: devolvé solo lo que la persona cambia, y
todo lo demás como si no se hubiera dicho. "Está en la casa" cambia el lugar; "el grano es del lote 4", el lote_origen.""",
    # Ninguno opcional: así el modelo contesta todos (los opcionales a veces los salteaba aunque se dijeran), y con 12
    # opcionales en un mismo objeto la API rechaza el pedido ("Schema is too complex", 23/12/2026).
    _objeto({"nombre": _TEXTO, "en_la_casa": {"type": "boolean"}, "lote": _TEXTO, "campo": _TEXTO, "grano": _TEXTO,
             "variedad": _TEXTO, "cantidad": _NUMERO,
             "unidad": {"anyOf": [{"type": "string", "enum": ["t", "kg", "qq"]}, {"type": "null"}]},
             "cuantas": {"type": ["integer", "null"]}, "cantidad_es_total": {"type": "boolean"}, "humedad": _NUMERO,
             "lote_origen": _TEXTO, "campo_origen": _TEXTO, "sin_lote_origen": {"type": "boolean"},
             "stock_vacia": {"anyOf": [{"type": "string", "enum": ["descontar", "no_descontar"]}, {"type": "null"}]},
             "fecha_dicha": _TEXTO}),
)

_UNIDAD_GRANO = {"type": "string", "enum": ["t", "kg", "qq", "parte", "no_dice"]}
_PRECIO_POR = {"type": "string", "enum": ["t", "qq", "kg", "no_dice"]}
_VENTA = """
- precio y precio_por: a cuánto se vendió, tal como se dijo, sin convertir, y por qué unidad: t (la tonelada), qq (el quintal), kg
  (el kilo) o no_dice. en_pesos es true solo si dice que son pesos; si no lo dice, false.
- tipo_cambio: a cuánto tomó el dólar, solo si lo dice ("a 400 mil pesos, con el dólar a 1.450").
- condicion_2: true solo si dice que es condición 2, en negro o sin factura.
- comprador: a quién se le vendió, si se dice ("al puerto" es "puerto")."""
_CANTIDAD_GRANO = """
- cantidad y unidad: cuánto grano fue, tal como se dijo, sin convertir: t (toneladas), kg (kilos), qq (quintales) o no_dice."""
_CIERRE_GRANO = """
Los números van como número: "ciento veinte" es 120, "treinta mil" es 30000, "12,5" es 12.5. Lo que no se dice va en null, y los
que son sí o no, en false. No inventes datos ni completes con valores típicos."""

EXTRACTORES["cosecha"] = (
    """\
Extraé los datos de la cosecha de un lote, y a dónde fue el grano, de un mensaje de WhatsApp en español rioplatense ("hoy
cosechamos 100 toneladas de girasol en el lote 3, 60 a la Casa-01 y 40 a la Unión Agrícola").

- lote: el lote que se cosechó, como lo nombra la persona, sin el campo ("lote 3", "el bajo"). Los números, en cifras.
- campo: el campo de ese lote, si lo nombra ("de Isleta").
- grano: el grano ("girasol", "soja"), sin la variedad.""" + _CANTIDAD_GRANO + """ Es el total cosechado;
  si solo dice cuánto fue a cada lugar, null.
- humedad: el porcentaje de humedad del grano.
- partes: a dónde fue el grano, una por lugar. Vacía si no lo dice. Cada silobolsa es una parte: "dos silobolsas de 120
  toneladas" son dos partes de 120. En cada una:
  - destino: silobolsa (lo embolsaron), acopio (lo llevaron a un acopio o a una cooperativa, sin decir que se vendió), vendido
    (salió ya vendido, o en camión al puerto) o no_dice.
  - silobolsa: el nombre o el número de la bolsa, si se dice ("Casa-01", "la 2 de Isleta"). Si dice que fue a la misma
    bolsa, "la misma". Una cantidad de toneladas no es el nombre.
  - silobolsa_nueva: true si dice que es una bolsa nueva o que la armaron o la empezaron ahora.
  - en_la_casa: true si la bolsa queda en la casa o el casco.
  - no_descontar_vacia: true si dice que la bolsa no es suya, que ya la cargó como usada o que no la descuentes del stock.
  - acopio: el nombre del acopio ("Unión Agrícola").
  - cantidad y unidad: cuánto fue a ese lugar, sin convertir. "El resto" va en null. Si dice qué parte del total fue, sin los
    kilos, cantidad es la fracción y unidad es parte: "la mitad a una bolsa y la mitad a otra" son dos partes de 0.5; "un cuarto",
    0.25; "el 30%", 0.3.
  - precio, precio_por, en_pesos, tipo_cambio, condicion_2 y comprador: solo de lo vendido, como sigue.""" + _VENTA + _FECHA + _CIERRE_GRANO + """
Si además te llega el borrador actual, el mensaje es una corrección de ese borrador: devolvé solo lo que la persona cambia, y todo
lo demás como si no se hubiera dicho. "Fueron 95 toneladas" es solo la cantidad, con partes vacía; "fue a la Casa-02", una parte con
esa silobolsa; "fue a 340", una parte con destino no_dice y ese precio.""",
    _objeto({"fecha_dicha": _TEXTO, "lote": _TEXTO, "campo": _TEXTO, "grano": _TEXTO, "cantidad": _NUMERO,
             "unidad": _UNIDAD_GRANO, "humedad": _NUMERO,
             "partes": {"type": "array", "items": _objeto({
                 "destino": {"type": "string", "enum": ["silobolsa", "acopio", "vendido", "no_dice"]},
                 "silobolsa": _TEXTO, "silobolsa_nueva": {"type": "boolean"}, "en_la_casa": {"type": "boolean"},
                 "no_descontar_vacia": {"type": "boolean"},
                 "acopio": _TEXTO, "cantidad": _NUMERO, "unidad": _UNIDAD_GRANO, "precio": _NUMERO, "precio_por": _PRECIO_POR,
                 "en_pesos": {"type": "boolean"}, "tipo_cambio": _NUMERO, "condicion_2": {"type": "boolean"},
                 "comprador": _TEXTO})}}),
)

_SALIDA_GRANO = (
    """\
Extraé los datos de grano que salió de una silobolsa o de un acopio, de un mensaje de WhatsApp en español rioplatense: un envío a un
acopio, una venta, un alquiler que se paga con grano, un consumo o una pérdida, o una silobolsa que quedó vacía.

- silobolsa: de qué silobolsa salió, por el nombre o el número ("Casa-01", "la 2 de Isleta").
- acopio: de qué acopio salió, solo si el grano ya estaba ahí ("vendí lo que tenía en la Unión Agrícola").
- acopio_destino: a qué acopio se mandó ("a la Unión Agrícola").
- grano: el grano, si se dice ("girasol").""" + _CANTIDAD_GRANO + """
- todo: true si dice que fue todo lo que había, sin decir cuánto ("vendí toda la bolsa"). Si dice qué parte
  fue ("vendí la mitad de la bolsa"), false, con cantidad 0.5 y unidad parte.""" + _VENTA + """
- camiones: en cuántos camiones se llevó, si se dice.
- carta_porte y patente: el número de la carta de porte y la patente del camión, si se dicen.
- humedad: el porcentaje de humedad del grano vendido, si se dice.
- motivo: solo si el grano salió sin venderse ni mandarse: consumo (los animales, semilla propia), perdida (se mojó, se pudrió, se
  robaron), merma (se secó o pesó menos) o no_dice.
- campo: en un alquiler, el campo que se paga o el nombre de su dueño ("Sánchez").""" + _FECHA + _CIERRE_GRANO + """
Si además te llega el borrador actual, el mensaje es una corrección de ese borrador: devolvé solo lo que la persona cambia, y todo
lo demás como si no se hubiera dicho.""",
    _objeto({"fecha_dicha": _TEXTO, "silobolsa": _TEXTO, "acopio": _TEXTO, "acopio_destino": _TEXTO, "grano": _TEXTO,
             "cantidad": _NUMERO, "unidad": _UNIDAD_GRANO, "todo": {"type": "boolean"}, "precio": _NUMERO,
             "precio_por": _PRECIO_POR, "en_pesos": {"type": "boolean"}, "tipo_cambio": _NUMERO, "condicion_2": {"type": "boolean"},
             "comprador": _TEXTO, "camiones": {"type": ["integer", "null"]}, "carta_porte": _TEXTO, "patente": _TEXTO,
             "humedad": _NUMERO, "motivo": {"type": "string", "enum": ["consumo", "perdida", "merma", "no_dice"]},
             "campo": _TEXTO}),
)
EXTRACTORES |= dict.fromkeys(("envio", "venta", "alquiler_grano", "ajuste_grano", "silobolsa_vacia"), _SALIDA_GRANO)

_ITEM_COMPRA = _objeto({
    "producto": {"type": "string"},
    "cantidad": {"type": "number"},
    "unidad": {"type": "string", "enum": ["l", "cc", "kg", "g", "t", "bolsa", "unidad", "m"]},
    "precio": {"type": "number"},
    # La unidad del precio, aparte de la de la cantidad («5000 kilos a 30 la tonelada»). Va acá y no en un campo más: los
    # opcionales tienen un tope en la API.
    "precio_por": {"type": "string", "enum": ["l", "cc", "kg", "g", "t", "bolsa", "m", "unidad", "total", "otra"]},
    "categoria": {"type": "string", "enum": ["herbicida", "insecticida", "fungicida", "coadyuvante",
                                             "fertilizante", "semilla", "silobolsa", "repuesto", "otro"]},
    "cultivo": {"type": "string"},
    "kg_por_bolsa": {"type": "number"},
}, opcionales=("cantidad", "unidad", "precio", "precio_por", "categoria", "cultivo", "kg_por_bolsa"))

EXTRACTORES["uso"] = (
    """\
Extraé los datos de lo que se usó del stock (silobolsas vacías, repuestos u otra cosa para el campo) de un mensaje de
WhatsApp en español rioplatense ("se usó 1 silobolsa", "cambié 2 filtros de aceite del John Deere").

- items: cada cosa usada, con producto (como la dice, con la medida, el modelo o para qué máquina si lo dice:
  "silobolsa 9x75", "filtro de aceite John Deere"), la cantidad y su unidad (unidad para lo que se cuenta de a uno, m
  para metros, l, cc, kg, g o t). "Un filtro" o "una silobolsa" es cantidad 1. Lista vacía si no se nombra nada.
- items_quitar: solo en una corrección, lo que la persona dice que no usó. Lista vacía si no.

Dentro de items, un dato que no se dice no se escribe (se omite); no va en null.""" + _FECHA + _NUMEROS + _CORRECCION + """
En una corrección, en items va solo lo que cambia, con lo que cambia.""",
    _objeto({
        "items": {"type": "array", "items": _objeto({
            "producto": {"type": "string"},
            "cantidad": {"type": "number"},
            "unidad": {"type": "string", "enum": ["l", "cc", "kg", "g", "t", "unidad", "m"]},
        }, opcionales=("cantidad", "unidad"))},
        "fecha_dicha": _TEXTO,
        "items_quitar": {"type": "array", "items": {"type": "string"}},
    }),
)


EXTRACTORES["compra"] = (
    """\
Extraé los datos de una compra de productos o insumos (herbicidas, insecticidas, fungicidas, coadyuvantes,
fertilizantes, semillas, silobolsas, repuestos u otra cosa para el campo) de un mensaje de WhatsApp en español
rioplatense ("compré 200 litros de glifosato a 4,5 dólares el litro"). El gasoil no es una compra de productos.

- items: cada producto comprado, con producto (el nombre como lo dice, con la concentración si la dice:
  "glifosato 66"), la cantidad y su unidad (l, cc, kg, g, t para toneladas, bolsa, m para metros, o unidad para lo que
  se cuenta de a uno: "20 silobolsas", "2 filtros"), y el precio si se dice, con precio y precio_por.
  unidad es solo la de la cantidad y precio_por la del precio, que puede ser otra: "5000 kilos a 30 la tonelada" es
  cantidad 5000, unidad kg, precio 30, precio_por t; "5 toneladas a 0,03 el kilo" es unidad t, precio_por kg. Los números
  van como se dicen, sin convertir. Si la cantidad se dice sin unidad ("compré 5 de urea a 30 la tonelada"), unidad se omite.
  precio_por: l, cc, kg, g, t, bolsa o m si dice por cuál es ("el litro", "la tonelada", "por bolsa"); "unidad" si es cada
  uno o si no dice por qué es ("200 litros a 4,5"); "total" si es lo que costó todo ese producto; "otra" si es por algo
  que no está en la lista ("el quintal", "el bidón", "los 100 kilos").
  Además, la categoría del producto si se dice o si el nombre la deja clara ("glifosato" es herbicida, "urea" es
  fertilizante), o se omite; en semillas, el cultivo ("soja", "maíz") y los kg por bolsa si se dicen. "silobolsa" son
  las bolsas para guardar grano; "repuesto", los filtros, las correas, las cubiertas o lo que la persona llame
  repuesto; "otro", lo demás (arena, un paragolpes, postes, caño). Lista vacía si no se nombra ningún producto.
- moneda: ARS si dice pesos, USD si dice dólares, null si no dice. Una sola para toda la compra.
- iva: "incluido" si dice que los precios son con IVA, "aparte" si dice que son más IVA o sin IVA. null si no nombra el IVA.
  Los precios van como los dice, sin hacer la cuenta.
- proveedor: a quién o dónde se compró, si lo dice ("en la cooperativa", "a Agro Sur"). null si no.
- items_quitar: solo en una corrección, los productos que la persona dice que no compró. Lista vacía si no.

Dentro de items, un dato que no se dice no se escribe (se omite); no va en null.""" + _FECHA + _NUMEROS + _CORRECCION + """
En una corrección, en items va solo el producto que cambia, con lo que cambia.""",
    _objeto({
        "items": {"type": "array", "items": _ITEM_COMPRA},
        "moneda": _MONEDA, "iva": _IVA, "proveedor": _TEXTO, "fecha_dicha": _TEXTO,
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


# Elegir a qué carga se refiere la persona (decisiones del 17/12/2026) ------------------------------------------------

ELEGIR_PENDIENTES = """\
Sos parte del bot de Mi Campo, un sistema de gestión agropecuaria de Argentina. El bot le mostró a la persona varias
cargas numeradas para que las confirme juntas (te llega la lista). Te llega su respuesta (escrita o transcripta de un
audio, en español rioplatense). Decidí qué quiere:
- accion:
  - "confirmar": están bien, que las cargue ("sí", "dale, todas", "cargalas").
  - "cancelar": no quiere cargar ninguna ("cancelá todo", "no cargues nada").
  - "corregir": cambia algún dato de una o más cargas ("la 2 fueron 5 mm", "el disco fue el 15 de septiembre",
    "la lluvia del lunes eran 30"). En cargas, el número de cada carga que cambia.
  - "quitar": no quiere cargar una o algunas, pero sí las demás ("la 3 no", "sacá la lluvia de ayer"). En cargas,
    los números de las que saca.
  - "otra_cosa": no responde a la lista: es otra carga distinta o una consulta.
  - "no_se_entiende": no se entiende qué quiere.
- cargas: los números de la lista a los que se refiere (lista vacía si no se refiere a ninguna en particular). Si
  describe la carga en vez de dar el número ("la de Paraquat", "la lluvia de ayer"), poné el número de esa. Si no
  podés saber cuál es, dejala vacía."""

ELEGIR_CARGADAS = """\
Sos parte del bot de Mi Campo, un sistema de gestión agropecuaria de Argentina. La persona quiere cambiar o borrar
algo que ya está cargado. Te llega la lista numerada de sus cargas de los últimos días por el bot y, después, otras
labores que puede estar nombrando (cada parte, de la más nueva a la más vieja), y
su mensaje (escrito o transcripto de un audio, en español rioplatense). Decidí:
- accion:
  - "corregir": quiere cambiar datos de una carga ("fue con dron", "eran 30 mm", "fueron 40 ha", y en una orden, "que sean 2
    tachadas de 55").
    También si pide anularla y cargarla de nuevo con otro dato ("anulá la siembra del lote 3 y cargala con otra semilla").
  - "anular": quiere borrarla o anularla ("borrá la otra", "cargaste dos veces, sacá una", "anulá la compra").
  - "no_se_sabe": no se entiende qué quiere hacer.
- cargas: el número de la carga de la lista a la que se refiere. Buscala en toda la lista por lo que nombra: la labor,
  el lote, el campo, el día. "Corregir la siembra del lote 2 de Rivas" es la siembra que figura en ese lote, aunque haya
  cargas más nuevas; "la última siembra" es la siembra más nueva. Si pueden ser varias, poné los números de todas esas.
  Usá lo que dice y la charla reciente:
  "la de recién" es la más nueva; si dice que una quedó repetida y que se quede la que tiene algo ("la del dron"),
  la que hay que anular es la otra. Lista vacía si no podés saber cuál es."""

ESQUEMA_ELEGIR_PENDIENTES = {
    "type": "object",
    "properties": {
        "accion": {"type": "string", "enum": ["confirmar", "cancelar", "corregir", "quitar", "otra_cosa",
                                              "no_se_entiende"]},
        "cargas": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["accion", "cargas"],
    "additionalProperties": False,
}

ESQUEMA_ELEGIR_CARGADAS = {
    "type": "object",
    "properties": {
        "accion": {"type": "string", "enum": ["corregir", "anular", "no_se_sabe"]},
        "cargas": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["accion", "cargas"],
    "additionalProperties": False,
}
