# Decisiones que faltan pasar al Google Doc

El documento que manda es el Google Doc "MiC - Documento de Diseño". Acá queda **solo lo decidido que todavía no está ahí** (revisado contra el Doc el 19/12/2026). Al pasar un punto, se borra de este archivo y se actualiza `diseno.md`.

Las migraciones que nombran `decisiones-13-12.md`, `decisiones-15-12.md`, `decisiones-17-12.md` o `decisiones-18-12-cuenta.md` se refieren a las secciones de acá (no se editan porque ya están aplicadas).

---

## 13/12 · Precio de referencia: el último precio de compra, no el promedio ponderado

**Modifica RN-04, RF-04, RF-05 y RN-30.**

- Cada producto (insumos, semillas, repuestos) tiene un **precio de referencia**.
- **Compra con precio:** se usa el precio dicho, y el precio de referencia del producto pasa a ser ese. La confirmación lo aclara a quien ve costos, por ejemplo: "El precio de referencia del Glifosato 66% pasa de US$ 4 a US$ 4,5 el litro."
- **Compra sin precio:** se valúa al precio de referencia, que no cambia. La confirmación dice cuál es ("a US$ 5,3 el litro, precio de referencia"), y la persona puede corregirlo ahí mismo. Si lo corrige, pasa a ser una compra con precio.
- **Los costos ya cargados no cambian** (RN-10): una labor queda con el precio vigente al cargarla.
- **Anular la compra que fijó el precio** vuelve al precio de referencia anterior.
- **El cambio manual del precio de referencia** de cualquier producto o servicio se hace desde el panel, en cualquier momento (dueño, o encargado con costos habilitados). Por el bot queda como limitación: se agrega más adelante si hace falta.
- **Orden:** vale lo último que se informó, sea una compra con precio o un cambio manual: por la fecha de la compra (un cambio manual cuenta con el día en que se hizo) y, el mismo día, lo último cargado. Así, una factura vieja cargada tarde no pisa un precio más nuevo. (Confirmado por el equipo el 13/12.)
- **Gasoil:** ya no se valúa ni suma a los costos (ver "21/12 · El gasoil no es un costo").

**Motivo:** con precios que suben (por ejemplo, un 30% después de seis meses de compras), el promedio ponderado tarda en alcanzar el precio real y los costos quedan por debajo. El último precio es el valor de reposición y se entiende sin explicación.

**Reemplaza:** el promedio ponderado de RN-04 y RF-05, y la nota "Promedio con stock negativo".

---

## 13/12 · El bot pregunta lo menos posible

Criterio general: cada pregunta de más le cuesta tiempo a quien carga, mensajes y tokens. Se ajustan estos casos, vistos en las pruebas del 13/12:

- **Respuestas a una lista:** valen el número en cifras o en palabras ("uno", "la segunda") y el nombre de la opción ("Glifosato 66%", "el 66"). Antes solo valía "1".
- **Marca o alias:** si lo dicho es una marca o un alias de un producto (por ejemplo, "Roundup" es el Glifosato 66%), se toma ese producto y la confirmación aclara la equivalencia: "Roundup (equivale a Glifosato 66%)".
- **Unidad que no es la del producto:** si dijo litros y el producto va en kilos, no se bloquea la carga. Se pregunta una vez la dosis en su unidad ("Glifosato 79% se carga en kilos. ¿Cuánto se usó? … en kilos"), y una respuesta como "2,5 kilos por hectárea" se toma sin pasar por el modelo.
- **"No dije X, dije Y":** si la persona rechaza el producto elegido, ese producto no se vuelve a proponer, y se ofrece crear el que dijo con su nombre. Se conserva la dosis que ya había dicho.
- **Lote con el campo adentro:** "el lote de Sánchez 1" encuentra el Lote 1 del Campo Sánchez.

---

## 15/12 · Sin chequeo de equipo propio en la pulverización

### Qué cambia

Una pulverización con dron o avión se carga aunque el establecimiento no los tenga como propios, sin preguntar si fue contratada. El chequeo castigaba a quien tiene dron y no lo cargó. El servicio se costea con el precio de referencia de ese equipo. El costo real se sigue cargando solo si la labor fue contratada (RF-10 no cambia).

### Texto para pegar

#### RN-11 (Labores): reemplazar la celda entera

**Nuevo:**

> El costo operativo de una labor es el precio de referencia del servicio para ese tipo de labor × ha, sea propia o contratada; el costo real se carga solo si la labor fue contratada ("contraté servicio"), por hectárea o total, en dólares o en pesos; la carpida manual y la labor "otra" siguen RN-17 (la carpida admite un costo dicho sin ser contratada). Toda pulverización tiene equipo: mosquito por defecto, o dron o avión solo si el usuario lo dice explícitamente; la confirmación siempre muestra el equipo. El equipo no tiene que ser propio ni estar cargado en el establecimiento, y no se pregunta si la pulverización fue contratada por el equipo usado. El combustible no se calcula por ahora

Incluye el cambio de RN-11 de la carpida (más abajo).

**Se saca:** "Una pulverización propia solo puede usar equipos que el establecimiento tiene (por defecto, solo mosquito); si no, el bot pregunta si fue contratada."

#### Registro de decisiones (fila nueva)

| Fecha | Decisión | Motivo |
|---|---|---|
| 15 Dic 2026 | Una pulverización con dron o avión se carga sin exigir que el equipo sea propio ni que esté marcada como contratada (RN-11) | El chequeo frenaba a quien tiene el equipo y no lo cargó; la confirmación ya muestra el equipo |

---

## 17/12 · La carpida manual se costea por ha; se sacan los temporales y el personal propio

**Decisión:**

- **Carpida manual:** se costea con su precio de referencia por ha (concepto "servicio de labor", el que regía en la fecha de la labor, RN-29) o con el costo que dice el usuario (`costo_real`, por ha o total, en US$ o en pesos). Si no hay ninguno, queda con costo incompleto, y el precio por ha que se cargue después la completa (RN-10).
- **Labor "otra":** se costea solo con un costo dicho. No tiene precio de referencia porque cada una es distinta. Sin costo dicho, queda incompleta hasta que alguien lo cargue.
- **La carpida no necesita "contraté servicio"** para aceptar un costo dicho: RF-10 no se aplica a ella.
- **Se sacan los temporales** (personas × días × pago por día) **y el personal propio** (costo cero). Si alguien dice "3 temporales 2 días", el bot no hace ninguna cuenta. Usa el precio por ha de referencia y lo aclara en la confirmación. Si no hay precio por ha, pregunta cuánto costó. Con un "no sé", la labor queda con costo incompleto.
- **Lo ya cargado no cambia** (RN-10): una carpida vieja con temporales conserva su costo y su detalle, que se pueden leer pero no cargar de nuevo. El pago por día de referencia que estaba cargado queda archivado, no se borra.

**Motivo:** el piloto no pide más precisión. Un precio por ha se entiende sin explicar, es igual que en el resto de las labores y pide menos datos en cada carga.

**Reemplaza:** la decisión del 26/11 sobre la carpida manual y "otra" y la del 4/12 sobre el pago por día de los temporales.

### Texto nuevo para el Google Doc

#### RN-17 (Labores)

**Nuevo:** La carpida manual se costea con su precio de referencia por ha (servicio de labor, el que regía en la fecha de la labor, RN-29) o con un costo dicho por el usuario, por ha o total, en dólares o en pesos, sin necesidad de marcarla como contratada. La labor "otra" se costea solo con un costo dicho. Si no hay costo, quedan con "costo incompleto". Es costo de la labor y del lote. "Otra" lleva una descripción. La carpida manual y el carpidor (implemento) son labores distintas. Las carpidas cargadas antes del 17/12/2026 con temporales o personal propio conservan su costo (RN-10).

**Antes:** La carpida manual y la labor "otra" se costean de una de tres formas: con temporales (costo = personas × días × pago por día por persona, en pesos por defecto), con un costo dicho o como hechas por personal propio (servicio en cero, porque ya está en el sueldo). Si no hay nada de eso, quedan con "costo incompleto". […]

#### RF-27 (Labores, Piloto 1)

**Nuevo:** Registrar una carpida manual con las ha. El costo sale del precio de referencia por ha de la carpida o de un costo dicho por el usuario (RN-17).

**Antes:** Registrar una carpida manual con temporales (personas y días; el pago por día por persona, en pesos por defecto, sale de los valores de referencia), con un costo dicho o como hecha por personal propio (RN-17).

#### RN-11 (Labores): cambia solo el final de la primera oración

**Nuevo:** "[…] en dólares o en pesos; la carpida manual y la labor "otra" siguen RN-17 (la carpida admite un costo dicho sin ser contratada)."

#### RF-10 (Labores)

**Nuevo:** Costear la labor con el precio de referencia del servicio; con "contraté servicio" marcado, permitir cargar el costo real (la carpida manual y "otra" aceptan un costo dicho sin esa marca, RN-17); en pulverización, mosquito por defecto, o dron o avión si el usuario lo indica.

#### Valores de referencia (tabla de qué se carga y cuándo)

- **Se saca** la fila "Pago por día y por persona de temporales (pesos por defecto) | Al dar de alta el establecimiento | Diciendo el valor real en esa carpida".
- La carpida manual pasa a tener su precio por ha, como el servicio de cualquier otra labor: se carga al dar de alta el establecimiento o cuando se quiera, y se reemplaza en una carga diciendo el costo real.

#### Modelo de datos

**tipo_labor:** agregar a la descripción: "Cada tipo dice cómo se costea: por ha (con su precio de referencia) o con costo dicho (solo "otra")."

**labor:** sacar "personal propio (sí o no)" de los campos. Nota: "La columna queda para las labores cargadas antes del 17/12/2026; no se cargan nuevas".

**carpida:** reemplazar la descripción por: "Tabla histórica: tiene el detalle de las carpidas cargadas con temporales antes del 17/12/2026 (personas, días, pago por día por persona, moneda y tipo de cambio, costo). Solo se lee; ya no se cargan filas nuevas."

**valor_referencia:** el concepto queda en "servicio de labor, pulverización por equipo, flete, embolsado, precio de grano". Se sacan "pago por día de temporales" y la frase "moneda y, si se cargó en pesos (solo el pago por día de temporales), los pesos y el tipo de cambio actual al cargarlo". Los valores van en US$. Se agrega "archivado (cuándo): un valor archivado ya no rige y queda en el historial".

#### Glosario

**Carpida manual (nuevo):** labor de desmalezado a mano, costeada por ha. No es lo mismo que el carpidor, que es un implemento.

**Antes:** Carpida manual: labor de desmalezado a mano, hecha por temporales pagados por día o por personal propio. […]

#### Registro de decisiones

- **26 Nov 2026** ("La carpida manual y la labor "otra" se costean con temporales, con un costo dicho o como personal propio…"): marcarla **reemplazada el 17/12/2026**. Lo que dice sobre el costo real de las demás labores (solo si fueron contratadas) sigue vigente.
- **4 Dic 2026** ("Los temporales se pagan por día y por persona…"): marcar como **reemplazada el 17/12/2026** la parte de los temporales. Lo que dice del tipo de cambio en las cargas en pesos (el actual, sin mirar su fecha) sigue vigente.
- **Fila nueva:**

| 17 Dic 2026 | La carpida manual se costea con su precio de referencia por ha o con un costo dicho (sin necesidad de marcarla como contratada); "otra", solo con un costo dicho; sin costo, quedan incompletas. Se sacan los temporales y el personal propio; lo ya cargado conserva su costo y el pago por día de referencia queda archivado (RN-17, RF-27, RN-11, RF-10, RN-10) | Es la misma forma de costear que las demás labores, pide menos datos y el piloto no necesita más precisión |

#### Sin cambios

- "Los empleados (mensuales o temporales) son datos que se cargan, no usuarios del sistema." Habla de empleados, no del costeo de la carpida, así que se deja como está.
- RN-22 sigue sumando "carpidas" al margen: ahora es el costo de la labor de carpida, por ha o dicho.

---

## 17/12 · Las bolsas van enteras, redondeadas para arriba

**Decisión:** no hay fracciones de bolsa. Todo producto que se cuenta en bolsas mueve bolsas enteras, y cualquier fracción se redondea para arriba.

- **En una labor:** la dosis queda como se dijo, por ejemplo 60 kg/ha. Lo que sale del stock es el total de esa carga pasado a bolsas y redondeado para arriba. Por ejemplo, 60 kg/ha en 77 ha con bolsas de 40 kg dan 115,5 bolsas, que se descuentan como 116. El costo sale de las 116 (RN-10).
- **En una compra:** una cantidad con fracción también se redondea para arriba (10,5 → 11). Si el precio se dijo en total, se reparte entre las 11, así el total no cambia.
- **Lo ya cargado** no cambia solo: se corrige anulando la carga y volviéndola a cargar.

**Motivo:** en el campo no existen media bolsa ni una bolsa abierta en el stock, y lo que se usa de una bolsa empezada se pierde.

**Hecho en `database/bolsas-enteras`:** migración `20261218120000_bolsas_enteras.sql`, el bot de compras, la API simulada del panel y sus tests.

### RN-13 (Productos), se agrega al final

**Nuevo:** Las bolsas van enteras: el total de cada carga se redondea para arriba. En una labor la dosis queda como se dijo y se descuentan las bolsas enteras, de las que sale el costo. En una compra, una cantidad con fracción se redondea para arriba y un precio dicho en total se reparte entre las bolsas enteras.

---

## 18/12 · Historial con filtros (precisa RF-38)

**Decisiones:**

- **Cómo se filtra:** un botón "Filtrar" abre un diálogo con todo junto. Lo elegido queda arriba en pastillas que se sacan de a una, más "Limpiar". Los filtros van en la dirección de la página, así que siguen ahí al entrar a una carga y volver.
- **Anuladas:** salen con un filtro (sin anuladas, incluirlas o solo anuladas), con quién anuló, cuándo, desde dónde y por qué. Las ve solo el dueño.
- **Labores deja de ser un listado aparte** (F6): `/labores` lleva al Historial filtrado. **Lluvias queda**, porque ahí se carga y está el calendario. Gasoil, Desmontes y Compras no cambian.
- **Por lote** salen sus labores y desmontes, más las lluvias, aclaradas como "De todo el establecimiento" (igual que en el historial de un lote). El gasoil y las compras no son de un lote: si se combinan, la pantalla lo explica y ofrece sacar el lote.

**Correcciones:** una carga no se edita (RN-35): se anula y se vuelve a cargar. Una corrección se ve como la anulada, con su motivo, y la nueva. No se guarda un vínculo entre las dos.

### Texto nuevo para el Google Doc

#### RF-38 (Historial), se agrega al final

**Nuevo:** Se filtra por persona, tipo, fecha y lote, combinados. Las cargas anuladas se ven con un filtro, con quién las anuló, cuándo y por qué. Al filtrar por lote salen también las lluvias, que son de todo el establecimiento. Quién cargó y las anuladas los ve solo el dueño.

---

## 18/12 · Crear cuenta con código de invitación

Pedido y decidido el 18/12/2026 para el piloto 1. El texto de los términos, aprobado el 19/12/2026, está al final.

**Decisión:**

1. **Solo con código de invitación** (se aparta de RF-23). Lo genera el equipo con un comando, sirve una vez y vence (7 días, salvo que se pida otro plazo). En la base queda su hash, no el código. No hay pantalla para generarlos.
2. **Sin confirmar el email por correo, por ahora** (se aparta de RF-23 y RNF-19). La cuenta queda lista al crearla.
3. **Pantalla aparte**, enlazada desde Entrar, en una sola hoja: código, nombre del establecimiento, nombre, WhatsApp, email y contraseña.
4. **Términos sin casilla:** un texto corto al lado del botón, con "Leer" para desplegarlo. Se guarda quién los aceptó, cuándo y qué versión.
5. **El teléfono se verifica mandándole al bot un código que muestra Inicio.** Vence a los 30 minutos y admite 5 intentos. Hasta entonces el bot no toma cargas de esa cuenta, pero el panel se usa igual. Los usuarios que ya existían y los encargados invitados por un dueño no tienen que hacer nada.
6. **Una clave secreta de Supabase en el backend, solo para el alta** (precisa RNF-16). Crea la cuenta de acceso, que es lo único que no se puede hacer con el rol `micampo_app`. Va en su propia variable de Render, se usa en un solo archivo y nunca llega al panel ni a los registros. Con esto el registro público de Supabase queda cerrado.

**Motivo:** son un par de personas más y el equipo las conoce. El código evita que entre cualquiera y hace innecesario, por ahora, configurar un servicio de correo. El teléfono sí se verifica, porque es lo que identifica a la persona en el bot.

**Cómo se evita que algo quede a medias:** el código se gasta y el usuario se crea en la misma transacción de la base, que se confirma recién cuando existe la cuenta de acceso. Si algo falla, no queda nada y el código sigue sirviendo.

### Texto nuevo para el Google Doc

#### RF-23 (Usuarios), se agrega al final

**Nuevo (18/12/2026):** En el piloto la cuenta se crea con un código de invitación de un solo uso, con vencimiento, que genera el equipo. El email no se confirma por correo por ahora. Los términos y el consentimiento de audios van en un texto corto junto al botón de crear la cuenta, sin casilla, y se guarda quién los aceptó, cuándo y qué versión. El teléfono se verifica mandándole al bot el código de 6 números que muestra Inicio (vence a los 30 minutos, 5 intentos); hasta entonces el bot no toma cargas de esa cuenta. Un teléfono o un email que ya están en el sistema no se pueden usar para crear otra cuenta, y el aviso no dice de quién son.

#### RNF-04 (Privacidad), se agrega al final

**Nuevo (18/12/2026):** En el piloto los audios no se borran solos y los términos lo dicen así. El plazo propuesto de 30 días queda sin confirmar: no se promete hasta que el sistema lo cumpla. La consulta con el abogado sigue pendiente.

#### RNF-16 (Seguridad), se agrega al final

**Nuevo (18/12/2026):** Única excepción a "la clave de servicio es solo para tareas internas": el backend usa una clave secreta de Supabase propia para crear la cuenta de acceso en el alta (y borrarla si el alta falla). No la usa para leer ni escribir datos: eso sigue pasando por `micampo_app` y RLS.

#### RNF-19 (Seguridad), se agrega al final

**Nuevo (18/12/2026):** El registro público de Supabase Auth queda cerrado: las cuentas las crea el backend después de validar el código. La confirmación del email y el correo propio quedan para después del piloto. El alta tiene su propio límite de intentos (20 cada 10 minutos en total).

#### Modelo de datos

**usuario:** agregar a los campos: "teléfono por verificar (sí o no), versión de los términos aceptada y fecha de aceptación".

**invitacion (tabla nueva, global):** hash del código, para quién es, vencimiento, cuándo se usó y qué usuario lo usó.

#### Registro de decisiones, filas nuevas

| 18 Dic 2026 | En el piloto la cuenta se crea con un código de invitación de un solo uso que genera el equipo, sin confirmar el email por correo (RF-23, RNF-19) | Son pocas personas y conocidas; evita configurar un servicio de correo y que se registre cualquiera |
|---|---|---|
| 18 Dic 2026 | Los términos se aceptan al crear la cuenta, con un texto corto junto al botón y sin casilla; se guarda quién, cuándo y qué versión (RF-23, RNF-04) | Menos pasos, y queda registro de qué texto aceptó cada persona |
| 18 Dic 2026 | El backend usa una clave secreta de Supabase propia, solo para crear la cuenta de acceso en el alta (RNF-16) | Permite cerrar el registro público de Supabase; los datos siguen pasando por RLS |

### Texto de los términos (versión 2026-12-19, aprobado el 19/12/2026)

Al lado del botón: *Al crear la cuenta aceptás los términos y que guardemos tus audios.* **Leer**

> **Mi Campo está en prueba.** Registra las labores, lluvias, compras, stock y costos de tu campo con lo que mandás por WhatsApp o cargás en el panel. Puede fallar o cambiar: revisá los números antes de decidir con ellos.
>
> **Qué guardamos.** Tu nombre, email y teléfono, los datos de tu establecimiento, y los mensajes y audios que le mandás al bot, con su transcripción.
>
> **Para qué.** Para cargar tus datos, responderte y corregir errores. No los vendemos ni los usamos para publicidad.
>
> **Quién los ve.** Vos, las personas de tu establecimiento y el equipo de Mi Campo cuando hace falta revisar o corregir algo. Para funcionar usamos servicios de otras empresas.
>
> **Cuánto tiempo.** Mientras dure la prueba. No se borran solos.
>
> **Cómo pedir que se borren.** Escribile a quien te dio el código de invitación. Borramos tu cuenta, tus mensajes y tus audios. En las copias de respaldo pueden quedar hasta 30 días más.

El sistema no borra audios: no hay ninguna tarea que lo haga y el bot no tiene permiso. Por eso el texto no promete un plazo. El borrado a pedido lo hace el equipo a mano, con acceso de administrador; **falta armar y probar ese procedimiento** antes de que alguien lo pida.

Para cambiar el texto: `frontend/src/terminos.ts`, y la versión ahí y en `backend/micampo/operaciones/cuenta.py` (un test controla que coincidan).

## 21/12 · Labores nuevas, resiembra y avisos de stock

### Qué cambia

- **Un solo disco:** el "disco" es el desencontrado. En el panel y en el bot se llama "Disco desencontrado".
- **Labores nuevas:** rolo desterronador y pulverización selectiva. La selectiva se hace con mosquito y tiene su propio precio por ha, un poco más alto.
- **Resiembra:** es la misma carga que una siembra, con una marca. Se nombra "Resiembra" en el bot y en el panel, va al mismo ciclo y cuesta lo mismo por ha que la siembra. Suele ser de una parte del lote, así que las hectáreas se preguntan en vez de asumir todo el lote.
- **Stock negativo:** se sigue permitiendo y queda marcado para revisar, pero el aviso va solo en el panel, no en los mensajes de WhatsApp.
- **Elegir un producto sin escribir:** el panel suma una lista desplegable por categoría, cerrada hasta que la persona la abre.

### Texto nuevo para el Google Doc

#### RN-11 (Labores), se agrega al final

> La pulverización selectiva se hace con mosquito y tiene su propio precio de referencia por ha.

#### RF-08 (Labores), se agrega al final

> La resiembra se carga como una siembra marcada: mismo ciclo y mismo precio por ha. Si no se dicen las hectáreas, se preguntan.

#### RN-32 (Stock): el aviso

> El stock puede quedar negativo: se permite, se avisa en el panel y se marca para revisar. El bot no lo avisa al cargar.

#### Modelo de datos

> `labor.resiembra` (sí o no, solo en la siembra). `tipo_labor` suma `pulverizacion_selectiva` y `rolo_desterronador`; `disco` pasa a llamarse "Disco desencontrado".

#### Registro de decisiones, filas nuevas

| 21 Dic 2026 | La resiembra es una siembra marcada, no una labor aparte (RF-08) | Mismas reglas y precio; se distingue de una siembra repetida por error |
|---|---|---|
| 21 Dic 2026 | El stock negativo se avisa solo en el panel (RN-32) | Los mensajes del bot quedaban largos y confusos |

---

## 21/12 · Excepción única: costos de 9 labores de La Victoria

**No cambia ninguna regla.** RN-10 (los costos cargados quedan fijos) y RNF-16 (sin SQL directo) siguen vigentes.

- Los valores de referencia de La Victoria estaban mal y se corrigieron el 20/12 a las 16:42. Con confirmación expresa, el 21/12 se recalculó por SQL, en producción, el servicio de las 9 labores vigentes que habían quedado con los valores viejos.
- **Siembra** (20 → 25 US$/ha): Este, Lote 3, Lote 4 y Lote 5. **Pulverización con mosquito** (4 → 3 US$/ha): Este, Lote 2, Lote 3, Lote 4 y Lote 5.
- El servicio de esas labores pasó de US$ 11.948 a US$ 13.761 (+1.813). No cambiaron los insumos, el stock, las labores anuladas ni las demás.
- En la auditoría está el valor anterior y el nuevo de cada una, con origen "sistema" y sin usuario, porque en producción no hay ningún usuario marcado como administrador.

#### Registro de decisiones, fila nueva

| 21 Dic 2026 | Se recalculó por única vez el servicio de 9 labores de La Victoria, cargadas con valores de referencia equivocados (excepción a RN-10 y RNF-16) | Anular y volver a cargar movía stock y ciclos, con más riesgo de error |
|---|---|---|

---

## 21/12 · Varios lotes en un mensaje, "misma dosis" y notas de la siembra

### Qué cambia

- **Varios lotes en un mensaje:** "el lote 4 y 5 de Sánchez" o "todo el campo de Kusmac" arman una carga por lote, con una sola confirmación. Un total dicho para todos se reparte por hectárea solo si la persona dice que sí.
- **"Misma dosis que el lote 5":** el sistema copia los productos y las dosis de la última labor de ese tipo en ese lote y muestra de dónde salieron. El modelo de lenguaje no copia números.
- **Pulverización o fertilización sin productos:** se avisa siempre en la confirmación.
- **Notas de la siembra:** texto opcional, en el bot y en el panel. Por el bot se anotan las semillas por metro; la distancia entre surcos sigue siendo un dato aparte y se muestra en el mismo renglón.

### Texto nuevo para el Google Doc

#### RF-08 (Labores), se agrega al final

> Una misma labor se puede cargar en varios lotes, o en todo un campo, con un solo mensaje: queda una carga por lote y se confirman juntas. La siembra lleva notas opcionales (por ejemplo, semillas por metro), que no cambian costos ni stock.

#### RB-05 (Confirmación), se agrega al final

> Si se pide repetir los productos de otra labor ("misma dosis que el lote 5"), el sistema los copia y la confirmación dice de cuál. Un total dicho para varios lotes no se reparte sin preguntar.

#### Modelo de datos

> `labor.notas` (texto opcional de hasta 500 caracteres, solo en la siembra).

#### Registro de decisiones, filas nuevas

| 21 Dic 2026 | Una labor en varios lotes es una carga por lote (RF-08) | Cada lote tiene su ciclo y sus costos; se puede corregir o anular uno sin tocar los demás |
|---|---|---|
| 21 Dic 2026 | Las notas van solo en la siembra (RF-08) | Es donde se pidieron: distancia entre surcos y semillas por metro |

---

## 21/12 · El gasoil no es un costo, y el desmonte queda para más adelante

### Qué cambia

- **Gasoil:** cargar gasoil deja una nota: fecha y litros. El precio es opcional (por litro o total) y queda solo como información. No suma al gasto del establecimiento, ni en el panel ni en el bot. Si no se dice, el bot no lo pregunta ni usa el último cargado.
- **Desmonte:** sale del panel (cargar, listar y filtrar) y de las consultas del bot. La tabla y las operaciones quedan. Al 21/12 no había ninguno cargado.

### Texto nuevo para el Google Doc

RF-45: el texto nuevo está en "23/12 · Gasoil comprado y gasoil que trajeron", que lo amplía.

#### RN-15 (Costos del establecimiento)

> Sacar "combustible (RF-45)" de la lista y agregar: el combustible no es un costo aparte, porque el precio de referencia de cada labor ya lo incluye (RN-11).

También hay que sacar el combustible de los costos del establecimiento en el glosario, en "Costos e ingresos" y en el modelo de datos (`combustible`, `costo_general`).

#### RF-02 y RN-18 (Desmonte)

> Pasan de Piloto 1 a "más adelante".

RF-43: "+ Cargar" ofrece labor, lluvia, gasoil que trajeron y compra (de insumos o de gasoil).

#### Registro de decisiones, filas nuevas

| 21 Dic 2026 | El gasoil es una nota informativa con precio opcional; no suma a ningún costo (RF-45, RN-15). Reemplaza la decisión del 4/12 | El precio de cada labor ya incluye el gasoil del tractor: sumarlo lo contaba dos veces |
|---|---|---|
| 21 Dic 2026 | El desmonte sale del panel y del bot por ahora (RF-02, RN-18) | Se retoma más adelante |

---

## 21/12 · La confirmación muestra los productos solo por hectárea

**Modifica RN-13:** donde dice "la confirmación muestra las dos", va: "la confirmación muestra solo la dosis por hectárea; el total se guarda y descuenta el stock igual".

| 21 Dic 2026 | El bot ya no muestra el total de litros, kilos o bolsas usados en una labor (RN-13) | Mensajes más cortos y fáciles de leer |
|---|---|---|

## 22/12 y 23/12 · Puntos de lluvia (RF-35)

**Antes:** la lluvia era una sola para todo el establecimiento y lo cargado el mismo día se sumaba.

**Nuevo:** cada establecimiento tiene sus puntos de lluvia (casa, Rivas, estancia) y la lluvia se carga **general** o **por puntos**. Los mm de un día son el promedio de los puntos, y los del mes, la suma de esos promedios.

- Al cargar por puntos, el que queda sin cargar cuenta como 0.
- Dos lluvias del mismo punto en el día se suman antes de promediar.
- La lluvia general cuenta en todos los puntos. Si un día hay general y por puntos, se suman. Las cargadas antes de los puntos son generales, con los mismos totales.
- En cada día cuentan los puntos en uso al cargarlo: agregar o archivar uno después no cambia los días ya cargados.
- Los puntos los crean el dueño y el encargado, en el panel o por el bot con el mismo Sí de la carga. Los renombra y archiva solo el dueño. No se borran.

RF-35:

> Registrar lluvias (fecha y mm), en general o por punto de lluvia; los mm de un día son el promedio de los puntos (el que queda sin cargar cuenta como 0) y la general cuenta en todos. Solo como registro; se consultan en el panel y por el bot.

Modelo de datos:

> `punto_lluvia`: nombre, archivado, archivado_en. `lluvia` suma `punto_id` (nulo: general).

---

## 23/12 · El backend va en Northflank, no en Fly.io

**Modifica "Hosting del backend y portabilidad" (Parte 2, sección 1), RNF-08 y RNF-21, y la tabla de costos:** donde dice Fly.io, va Northflank, región São Paulo: unos US$ 5,40 por mes con 0,2 vCPU y 512 MB, siempre encendido. Render queda unos días como respaldo.

| 23 Dic 2026 | El backend de producción va en Northflank (São Paulo) y no en Fly.io. Reemplaza la decisión del 1/12 | Fly.io dejó de aceptar servidores nuevos en São Paulo y no le quedan regiones en Sudamérica. El contenedor es portable: no cambió el código |
|---|---|---|

---

## 23/12 · Gasoil comprado y gasoil que trajeron

**Amplía lo del 21/12:** el gasoil sigue sin sumar a los costos ni ser stock.

**Nuevo:** cada carga dice si el gasoil se compró, si lo trajeron o si fueron las dos cosas a la vez. Con eso se sabe cuánto hay **a favor**: lo comprado que falta que traigan.

- Si trajeron más de lo que figura comprado, se guarda igual y se avisa (como en RN-32).
- El precio va solo en la compra y sigue siendo opcional. Se puede anotar el proveedor; el saldo es uno solo, no por proveedor.
- **Bot:** "compré" es compra; "trajeron", "retiré", "llegó" o "descargaron" es entrega. Si no queda claro, pregunta.
- **Panel:** la compra se carga en "Compra", eligiendo Insumos o Gasoil. Lo que trajeron se carga desde "+ Cargar". En Más, "Gasoil" muestra un camión lleno hasta lo que queda a favor y el historial, que se va descontando.
- **Lo ya cargado** cuenta como comprado y traído, así que no cambia el saldo. Excepción pedida por el dueño: en La Victoria, la carga de 60.000 litros es una compra y la de 15.000 es lo que trajeron (45.000 a favor).

### Texto nuevo para el Google Doc

#### RF-45 (Combustible), reemplaza al actual

> Cargar el gasoil comprado y el que traen o se retira, cada uno con fecha y litros, y ver cuánto queda a favor (comprado y todavía sin traer) con su historial. Es una nota: no es costo ni dice cuánto hay en el tanque, que sigue afuera del alcance. La compra puede llevar proveedor y precio, por litro o total, en pesos por defecto o en dólares (RN-01, RN-16). Si traen más de lo comprado, se avisa y se guarda (RN-32). Lo cargan el dueño y el encargado; el encargado sin costos habilitados ve los litros sin importes (RB-18).

#### Modelo de datos

> `combustible`: tipo (compra, entrega o compra_entregada), fecha, litros, proveedor, precio por litro o total, moneda y tipo de cambio, total en US$. Solo gasoil. El saldo a favor se calcula sumando las cargas, no es una columna. No es costo ni stock del tanque (RF-45).

#### Registro de decisiones, fila nueva

| 23 Dic 2026 | El gasoil se carga como comprado o como traído, y se ve cuánto queda a favor (RF-45). El panel lo muestra con un camión; la compra se carga junto con la de insumos | Se compra una cantidad grande y la van trayendo de a poco: hacía falta saber cuánto falta que traigan |
|---|---|---|

---

## 23/12 · Silobolsas (RN-33, RF-31, RF-38, RF-43)

**Antes:** el stock de granos tenía un solo bolsón por grano, sin importar lote ni variedad, y todo lo de granos era del piloto 2.

**Nuevo:** cada silobolsa se carga y se sigue por separado, en el panel y por el bot. Ya se puede cargar, ver, consultar y anular. Sacar kilos, entregas, precios y plata en granos van después.

- Datos: nombre, fecha, grano, toneladas y dónde está (un lote o la casa). Opcionales: variedad, humedad y el lote del que salió el grano.
- El nombre no se repite entre las vigentes. Si no se dice, el sistema propone "Silobolsa N" con el primer número libre.
- Lote de origen: si la bolsa está en un lote, se propone ese. Si el grano es de varios lotes, queda sin anotar.
- Más de 500 toneladas en una sola bolsa se rechaza: el bot pregunta si eran kilos.
- La cargan el dueño y el encargado. El encargado anula solo las suyas.
- No tiene costo ni precio todavía, así que no cambia ningún gasto ni margen.

RN-33, primera oración:

> El stock de granos está en silobolsas (cada una con su grano, sus kilos y su lugar: un lote o la casa) o en un acopio, sin vender o vendido.

RF-31 suma:

> Ver las silobolsas con el total por grano (desde el 23/12/2026).

RF-38: el historial suma las silobolsas. RF-43: "+ Cargar" suma silobolsa, y Más suma Silobolsas.

Modelo de datos:

> `silobolsa`: nombre, fecha, cultivo, variedad, humedad, lote (nulo: la casa), lote de origen (opcional). Los kilos no están en la tabla: van en `movimiento_grano`, que suma `silobolsa_id` y el tipo "silobolsa" (entra al bolsón).

#### Registro de decisiones, filas nuevas

| 23 Dic 2026 | Cada silobolsa se sigue por separado, en lugar de un solo bolsón por grano (RN-33) | Es como se manejan en el campo: hay que saber qué hay en cada una y dónde está |
|---|---|---|
| 23 Dic 2026 | La silobolsa guarda el lote de origen, opcional (RN-33) | Hace falta para calcular después el costo por kilo de lo guardado |

---

## 23/12 · Orden para el plaguero y aviso de compra (RF-08, RF-37, RF-43, RB-07, RN-32)

**Nuevo:** se puede armar la orden de una pulverización, en el panel o por el bot, para mandársela al plaguero. Dice qué va en cada tachada.

- Datos: lote, ha (por defecto las limpias), mosquito o dron contratado, tanque, caldo y productos con su dosis por ha.
- La orden no mueve stock ni costos. Por eso el bot la guarda sin pedir el "Sí": es la única carga que no lo pide.
- Lleva un número correlativo por establecimiento. No se edita: se anula y se hace otra (RN-09).
- Se manda como texto de WhatsApp o en PDF.
- Cuando el plaguero termina, el dueño o el encargado le dice "hecho" al bot. El bot muestra la labor, con lo que haya cambiado, y la carga con el "Sí".
- En el panel, "Marcar como hecha" carga la labor con un solo toque, con los datos de la orden y fecha de hoy. Por ahora no hay un paso para cambiar lo que se aplicó.
- Si la labor se anula, la orden vuelve a quedar pendiente.
- El tanque y el caldo de cada equipo los carga el dueño en Valores de referencia.
- La arman y la ven el dueño y el encargado, sin importes (RB-18). El encargado anula solo las suyas.

**Precisa la decisión del 21/12 sobre el stock negativo:** el bot avisa solo la vez que un producto pasa a negativo con una labor, y ofrece cargar la compra. Si ya estaba negativo, no dice nada.

### Texto nuevo para el Google Doc

#### RF nuevo (Labores): falta ponerle número

> Armar la orden de una pulverización para el plaguero: lote, hectáreas, equipo, tanque, caldo y productos con su dosis. El sistema calcula cuántas tachadas son y qué va en cada una, y la da como texto para WhatsApp o en PDF. No mueve stock ni costos. Al marcarla como hecha se carga la labor.

#### RB-07 (Confirmación), se agrega al final

> Excepción: la orden para el plaguero se guarda sin confirmación, porque no mueve stock ni costos (23/12/2026).

#### RN-32 (Stock), se agrega al final

> Por WhatsApp se avisa solo cuando un producto pasa a negativo con esa carga, y se ofrece cargar la compra (23/12/2026).

#### RF-37 y RF-43

RF-37 suma el tanque y el caldo de cada equipo a los valores de referencia. RF-43: "+ Cargar" suma "Orden para el plaguero", y Más suma Órdenes.

#### Modelo de datos

> `orden_trabajo`: número, lote, fecha, ha, equipo, tanque y caldo. `orden_insumo`: producto y dosis por ha. `equipo_pulverizador`: tanque y caldo por equipo; un cambio es una fila nueva. `labor` suma `orden_id`: la orden está hecha si tiene una labor vigente. Las tachadas se calculan, no se guardan.

#### Registro de decisiones, filas nuevas

| 23 Dic 2026 | La orden para el plaguero se guarda sin pedir el "Sí"; lo que lo pide es "hecho", que carga la labor (RB-07) | La orden no cambia stock ni costos, y si está mal se hace otra |
|---|---|---|
| 23 Dic 2026 | El bot avisa el stock negativo solo cuando un producto pasa a negativo, y ofrece cargar la compra (RN-32) | Avisar en cada carga cansaba; avisar una vez sirve para acordarse de cargar la compra |
| 23 Dic 2026 | El tanque y el caldo los carga el dueño, por equipo, y se pueden cambiar en cada orden (RF-37) | Un tanque equivocado da mal la mezcla: no se calcula con un valor supuesto |

---

## 23/12 · El bot muestra "escribiendo…" y responde antes (RNF-07, RB-03, RNF-12)

**Antes:** a cada audio contestaba "Procesando el audio..." y después mandaba la respuesta.

**Nuevo:** en lugar de ese mensaje, WhatsApp muestra "escribiendo…" hasta que llega la respuesta, también con los textos que pasan por el modelo. El mensaje de la persona queda marcado como leído.

Para responder antes, el bot hace varias cosas a la vez:

- Lee los datos de la carga mientras clasifica el mensaje, si las palabras dan una pista. Se usa solo si coincide con lo que dice la clasificación, así que el resultado no cambia. Cuando no coincide, esa llamada se paga igual: cerca de 1 de cada 5 mensajes, y va en el costo por mensaje (RNF-12).
- Lee juntas las cargas de un mismo mensaje.
- Guarda el audio (RB-03) mientras responde.

#### Registro de decisiones, fila nueva

| 23 Dic 2026 | El bot muestra "escribiendo…" en lugar de mandar "Procesando el audio...", y hace a la vez lo que antes hacía de a un paso (RNF-07) | La espera se notaba. Se aceptan algunas llamadas de más al modelo a cambio de unos 2 segundos menos |
|---|---|---|

---

## 24/12 · Panel renovado (RF-35, RF-43, RF-44)

**Antes:** la barra tenía Inicio, Lotes, Historial y Más, con "+ Cargar" flotando. Inicio mostraba las hectáreas por cultivo, avisos, lluvia por mes, últimas actividades y los campos con sus lotes.

**Nuevo:** todo el panel sigue la maqueta que eligió el equipo, y cambia cómo se llega a cada cosa:

- **Celular:** barra de abajo con Inicio, Lotes, Cargar, Historial y Más.
- **Compu:** las secciones van arriba, en una fila: Inicio, Lotes, Historial, Lluvias, Cobertura, Análisis, Más y Cargar.
- **Inicio** es un tablero: órdenes pendientes, lo que hay para revisar, estado productivo, lluvias, gastos, gasoil a favor, silobolsas y últimos trabajos. La lista de campos con sus lotes queda en Lotes.
- **Una orden del plaguero se marca como hecha desde Inicio, con un toque.** Carga la labor con los datos de la orden y fecha de hoy. No pregunta antes; se puede deshacer ahí mismo, que anula la labor y deja el motivo.
- **Lotes** se filtra por cultivo. Un lote sin ciclo se cuenta como "En preparación": no hay un filtro "Sin ciclo".
- **Dos consultas nuevas**, que no cargan nada: ¿para cuántas ha alcanza lo que hay en stock? y comparar los lotes de un mismo cultivo y campaña.
- **Lluvias** suma lo que llovió desde la siembra de un lote y la comparación entre zonas.

No cambian la API ni la base de datos.

### Texto nuevo para el Google Doc

#### RF-43 (Panel web), reemplaza al actual

> En el celular, barra inferior con Inicio, Lotes, Cargar, Historial y Más. En la compu, las secciones van en una barra superior que suma Lluvias, Cobertura y Análisis. "Cargar" ofrece labor, orden para el plaguero, lluvia, gasoil que trajeron, compra y silobolsa. Más agrupa trabajo y existencias, análisis, configuración y la cuenta; las pantallas de carga no marcan ninguna sección. Inicio muestra las órdenes pendientes, lo que hay para revisar, las hectáreas por cultivo, la lluvia, el gasto de la campaña (solo quien ve costos), el gasoil a favor, las silobolsas y los últimos trabajos. Desde Inicio, una orden pendiente se marca como hecha con un toque y se puede deshacer.

#### RF-44 (Panel web), se agrega al final

> Desde el lote se llega a comparar los lotes del mismo cultivo y a calcular si alcanzan los insumos para sus hectáreas.

#### RF-35 (Lluvias), se agrega al final

> El panel muestra además los mm desde la siembra de un lote y la diferencia entre zonas, avisando qué días no tienen medición.

#### RF nuevo (Panel web): ¿para cuántas ha alcanza?

> Con el stock disponible (descontado lo que se llevan las órdenes pendientes) y la dosis por ha, dice para cuántas hectáreas alcanza, qué se termina primero y cuánto falta. Las hectáreas se redondean para abajo y lo que falta para arriba; las bolsas van enteras. Es una consulta: no carga nada ni descuenta stock.

#### RF nuevo (Panel web): comparar lotes

> Compara los lotes con el mismo cultivo y campaña: gasto por ha y de dónde sale la diferencia (solo quien ve costos, RB-18), labores hechas y lluvia desde la siembra. Avisa si alguno tiene costos incompletos.

#### Registro de decisiones, filas nuevas

| 24 Dic 2026 | El panel se rediseña con la maqueta del equipo: "Cargar" va en la barra y, en la compu, las secciones van arriba (RF-43). Reemplaza la barra del 15/12 | Con más secciones (silobolsas, gasoil, órdenes) hacía falta ver más desde Inicio y llegar con menos toques |
|---|---|---|
| 24 Dic 2026 | Una orden se marca como hecha desde Inicio sin confirmación, y se puede deshacer ahí mismo (RF-43, RF-13) | Es lo que más se hace con una orden. Deshacer cuesta lo mismo que confirmar y solo se usa cuando hubo un error |
| 24 Dic 2026 | En el panel, un lote sin ciclo figura como "En preparación" | Para el productor es lo mismo: un lote que todavía no tiene cultivo |
| 24 Dic 2026 | El margen y el rinde de equilibrio no van en este rediseño: quedan para la calculadora de margen | Se hace en otra rama; así hay una sola cuenta de margen |
