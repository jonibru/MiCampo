# Decisiones que faltan pasar al Google Doc

El documento que manda es el Google Doc "MiC - Documento de Diseño". Acá queda **solo lo decidido que todavía no está ahí**. Al pasar un punto, se borra de este archivo y se actualiza `diseno.md`.

Lo decidido entre el 13/12 y el 24/12 que no está más abajo ya pasó al Doc: cada decisión en el "Registro de decisiones", con su fecha, y las reglas en su requisito.

El código, las migraciones y otros documentos que nombran este archivo, o `decisiones-13-12.md`, `decisiones-15-12.md`, `decisiones-17-12.md` o `decisiones-18-12-cuenta.md`, se refieren a esas decisiones: se buscan por fecha en `diseno.md`. El detalle completo (textos anteriores, motivos y los términos aprobados el 19/12) está en el historial de git de este archivo.

---

## 24/12 · El bot no vuelve a preguntar la variedad ni suma solo un producto repetido (RB-08, RB-26)

Sale de los audios del 21/12.

**Antes:**
- "Soja 60i62" mostraba la lista de todas las sojas, aunque la variedad ya estaba dicha.
- "La 60 y 62" (así la escribió el transcriptor) armaba dos semillas.
- Si un producto quedaba dos veces en una labor, las cantidades se sumaban sin avisar.

**Nuevo:** si lo dicho alcanza para saber cuál es, no se pregunta. "60 y 62" es la 60i62 si esa semilla existe. Un producto repetido se pregunta.

#### RB-26 (Lista de productos), se agrega al final

> Si una sola opción tiene todo lo que dijo la persona ("soja 60i62"), se usa esa sin mostrar la lista.

#### RB-08 (Preguntar lo que falta), se agrega al final

> En una siembra o una compra, "la 60 y 62" es la variedad 60i62 si esa semilla existe y no se dijo una cantidad o un precio distinto para cada una. Si un producto queda dos veces en la misma labor, se pregunta cuánto va: no se suma solo.

#### Registro de decisiones, fila nueva

| 24 Dic 2026 | Un producto que queda dos veces en una labor se pregunta, en vez de sumarse (RB-08) | Puede ser una repetición del audio o dos nombres de lo mismo, y sumarlo duplicaba el stock usado y el costo sin que nadie lo notara |
|---|---|---|

---

## 24/12 · ¿Cuánto me deja? La calculadora de margen de cada lote (RN-24, RN-29, RF-33, RF-37, RF-43, RB-17, RB-18)

**Nuevo:** el dueño puede estimar cuánto le va a dejar un lote antes de cosecharlo, con un rinde malo, uno normal y uno bueno.

- Hay una por lote y campaña. El cultivo, la campaña y las hectáreas salen del ciclo en curso.
- Se cargan los tres rindes (kg/ha), el precio de venta y el flete y comisión (US$ por tonelada), lo que falta gastar, la cosecha (US$ por ha) y si el campo es propio, alquilado en kilos o alquilado en porcentaje. Lo ya gastado sale de las labores, o se pone a mano si el lote no tiene todo cargado.
- El precio de venta y el flete y comisión son del grano: se cambian en cualquier lote y valen para todos.
- Muestra, para cada rinde, lo que deja por hectárea y en todo el lote, y el rinde para no perder.
- Es una estimación: no cambia costos, stock ni el margen real.
- Se guarda lo que se puso, no el resultado. Si después se cargan labores, avisa cuánto se sumó, para revisar lo que falta gastar.
- La ve quien ve todo; la guarda solo el dueño (RB-18). Un encargado que ve todo puede probar números sin guardar.
- El bot contesta "¿cuánto me deja el lote 3?", "¿y si rinde 2.500?" y "¿cuánto tengo que sacar para no perder?" con lo guardado.
- Al armar una orden para el plaguero, y en la orden pendiente, se dice cuántos kg/ha hay que sacar para pagar esa labor. Solo para quien ve todo.

### Texto nuevo para el Google Doc

#### RF nuevo (Costos y márgenes): falta ponerle número

> Estimar el margen de un lote antes de cosecharlo, con un rinde malo, uno normal y uno bueno. Margen por ha = (rinde − kilos de alquiler) × neto − gastos − cosecha; con alquiler en porcentaje, rinde × (1 − %) × neto − gastos − cosecha. El neto por kilo es el precio de venta menos el flete y la comisión. Informa también el rinde para no perder. No modifica costos, stock ni el margen real.

#### RF de la orden para el plaguero, se agrega al final

> A quien ve los márgenes le dice cuántos kg por ha hay que sacar para pagar la labor, con los precios del momento (24/12/2026).

#### RN-29 (Valores de referencia), se agrega

> Precio de venta y flete y comisión de cada grano, en US$ por tonelada (24/12/2026).

#### RF-43

Más suma «¿Cuánto me deja?», solo para quien ve todo. También se entra desde el detalle de un lote.

#### Modelo de datos

> `proyeccion`: una por ciclo, con los tres rindes, lo que falta gastar o el gasto a mano, lo gastado al guardar, la cosecha y el alquiler. `valor_referencia` suma el concepto `flete_comision`, por cultivo.

#### Registro de decisiones, filas nuevas

| 24 Dic 2026 | La calculadora de margen se guarda por lote y campaña; el precio y el flete, por grano (RN-29) | El precio es el mismo para todos los lotes de un grano; el rinde y el alquiler, no |
|---|---|---|
| 24 Dic 2026 | La calculadora la guarda solo el dueño (RB-18) | Es su estimación: otro que la cambie sin avisar la vuelve poco confiable |
| 24 Dic 2026 | Lo gastado a mano se elige por lote y reemplaza a lo cargado | Hay lotes sin todas las labores cargadas |
