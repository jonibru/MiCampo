# **Mi Campo: documento de diseño**

Nov 17, 2026 · @Jonathan

El documento tiene tres partes: **Producto** (qué hace el sistema), **Técnico** (cómo se construye) y **Decisiones y pendientes** (lo decidido, con el porqué, y lo que sigue abierto).

# **Parte 1: Producto**

## **1\. Resumen y alcance**

Mi Campo se rearma desde cero sobre PostgreSQL con un backend propio. Casi toda la carga y las consultas se hacen por un bot de WhatsApp que entiende audios; el panel web sirve para consultar, corregir y también cargar a mano.

**Objetivo.** Una app de gestión agrícola comercializable que registre lotes, labores, insumos, cosecha, stock de granos y ventas, y que calcule costos y márgenes por lote. No registra caja ni pagos: un costo cuenta cuando se carga. La producción no vendida se valúa al precio de referencia vigente y la vendida, a su precio de venta.

**Decisiones tomadas**

| Tema | Decisión | Estado |
| :---- | :---- | :---- |
| Base de datos | PostgreSQL gestionado en Supabase (alternativas: Neon, Render, Railway, DigitalOcean, Fly.io) | Decidido |
| Backend | Python (FastAPI) en un servicio siempre activo; US\$5-10 por mes es aceptable | Decidido |
| App en el celular | PWA instalable desde el navegador, diseñada primero para el celular; Play Store más adelante si hace falta | Decidido |
| Orden de construcción | Modelo de datos → operaciones del sistema → panel web → bot; los audios de prueba se graban en paralelo | Decidido |
| Datos actuales | Se empieza de cero; no se migra Firestore | Decidido |
| Bot | Vía principal (cerca del 100 %) para cargar y consultar; confirma una carga por vez | Decidido |
| Panel web | Consulta, corrección y carga manual | Decidido |
| Offline | No hace falta, porque el bot ya requiere internet | Decidido |
| Roles | Dueño (todo) y encargado (carga, consulta cargas y ve precios de referencia; costos, márgenes y ventas solo si el dueño lo habilita); un establecimiento por usuario en el piloto | Decidido |
| Cosecha y granos | La cosecha registra solo los kilos producidos; el stock de granos (bolsón y acopios), los envíos y las ventas van aparte | Decidido |
| Campaña | Grano más año agrícola de la siembra (mayo a abril), por ejemplo Soja 2026/27 | Decidido |
| Fiabilidad | Cada carga es una transacción completa; el bot debe tolerar audios imperfectos | Decidido |
| Piloto | Con productores desde la siembra de soja (antes del 15 de diciembre); cosecha y granos en una segunda entrega | Decidido |
| Escala | Hasta 20 usuarios a corto y mediano plazo; el diseño debe poder crecer a cientos o miles | Decidido |

**Principio de diseño: valor de referencia, ajuste por carga.** Los valores de referencia (servicio de cada labor, precio de los granos, flete, embolsado) se cargan una vez y después se usan solos. El usuario los cambia cuando quiere o dice el valor real en una carga puntual. Así la carga por audio es corta y la precisión queda a elección de cada usuario (sección 3). Regla general: lo más simple y práctico posible; cada configuración o paso extra tiene que justificarse, porque aleja al usuario.

**Cómo leer este documento.** Cada requisito indica su origen: **App** (ya existe), **Notas** (relevamiento o tus definiciones) o **Propuesta** (sugerido, a validar). La columna Etapa indica cuándo entra: **Piloto 1** (siembra, antes del 15 de diciembre), **Piloto 2** (cosecha y granos), **Opcional** (si hay tiempo) o **Después**. Los IDs no se renumeran al editar, para no romper referencias.

## **2\. Actores y roles**

Hay dos roles de usuario: el dueño hace todo; el encargado carga datos, consulta las cargas y ve precios de referencia. Qué más ve el encargado lo elige el dueño, para todos los encargados de su establecimiento: sin costos (por defecto), solo costos (de labores, insumos y compras) o todo (además márgenes, utilidad y ventas). En el piloto, cada usuario tiene un solo establecimiento.

| Actor | Qué puede hacer | Cómo accede | Origen |
| :---- | :---- | :---- | :---- |
| Dueño | Carga, consulta, corrige y anula datos; ve stock, costos, márgenes y ventas; configura valores de referencia; da de alta y de baja encargados; reabre ciclos cerrados | WhatsApp y panel web | App, Notas |
| Encargado | Carga cualquier dato, incluidos productos nuevos y cosechas; consulta cargas y stock; ve precios de referencia; corrige solo sus propias cargas y hace ajustes de stock; ve costos, márgenes, utilidad y ventas según lo que habilite el dueño (por defecto, sin costos) | WhatsApp y panel web (sin costos totales ni ventas) | Notas |
| Bot de WhatsApp | Recibe el audio, propone la carga o responde la consulta, pide confirmación y ejecuta tras el "Sí" | Número de WhatsApp Business | Notas |
| Administrador de plataforma (vos) | Revisa las trazas del bot, mantiene el catálogo base con sus precios de referencia, mide la calidad y habilita a mano las cuentas nuevas; cada ingreso a los datos de un establecimiento queda registrado | Vista de administración interna | Propuesta |

Los empleados (mensuales o temporales) son datos que se cargan, no usuarios del sistema.

**Reglas de acceso**

* Cada dato pertenece a un establecimiento; un usuario accede solo a los establecimientos en los que tiene un rol (en el piloto, uno).  
* El bot identifica a la persona por su número de teléfono registrado; un número desconocido no ejecuta cargas. Si el dueño da de baja un número, el acceso se corta en el momento.  
* Al encargado, el bot le responde consultas sobre cargas, stock y precios de referencia, y sobre costos, márgenes, utilidad y ventas solo según lo que habilitó el dueño.  
* Toda carga guarda quién la hizo; todos ven la actividad del establecimiento y el dueño, además, correcciones y anulaciones (RF-38).  
* Más adelante, una persona podrá ser dueña de un establecimiento y encargada en otro; el bot usará el último establecimiento con el que trabajó y lo mostrará en cada confirmación.  
* Acceso al panel con cuenta propia, requisitos de contraseña y pantalla separada para crear cuenta (Notas). En el piloto la cuenta se crea con un código de invitación que da el equipo (RF-23).

## **3\. Glosario y reglas de negocio**

Todos los valores de referencia siguen el mismo patrón: se cargan al dar de alta el establecimiento, se usan solos, y el usuario puede cambiarlos cuando quiera o decir el valor real en una carga.

### **Valores de referencia**

| Valor | Cuándo se pide | Cómo se cambia |
| :---- | :---- | :---- |
| Precio del servicio por tipo de labor, incluida la carpida manual (US\$/ha) | Al dar de alta el establecimiento | Cuando el dueño quiera, o diciendo el costo real en la carga |
| Precio de pulverización por equipo: mosquito, dron, avión (US\$/ha) | Al dar de alta el establecimiento | Igual |
| Tanque (litros) y caldo (litros por ha) de cada equipo de pulverización | Al dar de alta el establecimiento | Cuando el dueño quiera, o en cada orden (RF-46) |
| Precio de referencia de cada grano (US\$/t) | Al dar de alta, y aviso al dueño al arrancar la cosecha de cada grano en cada campaña | Cuando el dueño quiera |
| Flete (US\$ por camión) | Igual que el precio del grano | Diciendo otro valor en el envío |
| Costo de embolsar (US\$/t) | Igual que el precio del grano | Diciendo otro valor al embolsar |
| Precio de un producto | Lo trae el catálogo base; si no está, lo carga el usuario o queda pendiente para el dueño | Diciendo el precio en una compra o cambiándolo a mano cuando quiera |
| Peso promedio por bolsa de semilla | Al agregar la semilla | — |
| Tipo de cambio | Dólar divisa (mayorista), automático a la apertura y antes del cierre | Cargándolo a mano |

### **Reglas**

| ID | Tema | Regla | Origen | Estado |
| :---- | :---- | :---- | :---- | :---- |
| RN-01 | Moneda | Los importes se guardan en US\$, con el monto original en ARS, el tipo de cambio y su fuente (automático o manual) | App | Vigente |
| RN-02 | Ciclo | Cada lote tiene un ciclo por cultivo y un solo ciclo abierto a la vez. El ciclo empieza en preparación con la primera labor del lote (el barbecho es esta etapa, no un tipo de labor); si ya se sabe qué se va a sembrar, se puede indicar el cultivo desde ahí. La siembra fija cultivo y campaña; si el ciclo está en preparación con otro cultivo planeado, la siembra lo reemplaza. Si está abierto con otro cultivo, la base rechaza la siembra: el bot pregunta si terminó la cosecha, cierra el lote y vuelve a cargar la siembra. Anular la única siembra de un ciclo lo devuelve a "en preparación", sin cultivo ni campaña. El ciclo se cierra con la operación "cerrar lote", que hace el usuario (dueño o encargado) cuando avisa que terminó de cosechar, o el bot en el caso anterior; la fecha de cierre no puede ser anterior a la última labor del ciclo. Una labor va al ciclo según su fecha: las labores con fecha del cierre en adelante, cargadas después de cerrar, van al ciclo siguiente, y las cosechas de ese día, al que se cierra. Una labor anterior al inicio del ciclo abierto corre el inicio para atrás, pero nunca antes del cierre del ciclo anterior; si cae antes, se rechaza por ciclo cerrado. En un ciclo cerrado no se cargan labores, no se anulan ni se les agregan insumos; sí se aceptan cosechas y se completan los costos incompletos. Solo el dueño reabre un ciclo, y solo si el lote no tiene otro ciclo abierto | Notas | Vigente |
| RN-03 | Productos | Al agregar un producto al establecimiento se cargan su unidad y su precio de referencia (el del catálogo o el que diga el usuario). Los repuestos (cubiertas, filtros, correas) también son productos, identificados por su modelo; al usarse descuentan stock y su costo va a mantenimiento | Notas | Vigente |
| RN-04 | Productos | Cada producto tiene un precio de referencia, que es el último informado. En las compras el precio es opcional: si se dice, pasa a ser el precio de referencia; si no, la compra se valúa al de referencia, que no cambia, y la confirmación lo muestra para poder corregirlo. También se cambia a mano desde el panel (dueño, o encargado con costos habilitados). Vale lo último según la fecha de la compra o el día del cambio manual y, el mismo día, lo último cargado: una factura vieja cargada tarde no pisa un precio más nuevo. Anular la compra que fijó el precio vuelve al anterior. Los costos ya cargados no cambian (RN-10) (decisión del 13/12/2026; ver Notas a tener en cuenta) | Notas, App | Vigente |
| RN-05 | Cosecha | Los kilos se cargan como se pesaron y pueden no coincidir con el destino. Si se carga la humedad, la merma (humedad base: soja 13,5; maíz 14,5; trigo 14; girasol 11; sorgo 15; cebada 12,5; algodón sin merma) es solo informativa | App, Notas | Vigente |
| RN-07 | Integridad | No se puede borrar un registro que esté en uso | App | Vigente |
| RN-08 | Envíos | Si se carga la carta de porte, se avisa cuando está duplicada | App | Vigente |
| RN-09 | Integridad | Relaciones por id, no por nombre; ninguna carga se borra: se anula (también una cosecha mal cargada), revierte su efecto en stock y costos, y queda registro de quién y cuándo | Propuesta | Vigente |
| RN-10 | Labores | El costo de cada carga (servicio, insumos, embolsado, flete, al valor del momento) se calcula y se guarda al cargarla; un cambio posterior de valores no altera costos pasados. Excepción: una carga con "costo incompleto" (sin precio de un insumo o sin valor de referencia) se completa con lo primero que aparezca: el precio que fija el dueño, una compra con precio o un valor de referencia nuevo. Se recalculan solo las líneas incompletas, con registro en la auditoría, y después el costo queda fijo | Propuesta | Vigente |
| RN-11 | Labores | El costo operativo de una labor es el precio de referencia del servicio para ese tipo de labor × ha, sea propia o contratada; el costo real se carga solo si la labor fue contratada ("contraté servicio"), por hectárea o total, en dólares o en pesos; la carpida manual y la labor "otra" siguen RN-17 (la carpida admite un costo dicho sin ser contratada). Toda pulverización tiene equipo: mosquito por defecto, o dron o avión solo si el usuario lo dice explícitamente; la confirmación siempre muestra el equipo. El equipo no tiene que ser propio ni estar cargado en el establecimiento, y no se pregunta si la pulverización fue contratada por el equipo usado. El combustible no se calcula por ahora. La pulverización selectiva se hace con mosquito y tiene su propio precio de referencia por ha | Notas | Vigente |
| RN-12 | Lotes | Cada lote tiene ha limpias y ha de monte (las totales son la suma); labores, costos por ha, rinde y márgenes usan solo ha limpias. Cada ciclo guarda las ha limpias que tenía, para que un desmonte posterior no cambie márgenes pasados. Si se corrigen las ha limpias de un lote, el ciclo abierto o en preparación toma el valor nuevo (se rechaza si ese ciclo ya tiene una labor con más ha) y los ciclos cerrados conservan las suyas; las labores ya cargadas no cambian (decisión del 4/12/2026) | Notas | Vigente |
| RN-13 | Productos | Las semillas se cuentan en bolsas con un peso promedio por bolsa. La dosis de siembra se carga en kg/ha (soja, trigo) o bolsas/ha (girasol, maíz) y el sistema convierte con ese peso. En maíz y girasol también se acepta la densidad en semillas/ha, que se convierte con las semillas por bolsa. La semilla de uso propio (soja o trigo guardados) es un producto más, en bolsas de 40 kg, y su precio por bolsa es el de la bolsa comercial más barata de ese cultivo, no el valor del grano para la venta: refleja el ahorro de usar semilla propia sin dejar su costo en cero. En la siembra se acepta la dosis (kg/ha, bolsas/ha o semillas/ha) o la cantidad total usada (bolsas o kg): el sistema calcula la otra con las ha de la labor y la confirmación muestra solo la dosis por hectárea; el total se guarda y descuenta el stock igual. Las bolsas van enteras: el total de cada carga se redondea para arriba. En una labor la dosis queda como se dijo y se descuentan las bolsas enteras, de las que sale el costo. En una compra, una cantidad con fracción se redondea para arriba y un precio dicho en total se reparte entre las bolsas enteras | Notas | Vigente |
| RN-14 | Productos | La unidad (litros o kilos; bolsas para semillas; unidades para repuestos) se elige al crear el producto y todas sus cargas se hacen en esa unidad. Dos concentraciones del mismo principio activo son dos productos distintos. La concentración es opcional: si el usuario no la sabe o no quiere cargarla, el producto se crea sin ella. Categorías: herbicida, insecticida, fungicida, coadyuvante, fertilizante, semilla, repuesto u otro | Notas | Vigente |
| RN-15 | Costos del establecimiento | Sueldos, viáticos, mantenimiento (repuestos usados), fletes, desmontes y otros gastos son costos del establecimiento: no entran en el costo de una labor ni en el margen por lote. El combustible no es un costo aparte, porque el precio de referencia de cada labor ya lo incluye (RN-11) | Notas | Vigente |
| RN-16 | Moneda | El tipo de cambio se descarga 5 minutos después de que abre el mercado y 5 minutos antes de que cierre, y toda carga en pesos usa el tipo de cambio actual (el último cargado), sea cual sea la fecha de la carga. Es el dólar divisa (mayorista), el mismo para todos los establecimientos; lo cargan solo el administrador o la descarga automática. No se dice en las cargas: solo en la venta se puede elegir otro (si no, va el actual) | Notas | Vigente |
| RN-17 | Labores | La carpida manual se costea con su precio de referencia por ha (servicio de labor, el que regía en la fecha de la labor, RN-29) o con un costo dicho por el usuario, por ha o total, en dólares o en pesos, sin necesidad de marcarla como contratada. La labor "otra" se costea solo con un costo dicho. Si no hay costo, quedan con "costo incompleto". Es costo de la labor y del lote. "Otra" lleva una descripción. La carpida manual y el carpidor (implemento) son labores distintas. Las carpidas cargadas antes del 17/12/2026 con temporales o personal propio conservan su costo (RN-10) | Notas | Vigente |
| RN-18 | Lotes | Un desmonte pasa ha de monte a limpias; su costo (\~US\$2000/ha) va solo al resultado del establecimiento, no al margen del lote. Queda para más adelante (decisión del 21/12/2026) | Notas | Vigente |
| RN-20 | Cosecha | La cosecha registra solo los kilos producidos por un ciclo, tal como se pesaron (humedad opcional), y a dónde fueron: al bolsón del grano o directo a un acopio. De ahí sale el rinde. Si va al bolsón, el costo de embolsar se suma al ciclo en ese momento | Notas | Vigente |
| RN-22 | Márgenes | Margen por ciclo \= producción × precio de referencia vigente − (insumos \+ costo operativo de labores \+ carpidas \+ embolsado \+ cosecha \+ alquiler del campo), sobre las ha limpias del ciclo; la cosecha y el alquiler se restan como en la calculadora, RF-47 (decisión del 23/12/2026). El resultado del establecimiento suma las ventas reales y el stock no vendido a precio de referencia, y resta los costos de producción y los del establecimiento | Notas | Vigente |
| RN-23 | Granos | Cada grano tiene un precio de referencia en US\$/t (precio de venta de una tonelada) que el dueño actualiza cuando quiere | Notas | Vigente |
| RN-24 | Ingresos | Lo vendido vale su precio de venta bruto, sin descontar secado (ingreso real). Lo no vendido, en el bolsón o en un acopio, vale kg × el último precio de referencia vigente del grano, sin importar la campaña (ingreso proyectado), sin restar fletes futuros ni merma. Debajo se muestra el neto estimado, restando flete y comisión, si están cargados (decisión del 23/12/2026) | Notas | Vigente |
| RN-25 | Costos | Un costo cuenta cuando se carga, sin importar si está pagado: no se modelan caja, cheques ni cuentas corrientes | Notas | Vigente |
| RN-27 | Envíos | Cada envío lleva una cantidad de camiones (1 por defecto); su flete (US\$ por camión) se cuenta como costo del establecimiento en el momento del envío. Los datos del camión (patente, carta de porte, kilos brutos y tara) son opcionales | Notas | Vigente |
| RN-29 | Valores de referencia | Se cargan al dar de alta el establecimiento. Cuando arranca la cosecha de un grano en una campaña, el dueño recibe un aviso para actualizar precio del grano, flete y embolsado. Después se usan solos; el dueño los cambia cuando quiere y cualquier usuario puede reemplazarlos en una carga. Un valor rige desde el día en que se carga; el dueño no elige la fecha. Una labor usa el valor que regía en su fecha y, si es anterior al primer valor cargado, usa ese primero. Al cargar un valor, todas las labores con costo incompleto por falta de ese valor lo toman (RN-10). Cada grano tiene además su precio de venta y su flete y comisión, en US\$ por tonelada, que usa la calculadora de margen (24/12/2026) | Notas | Vigente |
| RN-30 | Productos | Hay un catálogo base de productos con precios de referencia, cargado y actualizado por el administrador a partir de una lista de una persona del rubro. El usuario elige de ahí; si el producto no está, lo crea, y si no sabe el precio, queda pendiente para el dueño. Cada producto puede tener alias (marca comercial o como lo nombra el productor) para que el bot lo reconozca. El precio del catálogo es solo el valor inicial: el dueño, o el encargado si tiene los costos habilitados, puede cambiar el precio de su producto cuando quiera, y una compra con precio también lo cambia (RN-04) | Notas | Vigente |
| RN-31 | Campaña | Una campaña es un grano más el año agrícola de su siembra, de mayo a abril (por ej., Soja 2026/27). Se arma sola: el ciclo toma su campaña al cargar la siembra, y el dueño puede pasarlo a otra a mano | Notas, Propuesta | Vigente |
| RN-32 | Stock | Si una carga deja stock negativo (de productos o de granos), se permite, se avisa en el panel y queda marcada para revisar. Lo mismo al anular una carga cuyo efecto ya se usó. Por WhatsApp se avisa solo cuando un producto pasa a negativo con esa carga, y se ofrece cargar la compra (23/12/2026) | Notas | Vigente |
| RN-33 | Stock de granos | El stock de granos está en silobolsas (cada una con su grano, sus kilos y su lugar: un lote o la casa) o en un acopio, sin vender o vendido. "Bolsón" es el conjunto de las silobolsas de un grano. El nombre de una silobolsa no se repite entre las vigentes y, si no se dice, el sistema propone "Silobolsa N"; puede llevar variedad, humedad y lote de origen, y una de más de 500 toneladas se rechaza. Se mueve con la cosecha (entra), el envío (del bolsón a un acopio) y la venta (pasa a vendido, con precio, por todo o una parte, desde un acopio o directo desde el bolsón). Si el acopio liquida algo distinto, no se ajusta: vale lo que el usuario dice que vendió. Cualquier salida de grano que no es una venta (merma real, consumo propio, pérdidas en el bolsón u otras) se carga como ajuste de stock: kilos, fecha, de dónde sale y un motivo opcional, sin precio; no cuenta como ingreso. El grano entregado con el precio ya fijado pasa a vendido y se muestra aparte (23/12/2026). En la venta lo central son las toneladas: el precio es bruto y los costos (flete) quedan asentados en plata | Notas | Vigente |
| RN-34 | Labores | Las hectáreas de una labor no pueden superar las ha limpias del ciclo; si las superan, se rechaza | Notas | Vigente |
| RN-35 | Labores | Una labor no se edita: se anula y se vuelve a cargar | Notas | Vigente |
| RN-36 | Insumos | La semilla solo va en una siembra de su mismo cultivo. Los repuestos no son insumos de una labor | Notas | Vigente |

Se eliminaron RN-06 (venta directa), RN-19 (consumo de combustible), RN-21 y RN-26 (reemplazadas por RN-33 y RN-22) y RN-28 (embolsado, ahora en RN-20).

### **Glosario**

* **Ciclo: período de un lote con un solo cultivo; empieza en preparación con la primera labor y termina con su cosecha. El barbecho es su etapa en preparación, no un tipo de labor.**  
* **Campaña:** grano más año agrícola de la siembra (mayo a abril); agrupa los ciclos de ese grano.  
* **Valor de referencia:** costo o precio que se carga una vez y se usa solo hasta que alguien lo cambie.  
* **Catálogo base:** lista de productos con precios de referencia, precargada para todos los establecimientos.  
* **Lote:** parcela de un campo; tiene ha limpias (productivas) y ha de monte.  
* **Labor: trabajo sobre un lote (siembra, pulverización, fertilización, carpida manual, entre otras) con insumos y costo. La cosecha no es una labor: tiene su propio módulo.**  
* **Costo operativo:** precio de referencia del servicio para esa labor, o el costo real si se contrató.  
* **Carpida manual: labor de desmalezado a mano, costeada por ha. No es lo mismo que el carpidor, que es un implemento.**  
* **Costos del establecimiento:** gastos que no son de un lote (sueldos, viáticos, mantenimiento, fletes, desmontes, otros).  
* **Producción:** kilos cosechados por un ciclo; de ahí sale el rinde.  
* **Stock de granos:** kilos de cada grano en el bolsón o en cada acopio, sin vender o vendidos.  
* **Bolsón:** stock de un grano guardado en silobolsas en el campo; cada silobolsa se sigue por separado.  
* **Envío:** traslado de grano del bolsón a un acopio, en uno o más camiones.  
* **Venta:** fijar precio a kilos de un grano; pasan a vendidos.  
* **Ingreso real / proyectado:** lo vendido / lo no vendido, a precio de referencia vigente.  
* **Flete:** costo por camión de un envío; va a los costos del establecimiento.  
* **Encargado: usuario que carga datos y consulta cargas; ve costos, márgenes y ventas solo si el dueño lo habilita.**  
* **Carta de porte:** documento de traslado de granos.  
* **Merma por humedad:** descuento de peso según la humedad base del grano; acá es solo informativo.  
* **Anulación:** marca una carga como anulada sin borrarla y revierte su efecto.

## **4\. Requisitos funcionales por módulo**

Cada carga que acepta el bot también se puede hacer en el panel web, con las mismas validaciones; los formularios se hacen por prioridad (labores, compras y lluvias primero). La columna Etapa sigue el plan de la sección 6\.

| ID | Módulo | Requisito | Origen | Etapa |
| :---- | :---- | :---- | :---- | :---- |
| RF-01 | Campos y lotes | Crear, editar y listar campos y lotes con ha limpias y ha de monte (las totales son la suma). Solo el dueño los crea, cambia y borra; el encargado los ve. Se borran solo si no están en uso (RN-07); un campo que ya no se trabaja pero tiene historial se archiva (solo el dueño, y no con un ciclo abierto o en preparación en sus lotes): sale de las listas y de los formularios y sus cargas y costos quedan intactos (decisión del 4/12/2026) | App, Notas | Piloto 1 |
| RF-02 | Campos y lotes | Registrar un desmonte: pasa ha de monte a limpias (como máximo las ha de monte que quedan) y carga su costo al establecimiento, no al lote ni a su ciclo. Solo antes de la siembra: con el lote sin ciclo o con el ciclo en preparación; con el ciclo abierto se rechaza. Al anularlo se revierte (decisión del 4/12/2026). Pasa de Piloto 1 a más adelante: sale del panel y del bot (decisión del 21/12/2026) | Notas | Después |
| RF-03 | Productos y stock | Agregar un producto al establecimiento (del catálogo o propio) con categoría, unidad (litros, kilos, bolsas o unidades) y precio de referencia; si no se sabe el precio, queda pendiente para el dueño. En el panel, el formulario muestra a la vista solo nombre, categoría y unidad (el resto es opcional), sugiere productos del catálogo al escribir el nombre y, en semillas, propone el peso o las semillas por bolsa típicos del cultivo | Notas | Piloto 1 |
| RF-04 | Productos y stock | Registrar la compra de un producto existente: suma stock, usa el precio si se dice y, si no, el de referencia; si el producto no existe, ofrece agregarlo primero | Notas | Piloto 1 |
| RF-05 | Productos y stock | Actualizar el precio de referencia con cada compra que trae precio y mostrar el cambio en la confirmación a quien ve costos (RN-04) | App, Notas | Piloto 1 |
| RF-06 | Productos y stock | Cargar semillas por cultivo y variedad, en bolsas con peso promedio por bolsa | Notas | Piloto 1 |
| RF-07 | Productos y stock | Tratar cada concentración de un principio activo como un producto distinto | Notas | Piloto 1 |
| RF-08 | Labores | Registrar labores por lote con fecha, tipo, insumos y ha trabajadas (como máximo las ha limpias); la labor va al ciclo según su fecha. En la siembra se puede anotar la distancia entre surcos, en cm (de 15 a 100, opcional); es un dato descriptivo: no cambia costos ni stock. La resiembra se carga como una siembra marcada: mismo ciclo y mismo precio por ha. Si no se dicen las hectáreas, se preguntan. Una misma labor se puede cargar en varios lotes, o en todo un campo, con un solo mensaje: queda una carga por lote y se confirman juntas. La siembra lleva notas opcionales (por ejemplo, semillas por metro), que no cambian costos ni stock | App, Notas | Piloto 1 |
| RF-09 | Labores | Descontar del stock los insumos usados (convirtiendo kg/ha a bolsas en semillas) y guardar el costo total y por ha | App, Notas | Piloto 1 |
| RF-10 | Labores | Costear la labor con el precio de referencia del servicio; con "contraté servicio" marcado, permitir cargar el costo real (la carpida manual y "otra" aceptan un costo dicho sin esa marca, RN-17); en pulverización, mosquito por defecto, o dron o avión si el usuario lo indica. Si se dice el costo sin decir si fue contratado, el bot pregunta si lo fue (nombrar el equipo, como "con dron", no lo dice); con equipo propio usa el precio de referencia y lo aclara | Notas | Piloto 1 |
| RF-13 | Integridad | Anular cualquier carga en vez de borrarla, revirtiendo su efecto en stock y costos | Propuesta | Piloto 1 |
| RF-14 | Envíos | Registrar envíos del bolsón a un acopio con grano, kilos y cantidad de camiones (1 por defecto); el flete se suma a los costos del establecimiento. Patente, carta de porte, kilos brutos y tara son opcionales | App, Notas | Piloto 2 |
| RF-15 | Envíos | Si se carga la carta de porte, avisar cuando ya existe | App | Piloto 2 |
| RF-16 | Ventas | Registrar ventas de granos en toneladas, desde un acopio o directo desde el bolsón, por todo o una parte, con el precio de venta bruto por tonelada, la humedad (opcional), un tipo de cambio a mano (opcional; si no, va el actual) y, si sale del bolsón, los camiones y su flete. Lo principal es la cantidad vendida; el descuento por secado, que varía por acopio, no se calcula por ahora | App, Notas | Piloto 2 |
| RF-17 | Rinde y márgenes | Calcular rinde y margen por ciclo (producción × precio de referencia vigente − costos de producción, cosecha y alquiler, RN-22) y el resultado del establecimiento (ventas reales \+ stock a precio de referencia − costos de producción y del establecimiento) | App, Notas | Piloto 2 |
| RF-18 | Rinde y márgenes | Resumen por lote y ciclo: toneladas cosechadas, rinde (kg/ha), costos, ingreso proyectado y margen, con gráficos | Notas | Piloto 2 |
| RF-19 | Repuestos | Repuestos (cubiertas, filtros, correas u otros) como productos con su tipo, modelo de texto libre, rodado en las cubiertas y notas opcionales; las compras suman stock y el uso ("cambié 2 filtros") lo descuenta como movimiento de stock con su costo, que suma a mantenimiento; se consulta el stock por modelo. Por ahora no se asigna a una máquina (va con el módulo de maquinaria) | Notas | Piloto 1 |
| RF-20 | Costos del establecimiento | Dar de alta empleados con sueldo mensual y cargar viáticos mensuales y otros gastos | Notas | Opcional |
| RF-21 | Tipo de cambio | Traer la cotización del momento del dólar divisa (mayorista) 5 minutos después de la apertura y 5 minutos antes del cierre del mercado, y permitir cargarla a mano (decisión del 4/12/2026) | App, Notas | Piloto 1 |
| RF-22 | Exportación | Exportar datos a Excel y hacer respaldo, respetando lo que cada rol puede ver | App | Piloto 1 |
| RF-23 | Usuarios | Alta del dueño en pantalla separada: nombre, email (confirmado por correo), contraseña, teléfono de WhatsApp (verificado mandando al bot un código que muestra el panel), nombre del establecimiento y aceptación de términos y consentimiento de audios. El dueño invita encargados con nombre y teléfono; el email y la contraseña del encargado son opcionales si solo usa el bot. El dueño puede dar de baja un número. Registrarse no da acceso: la cuenta queda pendiente y no puede usar el panel ni el bot (salvo para verificar el teléfono) hasta que el administrador la habilita a mano; mientras tanto el panel solo avisa que está pendiente. En el piloto (18/12/2026) la cuenta se crea con un código de invitación de un solo uso, con vencimiento, que genera el equipo, y queda lista al crearla. El email no se confirma por correo por ahora. Los términos y el consentimiento de audios van en un texto corto junto al botón de crear la cuenta, sin casilla, y se guarda quién los aceptó, cuándo y qué versión. El teléfono se verifica mandándole al bot el código de 6 números que muestra Inicio (vence a los 30 minutos, 5 intentos); hasta entonces el bot no toma cargas de esa cuenta. Un teléfono o un email que ya están en el sistema no se pueden usar para crear otra cuenta, y el aviso no dice de quién son | Notas | Piloto 1 |
| RF-24 | Integridad | Impedir borrar registros en uso; relaciones por id | App, Propuesta | Piloto 1 |
| RF-27 | Labores | Registrar una carpida manual con las ha. El costo sale del precio de referencia por ha de la carpida o de un costo dicho por el usuario (RN-17) | Notas | Piloto 1 |
| RF-28 | Usuarios | Roles dueño y encargado; un establecimiento por usuario en el piloto (varios, opcional) | Notas | Piloto 1 |
| RF-29 | Panel web | Formularios de carga manual para todo lo que acepta el bot, por prioridad | Notas | Piloto 1 |
| RF-30 | Cosecha | Registrar la producción de un ciclo: kilos como se pesaron, humedad opcional y destino (bolsón del grano o un acopio); si va al bolsón, suma el costo de embolsar al ciclo | Notas | Piloto 2 |
| RF-31 | Stock de granos | Ver el stock de cada grano por ubicación: bolsón y cada acopio, sin vender y vendido. Ver las silobolsas con el total por grano (desde el 23/12/2026) | Notas | Piloto 2 |
| RF-32 | Panel web | Panel instalable en el celular (PWA), diseñado primero para pantalla chica | App | Piloto 1 |
| RF-33 | Granos | Lista de granos con humedad base y precio de referencia (US\$/t) | Notas | Piloto 1 |
| RF-34 | Ciclos | Cerrar el lote (su ciclo) cuando el usuario, dueño o encargado, avisa que terminó de cosechar; solo el dueño puede reabrirlo (RN-02) | Notas | Piloto 1 |
| RF-35 | Lluvias | Registrar lluvias (fecha y mm), en general o por punto de lluvia; los mm de un día son el promedio de los puntos (el que queda sin cargar cuenta como 0\) y la general cuenta en todos. Dos lluvias del mismo punto en el día se suman antes de promediar, y en cada día cuentan los puntos en uso al cargarlo. Solo como registro; se consultan en el panel y por el bot. El panel muestra además los mm desde la siembra de un lote y la diferencia entre puntos (en pantalla, "zonas"), avisando qué días no tienen medición | Notas | Piloto 1 |
| RF-36 | Productos y stock | Catálogo base de productos con precios de referencia, mantenido por el administrador; el usuario elige de ahí y, si no está, crea uno propio | Notas | Piloto 1 |
| RF-37 | Valores de referencia | Cargar los valores de referencia al dar de alta el establecimiento; avisar al dueño al arrancar la cosecha de cada grano en cada campaña para actualizar precio, flete y embolsado. Incluye el tanque y el caldo de cada equipo de pulverización, que carga el dueño (RF-46) | Notas | Piloto 1 (aviso: Piloto 2\) |
| RF-38 | Historial | Historial de actividad del establecimiento, agrupado por día (labores, cosechas, lluvias, cargas de combustible, silobolsas y movimientos de stock), visible para todos, con cuándo se cargó cada cosa, por bot o panel. Se filtra por persona, tipo, fecha y lote, combinados. Las cargas anuladas se ven con un filtro, con quién las anuló, cuándo y por qué. Al filtrar por lote salen también las lluvias, que son de todo el establecimiento. Quién cargó y las anuladas los ve solo el dueño. El encargado sin costos habilitados no ve costos. No se escucha el audio original | Notas | Piloto 1 |
| RF-39 | Campañas | Asignar cada ciclo a su campaña (grano \+ año agrícola de la siembra, mayo a abril) al cargar la siembra; el dueño puede cambiarla | Notas, Propuesta | Piloto 1 |
| RF-40 | Notificaciones | Avisos al celular por WhatsApp con plantillas aprobadas por Meta (arranque de cosecha, productos con precio pendiente, stock negativo); cada aviso tiene costo por mensaje. Notificaciones de la PWA, más adelante (en iPhone solo funcionan con la app agregada a la pantalla de inicio) | Notas | Piloto 2 |
| RF-41 | Stock de granos | Registrar ajustes de stock de granos para las salidas que no son una venta (merma real, consumo propio, pérdidas en el bolsón u otras): kilos, fecha, ubicación y motivo opcional, sin precio; no cuentan como ingreso | Notas | Piloto 2 |
| RF-42 | Administración | El administrador puede entrar al panel como un establecimiento y corregir datos con las mismas operaciones y validaciones que el usuario (anular, volver a cargar, cambiar precios). Cada cambio queda con origen "administrador" en la auditoría y en el historial del dueño (RF-38), y el ingreso se registra (RNF-18). No se corrigen datos con SQL directo, porque saltea stock, costos y auditoría | Notas | Piloto 1 |
| RF-43 | Panel web | En el celular, barra inferior con Inicio, Lotes, Cargar, Historial y Más. En la compu, las secciones van en una barra superior que suma Lluvias y, para quien ve los márgenes, Calculadora. "Cargar" ofrece labor, orden para el plaguero, lluvia, gasoil que trajeron, compra y silobolsa. Más agrupa trabajo y existencias, análisis, configuración y la cuenta; las pantallas de carga no marcan ninguna sección. Inicio muestra, en este orden, las órdenes pendientes, las hectáreas por cultivo, los últimos trabajos, la lluvia, el gasto de la campaña (solo quien ve costos), el gasoil a favor, las silobolsas, lo que hay para revisar y las consultas de planificación. Desde Inicio, una orden pendiente se marca como hecha con un toque y se puede deshacer. A «¿Cuánto me deja?» (RF-47), solo para quien ve todo, se entra desde Más, Inicio, la barra de la compu, Comparar lotes y el detalle de un lote (24/12/2026) | Notas | Piloto 1 |
| RF-44 | Panel web | Detalle de lote con el costo por ha en grande y el acumulado del ciclo actual más chico, y sus actividades (ver ciclos anteriores queda para más adelante); el encargado sin costos habilitados no ve costos. La labor se carga en una sola pantalla, con la revisión antes de guardar. Los lotes van agrupados por campo, por orden alfabético, y se pueden ordenar por última actividad o por costo por ha de la campaña (solo quien ve costos, RB-18). Desde el lote se llega a comparar los lotes del mismo cultivo y a calcular si alcanzan los insumos para sus hectáreas | Notas | Piloto 1 |
| RF-45 | Combustible | Cargar el gasoil comprado y el que traen o se retira, cada uno con fecha y litros, y ver cuánto queda a favor (comprado y todavía sin traer) con su historial. Es una nota: no es costo ni dice cuánto hay en el tanque, que sigue afuera del alcance. La compra puede llevar proveedor y precio, por litro o total, en pesos por defecto o en dólares (RN-01, RN-16). Si traen más de lo comprado, se avisa y se guarda (RN-32). Lo cargan el dueño y el encargado; el encargado sin costos habilitados ve los litros sin importes (RB-18) (decisión del 23/12/2026) | Notas | Piloto 1 |
| RF-46 | Labores | Armar la orden de una pulverización para el plaguero: lote, hectáreas, equipo (mosquito o dron), tanque, caldo y productos con su dosis. El sistema calcula cuántas tachadas son y qué va en cada una, y la da como texto para WhatsApp o en PDF. Lleva un número correlativo; no se edita: se anula y se hace otra. No mueve stock ni costos. Al marcarla como hecha se carga la labor; si esa labor se anula, la orden vuelve a quedar pendiente. La arman y la ven el dueño y el encargado, sin importes (RB-18); el encargado anula solo las suyas (decisión del 23/12/2026). A quien ve los márgenes le dice cuántos kg por ha hay que sacar para pagar la labor, con los precios del momento (24/12/2026) | Notas | Piloto 1 |
| RF-47 | Rinde y márgenes | Estimar el margen de un lote antes de cosecharlo, con un rinde malo, uno normal y uno bueno («¿Cuánto me deja?»). Margen por ha \= (rinde − kilos de alquiler) × neto − gastos − cosecha; con alquiler en porcentaje, rinde × (1 − %) × neto − gastos − cosecha. El neto por kilo es el precio de venta menos el flete y la comisión. Informa también el rinde para no perder y lo que deja en todo el lote. Hay una por lote y campaña; el cultivo, la campaña y las ha salen del ciclo en curso, y lo ya gastado sale de las labores o se pone a mano. El precio y el flete y comisión son del grano y valen para todos los lotes. Si después se cargan labores, avisa cuánto se sumó. La ve quien ve todo y la guarda solo el dueño (RB-18); un encargado que ve todo puede probar números sin guardar. El bot contesta "¿cuánto me deja el lote 3?", "¿y si rinde 2.500?" y "¿cuánto tengo que sacar para no perder?". No modifica costos, stock ni el margen real (24/12/2026) | Notas | Piloto 1 |
| RF-48 | Panel web | ¿Para cuántas ha alcanza? Con el stock disponible (descontado lo que se llevan las órdenes pendientes) y la dosis por ha, decir para cuántas hectáreas alcanza, qué se termina primero y cuánto falta. Las hectáreas se redondean para abajo y lo que falta para arriba; las bolsas van enteras. Es una consulta: no carga nada ni descuenta stock (24/12/2026) | Notas | Piloto 1 |
| RF-49 | Panel web | Comparar los lotes con el mismo cultivo y campaña: gasto por ha y de dónde sale la diferencia (solo quien ve costos, RB-18), labores hechas y lluvia desde la siembra. Avisa si alguno tiene costos incompletos (24/12/2026) | Notas | Piloto 1 |

Se descartaron RF-25 (migración de Firestore), RF-11 y RF-12 (caja y pagos), RF-26 (consumo de combustible) y la carga de maquinaria de RF-19.

## **5\. Historias de usuario**

Cada historia lleva criterios de aceptación verificables, que después se vuelven casos de prueba.

| ID | Historia | Criterios de aceptación | Requisitos |
| :---- | :---- | :---- | :---- |
| HU-01 | Como productor, quiero cargar una labor por audio para no escribir en el campo | El bot repite lote, labor, insumos y cantidades; nada se guarda hasta el "Sí"; al confirmar, la labor queda en el ciclo que corresponde a su fecha, el stock descontado y el costo guardado. Si carga el encargado, la confirmación muestra cantidades, nunca costos | RB-05, RB-07, RB-09, RF-09 |
| HU-02 | Como productor, quiero corregir un dato mal entendido sin repetir todo | Con "Corregir" el bot pregunta solo el campo erróneo y vuelve a pedir confirmación | RB-07, RB-08 |
| HU-03 | Como productor, quiero deshacer la última carga si me equivoqué | Tras "deshacer" la carga queda anulada, el stock y los costos se revierten y queda registro | RB-10, RF-13 |
| HU-04 | Como productor, quiero que el bot no duplique una carga si WhatsApp reenvía el mensaje | El mismo id de mensaje procesado dos veces genera una sola carga | RB-02 |
| HU-06 | Como productor, quiero registrar que mandé grano del bolsón al acopio | Digo grano, kilos, acopio y, si quiero, cantidad de camiones, patente o carta de porte; el stock pasa del bolsón al acopio y el flete se suma al establecimiento | RF-14, RF-31 |
| HU-07 | Como dueño, quiero ver el margen de cada ciclo de un lote, también preguntándole al bot | El margen es producción × precio de referencia vigente − costos de producción, cosecha y alquiler (RN-22), sobre las ha limpias del ciclo; el bot responde con los mismos números que el panel | RF-17, RB-17 |
| HU-08 | Como encargado, quiero cargar y consultar, y ver la información financiera solo si el dueño lo habilita | Puedo cargar todo, consultar cargas y stock y ver precios de referencia. Lo demás depende de lo que habilitó el dueño: sin costos (por defecto), solo costos o todo. Si consulto algo no habilitado, el bot responde que no tengo permiso; sin costos habilitados, en la confirmación del bot y en las listas del panel veo cantidades, nunca costos calculados; si yo digo un precio, el bot me lo repite tal como lo dije, para poder corregirlo | RF-28, RB-18 |
| HU-09 | Como administrador, quiero revisar qué entendió el bot de cada audio | Hay una línea de tiempo por mensaje con audio, transcripción, borrador, correcciones y resultado | RNF-05, RNF-12 |
| HU-10 | Como administrador, quiero apagar el bot ante un problema | El interruptor detiene las cargas y el bot avisa que está en pausa | RB-12 |
| HU-12 | Como productor, quiero saber cuántos repuestos tengo de cada modelo | Si digo "cambié 2 filtros de aceite X", se descuentan del stock y su costo suma a mantenimiento; puedo consultar el stock por modelo | RF-19, RF-03 |
| HU-13 | Como productor o encargado, quiero nombrar un producto nuevo y que el bot lo agregue | El bot lo busca en el catálogo y propone unidad y precio de referencia; si no está y no digo el precio, lo crea con el precio pendiente para el dueño; después sigue con la compra o la labor | RB-19, RF-03 |
| HU-14 | Como productor, quiero registrar la cosecha de un lote | Digo lote, kilos y si fue al bolsón o a un acopio; suma al rinde del ciclo y al stock del grano; si va al bolsón, el embolsado suma al costo del ciclo | RF-30 |
| HU-18 | Como productor, quiero registrar una venta | Digo grano, kilos, precio y desde dónde (acopio o bolsón); esos kilos pasan a vendidos y cuentan como ingreso real | RF-16 |
| HU-19 | Como dueño, quiero ver quién cargó qué | Historial filtrable por persona, tipo, fecha y lote, con correcciones y anulaciones; el encargado ve la actividad sin esos datos y sin costos no habilitados | RF-38 |
| HU-20 | Como dueño, quiero que no se carguen labores en un ciclo ya cosechado | Si una labor cae en un ciclo cerrado, el bot avisa y solo yo puedo reabrirlo | RF-34, RB-23 |
| HU-21 | Como productor, quiero mandar un audio con varias cargas | El bot las muestra juntas, numeradas, en un solo mensaje; con un Sí carga todas, y antes puedo corregir o sacar una | RB-05, RB-22 |
| HU-22 | Como productor sin señal en el lote, quiero grabar audios y que se carguen cuando vuelva la señal | Los audios llegan juntos; el bot los confirma de a uno, en el orden en que los grabé, y muestra la fecha de cada carga para que la corrija si hace falta | RB-22, RB-25 |

## **6\. Plan del piloto**

El piloto arranca con la siembra de soja (mediados a fines de diciembre) y se completa con la cosecha y el stock de granos. Va en dos entregas, para tener listo primero lo que se usa primero.

| Etapa | Fecha objetivo | Qué incluye | Requisitos |
| :---- | :---- | :---- | :---- |
| Piloto 1: todo menos cosecha y granos | Antes del 15 de diciembre (propuesta) | Cuenta y roles (un establecimiento por usuario); lotes, ciclos y campañas; cierre de ciclo; lluvias; gasoil; silobolsas (cargar y ver); orden para el plaguero; valores de referencia; tipo de cambio; catálogo con precios, productos, compras, stock y repuestos; labores con insumos y costo (siembra, pulverización con equipo, fertilización, carpida); anulación; historial; exportación; bot con audio y texto, una carga por confirmación y consultas; panel con carga manual y trazas del bot | RF-01, RF-03 a RF-10, RF-13, RF-19, RF-21 a RF-24, RF-27 a RF-29, RF-32 a RF-39, RF-42 a RF-49; RB-01 a RB-15, RB-17 a RB-19, RB-22 a RB-26, RB-28, RB-29 |
| Piloto 2: cosecha y granos | Primera quincena de enero | Producción por ciclo (al bolsón o a un acopio); envíos con camiones y flete; stock de granos por ubicación; ventas; rinde, margen y resultado del establecimiento; aviso al dueño para actualizar precios al arrancar la cosecha (plantilla de WhatsApp) | RF-14 a RF-18, RF-30, RF-31, RF-41; RB-16, RB-21 |
| Opcional, si hay tiempo | En cualquiera de las dos entregas | Empleados, sueldos, viáticos y otros gastos; varios establecimientos por usuario | RF-20, RF-28 (varios establecimientos), RB-20 |
| Después | Durante la campaña | Desmonte (RF-02, RN-18) e ideas para más adelante (abajo) | — |

**Cosecha en una segunda entrega, sin cortes:** todas las tablas se crean desde el piloto 1, así la segunda entrega solo suma operaciones y pantallas. El cierre de ciclo va en el piloto 1, para que las labores cargadas después de una cosecha caigan en el ciclo correcto. Si llega un audio de cosecha, envío o venta antes de tiempo, el bot avisa y guarda el mensaje para cargarlo después (RB-24).

**Para llegar a tiempo:** dar de alta ya la app y el número en Meta (sin verificación de empresa alcanza para el piloto: hasta 250 clientes por día en mensajes que inicia el negocio, sin tope en los que inicia el usuario); cargar el catálogo base con sus precios antes de dar de alta a los productores; hacer los formularios del panel por prioridad (labores, compras y lluvias primero).

**Arranque controlado:** primero un solo productor de confianza durante 3 o 4 días, con revisión diaria de las trazas; recién después se suma el resto.

**Si no se llega al 15 de diciembre:** pueden pasar a enero, sin frenar la siembra, exportar a Excel (RF-22), el panel de métricas (mientras tanto, consultas SQL en Supabase), el modo sombra, más de 4 o 5 consultas fijas y RF-20. No se recortan: operaciones con anulación, aislamiento entre establecimientos, idempotencia y confirmación.

**Queda afuera: modo offline y publicación en tiendas de apps (la app es una PWA instalable). En la primera versión tampoco se cargan canales, cunetas ni obras generales.**

**Ideas para más adelante:**

* Panel que funciona sin conexión: guarda las cargas en el teléfono y las manda cuando vuelve la señal (sin señal, el bot ya funciona por WhatsApp).  
* Mapa de los campos y lotes.  
* Stock de combustible (difícil de controlar sin fugas).  
* Costo propio de las labores por combustible.  
* Carga de empleados con nombre y asignaciones.  
* Carga de maquinaria por campo, con el uso de repuestos por máquina si hace falta.  
* Lectura de imágenes por el bot.

* Alta del dueño sin código de invitación (RF-23): hoy la pantalla de crear cuenta pide un código que genera el equipo. Falta confirmar el email por correo y la carga inicial de campos, lotes y valores de referencia (RF-37). Sumar también cambiar la contraseña y recuperarla, y cambiar el nombre del establecimiento.

* Notificaciones al celular del dueño sobre los eventos que elija (por ejemplo, cargas del encargado, stock bajo o negativo, lluvias), más allá de los avisos por WhatsApp de RF-40.

* Consultas abiertas con un agente: si el conjunto fijo de consultas del bot (RB-17) se queda corto, un agente de solo lectura puede elegir y combinar herramientas de consulta para responder preguntas libres, por ejemplo comparar gastos entre campañas. Cada herramienta aplica los permisos por rol (RB-18) y ninguna escribe en la base; las cargas siguen el flujo de borrador, validación y confirmación.

* Aviso de precios del catálogo: cuando el administrador cambia el precio de un producto del catálogo que un establecimiento ya usa, el dueño recibe un aviso con el precio nuevo y decide si lo toma. Hoy el precio del establecimiento no cambia solo.

* Catálogo a partir del uso: una lista para el administrador con los productos propios que crean los usuarios, ordenada por cuántos establecimientos los usan, para sumar al catálogo los que faltan, con sus alias.

* Corregir precio con recálculo: una operación para el dueño y el administrador que corrige un precio mal cargado y recalcula el costo de las labores que lo usaron desde la fecha que se indique, con registro en la auditoría (amplía la excepción de RN-10). Hasta entonces, la corrección se hace anulando y volviendo a cargar la compra y las labores afectadas.

### **Revisión del bot durante el piloto**

El bot trabaja en modo confirmado desde el primer día: el "Sí" del usuario guarda la carga en el momento. Vos revisás las trazas una vez por día y anulás o corregís lo que esté mal, avisándole al usuario.

El modo sombra (cada carga queda pendiente hasta que la aprobás) queda como interruptor por usuario. Se activa si un usuario baja de 85 % de cargas sin corrección en sus últimos 50 mensajes o tiene un error grave (un número o lote equivocado que confirmó sin notarlo), hasta corregir la causa.

**Cuentas de prueba.** WhatsApp ofrece un número de prueba gratuito con hasta 5 destinatarios autorizados y sin verificación de empresa; la verificación tarda de 2 a 7 días hábiles. El token temporal dura 24 h, por lo que hay que crear un usuario de sistema con token permanente.

### **Infraestructura del piloto**

El piloto de diciembre arranca con 2 o 3 productores conocidos, avisados de que es una versión de prueba, así que perder datos no es grave. Por eso se gasta lo mínimo y se paga recién cuando entren datos que importen.

* **WhatsApp:** número de prueba de Meta (gratis, hasta 5 destinatarios autorizados), sin número propio ni verificación de empresa. Antes de superar los 5 destinatarios se pasa al número propio del paso 8 del anexo. La cuenta de prueba solo permite responder dentro de las 24 horas de cada mensaje del productor y, según guías de terceros (a confirmar), sus plantillas no se pasan al número propio; por eso los avisos que inicia el sistema (RF-40, RB-16) se arman con el número propio.  
* **Base de datos:** Supabase Free. Para no perder datos ni sufrir la pausa por inactividad: copia de seguridad manual con pg\_dump guardada fuera de Supabase (RNF-09) y un ping diario a la base (select 1). Se pasa a Supabase Pro (US\$25 por mes) cuando entren datos que no se puedan perder.  
* **Backend:** Northflank, región São Paulo, según la sección Hosting del backend y portabilidad (Parte 2, sección 1).

# 

# **Parte 2: Técnico**

Cómo se construye Mi Campo: arquitectura, modelo de datos, bot, requisitos no funcionales y alta en WhatsApp.

## **1\. Arquitectura**

Un solo backend en Python atiende al panel y al bot, y los datos, los audios y las cuentas viven en Supabase.

### **Contexto**

diagrama de contexto · actores y servicios externos

El dueño y el encargado usan WhatsApp y el panel desde el celular; Mi Campo depende de cuatro servicios externos: WhatsApp, transcripción, modelo de lenguaje y tipo de cambio.

### **Contenedores**

diagrama de contenedores · piezas internas de Mi Campo

| Contenedor | Tecnología | Responsabilidad |
| :---- | :---- | :---- |
| Panel web | PWA (HTML y JS), servida como sitio estático | Carga manual, consultas, vista de administración del bot |
| API backend | Python, FastAPI | Webhook de WhatsApp, API del panel y operaciones del sistema (cada una en una transacción) |
| Worker del bot | Python, mismo código que la API | Toma mensajes de la cola, transcribe, arma el borrador, valida, pide confirmación y responde por WhatsApp |
| Tarea programada | Python | Descarga el tipo de cambio (dólar divisa, mayorista) a las 10:05 y a las 14:55, de lunes a viernes |
| PostgreSQL | Supabase, con Row Level Security | Datos, auditoría y cola de mensajes |
| Almacenamiento | Supabase Storage | Audios recibidos |
| Autenticación | Supabase Auth | Cuentas y sesiones del panel |

Propuesta: la cola de mensajes empieza como una tabla de PostgreSQL y el worker corre en el mismo servicio que la API; si el volumen crece, se separan sin cambiar el código de las operaciones.

**Adaptador de canal.** El bot habla con WhatsApp a través de una capa chica que traduce tres cosas: llegó un mensaje, bajar el audio y mandar una respuesta. Transcripción, borradores, validación, operaciones y trazas no saben por qué canal vino el mensaje. Solo se implementa WhatsApp; si Meta restringe el bot o bloquea el número, Telegram es el plan B y se agrega escribiendo otro adaptador, sin tocar el resto.

### **Hosting del backend y portabilidad**

El backend y el worker corren en Northflank desde el 23/12/2026. Cambiar de hosting no debe requerir cambios de código.

* **Northflank:** región São Paulo, unos US\$5,40 por mes con 0,2 vCPU y 512 MB, siempre encendido. Render queda unos días como respaldo.  
* **Fly.io:** descartado. Dejó de aceptar servidores nuevos en São Paulo y no le quedan regiones en Sudamérica.

**Portabilidad.** El código se escribe para que el hosting se pueda cambiar (RNF-13 y RNF-21): un solo contenedor (Dockerfile) que corre igual en cualquiera, toda la configuración por variables de entorno, el estado y la cola solo en PostgreSQL (nada en memoria ni en el disco del servidor), el worker en el mismo servicio que la API y un endpoint /salud que hace un select 1 a la base. Cambiar de hosting es cambiar el despliegue, no el código.

**Piloto.** Empezó en Render Free, que se dormía, y pasó a Northflank el 23/12/2026. Con eso se cumple el servicio siempre activo (RNF-08).

### **Flujo de una carga por audio**

flujo de una carga por audio · 7 pasos

WhatsApp no manda el audio en el webhook, solo un aviso con el id del archivo: la API lo deja en la cola y responde 200 al instante, y el worker baja el audio desde Meta. Si la persona corrige, el bot pregunta solo ese dato y vuelve a validar; si cancela, no se guarda nada. Cada paso queda registrado en mensaje\_bot. El panel web usa las mismas operaciones y validaciones que el bot.

## **2\. Modelo de datos**

El modelo que se describe acá tiene 35 tablas en 8 grupos; el diagrama es anterior y muestra 28 (faltan invitacion, punto\_lluvia, orden\_trabajo, orden\_insumo, equipo\_pulverizador, silobolsa y proyeccion). Casi todas cuelgan de un establecimiento, que es la unidad de aislamiento entre clientes; las globales se indican en cada tabla.

modelo de datos · 28 tablas en 8 grupos

**Columnas comunes.** Todas las tablas llevan id (UUID) y fecha de creación; las de un establecimiento llevan establecimiento\_id. Las tablas de cargas suman creado\_por (usuario), origen (bot o panel), mensaje\_id (el mensaje del bot que la generó, si lo hay) y una marca de anulación (quién, cuándo y por qué). Los importes son NUMERIC, nunca decimales de coma flotante.

**Costos e ingresos.** No hay caja: un costo cuenta cuando se carga. Los costos de producción (insumos, servicio de la labor, carpidas, embolsado) van al ciclo; los del establecimiento (sueldos, viáticos, mantenimiento, fletes, desmontes) no. El combustible no es un costo (RN-15). Lo vendido es ingreso real; lo no vendido se valúa a precio de referencia vigente.

### **Acceso**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| usuario | nombre, teléfono de WhatsApp (único), email, activo, habilitado (apagado al registrarse; lo activa a mano el administrador), último establecimiento usado, código de verificación del teléfono (con hash), vencimiento del código e intentos, teléfono por verificar (sí o no), versión de los términos aceptada y fecha de aceptación | Global; la contraseña la maneja Supabase Auth |
| establecimiento | nombre, equipos propios de pulverización (por defecto, mosquito), qué ven los encargados (sin costos, solo costos o todo; por defecto, sin costos) | Los valores de referencia van en su propia tabla |
| membresia | usuario, establecimiento, rol (dueño o encargado), activa | Dar de baja una membresía corta el acceso en el momento |
| invitacion | hash del código, para quién es, vencimiento, cuándo se usó y qué usuario lo usó | Global; el código sirve una sola vez (RF-23) |

### **Campo**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| campo | nombre |  |
| lote | campo, nombre, ha limpias, ha de monte | Las ha totales son la suma |
| ciclo | lote, cultivo (opcional en preparación), campaña (grano \+ año agrícola, se fija con la siembra), ha limpias, fecha de inicio, fecha de cierre, estado (en preparación, abierto o cerrado) | Guarda las ha limpias del momento; un solo ciclo abierto por lote; solo el dueño lo reabre |
| desmonte | lote, fecha, ha, costo por ha o total, moneda (US\$ por defecto; en pesos, con el tipo de cambio actual), costo en US\$ (lo calcula la base) | Pasa ha de monte a limpias en la misma transacción; costo al establecimiento. Al anularlo se revierte; con el ciclo abierto se rechaza (decisión del 4/12/2026). Queda para más adelante (RF-02) |
| lluvia | fecha, mm, punto de lluvia (vacío: general) | Por establecimiento; solo registro |
| punto\_lluvia | nombre, archivado y desde cuándo | Los crean el dueño y el encargado; los renombra y archiva solo el dueño. No se borran |

### **Productos y stock**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| catalogo\_producto | código, nombre (sin la concentración), alias (opcional, varios: marcas o como lo nombra el productor), categoría, unidad, formulación (líquido o sólido), principio activo, concentración en % (opcional), cultivo (por código), variedad, kg por bolsa y semillas por bolsa (semillas), modelo (repuestos), precio de referencia, activo | Global; lo mantiene el administrador; código numérico estable cuyo primer dígito indica la categoría (1 herbicida, 2 insecticida, 3 fungicida, 4 coadyuvante, 5 fertilizante, 6 semilla, 7 repuesto, 8 otro); los alias se guardan como lista; un producto discontinuado se desactiva, no se borra; el nombre que se muestra se arma con nombre y concentración, más la formulación si hace falta para distinguir, y la combinación de nombre, concentración y formulación no se repite |
| producto | catálogo (si viene de ahí), nombre, categoría, unidad (l, kg, bolsa o unidad), precio de referencia (o pendiente), cultivo, variedad, kg por bolsa, semillas por bolsa, modelo (repuestos), alias (opcional), principio activo y concentración (opcional), formulación | Uno por establecimiento; cada concentración es un producto; el usuario puede cambiar su precio cuando quiera; un cambio de precio en el catálogo no modifica los productos ya agregados |
| compra | fecha, proveedor, total en US\$, monto en ARS, tipo de cambio | Suma stock al producto |
| compra\_item | compra, producto, cantidad, precio unitario (vacío si no se dijo) |  |
| movimiento\_stock | producto, fecha, cantidad (+ entra, − sale), precio unitario, origen (compra, labor, uso de repuesto, ajuste, anulación) | El stock es la suma de movimientos; puede quedar negativo con aviso |

### **Labores**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| tipo\_labor | nombre, equipo (solo pulverización: mosquito, dron o avión) | Global; su precio está en valor\_referencia. Tipos: siembra, pulverización (mosquito, dron o avión), pulverización selectiva, fertilización, carpidor, disco desencontrado, rastra cadena, rolo picador, rolo desterronador, carpida manual y otra. Cada tipo dice cómo se costea: por ha (con su precio de referencia) o con costo dicho (solo "otra") |
| labor | ciclo, lote, tipo, fecha, ha, contratado (sí o no), descripción (obligatoria en "otra"), moneda y tipo de cambio, costo del servicio, costo de insumos, costo total, costo incompleto (sí o no), distancia entre surcos en cm (opcional, solo en la siembra), resiembra (sí o no, solo en la siembra), notas (opcional, hasta 500 caracteres, solo en la siembra), orden (si salió de una) | El ciclo sale de la fecha; costos guardados al cargar (RN-10). La columna "personal propio" queda para las labores cargadas antes del 17/12/2026; no se cargan nuevas |
| labor\_insumo | labor, producto, dosis por ha, unidad de la dosis, cantidad total, precio unitario, costo | La dosis en kg/ha se convierte a bolsas para el stock |
| carpida | labor, personas, días, pago por día por persona, moneda y tipo de cambio, costo | Tabla histórica: el detalle de las carpidas cargadas con temporales antes del 17/12/2026. Solo se lee; ya no se cargan filas nuevas |
| orden\_trabajo | número, lote, fecha, ha, equipo, tanque y caldo | Está hecha si tiene una labor vigente. No mueve stock ni costos (RF-46) |
| orden\_insumo | orden, producto, dosis por ha | Las tachadas se calculan, no se guardan |
| equipo\_pulverizador | equipo, tanque (litros), caldo (litros por ha) | Uno por equipo; un cambio es una fila nueva |

### **Costos del establecimiento**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| empleado | nombre, sueldo mensual, activo |  |
| costo\_general | mes, tipo (sueldo, viático, mantenimiento u otro), empleado, monto en US\$ | Fuera del margen por lote; los fletes y los desmontes viven en sus propias tablas. El combustible no es un costo (RN-15) |
| combustible | tipo (compra, entrega o compra\_entregada), fecha, litros, proveedor, precio por litro o total, moneda y tipo de cambio, total en US\$ | Solo gasoil. El saldo a favor se calcula sumando las cargas, no es una columna. No es costo ni stock del tanque (RF-45, RN-15) |

### **Cosecha y granos**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| cultivo | código (1 soja, 2 maíz, 3 trigo, 4 girasol, 5 sorgo, 6 cebada, 7 algodón), nombre, humedad base | Global; su precio de referencia está en valor\_referencia |
| acopio | nombre | Lista del establecimiento; el bot empareja el nombre dicho con esta lista |
| cosecha | ciclo, cultivo, fecha, kg, humedad (opcional), destino (bolsón o acopio), costo de embolsar | La producción del ciclo; de acá sale el rinde |
| movimiento\_grano | cultivo, fecha, kg, tipo (cosecha, envío, venta, ajuste o silobolsa, que entra al bolsón), desde y hacia (bolsón, acopio sin vender, vendido), acopio, precio bruto por t y humedad (ventas), motivo (ajustes), camiones y flete (envíos y ventas desde el bolsón), patente, carta de porte, kg brutos y tara (opcionales), cosecha, silobolsa | Un solo registro de movimientos para todo el stock de granos |
| silobolsa | nombre, fecha, cultivo, variedad, humedad, lote (vacío: la casa), lote de origen (opcional) | Una por silobolsa; el nombre no se repite entre las vigentes. Los kilos no están acá: van en movimiento\_grano (RN-33) |
| proyeccion | ciclo, los tres rindes, lo que falta gastar o el gasto a mano, lo gastado al guardar, cosecha y alquiler | Una por ciclo. Guarda lo que se puso, no el resultado; no cambia costos ni stock (RF-47) |

El stock de granos no es una tabla: para cada grano y cada ubicación (bolsón, cada acopio sin vender, vendido) es la suma de sus movimientos. Los kilos de cada silobolsa también salen de ahí. Puede quedar negativo con aviso.

### **Moneda**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| tipo\_cambio | fecha y hora, tipo de dólar, valor, fuente (automático o manual) | Global; dólar divisa (mayorista), se carga a la apertura y antes del cierre; el último cargado pasa a US\$ los importes en ARS |

### **Valores de referencia**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| valor\_referencia | concepto (servicio de labor, pulverización por equipo, flete, embolsado, precio de grano, flete y comisión por grano), tipo de labor o grano según el concepto, campaña (para precios de granos, flete y embolsado), valor (en US\$), desde cuándo (lo pone el sistema: el día en que se carga), archivado (cuándo): un valor archivado ya no rige y queda en el historial | Un cambio crea una fila nueva, así queda el historial |

### **Bot y auditoría**

| Tabla | Campos principales | Notas |
| :---- | :---- | :---- |
| mensaje\_bot | canal (WhatsApp), id del mensaje en el canal (único), usuario, establecimiento, tipo (audio o texto), ruta del audio, transcripción, borrador, correcciones, estado, modo (sombra o confirmado), versión del prompt y de los modelos, proveedor, tokens, costo, duración total, error | Uno por mensaje; también funciona como cola |
| evento\_bot | mensaje, paso (recibido, audio descargado, transcripto, borrador, validación, pregunta, respuesta del usuario, confirmado, ejecutado, error), fecha y hora, duración, detalle | Una fila por paso: arma la línea de tiempo de cada mensaje |
| auditoria | tabla, registro, acción, valores antes y después, usuario, origen, mensaje, fecha | Una fila por cada cambio de datos; también registra los ingresos del administrador |

## **3\. Requisitos del bot de WhatsApp**

El bot carga todo lo que acepta el panel y responde consultas, pero nunca escribe en la base por sí solo: un modelo de lenguaje propone un borrador y el sistema lo valida y lo ejecuta solo tras la confirmación.

**Acciones.** Todas las cargas de la Parte 1 (sección 4\) y consultas de un conjunto fijo de preguntas (stock, cargas, lluvias, márgenes, costos, ventas), según lo que permita el rol.

| ID | Requisito | Etapa |
| :---- | :---- | :---- |
| RB-01 | Recibir mensajes por la API oficial de WhatsApp Cloud, responder 200 rápido y procesar en segundo plano | Piloto 1 |
| RB-02 | Idempotencia: un mismo mensaje (por su id) no genera dos cargas | Piloto 1 |
| RB-03 | Descargar y guardar el audio (el id de medio de WhatsApp vale 7 días). Se guarda mientras el bot responde | Piloto 1 |
| RB-04 | Transcribir el audio con un proveedor intercambiable, que se elige probando con audios reales | Piloto 1 |
| RB-05 | Clasificar el mensaje (carga o consulta) y convertirlo en uno o más borradores; si un audio trae varias cargas, se confirman juntas, en un solo mensaje (RB-22). Si se pide repetir los productos de otra labor ("misma dosis que el lote 5"), el sistema los copia y la confirmación dice de cuál. Un total dicho para varios lotes no se reparte sin preguntar. Una pulverización o fertilización sin productos se avisa siempre en la confirmación | Piloto 1 |
| RB-06 | Validar el borrador con reglas deterministas (por ej., las hectáreas de una labor no pueden superar las ha limpias del ciclo, RN-34) y emparejar nombres contra el catálogo con coincidencia aproximada | Piloto 1 |
| RB-07 | Repetir los números y datos clave y pedir confirmación con Sí, Corregir o Cancelar. Excepción: la orden para el plaguero se guarda sin confirmación, porque no mueve stock ni costos (23/12/2026) | Piloto 1 |
| RB-08 | Preguntar solo lo que falta o es ambiguo, sin repetir lo ya entendido. Los datos opcionales, como la distancia entre surcos de una siembra, se anotan si se dicen y no se preguntan. En una siembra o una compra, "la 60 y 62" es la variedad 60i62 si esa semilla existe y no se dijo una cantidad o un precio distinto para cada una. Si un producto queda dos veces en la misma labor, se pregunta cuánto va: no se suma solo. Si la unidad dicha no es la del producto, no se bloquea la carga: se pregunta una vez la dosis en su unidad. Si la persona rechaza el producto elegido, no se vuelve a proponer, se ofrece crear el que dijo y se conserva la dosis (13/12/2026) | Piloto 1 |
| RB-09 | Ejecutar la carga en una sola transacción de base de datos | Piloto 1 |
| RB-10 | Deshacer la última carga, o corregir o anular una carga propia de los últimos 7 días ("me equivoqué, fue con dron", "borrá la otra"), siempre mediante anulación: corregir anula la carga vieja y carga la nueva en una sola transacción, después del Sí | Piloto 1 |
| RB-11 | Aceptar texto además de audio | Piloto 1 |
| RB-12 | Interruptor de apagado y límite diario de mensajes | Piloto 1 |
| RB-13 | Modo confirmado por defecto, con revisión posterior; modo sombra (cargas pendientes de aprobación) como interruptor por usuario (ver Parte 1, sección 6\) | Piloto 1 |
| RB-14 | Guardar las correcciones de la persona como conjunto de evaluación | Piloto 1 |
| RB-15 | Rechazar números no registrados o dados de baja y mensajes fuera del tema | Piloto 1 |
| RB-16 | Respetar la ventana de 24 h de WhatsApp; fuera de ella, plantillas aprobadas | Piloto 2 |
| RB-17 | Responder consultas de un conjunto fijo de preguntas con datos calculados por el sistema; el modelo de lenguaje solo elige la pregunta y sus parámetros, nunca arma consultas libres a la base | Piloto 1 (márgenes y ventas: Piloto 2; el margen estimado de la calculadora, RF-47, en Piloto 1\) |
| RB-18 | Aplicar permisos por rol: al encargado le responde sobre cargas, stock y precios de referencia, y además sobre costos (de labores, insumos y compras) o sobre todo (también márgenes, utilidad y ventas) según lo que habilitó el dueño; por defecto, sin costos. Si un encargado sin costos dice un precio en una carga, la confirmación se lo repite tal como lo dijo, en su moneda, pero nunca le muestra lo calculado (6/12/2026) | Piloto 1 |
| RB-19 | Si nombra un producto que no está en su establecimiento, buscarlo en el catálogo base y ofrecer agregarlo con el precio del catálogo; si tampoco está ahí y no se dice el precio, se crea con el precio pendiente para el dueño | Piloto 1 |
| RB-20 | Si la persona tiene varios establecimientos, usar el último y permitir cambiarlo por nombre | Opcional |
| RB-21 | Al arrancar la cosecha de un grano en una campaña, avisar al dueño para actualizar precio del grano, flete y embolsado | Piloto 2 |
| RB-22 | Un borrador en confirmación por vez por usuario. Si llegan varios mensajes juntos (por ejemplo, audios grabados sin señal), se encolan y se confirman de a uno en el orden en que se grabaron ("Tengo 5 cargas tuyas. La primera: …"). El vencimiento cuenta desde la pregunta del bot. Una carga sin responder recibe un único recordatorio a los 30 minutos y vence a las 3 horas sin guardarse. Las confirmaciones para anular o corregir algo ya cargado reciben el recordatorio a los 10 minutos y vencen a los 30\. El recordatorio no se manda dos veces ni pisa un "Sí" que llega en ese momento (decisión del 25/12/2026; todavía sin construir). Las cargas de un mismo mensaje se confirman juntas: el bot las muestra numeradas en un solo mensaje, un Sí las carga todas en una sola transacción y antes se puede corregir o sacar una ("la 2 fueron 5 mm", "la 3 no") | Piloto 1 |
| RB-23 | Si una labor cae en un ciclo cerrado, avisar; solo el dueño puede reabrirlo | Piloto 1 |
| RB-24 | Si llega un audio de cosecha, envío o venta antes del piloto 2, avisar que todavía no está disponible y guardar el mensaje para cargarlo después | Piloto 1 |
| RB-25 | La fecha de cada carga sale de lo que dice el audio (hoy, ayer, el martes) y se muestra siempre en la confirmación; no se usa la hora de llegada del mensaje, que puede ser horas después si se grabó sin señal. Las fechas se resuelven en la hora de Argentina (America/Argentina/Buenos\_Aires) y se guardan como fecha local; antes del piloto hay que probar con WhatsApp real si la hora del mensaje es la de grabación o la de envío. Las fechas aproximadas ("hace 4 días", "hace más o menos un mes y medio") se calculan y la confirmación dice de qué palabras salió la fecha, para corregirla si no es; lo vago ("hace unos días", "esta semana") se pregunta. La fecha sale solo del mensaje, nunca de la charla anterior | Piloto 1 |
| RB-26 | Si el nombre que dice la persona coincide con varios productos de su establecimiento o del catálogo (por ejemplo, "glifosato" con varias concentraciones), el bot manda en un solo mensaje la lista numerada con la concentración y el precio de cada uno, y la persona responde con el número, en cifras o en palabras, o con el nombre de la opción ("el 66"). Sin explicaciones ni preguntas extra; si hay una sola coincidencia, la usa directamente. Si una sola opción tiene todo lo que dijo la persona ("soja 60i62"), se usa esa sin mostrar la lista. Las opciones son los productos con ese nombre o alias, cada uno con su nombre visible y su precio (sin precio si carga un encargado que no tiene los costos habilitados, RB-18). La elección se muestra en la confirmación de la carga; si se dijo una marca o un alias, con su equivalencia ("Roundup (equivale a Glifosato 66%)"). Si en la misma carga hay dos o más productos para elegir y sus opciones solo cambian en la concentración, el bot los pregunta en un solo mensaje, sin precios, y la persona responde con los porcentajes, en ese orden o con los nombres: "¿Cuál es cada uno? Por ejemplo: «69 y 24»", y abajo "Glifosato: 69%, 66% o 79%" y "Cletodim: 24%, 48% o 36%". Si responde uno solo, el bot pregunta el que falta. Las semillas, los productos con alguna opción sin porcentaje y las listas con "Ninguno, crearlo nuevo" (RB-28) se preguntan de a uno, con la lista numerada (24/12/2026) | Piloto 1 |
| RB-27 | El bot no conversa: solo hace cargas, pide confirmación o un dato que falta y responde consultas del conjunto fijo (RB-17). Ante cualquier otro mensaje (por ejemplo, "¿va a llover mañana?") responde una sola vez con un texto fijo, sin generarlo con el modelo: "No te puedo responder eso. Solo cargo datos y respondo consultas sobre tus lotes, labores, stock, lluvias, costos y ventas." Si la persona sigue mandando mensajes fuera de tema, no responde más hasta que llegue una carga o una consulta válida. El objetivo es bajar el costo por mensaje; amplía RB-15 | Después |
| RB-28 | Un producto nuevo se crea dentro de la compra o la labor que lo nombra. El bot deduce la unidad y la categoría de lo dicho y, en semillas, el cultivo y el peso o las semillas por bolsa típicos. Antes de crearlo ofrece en un solo mensaje los productos parecidos que ya existen, numerados, más "Ninguno, crearlo nuevo". La confirmación muestra el producto tal como queda guardado junto con la carga, y Sí, Corregir o Cancelar valen para los dos; se guardan en una sola transacción | Piloto 1 |
| RB-29 | Si un precio se aleja más de 5 veces del precio de referencia del producto o de su precio de catálogo, o una dosis por hectárea se aleja más de 5 veces de las que ya se usaron con ese producto, la confirmación lo señala antes del Sí (por ejemplo, "¿US\$250 por litro? El precio de referencia es US\$5,30"). No bloquea la carga: la persona confirma o corrige | Piloto 1 |

## **4\. Requisitos no funcionales**

Las metas numéricas son propuestas para el piloto y se ajustan con los datos reales.

| ID | Área | Requisito | Meta propuesta |
| :---- | :---- | :---- | :---- |
| RNF-01 | Fiabilidad | Cada carga se ejecuta completa o no se ejecuta (transacción única); sin duplicados | 0 cargas parciales o duplicadas |
| RNF-02 | Precisión del bot | Porcentaje de cargas confirmadas sin ninguna corrección, medido desde el día 1 | 85 % por usuario; por debajo, pasa a modo sombra |
| RNF-03 | Seguridad | Aislamiento por establecimiento con Row Level Security; claves fuera del código; tokens permanentes de sistema | Sin acceso cruzado entre establecimientos |
| RNF-04 | Privacidad | Consentimiento expreso para guardar audios; el audio original se conserva 30 días, solo para auditoría, y después se destruye; inscripción de la base en la AAIP (Ley 25.326). En el piloto (18/12/2026) los audios no se borran solos y los términos lo dicen así: el plazo propuesto de 30 días queda sin confirmar y no se promete hasta que el sistema lo cumpla | Consulta con abogado, pendiente |
| RNF-05 | Auditoría | Tres capas: traza del bot por mensaje, auditoría de datos con valor anterior y nuevo, y logs técnicos con id de correlación | Todo cambio rastreable hasta su mensaje |
| RNF-06 | Trazabilidad | Ninguna carga se borra; se anula y queda registro | 100 % de cargas conservadas |
| RNF-07 | Rendimiento | Tiempo desde que llega el audio hasta que el bot pide confirmación. Mientras tanto WhatsApp muestra "escribiendo…", y el bot hace a la vez lo que se puede: lee los datos mientras clasifica y lee juntas las cargas de un mismo mensaje (23/12/2026) | Menos de 15 s en 9 de cada 10 mensajes |
| RNF-08 | Disponibilidad | Servicio siempre activo para recibir webhooks; reintentos si falla un paso | Ningún mensaje perdido |
| RNF-09 | Respaldo | Copias de la base: el plan gratuito de Supabase no tiene copias automáticas y se pausa tras una semana sin uso | Plan pago o respaldo diario propio durante el piloto |
| RNF-10 | Costo | Servidor de US\$5-10 por mes aceptable; resto en planes gratuitos durante el piloto | Presupuesto total a definir |
| RNF-11 | Usabilidad | Español rioplatense, interfaz usable desde el celular en el campo, respuestas del bot cortas | Validar con usuarios |
| RNF-12 | Observabilidad | Métricas: % confirmado sin corrección, campos corregidos, cancelados, tiempo hasta confirmar, costo por mensaje (incluye las lecturas adelantadas que no se usan, cerca de 1 de cada 5 mensajes) | Revisión semanal |
| RNF-13 | Portabilidad | Proveedores de transcripción, lenguaje y hosting intercambiables; canal de mensajería detrás de un adaptador | Sin dependencia exclusiva |
| RNF-14 | Mantenibilidad | Pruebas automatizadas con audios y casos reales; migraciones versionadas de la base | Cada corrección del piloto se vuelve un caso de prueba |
| RNF-15 | Escalabilidad | Hasta 20 usuarios a corto plazo; arquitectura multiestablecimiento, backend sin estado y cola de mensajes para crecer a cientos o miles sin rediseño | Crecer solo cambiando de plan |
| RNF-16 | Seguridad | El aislamiento por establecimiento lo aplica la base: al abrir cada transacción, el backend fija el establecimiento y el usuario (SET LOCAL app.establecimiento\_id y app.usuario\_id) y las políticas de Row Level Security comparan contra esos valores (current\_setting). Cubre al panel y al bot, que no tiene sesión de Supabase. El backend se conecta con un rol propio sin permiso para saltear RLS (no postgres ni service\_role) y las tablas usan FORCE ROW LEVEL SECURITY; la clave de servicio de Supabase, solo para tareas internas (por ejemplo, la carga del catálogo). El establecimiento de un usuario común sale de su membresía y no lo puede elegir. Acceso del administrador (RF-42): una marca de administrador en el usuario, que solo se pone a mano en la base; un selector de establecimiento en el panel visible solo para esa cuenta; el backend verifica la marca antes de fijar un establecimiento del que no es miembro, y nunca confía en lo que manda la pantalla; entra a un establecimiento por vez por el mismo camino que los demás, sin políticas del tipo "el administrador ve todo"; cada ingreso queda en la auditoría (RNF-18) y sus cambios llevan origen "administrador". Única excepción a "la clave de servicio es solo para tareas internas" (18/12/2026): el backend usa una clave secreta de Supabase propia para crear la cuenta de acceso en el alta (y borrarla si el alta falla). No la usa para leer ni escribir datos: eso sigue pasando por micampo\_app y RLS | Pruebas que intentan leer otro establecimiento y fallan, incluido un usuario común que pide un establecimiento ajeno y recibe un rechazo |
| RNF-17 | Privacidad | Audios en almacenamiento privado, accesibles solo con enlaces temporales y según el rol | Ningún audio con enlace público |
| RNF-18 | Auditoría | Cada ingreso del administrador a los datos de un establecimiento queda registrado y se informa en el consentimiento | 100 % de accesos registrados |
| RNF-19 | Seguridad | Cuentas con Supabase Auth (contraseñas con hash, confirmación de email, recuperación de contraseña, sesiones que vencen); correo con SMTP propio; verificar la firma de cada webhook de WhatsApp; solo HTTPS; claves en variables de entorno; límite de intentos en login y en el bot; una cuenta no habilitada no accede a ningún dato, y eso lo controlan el backend y la base, no solo la pantalla. El registro público de Supabase Auth queda cerrado (18/12/2026): las cuentas las crea el backend después de validar el código. La confirmación del email y el correo propio quedan para después del piloto. El alta tiene su propio límite de intentos (20 cada 10 minutos en total) | Ninguna contraseña ni clave en texto plano |
| RNF-20 | Mantenibilidad | La PWA pide primero a internet la página y los archivos de la app, y usa lo guardado en el celular solo sin conexión, para que cada arreglo llegue en la próxima apertura | Una versión nueva se ve en la primera apertura |
| RNF-21 | Portabilidad | El backend no depende de funciones propias de un proveedor de hosting: un solo contenedor (Dockerfile), configuración por variables de entorno, estado y cola solo en PostgreSQL y Supabase Storage (nada en memoria ni en el disco del servidor) y un endpoint /salud que consulta la base. Complementa a RNF-13 | Cambiar de hosting es cambiar el despliegue, sin tocar el código |

### **Seguridad: lo que no resuelve Supabase**

Supabase Auth ya cubre el hash de contraseñas, la confirmación de email, la recuperación de contraseña, el vencimiento de sesiones y el límite de intentos de login. Aparte hay que hacer:

* **Correo propio (SMTP):** el que trae Supabase es solo para pruebas y permite muy pocos envíos por hora; con usuarios reales hay que conectar un servicio de correo (Resend, SendGrid u otro).  
* **Firma de los webhooks:** verificar que cada mensaje que llega al backend lo firmó Meta; si no, cualquiera podría hacerse pasar por un productor.  
* **Verificación del teléfono:** el panel muestra un código y el usuario se lo manda al bot.  
* **Aislamiento por establecimiento en el backend** (RNF-16), audios privados (RNF-17) y registro de accesos del administrador (RNF-18).  
* **Lo básico:** solo HTTPS, claves en variables de entorno, límite diario de mensajes por usuario en el bot y respaldo diario.

### **Notificaciones**

Los avisos al celular van por WhatsApp con plantillas aprobadas por Meta (RF-40, RB-16): es donde ya está el usuario. Cada aviso que inicia el sistema tiene costo por mensaje, así que se usan solo para lo importante (arranque de cosecha, productos con precio pendiente, stock negativo). Las notificaciones de la PWA quedan para más adelante: en Android funcionan bien, pero en iPhone solo con la app agregada a la pantalla de inicio.

### **Observabilidad: trazas, métricas y alertas**

Las trazas se diseñan desde el principio, porque agregarlas después obliga a tocar cada operación. Todo se une por un mismo id: el del mensaje de WhatsApp.

| Capa | Dónde vive | Qué responde |
| :---- | :---- | :---- |
| Traza del bot | Tablas mensaje\_bot y evento\_bot (PostgreSQL) | Qué dijo el usuario, qué entendió el bot en cada paso, cuánto tardó y cuánto costó |
| Auditoría de datos | Tabla auditoria (PostgreSQL) | Qué cambió, quién, cuándo y desde qué mensaje |
| Logs técnicos | Logs en formato JSON con el id del mensaje, enviados a un servicio externo con plan gratuito | Qué falló en el servidor y por qué |
| Errores | Servicio de errores (por ej., Sentry, con plan gratuito) | Cada excepción, con su contexto y el id del mensaje |

**Panel de métricas del administrador** (por día y por usuario): mensajes recibidos; % confirmados sin corrección; campos más corregidos; cancelados; mensajes fuera de tema; tiempo por etapa (descarga, transcripción, borrador, respuesta); costo de transcripción y modelo por mensaje; errores; anulaciones; stock negativo.

**Alertas:** errores seguidos en el webhook o el worker; mensajes acumulados en la cola; respuesta de más de 15 s; costo diario por encima de un límite; servicio caído (monitor externo que consulta cada pocos minutos).

**Cuidados:** cada mensaje guarda la versión del prompt y de los modelos, para comparar antes y después de un cambio; los logs técnicos no guardan audios ni números de teléfono completos.

## **5\. Anexo: alta del bot en WhatsApp Cloud API**

El bot se da de alta en Meta en unos 9 pasos; los primeros 7 alcanzan para desarrollar con el número de prueba gratuito. Fuente: [guía oficial de Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started).

1. Registrarse como desarrollador en Meta for Developers con una cuenta de Facebook.  
2. Crear una app de tipo Business y agregarle el caso de uso de WhatsApp; esto crea o vincula un portfolio de Meta Business.  
3. En API Setup, usar el número de prueba que da Meta y anotar el Phone number ID y el WhatsApp Business Account ID.  
4. Agregar hasta 5 números destinatarios para probar.  
5. Probar el envío con el token temporal, que vence en unas 24 h.  
6. Crear el token permanente: en Business Settings → System users, crear un usuario de sistema, asignarle la app y la cuenta de WhatsApp con control total y generar el token con los permisos whatsapp\_business\_messaging y whatsapp\_business\_management. Guardarlo como secreto del backend, nunca en el código.  
7. Configurar el webhook: en WhatsApp → Configuration, cargar la URL pública del backend y un token de verificación propio, y suscribirse al campo messages.  
8. Para el piloto: agregar un número propio que no esté en uso en la app de WhatsApp y cargar un medio de pago. Sin verificación de empresa alcanza: hasta 250 clientes por día en mensajes que inicia el negocio y sin tope en los que inicia el usuario, pero el chat muestra el número en lugar del nombre.  
9. Más adelante: verificar la empresa en Meta Business para subir esos límites y mostrar el nombre.

Los pasos de la consola cambian seguido; ante una diferencia, manda la guía oficial.

## **6\. Costos estimados**

Estimaciones al 1 de diciembre de 2026, con los precios publicados por cada servicio; hay que reconfirmarlos antes de contratar. Los importes están en dólares, salvo el dominio. Supuestos: 5 cargas o consultas por productor por día, audios de unos 25 segundos y unos 2.000 tokens de entrada y 300 de salida por interacción.

| Pieza | Herramienta | Piloto (2 o 3 productores) | Producción (10 productores) |
| :---- | :---- | :---- | :---- |
| Base, Auth y Storage | Supabase | Free: US\$0 | Pro: US\$25 por mes |
| Backend y worker | Northflank (São Paulo) | Unos US\$5,40 por mes | Unos US\$5,40 por mes |
| Panel web | Cloudflare Pages | US\$0 | US\$0 |
| WhatsApp | Número de prueba de Meta; después, API oficial | US\$0 | US\$13 a 52 por mes según la mezcla de consultas y cargas (unos US\$33 con la mitad de cada una) |
| Transcripción | ElevenLabs Scribe v3 (US\$0,20 por hora de audio, más US\$0,05 por las palabras clave; precio de lista al 25/12/2026) | US\$0,5 a 0,8 por mes | Unos US\$2,6 por mes |
| Modelo de lenguaje | Claude Sonnet 5.5 (US\$2 y US\$10 por millón de tokens de entrada y de salida) | Unos US\$3 por mes | Unos US\$10 por mes |
| Correo de login | Resend, plan gratuito (3.000 por mes) | US\$0 | US\$0 |
| Dominio | Dominio .com.ar | Unos AR\$8.500 por año | Unos AR\$8.500 por año |
| Errores y monitoreo | Sentry y un monitor externo, planes gratuitos | US\$0 | US\$0 |
| Total por mes (sin dominio) |  | Unos US\$9 | Unos US\$76 con la mitad de cargas y de consultas; unos US\$95 si todo son cargas |

Por cada productor extra a 5 interacciones por día, el costo es de unos US\$4 a 8 por mes con WhatsApp oficial, porque el mensaje de respuesta domina el costo, y de unos US\$0,3 con un canal gratuito como Telegram (plan B).

* **Mensajes de WhatsApp:** desde el 1 de octubre de 2026 las respuestas del bot dentro de las 24 horas se cobran por mensaje entregado; los mensajes que manda el usuario no cuestan. La cifra de US\$0,026 por mensaje en Argentina sale de un revendedor, no de la tarifa de Meta (pendiente en Preguntas abiertas). Una página de precios de Meta indica 1.000 mensajes de servicio gratis por mes por número y otra no lo menciona, así que no se descontaron.  
* **Modelo de lenguaje:** desde el 17/12/2026 el bot usa Claude Sonnet 5.5 (US\$2 y US\$10 por millón de tokens de entrada y de salida), con respaldo automático si se niega a responder. En el banco de casos costó unos US\$0,0076 por mensaje (unos US\$7,60 cada mil); con Claude Haiku 5.5 eran unos US\$0,0005 por mensaje.  
* **Respaldo y pausa:** Supabase Free no tiene copias automáticas ni protección contra la pausa por inactividad; el piloto lo cubre con copia manual y ping diario (Parte 1, sección 6).  
* **Dominio:** el precio sale de una guía de 2025 y puede haber cambiado.

# **Parte 3: Decisiones y pendientes**

Lo decidido, con el porqué, para no volver a discutirlo; abajo, lo que sigue abierto.

## **Registro de decisiones**

| Fecha | Decisión | Por qué |
| :---- | :---- | :---- |
| Nov 2026 | Pasar de Firebase a PostgreSQL en Supabase y empezar de cero | Datos relacionales, transacciones confiables y cálculos de márgenes; los datos actuales no justifican migrar |
| Nov 2026 | Backend en Python (FastAPI), en un servicio siempre activo | Preferencia del equipo; US\$5-10 por mes es aceptable |
| Nov 2026 | Sin modo offline | El bot ya requiere internet |
| Nov 2026 | El bot de WhatsApp es la vía principal; confirma una carga por vez, con un solo borrador pendiente por usuario | Carga rápida desde el campo y correcciones simples |
| Nov 2026 | App como PWA instalable, no en tiendas | Un solo código, actualizaciones inmediatas y sin costo de tiendas |
| Nov 2026 | Orden: modelo de datos, operaciones, panel y bot | El bot se apoya en operaciones que ya funcionan |
| Nov 2026 | No se modelan caja ni pagos; un costo cuenta cuando se carga | Los productores usan cheques y cuentas corrientes; importa el costo, no el pago |
| Nov 2026 | Valores de referencia que se cargan una vez y se pueden reemplazar en cada carga | La carga por audio queda corta |
| Nov 2026 | Costo de una labor \= precio de referencia del servicio, sea propia o contratada; sin combustible por ahora | El precio de contratar ya incluye combustible, amortización y mano de obra; es más simple |
| Nov 2026 | Sin carga de maquinaria; los repuestos son productos con su modelo | Sin combustible, la maquinaria no cambiaba ningún número |
| Nov 2026 | La cosecha registra solo la producción; el stock de granos (bolsón por grano y acopios), los envíos y las ventas van aparte | En el bolsón se mezcla grano de varios lotes, así que una venta no se puede atribuir a un lote |
| Nov 2026 | Margen por ciclo a precio de referencia vigente; ventas reales, fletes y desmontes en el resultado del establecimiento | Consecuencia de la decisión anterior |
| Nov 2026 | Lo que liquida el acopio no se ajusta; sin descuento por merma en lo no vendido | El sistema no está conectado al acopio; el usuario acepta ese margen de error |
| Nov 2026 | Campaña \= grano \+ año agrícola de la siembra (mayo a abril) | Cubre girasol temprano y tardío sin botones de iniciar o terminar |
| Nov 2026 | Ciclo por lote que se cierra al terminar la cosecha; las labores van al ciclo según su fecha; solo el dueño reabre un ciclo | Evita labores en el ciclo equivocado |
| Nov 2026 | Roles dueño y encargado desde el piloto; un establecimiento por usuario | Algunos productores del piloto trabajan con encargado |
| Nov 2026 | El stock negativo se permite con aviso | En la práctica se usan productos antes de cargar la compra |
| Nov 2026 | Modo confirmado desde el primer día, con revisión diaria; modo sombra como interruptor por usuario | Aprobar cada carga a mano era demasiado asincrónico |
| Nov 2026 | Avisos por WhatsApp con plantillas; notificaciones de la PWA más adelante | El usuario ya está en WhatsApp; en iPhone la PWA solo notifica si está instalada |
| Nov 2026 | Piloto 1 (todo menos cosecha) antes del 15 de diciembre; piloto 2 (cosecha y granos) en enero | Llegar a la siembra de soja con lo que se usa primero |
| Nov 2026 | Sin señal, la carga se hace con audios de WhatsApp que se mandan solos al volver la señal; el bot los encola y confirma de a uno, con la fecha que dice el audio. El panel sin conexión queda para más adelante | WhatsApp ya guarda los mensajes sin señal; casi no requiere trabajo extra |
| Nov 2026 | Solo WhatsApp, desarrollado y probado con el número de prueba y lanzado sin verificación de empresa; el bot pasa por un adaptador de canal y Telegram queda como plan B, sin desarrollo ahora | Sin verificar alcanza para el piloto (los mensajes que inicia el usuario no tienen tope); el adaptador es barato y protege ante cambios de reglas de Meta |
| Nov 2026 | El tipo de cambio es el dólar divisa (mayorista), igual para todos los establecimientos | Es la cotización con la que se liquidan las operaciones del agro (granos, insumos) |
| Nov 2026 | El ciclo empieza en preparación con la primera labor del lote y la siembra le fija cultivo y campaña; un solo ciclo abierto por lote | Las labores antes de la siembra (barbecho) y el cultivo de segunda necesitaban un ciclo claro al que ir |
| Nov 2026 | La venta se carga en toneladas con el precio bruto por tonelada; el secado no se calcula por ahora y los costos (flete) quedan en plata | Lo que más importa de la venta son las toneladas, que el usuario cotiza cuando quiere; el descuento por secado varía por acopio |
| Nov 2026 | Repuestos: solo stock por modelo (las compras suman y el uso descuenta); el uso por máquina va con el módulo de maquinaria | Al cliente le interesa saber cuántos filtros, cubiertas y correas tiene; la maquinaria queda para más adelante |
| Nov 2026 | En la app solo se registran ventas; cualquier otra salida de grano es un ajuste de stock (kilos, ubicación y motivo opcional, sin precio), que no cuenta como ingreso | El rinde sale de la cosecha completa y el stock coincide con lo que hay en el campo, sin cargar en la app ventas que el productor no quiere registrar; el mismo ajuste sirve para merma, consumo propio y pérdidas |
| Nov 2026 | Los repuestos usan la unidad "unidad"; las categorías de producto son herbicida, insecticida, fungicida, coadyuvante, fertilizante, semilla, repuesto u otro | Los repuestos se cuentan por pieza ("cambié 2 filtros"), y una lista fija de categorías permite validar y filtrar sin configuración extra |
| Nov 2026 | El catálogo base viene precargado desde un CSV que mantiene el administrador; al usar un producto del catálogo por primera vez, el sistema crea solo la copia del establecimiento (las semillas traen un peso por bolsa típico que el usuario puede cambiar). Los productos propios quedan solo en su establecimiento. Los repuestos tienen tipo (cubierta, filtro, correa u otro), modelo obligatorio de texto libre, rodado en las cubiertas y notas opcionales; el bot ofrece los repuestos parecidos que ya existen antes de crear uno nuevo | El usuario no tiene que dar de alta lo que ya está en el catálogo, y no se cargan dos veces los mismos repuestos con otra escritura |
| 25 Nov 2026 | El dólar es global: lo cargan solo el administrador o la descarga automática; las compras y labores en pesos lo toman solas, salvo que se diga otro (RN-16) | Es la cotización con la que se liquida el agro y conviene un solo valor para todos |
| 25 Nov 2026 | Tipos de labor: siembra, pulverización (mosquito, dron, avión), fertilización, carpidor, disco, rastra cadena, rolo picador, carpida manual y otra. El barbecho es la etapa en preparación del ciclo y la cosecha no es una labor | Cubre las labores reales del piloto; barbecho y cosecha ya tenían su lugar en el modelo |
| 25 Nov 2026 | Una labor con más hectáreas que las limpias del ciclo se rechaza; las labores no se editan, se anulan; la semilla solo va en una siembra de su cultivo y los repuestos no son insumos (RN-34 a RN-36) | Mantiene consistentes el stock, los costos y el rinde |
| 26 Nov 2026 | Ciclo: se cierra con "cerrar lote" (dueño o encargado, o el bot al sembrar otro cultivo); reglas de fechas alrededor del cierre; la siembra reemplaza el cultivo planeado y se rechaza con otro cultivo abierto; solo el dueño reabre, si no hay otro ciclo abierto (RN-02) | Que cada labor caiga en un único ciclo posible, sin ambigüedad |
| 26 Nov 2026 | Un costo incompleto se completa con lo primero que aparezca (precio fijado por el dueño, compra con precio o valor de referencia nuevo) y después queda fijo, también en ciclos cerrados (RN-10) | No dejar labores sin costo por un dato que llega después |
| 26 Nov 2026 | Los valores de referencia rigen desde el día en que se cargan; una labor anterior al primer valor usa ese primero (RN-29) | Evita fechas retroactivas que cambien costos pasados |
| 26 Nov 2026 | La carpida manual y la labor "otra" se costean con temporales, con un costo dicho o como personal propio (costo cero); el costo real de las demás labores se carga solo si fueron contratadas (RN-11, RN-17). Reemplazada el 17/12/2026 en lo que dice de la carpida manual y "otra"; lo del costo real de las demás sigue vigente | El sueldo del personal propio ya es costo del establecimiento (RN-15) |
| 26 Nov 2026 | El dueño elige qué ven todos los encargados de su establecimiento: sin costos (por defecto), solo costos o todo (RB-18) | Algunos dueños delegan en el encargado el seguimiento de costos |
| 1 Dic 2026 | Backend con dos opciones de hosting, Render Free (piloto, sin costo) o Fly.io (región São Paulo, unos US\$6 a 11 por mes), y código portable entre ambas: un solo contenedor, configuración por variables de entorno y estado solo en PostgreSQL. Reemplazada el 23/12/2026: va en Northflank | El piloto es de 2 o 3 productores conocidos y no justifica el gasto; Render Free puede dormirse y Fly.io queda como salida inmediata. El servicio siempre activo (RNF-08) sigue valiendo para producción |
| 1 Dic 2026 | El piloto usa el número de prueba de Meta (hasta 5 destinatarios, sin número propio ni verificación); el número propio del anexo pasa a ser el paso siguiente, antes de superar los 5 destinatarios | Es gratis y sin riesgo de bloqueo para 2 o 3 productores conocidos y avisados; precisa la decisión de lanzar con número propio sin verificación |
| 1 Dic 2026 | El piloto usa Supabase Free, con copia de seguridad manual (pg\_dump, RNF-09) y un ping diario a la base; se pasa a Pro cuando entren datos que no se puedan perder | Los datos del piloto se pueden perder; posterga US\$25 por mes sin cambiar el diseño |
| 1 Dic 2026 | Vokki (gateway no oficial que conecta un número por QR, como WhatsApp Web; US\$19,90 por número por mes, con mensajes ilimitados) queda como alternativa descartada por ahora | No es la API oficial: WhatsApp prohíbe el acceso automatizado y no hay datos de tasas de bloqueo, solo casos sueltos, con riesgo de perder el número y el canal. El diseño ya permite un número propio sin verificación de empresa, y Vokki solo ahorra desde unos 6 a 8 productores a 5 cargas por día. Se puede reevaluar cuando el costo por mensaje pese |
| 1 Dic 2026 | Catálogo de productos: alias y concentración opcionales, y las semillas traen cultivo, variedad y kg por bolsa típico; el usuario puede cambiar el precio de su producto. Si un nombre coincide con varios productos, el bot manda la lista numerada con concentración y precio en un solo mensaje (RB-26). El bot no conversa fuera de cargas y consultas (RB-27, para más adelante) | Los productores nombran los productos por marca o sin concentración, y para estimar costos y márgenes alcanzan precios y pesos de bolsa aproximados |
| 1 Dic 2026 | Catálogo: código numérico estable por categoría (1xxx herbicida, 2xxx insecticida, 3xxx fungicida, 4xxx coadyuvante, 5xxx fertilizante, 6xxx semilla, 7xxx repuesto, 8xxx otro), alias como lista, formulación, concentración numérica, cultivo por código, semillas por bolsa, marca de activo y semilla de uso propio valuada al precio de la bolsa comercial más barata del cultivo. El administrador lo mantiene en una planilla de Google con listas desplegables y lo carga con un script que inserta o actualiza por código. El nombre se guarda sin la concentración y el nombre visible se arma solo | El código permite corregir un nombre sin duplicar el producto al volver a importar; el resto acerca el catálogo a cómo habla el productor y evita errores de tipeo al cargarlo |
| 1 Dic 2026 | Un producto nuevo se crea dentro de la carga que lo nombra, con una sola confirmación que muestra cómo queda guardado (RB-28). Durante el piloto el administrador corrige datos desde el panel, entrando como el establecimiento y con las mismas operaciones, nunca con SQL directo (RF-42). El bot avisa antes del Sí cuando un precio o una dosis se alejan mucho de lo habitual (RB-29). La corrección de precios con recálculo y la lista de productos propios para ampliar el catálogo quedan para más adelante | Crear el producto en la misma carga evita un trámite aparte; corregir con las operaciones del sistema mantiene stock, costos y auditoría; el aviso de valores raros ataja el error más probable, un audio mal entendido |
| 3 Dic 2026 | Panel web: si la revisión de una carga no trae avisos, se guarda directo; si trae avisos (por ejemplo, ya hay mm cargados ese día), los muestra y la persona elige Guardar igual o Corregir. El bot sigue pidiendo el Sí en cada carga (RB-07) | En el panel la persona escribió el dato y lo está viendo; el Sí del bot existe porque el audio se puede entender mal. Pedirlo también en el panel sería un paso extra sin beneficio |
| 3 Dic 2026 | Cada carga del panel lleva una clave contra duplicados (Idempotency-Key): la misma carga reintentada tras un corte no se guarda dos veces. Es el equivalente del panel a RB-02 (RNF-01) | Con poca señal, el backend puede guardar y la respuesta no llegar; al reintentar quedaría una carga doble que mueve stock y costos |
| 3 Dic 2026 | La sesión del panel queda abierta en el celular hasta que la persona sale o vence en Supabase: no se pide la contraseña en cada apertura ni se cierra por inactividad. "Olvidé mi contraseña" va con la pantalla de cuenta (RF-23, RNF-19) | Cada persona usa su propio celular y entrar en cada apertura molesta en el campo. En el piloto el administrador resetea contraseñas a mano |
| 3 Dic 2026 | Lluvias en el panel: calendario por mes con los mm de cada día y las cargas del día que se toca; la fecha se elige con los botones Hoy y Ayer o con el calendario del celular, y al guardar se muestra un aviso de Listo (RF-35) | Ver de un vistazo cuándo y cuánto llovió; Hoy y Ayer resuelven la mayoría de las cargas con un toque |
| 4 Dic 2026 | El historial muestra la actividad del establecimiento (labores, cosechas, lluvias y movimientos de stock) y lo ven todos; el dueño además ve correcciones y anulaciones. El audio original se guarda 30 días, solo para auditoría, y no se escucha desde el panel (RF-38, RNF-04) | Es el registro diario del trabajo; para revisar una carga alcanzan sus datos |
| 4 Dic 2026 | Los temporales se pagan por día y por persona, en pesos por defecto; se eliminan el pago por hora y las horas por día (RN-17, RF-27). El pago por día de referencia en pesos se pasa a US\$ al cargarlo, con el tipo de cambio de ese día, y queda fijo. Reemplazada el 17/12/2026 en lo que dice de los temporales; lo del tipo de cambio en las cargas en pesos sigue vigente | Es como se arregla el pago en el campo y pide un dato menos. Pasar los pesos a US\$ una sola vez es lo más simple, y la diferencia con el dólar del día de cada labor es despreciable. Además, toda carga en pesos usa el tipo de cambio actual (el último cargado), sin mirar su fecha, y el tipo de cambio solo se elige en la venta (RN-16, RF-21): la precisión no hace falta y así a nadie le aparece "no hay tipo de cambio" |
| 4 Dic 2026 | Panel web: inicio con el resumen del establecimiento, barra con Configurar, Inicio e Historial, botón Cargar datos y labor en una sola pantalla (RF-43, RF-44). Canales, cunetas y obras generales quedan fuera de la primera versión | La navegación anterior era demasiado minimalista; esas obras son un costo despreciable que agrega complejidad |
| 4 Dic 2026 | El productor se registra solo, pero la cuenta no tiene acceso hasta que el administrador la habilita a mano (RF-23). En el piloto, reemplazada el 18/12/2026 por el código de invitación | Así entran solo los productores que vos aceptás |
| 4 Dic 2026 | El combustible (solo gasoil) se carga como costo del establecimiento, no como stock: litros, fecha y precio por litro o total, en pesos por defecto con el tipo de cambio actual. Lo cargan el dueño y el encargado; no entra en el costo de las labores ni en el margen por lote (RF-45, RN-15). Reemplazada el 21/12/2026: no es un costo | Así queda registrado cuánto se gasta en gasoil, sin el trabajo de controlar un stock que se pierde en fugas y consumos que nadie anota (el stock de combustible sigue en la sección 6\) |
| 6 Dic 2026 | Si un encargado sin costos habilitados dice un precio en una carga por el bot, la confirmación se lo repite tal como lo dijo, en su moneda. Nunca ve lo que calcula el sistema: US\$, totales ni costos de insumos o de la labor (RB-18, HU-08) | RB-07 pide repetir los números clave: sin eso, un precio mal entendido no se podría corregir |
| 13 Dic 2026 | El precio de referencia de un producto es el último precio informado (compra con precio o cambio manual), no el promedio ponderado (RN-04, RF-04, RF-05, RN-30) | Con precios que suben, el promedio tarda en alcanzar el precio real y los costos quedan por debajo; el último precio es el valor de reposición y se entiende sin explicación |
| 13 Dic 2026 | El bot pregunta lo menos posible: acepta el nombre de la opción además del número, toma marcas y alias aclarando la equivalencia, no vuelve a proponer un producto rechazado y, si la unidad no es la del producto, pregunta una vez en la suya (RB-08, RB-26) | Cada pregunta de más le cuesta tiempo a quien carga, además de mensajes y tokens |
| 15 Dic 2026 | Panel web: la barra pasa a Inicio, Lotes, Historial y Más, con un botón flotante chico "+ Cargar" (labor, lluvia, gasoil, desmonte y compra). Más agrupa productos y stock, valores de referencia, campos y lotes, equipos y la cuenta. Las pantallas de carga no marcan ninguna pestaña. Reemplaza la barra del 4/12 (RF-43) | El panel es para ver y encontrar, porque la carga va casi toda por el bot. El lote es la unidad con la que piensa el productor y no tenía lugar; el stock es información de todos los días y estaba dentro de Configurar |
| 15 Dic 2026 | Una pulverización con dron o avión se carga sin exigir que el equipo sea propio ni que esté marcada como contratada (RN-11) | El chequeo frenaba a quien tiene el equipo y no lo cargó; la confirmación ya muestra el equipo |
| 17 Dic 2026 | Bot: las cargas de un mismo mensaje se confirman juntas, numeradas en un solo mensaje, y antes del Sí se puede corregir o sacar una; corregir o anular lo cargado por el bot vale para las cargas propias de los últimos 7 días; las fechas aproximadas ("hace 4 días") se calculan y se avisa de dónde salen; un costo dicho sin decir si fue contratado se pregunta (RB-22, HU-21, RB-10, RB-25, RF-10) | En la prueba del 17/12 confirmar de a una cansaba, la corrección de mosquito a dron terminó en una carga duplicada, "hace 4 días" no se entendía y un costo sin "contratado" trababa la carga sin salida |
| 17 Dic 2026 | El bot pasa de Claude Haiku 5.5 a Claude Sonnet 5.5, con respaldo automático si se niega a responder; se puede volver a Haiku con la variable MICAMPO\_MODELO (Parte 2, sección 6\) | En el banco de casos (16 conversaciones de las pruebas) Sonnet acertó 12 y Haiku 10, con la misma demora; cuesta unos US\$7,60 cada mil mensajes |
| 17 Dic 2026 | La carpida manual se costea con su precio de referencia por ha o con un costo dicho (sin necesidad de marcarla como contratada); "otra", solo con un costo dicho; sin costo, quedan incompletas. Se sacan los temporales y el personal propio; lo ya cargado conserva su costo y el pago por día de referencia queda archivado (RN-17, RF-27, RN-11, RF-10, RN-10) | Es la misma forma de costear que las demás labores, pide menos datos y el piloto no necesita más precisión |
| 17 Dic 2026 | Las bolsas van enteras: el total de cada carga se redondea para arriba, en labores y en compras (RN-13) | En el campo no existe media bolsa en el stock, y lo que se usa de una bolsa empezada se pierde |
| 18 Dic 2026 | La siembra puede llevar la distancia entre surcos, en cm, opcional, de 15 a 100\. El bot la anota si se dice y no la pregunta. No cambia costos ni stock (RF-08, RB-08) | Es un dato de manejo que se conoce al sembrar; opcional, no suma pasos a la carga |
| 18 Dic 2026 | El Historial se filtra por persona, tipo, fecha y lote, con las anuladas como un filtro que ve solo el dueño. Labores deja de ser un listado aparte: lleva al Historial filtrado (RF-38) | Todo lo cargado se busca en un solo lugar; una corrección se ve como la carga anulada, con su motivo, y la nueva |
| 18 Dic 2026 | En el piloto la cuenta se crea con un código de invitación de un solo uso que genera el equipo, sin confirmar el email por correo (RF-23, RNF-19) | Son pocas personas y conocidas; evita configurar un servicio de correo y que se registre cualquiera |
| 18 Dic 2026 | Los términos se aceptan al crear la cuenta, con un texto corto junto al botón y sin casilla; se guarda quién, cuándo y qué versión (RF-23, RNF-04) | Menos pasos, y queda registro de qué texto aceptó cada persona |
| 18 Dic 2026 | El backend usa una clave secreta de Supabase propia, solo para crear la cuenta de acceso en el alta (RNF-16) | Permite cerrar el registro público de Supabase; los datos siguen pasando por RLS |
| 21 Dic 2026 | La resiembra es una siembra marcada, no una labor aparte (RF-08) | Mismas reglas y precio; se distingue de una siembra repetida por error |
| 21 Dic 2026 | El stock negativo se avisa solo en el panel (RN-32). Precisada el 23/12 | Los mensajes del bot quedaban largos y confusos |
| 21 Dic 2026 | Se recalculó por única vez el servicio de 9 labores de La Victoria, cargadas con valores de referencia equivocados (excepción a RN-10 y RNF-16, que siguen vigentes) | Anular y volver a cargar movía stock y ciclos, con más riesgo de error |
| 21 Dic 2026 | Una labor en varios lotes es una carga por lote (RF-08) | Cada lote tiene su ciclo y sus costos; se puede corregir o anular uno sin tocar los demás |
| 21 Dic 2026 | Las notas van solo en la siembra (RF-08) | Es donde se pidieron: distancia entre surcos y semillas por metro |
| 21 Dic 2026 | El gasoil es una nota informativa con precio opcional; no suma a ningún costo (RF-45, RN-15). Reemplaza la decisión del 4/12 | El precio de cada labor ya incluye el gasoil del tractor: sumarlo lo contaba dos veces |
| 21 Dic 2026 | El desmonte sale del panel y del bot por ahora (RF-02, RN-18) | Se retoma más adelante |
| 21 Dic 2026 | El bot ya no muestra el total de litros, kilos o bolsas usados en una labor, solo la dosis por hectárea (RN-13) | Mensajes más cortos y fáciles de leer |
| 21 Dic 2026 | Cuando una carga queda sin confirmar, el bot manda un único recordatorio. Una carga lo recibe a los 30 minutos y vence a las 3 horas; una confirmación para anular o corregir, a los 10 minutos y vence a los 30 (RB-22; plazos del 25/12) | El vencimiento solo se mira cuando la persona vuelve a escribir: el 19/12 una siembra quedó sin cargar y nadie se enteró |
| 22 Dic 2026 | La lluvia se carga general o por puntos de lluvia, y los mm de un día son el promedio de los puntos (RF-35) | En un mismo establecimiento no llueve igual en todos lados |
| 23 Dic 2026 | El backend de producción va en Northflank (São Paulo) y no en Fly.io. Reemplaza la decisión del 1/12 | Fly.io dejó de aceptar servidores nuevos en São Paulo y no le quedan regiones en Sudamérica. El contenedor es portable: no cambió el código |
| 23 Dic 2026 | El gasoil se carga como comprado o como traído, y se ve cuánto queda a favor (RF-45). El panel lo muestra con un camión; la compra se carga junto con la de insumos | Se compra una cantidad grande y la van trayendo de a poco: hacía falta saber cuánto falta que traigan |
| 23 Dic 2026 | Cada silobolsa se sigue por separado, en lugar de un solo bolsón por grano (RN-33). Ya se puede cargar, ver, consultar y anular; sacar kilos, entregas y precios van después | Es como se manejan en el campo: hay que saber qué hay en cada una y dónde está |
| 23 Dic 2026 | La silobolsa guarda el lote de origen, opcional (RN-33) | Hace falta para calcular después el costo por kilo de lo guardado |
| 23 Dic 2026 | La orden para el plaguero se guarda sin pedir el "Sí"; lo que lo pide es "hecho", que carga la labor (RF-46, RB-07) | La orden no cambia stock ni costos, y si está mal se hace otra |
| 23 Dic 2026 | El bot avisa el stock negativo solo cuando un producto pasa a negativo, y ofrece cargar la compra (RN-32). Precisa la decisión del 21/12 | Avisar en cada carga cansaba; avisar una vez sirve para acordarse de cargar la compra |
| 23 Dic 2026 | El tanque y el caldo los carga el dueño, por equipo, y se pueden cambiar en cada orden (RF-37, RF-46) | Un tanque equivocado da mal la mezcla: no se calcula con un valor supuesto |
| 23 Dic 2026 | El bot muestra "escribiendo…" en lugar de mandar "Procesando el audio...", y hace a la vez lo que antes hacía de a un paso (RNF-07) | La espera se notaba. Se aceptan algunas llamadas de más al modelo a cambio de unos 2 segundos menos |
| 23 Dic 2026 | El margen real resta la cosecha y el alquiler (RN-22); el grano guardado muestra el valor bruto y el neto estimado (RN-24); el grano entregado con precio fijado pasa a vendido (RN-33). Para el piloto 2 | Para que el margen real y la estimación cuenten lo mismo |
| 24 Dic 2026 | Dos o más productos con varias concentraciones se eligen con una sola respuesta ("69 y 24"), en labores, órdenes y compras (RB-26) | Cada pregunta de más son unos 20 segundos, y con un audio es más cómodo decir los porcentajes que números de lista. A cambio, esa pregunta no muestra los precios |
| 24 Dic 2026 | El panel se rediseña con la maqueta del equipo: "Cargar" va en la barra y, en la compu, las secciones van arriba (RF-43). Reemplaza la barra del 15/12 | Con más secciones (silobolsas, gasoil, órdenes) hacía falta ver más desde Inicio y llegar con menos toques |
| 24 Dic 2026 | Una orden se marca como hecha desde Inicio sin confirmación, y se puede deshacer ahí mismo (RF-43, RF-13) | Es lo que más se hace con una orden. Deshacer cuesta lo mismo que confirmar y solo se usa cuando hubo un error |
| 24 Dic 2026 | En el panel, un lote sin ciclo figura como "En preparación" | Para el productor es lo mismo: un lote que todavía no tiene cultivo |
| 24 Dic 2026 | El margen y el rinde de equilibrio están solo en la calculadora, «¿Cuánto me deja?» (RF-47) | Así hay una sola cuenta de margen |
| 24 Dic 2026 | Los lotes van agrupados por campo, por orden alfabético; por actividad o por costo por ha se elige (RF-44) | El productor se acuerda de dónde está cada lote; si el orden cambia solo, lo tiene que buscar |
| 24 Dic 2026 | La calculadora de margen se guarda por lote y campaña; el precio y el flete, por grano (RF-47, RN-29) | El precio es el mismo para todos los lotes de un grano; el rinde y el alquiler, no |
| 24 Dic 2026 | La calculadora la guarda solo el dueño (RF-47, RB-18) | Es su estimación: otro que la cambie sin avisar la vuelve poco confiable |
| 24 Dic 2026 | En la calculadora, lo gastado a mano se elige por lote y reemplaza a lo cargado (RF-47) | Hay lotes sin todas las labores cargadas |
| 24 Dic 2026 | Un producto que queda dos veces en una labor se pregunta, en vez de sumarse (RB-08) | Puede ser una repetición del audio o dos nombres de lo mismo, y sumarlo duplicaba el stock usado y el costo sin que nadie lo notara |

## **Preguntas abiertas**

Quedan tres temas abiertos; ninguno cambia el modelo de datos.

* ☑ Permisos del encargado: resuelto el 26/11/2026; el dueño elige qué ven los encargados (sección 2).  
* ☐ **Privacidad:** consulta con abogado sobre consentimiento, retención de audios e inscripción en la AAIP. Los términos del piloto se aprobaron el 19/12/2026; falta armar y probar el procedimiento para borrar una cuenta, sus mensajes y sus audios cuando alguien lo pida.  
* ☐ **Costo de WhatsApp en Argentina:** a confirmar con Meta.  
* ☐ **Precio al usuario:** en dólares; el monto se define al final.

## **Notas a tener en cuenta**

Puntos del diseño que alcanzan para el piloto pero pueden fallar en algunos casos; conviene revisarlos con los datos reales.

* Precio con stock negativo (RN-04): lo que se usó mientras el stock estaba negativo se costeó con el precio de referencia anterior y, como el costo queda fijo al cargar (RN-10), no se corrige cuando llega la compra. Si la compra trae un precio muy distinto, esas labores quedan con un costo de insumos más bajo o más alto que el real.

* Una compra, aunque sea chica, define sola el precio de referencia: si trae un precio fuera de lo normal, ese precio se usa en todas las labores siguientes hasta la próxima compra con precio o un cambio a mano.

* Anular la compra que fijó el precio vuelve al precio de referencia anterior, pero no cambia el costo de las labores ya cargadas.

* Para que estos casos sean pocos, el aviso de stock negativo (RN-32) le pide al usuario que cargue la compra que falta.
