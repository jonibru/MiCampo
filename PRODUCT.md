# Product

<!-- impeccable:product-schema 1 -->

Resumen del producto para el trabajo de diseño del panel (skill impeccable). La especificación completa es el Google Doc "MiC - Documento de Diseño" (copia de lectura en `docs/diseno.md`); ante cualquier diferencia, manda el Google Doc. Las respuestas de este archivo las confirmó el equipo el 14/12/2026.

## Platform

web

## Users

- **Dueño (usuario principal del panel):** el productor. Abre el panel en su casa o en la oficina, desde el celular o la computadora, para revisar lo que se cargó (casi todo llega por el bot de WhatsApp, a veces cargado por el encargado), corregir o anular, ver stock y costos, y configurar los valores de referencia y los precios.
- **Encargado (secundario):** carga casi todo hablando con el bot y entra poco al panel. Ve las cargas, el stock y los precios de referencia; los costos, márgenes, utilidad y ventas solo si el dueño se los habilita (por defecto, sin costos).
- **Administrador de plataforma:** el equipo. Puede entrar a un establecimiento para corregir datos con las mismas operaciones que el usuario, y cada ingreso queda registrado (RF-42, RNF-18).
- **Comodidad con la tecnología: intermedia.** Usan apps del banco, del clima o de mercado, pero no software de gestión. Lo que no se entiende a la primera no se usa.

## Product Purpose

Gestión agrícola para productores: registra campos y lotes, labores con sus insumos, compras, stock, lluvias y, en una segunda etapa, cosecha, stock de granos, envíos y ventas. Calcula el costo de cada labor y, después, el rinde y el margen por lote. No lleva caja ni pagos: un costo cuenta cuando se carga.

Casi toda la carga y las consultas se hacen por un bot de WhatsApp que entiende audios. El panel sirve para consultar, corregir y también cargar a mano, con las mismas reglas que el bot.

Va bien si el productor carga sin pensar en la herramienta y confía en los números que ve.

## Positioning

- **Se carga hablando por WhatsApp**, sin aprender una app: el bot propone la carga, la persona dice "Sí" y queda guardada.
- **Los costos salen solos:** los valores de referencia (servicio de cada labor, pago de temporales, precio de los productos) se cargan una vez y se usan en cada carga. Quien quiere más precisión dice el valor real en esa carga.
- **Confianza:** nada se borra. Se anula, se revierte el efecto en stock y costos, y queda registrado quién cargó qué, cuándo, por dónde (bot o panel) y qué se corrigió.

## Operating Context

- El dueño revisa en el panel lo que se cargó durante el día o la semana, sobre todo por WhatsApp.
- Moneda: todo se guarda en dólares, con el monto original en pesos y el tipo de cambio usado. El pago de temporales va en pesos.
- Fechas de Argentina. La fecha de una carga es la del trabajo, no la de cuándo se cargó.
- Ciclos por lote y campañas (grano y año agrícola, de mayo a abril; por ejemplo, Soja 2026/27).
- Piloto con hasta 5 productores, desde la siembra de soja de diciembre de 2026. Un establecimiento por usuario.

## Capabilities and Constraints

- **Piloto 1** (antes del 15/12/2026): campos y lotes, ciclos y cierre de lote, desmonte, lluvias, valores de referencia, tipo de cambio, productos y stock, compras, labores con insumos y costo, anulación, historial y exportación.
- **Piloto 2** (primera quincena de enero de 2027): cosecha, envíos, stock de granos, ventas, rinde y márgenes.
- **Permisos por rol (RB-18):** el encargado no ve costos totales, márgenes, utilidad ni ventas salvo que el dueño se lo habilite. El backend no manda lo que el rol no puede ver y el panel además lo oculta.
- Toda carga pasa por una revisión con los mismos avisos que el bot antes de guardarse. Una carga es completa o no se guarda, y nunca se duplica.
- El stock es la suma de movimientos y puede quedar negativo: se permite, se avisa y se marca para revisar (RN-32).
- Es una PWA instalable, pensada primero para el celular. No funciona sin conexión (el bot ya requiere internet).
- **Terminología:** campo, lote, ha limpias y ha de monte, ciclo, campaña, labor, insumo, producto, valor de referencia, precio de referencia, temporales, anular, encargado, dueño, establecimiento.
- **Sin decidir:** la organización de la navegación (en revisión desde el 14/12/2026) y el plazo de retención de los audios (propuesto en 30 días; hoy no se borran solos y los términos lo dicen). El alta del dueño se resolvió el 18/12/2026 (`docs/decisiones-18-12-cuenta.md`).

## Brand Commitments

- Nombre: **Mi Campo**.
- Voz: español rioplatense, frases cortas, en las palabras del productor. Los errores dicen qué pasó y cómo seguir.
- Las decisiones de estilo y diseño del panel las toma el equipo: se proponen con opciones a la vista y se espera la respuesta.

## Evidence on Hand

- Prototipos del rediseño del panel en `docs/prototipos/` (4/12/2026).
- Datos de prueba en la API simulada del panel (`frontend/src/api/simulada/`), con un establecimiento inventado ("La Esperanza").
- No hay testimonios, métricas de uso ni capturas de clientes reales: no se inventan.

## Product Principles

- **Fácil de usar:** cada paso o configuración extra tiene que justificarse, porque aleja al usuario.
- **Consistente y confiable:** la misma carga da siempre el mismo resultado; el panel y el bot usan las mismas operaciones y validaciones.
- **Nada se pierde:** se anula en vez de borrar y todo cambio queda registrado.
- **Valor de referencia, ajuste por carga:** se carga una vez y se usa solo; la precisión queda a elección de cada uno.
- **Cada uno ve lo suyo:** los permisos por rol se respetan en cada pantalla.

## Accessibility & Inclusion

- Letra base de 20 px y ningún texto menor a 16 px. Todo lo que se toca mide 52 px de alto o más. Se prueba a 360 px de ancho.
- Contraste AA y foco visible sobre cualquier fondo.
- Con "reducir movimiento" activado en el dispositivo, las animaciones se apagan.
