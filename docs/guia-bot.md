# Guía del bot de WhatsApp: uso y prueba

Cómo se usa el bot, qué entiende y cómo probarlo. Se actualiza cuando cambia su comportamiento. Los casos con su resultado esperado son los tests de `backend/tests/bot/` (y el banco con el modelo real, en `backend/tests/bot/casos/`); lo que queda por mejorar está en `pendientes.md`.

## Cómo se usa

- Se le manda un **audio o un texto** al número del bot. El número tiene que estar dado de alta en un establecimiento.
- Una **compra** también se puede mandar como **foto o PDF de la factura** (28/12/2026).
- Un mensaje puede traer **varias cargas** ("llovieron 20 mm y fumigamos el lote 3 con glifosato"). El bot las muestra numeradas y se confirman **juntas** ("Sí, cargar todas"). Antes del "Sí" se puede corregir una ("la 2 fueron 5 mm") o sacarla ("la 3 no").
- Antes de guardar, el bot **siempre muestra lo que entendió y pide confirmación**, con tres botones: **Sí**, **Corregir**, **Cancelar**. Nada se guarda sin el "Sí".
- Para corregir no hace falta el botón: la confirmación termina con "Si algo está mal, decime qué cambia" y alcanza con decir el dato ("fueron 40 ha", "era el lote 5").
- Si falta un dato o algo no coincide con la base (un lote, un producto), **pregunta solo eso**. Se contesta con lo que falta, sin repetir todo.
- Las respuestas a una lista se pueden dar con el **número** ("2"), **en palabras** ("la segunda"), con el **nombre** ("el del molino") o describiéndola ("el de 66", "el más fuerte"). En la misma respuesta se puede agregar otro dato: "el de 66, pero lo pagué 4 dólares".
- Si la respuesta descarta opciones pero no alcanza para elegir una ("Glifosato" entre tres glifosatos y un glufosinato), el bot **achica la lista**: "Entendí «Glifosato», pero hay 3 que coinciden. ¿Cuál?", numerada de nuevo desde 1. "Ninguno, crearlo nuevo" sigue al final.
- Mientras prepara la respuesta, WhatsApp muestra **"escribiendo…"**, con los audios, con los textos y al pedir el PDF de una orden. No aparece con lo que contesta en el momento (un "Sí" escrito) ni con un mensaje que queda esperando a que se resuelva el anterior. WhatsApp lo saca al llegar la respuesta, o a los 25 segundos. El mensaje queda con las tildes de leído.
- El bot interpreta cada respuesta sabiendo qué preguntó, aunque el audio se haya transcripto con palabras cambiadas o en otro orden.
- Para no seguir con una carga alcanza con decirlo como salga ("olvidate", "dejá, la cargo después"): la cancela.
- Lo que no entiende lo **cita** ("No entendí «uh, no sé»."): así se ve qué escuchó, por ejemplo si el audio se transcribió mal.
- Si no entiende dos respuestas seguidas, no repite la pregunta: manda lo que tiene, lo que le falta y el botón Cancelar (o cargarla desde el panel).
- La **fecha** sale de lo que se dice ("ayer", "el martes", "el 3"). Si no se dice, vale el día del mensaje.
- Una carga sin responder recibe **un recordatorio a los 30 minutos** y **vence a las 3 horas** sin guardarse. Si era para anular o corregir algo ya cargado, el recordatorio es a los 10 minutos y vence a los 30. Se cuenta desde la pregunta del bot.
  - El recordatorio muestra lo que quedó pendiente, dice hasta qué hora lo espera y trae los botones de la pregunta. Sale uno solo; si la persona contesta y queda otra pregunta sin responder, esa tiene el suyo.
  - Que venció se avisa cuando la persona vuelve a escribir.
- "**¿Qué puedo cargar?**" o "**ayuda**": responde con la lista de lo que hace y ejemplos.
- Para anular lo último que se cargó: **"deshacer"** o **"anulá la última"**. Muestra la carga y pide "Sí".
- También se puede **corregir o anular una carga propia de los últimos 7 días** ("me equivoqué, fue con dron", "cargaste dos veces, borrá la otra"). Si no queda claro cuál es, muestra la lista.
- Una **labor** se puede corregir o anular aunque sea de hace hasta un año o se haya cargado en el panel, diciendo cuál fue y en qué lote: "el rolo picador del 5 de diciembre en Aranda Norte fue con servicio, a 22 dólares". Muestra solo lo que cambia y pide "Sí". El dueño, cualquiera; el encargado, solo las suyas. Conserva el precio que tenía, salvo que se diga uno nuevo; si cambia el tipo de labor y no se dice precio, va el de referencia actual. Si se agrega un lote, el original conserva su precio y el nuevo va con el actual. Si la corrección no cambia nada, no guarda nada.
- Al confirmar una labor con servicio propio, a quien ve costos le recuerda que el costo se puede cambiar si fue un servicio contratado.

## Qué puede cargar

| Carga | Ejemplo | Qué pregunta si falta |
|---|---|---|
| Lluvia | "Llovieron 27 mm ayer", "en la casa llovió 15, en Rivas 20 y en la estancia 40" | los mm |
| Labor | "Ayer fumigamos el lote 3 con mosquito, 2 litros de glifosato 66 por hectárea" | lote, tipo de labor, hectáreas (o "todo el lote"), dosis de cada producto, si fue contratada |
| Compra de productos | "Compré 200 litros de glifosato 66 a 4,5 dólares el litro en la cooperativa" | cantidad y unidad, producto si hay varios parecidos |
| Compra de otras cosas (26/12) | "Compré 20 silobolsas", "compré 2 filtros de aceite para el John Deere 5075", "compré 200 kilos de arena" | si el producto es nuevo: la categoría (silobolsas, repuestos u otros); en repuestos, el modelo (y el rodado de una cubierta); en otros, litros, kilos, unidades o metros |
| Uso del stock (26/12) | "Se usó 1 silobolsa", "cambié 2 filtros de aceite", "usamos 30 metros de caño" | cuánto, y cuál si hay más de uno posible |
| Gasoil comprado | "Compré 5000 litros de gasoil en la cooperativa" | litros; el precio y el proveedor son opcionales y no se preguntan |
| Gasoil que trajeron | "Hoy trajeron 2000 litros de gasoil", "retiré", "llegó", "descargaron" | litros |
| Silobolsa | "Armamos una silobolsa en el lote 5 con 120 toneladas de girasol, humedad 10,5" | dónde está (un lote o la casa), qué grano, cuántas toneladas |
| Cosecha (28/12) | "Hoy cosechamos 100 toneladas en el lote 3", "60 a la Casa-01 y 40 a la Unión Agrícola" | el lote, las toneladas y a dónde fue: silobolsa (cuál o una nueva), acopio (cuál) o ya vendido (a cuánto) |
| Grano a un acopio (28/12) | "Mandamos 30 toneladas de la Casa-01 a la Unión Agrícola" | de dónde salió, a qué acopio y cuánto |
| Venta de grano (28/12) | "Vendimos 60 toneladas de la Casa-01 a 340" | de dónde salió, cuánto y a qué precio ("después" también vale) |
| Alquiler con grano (28/12) | "Le entregué 20 toneladas de la Casa-01 a Sánchez por el alquiler" | de dónde salió, cuánto y qué campo se paga |
| Silobolsa vacía (28/12) | "Se vació la Casa-01" | cuál |
| Aplicación, sin decir si ya se hizo | "Vamos a fumigar Las 80 con mosquito, 2 litros de glifosato", "cargar aplicación en el lote 5…" | si es la orden de trabajo o ya se aplicó, y después lo que falte |
| Orden para el plaguero | "Armame la orden para Las 80 con el mosquito: glifosato 2,5, sulfentrazone 1 y aceite 1, 2 tachadas de 40" | lote, productos y cuánto va de cada uno, por ha o por tachada (si no se dice con qué, es el mosquito); las ha de cada tachada, si nunca se cargaron el tanque y el caldo |

**Labores que entiende:** siembra (con cultivo y semilla), resiembra, pulverización (mosquito, selectiva, dron o avión; también la entiende como "aplicación" o "fumigación": "aplicamos", "fumigamos", "pulverizamos"), fertilización, carpidor, disco (es el desencontrado, el único que hay), rastra de cadena, rolo picador, rolo desterronador ("el rolo" a secas es el picador), carpida a mano y "otra" (con descripción).

**Resiembra (desde el 21/12):** es una siembra con la marca "resiembra": mismo precio y mismo ciclo, y el bot la nombra así. Como suele ser de una parte del lote, si no se dicen las hectáreas las pregunta; "todo" es el lote entero.

**Varios lotes en un mensaje (desde el 21/12):** "ayer sembré soja en el lote 4 y 5 de Sánchez", "del 2 al 5", "todo el campo de Kusmac" o "todo Sánchez menos el 3". Arma una carga por lote y las muestra juntas, con las hectáreas de cada uno: "Sí" carga todas, "la 2 no" saca ese lote y "la 2 fueron 40 ha" corrige ese. Lo que falte (la dosis, la variedad) se pregunta una sola vez.
- Si un lote no se encuentra, pregunta: no carga los demás en silencio.
- Un total para todos ("270 bolsas entre los dos") no se reparte solo: pregunta si va parejo por hectárea. Las bolsas se reparten enteras y suman justo lo dicho (270 en 120 y 103 ha: 145 y 125).
- Si cada lote lleva algo distinto ("40 ha en el 4 y 30 en el 5"), cada uno queda con lo suyo.

**"Misma dosis que el lote 5" (desde el 21/12):** el sistema copia los productos y las dosis de la última labor de ese tipo en ese lote ("la misma que la anterior" es la última que cargó la persona) y dice de dónde los copió. Se puede cambiar algo ("pero con 3 litros de paraquat"). Si no la encuentra, pregunta. Una pulverización o fertilización sin productos siempre lo avisa antes de cargar.

**Un campo con un solo lote:** alcanza con nombrar el campo ("lote Bambi").

**Notas de la siembra (opcional):** la distancia entre surcos y las semillas por metro, si se dicen ("a 52, 11 semillas por metro"). Se ven en el renglón "Notas", al final, justo antes de "¿La cargo?" (primero van los productos, las cantidades y el costo), y se pueden corregir o sacar. Si no se dicen, no se preguntan.

**Distancia entre surcos (solo en la siembra, opcional):** si se dice ("sembramos soja en el lote 3, a 52"), el bot la anota en cm y la muestra en las notas de la confirmación ("a 52 cm entre surcos"). Si no se dice, no la pregunta. Se corrige como cualquier dato ("era a 38") y se puede sacar ("sacá la distancia"). Va de 15 a 100 cm: si lo dicho está fuera de eso, pregunta; con "no sé", la siembra va sin el dato. En otra labor no se anota, y la confirmación lo avisa.

**Carpida a mano y "otra" (desde el 17/12):**
- La carpida a mano se costea como las demás labores por ha: con el precio por ha de referencia actual de la carpida, sin importar la fecha de la labor, o con el costo que diga la persona ("nos salió 10 dólares la hectárea", "120 mil pesos en total"). No hace falta decir que fue contratada.
- "Otra" se costea solo con el costo que diga la persona. Sin costo, queda con costo incompleto.
- El bot **no calcula con temporales**. Si alguien dice "3 temporales 2 días a 15 mil", no multiplica nada: usa el precio por ha de referencia y lo aclara en la confirmación ("Temporales: no calculo con eso; va el precio por ha de referencia de la carpida. Si sabés cuánto costó, decímelo."). Si no hay precio de referencia (o es "otra"), pregunta cuánto costó; con "no sé", la labor queda con costo incompleto.
- Ya no se carga "personal propio". Una carpida hecha por la gente propia va con el precio de referencia o con costo 0, si así se dice.

**Productos:**
- Se pueden nombrar por marca o por nombre corto. Si hay varios parecidos, manda una lista numerada con el precio de cada uno. En una labor o una orden, si solo cambian en la concentración ("glifosato" al 66% y al 69%) y uno solo tiene stock, usa ese sin preguntar y lo dice: "Es el que tiene stock" (29/12/2026). Si no es ese, se corrige ("era al 69%"). En una compra pregunta siempre. Si lo dicho alcanza para saber cuál es ("soja 60i62", "la semilla de soja 67i70"), no pregunta (24/12).
- **La concentración dicha se respeta** (25/12): si se dice "Glufosinato 80%" y solo hay 20%, no lo cambia: muestra la lista con "Ninguno, crearlo nuevo". Si se corrige ("es el glufosinato al 80%"), toma ese y conserva la dosis. Vale en labores, órdenes y compras.
- **"¿Por ha o en total?"** (25/12): lo pregunta solo si no se dijo y puede ser cualquiera de las dos ("100 cc de Curanto"). "2 litros de glifosato" va por ha y "200 litros de glifosato" es el total, sin preguntar.
- **Dosis que no puede ser** (25/12): si el producto nunca se usó, avisa antes del "Sí" cuando da menos de 5 cc o 5 g por ha, o más de 20 l o kg (600 en fertilizantes). Si ya se usó, compara con el promedio, como siempre.
- **Siembra sin semilla** (25/12): lo avisa. "Con 25 kilos de semilla por hectárea", sin variedad, entra como semilla de ese cultivo.
- **"La 60 y 62" es la 60i62** (24/12): en una siembra o una compra, dos números separados por "y" son una sola variedad si esa semilla existe y no se dijo una cantidad (o un precio) distinta para cada una. La confirmación muestra cuál tomó.
- **El mismo producto dos veces en una labor** (24/12) se pregunta, no se suma solo. Pasa cuando se repite o cuando son dos nombres de lo mismo ("Roundup" y "glifosato 66"):
  - Con la misma cantidad: "Glifosato 66% quedó dos veces, con 2 l/ha cada una. ¿Va una sola o las dos (4 l/ha)?".
  - Con cantidades distintas: "Glifosato 66% quedó dos veces: 2 l/ha y 3 l/ha. ¿Cuánto va por ha? Si van las dos, son 5 l/ha.". Se contesta con la cantidad o con "las dos".
- Una marca registrada como alias se muestra como equivalencia: "Roundup (equivale a Glifosato 66%)". "Roundup" a secas es el líquido; "Roundup Control Max", el Glifosato 79% granulado (18/12).
- **Dos o más productos con varias concentraciones en la misma carga** se preguntan juntos (24/12/2026): "¿Cuál es cada uno? Por ejemplo: «69 y 24»", y abajo "Glifosato: 69%, 66% o 79%" y "Cletodim: 24%, 48% o 36%". Se contesta con los porcentajes, en ese orden ("69 y 24") o con los nombres ("cletodim 24 y glifosato 69"). Si se contesta uno solo, pregunta el que falta. Vale en labores, órdenes y compras. Las semillas, los productos con una opción sin porcentaje (Imazetapir) y las listas con "Ninguno, crearlo nuevo" (por ejemplo "glifo") se siguen preguntando de a uno, con la lista numerada.
- Un apodo que vale para dos productos ("cleto", "flumi", "imazeta", "fosfato") no elige solo: el bot lista los dos. Con el número ("cleto 36") va directo.
- Si no encuentra el producto pero hay alguno que suena igual, **pregunta antes de crearlo**: si es uno solo, "¿Es Karate (Lambdacialotrina 25%)?", y se contesta "Sí", o "No" para crearlo nuevo; si son varios, una lista ("randap" ofrece el Roundup líquido, Glifosato 66%, y el granulado, 79%). Vale en labores y compras.
- Al corregir una labor, **una cantidad sin decir el producto** ("150 litros en total") va al único producto de la labor; si hay varios, el bot pregunta de cuál es con una lista numerada.
- Si el producto no está en la lista, se elige **"Ninguno, crearlo nuevo"** y el bot lo crea en el establecimiento.
- Lo que se cuenta en **bolsas va entero**: cualquier fracción se redondea para arriba.
- Si la unidad dicha no es la del producto (litros contra kilos), pregunta una vez en la unidad del producto.

**Precios (desde el 13/12):**
- **Compra con precio:** usa ese precio, y el precio de referencia del producto pasa a ser ese. Quien ve costos lo ve en la confirmación ("pasa de US$ 4 a US$ 4,5").
- **Compra sin precio:** usa el precio de referencia y lo muestra en la confirmación, para corregirlo antes del "Sí".
- Los costos ya cargados no cambian.
- **Gasoil:** comprar y que lo traigan son dos cargas distintas (23/12/2026). "Compré 5000 litros" suma a favor; "trajeron", "retiré", "llegó" o "descargaron" descuenta; "compré 5000 y ya los trajeron" son las dos cosas a la vez y no cambia lo que queda. Si no queda claro ("5000 litros de gasoil"), pregunta "¿Los compraste o te los trajeron?" con botones: nunca lo supone. La confirmación dice cuánto queda a favor, y si trajeron más de lo comprado avisa y se puede guardar igual (RN-32).
- **Precio del gasoil:** es una nota, no suma a ningún costo, porque el precio de cada labor ya lo incluye (21/12/2026). Va con la compra, por litro o el total; si no se dice, se carga sin precio. Con precio, la confirmación aclara "El precio queda como nota: no suma a los costos." Al corregir, "sacale el precio" lo borra.
- **IVA (26/12/2026):** si el dueño lo prendió en el panel (Más, "Mostrar IVA"), la confirmación de una compra cierra con el costo, el IVA de cada alícuota y el total con IVA, una sola vez al final. Los insumos se toman sin IVA y el gasoil con el IVA adentro, salvo que se diga ("más IVA", "con IVA incluido"). Llevan 10,5% los fertilizantes y 21% el resto y el gasoil. Apagado, no se nombra: el precio de los insumos se toma como se dijo. La confirmación de una labor no lo lleva.
- El encargado sin permiso de costos no ve precios.

## Silobolsas

Desde el 23/12. Cada silobolsa se carga y se sigue por separado: grano, toneladas y dónde está.

- **Nombre:** el que se diga ("la silobolsa 3", "la del fondo"). Si no se dice, el bot pone el número que sigue y lo muestra. No puede haber dos con el mismo nombre: si ya está, pregunta cómo se llama esta ("cualquiera" pone el que sigue).
- **Dónde está:** un lote o la casa. "En la casa" es la casa aunque haya un campo que se llame así; "el lote molino de la casa" es ese lote.
- **Cantidad:** en toneladas; también entiende kilos y quintales. Más de 500 toneladas en una sola bolsa casi seguro son kilos: pregunta "¿Son 120.000 kilos (120 t)?".
- **Opcionales, no se preguntan:** variedad, humedad y el lote del que salió el grano. Si la bolsa está en un lote, propone ese mismo y lo muestra ("Grano del lote: Lote 5"); "es de varios lotes" lo deja sin anotar. En la casa va sin ese dato, salvo que se diga ("en la casa, con girasol del lote 5").
- **Varias iguales:** "dos silobolsas de 120 toneladas" las muestra numeradas y se confirman juntas. "200 toneladas en dos silobolsas" pone 100 en cada una.
- **Vacía y gasto.** Al armar cada bolsa descuenta una unidad. Si hay varias clases pregunta cuál, aun si también hay una compra en el mensaje. La confirmación muestra el producto y, para quien ve costos, el importe que se suma al gasto del establecimiento. Si la bolsa es ajena o ya cargaste su uso, decíselo antes de confirmar.
- Si el stock queda negativo, avisa y permite guardar. Si falta precio, el importe queda pendiente hasta que se cargue. Si no hay ningún producto de tipo silobolsa, avisa que se guarda solo el armado.
- "Cosechamos el lote 5 y armamos una silobolsa": es una sola carga, la cosecha, y arma la bolsa. Así el grano no se cuenta dos veces.
- Se corrige y se deshace como cualquier carga. Al anularla se anulan también sus kilos y el uso vinculado, vuelve la vacía al stock y el nombre queda libre.

## Cosecha y granos

Desde el 28/12. Una cosecha se carga una vez y suma al rinde del lote, al grano guardado y al margen.

- **A dónde fue:** silobolsa, acopio o ya vendido. Si fue a varios lugares, se arma una carga por lugar y se confirman juntas.
- **Silobolsas:** con el nombre del lugar y un número (Isleta-01, Casa-02). Si no se dice cuál, pregunta y ofrece las abiertas del mismo grano o una nueva. Una misma bolsa puede tener grano de varios lotes y guarda cuánto puso cada uno. Armarla descuenta una vacía, como en Silobolsas; sumarle grano a una que ya está, no.
- **Rinde:** los kilos cosechados sobre las ha limpias del ciclo. Lo muestra al confirmar. Mover, vender o vaciar no lo cambia.
- **Por campaña:** al preguntar qué hay guardado, no suma el grano de un año con el de otro. Una silobolsa con grano de la campaña pasada no se ofrece ni recibe cosecha nueva.
- **Encargado:** ve los kilos vendidos, pero no el precio, el comprador ni la condición, salvo que el dueño le deje ver todo.
- **Bolsa mezclada:** lo que sale se reparte entre los lotes según lo que puso cada uno.
- **Bolsa vacía:** saca lo que quedaba anotado, sin corregir el rinde.
- **Venta:** precio en dólares o en pesos por tonelada (también entiende por kilo o quintal). En pesos usa el dólar que se diga o el de ese día. Se puede dejar para después. Es condición 1 salvo que se diga 2.
- **Consumo o pérdida:** "sacamos 3 toneladas de la Casa-01 para los animales" baja el grano guardado, sin precio y sin tocar el rinde.
- **Datos del camión (opcionales):** patente, carta de porte y humedad. No los pregunta. Si la carta de porte ya estaba, avisa.
- **Varias cosas en un mensaje:** se calculan juntas y en orden ("mandá 30 y vendé el resto"). Se guarda lo que se mostró: si entre la confirmación y el "Sí" cambió el saldo, muestra los números nuevos y vuelve a preguntar.
- **Kilos que parecen ya cargados:** si la silobolsa ya tenía esos kilos, pregunta si es la misma o es otra. Si es la misma, los une y no los suma dos veces.
- **Un acopio que se parece a otro ya cargado** ("unidad agrícola", mal transcripto): pregunta si es ese o uno nuevo, para no repartir el grano en dos. Se contesta con el número o el nombre; "no", "otro" y "un acopio nuevo" valen como uno nuevo.
- **Alquiler con grano:** baja el grano guardado y queda anotado como alquiler, no como venta. En el margen el alquiler se resta una sola vez.
- La siembra del lote tiene que estar cargada. Se corrige y se deshace como cualquier carga: al corregir una venta conserva el precio puesto en el panel. Si la silobolsa ya se vació, primero hay que deshacer eso.
- **Corregir con grano ya vendido (29/12/2026):** si de esa bolsa ya salió grano, la cosecha se corrige igual, mientras alcance para lo que salió. Si no alcanza, dice qué salidas hay, la deja como estaba y no queda esperando respuesta. Si se corrige repartiéndola ("fueron 40 al acopio y 60 a la Isleta-01"), cuentan todas las partes juntas y se corrigen todas o ninguna. Si la cosecha había ido a un acopio y no alcanza, se corrige igual: lo avisa y la salida queda para revisar (RN-32).
- **Partes (29/12/2026):** "la mitad a una bolsa y la mitad a otra", "el 30% al acopio": los kilos salen del total. "Vendí la mitad de la Casa-01" se calcula sobre lo que hay en la bolsa al empezar el mensaje: "la mitad la vendí y la otra mitad al acopio" son dos partes iguales. Una vez cargadas quedan en toneladas: corregir el precio no las cambia. Si se corrige el total ("eran 200 en total"), se reparte de nuevo. "A la misma bolsa" es la que se nombró antes en el mensaje o, si no se nombró ninguna, la última donde fue grano de ese lote.
- **Un precio en un envío:** contesta que ahí no va y no lo anota. Lo mismo en un alquiler con grano, un consumo o una bolsa vacía.
- "Mandamos el último camión de la Casa-01 y se terminó la bolsa" son dos cargas: el envío y la bolsa vacía.
- El aviso de que no hay silobolsas vacías en stock va una vez por día.

## Uso de silobolsas, repuestos y otros

Desde el 26/12. "Se usó 1 silobolsa", "cambié el filtro de aceite", "usamos 30 metros de caño": descuenta del stock, con confirmación, y se puede deshacer o corregir como cualquier carga.

- **Nunca crea productos:** solo descuenta de lo que ya está. Si no lo encuentra, pide cargar primero la compra.
- **No adivina:** toma solo lo que coincide (sin distinguir mayúsculas, tildes ni singular o plural). Si hay más de uno posible ("el filtro", con filtro de aceite y de aire), o cambia una medida o un modelo, pregunta cuál. "Una silobolsa" alcanza si hay una sola. Si se pregunta cuánto y se contesta en otra unidad ("5 kilos" de un alambre que va en metros), avisa en qué se cuenta y vuelve a preguntar.
- Si falta la cantidad o se dice en otra unidad, pregunta.
- Si queda en negativo, se carga igual y lo avisa (RN-32).
- Los agroquímicos, fertilizantes y semillas no: se usan en una labor.

## Facturas por foto o PDF

- Se manda la foto o el PDF de la factura de compra. El bot muestra los productos, las cantidades, el proveedor, el número y el total del papel, y espera el "Sí". Se corrige igual que una compra dicha: "eran 300 litros".
- Pasa los envases a litros o kilos: 10 bidones de 20 l son 200 l. Si la factura no dice cuánto trae cada uno, lo pregunta.
- Si la marca no está entre los productos pero la factura aclara el principio activo ("ZAFRAL (Glifosato 48%)"), pregunta si es ese o si lo crea nuevo.
- Una semilla de una variedad parecida a otra que ya está no se suma sola: pregunta si es esa o si la crea nueva.
- Si la factura dice que **falta entregar** mercadería ("sin stock", "a retirar", "adeudada"), la suma igual al stock y lo avisa antes del "Sí".
- **Avisa** si los productos no suman lo que dice la factura, si el CUIT no es válido o si esa factura **ya estaba cargada** (mismo proveedor y número). No frena: decide la persona.
- Una factura **en pesos que se paga en dólares** se carga en dólares, al cambio que dice el papel, y la confirmación lo aclara. Si no trae el cambio, queda en pesos y avisa. "Cargala en pesos" la vuelve a pesos y "en dólares" la pasa de nuevo: los importes se recalculan siempre desde los del papel, así que ir y volver no los cambia. La compra en dólares guarda también el total en pesos y ese cambio, y se ven en el panel, en el detalle de la compra del Historial.
- Fletes, servicios y combustible no los carga, y lo dice. Si la factura es solo de combustible, contesta un mensaje con los litros que leyó.
- Si tiene que preguntar de qué cultivo es una semilla, muestra la lista numerada; también vale contestar "de cebada". Un cultivo que no está en la lista se queda en el nombre del producto.
- Si la respuesta a una pregunta trae una duda ("mm no sé, revisar, 1"), la toma y lo avisa antes del "Sí". Vale para cualquier carga.
- Un video u otro archivo que no puede leer: pide una foto o un PDF.
- Una factura por mensaje: si tiene varias hojas, en un solo PDF de hasta 10 páginas. Dos fotos de la misma factura se leen como dos.
- Remitos, presupuestos, notas de crédito y cartas de porte: avisa que por ahora no los lee.
- Si hay otra carga esperando el "Sí", la factura queda en espera, como cualquier otra carga.

## Comprar lo repetido

"Compré 2 espejos Isuzu" cuando ya está "Espejo Isuzu" suma a ese, sin crear otra fila. Con otra medida, modelo o vehículo es otro producto; ante la duda, el bot pregunta si es ese.

## Órdenes para el plaguero

Desde el 23/12. El bot calcula qué va en cada tachada y arma el mensaje para reenviarle al plaguero.

**Las tachadas** se dicen por sus ha (31/12): "2 de 55", "2 de 30 y una de 40", "tachadas de 50", "en 2 iguales" o "2 de 50 y el resto", al pedir la orden o para corregirla. Si no suman las ha de la orden, el bot pregunta. Si no se dicen, salen del tanque y el caldo cargados; de litros no pregunta.

**Cuánto va de cada producto** se dice por ha ("glifosato 2,5") o por tachada (31/12): "30 kilos de sulfato por tachada", "una bolsa de sulfato por tanque", "2 bidones de corrector por tancada". Tachada, tancada y tanque son lo mismo, y va igual en todas, también en la más chica. De una bolsa o un bidón usa lo que trajo la última vez, y si no lo sabe pregunta. Si una cantidad es rara por ha (más de 20 litros o kilos, o en bolsas) y no se dijo de qué es, pregunta "¿por ha, por tachada o en total?".

**Con qué se aplica:** el mosquito, salvo que se diga dron. No pregunta.

- **Se guarda sin pedir el "Sí"**, porque no mueve stock ni costos. Lo único que se confirma es un producto que no está en ningún lado.
- **Llega en un mensaje solo**, sin emojis ni preguntas, listo para reenviar. Las instrucciones van en otro, con el botón "Mandamela en PDF".
- **¿Orden o ya se aplicó?** (26/12): "ayer fumigamos", "se aplicó" o "fumigaron" es una aplicación hecha y va al historial. "Armame la orden" es una orden. Si no queda claro ("vamos a fumigar", "cargar aplicación en…", "mañana fumigamos"), pregunta "¿Armo la orden de trabajo o ya se aplicó?", con "Orden de trabajo", "Ya se aplicó" y "Las dos cosas". No hay que repetir los datos.
- **La orden de una aplicación, sin repetir los datos** (26/12): "haceme la orden" sirve mientras se confirma la aplicación y hasta media hora después. Al cargar una con mosquito o dron, además aparece el botón "Armar la orden", que vale un día.
  - Antes del "Sí": "sí, y haceme la orden" hace las dos cosas; "solo la orden" (o "no, haceme la orden") no carga la aplicación.
  - Si la aplicación quedó cargada, su orden figura como hecha: no se carga ni se descuenta dos veces. "Deshacer" anula primero la aplicación y deja la orden pendiente.
  - Si ya tenía una orden, manda esa misma.
- **Tanque y caldo:** los que cargó el dueño en Valores de referencia. Si nunca se cargaron, los pregunta; lo que contesta el dueño queda para las próximas, lo que contesta el encargado vale para esa. "Con el tanque de 2500" vale solo para esa orden.
- **Hectáreas:** las limpias del lote, salvo que se digan otras.
- **Dosis:** por ha, en litros o kilos; entiende cc y gramos. Un total ("200 litros de glifosato") lo pasa a dosis por ha.
- **Varios lotes:** arma una orden por lote. Si el mensaje trae además otra carga, la orden va al final.
- **Corregir:** "en la orden el glifosato era 3" anula esa y hace otra, con otro número. "Deshacer" la anula.
- **PDF:** con el botón o pidiéndolo ("mandame el PDF de la orden 3", "pasame el PDF de Las 80").

**"Hecho".** Lo dice el dueño o el encargado; el plaguero no es usuario.

- "Hecho", "el plaguero terminó Las 80" o "hecha la orden 3" muestra la labor con la fecha de hoy y pide el "Sí". Con el "Sí" se carga, se descuenta el stock y la orden queda hecha.
- Se puede decir lo que cambió: "hecho, al final fueron 75 ha", o corregirlo antes del "Sí".
- Con varias pendientes pregunta cuál. Si hay una carga esperando confirmación, esa va primero.
- Deshacer la labor deja la orden pendiente otra vez.
- "Ayer fumigamos el lote 3" sigue siendo una labor: no marca ninguna orden como hecha.

## Aviso de compra

Desde el 23/12. Después de cargar una labor, si un producto **pasó** a negativo con esa carga: "Aceite metilado quedó en −80 l. ¿Cargamos la compra?", con "Sí, cargar" y "Después".

- Si ya estaba negativo no dice nada. Si una compra lo repone y vuelve a bajar de 0, avisa otra vez.
- "Sí, cargar" abre la compra con el producto puesto y pregunta lo que falta.
- No traba nada: si se manda otra cosa, la atiende normal. Con mensajes en cola no pregunta.

## Puntos de lluvia

- Los lugares donde se mide (casa, Rivas, estancia). Varios en un mensaje se confirman en un solo bloque, con el **promedio** y un renglón por punto; se puede corregir o sacar uno ("la 2 fueron 25", "la 3 no").
- Un punto que no existe se agrega con el Sí, y la confirmación lo avisa. Uno casi igual a otro ("Ribas") se toma como ese (Rivas) y también se avisa.
- Sin lugar, o "en todo el campo", es la lluvia **general**: vale para todos los puntos. Si ese día también se cargó por puntos, se suman.
- Los puntos que no se nombran cuentan como 0 ese día. La confirmación los dice ("Estancia y Gustavo quedan en 0") y muestra el promedio del día. Un segundo mensaje del mismo día suma a lo ya cargado.
- Agregar o archivar un punto no cambia los días ya cargados.
- Cada campo puede tener su zona (un punto) y, si está en el medio, dos: vale el promedio. Un lote puede tener otra. Se eligen en el panel (29/12/2026).

## Consultas

- **Lluvias:** "¿Cuánto llovió este mes?", "¿cuánto llovió en octubre?", "los últimos 10 días". Los mm de cada día son el promedio de los puntos. Con un punto ("¿cuánto llovió en Rivas este mes?"), lo de ese punto más lo general. Con un campo o un lote ("¿cuánto llovió en La Loma?"), lo de su zona, y lo dice; si los lotes del campo tienen zonas distintas, un renglón por zona. Avisa qué días no se midió ahí. Un nombre se busca primero como punto (29/12/2026).
- **Lluvia por zona.** «¿Cuánto viene lloviendo en cada zona?», «¿en qué zona viene lloviendo más este mes?», «¿cuánto llovió por zona el mes pasado?». Ordena los totales de las zonas en uso y anuncia la mayor o menor si la pedís. Cada total incluye las mediciones propias más la lluvia general, igual que en «Comparar zonas» del panel para el mismo período. Con 12 mm en Casa y 8 mm generales, Casa muestra 20 mm y una zona sin medición propia muestra 8 mm. Cuando faltan tanto la medición propia como la general, la zona figura como «sin registros» y queda fuera del orden por lluvia. Una carga de cero figura como 0 mm. El total del establecimiento cuenta los 8 mm generales una sola vez. El bot toma este mes si no indicás período. También entiende «esta campaña» (de mayo a abril) y «desde la siembra del lote 3» (la primera siembra vigente del ciclo actual en el último año). En este último caso usa la misma fecha para comparar todas las zonas. Disponible para el dueño y el encargado en su establecimiento.
- **Stock de un producto:** "¿Qué stock hay de glifosato?", "¿cuánto Roundup queda?". Si lo dicho es el comienzo del nombre o de un alias de algunos productos ("glifo"), solo esos: no los que se parecen por las letras (Glufosinato). Lo mismo en las cargas. Lo ven el dueño y el encargado, sin importes (RB-18). Si el producto se nombra por una marca, la respuesta dice la equivalencia ("Roundup (equivale a Glifosato 79%)"). Si hay varios parecidos, los lista numerados con su stock y espera la elección: "2", "el dos", "el 79" o el nombre ("Glifosato 79%") responde con ese, sin preguntar de nuevo. La lista no bloquea: si lo que sigue es otra consulta o una carga, se atiende normal, y vence a los 30 minutos, igual que la de los lotes. Si hay una carga esperando el "Sí", la lista va sin números y pide el nombre completo. Si no hay ninguno, lo dice.
- **Repuestos por máquina o modelo (HU-12):** "¿Qué repuestos hay para el John Deere?", "¿cuántos filtros de aceite tengo?". Lista hasta 10 con su modelo y su stock.
- **Stock negativo (RB-32):** en las cargas se avisa solo la vez que el producto pasa a negativo (ver "Aviso de compra"). Al consultar el stock se informa tal cual ("-10 l") y se avisa que conviene revisarlo.
- **Gasoil:** "¿Cuánto gasoil tengo a favor?", "¿cuánto falta que traigan?", "¿cuánto gasoil se compró este año?", "¿cuándo trajeron gasoil?". Dice lo que queda a favor, lo comprado y lo traído en el período (sin período, el último año) y lista las 5 cargas más recientes. El precio anotado, en dólares, solo si alguna carga lo tiene y para quien ve costos (RB-18). Lo que queda a favor es lo que falta que traigan, no lo que hay en el tanque: el stock de combustible sigue afuera, y lo aclara.
- **Lotes y campos (historial):** "¿Cuándo arrancó la siembra en el lote 3?" (la primera de esa labor en el ciclo abierto), "¿cuándo se fumigó en La Loma?" (las 3 últimas, con fecha y productos), "¿qué se hizo en el lote 5 este mes?" (labores y las lluvias de su zona, o las del establecimiento si no tiene; sin período, los últimos 60 días o, si es un solo lote, desde su última cosecha si es más reciente, y ahí dice cómo pedir lo de antes. Si no entra en 10 renglones, las lluvias van sumadas en uno. "Pasame un resumen del lote 5" es lo mismo, 29/12/2026). Un nombre suelto se busca primero como campo y después como lote. "El lote del molino de la casa" se entiende como el Lote molino del Campo Casa (sin artículos ni "campo"/"estancia"). Un campo nombrado a medias ("Lote Acosta" si el campo es Julio Acosta) vale si es uno solo y ningún lote se llama así, y se pueden nombrar varios lotes juntos, también por sus hectáreas ("Acosta, las 80 y las 130 hectáreas"); si falta uno, dice cuál (26/12/2026). "¿Qué se hizo esta semana en el campo?", "en el establecimiento" o sin nombrar un lugar: todo el establecimiento, con el campo de cada lote. Si el lote es ambiguo, no existe o no se nombra ("este lote"), el bot lista los lotes numerados (hasta 10) y, si el mensaje siguiente elige uno ("2", "el de La Loma", "el Lote molino del Campo Casa"), responde la misma consulta con ese lote, sin repetirla (pedido del 15/12/2026). No bloquea: si el mensaje siguiente es otra cosa, sigue su camino. La elección por nombre vale con mensajes de hasta 6 palabras (una carga que nombra un lote no se toma como elección) y vence a los 30 minutos. Si hay una carga esperando confirmación, no se queda esperando la elección: pide la consulta completa, como antes. Sin importes para nadie (los costos son la consulta de gasto).
- **Gasto por lote, campaña, establecimiento y período:** "¿Cuánto se va gastando en el lote 3?", "¿cuánto se gastó en el lote 3 el año pasado?", "¿cuánto llevo gastado en la campaña de soja 26/27?", "¿cuánto me costó el maíz?". Solo el dueño o el encargado con costos habilitados; si no, responde que no tiene permiso (HU-08).
  - El gasto es el de producción: servicio e insumos de las labores, con el costo guardado al cargarlas (RN-10), y el embolsado. Las anuladas no cuentan. Da el total, por ha limpia y abajo cuánto es de insumos y cuánto de servicios, sin las labores ni los productos: eso es el desglose, que se pide aparte o como mensaje siguiente (pedido del 26/12/2026).
  - Desglose (26/12/2026): "¿me podés discriminar cuánto gasté en servicio y cuánto en insumos?" da el total, el servicio de cada labor y los insumos usados con su cantidad (los 10 de más gasto; el resto, sumado) y, si son varios lotes, el total de cada uno. Una labor que se repitió va en un renglón, con cuántas veces ("Pulverización con mosquito, 2 en cada lote"); la resiembra, aparte de la siembra. "¿Cuánto gasté en insumos?" o "¿cuánto en servicios?" dan solo esa parte. Vale para un lote, un campo, un grano, un período o todo el establecimiento ("¿cuánto gasté en insumos en total?"), también como mensaje que sigue a otro. Si se venía hablando de un lote o un campo (por una consulta o una carga), "en total" sigue siendo de ese; es todo el establecimiento si lo dice o si no se venía hablando de ninguno (pedido del 26/12/2026). No lleva fechas, para no cargar el mensaje: eso es el historial. En un campo con granos distintos o al comparar, dice los dos importes en cada línea. Sin pedirlo, un campo con un solo grano y campaña dice cuánto del total es de cada uno.
  - Un lote sin campaña: su ciclo en curso o, si no tiene, el último cerrado. "El año pasado" es la campaña anterior; "este año", la actual (año agrícola de mayo a abril). Un campo: el ciclo de cada lote, con el total solo si todos son del mismo grano y campaña.
  - Un cultivo sin lote: la campaña de ese grano (sin año, la actual), por lote y en total.
  - Sin lote ni cultivo ("costos totales del establecimiento esta campaña", "la campaña 26/27"): el gasto del establecimiento en el año agrícola, con cada grano por separado, y los lotes en preparación. El gasoil no suma (21/12/2026). El costo por ha es solo de los cultivos, sobre sus ha: los lotes en preparación y los desmontes van aparte (24/12/2026).
  - Con un período ("los costos de este mes del lote molino", "¿cuánto gasté en noviembre?"): lo cargado entre esas fechas. De un lote, sus labores; del establecimiento, las de todos los lotes.
  - Comparar ("comparame el lote 3 con el año pasado", "¿gasté más que en la 25/26?"): un lote, un grano o el establecimiento, en dos campañas, con la diferencia por ha y por labor (comparar es la única respuesta que trae las labores sin pedirlas). Si no queda claro con qué campaña, lo pide; no adivina.
  - Cada línea lleva el costo por ha. Si hay labores con el costo incompleto, suma lo que tienen, avisa que el total puede ser mayor y dice qué le falta a cada una ("falta el precio de Randap", "falta el valor de referencia de Disco desencontrado"), hasta 5.
  - El gasoil y las compras no suman: el gasoil ya está en el precio de cada labor y las compras cuentan cuando el producto se aplica. El desmonte está fuera del bot por ahora (21/12/2026).
  - Con el IVA prendido, abajo va "Aparte, IVA de insumos", con lo de cada alícuota. No está sumado al total. Las consultas de compras y de gasoil también lo dicen (26/12/2026).
  - Lote ambiguo, inexistente o "este lote": igual que en el historial, lista los lotes numerados para elegir.
- **¿Cuánto me deja? (24/12 y 29/12/2026):** "¿cuánto me deja Las 80?", "dame el margen del lote 3", "¿cuánto gané con el girasol?", "¿y si rinde 2.500?", "¿cuánto tengo que sacar para no perder?". Siempre dice cómo se llega: el ingreso (toneladas y precio), los costos (labores e insumos, embolsado, alquiler, cosecha, flete y comisión) y lo que queda, en US$, por ha y en % de lo que entra. Solo quien ve todo (RB-18).
  - **Lote ya cosechado:** usa los kilos que salieron. Lo vendido va a su precio y lo demás al de referencia, como en el panel. También después de cerrar el ciclo; si ya hay otro cultivo, hay que nombrar el grano.
  - **Lote sin cosechar:** es una estimación con rinde normal, y abajo cuánto dejaría con rinde bajo y bueno. Con un rinde dicho ("¿y si rinde 2.500?") prueba ese.
  - El rinde se puede decir en kilos, quintales o toneladas; la respuesta va siempre en kg/ha. Un número chico sin unidad ("si rinde 25") no se adivina: se pregunta.
  - **Varios lotes** ("¿cuánto me dejan los lotes de soja?"): un renglón por lote con lo que deja, lo que entra y lo que cuesta, y el total, con los ya cerrados de la última campaña de cada grano (si les falta algún dato, lo dice). Si el ciclo sigue abierto dice cuánto lleva cosechado ("lleva 30 t") y avisa junto al total que puede cambiar. También avisa si hay costos incompletos.
  - Si algo ya se vendió con precio, no usa la cuenta hecha a mano: dice qué dato falta, como el panel.
  - Si faltan datos, dice cuáles y dónde se cargan. Por WhatsApp no se cambian los números.
  - Avisa si hay labores con el costo incompleto, y qué les falta, o si se cargaron gastos después de guardar la cuenta a mano.
  - **Con un precio dicho (29/12/2026):** "si vendo todo a 380, ¿cuánto me queda?" usa ese precio en lo que falta vender. Lo ya vendido sigue al suyo.
- **Un lote cosechado (29/12/2026):** "contame todo del lote 2", "¿a dónde fue el girasol del lote 3?", "¿lo de Las 80 ya se vendió?". Kilos y rinde, cada carga con su destino y su humedad, y cómo está hoy: vendido, sin vender, alquiler y consumo o pérdida. Lo que salió de una silobolsa mezclada se reparte según lo que puso cada lote. Quien no ve todo no ve comprador ni precio.
- **Comparar la cosecha (29/12/2026):** "¿cuál lote rindió más?", "rinde promedio del girasol por variedad", "los lotes con cipermetrina, ¿rindieron más que los que no?", "¿cuál me dejó más plata en porcentaje de lo que costó?".
  - Se compara: rinde, kilos, humedad, lo que falta vender, lo vendido, margen (total, por ha o sobre los costos), gasto (total o por ha) y costo por tonelada.
  - Entre: lotes, campos, granos, variedades de semilla, con y sin un insumo (un producto o una categoría, como insecticidas), propios y alquilados, y campañas.
  - El promedio son todos los kilos sobre todas las hectáreas. Cada grano va aparte. Entre variedades, insumos o propios y alquilados, la plata va por ha.
  - Con y sin un insumo avisa que es una comparación simple: también influyen el suelo, la lluvia y la fecha.
  - La variedad sale de la semilla cargada en la siembra. Los lotes sin variedad, o con dos, van aparte.
  - El margen lo ve quien ve todo; el gasto, quien ve costos; lo demás, todos (RB-18).
- **Ventas (29/12/2026):** "¿cuánto vendimos?", "¿a qué precio promedio vendí?", "¿cuánto le vendí a Molinos?". Kilos, plata, precio promedio y hasta 8 ventas; avisa las que no tienen precio. El encargado ve solo los kilos.
- **Alquiler en grano (29/12/2026):** "¿cuánto le falta entregar a Sánchez?". Lo que le toca, lo entregado y lo que falta. No cuenta lo pagado en plata.
- **Resumen (29/12/2026):** "¿cómo venimos con la cosecha?", "¿qué falta cosechar de soja?". Por grano: ha y lotes cosechados, kilos, rinde, humedad, vendido, sin vender, cuánto deja y los lotes sin cosecha cargada.
- **Precio de referencia (29/12/2026):** "¿a cuánto está el girasol?". El cargado en Mi Campo y desde cuándo; no es la pizarra. Solo quien ve todo.
- **Lista de lotes:** "pasame los lotes con soja", "¿qué lotes están en preparación?", "¿qué lotes no tienen nada?", "los lotes de La Loma". Con su campo, estado y ha; hasta 25.
- **Lista de productos:** "mandame los productos que tenés", "¿qué herbicidas tengo?". Con su stock, sin precios (la ven dueño y encargado); hasta 20, sin los repuestos.
- **Silobolsas vacías.** Las que se compraron son stock ("¿cuántas silobolsas vacías me quedan?"). El armado ya descuenta una. Usá la carga manual para otros casos, por ejemplo si se rompió una vacía.
- **Silobolsas:** "¿qué silobolsas tengo?" (hasta 10, con el total), "¿cuánto girasol tengo guardado?". Toneladas, dónde está cada una y de qué lotes es; la ven dueño y encargado. Quien ve todo ve además cuánta plata es, al precio de referencia o al que diga ("si vendo el girasol que queda a 380, ¿cuánto me entra?"). También una sola silobolsa ("¿de qué lote es la Casa-01?") o un acopio ("¿cuánto hay en la Unión Agrícola?") (29/12/2026). La semilla no entra: esa es stock.
- **Compras (26/12/2026):** "pasame las compras de la última semana", "¿cuánto glifosato compré?", "¿a cuánto pagué el cletodim la última vez?", "¿qué le compré a Pérez?". Un renglón por producto comprado, con fecha, cantidad, precio en dólares e importe, y el total arriba. Muestra hasta 10 y suma el resto. Sin período, los últimos 30 días; si nombra un producto o un proveedor, el último año. Las compras sin precio se avisan. Lo comprado va al stock: no es el gasto de los lotes, que cuenta lo aplicado. El encargado sin costos ve productos y cantidades, sin precios ni totales (RB-18). El gasoil comprado sigue en su consulta.
- **Ventana para pulverizar (RF-46, 29/12/2026):** "¿cuándo puedo fumigar las 80?", "¿hay ventana para pulverizar en La Loma?". Tramos de 2 a 6 horas en las próximas 48, día por día y empezando por hoy: hasta dos de día, separados por 3 horas o más ("de 8 a 12 h" y "de 15 a 20 h"), y uno de noche (30/12/2026). Cada tramo lleva su día y un renglón por dato: temperatura, viento, ráfagas, Delta T y humedad (30/12/2026). Los avisos (antideriva, inversión térmica) van una sola vez, al final. Cada tramo dice si es "de noche o con poco sol" o "con poco sol desde las 18 h". Con varios campos, cada tramo lleva el nombre del suyo: una respuesta que no entra en un mensaje de WhatsApp sale en varios, sin cortar tramos ni avisos. Si un día no hay, dice por qué. Sin nombrar un lugar, todos los campos con ubicación, hasta 4. Cierra con la fuente y el aviso en una línea: "WeatherAPI.com es un pronóstico general y puede fallar en tu campo." (30/12/2026). Lo ven el dueño y el encargado. Si el campo no tiene ubicación, lo dice.
- **Pronóstico (30/12/2026):** "¿va a llover mañana?", "¿cuánta agua dan para La Loma?". Hoy y los dos días siguientes, con un renglón por dato: lluvia y su probabilidad, temperatura, viento, ráfagas, Delta T y humedad. Usa el mismo pronóstico que Lluvias en el panel. Si un máximo, un mínimo o un total no cubre todo el día argentino, ese dato sale como «sin datos». Si la probabilidad de lluvia es parcial, el porcentaje disponible se indica como «al menos». No llega más lejos, y lo dice. Sin nombrar un lugar, todos los campos con ubicación; los que están a menos de unos 10 km van juntos. Con "quiero fumigar, ¿va a llover mañana?" agrega abajo la ventana para pulverizar. Lo ven el dueño y el encargado.
- **Ubicación de una zona de lluvia (30/12/2026):** el dueño manda la ubicación por WhatsApp (el clip, Ubicación) y el bot pregunta de qué zona es. La guarda en la zona y la usan sus campos, salvo el que tenga una propia. Con varias zonas, las lista numeradas.
  - Se contesta escribiendo o por audio: el número, el nombre o una frase ("esta es la ubicación de la zona de Rivas").
  - Siempre confirma antes de guardar ("¿La guardo en la zona Rivas?"), también si se eligió por el número o el nombre exacto. Solo guarda con un "Sí". Si lo dicho puede ser más de una zona, pregunta cuál.
  - Si se nombra un campo, propone la zona de ese campo y espera el "Sí". Con dos zonas, pregunta cuál. Sin zona, lo dice y muestra la lista. Con "No" se elige otra.
  - Si no entiende la respuesta, repite la pregunta y sigue esperando, hasta 30 minutos. "Cancelar" la cierra. Una carga o una consulta en el medio también: hay que mandar la ubicación de nuevo.
  - Si la zona ya tenía ubicación, la cambia y lo dice. Con una carga esperando el "Sí" no se guarda: pide que la mande después.
  - La ubicación propia de un campo se carga solo en el panel, en Campos y lotes, Editar.
- **Quién cargó algo (RF-38):** "¿quién cargó la pulverización de hoy del lote frente?", "¿quién anotó la lluvia de ayer?". Quién, desde dónde (bot o panel) y cuándo; sin período, los últimos 60 días. **Solo el dueño** (pedido del 15/12/2026): al encargado le responde que eso lo ve solo el dueño.
- **Charla reciente:** el modelo recibe los campos con sus lotes, los cultivos, la fecha y los últimos mensajes de la misma persona (30 minutos, hasta 6), para entender lo que sigue a una pregunta ("¿y en el lote 5?", "el lote molino del campo Casa"). Los números siempre los calcula el sistema (RB-17).
- **Respuestas durante una confirmación:** "sisi cargalo", "eh, sí, sí, Carlos" o "no no, dejalo" se entienden. Si llega otra carga, queda anotada para después de la que se está confirmando; si llega una consulta, se responde y se recuerda la pregunta pendiente.
- **Sin inteligencia artificial** (25/12): los saludos, "gracias", "👍", "chau" y "¿qué podés hacer?" se contestan con textos fijos, sin costo. Con una carga sin confirmar, "gracias" o "👍" no la cargan ni la cancelan: repite la pregunta. "Sí, gracias" sí la carga.
- **Formato:** en WhatsApp las respuestas llevan negritas en los rótulos y unos pocos emojis: uno del tema (🌱 siembra, 💦 pulverización, 🌿 fertilización, 🚜 otras labores, 🌧️, 🛒, ⛽, 🌾 silobolsas; en la cosecha, el rinde y el margen, el del grano: 🌻 girasol, 🫘 soja, 🌽 maíz, 🌾 los demás), ✅ en lo cargado, ⚠️ en el aviso y como mucho dos más (🗓️ período, 💰 plata, 🚜 detalle por labor, 👉 lo que hay que contestar o dónde seguir). Los productos de una labor se muestran solo por hectárea, sin el total usado (21/12/2026). La consulta de gasto va en un esquema: el lugar (lote y campo), la campaña o el período, el total y su costo por ha entre dos líneas «---», y abajo insumos y servicios, cada uno en su renglón. En negrita solo el lote o el campo, el total, su costo por ha y lo que separa servicios de insumos (además del «Ojo:»); la campaña en curso no se aclara (26/12/2026). El texto que queda en la base es el liso.
- Cualquier otra consulta (por ejemplo, el dólar o la pizarra) **todavía no**: responde que no está disponible y dice qué sí se puede preguntar.

## Qué no hace todavía

- Los mensajes de cosecha, envío o venta mandados antes del 28/12/2026 quedaron guardados, pero no se cargan solos: hay que mandarlos de nuevo. Antes conviene mirar si esas silobolsas ya están cargadas; si coinciden, el bot pregunta. Una cosecha nunca se carga como labor "otra".
- Cambiar el precio de referencia por el bot: se hace desde el panel.
- Charla o preguntas generales (consejos): no conversa (RB-27).
- Corregir otras cargas (no labores) de otra persona, hechas en el panel o de hace más de 7 días: desde el panel.
- Mensajes que llegan más de 30 minutos después de mandados (por ejemplo, sin señal): los descarta sin responder. Los que quedaron en espera de que se confirme otra carga no se descartan.
- Límite: 150 mensajes por persona por día.
- Audios de más de 3 minutos (o de más de 25 MB): los guarda pero no los transcribe, y pide que se manden en partes o por escrito.

## Cómo probar

1. Probar cada tipo de carga con un audio natural, como se hablaría en el campo, no dictado.
2. Probar errores a propósito: un lote mal nombrado, un producto por marca, una unidad equivocada, una corrección ("no, fueron 30").
3. Si se traba o responde algo raro, anotar la hora y el texto en `pendientes.md`. Con eso se busca la conversación completa en la base (`mensaje_bot` y `evento_bot`).
4. **¿Transcripción o backend?** Si el texto transcripto ya está mal (palabras cambiadas), es la transcripción. Si el texto está bien y el bot no lo entendió, es el backend o el modelo.
