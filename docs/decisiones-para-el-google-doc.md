# Decisiones que faltan pasar al Google Doc

El documento que manda es el Google Doc "MiC - Documento de Diseño". Acá queda **solo lo decidido que todavía no está ahí** (revisado contra el Doc el 19/12/2026). Al pasar un punto, se borra de este archivo y se actualiza `diseno.md`.

Las migraciones que nombran `decisiones-13-12.md`, `decisiones-15-12.md` o `decisiones-17-12.md` se refieren a las secciones de acá (no se editan porque ya están aplicadas).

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
- **Gasoil:** la compra de gasoil sin precio también se valúa al precio de referencia del gasoil, que es el último precio por litro cargado, y la confirmación lo muestra para poder corregirlo.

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
