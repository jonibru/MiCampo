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
