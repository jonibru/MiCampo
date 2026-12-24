# Mejoras de diciembre: diseño y orden

Propuesta del 23/12/2026, a partir del pedido de la familia y sus pantallas (`pantallas/`, copia de https://claude.ai/artifact/YYLCggamyqktNkPPn96DEh). Las pantallas muestran qué datos van y en qué orden. El estilo no sale de ellas (fondo verde oscuro, letra Archivo) sino del rediseño del panel del 23/12, "Desde arriba" (`DESIGN.md`). Sus números son de ejemplo.

**Estado:** decisiones confirmadas por Jonathan el 23/12. Primero van la carga de silobolsas (A) y la orden de trabajo con PDF (B); lo demás se retoma después. Lo que cambia una regla del Google Doc se escribe además en `docs/decisiones-para-el-google-doc.md`.

## Decisiones

| N.º | Tema | Decisión | Estado |
|---|---|---|---|
| D1 | "Hecho" y "saqué 30 toneladas" | Por WhatsApp piden el Sí antes de cargar (RB-07), aunque las pantallas 2b y 3c no lo muestren. En el panel, "Marcar como hecha" carga la labor directo, por ahora (23/12). | confirmada |
| D2 | Silobolsas | Cada una se sigue por separado. Cambia RN-33, que hablaba de un solo bolsón por grano. | confirmada |
| D3 | Cosecha y alquiler en el margen real | Se restan, igual que en la calculadora. Cambia RN-22. | confirmada |
| D4 | Valor del grano guardado | Se muestran los dos: el bruto como número principal (RN-24 no cambia) y abajo el neto estimado, porque flete y comisión varían según a dónde se mande. Sin flete y comisión cargados, solo el bruto. | confirmada |
| D5 | Entregado con precio fijado | Pasa a vendido y se muestra aparte. | confirmada |
| D6 | Stock negativo por WhatsApp | Se avisa solo la vez que el producto pasa a negativo. Si se vuelve a usar y sigue negativo, no. Precisa la decisión del 21/12. | confirmada |
| D7 | Barra del panel | Historial se queda. Números se abre desde el lote y desde Más. | confirmada |
| D8 | Precio de venta, flete y comisión | Por grano, para todo el establecimiento. Rinde, cosecha y alquiler, por lote. | confirmada |
| D9 | Lote de origen de la silobolsa | Se guarda, opcional. Si la bolsa está en un lote, se propone ese. | confirmada |
| D10 | Cómo se ve la calculadora | Los tres rindes en columnas (malo, normal y bueno), cada uno con lo que deja por ha y en el lote. Desde Más se abre una lista de lotes; desde un lote, la suya (24/12). | confirmada |
| D11 | Quién guarda la calculadora | Solo el dueño. Un encargado que ve todo entra y prueba, sin guardar (24/12). | confirmada |
| D12 | Kilos para pagar una labor | Al armar una orden del plaguero, y en la orden pendiente, se dice cuántos kg/ha hay que sacar para pagarla. Solo para quien ve todo (24/12). | confirmada |

## Orden

| Sesión | Qué | Estado |
|---|---|---|
| A | Cargar silobolsa (panel y WhatsApp) | hecha (23/12) |
| B | Orden de trabajo para el plaguero, con PDF | hecha (23/12) |
| 1 | Precio usado en cada labor | después |
| 2 | Calculadora de margen | hecha en su rama (24/12), falta mergear |
| 3 | Resto de granos: sacar kilos, entregas, precio fijado y plata en granos | después; necesita A y 2 |
| 4 | Campaña que viene | después; necesita 2 y las tarifas |

La A y la B van una después de la otra, no a la vez: las dos tocan el bot (`worker.py`, `prompts.py`), el menú del panel y el contrato de la API. Antes de la A: mergear #116 (lluvias), #113 (bot para varias personas) y la rama `frontend/estilo-y-personalidad`.

## Para todas las sesiones

- Abrir la sesión en la carpeta `MiCampo` (ahí está la memoria del proyecto). Trabajar en un worktree nuevo desde `origin/development` y no tocar los cambios sin commitear de las otras carpetas.
- Pedir permiso antes de pushear, abrir un PR o tocar la nube, también para leer. Las migraciones de la nube se aplican con `npx supabase db push`, no con la herramienta del MCP, que les cambia el número.
- Una operación por acción, compartida por el panel y el bot. Tests en base, operaciones, API, bot y panel.
- Actualizar la API simulada, `docs/api-panel.md` y `docs/guia-bot.md`.
- Rindes y alquileres en kg/ha. Las decisiones de estilo se consultan antes.
- Permisos (RB-18): márgenes, ventas y plata en granos, solo quien ve todo. Los kilos y las órdenes, también el encargado, sin importes.

---

## A. Cargar silobolsa

Solo anotar la bolsa y verla. Sacar kilos, entregas, precios y plata van después (punto 3).

| Dato | Regla |
|---|---|
| Nombre | Texto. Se propone "Silobolsa 1", "Silobolsa 2"… y se puede cambiar. No se repite en el establecimiento, sin contar las anuladas. |
| Dónde está | Un lote del establecimiento o "Casa". |
| Grano | Uno solo por bolsa, de la lista de cultivos. |
| Variedad | Texto opcional. Se sugieren las semillas de ese grano que ya usa el establecimiento. |
| Cantidad | En toneladas, mayor que 0. Se guarda en kilos, como el resto de los granos. |
| Humedad | En %, opcional. |
| Fecha | Hoy por defecto; no puede ser futura. |
| Lote de origen | Opcional. Si la bolsa está en un lote, se propone ese; por WhatsApp no se pregunta y la confirmación lo muestra. |

**Cómo funciona**

- **Panel:** opción "Silobolsa" en Cargar, y en Más una lista "Silobolsas" con nombre, dónde está, grano, toneladas y fecha. Al tocar una se ven sus datos y se puede anular.
- **WhatsApp:** "Armamos una silobolsa en el lote 5 con 120 toneladas de girasol, humedad 10,5". El bot muestra todos los datos, incluido el nombre que le pone, y pide el Sí. Pregunta solo lo que falta de: dónde está, grano y cantidad (RB-08). La variedad y la humedad se anotan si se dicen.
- **Consulta:** "¿qué silobolsas tengo?" y "¿cuánto girasol tengo en silobolsas?".
- La cargan el dueño y el encargado. No muestra importes.
- Una bolsa mal cargada se anula y se vuelve a cargar (RN-09). Corregir por el bot funciona igual que con las otras cargas.

**Base**

- Tabla `silobolsa`, con las convenciones de las tablas de cargas.
- Los kilos no van en la bolsa: cargarla crea un movimiento de entrada en `movimiento_grano`, en la misma transacción. Así, sacar kilos después es sumar otro movimiento, sin migrar datos.
- `movimiento_grano` hoy no admite esa entrada sin una cosecha, y la cosecha exige un ciclo sembrado. Hace falta un tipo de movimiento nuevo y la referencia a la bolsa. Sirve también para el grano que ya estaba guardado antes de usar la app.
- No calcula rinde ni costo, y no suma embolsado al ciclo.
- En el bot, "cosecha" hoy responde que todavía no se puede cargar. Eso queda igual: solo se suma la silobolsa. Hay que distinguir "cosechamos el lote 5" de "armamos una silobolsa en el lote 5".

## B. Orden de trabajo para el plaguero, con PDF

Pantallas 2, 2b y 2c. Se arma en el panel o por WhatsApp: lote, ha (por defecto las limpias), mosquito o dron contratado, productos y dosis por ha, tanque y caldo.

**Cuentas**

- Ha por tachada = tanque ÷ caldo. Tachadas llenas = parte entera de ha ÷ ha por tachada; la última lleva lo que queda.
- Producto por tachada = dosis × ha de esa tachada. Agua = caldo − productos líquidos. Los que van en kilos se listan en kilos y no descuentan agua.
- Ejemplo para los tests: 80 ha, tanque 3.000 l, caldo 100 l/ha, glifosato 2,5, sulfentrazone 1 y aceite 1 l/ha. Da 2 tachadas de 30 ha y 1 de 20. Llena: 75, 30, 30 y 2.865 l de agua. Última: 50, 20, 20 y 1.910.
- Con cero tachadas llenas o sin última, no se muestra esa columna. Si los productos superan el caldo, se rechaza.

**Cómo funciona**

- La orden queda pendiente, con número correlativo por establecimiento. No mueve stock ni costos, por eso se guarda sin pedir el Sí.
- **Copiar para WhatsApp:** texto simple. Por el bot llega en un mensaje solo, sin emojis ni preguntas, listo para reenviar; las instrucciones van en otro, con el botón "Mandamela en PDF".
- **PDF:** una hoja A4 como la pantalla 2c, con observaciones y firma. La genera el backend: en el celular el panel abre el menú para compartirlo (WhatsApp), en la compu lo descarga, y el bot la manda como archivo. Suma una librería (propuesta: `fpdf2`, liviana y sin programas externos) y el envío de documentos en el canal.
- **"Hecho":** carga la labor por la operación de siempre y marca la orden como hecha, en una transacción. Si hay varias órdenes pendientes, pregunta cuál. Si hay una carga esperando confirmación, esa va primero. El bot muestra la labor con la fecha de hoy y pide el Sí (D1); antes se corrigen ha, fecha o dosis.
- "Hecho" lo dice el dueño o el encargado: el plaguero no es usuario.
- En el panel, la orden pendiente tiene "Marcar como hecha" y "Anular". "Marcar como hecha" carga la labor con un solo toque, con los datos de la orden y fecha de hoy, y después muestra los avisos de stock. Si se aplicó otra cosa, se dice por WhatsApp ("hecho, fueron 75 ha") o se anula la labor y se carga a mano. Anular la labor devuelve la orden a pendiente.

**Aviso de compra (D6).** Al final de la pantalla 2b, y para cualquier labor cargada por el bot:

- Después de "Listo, cargué…", si un producto **pasó** a negativo con esa carga: "Aceite metilado quedó en −80 l. ¿Cargamos la compra?", con "Sí, cargar" y "Después". Pasó a negativo = el stock era 0 o más antes de la carga y es menor que 0 después.
- Si ya estaba negativo, no se dice nada. Si una compra lo deja en positivo y vuelve a bajar de 0, se avisa otra vez.
- El Sí abre el borrador de compra de siempre, con el producto puesto. No bloquea: si la persona manda otra cosa, se atiende normal. No se pregunta si hay mensajes en cola.

**Base:** `orden_trabajo` y `orden_insumo`, con la labor que generó; tanque y caldo por defecto en el establecimiento, por equipo.

**Tanque y caldo.** Los carga el dueño en Más → Valores de referencia, por equipo (decidido el 23/12). Si no los cargó, la primera vez el casillero va vacío, con 3.000 l y 100 l/ha (dron: 40 y 10) solo como ejemplo en gris, y por WhatsApp se preguntan. Lo que pone el dueño esa primera vez queda guardado para las próximas órdenes; después, lo que se cambia en una orden vale solo para esa. Nunca se calcula con el ejemplo: un tanque equivocado da mal la mezcla.

**Más adelante:** un productor con dos mosquitos distintos, o que contrata uno. Hoy hay un tanque y un caldo por tipo de equipo, y "Mosquito" es siempre el propio.

---

## 1. Precio usado en cada labor

El detalle de la labor muestra, por producto, el precio por unidad y el importe, y el precio por ha del servicio. La API ya los manda (`precio_unitario_usd`, `costo_usd`, `precio_servicio_ha_usd`): falta mostrarlos. Solo para quien ve costos.

**La pulverización del 10/12 (US$ 3.972 contra US$ 3.140).** Es esperable: cada labor guarda el precio del día en que se cargó y no cambia después (RN-10). Para confirmarlo hay que comparar el precio guardado en sus productos con el historial de precios. El recálculo del 21/12 tocó solo el servicio de labores, no los insumos.

**Las 9 tarifas que faltan** no llevan código: las carga el dueño en Más → Valores de referencia. Las labores con costo incompleto se completan solas; las que ya tienen costo no cambian.

## 2. Calculadora: "¿Cuánto me deja?"

Una por lote y campaña. Se elige el lote; el cultivo, la campaña y las ha salen de su ciclo.

| Dato | De dónde sale |
|---|---|
| Rinde malo, normal y bueno (kg/ha) | A mano |
| Precio de venta, flete y comisión (US$/t) | Del grano (D8); se cambian ahí mismo y valen para todos los lotes |
| Ya gastado (US$/ha) | De las labores cargadas, o a mano si el lote no tiene todo cargado |
| Falta gastar (US$/ha) | A mano; no se usa si lo gastado va a mano |
| Cosecha (US$/ha) | A mano |
| Campo | Propio, alquilado en kg/ha o alquilado en % |

**Cuentas** (neto = precio − flete y comisión, por kg):

- Propio o en kilos: margen por ha = (rinde − kilos de alquiler) × neto − gastos − cosecha.
- En %: margen por ha = rinde × (1 − %) × neto − gastos − cosecha.
- Rinde para no perder: el que deja el margen en 0. Si el neto es 0 o menos, o el alquiler es el 100%, no se puede calcular y se muestra "—".
- Total del lote: el margen por ha con rinde normal × ha limpias del ciclo.
- Ejemplo para los tests: rindes 1.500, 2.200 y 2.800; precio 300, flete y comisión 55; gastado 84,65, falta 120; cosecha 45; alquiler 400 kg/ha; 80 ha. Da 19,85, 191,35 y 338,35 US$/ha; US$ 15.308 el lote; 1.419 kg/ha para no perder.

**Cuidados**

- "Gastos a mano" se elige por lote, no por cultivo: el girasol es un caso de hoy, no una regla.
- Si hay labores con costo incompleto, avisar que lo gastado puede ser mayor. Hoy faltan 9 tarifas.
- Lo gastado sube al cargar labores y "falta gastar" queda igual: se contaría dos veces. Al guardar se anota cuánto iba gastado y después se avisa: "Desde que lo pusiste se cargaron US$ 30 por ha. Revisalo."
- Es una estimación: no cambia costos, stock ni el margen real.
- El panel calcula mientras se escribe y el bot calcula en el backend. Los dos se prueban con el mismo archivo de casos.

**Base:** tabla `proyeccion` (una por ciclo, editable y auditada). El precio del grano usa `valor_referencia` (`precio_grano`, RF-33); flete y comisión por tonelada es un concepto nuevo, porque el que existe es por camión.

**En la orden del plaguero (D12):** kilos por ha = costo de la labor por ha (productos más el valor de referencia del equipo) ÷ neto por kilo, para arriba. Con el campo alquilado en % se cuenta solo la parte propia. Si falta un precio, dice cuál.

**Bot (RB-17):** "¿cuánto me deja Las 80?", "¿y si rinde 2.500?", "¿con cuánto empato?". Usa lo guardado; si no hay nada, dice dónde cargarlo.

## 3. Resto de granos

Necesita la A (silobolsas) y la 2 (precio de cada grano).

- **Sacar kilos y entregar:** "Saqué 30 toneladas de la silobolsa 1 y las llevé a la Unión Agrícola". Muestra kilos, bolsa, acopio y cuánto queda (D1). Después pregunta si ya tiene precio: "A fijar" o "Ya fijado"; sin respuesta, queda a fijar.
- **Precio:** "a fijar" es grano en el acopio sin vender; "fijado" es una venta desde el acopio (D5). Se puede fijar una parte.
- **Plata en granos:** kilos por precio bruto y, abajo, el neto estimado (D4). La ve solo quien ve todo; el encargado ve kilos.
- **Ganancia estimada:** valor neto de los kilos que quedan menos el costo de esos mismos kilos, no el de la bolsa entera. El costo por kilo sale del gasto del ciclo ÷ kilos cosechados: hace falta el lote de origen (D9) y es provisorio hasta cerrar el lote.
- Los acopios se reconocen por nombre aproximado; uno nuevo se crea con el Sí, como los puntos de lluvia.
- Flete por camión (RN-27) y embolsado (RN-20): opcionales; no se preguntan.

## 4. Campaña que viene

Plan de gastos de un lote para un cultivo y un año. Rubros: barbecho, laboreo y siembra, fumigación y cosecha.

- Cada renglón es un producto o una labor, con cantidad por ha (o pasadas) y precio de la base. Si no hay precio, se escribe ahí y **vale solo para el plan**: no cambia el precio del producto ni la tarifa.
- Cada rubro tiene "Otros": qué es y costo total por ha.
- El plan alimenta la calculadora: barbecho, laboreo y fumigación van a gastos, y el rubro cosecha, al campo Cosecha. Si no, la cosecha se contaría dos veces.
- Se puede guardar más de un plan por lote, para comparar cultivos.
- Más adelante: copiar una campaña cerrada.
