# Decisiones que faltan pasar al Google Doc

El documento que manda es el Google Doc "MiC - Documento de Diseño". Acá queda **solo lo decidido que todavía no está ahí**. Al pasar un punto, se borra de este archivo y se actualiza `diseno.md`.

**Falta pasar lo del 25/12/2026, que está abajo.** Todo lo decidido entre el 13/12 y el 24/12 está en el Doc: cada decisión en el "Registro de decisiones", con su fecha, y las reglas en su requisito.

El código, las migraciones y otros documentos que nombran este archivo, o `decisiones-13-12.md`, `decisiones-15-12.md`, `decisiones-17-12.md` o `decisiones-18-12-cuenta.md`, se refieren a esas decisiones: se buscan por fecha en `diseno.md`. El detalle completo (textos anteriores, motivos y los términos aprobados el 19/12) está en el historial de git de este archivo.

---

## 29/12/2026: simplificar y unificar el panel

> **RF-43, se agrega.** La franja del logo tiene una lupa que busca lotes, productos, pantallas y cargas. Encuentra solo lo que cada persona puede ver (RB-18). En la compu, Más no repite lo que está en la barra.

> **RF-47, se cambia.** «¿Cuánto me deja?» y «Calculadora» pasan a llamarse siempre «Cuentas de rendimiento», en el panel y cuando el bot dice dónde cargar un dato. Al bot se le sigue preguntando igual.

> **RF-39, se agrega.** Los totales se muestran sin centavos y los valores por ha con dos decimales y la aclaración "por ha". Es solo cómo se muestran: se guardan y se suman exactos. En Gastos, "En preparación" es un renglón con el total que se abre y muestra los lotes. En la ficha del lote el gasto está una sola vez, con el detalle plegado; cada tipo de labor se abre y muestra la fecha y el costo de cada una.

#### Registro de decisiones, filas nuevas

| 29 Dic 2026 | «Cuentas de rendimiento» es el único nombre (dueño, RF-47) | Había tres nombres para lo mismo |
|---|---|---|
| 29 Dic 2026 | Totales sin centavos, por ha con dos decimales y siempre "por ha" (dueño, RF-39) | El mismo valor se veía distinto según la pantalla, y no se entendía qué era por ha |
| 29 Dic 2026 | Servicios, insumos y otros van en ciruela (dueño, RF-43) | Usaban colores de cultivos |

## 29/12/2026: el bot dice cómo se llega al margen

> **RB-17, se agrega.** Cuando el bot habla de lo que deja un lote dice siempre el ingreso (toneladas y precio), los costos por tipo y lo que queda, en US$, por ha y en % de lo que entra. Si el lote ya se cosechó usa los kilos que salieron, lo vendido a su precio y lo demás al de referencia (RN-22). Con varios lotes, un renglón por lote y el total.

El % es sobre lo que entra. La calculadora general del panel lo muestra sobre lo que se pone: falta definir si se unifican.

## 28/12/2026: tope de pedidos del panel

> Cada cuenta del panel puede hacer hasta 300 pedidos por minuto (eran 60, de la revisión de seguridad del 14/12). Si se pasa, el panel sigue mostrando los datos que ya tiene y reintenta solo las lecturas; las cargas, nunca (RNF-01).

## 28/12/2026: cosecha y granos

Reglas acordadas ese día para cargar la cosecha. **Cambia RN-06, RN-20, RN-22, RN-33, RB-18 y RB-24, y adelanta RF-41.** Joni la revisó el 28/12 y lo que marcó está corregido.

#### RN-06, vuelve

> El grano puede salir vendido directo del lote, sin pasar por una silobolsa ni por un acopio (28/12/2026).

#### RN-20, se agrega

> La cosecha se carga con los kilos de la balanza de la tolva y a dónde fueron: silobolsa, acopio o vendido. El rinde es lo cosechado sobre las ha limpias del ciclo. Si al vaciar la bolsa pesa distinto, no se corrige. Las silobolsas cargadas antes suman al rinde de su lote de origen; si la cosecha que se carga parece la misma, se pregunta y se unen, para no contarla dos veces. El día del cierre, la cosecha va al ciclo que cierra. Si la tarifa de embolsado se carga después, completa las cosechas que quedaron sin ese costo (28/12/2026).

#### RN-22, cambia

> El margen del ciclo usa el precio real de lo vendido, y el de referencia para lo que falta vender. Condición 2 no lleva flete (28/12/2026).

#### RN-33, se agrega

> Una silobolsa armada con una cosecha se llama por el lugar y un número (Isleta-01, Casa-02). Puede tener grano de varios lotes: se guarda cuánto puso cada uno, y lo que sale se reparte en esa proporción. Al avisar que quedó vacía, lo que sobra sale del stock. El alquiler pagado con grano baja el stock y en el margen se resta una sola vez. Si sale más de lo que hay, lo que falta no se le carga a ningún lote y queda para revisar (28/12/2026).

#### RB-24, reemplaza

> El bot carga cosechas, envíos, ventas, alquileres pagados con grano, consumos o pérdidas y silobolsas vacías, con confirmación. Lo que falte lo pregunta; el precio se puede dejar para después. Guarda lo que mostró: si algo cambió antes del "Sí", vuelve a preguntar (28/12/2026).

#### RN-33, se agrega

> El grano guardado se cuenta por campaña: no se suma el de un año con el de otro, y una silobolsa con grano de una campaña no recibe el de otra. Si no se sabe de qué lote salió, queda sin campaña. En un acopio, lo que sale se reparte según lo que hay de cada una (28/12/2026).

#### RB-18, se agrega

> De una venta de grano, el encargado ve los kilos. El precio, el comprador y la condición los ve solo si el dueño le deja ver todo (28/12/2026).

#### Quedan como están

Acordado con Maxi el 28/12. Falta confirmar si en condición 2 tampoco hay comisión.

- **Flete del grano guardado (RN-22):** el margen le descuenta el flete estimado también a lo que no salió. En condición 2 no descuenta flete ni comisión.
- **Precio de referencia (RN-22):** queda fijo al cerrar el ciclo, y lo reemplaza el real a medida que se vende.
- **Reparto y sobrante (RN-33):** el reparto vale también en el acopio. Al vaciar una silobolsa, el sobrante sale del stock y no se cobra.

#### Registro de decisiones, filas nuevas

| 28 Dic 2026 | Vuelve la venta directa desde el lote (RN-06) | Pasa en el campo: el camión va derecho al puerto |
|---|---|---|
| 28 Dic 2026 | El margen del ciclo usa el precio real de lo vendido (RN-22) | Es lo que de verdad entró. Mientras no se vende, va el de referencia |
| 28 Dic 2026 | Lo que sale de una bolsa mezclada se reparte según lo que puso cada lote (RN-33) | Mezclar lotes en una bolsa es común y no se sabe de cuál es el grano que sale |
| 28 Dic 2026 | La venta guarda la condición (1 si no se dice otra cosa) y en los reportes aparece como cualquier otra (RN-33) | Se sabe recién al vender |

---

## 25/12/2026: dosis, concentración y semilla en el bot

Sale de las conversaciones del 23 al 25/12. **Todavía no está en el Google Doc.**

#### RB-08, se agrega

> Si se dice una cantidad sin aclarar si es por ha o el total, y puede ser cualquiera de las dos, se pregunta "¿por ha o en total?" (25/12/2026).

#### RB-26, se agrega

> Si se dice una concentración que el producto encontrado no tiene, no se elige solo: va la lista con "Ninguno, crearlo nuevo". Si la persona corrige la concentración, se toma esa y se conserva la dosis (25/12/2026).

#### RB-29, se agrega

> Si el producto todavía no se usó, se señala una dosis de menos de 0,005 o de más de 20 l o kg por ha (600 en fertilizantes). Una siembra sin semilla también se avisa (25/12/2026).

#### Registro de decisiones, filas nuevas

| 25 Dic 2026 | El bot pregunta "¿por ha o en total?" y avisa una dosis imposible aunque el producto no tenga usos anteriores (RB-08, RB-29) | "100 cc de Curanto" quedó cargado como 1,3 cc por ha |
|---|---|---|
| 25 Dic 2026 | La concentración dicha no se cambia sin preguntar (RB-26) | "Glufosinato 80%" quedaba en 20% y corregirlo llevó seis mensajes |
| 25 Dic 2026 | Saludos, agradecimientos y "¿qué podés hacer?" se contestan con textos fijos (RB-27) | Baja el costo y la demora |

---

## 25/12/2026: el Historial muestra 6 meses

**Antes:** los últimos 30 días y 3 cargas a la vista. La siembra de algodón de Zago (6/11) no aparecía.

#### RF-38, se agrega

> Sin filtros muestra los últimos 6 meses, de a 15 cargas, con un botón "Mostrar más" (25/12/2026).

#### Registro de decisiones, fila nueva

| 25 Dic 2026 | El Historial muestra los últimos 6 meses, de a 15 cargas (RF-38) | Con 30 días, una siembra de hace un mes y medio parecía perdida |
|---|---|---|

---

## 26/12/2026: correcciones del panel, etapa 1

**Antes:** el gasto por ha del establecimiento dividía también lo gastado en lotes en preparación y en desmontes por las ha de los cultivos, y daba de más. La lluvia desde la siembra contaba desde la última siembra en una pantalla y desde la primera en otras. Al cerrar un lote se perdía su cuenta de margen.

#### RN-15, se agrega

> El costo por ha del establecimiento es solo lo de los cultivos sobre sus ha. Los lotes en preparación y los desmontes suman en el total y se muestran aparte (26/12/2026).

#### RN-29, se agrega

> Al cerrar un lote, su cuenta de margen guardada queda para mirar, con el precio y el flete que regían el día del cierre. No se edita, y un precio posterior no la cambia (26/12/2026).

#### RF-35, se agrega

> La lluvia desde la siembra cuenta desde la primera siembra del ciclo, y siempre se muestra desde qué día. Se puede contar desde otra siembra u otra fecha. Sin nada cargado dice "Sin lluvias cargadas"; "0 mm" es solo si alguien cargó un cero (26/12/2026).

#### RF-37, se agrega

> Los valores sin cargar van primero, y quien ve costos sabe cuántas labores de la campaña quedaron sin costo por cada uno (26/12/2026).

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | El costo por ha del establecimiento es solo de los cultivos (RN-15) | Mezclaba gastos de lotes sin sus ha en la cuenta |
|---|---|---|
| 26 Dic 2026 | La cuenta de margen de un lote cerrado se conserva, con el precio del día del cierre (RN-29) | Al cerrar el lote se perdía |
| 26 Dic 2026 | La lluvia se cuenta desde la primera siembra (RF-35) | Dos pantallas daban números distintos |
| 26 Dic 2026 | El detalle de una labor muestra el precio de cada producto y del servicio con que se costeó (RN-10, RB-18) | No se podía revisar de dónde salía el costo |

---

## 26/12/2026: Stock en una pantalla y Calcular aplicación, etapa 2 del panel

**Antes:** el stock estaba en Productos y para cuántas ha daba, en otra pantalla. Esa pantalla restaba las órdenes pendientes del stock, también la del mismo lote, y no llevaba a ningún lado.

#### RF-03, se agrega

> En el panel, Stock de insumos junta todo por tipo. Cada producto dice cuánto queda, su precio de referencia y para cuántas ha da con la última dosis usada en el último año; si no se usó, no dice nada. Quien ve costos ve además cuánto vale cada tipo y el total, a precio de referencia. Lo que está en negativo vale cero y queda marcado; lo que no tiene precio no suma y se avisa. El gasoil a favor va en litros (26/12/2026).

#### RF-48, reemplaza el texto

> Calcular aplicación. Se elige el lote (desde un lote ya viene elegido) y sus ha salen de ahí; si no se hace entero, se escribe la parte. La dosis de cada producto dice cuánto lleva. Al lado va lo que hay en stock y, si no alcanza, cuánto falta: es solo para saber y no frena. Lo de las órdenes pendientes no se resta, se avisa; si la orden es del mismo lote, lo dice. "Crear orden" guarda la orden para el plaguero ahí mismo, con el tanque y el caldo de Valores de referencia, que se pueden cambiar. "Cargar" abre esta misma pantalla: hay una sola forma de armar una orden, y toda orden lleva un lote. Lo que lleva y lo que falta se redondean para arriba, y las bolsas van enteras. Con semillas es solo la cuenta. Ni la cuenta ni la orden descuentan stock (26/12/2026).

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | El stock y para cuántas ha da van en una sola pantalla, por tipo (RF-03) | Había que mirar dos pantallas para saber lo mismo |
|---|---|---|
| 26 Dic 2026 | Calcular aplicación reemplaza a "¿Para cuántas ha alcanza?" y arma la orden (RF-48) | La cuenta se hacía en una pantalla y se volvía a escribir en la orden; ahora es una sola |
| 26 Dic 2026 | Lo de las órdenes pendientes se avisa y no se resta (RF-48) | Al calcular un lote con su orden hecha, la restaba dos veces |

---

## 26/12/2026: Inicio, Más y encabezados, etapa 3 del panel

**Antes:** el encabezado con el paisaje ocupaba buena parte del celular, y en Inicio lo que había que resolver (el stock en negativo) quedaba al final, atrás del gasoil y las silobolsas.

#### RF-43, reemplaza lo que dice de Más y de Inicio

> Más agrupa análisis (con ¿Cuánto me deja? primero), trabajo y existencias, configuración y la cuenta. Compras y Gasoil son una sola entrada, y adentro se pasa de una a la otra. Inicio muestra, en este orden: las órdenes pendientes, con "Nueva orden" (sin pendientes, queda ese renglón); hasta tres productos con stock en negativo y el enlace al resto; un renglón con lo que falta completar (productos sin precio y, para quien ve costos, labores con costo incompleto); las hectáreas por cultivo; los últimos trabajos; la lluvia, y el gasto de la campaña (solo quien ve costos). El gasoil, las silobolsas y las consultas de planificación están en Más. Cada pantalla lleva arriba una franja finita con el volver y el título; el paisaje queda solo en Inicio, en la compu (26/12/2026).

#### RF-47, se corrige

> A «¿Cuánto me deja?» ya no se entra desde Inicio: se entra desde Más, la barra de la compu, el lote y Comparar lotes (26/12/2026).

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | Inicio muestra primero lo que hay que hacer (órdenes y stock en negativo) y después el campo (RF-43). Reemplaza el orden del 24/12 | Lo urgente quedaba al final, y el gasoil y las silobolsas no se miran todos los días |
|---|---|---|
| 26 Dic 2026 | El encabezado pasa a ser una franja finita; el paisaje queda en Inicio, en la compu (RF-43). Reemplaza el del 24/12 | En el celular los datos empezaban muy abajo |
| 26 Dic 2026 | Compras y Gasoil son una sola entrada en Más (RF-43) | Menos renglones para elegir |

---

## 26/12/2026: la orden de trabajo sale de la aplicación

**Antes:** si alguien cargaba una aplicación y después pedía la orden, el bot no se acordaba de los datos. "Vamos a fumigar" se tomaba a veces como hecho y a veces como orden.

#### RF-46, se agrega

> También se arma la orden de una aplicación ya cargada o que se está confirmando, sin repetir los datos. Si la aplicación quedó cargada, la orden figura como hecha con esa labor y no mueve stock ni costos otra vez (26/12/2026).

#### RB-08, se agrega

> Si no queda claro si una aplicación ya se hizo ("vamos a fumigar", "cargar una aplicación"), el bot pregunta si arma la orden de trabajo, la carga como hecha o las dos cosas. Lo dicho en pasado se carga como hecho, sin preguntar (26/12/2026).

#### Registro de decisiones, fila nueva

| 26 Dic 2026 | El bot pregunta si es una orden o ya se aplicó cuando no está claro, y arma la orden con los datos de la aplicación (RF-46, RB-08) | Había que repetir todos los datos y el bot se confundía |
|---|---|---|

---

## 26/12/2026: alquiler por campo y referencias por cultivo, etapa 4 del panel

**Antes:** si el campo era propio o alquilado se escribía en la calculadora de cada lote, y los rindes, la cosecha y el gasto se ponían a mano cada vez.

#### RF-01, se agrega

> Cada campo se marca, por campaña, como propio, alquilado en kilos por ha de un grano, o alquilado por un % de lo cosechado. Si no se cargó, dice "Sin definir": no se toma como propio. Lo ve quien ve todo y lo cambia el dueño. Un campo con alquiler cargado no se borra: se archiva (26/12/2026).

#### RF-37, se agrega

> Por cultivo y por establecimiento: el rinde malo, el normal y el bueno (kg por ha), la cosecha (US$ por ha) y el gasto total por ha de la campaña, sin la cosecha ni el alquiler. Arranca con rindes iguales para todos: Soja 1.500, 2.200 y 3.000; Girasol 1.300, 1.900 y 2.500; Maíz 3.500, 4.500 y 6.000; Trigo 800, 1.200 y 2.000; Sorgo 1.200, 1.700 y 2.300. Para esos cinco, la cosecha arranca en US$ 60 por ha y el flete y comisión en US$ 56 por tonelada, que también se cambia acá y es el mismo de la calculadora. Los ve quien ve todo y los cambia el dueño (26/12/2026).

#### Modelo de datos, tablas nuevas

> `alquiler_campo` (campo, campaña, modo, kilos por ha y grano, o %) y `referencia_cultivo` (cultivo, tres rindes, cosecha y gasto total). Un cambio es una fila nueva y rige la última (RN-29). `cultivo` suma los predeterminados: los tres rindes, la cosecha y el flete y comisión.

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | El alquiler se carga una vez por campo y campaña, no en cada lote (RF-01) | Se repetía en todos los lotes del mismo campo |
|---|---|---|
| 26 Dic 2026 | Rindes, cosecha y gasto total de referencia por cultivo, en cada establecimiento (RF-37) | Para que ¿Cuánto me deja? dé un resultado sin escribir nada |
| 26 Dic 2026 | Predeterminados para todos los establecimientos: cosecha US$ 60 por ha y flete y comisión US$ 56 por tonelada (RF-37). Cada uno los cambia | Son valores supuestos, para arrancar |

---

## 26/12/2026: ¿Cuánto me deja? con los datos del lote, etapa 5 del panel

**Antes:** la calculadora arrancaba vacía en cada lote, y el precio que se ponía ahí cambiaba el de todos los lotes del mismo grano.

#### RF-47, se reemplaza cómo se hace la cuenta

> «¿Cuánto me deja?» tiene dos solapas (26/12/2026). **Datos del lote:** no se escribe nada. Usa el precio de venta, el flete, los rindes y la cosecha de referencia del cultivo, lo ya gastado en labores, lo que falta gastar (el gasto total de referencia menos lo gastado, nunca menos de cero) y si el campo es propio o alquilado. Muestra de qué día es el precio. Si falta un dato no da un margen: dice cuál falta y lleva a cargarlo. **Hecho a mano:** arranca con esos datos y se cambia lo que se quiera; vale solo para esa cuenta. La lista de lotes muestra la de los datos del lote o, si le falta algo, la hecha a mano, y lo aclara.

> El alquiler en kilos del mismo grano se resta de lo cosechado. En kilos de otro grano se pasa a dólares con el último precio cargado de ese grano, sin descontar flete. En un lote cerrado no falta gastar nada y quedan los valores del día del cierre.

#### RN-29, se corrige

> El precio de venta y el flete de un grano se cambian en Valores de referencia, por cultivo. Lo que se pone en una cuenta hecha a mano no los cambia (26/12/2026).

#### Bot, consulta de margen

> Usa la cuenta de los datos del lote o, si le falta algo, la hecha a mano, y lo aclara. Si no hay ninguna, dice qué falta cargar (26/12/2026).

#### Modelo de datos

> `proyeccion` suma el precio de venta y el flete y comisión de la cuenta hecha a mano.

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | ¿Cuánto me deja? da un resultado sin escribir nada, con los datos del lote (RF-47) | Había que llenar todo a mano en cada lote |
|---|---|---|
| 26 Dic 2026 | Lo que se cambia en la cuenta hecha a mano vale solo para esa cuenta (RF-47, RN-29) | Probar un precio cambiaba el de los otros lotes |
| 26 Dic 2026 | Si falta un dato no se muestra un margen (RF-47) | Un margen a medias confunde |

---

## 26/12/2026: tipo de cambio de la tarde

**Antes:** la descarga corría a las 10:05 y a las 14:55, y a las 14:55 DolarApi todavía daba el valor de la mañana.

#### RN-16 y RF-21, se agrega

> Además se descarga a las 16:00 y a las 19:15, de lunes a viernes, para tener el valor de la tarde (26/12/2026).

#### Arquitectura, "Tarea programada", se corrige

> Descarga el tipo de cambio (dólar divisa, mayorista) a las 10:05, 14:55, 16:00 y 19:15, de lunes a viernes. La corre la base, con pg_cron.

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | El tipo de cambio se descarga también a las 16:00 y a las 19:15 (RF-21, RN-16) | A las 14:55 la fuente todavía da el valor de la mañana |
|---|---|---|

---

## 26/12/2026: IVA de insumos y gasoil

**Antes:** no se hablaba de IVA en ninguna parte. Los precios se guardaban como se decían.

#### RN-01, se agrega

> Los costos se guardan y se suman sin IVA. Si el establecimiento prende "Mostrar IVA", el panel y el bot lo calculan al mostrarlo: 21% en insumos y gasoil, 10,5% en fertilizantes. No llevan los servicios, los desmontes, el embolsado ni la semilla de uso propio. Prenderlo o apagarlo no cambia ningún costo (26/12/2026).

> En una compra va una sola vez, al final: costo, IVA de cada alícuota y total con IVA. En una labor, un lote, una campaña o un período va aparte, solo el de los insumos aplicados, y no se suma al total (26/12/2026).

#### RN-04, se agrega

> El precio de referencia es sin IVA. Al cargar una compra se puede decir que los precios traen el IVA incluido: se les saca y se guarda también el que se dijo (26/12/2026).

#### RF-37, se agrega

> En Configuración, el dueño prende o apaga "Mostrar IVA" para todo el establecimiento, en el panel y en WhatsApp. Arranca apagado, y apagado no aparece en ninguna parte (26/12/2026).

#### RF-45, se agrega

> El precio del gasoil trae el IVA incluido, salvo que se diga lo contrario. El IVA va en la compra, no en lo que trajeron, y no entra al lote (26/12/2026).

#### RB-18, se agrega

> El IVA lo ve solo quien ve costos (26/12/2026).

#### Modelo de datos

> `establecimiento.muestra_iva`; `compra_item.precio_con_iva`, el precio dicho si traía el IVA adentro; `combustible.precio_con_iva`, si el precio dicho lo trae.

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | El IVA de insumos y gasoil se muestra si el dueño lo prende; los costos siguen sin IVA (RN-01, RF-37) | Algunos productores lo quieren ver y otros hacen la cuenta al final |
|---|---|---|
| 26 Dic 2026 | Los fertilizantes van al 10,5% y el resto al 21%, en renglones separados (RN-01) | Son alícuotas distintas |
| 26 Dic 2026 | En el lote va aparte y sin sumar (RN-01) | Se suma lo que tiene IVA con lo que no, y se contaría dos veces |
| 26 Dic 2026 | Lo ya cargado se toma como insumos sin IVA y gasoil con IVA (RN-04, RF-45) | Es como se venía cargando |

---

## 26/12/2026: la misma labor en varios lotes desde el panel

**Antes:** RF-08 hablaba de varios lotes solo por el bot ("con un solo mensaje"). En el panel se cargaba de a uno.

#### RF-08, se agrega

> En el panel, la carga de labor permite elegir varios lotes: queda una carga por lote, se guardan todas o ninguna, y las hectáreas se ven y se corrigen por lote. Desde el detalle de un lote, "Agregar laboreo" abre la carga con ese lote elegido (26/12/2026).

> Un total (cantidad de un insumo o costo) dicho para varios lotes se reparte según las hectáreas de cada uno, las partes suman exactamente el total y el reparto se ve antes de guardar. Los productos en bolsas se reparten en bolsas enteras (26/12/2026).

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | En el panel, los totales se reparten según las ha y se muestran antes de guardar (RF-08, RB-05) | Pedido del equipo; a revisar: la alternativa es no aceptar totales con varios lotes |
|---|---|---|
| 26 Dic 2026 | Las bolsas de un total se reparten enteras (RN-13) | Redondear para arriba lote por lote descontaría más bolsas de las usadas |

## 26/12/2026: silobolsas, repuestos y otros como insumos

**Antes:** por unidad se contaban solo los repuestos, y ni el panel ni el bot dejaban crearlos ni comprarlos. Las silobolsas no eran un insumo.

#### RN-14, se corrige

> La unidad (litros o kilos; bolsas para semillas; unidades para repuestos y silobolsas; en "otro", litros, kilos, unidades o metros) se elige al crear el producto y todas sus cargas se hacen en esa unidad. Categorías: herbicida, insecticida, fungicida, coadyuvante, fertilizante, semilla, silobolsa, repuesto u otro (26/12/2026).

#### RN-03, se agrega

> En repuestos, silobolsas y otros el nombre es el que carga el usuario. Lo mismo comprado de nuevo (sin distinguir mayúsculas, tildes ni singular y plural) se suma a la misma fila; si se parece pero puede ser otra cosa (otra medida, otro modelo u otro vehículo), se pregunta. Un repuesto se distingue por su nombre, modelo y rodado (26/12/2026). El modelo es un código y se compara tal cual ("Ranger XLS" no es "Ranger XL"). Si puede ser más de uno, o se llama igual pero es de otra categoría (una "Urea" cargada en otros y la urea fertilizante), también se pregunta.

#### RN-36, se agrega

> Lo que se cuenta por unidad o por metro tampoco es insumo de una labor (26/12/2026).

#### RF-04, se agrega

> Al comprar, en el panel y en WhatsApp, se pueden agregar silobolsas vacías, repuestos (con tipo y modelo, y rodado en las cubiertas) y cualquier otra cosa con la unidad que corresponda ("paragolpes Hilux" por unidad, "arena" en kilos) (26/12/2026).

#### RF-19, se agrega

> El uso de una silobolsa, un repuesto u otro se carga en el panel o por WhatsApp ("se usó 1 silobolsa"), descuenta del stock y se puede anular. Si el stock queda negativo, se avisa y se marca para revisar (26/12/2026). El costo de lo usado va a los costos del establecimiento, no al de un lote (dueño, 27/12/2026).

#### Modelo de datos

> `producto.categoria` suma `silobolsa` (en el catálogo, sus códigos empiezan con 9) y `producto.unidad` suma `m`. `movimiento_stock` suma el origen "uso" (silobolsas y otros); el de los repuestos sigue siendo "uso de repuesto".

#### Registro de decisiones, filas nuevas

| 26 Dic 2026 | Silobolsas es una categoría de insumo, por unidad (RN-14) | Se compran y hay que saber cuántas quedan |
|---|---|---|
| 26 Dic 2026 | "Otro" admite litros, kilos, unidades o metros (RN-14) | Para comprar cosas que no son agroquímicos ni repuestos (caño, alambre) |
| 26 Dic 2026 | Silobolsas y "otros" pagan IVA 21% (dueño) | Confirmado |
| 26 Dic 2026 | El uso se carga a mano; armar una silobolsa de grano no descuenta una vacía (dueño) | Para saber lo que queda sin adivinar qué se usó |
| 26 Dic 2026 | Lo comprado de nuevo se suma a la misma fila (dueño) | No juntar stock repartido en filas repetidas |
| 27 Dic 2026 | El costo de las silobolsas y los "otros" que se usan va a los costos del establecimiento (dueño) | También el de los repuestos (RF-19). Va en un renglón propio, con el costo del momento, y nunca en un lote ni en el costo por ha. Lo usado sin precio se completa solo cuando el producto tiene uno, como en las labores |

---

## 28/12/2026: valor de referencia actual, servicio propio o contratado y correcciones del bot

**Antes:** una labor usaba el valor de referencia que regía en su fecha. Tres rolos picadores del 5 al 7/12, cargados el 26/12, tomaron US$ 4, un precio que ya se había corregido a US$ 15.

#### RN-29, reemplaza "Una labor usa el valor que regía en su fecha y, si es anterior al primer valor cargado, usa ese primero"

> Una labor usa siempre el valor de referencia actual, aunque su fecha sea anterior. El costo de lo ya cargado no cambia (RN-10). Si una labor se corrige, conserva el precio que tenía, aunque cambien la fecha o las hectáreas; si se escribe un precio nuevo, vale ese; si cambia el tipo de labor y no se escribe precio, va el de referencia actual (28/12/2026).

#### RN-17, reemplaza "el que regía en la fecha de la labor, RN-29"

> el actual, RN-29

#### RN-35, reemplaza "Una labor no se edita: se anula y se vuelve a cargar"

> Una labor se puede editar, desde el panel o por el bot. Por dentro se anula y se carga la corregida en el mismo paso, unidas entre sí: se revierten y se vuelven a calcular el stock y los costos, y la anterior queda en el historial (RN-09). La edita quien la puede anular: el dueño, todas; el encargado, las suyas; nadie en un ciclo cerrado (28/12/2026).

#### RN-31, se agrega

> Al corregir la fecha de una siembra se conserva la campaña de su ciclo solo si la fecha nueva cae en el mismo año agrícola (28/12/2026).

#### RN-11 y RF-10, se agrega

> Al editar una labor se puede escribir el costo también con servicio propio, para arreglar un valor mal cargado. Al cargar, solo con servicio contratado. Quien no ve costos y deja el costo vacío mantiene el que tenía, aunque pase de contratado a propio (28/12/2026).

#### RF-10, se agrega

> El panel, la confirmación del bot y el historial del bot dicen "Servicio propio" o "Servicio contratado". En la carpida manual y en "otra" no se pregunta, así que solo se dice si figura contratada (28/12/2026).

#### RB-08, se agrega

> Corregir o anular busca entre todas las cargas propias de los últimos 7 días, no solo las últimas 8. Una labor se encuentra además por el lote, la labor y el día que se nombren, hasta un año atrás y aunque se haya cargado en el panel. Una corrección que no cambia nada no se guarda. Si se dice que se compró gasoil y que trajeron una parte, son dos cargas. Si se nombran varios lotes y uno no se reconoce por su nombre pero sí por sus hectáreas, se toma y no se saltea (28/12/2026).

#### Registro de decisiones, filas nuevas

| 28 Dic 2026 | Una labor usa el valor de referencia actual, sin mirar su fecha (dueño, RN-29, RN-17). Reemplaza la del 26/11 | Las labores se cargan días después, y el precio viejo suele ser uno mal cargado |
|---|---|---|
| 28 Dic 2026 | Una labor se puede editar; por dentro se anula y se carga la corregida (dueño, RN-35). Reemplaza la del 25/11 | Es más simple que anular y cargar todo de nuevo, y conserva el historial |
| 28 Dic 2026 | Corregir una labor conserva el precio que tenía; con otro tipo de labor y sin precio nuevo, va el de referencia actual (dueño, RN-10, RN-29) | Arreglar las hectáreas o la fecha no tiene que cambiar lo que costó |
| 28 Dic 2026 | Se dice "Servicio propio" o "Servicio contratado" en el bot y en el panel (dueño, RF-10) | No se podía saber cómo se había hecho una labor ya cargada |

---

## 28/12/2026: armar una silobolsa descuenta una vacía

**Antes:** el uso de la vacía se cargaba a mano. Quien compraba silobolsas y armaba una no veía el gasto en ningún lado.

#### RF-19, se agrega

> Armar una silobolsa de grano descuenta del stock la vacía que se usó, con su costo del momento, y suma en el gasto del establecimiento, no en el del lote. Si hay una sola clase se propone esa; si hay más, se pregunta; si no hay ninguna, no se descuenta. Anular la silobolsa devuelve la vacía. El uso a mano sigue para las que se usan en otra cosa o se rompen. Comprarlas no es gasto hasta que se usan (28/12/2026).

#### Registro de decisiones, fila nueva

| 28 Dic 2026 | Armar una silobolsa descuenta una vacía y suma al gasto del establecimiento (dueño, RF-19). Reemplaza la del 26/12 | Había que cargar lo mismo dos veces, y si no, el gasto no aparecía |
|---|---|---|

---

## 29/12/2026: el alquiler en kilos se paga una vez por campaña

**Antes:** si un lote tenía dos cultivos en la misma campaña, el margen de cada uno restaba el alquiler entero.

#### RN-22 y RF-47, se agrega

> El alquiler en kilos por ha se paga una sola vez por campaña. Si el lote tuvo más de un cultivo en esa campaña, se reparte en partes iguales entre ellos. El alquiler en porcentaje no se reparte: sale de lo que dio cada cultivo (29/12/2026).

#### Registro de decisiones, fila nueva

| 29 Dic 2026 | El alquiler en kilos se reparte en partes iguales entre los cultivos de la campaña (dueño, RN-22, RF-47) | Se restaba entero en cada uno: el lote pagaba dos veces |
|---|---|---|

---

## 27/12/2026: Inicio, "el campo primero"

**Antes:** Inicio arrancaba por las órdenes y el stock, y las hectáreas, la lluvia y el gasto quedaban abajo.

#### RF-43, reemplaza lo que dice de Inicio

> Inicio muestra, en este orden: las hectáreas limpias, cuántas tienen cultivo y de qué, con los lotes y campos; la lluvia de los últimos 30 días, con los mm de las últimas cuatro fechas cargadas, y el gasto de la campaña, repartido entre servicios, insumos y otros (desmonte, embolsado, silobolsas, repuestos y otros; solo quien ve costos); las órdenes pendientes, con "Nueva orden"; el stock en negativo, contado por tipo; los tres últimos trabajos; y lo que falta completar. El gasto no muestra costo por hectárea. En la compu, el paisaje del encabezado es más bajo (27/12/2026).

#### Registro de decisiones, filas nuevas

| 27 Dic 2026 | Inicio arranca por el campo y sigue con lo pendiente (RF-43). Reemplaza el orden del 26/12 | Al entrar se quiere ver qué hay sembrado, cuánto llovió y cuánto va gastado |
|---|---|---|
| 27 Dic 2026 | El gasto de Inicio se reparte en servicios, insumos y otros (dueño, RF-43) | Dice en qué se va la plata, con las mismas palabras que el bot. Lo de cada cultivo está en Gastos |
| 27 Dic 2026 | La barra de arriba de la compu queda como está (RF-43) | Cambiarla a una sola fila afectaba a todas las pantallas |

---

## 28/12/2026: facturas de compra por foto o PDF

**Antes:** el bot recibía solo audios y textos. Una foto o un PDF se contestaba como fuera de tema.

#### RB-03, se agrega

> Las fotos y los PDF de facturas se guardan igual que los audios, en su propia carpeta privada (28/12/2026).

#### RF-04, se agrega

> La compra se puede cargar mandando la foto o el PDF de la factura. El sistema la lee, controla las cuentas y muestra el mismo borrador, que se carga con el "Sí". Guarda el número y el CUIT del proveedor, y avisa si esa factura ya estaba cargada, sin frenar. Si el papel dice que falta entregar mercadería, la suma igual al stock y lo avisa (28/12/2026).

#### RN-01, se agrega

> Si una factura en pesos se carga en dólares, la compra guarda además el total de la factura en pesos, el tipo de cambio que se usó y su fuente ("factura": el que dice el papel). Es un dato para mostrar: la compra es en dólares y no cambian la deuda, el stock, los costos ni los totales. Se ve en el detalle de la compra, solo para quien ve costos. Corregir la compra lo conserva y anularla no lo borra. Las compras cargadas antes no se completan (28/12/2026).

#### RN-16, se agrega

> Una factura en pesos que dice que se paga en dólares se carga en dólares, al tipo de cambio de la factura. Si no lo trae, va en pesos al cambio del momento, como cualquier compra (28/12/2026).

#### Registro de decisiones, fila nueva

| 28 Dic 2026 | Facturas de compra por foto o PDF, con un lector propio: Claude, el QR de ARCA y controles fijos (RB-03, RF-04) | Dictar una factura de muchos renglones es lento y se cometen errores. El lector queda separado para usarlo en otros documentos y proyectos |
|---|---|---|
| 28 Dic 2026 | La factura en pesos que se paga en dólares va en dólares, al cambio del papel (dueño, RN-16) | Es lo que se debe; al cambio del día de la carga, el costo no coincidía con la factura |
| 28 Dic 2026 | Esa compra guarda también el total en pesos, el cambio y su fuente, aparte del tipo de cambio de las compras en pesos (dueño, RN-01) | Se perdían: quedaban solo en los eventos del bot. Van aparte porque uno es el del sistema y pasa los precios a dólares, y el otro es el del papel y no entra en ninguna cuenta |
| 28 Dic 2026 | La mercadería facturada que todavía no se entregó se suma al stock igual, con un aviso (dueño, RF-04) | Es lo más simple; preguntar si ya se recibió suma un paso a cada carga |

#### Modelo de datos

> `compra.monto_original_ars`, `compra.tipo_cambio_original` y `compra.tipo_cambio_original_fuente`: los tres o ninguno, y solo en una compra en dólares.

---

## 29/12/2026: preguntas para analizar la cosecha por WhatsApp

Pedido de Maxi del 29/12/2026.

#### RB-17, se agrega

> Consultas nuevas del conjunto fijo: el detalle de un lote cosechado (kilos, destino, humedad y vendido), comparaciones, ventas, alquiler pagado con grano, resumen de la cosecha y precio de referencia. El modelo elige qué se mide, cómo se agrupa y el orden, de listas cerradas; los números los calcula el sistema.

#### RB-18, se agrega

> En las comparaciones, los kilos, el rinde y la humedad los ven todos; el gasto, quien ve costos; el margen, el costo por tonelada, si un campo es propio o alquilado, los precios de venta y el comprador, quien ve todo.

#### RF-17, se agrega

> El rinde de un grupo de lotes son todos sus kilos sobre todas sus hectáreas. Los granos no se mezclan. Entre variedades, con y sin un insumo, o entre propios y alquilados, la plata se compara por ha.

#### Registro de decisiones, filas nuevas

| 29 Dic 2026 | El bot compara lotes, variedades e insumos con lo ya cargado y avisa que no es un ensayo (RB-17) | Sirve para decidir qué sembrar y qué aplicar, pero también influyen el suelo, la lluvia y la fecha |
|---|---|---|
| 29 Dic 2026 | Un lote con dos variedades va aparte en la comparación por variedad | La cosecha se carga por lote: no se sabe cuánto rindió cada una |
| 29 Dic 2026 | El alquiler en grano que falta entregar se cuenta sobre lo cosechado, y no descuenta lo pagado en plata | Los pagos en plata del alquiler no se cargan en Mi Campo |

---

## 29/12/2026: arreglos de la prueba con el modelo real

#### RB-17, se agrega

> El margen por lote nombra los lotes de esos granos que todavía no se cosecharon: no entran en la cuenta, pero se dice que faltan.

#### RB-22, se agrega

> Si el bot repite la misma pregunta de confirmación, sin ningún cambio, vale un "Sí" mandado después de la primera vez que se mostró. Si algo cambió, hay que confirmar de nuevo (RB-07).

#### Registro de decisiones, filas nuevas

| 29 Dic 2026 | Un "Sí" que llega mientras el bot repite la misma pregunta confirma la carga (RB-22) | Quedaba esperando sin respuesta: el 17/12 tardó 18 minutos |
|---|---|---|

---

## 29/12/2026: arreglos de la charla de cosecha

Salen de probar el bot con 42 casos y 28 charlas inventadas.

#### RF-13, se agrega

> Una cosecha se puede corregir aunque de esa silobolsa ya haya salido grano, si lo corregido alcanza para lo que salió. Si no alcanza, el bot dice qué salidas hay y la deja como estaba (29/12/2026).

#### RB-08, se agrega

> Una corrección que no se puede hacer se cierra sola: no queda esperando un dato. Si a una lista se contesta Sí o No, el bot pide el número. Si se repite un dato que ya estaba, dice que ya lo tiene (29/12/2026).

#### RB-26, se agrega

> En una labor o una orden, si los productos que coinciden solo cambian en la concentración y uno solo tiene stock, el bot usa ese sin mostrar la lista y lo dice en la confirmación: "Es el que tiene stock". Si ninguno tiene stock, si hay más de uno, si se dijo una concentración o si no va en la unidad dicha, sigue igual que antes. En una compra se pregunta siempre (29/12/2026).

#### Registro de decisiones, filas nuevas

| 29 Dic 2026 | Corregir una cosecha con grano ya vendido, sin anular la venta (RF-13) | Equivocarse en los kilos es común y había que deshacer todo lo que siguió |
|---|---|---|
| 29 Dic 2026 | "La mitad", "un tercio" o "el 30%" se pasan a kilos con el total (RB-05) | El modelo dice la fracción; la cuenta la hace el sistema |
| 29 Dic 2026 | Una cosecha que se corrige repartiéndola vale entera o no se cambia: si con todas las partes no alcanza para lo que ya salió, queda como estaba (RF-13) | La primera parte se rechazaba, la otra entraba como nueva y el lote quedaba con kilos de más |
| 29 Dic 2026 | Lo que quedó en negativo al corregir se marca para revisar al final, con lo corregido ya cargado (RN-32) | En un acopio quedaba en negativo sin aviso, y corregir de 100 a 90 con 80 vendidas no es un problema |
| 29 Dic 2026 | Una venta o un envío ya cargado queda en toneladas, aunque se haya dicho "la mitad" o "todo" (RN-10) | Al corregir el precio cambiaban las toneladas |
| 29 Dic 2026 | Entre varios que solo cambian en la concentración, el bot usa sin preguntar el único que tiene stock, en labores y órdenes (RB-26) | Decisión de Maxi: es una pregunta menos. Se ve en la confirmación y se puede cambiar |
| 29 Dic 2026 | El resumen de un lote, sin período, son los últimos 60 días o desde su última cosecha, lo más reciente (RB-17) | Pedido de Maxi. Eran 30 días. Si la cosecha llevó varios días, cuenta desde el primero |

También se corrigieron dos lecturas: "30.125 kilos" se tomaba como 30.125 toneladas y se preguntaba, y "lote norte" no encontraba un lote llamado "Norte".

---

## 29/12/2026: la lluvia de cada campo según su zona

**Antes:** todos los lotes mostraban el promedio de todas las zonas de lluvia, y en el historial de un lote salían las lluvias de todo el establecimiento.

#### RF-35, se agrega

> Cada campo puede tener una zona de lluvia, o dos si está en el medio: ahí vale el promedio de esas dos. Los lotes usan la de su campo, salvo que se les elija otra. La lluvia de un lote es la general más la de su zona. Si un día se midió en otra zona y no en la suya, cuenta como 0 y se avisa. Un campo sin zona sigue con el promedio de todas. La zona elegida vale también para las lluvias ya cargadas; los días en que esa zona todavía no existía o ya estaba archivada usan el promedio de ese día. Las elige el dueño. La lluvia del establecimiento (Inicio, calendario y totales) sigue siendo el promedio de todas (29/12/2026).

#### RF-38, reemplaza lo que dice de las lluvias

> Al filtrar por lote salen también las lluvias de su zona y las generales; si no tiene zona, todas las del establecimiento (29/12/2026).

#### Registro de decisiones, fila nueva

| 29 Dic 2026 | La zona de lluvia se elige por campo, con excepción por lote (dueño, RF-35, RF-38) | Se configura una vez por campo y cubre un campo entre dos zonas y un campo con lotes cerca de zonas distintas |
|---|---|---|

#### Modelo de datos

> `campo` y `lote` suman `punto_lluvia_id` y `punto_lluvia_2_id`, vacíos si no se eligió zona.

---

## 29/12/2026: cuándo conviene pulverizar

#### RF-01, se agrega

> Cada campo puede tener su ubicación (un punto). La carga el dueño, en el panel o mandándola por WhatsApp. Es opcional (29/12/2026).

#### RF-46, se agrega

> La orden pendiente con mosquito muestra la mejor ventana para pulverizar de las próximas 24 horas, según el pronóstico para la ubicación del campo: el mejor rato de día y el mejor de noche, por separado, porque hay productos que van mejor con sol y otros sin sol. Son por lo menos 2 horas seguidas que cumplen todo:
>
> | Dato | Bien | Con cuidado | No |
> |---|---|---|---|
> | Delta T | 2 a 8 | más de 8 a 10 | menos de 2 o más de 10 |
> | Viento, de día | 5 a 15 km/h | más de 15 a 20: usar antideriva | menos de 5 o más de 20 |
> | Viento, de noche y cerca del amanecer y el atardecer | nunca | 11 a 20 km/h: puede haber inversión térmica | menos de 11 o más de 20 |
> | Ráfagas | hasta 25 km/h | más de 25: se dice de cuánto | |
> | Lluvia, en esas horas y las 6 siguientes | sin lluvia probable | | 0,1 mm o más, o 40% o más de probabilidad |
>
> Es una ayuda: siempre dice que hay que medir en el lote y seguir el marbete. No va en el PDF, porque el pronóstico cambia. Sin ubicación o sin pronóstico, la orden funciona igual. El dron no la lleva, porque necesita sus propios límites (29/12/2026).

#### RF-35, se agrega

> En Lluvias se ve el pronóstico de cada campo con ubicación, para hoy y los dos días siguientes: lluvia, probabilidad, viento y ráfagas. Si no se puede renovar, se muestra el último de menos de 24 horas, marcado como desactualizado (30/12/2026).

#### RB-17, se agrega

> También se puede preguntar cuándo conviene pulverizar un lote, un campo o todos (RF-46). Lo ven el dueño y el encargado (29/12/2026).

#### Registro de decisiones, filas nuevas

| 29 Dic 2026 | La ventana para pulverizar se muestra en la orden y se puede preguntar al bot; el aviso automático por WhatsApp queda para después de probarla (RF-46, RB-17) | El viento es lo que más falla en un pronóstico: primero hay que ver cuánto acierta en los campos |
|---|---|---|
| 29 Dic 2026 | Viento de 5 a 20 km/h con antideriva, y de día y de noche por separado (RF-46) | El mejor horario depende del producto |
| 30 Dic 2026 | El pronóstico sale de WeatherAPI.com, con el plan gratuito (dueño) | Permite uso comercial; el gratuito de Open-Meteo no |
| 30 Dic 2026 | La ventana mira las próximas 24 horas (dueño, RF-46) | Entra a cualquier hora en los 3 días del plan gratuito, y más lejos el viento falla más |
| 30 Dic 2026 | Las ráfagas se avisan desde más de 25 km/h (dueño, RF-46) | Con 18 casi todas las ventanas salían "con cuidado", y un aviso que sale siempre se deja de mirar |
| 30 Dic 2026 | Claude no recibe la ubicación exacta que se manda por WhatsApp, solo que se mandó una (dueño, RNF-16) | No la necesita: la guarda el sistema |
| 30 Dic 2026 | Hasta 3.000 pedidos por día a WeatherAPI, entre todos (dueño) | Que nadie pueda gastar el cupo del mes |
| 30 Dic 2026 | El pronóstico de 3 días se ve en Lluvias; los campos a menos de unos 10 km comparten el pedido (dueño, RF-35) | No gastar una llamada por cada campo |
| 30 Dic 2026 | La fuente y el aviso de que puede fallar van chicos pero siempre a la vista, también en el bot (dueño) | Lo piden los términos de WeatherAPI |

#### Modelo de datos

> `campo` suma `latitud` y `longitud`, vacías si no se cargó la ubicación. El pronóstico no se guarda en la base.

#### Servicios externos

> Pronóstico: WeatherAPI.com, detrás de una interfaz intercambiable, con el plan gratuito (100.000 llamadas por mes, 3 días, uso comercial permitido) y su clave (`WEATHERAPI_KEY`). Se le mandan solo las coordenadas, redondeadas a unos 10 km. Hay que mostrar la fuente y el aviso de que puede fallar.

## 30/12/2026: las silobolsas en el detalle del lote

**Antes:** en el lote las silobolsas solo salían en el historial, mezcladas con las demás cargas.

#### RF-44, se agrega

> El detalle de un lote muestra las silobolsas que están ahí: cuántas son, el total por grano y, de cada una, su grano y las toneladas que le quedan. No van las vacías ni las que están en otro lote o en la casa, aunque el grano sea de ese lote. Las ven el dueño y el encargado (30/12/2026).

## 30/12/2026 — Ubicación para el pronóstico por zona de lluvia

#### RF-35 y RF-46

> El dueño puede cargar una ubicación por zona de lluvia, en el panel o mandándola por WhatsApp. Es opcional, en grados decimales como la del campo, por ejemplo `-27.56853, -61.13742`. El encargado puede seguir creando zonas sin ubicación.
>
> El campo usa su ubicación propia si la tiene. Si falta, usa la ubicación de su zona asignada. Si está entre dos zonas y ambas tienen ubicación, usa el punto medio. Si solo una tiene ubicación, usa esa. Una zona archivada sigue contando mientras esté asignada. Si ninguna aporta ubicación, el campo queda sin pronóstico y la orden se puede seguir usando.
>
> Rige para el pronóstico en Lluvias y para la ventana de pulverización en las órdenes y el bot. El lote usa la ubicación de su campo. El panel muestra si es propia o de qué zonas viene. Cargarla una vez por zona ahorra repetirla en todos los campos cuando alcanza con una aproximación de 15 a 30 km.

#### Modelo de datos y privacidad

> `punto_lluvia` suma `latitud` y `longitud`, ambas opcionales como par. Solo el dueño puede cargarlas, cambiarlas o quitarlas, y queda registro en auditoría. Se resuelve la ubicación al consultar con las zonas asignadas en ese momento. Claude elige la consulta con los nombres de los lugares. Las coordenadas quedan en el backend para pedir el pronóstico.

#### RF-01, reemplaza lo del 29/12/2026

> La ubicación propia de un campo se carga en el panel. La que se manda por WhatsApp es de una zona de lluvia y la heredan sus campos (30/12/2026).

#### RB-07, se agrega

> Cuando el dueño manda una ubicación, el bot pregunta de qué zona es. Se contesta escribiendo o por audio, con el número o el nombre. Si se nombra un campo, el bot propone la zona de ese campo. Siempre confirma antes de guardar ("¿La guardo en la zona Rivas?"), también con el número o el nombre exacto, y sin un "Sí" no escribe nada. Si puede ser más de una zona, pregunta cuál. Si no entiende, repite la pregunta y la deja abierta hasta 30 minutos (30/12/2026).

#### RF-46 y RB-17, cambia el cierre de la respuesta del bot

> La respuesta del bot a "¿cuándo puedo fumigar?" termina con una sola línea: "WeatherAPI.com es un pronóstico general y puede fallar en tu campo." Ya no recuerda medir en el lote ni seguir el marbete, ni nombra al Servicio Meteorológico Nacional. La orden en el panel los sigue mostrando (30/12/2026).

#### Registro de decisiones, filas nuevas

| 30 Dic 2026 | La ubicación mandada por WhatsApp se guarda en la zona, no en el campo (dueño, RF-35) | Con muchos campos había que cargar una por cada uno |
|---|---|---|
| 30 Dic 2026 | El bot confirma siempre la zona antes de guardar una ubicación (dueño, RB-07) | Un error al elegir pisa la ubicación de otra zona |
| 30 Dic 2026 | El cierre de la ventana en el bot queda en una línea, con la fuente (dueño, RF-46) | El párrafo era largo y se repetía en cada consulta |

## 30/12/2026: consultar la lluvia por zona desde el bot

#### RB-17 y RF-35, se agrega

> El dueño y el encargado pueden pedir los totales de lluvia por zona o preguntar dónde llovió más o menos. Para el mismo período, el bot y el panel suman lo propio de cada zona en uso y la lluvia general. El total del establecimiento mantiene el promedio diario de las zonas y suma la general una sola vez por día. Una zona sin carga propia ni general aparece como «sin registros» y queda fuera del ranking. Una medición de 0 mm sí cuenta como registro. Se avisa cuando en algún día se midió en otra zona y faltó una medición propia. La consulta toma este mes por defecto. «Desde la siembra» toma la primera siembra vigente del ciclo abierto del lote en el último año y usa esa misma fecha para comparar las zonas. La consulta no modifica las cargas y el modelo recibe nombres y períodos, sin coordenadas.

## 30/12/2026: preguntarle al bot si va a llover

**Antes:** RB-27 ponía "¿va a llover mañana?" como ejemplo de lo que el bot no contesta.

#### RB-27, cambia el ejemplo

> Ante cualquier otro mensaje (por ejemplo, "¿a cuánto está el dólar?") responde con el texto fijo. El pronóstico ya es una consulta (30/12/2026).

#### RB-17, se agrega

> También se puede preguntar si va a llover, en un lote, un campo o todos. El bot contesta con el pronóstico de hoy y los dos días siguientes, los mismos números que Lluvias en el panel. Si la persona dice que quiere fumigar, agrega la ventana para pulverizar (RF-46). Lo ven el dueño y el encargado (30/12/2026).

#### Registro de decisiones, filas nuevas

| 30 Dic 2026 | El bot contesta si va a llover (dueño, RB-17, RB-27) | Es lo primero que se pregunta antes de fumigar, y el pronóstico ya estaba en el panel |
|---|---|---|

## 30/12/2026: la ventana para pulverizar, en tramos y para 48 horas

**Antes:** un solo rato de día y uno de noche en las próximas 24 horas, sin límite de largo ("de 8 a 18 h").

#### RF-46, reemplaza lo que dice del plazo y de los ratos

> La ventana mira las próximas 48 horas y recomienda tramos de 2 a 6 horas, día por día y empezando por hoy. De día puede haber hasta dos, por ejemplo de 8 a 12 y de 15 a 20 h, y de noche uno, también uno solo por noche. Dos tramos están siempre separados por 3 horas o más: de unas horas buenas seguidas sale uno solo, las primeras 6. Un tramo de día que no llega a 6 horas puede seguir a la tardecita si lo único que cambia es que puede haber inversión térmica, y se dice desde qué hora. Si un día no hay ninguno de día, se dice por qué. Los límites de Delta T, viento, ráfagas y lluvia no cambian (30/12/2026).
>
> El pronóstico llega hasta el final de pasado mañana y hay que ver las 6 horas de después: a partir de las 17 se mira un poco menos de 48 horas, y se dice hasta cuándo. Las 48 horas corren desde el momento de la consulta: ningún tramo termina después (30/12/2026).
>
> El bot dice en cada tramo si es de noche o con poco sol. Con la orden abierta y sin señal, el panel saca los tramos que ya terminaron y avisa que el pronóstico está desactualizado (30/12/2026).

#### Registro de decisiones, filas nuevas

| 30 Dic 2026 | La ventana mira 48 horas, en tramos de 2 a 6 horas que se pueden repetir en el día (dueño, RF-46). Reemplaza la de 24 horas | "De 8 a 18" no ayuda a elegir, y a veces el mediodía no sirve y la tarde sí |
|---|---|---|
| 30 Dic 2026 | Dos tramos del mismo día van separados por 3 horas o más (RF-46) | "De 8 a 12 y de 13 a 17" es, en los hechos, todo el día |

## 30/12/2026: el pronóstico por zona y cada 3 horas

**Antes:** el pronóstico se elegía solo por campo y se veía por día, sin humedad, Delta T ni dibujos. Sin ubicación, dos enlaces llevaban a las listas de campos y de zonas.

#### RF-35, se agrega

> La sección se llama "Pronóstico de pulverización" y muestra una caja con tres columnas, una por día, cada una con el cielo, la temperatura máxima y mínima, el viento en un rango con una flecha hacia dónde va, la lluvia en un rango con su probabilidad, la humedad mínima y máxima y las horas de sol. Al tocar un día, debajo se despliega su detalle cada 3 horas, en bloques fijos de 0 a 3, de 3 a 6 y así hasta las 24, desde el que está en curso. "Mostrar gráficos" abre los de temperatura, probabilidad de lluvia y viento por hora: en la compu, los de los tres días en su columna; en el celular, los del día que se tocó. Cada bloque lleva viento y ráfagas, Delta T, humedad, temperatura y precipitación. El Delta T dice si es bueno, con cuidado o malo, con los límites de la ventana para pulverizar (RF-46), y manda la peor hora. Si a una de las horas le falta un dato, ese dato se ve como "—" (30/12/2026).
>
> La lluvia se muestra en rangos: 0, 0-2, 2-5, 5-10, 10-20, 20-50 y más de 50 mm (30/12/2026).
>
> Las horas de sol son una estimación propia, no un dato del servicio: salen de la nubosidad de cada hora entre la salida y la puesta del sol (30/12/2026).
>
> Al entrar se ve el primero de la lista que tenga ubicación. "Seleccionar zona" abre una sola lista: primero todas las zonas de lluvia, cada una con los campos que usan su ubicación, y después los campos que tienen otra: una propia, el punto medio de dos zonas o la de una zona archivada. Un campo o un lote que solo mide la lluvia en una zona no figura ahí: su pronóstico, el del bot y el de la orden son los de la ubicación de su campo. Es solo para mirar: no cambia las zonas de los campos. Lo usan el dueño y el encargado. A una zona sin ubicación el dueño se la carga ahí mismo; al encargado le dice que se la pida. "Agregar zona o campo", solo para el dueño, muestra la misma lista y le carga o le cambia la ubicación al que se elija. La de una zona vale para todos sus campos, salvo el que tenga una propia. A un campo sin ubicación se la carga en Campos y lotes (30/12/2026).

#### Registro de decisiones, filas nuevas

| 30 Dic 2026 | El pronóstico se puede ver por zona de lluvia y cada 3 horas (dueño, RF-35, RF-46) | Elegir la zona trae sus campos y lotes, y con las horas se sabe en qué parte del día llueve |
|---|---|---|
| 30 Dic 2026 | El día del pronóstico es siempre el de la Argentina, también en el bot (RF-35). Cerca de Bolivia, el resumen sale de las horas, sin bajar de la probabilidad diaria del servicio; si faltan horas, no dice que no llueve | Allá es una hora menos: la lluvia de las 0 del viernes figuraba el jueves |
| 30 Dic 2026 | Desde el pronóstico no se crean zonas nuevas (RF-35) | Una zona nueva cambia el promedio de lluvia de todos los días |
| 30 Dic 2026 | El pronóstico y sus pop ups van con esquinas de 8 px y líneas finas, un punto medio entre recto y redondeado, y con botones más chicos en el celular (dueño) | Que se distingan sin verse duros; el resto del panel sigue igual |
| 30 Dic 2026 | Las horas de sol son una estimación propia y el pronóstico no muestra una precisión (dueño, RF-35) | WeatherAPI no da esos datos en el plan gratuito, y una precisión calculada por nosotros no sería una medición |
| 30 Dic 2026 | La lluvia prevista se muestra en un rango (dueño, RF-35) | Un número exacto promete más de lo que el pronóstico puede dar |

## 30/12/2026: el pronóstico del bot, un renglón por dato

**Antes:** cada día y cada tramo para pulverizar iba en un solo renglón largo. El pronóstico del día no decía ráfagas, Delta T ni humedad, y el tramo no decía temperatura ni humedad.

#### RB-17, se agrega

> El bot da el pronóstico con un renglón por dato, siempre en el mismo orden: temperatura, viento, ráfagas, Delta T y humedad. En el pronóstico del día, la lluvia va primero, porque es lo que se pregunta. Vale para "¿va a llover?" y para cada tramo de la ventana para pulverizar (RF-46). Son del día entero o de las horas del tramo, de la más baja a la más alta; del viento del día y de las ráfagas va la máxima. Si falta un dato del día completo, el renglón dice «sin datos». Un porcentaje de lluvia parcial se indica como «al menos» (30/12/2026).

#### Registro de decisiones, filas nuevas

| 30 Dic 2026 | El bot da el pronóstico con un renglón por dato (dueño, RB-17, RF-46) | En el celular se encuentra cada dato de un vistazo |
|---|---|---|

## 31/12/2026: las tachadas de la orden se dicen por sus hectáreas

**Antes:** las tachadas salían solo del tanque y el caldo por ha, y el bot los preguntaba si no estaban cargados.

#### RF-46, cambia

> Al armar la orden se puede decir de cuántas ha es cada tachada ("2 de 55", "2 de 30 y una de 40"), por WhatsApp y en el panel. El sistema calcula qué va en cada una con esas ha. Si no suman las de la orden, no la arma y pregunta. Si no se dicen, salen del tanque y el caldo cargados para el equipo, y el bot recuerda que se pueden cambiar; sin eso, pregunta de cuántas ha son. El tanque y el caldo son opcionales. Si el caldo de siempre no entra en el tanque con esas ha, va el tanque lleno y la orden muestra a cuántos litros por ha queda; un caldo dicho que no entra se avisa. Sin tanque ni caldo, la orden dice que se complete con agua (31/12/2026).
>
> De cada producto se dice la dosis por ha o cuánto va en cada tachada ("30 kilos de sulfato por tachada", "una bolsa por tanque"; tachada, tancada y tanque son lo mismo). Lo dicho por tachada va igual en todas, sea cual sea su tamaño. Si se dice en bolsas o bidones y no se sabe cuánto trae cada uno, el bot pregunta y lo recuerda. Una cantidad de más de 20 litros o kilos por ha, o en bolsas o bidones, sin decir de qué es, se pregunta. Si no se dice con qué se aplica, es el mosquito (31/12/2026).

#### Modelo de datos

> Se agrega orden\_tachada: orden, cantidad y ha, una fila por medida. Sin filas, las tachadas se calculan con el tanque y el caldo de la orden, que pueden faltar si se dijeron. En orden\_insumo se agregan por\_tachada, envase (bolsa o bidón) y envase\_trae; dosis\_ha queda como la que resulta.

#### Registro de decisiones, filas nuevas

| 31 Dic 2026 | Las tachadas se dicen por sus ha y no se pregunta por litros (Maxi, RF-46) | Así se habla en el campo: rara vez se nombra el caldo |
|---|---|---|
| 31 Dic 2026 | Si el caldo de siempre no entra con las ha dichas, va el tanque lleno (propuesta, RF-46) | Lo dicho manda, y la orden muestra los litros por ha que quedan |
| 31 Dic 2026 | Un producto se puede decir por tachada, también en bolsas o bidones (Maxi, RF-46) | Es muy común: "una bolsa de sulfato por tanque". Tomado por ha, daba 1.650 kg por tachada |
| 31 Dic 2026 | Si no se dice el equipo, la orden es con mosquito (Maxi, RF-46) | Es lo de siempre, y ahorra una pregunta |
| 31 Dic 2026 | Más de 20 l o kg por ha sin aclarar se pregunta (propuesta, RF-46) | Suele ser por tachada, no por ha |
