# Guía del bot de WhatsApp: uso y prueba

Documento vivo. Se actualiza cada vez que se prueba el bot o se corrige algo. Al final está el registro de lo que falló y en qué quedó.

Última actualización: 15/12/2026 (consulta de gasto por lote y campaña).

## Cómo se usa

- Se le manda un **audio o un texto** al número del bot. El número tiene que estar dado de alta en un establecimiento.
- Un mensaje puede traer **varias cargas** ("llovieron 20 mm y fumigamos el lote 3 con glifosato"). El bot las confirma **de a una** ("Carga 1 de 2").
- Antes de guardar, el bot **siempre muestra lo que entendió y pide confirmación**, con tres botones: **Sí**, **Corregir**, **Cancelar**. Nada se guarda sin el "Sí".
- Si falta un dato o algo no coincide con la base (un lote, un producto), **pregunta solo eso**. Se contesta con lo que falta, sin repetir todo.
- Las respuestas a una lista se pueden dar con el **número** ("2"), **en palabras** ("la segunda"), con el **nombre** ("el del molino") o describiéndola ("el de 66", "el más fuerte"). En la misma respuesta se puede agregar otro dato: "el de 66, pero lo pagué 4 dólares".
- El bot interpreta cada respuesta sabiendo qué preguntó, aunque el audio se haya transcripto con palabras cambiadas o en otro orden.
- Para no seguir con una carga alcanza con decirlo como salga ("olvidate", "dejá, la cargo después"): la cancela.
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

**Labores que entiende:** siembra (con cultivo y semilla), pulverización (mosquito, dron o avión; también la entiende como "aplicación" o "fumigación": "aplicamos", "fumigamos", "pulverizamos"), fertilización, carpidor, disco, rastra de cadena, rolo picador, carpida a mano (con temporales: personas, días y pago por día) y "otra" (con descripción).

**Productos:**
- Se pueden nombrar por marca o por nombre corto. Si hay varios parecidos, manda una lista numerada con el precio de cada uno.
- Una marca registrada como alias se muestra como equivalencia: "Roundup (equivale a Glifosato 79%)".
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
- **Stock de un producto:** "¿Qué stock hay de glifosato?", "¿cuánto Roundup queda?". Lo ven el dueño y el encargado, sin importes (RB-18). Si el producto se nombra por una marca, la respuesta dice la equivalencia ("Roundup (equivale a Glifosato 79%)"). Si hay varios parecidos, los lista con su stock y pide el nombre del que se quiere. Si no hay ninguno, lo dice.
- **Repuestos por máquina o modelo (HU-12):** "¿Qué repuestos hay para el John Deere?", "¿cuántos filtros de aceite tengo?". Lista hasta 10 con su modelo y su stock.
- **Stock negativo (RB-32):** se informa tal cual ("-10 l") y se avisa que conviene revisarlo.
- **Gasoil:** "¿Cuándo se cargó gasoil?", "¿cuánto gasoil se cargó este año?", "en octubre". Suma las cargas del período (sin período, el último año) y lista las 5 más recientes con fecha y litros. El gasto en dólares, solo para quien ve costos (RB-18). No se lleva stock (decisión del 4/12/2026, RN-15): a "¿cuánto gasoil queda?" responde eso y sugiere qué preguntar.
- **Lotes y campos (historial):** "¿Cuándo arrancó la siembra en el lote 3?" (la primera de esa labor en el ciclo abierto), "¿cuándo se fumigó en La Loma?" (las 3 últimas, con fecha y productos), "¿qué se hizo en el lote 5 este mes?" (labores, desmontes y las lluvias del establecimiento; sin período, los últimos 30 días). Un nombre suelto se busca primero como campo y después como lote. Si el lote es ambiguo, no existe o no se nombra ("este lote"), el bot lista los posibles y da un ejemplo de la consulta completa: no queda esperando respuesta. Sin importes para nadie (los costos son la consulta de gasto).
- **Gasto por lote y campaña:** "¿Cuánto se va gastando en el lote 3?", "¿cuánto se gastó en el lote 3 el año pasado?", "¿cuánto llevo gastado en la campaña de soja 26/27?", "¿cuánto me costó el maíz?". Solo el dueño o el encargado con costos habilitados; si no, responde que no tiene permiso (HU-08).
  - El gasto es el de producción: servicio e insumos de las labores, con el costo guardado al cargarlas (RN-10), y el embolsado. Las anuladas no cuentan. Da el total, por ha limpia, por labor y cuánto es de insumos y cuánto de servicios.
  - Un lote sin campaña: su ciclo en curso o, si no tiene, el último cerrado. "El año pasado" es la campaña anterior; "este año", la actual (año agrícola de mayo a abril). Un campo: el ciclo de cada lote, con el total solo si todos son del mismo grano y campaña.
  - Un cultivo sin lote: la campaña de ese grano (sin año, la actual), por lote y en total. "La campaña 26/27" sin grano: pregunta de qué grano, nunca suma granos distintos.
  - Si hay labores con el costo incompleto, suma lo que tienen y avisa que el total puede ser mayor.
  - El desmonte es gasto del establecimiento (RN-18): lo menciona aparte ("no suma al lote"). El gasoil y las compras tampoco suman: las compras cuentan cuando el producto se aplica.
  - Lote ambiguo, inexistente o "este lote": igual que en el historial, lista los posibles y da un ejemplo de la consulta completa.
- Cualquier otra consulta (compras, ventas, márgenes) **todavía no**: responde que no está disponible y dice qué sí se puede preguntar.

## Qué no hace todavía

- Cosechas, envíos y ventas de grano: guarda el mensaje para el piloto 2.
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
| 13/12 | "Roundup … 2,5 litros por hectárea" | Lo tomaba como Glifosato 79% (en kg) y bloqueaba la carga | Corregido (#38): muestra la equivalencia y pregunta la dosis en kilos |
| 13/12 | "No te dije glifosato, te dije Roundup" | Volvía a proponer el mismo producto y perdía la dosis | Corregido (#37) |
| 13/12 | "lote Sánchez 1" | No encontraba el lote con el campo en el nombre | Corregido (#37) |
| 13/12 | "Glifosato 66, pero cambiar el precio, lo compré a 4 dólares" (en una labor) | No lo tomó; quedó en la lista | Corregido (intérprete en contexto): toma la opción y el precio |
| 14/12 | "¿Qué labores puedo cargar?" | Lo tomó como consulta y respondió que no está disponible | Corregido: responde la ayuda fija |
| 15/12 | "¿Cuánto stock de glifosato me queda?" | Respondía que no está disponible | Corregido (B1): responde el stock |
| 13/12 | "Resumen de los lotes y sus costos acumulados" | Respondió que no está disponible | Esperado: consultas más allá de la lluvia, en la etapa de pruebas |

## Casos de prueba de las consultas de stock (B1)

Automáticos en `backend/tests/bot/test_consulta_stock.py`; para probar a mano por WhatsApp con un producto con stock cargado:

| # | Se dice | Resultado esperado |
|---|---|---|
| 1 | "¿Qué stock hay de glifosato?" (un solo glifosato, 120 l) | "Stock de Glifosato 66%: 120 l." |
| 2 | Lo mismo, desde el número del encargado (con o sin costos habilitados) | La misma respuesta, sin importes |
| 3 | Un producto sin movimientos o con el stock en cero | "…: 0 l." |
| 4 | "¿Cuánto Roundup queda?" (marca que es alias de un producto del catálogo) | "Stock de Roundup (equivale a …): 25 kg." |
| 5 | Producto en negativo | "…: -10 l. Está en negativo: conviene revisarlo (puede faltar cargar una compra)." |
| 6 | Dos glifosatos (66% y 79%) | Los lista con su stock y sugiere decir el nombre completo para uno solo |
| 7 | Un producto que no existe, o que solo está en el catálogo | "No encontré «…» entre tus productos." |
| 8 | "¿Cuánto stock tengo?" (sin producto) | Pide el producto con un ejemplo |
| 9 | "¿Cuánto gasoil queda?" | Explica que el gasoil no se lleva como stock y qué se puede preguntar |
| 10 | "¿Qué repuestos hay para el John Deere?" | Lista los repuestos de ese modelo con su stock; no mezcla otras máquinas |
| 11 | Un repuesto en negativo | Lo marca "(en negativo, revisalo)" |
| 12 | Desde otro establecimiento | No aparece nada del primero (RNF-16) |
| 13 | Comparar con la pantalla de productos | El mismo número que `GET /api/productos` |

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
| 6 | "¿Qué se hizo en el lote 3?" (hay dos) | Lista los dos con su campo y da un ejemplo de la consulta completa |
| 7 | "¿Qué se hizo en este lote?" | Pide el lote o el campo, con un ejemplo (con un solo lote en el establecimiento, responde de ese) |
| 8 | Un lote que no existe | "No encontré «…» entre tus lotes ni tus campos." y la lista de lotes |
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
| 7 | "¿Cuánto gasté en la campaña 26/27?" | Pregunta de qué grano y nombra los que hay |
| 8 | "¿Cuánto gasté en el arroz?" | "No conozco el cultivo «arroz»." y la lista |
| 9 | "¿Cuánto se gastó en este lote?" o lote ambiguo | Pide el lote o la campaña, con ejemplos |
| 10 | Encargado sin costos | "No tenés permiso para ver costos. Pedile al dueño que te los habilite." |
| 11 | Encargado con costos | La misma respuesta que el dueño |
| 12 | Desde otro establecimiento | No ve los números del primero (RNF-16) |
| 13 | Comparar con el panel | Los mismos números que `GET /api/lotes/{id}/gasto` y `GET /api/campanas/gasto` (HU-07) |
