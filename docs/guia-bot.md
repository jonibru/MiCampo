# Guía del bot de WhatsApp: uso y prueba

Documento vivo. Se actualiza cada vez que se prueba el bot o se corrige algo. Al final está el registro de lo que falló y en qué quedó.

Última actualización: 14/12/2026 (intérprete de respuestas).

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

**Labores que entiende:** siembra (con cultivo y semilla), pulverización (mosquito, dron o avión), fertilización, carpidor, disco, rastra de cadena, rolo picador, carpida a mano (con temporales: personas, días y pago por día) y "otra" (con descripción).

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
- Cualquier otra consulta (stock, costos por lote, labores, compras) **todavía no**: responde que no está disponible.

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
| 13/12 | "Resumen de los lotes y sus costos acumulados" | Respondió que no está disponible | Esperado: consultas más allá de la lluvia, en la etapa de pruebas |
