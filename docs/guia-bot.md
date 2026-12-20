# Guía del bot de WhatsApp: uso y prueba

Documento vivo. Se actualiza cada vez que se prueba el bot o se corrige algo. Al final está el registro de lo que falló y en qué quedó.

Última actualización: 17/12/2026 (análisis de repreguntas: se cita lo que no se entiende, la lista se achica y la confirmación invita a corregir directo).

## Cómo se usa

- Se le manda un **audio o un texto** al número del bot. El número tiene que estar dado de alta en un establecimiento.
- Un mensaje puede traer **varias cargas** ("llovieron 20 mm y fumigamos el lote 3 con glifosato"). El bot las confirma **de a una** ("Carga 1 de 2").
- Antes de guardar, el bot **siempre muestra lo que entendió y pide confirmación**, con tres botones: **Sí**, **Corregir**, **Cancelar**. Nada se guarda sin el "Sí".
- Para corregir no hace falta el botón: la confirmación termina con "Si algo está mal, decime qué cambia" y alcanza con decir el dato ("fueron 40 ha", "era el lote 5").
- Si falta un dato o algo no coincide con la base (un lote, un producto), **pregunta solo eso**. Se contesta con lo que falta, sin repetir todo.
- Las respuestas a una lista se pueden dar con el **número** ("2"), **en palabras** ("la segunda"), con el **nombre** ("el del molino") o describiéndola ("el de 66", "el más fuerte"). En la misma respuesta se puede agregar otro dato: "el de 66, pero lo pagué 4 dólares".
- Si la respuesta descarta opciones pero no alcanza para elegir una ("Glifosato" entre tres glifosatos y un glufosinato), el bot **achica la lista**: "Entendí «Glifosato», pero hay 3 que coinciden. ¿Cuál?", numerada de nuevo desde 1. "Ninguno, crearlo nuevo" sigue al final.
- El bot interpreta cada respuesta sabiendo qué preguntó, aunque el audio se haya transcripto con palabras cambiadas o en otro orden.
- Para no seguir con una carga alcanza con decirlo como salga ("olvidate", "dejá, la cargo después"): la cancela.
- Lo que no entiende lo **cita** ("No entendí «uh, no sé»."): así se ve qué escuchó, por ejemplo si el audio se transcribió mal.
- Si no entiende dos respuestas seguidas, no repite la pregunta: manda lo que tiene, lo que le falta y el botón Cancelar (o cargarla desde el panel).
- La **fecha** sale de lo que se dice ("ayer", "el martes", "el 3"). Si no se dice, vale el día del mensaje.
- Una pregunta sin responder **vence a los 30 minutos** y la carga no se guarda (el bot avisa).
- "**¿Qué puedo cargar?**" o "**ayuda**": responde con la lista de lo que hace y ejemplos.
- Para anular lo último que se cargó: **"deshacer"** o **"anulá la última"**. Muestra la carga y pide "Sí".

## Qué puede cargar

| Carga | Ejemplo | Qué pregunta si falta |
|---|---|---|
| Lluvia | "Llovieron 27 mm ayer" | los mm |
| Labor | "Ayer fumigamos el lote 3 con mosquito, 2 litros de glifosato 66 por hectárea" | lote, tipo de labor, hectáreas (o "todo el lote"), dosis de cada producto, si fue contratada |
| Compra de productos | "Compré 200 litros de glifosato 66 a 4,5 dólares el litro en la cooperativa" | cantidad y unidad, producto si hay varios parecidos |
| Gasoil | "Trajeron 5000 litros de gasoil a 2050 pesos el litro" | litros; el precio, solo si nunca se cargó gasoil |

**Labores que entiende:** siembra (con cultivo y semilla), pulverización (mosquito, dron o avión; también la entiende como "aplicación" o "fumigación": "aplicamos", "fumigamos", "pulverizamos"), fertilización, carpidor, disco, rastra de cadena, rolo picador, carpida a mano y "otra" (con descripción).

**Distancia entre surcos (solo en la siembra, opcional):** si se dice ("sembramos soja en el lote 3, a 52"), el bot la anota en cm y la muestra en la confirmación ("a 52 cm entre surcos"). Si no se dice, no la pregunta. Se corrige como cualquier dato ("era a 38") y se puede sacar ("sacá la distancia"). Va de 15 a 100 cm: si lo dicho está fuera de eso, pregunta; con "no sé", la siembra va sin el dato. En otra labor no se anota, y la confirmación lo avisa.

**Carpida a mano y "otra" (desde el 17/12):**
- La carpida a mano se costea como las demás labores por ha: con el precio por ha de referencia de la carpida, vigente a la fecha de la labor, o con el costo que diga la persona ("nos salió 10 dólares la hectárea", "120 mil pesos en total"). No hace falta decir que fue contratada.
- "Otra" se costea solo con el costo que diga la persona. Sin costo, queda con costo incompleto.
- El bot **no calcula con temporales**. Si alguien dice "3 temporales 2 días a 15 mil", no multiplica nada: usa el precio por ha de referencia y lo aclara en la confirmación ("Temporales: no calculo con eso; va el precio por ha de referencia de la carpida. Si sabés cuánto costó, decímelo."). Si no hay precio de referencia (o es "otra"), pregunta cuánto costó; con "no sé", la labor queda con costo incompleto.
- Ya no se carga "personal propio". Una carpida hecha por la gente propia va con el precio de referencia o con costo 0, si así se dice.

**Productos:**
- Se pueden nombrar por marca o por nombre corto. Si hay varios parecidos, manda una lista numerada con el precio de cada uno.
- Una marca registrada como alias se muestra como equivalencia: "Roundup (equivale a Glifosato 66%)". "Roundup" a secas es el líquido; "Roundup Control Max", el Glifosato 79% granulado (18/12).
- Un apodo que vale para dos productos ("cleto", "flumi", "imazeta", "fosfato") no elige solo: el bot lista los dos. Con el número ("cleto 36") va directo.
- Si no encuentra el producto pero hay alguno que suena igual, **pregunta antes de crearlo**: si es uno solo, "¿Es Karate (Lambdacialotrina 25%)?", y se contesta "Sí", o "No" para crearlo nuevo; si son varios, una lista ("randap" ofrece el Roundup líquido, Glifosato 66%, y el granulado, 79%). Vale en labores y compras.
- Al corregir una labor, **una cantidad sin decir el producto** ("150 litros en total") va al único producto de la labor; si hay varios, el bot pregunta de cuál es con una lista numerada.
- Si el producto no está en la lista, se elige **"Ninguno, crearlo nuevo"** y el bot lo agrega al catálogo.
- Si la unidad dicha no es la del producto (litros contra kilos), pregunta una vez en la unidad del producto.

**Precios (desde el 13/12):**
- **Compra con precio:** usa ese precio, y el precio de referencia del producto pasa a ser ese. Quien ve costos lo ve en la confirmación ("pasa de US$ 4 a US$ 4,5").
- **Compra sin precio:** usa el precio de referencia y lo muestra en la confirmación, para corregirlo antes del "Sí".
- Los costos ya cargados no cambian.
- **Gasoil sin precio:** usa el último precio por litro cargado (por fecha de la compra, sin las anuladas). Quien ve costos lo ve en la confirmación ("$ 2.000 el litro, el último cargado (del miércoles 2/12/2026)") y lo corrige con "Corregir"; el encargado sin costos ve "Precio: el último que se cargó.". Si nunca se cargó gasoil, pregunta el precio.
- El encargado sin permiso de costos no ve precios.

## Consultas

- **Lluvias:** "¿Cuánto llovió este mes?", "¿cuánto llovió en octubre?", "los últimos 10 días".
- **Stock de un producto:** "¿Qué stock hay de glifosato?", "¿cuánto Roundup queda?". Si lo dicho es el comienzo del nombre o de un alias de algunos productos ("glifo"), solo esos: no los que se parecen por las letras (Glufosinato). Lo mismo en las cargas. Lo ven el dueño y el encargado, sin importes (RB-18). Si el producto se nombra por una marca, la respuesta dice la equivalencia ("Roundup (equivale a Glifosato 79%)"). Si hay varios parecidos, los lista numerados con su stock y espera la elección: "2", "el dos", "el 79" o el nombre ("Glifosato 79%") responde con ese, sin preguntar de nuevo. La lista no bloquea: si lo que sigue es otra consulta o una carga, se atiende normal, y vence a los 30 minutos, igual que la de los lotes. Si hay una carga esperando el "Sí", la lista va sin números y pide el nombre completo. Si no hay ninguno, lo dice.
- **Repuestos por máquina o modelo (HU-12):** "¿Qué repuestos hay para el John Deere?", "¿cuántos filtros de aceite tengo?". Lista hasta 10 con su modelo y su stock.
- **Stock negativo (RB-32):** se informa tal cual ("-10 l") y se avisa que conviene revisarlo.
- **Gasoil:** "¿Cuándo se cargó gasoil?", "¿cuánto gasoil se cargó este año?", "en octubre". Suma las cargas del período (sin período, el último año) y lista las 5 más recientes con fecha y litros. El gasto en dólares, solo para quien ve costos (RB-18). No se lleva stock (decisión del 4/12/2026, RN-15): a "¿cuánto gasoil queda?" responde eso y sugiere qué preguntar.
- **Lotes y campos (historial):** "¿Cuándo arrancó la siembra en el lote 3?" (la primera de esa labor en el ciclo abierto), "¿cuándo se fumigó en La Loma?" (las 3 últimas, con fecha y productos), "¿qué se hizo en el lote 5 este mes?" (labores, desmontes y las lluvias del establecimiento; sin período, los últimos 30 días). Un nombre suelto se busca primero como campo y después como lote. "El lote del molino de la casa" se entiende como el Lote molino del Campo Casa (sin artículos ni "campo"/"estancia"). "¿Qué se hizo esta semana en el campo?", "en el establecimiento" o sin nombrar un lugar: todo el establecimiento, con el campo de cada lote. Si el lote es ambiguo, no existe o no se nombra ("este lote"), el bot lista los lotes numerados (hasta 10) y, si el mensaje siguiente elige uno ("2", "el de La Loma", "el Lote molino del Campo Casa"), responde la misma consulta con ese lote, sin repetirla (pedido del 15/12/2026). No bloquea: si el mensaje siguiente es otra cosa, sigue su camino. La elección por nombre vale con mensajes de hasta 6 palabras (una carga que nombra un lote no se toma como elección) y vence a los 30 minutos. Si hay una carga esperando confirmación, no se queda esperando la elección: pide la consulta completa, como antes. Sin importes para nadie (los costos son la consulta de gasto).
- **Gasto por lote, campaña, establecimiento y período:** "¿Cuánto se va gastando en el lote 3?", "¿cuánto se gastó en el lote 3 el año pasado?", "¿cuánto llevo gastado en la campaña de soja 26/27?", "¿cuánto me costó el maíz?". Solo el dueño o el encargado con costos habilitados; si no, responde que no tiene permiso (HU-08).
  - El gasto es el de producción: servicio e insumos de las labores, con el costo guardado al cargarlas (RN-10), y el embolsado. Las anuladas no cuentan. Da el total, por ha limpia, por labor y cuánto es de insumos y cuánto de servicios.
  - Un lote sin campaña: su ciclo en curso o, si no tiene, el último cerrado. "El año pasado" es la campaña anterior; "este año", la actual (año agrícola de mayo a abril). Un campo: el ciclo de cada lote, con el total solo si todos son del mismo grano y campaña.
  - Un cultivo sin lote: la campaña de ese grano (sin año, la actual), por lote y en total.
  - Sin lote ni cultivo ("costos totales del establecimiento esta campaña", "la campaña 26/27"): el gasto del establecimiento en el año agrícola, con cada grano por separado, los lotes en preparación, el gasoil y los desmontes. Acá el gasoil y los desmontes sí suman, porque es el gasto del establecimiento. El costo por ha es sobre las ha sembradas (pedido del 15/12/2026).
  - Con un período ("los costos de este mes del lote molino", "¿cuánto gasté en noviembre?"): lo cargado entre esas fechas. De un lote, sus labores (el desmonte aparte); del establecimiento, también el gasoil y los desmontes.
  - Comparar ("comparame el lote 3 con el año pasado", "¿gasté más que en la 25/26?"): un lote, un grano o el establecimiento, en dos campañas, con la diferencia por ha y por labor. Si no queda claro con qué campaña, lo pide; no adivina.
  - Cada línea lleva el costo por ha. Si hay labores con el costo incompleto, suma lo que tienen, avisa que el total puede ser mayor y dice qué le falta a cada una ("falta el precio de Randap", "falta el valor de referencia de Disco"), hasta 5.
  - El desmonte es gasto del establecimiento (RN-18): lo menciona aparte ("no suma al lote"). El gasoil y las compras tampoco suman: las compras cuentan cuando el producto se aplica.
  - Lote ambiguo, inexistente o "este lote": igual que en el historial, lista los lotes numerados para elegir.
- **Lista de lotes:** "pasame los lotes con soja", "¿qué lotes están en preparación?", "¿qué lotes no tienen nada?", "los lotes de La Loma". Con su campo, estado y ha; hasta 25.
- **Lista de productos:** "mandame los productos que tenés", "¿qué herbicidas tengo?". Con su stock, sin precios (la ven dueño y encargado); hasta 20, sin los repuestos.
- **Quién cargó algo (RF-38):** "¿quién cargó la pulverización de hoy del lote frente?", "¿quién anotó la lluvia de ayer?". Quién, desde dónde (bot o panel) y cuándo; sin período, los últimos 60 días. **Solo el dueño** (pedido del 15/12/2026): al encargado le responde que eso lo ve solo el dueño.
- **Charla reciente:** el modelo recibe los campos con sus lotes, los cultivos, la fecha y los últimos mensajes de la misma persona (30 minutos, hasta 6), para entender lo que sigue a una pregunta ("¿y en el lote 5?", "el lote molino del campo Casa"). Los números siempre los calcula el sistema (RB-17).
- **Respuestas durante una confirmación:** "sisi cargalo", "eh, sí, sí, Carlos" o "no no, dejalo" se entienden. Si llega otra carga, queda anotada para después de la que se está confirmando; si llega una consulta, se responde y se recuerda la pregunta pendiente.
- **Formato:** en WhatsApp las respuestas llevan negritas en los rótulos y como mucho dos emojis (✅ lo cargado, uno del tema y ⚠️ en el aviso). El texto que queda en la base es el liso.
- Cualquier otra consulta (compras, ventas, márgenes) **todavía no**: responde que no está disponible y dice qué sí se puede preguntar.

## Qué no hace todavía

- Cosechas, envíos y ventas de grano: avisa y guarda el mensaje para el piloto 2, también si vienen en el mismo audio que otra carga (quedan anotadas en `omitidas` del borrador). Una cosecha nunca se carga como labor "otra".
- Cambiar el precio de referencia por el bot: se hace desde el panel.
- Charla o preguntas generales (el pronóstico, consejos): no conversa (RB-27).
- Deshacer algo que no sea la última carga propia: desde el panel.
- Mensajes que llegan más de 30 minutos después de mandados (por ejemplo, sin señal): los descarta sin responder.
- Límite: 50 mensajes por persona por día.
- Audios de más de 3 minutos (o de más de 25 MB): los guarda pero no los transcribe, y pide que se manden en partes o por escrito.

## Cómo probar

1. Probar cada tipo de carga con un audio natural, como se hablaría en el campo, no dictado.
2. Probar errores a propósito: un lote mal nombrado, un producto por marca, una unidad equivocada, una corrección ("no, fueron 30").
3. Si se traba o responde algo raro, anotar la hora y el texto en el registro de abajo. Con eso se busca la conversación completa en la base (`mensaje_bot` y `evento_bot`).
4. **¿Transcripción o backend?** Si el texto transcripto ya está mal (palabras cambiadas), es la transcripción. Si el texto está bien y el bot no lo entendió, es el backend o el modelo.

## Registro de pruebas

| Fecha | Qué se dijo | Qué pasó | Estado |
|---|---|---|---|
| 13/12 | "glifo" en una labor, después el nombre completo o el número de la opción | Repetía la lista sin aceptar la respuesta | Corregido (#36) |
| 13/12 | "lote del molino" | No lo encontraba; había que elegirlo de la lista | Corregido (#36) |
| 13/12 | "Roundup … 2,5 litros por hectárea" | Lo tomaba como Glifosato 79% (en kg) y bloqueaba la carga | Corregido (#38): muestra la equivalencia y pregunta la dosis en kilos. Desde el 18/12, "Roundup" a secas es el Glifosato 66%, en litros |
| 13/12 | "No te dije glifosato, te dije Roundup" | Volvía a proponer el mismo producto y perdía la dosis | Corregido (#37) |
| 13/12 | "lote Sánchez 1" | No encontraba el lote con el campo en el nombre | Corregido (#37) |
| 13/12 | "Glifosato 66, pero cambiar el precio, lo compré a 4 dólares" (en una labor) | No lo tomó; quedó en la lista | Corregido (intérprete en contexto): toma la opción y el precio |
| 14/12 | "¿Qué labores puedo cargar?" | Lo tomó como consulta y respondió que no está disponible | Corregido: responde la ayuda fija |
| 15/12 | "¿Cuánto stock de glifosato me queda?" | Respondía que no está disponible | Corregido (B1): responde el stock |
| 13/12 | "Resumen de los lotes y sus costos acumulados" | Respondió que no está disponible | Esperado: consultas más allá de la lluvia, en la etapa de pruebas |

## Casos de prueba de la carpida a mano y "otra" (decisión del 17/12)

Automáticos en `backend/tests/bot/test_labor_bot.py`. Para probar a mano: un establecimiento con el precio por ha de la carpida cargado (Valores de referencia) y otro sin él.

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "Carpimos a mano el lote 1, 20 ha, 3 temporales 2 días a 15000 pesos" (con precio de referencia) | Confirmación con "Temporales: no calculo con eso; va el precio por ha de referencia de la carpida. Si sabés cuánto costó, decímelo." Quien ve costos ve "servicio US$ … (valor de referencia)". No aparece ningún cálculo con 3 × 2 × 15.000 |
| 2 | Lo mismo, sin precio de referencia de la carpida | "No calculo el costo con los temporales. ¿Cuánto costó? … Si no sabés, decime «no sé» y queda con costo incompleto." |
| 3 | Responder "120 mil pesos en total" | Confirmación con "Costo: $ 120.000 en total."; se guarda en US$ con el tipo de cambio actual |
| 4 | Responder "no sé" (o "ni idea") | Confirmación con el aviso "No hay precio de referencia para Carpida manual: la labor queda con costo incompleto hasta que se cargue." |
| 5 | "Carpimos a mano el lote 1, 20 ha" (sin temporales, sin precio) | No pregunta nada: confirma con el aviso de costo incompleto |
| 6 | "Carpimos a mano el lote 1, 20 ha, nos salió 10 dólares la hectárea" | Toma el costo dicho sin preguntar si fue contratada |
| 7 | "Otra labor en el lote 1, 5 ha, juntar palos, 2 temporales un día" | Pregunta cuánto costó |
| 8 | "Hicimos otra labor en el lote 1" y "arreglo de alambrado" | Confirma con "Qué se hizo: …" y el aviso "falta el costo de lo que se hizo" |
| 9 | Desde el encargado sin costos | Nunca ve importes calculados; sí el costo que él mismo dijo |
| 10 | Cargar después el precio por ha de la carpida en el panel | Las carpidas que quedaron sin costo lo toman solas; las que ya tenían costo no cambian (RN-10) |

## Casos de prueba de las consultas de stock (B1)

Automáticos en `backend/tests/bot/test_consulta_stock.py`; para probar a mano por WhatsApp con un producto con stock cargado:

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "¿Qué stock hay de glifosato?" (un solo glifosato, 120 l) | "Stock de Glifosato 66%: 120 l." |
| 2 | Lo mismo, desde el número del encargado (con o sin costos habilitados) | La misma respuesta, sin importes |
| 3 | Un producto sin movimientos o con el stock en cero | "…: 0 l." |
| 4 | "¿Cuánto Roundup queda?" (marca que es alias de un producto del catálogo) | "Stock de Roundup (equivale a …): 25 kg." |
| 5 | Producto en negativo | "…: -10 l. Está en negativo: conviene revisarlo (puede faltar cargar una compra)." |
| 6 | Dos glifosatos (66% y 79%) | Los lista numerados con su stock y termina con "¿Cuál? Respondé con el número o el nombre." |
| 7 | Un producto que no existe, o que solo está en el catálogo | "No encontré «…» entre tus productos." |
| 8 | "¿Cuánto stock tengo?" (sin producto) | Pide el producto con un ejemplo |
| 9 | "¿Cuánto gasoil queda?" | Explica que el gasoil no se lleva como stock y qué se puede preguntar |
| 10 | "¿Qué repuestos hay para el John Deere?" | Lista los repuestos de ese modelo con su stock; no mezcla otras máquinas |
| 11 | Un repuesto en negativo | Lo marca "(en negativo, revisalo)" |
| 12 | Desde otro establecimiento | No aparece nada del primero (RNF-16) |
| 13 | Comparar con la pantalla de productos | El mismo número que `GET /api/productos` |

Elegir de la lista (tarea 9, con los dos glifosatos del caso 6):

| # | Se dice después de la lista | Resultado esperado |
|---|---|---|
| 14 | "2", "el dos" o "la segunda" | "Stock de Glifosato 79%: 5 kg." (sin volver a llamar al modelo) |
| 15 | "Glifosato 79%" o "el 79" | Lo mismo |
| 16 | "1" o "el de 66" | "Stock de Glifosato 66%: 120 l." |
| 17 | "¿Cuánto llovió este mes?" o "llovieron 20 mm" | Se responde la consulta o se arma la carga, como siempre: la lista no bloquea |
| 18 | "el 3" (no hay tercera opción) | No elige nada: sigue como un mensaje cualquiera |
| 19 | "1" y después "2" | El "2" ya no elige: la elección vale una sola vez |
| 20 | "2" después de 30 minutos | No elige: la lista venció |
| 21 | Desde el número del encargado (con o sin costos habilitados) | La lista y la elección iguales, sin importes |
| 22 | "¿Qué stock hay de glifosato?" con una carga esperando el "Sí" | La lista sin números, pide el nombre completo y vuelve a la carga pendiente |
| 23 | "2" desde otro establecimiento, después de la lista de este | No elige nada (RNF-16) |

## Casos de prueba de las consultas de gasoil

Automáticos en `backend/tests/bot/test_consulta_gasoil.py`:

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "¿Cuánto gasoil se cargó este año?" | Total de litros, cantidad de cargas, las 5 más recientes y, para quien ve costos, "Gasto: US$ …" |
| 2 | "¿Cuándo se cargó gasoil?" (sin período) | Lo mismo para el último año, con el año en las fechas del rango |
| 3 | "¿Cuánto gasoil se cargó en octubre?" (una carga) | "…: 5.000 l en 1 carga, el 1/10." |
| 4 | Un período sin cargas | "No hay cargas de gasoil …" |
| 5 | Más de 5 cargas | Las 5 más recientes "y N más" |
| 6 | Una carga anulada | No cuenta |
| 7 | Encargado sin costos | Fechas y litros, sin el gasto; con costos habilitados, con el gasto |
| 8 | Desde otro establecimiento | No ve nada del primero (RNF-16) |
| 9 | Comparar con la pantalla de gasoil | Los mismos litros y el mismo total que `GET /api/combustible` |

## Casos de prueba de las consultas por lote (B2)

Automáticos en `backend/tests/bot/test_consulta_lote.py` (campos La Loma, con Lote 3, Lote 5 y Sánchez, y Gutiérrez, con Lote 3):

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "¿Cuándo arrancó la siembra en el lote 3 de La Loma?" | "La siembra en el Lote 3 (La Loma) arrancó el domingo 15/11/2026 (ciclo Soja 2026/27)." |
| 2 | "¿Cuándo se fumigó en La Loma?" | Las últimas pulverizaciones de los lotes de La Loma, con lote, equipo, ha y productos con su dosis; nada de Gutiérrez |
| 3 | "¿Qué se hizo en el lote 5 este mes?" | Labores, desmontes y las lluvias del establecimiento ("en el establecimiento") del período |
| 4 | "¿Cuándo se fumigó en el lote de Gutiérrez?" (hay un campo Gutiérrez) | Las pulverizaciones de los lotes de Gutiérrez |
| 5 | "¿Qué se hizo en Sánchez?" (no hay campo Sánchez, sí un lote) | El historial de ese lote |
| 6 | "¿Qué se hizo en el lote 3?" (hay dos) | Lista los dos numerados con su campo; "2" o "el de La Loma" responde la consulta con ese lote |
| 7 | "¿Qué se hizo en este lote?" | Lista los lotes numerados para elegir (con un solo lote en el establecimiento, responde de ese) |
| 8 | Un lote que no existe | "No encontré «…» entre tus lotes ni tus campos. ¿Es alguno de estos?" y los lotes numerados |
| 9 | "¿Cuándo arrancó la siembra?" en un lote sin siembra en el ciclo abierto | "No hay siembra cargada en el ciclo abierto del …" |
| 10 | Una labor anulada | No aparece |
| 11 | Encargado, con o sin costos | La misma respuesta que el dueño, sin importes |
| 12 | Desde otro establecimiento | No encuentra los lotes del primero (RNF-16) |
| 13 | Comparar con el historial del lote en el panel | Las mismas cargas y fechas que `GET /api/lotes/{id}/historial` |

Automáticos en `backend/tests/bot/test_consulta_gasto.py` (La Loma: Lote 1 con Soja 2025/26 cerrada, un desmonte y Soja 2026/27; Lote 2 con Soja 2026/27; Lote 3 con Maíz 2026/27):

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "¿Cuánto se va gastando en el lote 1?" | Total del ciclo en curso, por ha, por labor, insumos y servicios; aviso de la labor con costo incompleto; el desmonte aparte, sin sumar |
| 2 | "¿Cuánto se gastó en el lote 1 el año pasado?" | La Soja 2025/26 (cerrada), con el embolsado |
| 3 | El lote 1 sin ciclo en curso | El último ciclo cerrado |
| 4 | "¿Cuánto se gastó en La Loma?" | Cada lote con su ciclo; sin total, porque hay soja y maíz, y un ejemplo para preguntar por campaña |
| 5 | "¿Cuánto llevo gastado en la campaña de soja 26/27?" | Total de los lotes de soja, por lote y por labor; el maíz no entra |
| 6 | "¿Cuánto llevo gastado en el maíz?" | La campaña actual de maíz |
| 7 | "¿Cuánto gasté en la campaña 26/27?" | El gasto del establecimiento en la 2026/27: cada grano, los desmontes y el gasoil, con el costo por ha sobre las ha sembradas |
| 8 | "Pasame los costos de noviembre del lote 1" | Lo cargado del 1/11 al 30/11 en el lote, por labor, con lo que le falta a la incompleta |
| 9 | "Comparame el lote 1 con el año pasado" | Soja 2026/27 contra Soja 2025/26: total, por ha, la diferencia y cada labor por ha |
| 10 | "Comparame el maíz con el año pasado" sin maíz 2025/26 | "No hay lotes con Maíz 2025/26 para comparar." |
| 11 | Encargado sin costos: establecimiento, período o comparación | Que no tiene permiso (HU-08) |

Automáticos en `backend/tests/bot/test_consulta_listas.py` y `test_lugares_bot.py`:

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "Pasame la lista de lotes en preparación" | Los lotes en preparación con su campo y ha, y el total |
| 2 | "Los lotes con soja" | Solo los que tienen un ciclo de soja abierto |
| 3 | "Mandame los productos que tenés" | Los productos con su stock, sin precios; el stock negativo marcado para revisar |
| 4 | "¿Quién cargó la pulverización de hoy del lote frente?" (dueño) | Quién, desde el bot o el panel, y a qué hora |
| 5 | Lo mismo, el encargado | "Quién cargó cada cosa lo ve solo el dueño." |
| 6 | "¿Qué se hizo en el lote del molino de la casa?" | El Lote molino del Campo Casa |
| 8 | "¿Cuánto gasté en el arroz?" | "No conozco el cultivo «arroz»." y la lista |
| 9 | "¿Cuánto se gastó en este lote?" o lote ambiguo | Pide el lote o la campaña, con ejemplos |
| 10 | Encargado sin costos | "No tenés permiso para ver costos. Pedile al dueño que te los habilite." |
| 11 | Encargado con costos | La misma respuesta que el dueño |
| 12 | Desde otro establecimiento | No ve los números del primero (RNF-16) |
| 13 | Comparar con el panel | Los mismos números que `GET /api/lotes/{id}/gasto` y `GET /api/campanas/gasto` (HU-07) |

## Repreguntas (análisis del 17/12)

Análisis de solo lectura de `mensaje_bot` y `evento_bot` desde el 4/12 (el primer mensaje es del 5/12). **La muestra es chica y casi todo son pruebas del equipo**: un usuario, un establecimiento, 17 conversaciones de carga y 26 consultas. Muchas pruebas fueron a propósito (corregir los mm, elegir un producto raro), y el bot cambió en el medio (#36 a #38 el 13/12, intérprete el 14/12, consultas por lote y gasto el 15/12). Lo que pasó una sola vez es una pista, no una conclusión. Lo decidido y hecho está en «Estado al 17/12», debajo de la tabla.

**Cargas, en números:** 4 se confirmaron con el primer "Sí", 4 con una respuesta y el "Sí", 5 necesitaron más de dos idas y vueltas, 3 vencieron sin cargarse (las tres, labores con producto) y 1 se canceló (prueba del botón).

Ordenadas de mayor a menor beneficio:

| # | Repregunta | Veces | Por qué pasa | Propuesta | Riesgo |
|---|---|---|---|---|---|
| 1 | Consulta de costos: "lote del molino de la casa" → «No encontré…». La persona contesta solo "el Lote molino del Campo Casa" y el bot lo toma como fuera de tema: tiene que repetir la pregunta entera. | 2 (15/12), 4 mensajes de más | Búsqueda de lote (`Labor._buscar_lote`, la usan cargas y consultas): no saca el "la" de un campo nombrado sin la palabra "campo" ("la casa") ni el "de la" que queda al separar el campo del lote. Además, la consulta no guarda estado: la respuesta suelta no se une a la pregunta anterior. | a) Normalizar esos artículos y conectores (sirve también para las cargas). b) Que una respuesta suelta, pocos minutos después de una consulta que pidió el lote, complete esa consulta. | a) Bajo, con tests de la búsqueda. b) Medio: suma estado a las consultas (RB-17); lo decide el equipo. |
| 2 | Un audio con una carga nueva llega mientras hay una confirmación pendiente ("arrancó la siembra en el lote 1…" con un gasoil sin confirmar): se toma como respuesta, "No te entendí" y la carga se pierde. Hubo que mandarla de nuevo. En la misma ráfaga, un "Sí" quedó rechazado ("sin carga pendiente") aunque había una pendiente. | 1 (15/12) | El texto que llega en espera se interpreta siempre como respuesta. El "Sí" rechazado parece una carrera entre dos mensajes procesados casi juntos. | Que el intérprete marque "carga nueva" y el mensaje se encole como uno aparte, como pide RB-22 para varios audios. Investigar el "Sí" rechazado como error aparte. | Medio: una corrección leída como carga nueva duplicaría la carga (la frena el "Sí", pero confunde). Precisa RB-22: lo decide el equipo. |
| 3 | "¿«Randap» se mide en litros o en kilos?" después de que la persona dijo "150 litros por ha". | 1 conversación, 4 veces la misma pregunta (venció) | Validación: para un producto nuevo se pregunta la unidad aunque la dosis ya vino en litros. | Tomar la unidad dicha (l o kg) como unidad del producto nuevo y mostrarla en la confirmación. | Bajo: la confirmación lo muestra y se corrige antes del "Sí". |
| 4 | "Se echó randap" (Roundup mal transcripto) crea un producto nuevo "Randap". Después, "Roundup" como respuesta suma un segundo producto en vez de reemplazar el primero. | 1 (14/12) | Dato faltante: "Randap" no se parece lo bastante a ningún alias del catálogo ("Roundup Control Max") y se ofrece crear uno nuevo. | Antes de "crear nuevo", ofrecer en la lista los alias parecidos por sonido o escritura ("¿Roundup Control Max?"), nunca elegirlos solo. | Medio: parecidos falsos; queda acotado porque es una opción a elegir. |
| 5 | "¿Cuánto Randap se usó?" cuando el primer mensaje decía "150 litros en total" sin nombrar producto. | 1 (14/12) | Validación: una cantidad sin producto se descarta. La confirmación salió sin producto y sin los 150 l. Ese mensaje tampoco preguntó las ha (tomó las 70 del lote): revisar. | Si hay una cantidad sin producto en una pulverización, preguntar "¿De qué producto fueron los 150 litros?" y guardar la cantidad. | Bajo. |
| 6 | «glifo»: ¿cuál? con cuatro opciones, en dos conversaciones. Al contestar "Glifosato" (todavía ambiguo) el bot responde "No te entendí" en vez de achicar la lista. | 2 (13/12 y 15/12) | El catálogo tiene tres glifosatos y "glifo" no es alias de ninguno. Una respuesta que descarta opciones cuenta como "sin avance". | a) Si la respuesta achica las opciones, mostrar solo las que quedan. b) Poner primero los productos que el establecimiento ya compró o usó. | a) Bajo. b) Bajo si solo ordena; no debe elegir solo. |
| 7 | Consultas que piden un dato que no hace falta: "¿De qué cultivo?" con un solo cultivo en la campaña, y "¿De qué lote?" dos veces seguidas cuando se pidió "el campo en general". | 3 (15/12) | La consulta de gasto no suma cultivos distintos y pide el cultivo aunque haya uno solo. No hay consulta del establecimiento entero. | Con un solo cultivo, responder directo diciendo cuál. Lo del establecimiento entero sería una consulta nueva (RB-17): lo decide el equipo. | Bajo para lo primero. |
| 8 | "No te entendí" en la confirmación ante "¿De dónde sacás ese costo?" y ante "sí, sí" seguido de un nombre. | 1 y 1 (15/12) | El costo no dice de dónde sale. El "sí" con un nombre detrás no se lee como "Sí". | Para quien ve costos, decir en la confirmación de dónde sale ("precio de referencia de Siembra"). Aceptar "sí" seguido solo de un nombre. | Bajo lo primero. Lo segundo, medio: "sí, pero eran 30" no puede tomarse como "Sí". |
| 9 | El botón Corregir siempre suma una vuelta ("Decime el dato correcto…") antes del dato. | 5 | Así está diseñado el botón. | En la confirmación, agregar "o decime directamente qué cambia". | Bajo; alarga un poco el mensaje. |

### Estado al 17/12

- **1, 2 y 7:** ya estaban resueltos en `development` cuando se hizo el análisis (los mensajes analizados son anteriores): la consulta ofrece los lotes para elegir y toma la respuesta suelta, la búsqueda encuentra "del molino de la casa", otra carga en el medio queda en espera y se hace después, y el gasto sin lote ni cultivo es el del establecimiento. Queda por investigar el "Sí" rechazado ("sin carga pendiente") que llegó casi junto con otro mensaje.
- **3, 4 y 5:** aprobadas el 17/12, sin implementar todavía.
- **6:** la lista achicada está hecha (a). Ordenar primero los productos ya usados (b) no está decidido.
- **8:** el "sí, sí" con un nombre ya se toma como Sí. Lo que no se entiende ahora se cita ("No entendí «¿De dónde sacás ese costo?»…"). Decir de dónde sale el costo en la confirmación no está decidido.
- **9:** hecha: la confirmación termina con "¿La cargo? Si algo está mal, decime qué cambia.".

Otras ideas para que el bot sea más conversacional con menos mensajes, **sin decidir**: preguntar todo lo que falta en un solo mensaje (hoy pregunta de a un dato), ofrecer guardar como alias el nombre con el que alguien eligió un producto ("¿cuando digas glifo es siempre este?") y que una carga vencida quede como borrador para terminarla en el panel en vez de perderse (hoy vence, RB-22).

**Ya corregido, sin acción:** lote "del molino" y "Sánchez 1" en cargas (#36, #37), "glifo" que repetía la lista (#36), Roundup tomado como Glifosato 79% en kilos (#38), y los errores del 8/12 (esquema del modelo rechazado: 3 cargas perdidas; envíos de WhatsApp con 401 y 400).

**Sin repregunta evitable:** el precio del gasoil la primera vez (así está diseñado), las ha cuando no se dijo "todo" y las correcciones de mm y de fecha en las lluvias (pruebas a propósito).
