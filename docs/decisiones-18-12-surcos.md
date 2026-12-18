# Distancia entre surcos en la siembra: para pasar al documento de diseño

Pedido del 17/12/2026 para el piloto 1; el rango y cómo se ve en el panel se decidieron el 18/12/2026. Este archivo deja constancia hasta que se registre en el Google Doc "MiC - Documento de Diseño", que es el que manda. El texto de cada punto está listo para pegar.

**Decisión:**

- La siembra puede llevar la **distancia entre surcos**, en cm. Es opcional y solo de la siembra.
- Va de 15 a 100 cm, con un decimal (17,5). Fuera de eso se rechaza.
- No cambia costos ni stock.
- **Bot:** la anota si se dice ("a 52") y la muestra en la confirmación. Si no se dice, no la pregunta. Se puede corregir o sacar. Si lo dicho está fuera de rango, la vuelve a preguntar, y con "no sé" la siembra va sin el dato.
- **Panel:** en el formulario, botones con las más comunes (17,5, 38, 52 y 70) y "Otra" para escribirla. En el resumen y en el detalle se ve junto a las hectáreas ("120 ha, a 52 cm").

**Motivo:** es un dato de manejo que se conoce al sembrar y después no se puede reconstruir. Al ser opcional, no suma pasos a la carga.

## Texto nuevo para el Google Doc

### RF-08 (Labores), se agrega al final

**Nuevo:** En la siembra se puede anotar la distancia entre surcos, en cm (de 15 a 100, opcional). Es un dato descriptivo: no cambia costos ni stock.

### RB-08 (Bot), se agrega al final

**Nuevo:** Los datos opcionales, como la distancia entre surcos de una siembra, se anotan si se dicen y no se preguntan.

### Modelo de datos

**labor:** agregar a los campos: "distancia entre surcos en cm (opcional, solo en la siembra)".

### Registro de decisiones, fila nueva

| 18 Dic 2026 | La siembra puede llevar la distancia entre surcos, en cm, opcional, de 15 a 100. El bot la anota si se dice y no la pregunta. No cambia costos ni stock (RF-08, RB-08) | Es un dato de manejo que se conoce al sembrar; opcional, no suma pasos a la carga |
