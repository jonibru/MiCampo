# Decisiones del 17/12/2026: para pasar al documento de diseño

El equipo tomó estas decisiones el 17/12/2026. Este archivo deja constancia de ellas hasta que se registren en el Google Doc "MiC - Documento de Diseño", que es el que manda. Ahí van al registro de decisiones y cambian los requisitos que se nombran. Abajo está el texto nuevo de cada punto, listo para pegar, y después del "Antes" se cita el texto actual del Doc.

## La carpida manual se costea por ha; se sacan los temporales y el personal propio

**Decisión:**

- **Carpida manual:** se costea con su precio de referencia por ha (concepto "servicio de labor", el que regía en la fecha de la labor, RN-29) o con el costo que dice el usuario (`costo_real`, por ha o total, en US$ o en pesos). Si no hay ninguno, queda con costo incompleto, y el precio por ha que se cargue después la completa (RN-10).
- **Labor "otra":** se costea solo con un costo dicho. No tiene precio de referencia porque cada una es distinta. Sin costo dicho, queda incompleta hasta que alguien lo cargue.
- **La carpida no necesita "contraté servicio"** para aceptar un costo dicho: RF-10 no se aplica a ella.
- **Se sacan los temporales** (personas × días × pago por día) **y el personal propio** (costo cero). Si alguien dice "3 temporales 2 días", el bot no hace ninguna cuenta. Usa el precio por ha de referencia y lo aclara en la confirmación. Si no hay precio por ha, pregunta cuánto costó. Con un "no sé", la labor queda con costo incompleto.
- **Lo ya cargado no cambia** (RN-10): una carpida vieja con temporales conserva su costo y su detalle, que se pueden leer pero no cargar de nuevo. El pago por día de referencia que estaba cargado queda archivado, no se borra.

**Motivo:** el piloto no pide más precisión. Un precio por ha se entiende sin explicar, es igual que en el resto de las labores y pide menos datos en cada carga.

**Reemplaza:** la decisión del 26/11 sobre la carpida manual y "otra" y la del 4/12 sobre el pago por día de los temporales.

## Texto nuevo para el Google Doc

### RN-17 (Labores)

**Nuevo:** La carpida manual se costea con su precio de referencia por ha (servicio de labor, el que regía en la fecha de la labor, RN-29) o con un costo dicho por el usuario, por ha o total, en dólares o en pesos, sin necesidad de marcarla como contratada. La labor "otra" se costea solo con un costo dicho. Si no hay costo, quedan con "costo incompleto". Es costo de la labor y del lote. "Otra" lleva una descripción. La carpida manual y el carpidor (implemento) son labores distintas. Las carpidas cargadas antes del 17/12/2026 con temporales o personal propio conservan su costo (RN-10).

**Antes:** La carpida manual y la labor "otra" se costean de una de tres formas: con temporales (costo = personas × días × pago por día por persona, en pesos por defecto), con un costo dicho o como hechas por personal propio (servicio en cero, porque ya está en el sueldo). Si no hay nada de eso, quedan con "costo incompleto". […]

### RF-27 (Labores, Piloto 1)

**Nuevo:** Registrar una carpida manual con las ha. El costo sale del precio de referencia por ha de la carpida o de un costo dicho por el usuario (RN-17).

**Antes:** Registrar una carpida manual con temporales (personas y días; el pago por día por persona, en pesos por defecto, sale de los valores de referencia), con un costo dicho o como hecha por personal propio (RN-17).

### RN-11 (Labores): cambia solo el final de la primera oración

**Nuevo:** "[…] en dólares o en pesos; la carpida manual y la labor "otra" siguen RN-17 (la carpida admite un costo dicho sin ser contratada)."

### RF-10 (Labores)

**Nuevo:** Costear la labor con el precio de referencia del servicio; con "contraté servicio" marcado, permitir cargar el costo real (la carpida manual y "otra" aceptan un costo dicho sin esa marca, RN-17); en pulverización, mosquito por defecto, o dron o avión si el usuario lo indica.

### Valores de referencia (tabla de qué se carga y cuándo)

- **Se saca** la fila "Pago por día y por persona de temporales (pesos por defecto) | Al dar de alta el establecimiento | Diciendo el valor real en esa carpida".
- La carpida manual pasa a tener su precio por ha, como el servicio de cualquier otra labor: se carga al dar de alta el establecimiento o cuando se quiera, y se reemplaza en una carga diciendo el costo real.

### Modelo de datos

**tipo_labor:** agregar a la descripción: "Cada tipo dice cómo se costea: por ha (con su precio de referencia) o con costo dicho (solo "otra")."

**labor:** sacar "personal propio (sí o no)" de los campos. Nota: "La columna queda para las labores cargadas antes del 17/12/2026; no se cargan nuevas".

**carpida:** reemplazar la descripción por: "Tabla histórica: tiene el detalle de las carpidas cargadas con temporales antes del 17/12/2026 (personas, días, pago por día por persona, moneda y tipo de cambio, costo). Solo se lee; ya no se cargan filas nuevas."

**valor_referencia:** el concepto queda en "servicio de labor, pulverización por equipo, flete, embolsado, precio de grano". Se sacan "pago por día de temporales" y la frase "moneda y, si se cargó en pesos (solo el pago por día de temporales), los pesos y el tipo de cambio actual al cargarlo". Los valores van en US$. Se agrega "archivado (cuándo): un valor archivado ya no rige y queda en el historial".

### Glosario

**Carpida manual (nuevo):** labor de desmalezado a mano, costeada por ha. No es lo mismo que el carpidor, que es un implemento.

**Antes:** Carpida manual: labor de desmalezado a mano, hecha por temporales pagados por día o por personal propio. […]

### Registro de decisiones

- **26 Nov 2026** ("La carpida manual y la labor "otra" se costean con temporales, con un costo dicho o como personal propio…"): marcarla **reemplazada el 17/12/2026**. Lo que dice sobre el costo real de las demás labores (solo si fueron contratadas) sigue vigente.
- **4 Dic 2026** ("Los temporales se pagan por día y por persona…"): marcar como **reemplazada el 17/12/2026** la parte de los temporales. Lo que dice del tipo de cambio en las cargas en pesos (el actual, sin mirar su fecha) sigue vigente.
- **Fila nueva:**

| 17 Dic 2026 | La carpida manual se costea con su precio de referencia por ha o con un costo dicho (sin necesidad de marcarla como contratada); "otra", solo con un costo dicho; sin costo, quedan incompletas. Se sacan los temporales y el personal propio; lo ya cargado conserva su costo y el pago por día de referencia queda archivado (RN-17, RF-27, RN-11, RF-10, RN-10) | Es la misma forma de costear que las demás labores, pide menos datos y el piloto no necesita más precisión |

### Sin cambios

- "Los empleados (mensuales o temporales) son datos que se cargan, no usuarios del sistema." Habla de empleados, no del costeo de la carpida, así que se deja como está.
- RN-22 sigue sumando "carpidas" al margen: ahora es el costo de la labor de carpida, por ha o dicho.
