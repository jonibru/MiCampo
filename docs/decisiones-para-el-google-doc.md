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
