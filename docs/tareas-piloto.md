# Tareas para el piloto (12/12/2026)

Lista de trabajo para llegar al piloto con hasta 5 personas en el número de prueba de Meta. Las decisiones de abajo las tomó el equipo el 12/12/2026. Lo que contradiga el documento de diseño se consulta antes de avanzar (CLAUDE.md).

Modo de trabajo elegido: **directamente** (hacer completo y contar al final). Commits firmados como `jonibru <jonathanbrua00@gmail.com>`, en español y citando los requisitos. Una rama por tarea con peso, PR a `development`.

## Hecho

- **PR #29, mensajes demorados:** un mensaje que se procesa más de 30 minutos después de enviado se descarta sin responder. Falta mergearlo.
- **Tipo de cambio:** la tarea de GitHub Actions corre y guarda la cotización (4 cargadas). GitHub la corre de madrugada, así que guarda la del día anterior. Alcanza para el piloto; revisar después.

## Pendiente, en este orden

### 1. Interruptor y límite diario del bot (RB-12, HU-10)
- **Interruptor:** apaga el bot entero. Según HU-10, "detiene las cargas y el bot avisa que está en pausa". Los mensajes se siguen guardando (no se pierden) pero no se procesan ni se llama al modelo. Mientras esté apagado, cada persona recibe un aviso de pausa como máximo una vez. Se prende y se apaga sin desplegar, con un dato en la base que maneja el administrador.
- **Límite:** **50 mensajes por persona por día** (día de Argentina). Pasado el tope, responde una vez "llegaste al límite de hoy" y no llama al modelo. Los mensajes siguientes quedan registrados como rechazados.
- Tests: interruptor apagado sin modelo y con aviso único; límite en el mensaje 51; el contador se reinicia a la medianoche de Argentina; aislamiento entre establecimientos.

### 2. Deshacer la última carga (RB-10, HU-03)
- "deshacer" (y variantes) anula **la última carga ejecutada por esa persona**. Antes de anular, pide confirmación mostrando qué carga es.
- Usa las operaciones `anular_*` que ya existen (lluvia, labor, combustible) y `compra` cuando exista. El stock y los costos se revierten y queda registro (RF-13).
- El encargado solo deshace lo suyo (ya lo exige `app.reglas_carga`).
- Tests con los criterios de HU-03.

### 3. Compras de insumos (RF-03 a RF-07, RB-19, RB-26, RB-28, RB-29, HU-13)
- Primero leer en el diseño: RF-03 a RF-07, RB-19, RB-26, RB-28, RB-29, HU-13 y las reglas de precio promedio y valores de referencia.
- Las tablas `compra` y `compra_item`, con sus triggers de stock y anulación, ya existen (`20261125140000_productos_stock.sql`, más ajustes en `20261125160000_labores.sql`, que no se lee entero). Falta la operación en `backend/micampo/operaciones/` y la carga del bot en `backend/micampo/bot/cargas/compra.py`, con el mismo patrón que `labor.py` (preparar, revisar y confirmar con Sí, Corregir o Cancelar).
- Precio en pesos o dólares, con tipo de cambio (RN-01). Producto nuevo dentro de la compra (RB-28). Aviso de precio 5 veces fuera del promedio (RB-29).
- Revisar que los límites del esquema sigan bien (16 parámetros con unión y 24 opcionales; lo controla `test_esquemas_modelo.py`).
- El panel puede esperar: se hace cuando se integre el bot.

### 4. Transcripción de audios (RB-03, RB-04, RB-25)
- Servicio elegido: **ElevenLabs Scribe**, detrás de la interfaz `Transcriptor` (`backend/micampo/bot/modelo.py`), para poder cambiarlo.
- Flujo: descargar el audio de WhatsApp, guardarlo (ya existe `_guardar_audio`, bucket privado `audios-whatsapp`), transcribir pasando como palabras clave los nombres de lotes, campos y productos del establecimiento, guardar la transcripción en `mensaje_bot.transcripcion` y seguir el mismo camino que un texto.
- Variable nueva `ELEVENLABS_API_KEY` (solo en el entorno, nunca en el código ni en el chat). Sin ella, el bot sigue contestando "todavía no puedo escuchar audios".
- Registrar el costo de la transcripción por mensaje. Tests con un transcriptor falso; un test real opcional que se saltea sin clave.

### 5. Términos y condiciones por el bot
- **Retomado el 18/12/2026:** no los pide el bot, se aceptan al crear la cuenta en el panel (ver "Crear cuenta con código de invitación"). Lo de abajo queda como registro.
- **Postergado (decisión del 12/12/2026, más tarde):** por ahora no se hace. El equipo informa a las personas del piloto por mensaje y las da de alta directamente. Plazo de retención de audios propuesto: **30 días, a confirmar**. Lo de abajo queda para cuando se retome.
- Decisión del 12/12/2026: **el bot los pide en el primer mensaje**. Manda un texto breve (uso del servicio, que es una prueba, y consentimiento para guardar los audios con su plazo de retención) y espera "Acepto". Hasta entonces no procesa nada ni llama al modelo. Queda registrado quién aceptó, cuándo y qué versión del texto.
- **Consultar antes:** el diseño (RF-23) pone la aceptación en el alta del dueño en el panel. Esto la adelanta al bot para el piloto. Registrarlo como decisión en el Google Doc.
- Necesita una migración nueva (no editar las mergeadas) con sus tests.
- El texto lo redacta Claude y lo aprueba el equipo antes de usarlo. No es asesoramiento legal: la consulta con el abogado sigue pendiente (RNF-04).

### 6. Precios de referencia aproximados
- Cargar en La Victoria valores aproximados para pulverización con mosquito, siembra, carpidor y las demás labores del piloto, usando las operaciones del sistema (no SQL directo sobre las tablas). Marcarlos como aproximados para revisarlos después.
- **Hecho el 12/12/2026** con `cargar_valores` como dueño de La Victoria (rol `micampo_app`), vigentes desde el 12/12/2026. **Son aproximados y hay que revisarlos con el dueño**; no salen de una tarifa publicada. La tabla no tiene un campo para marcarlos, así que quedan anotados acá. Para cambiarlos se carga un valor nuevo desde el panel y el anterior queda registrado.

| Labor | Valor aproximado |
|---|---|
| Siembra | US$ 60/ha |
| Pulverización con mosquito | US$ 9/ha |
| Pulverización con dron | US$ 14/ha |
| Pulverización con avión | US$ 12/ha |
| Fertilización | US$ 10/ha |
| Carpidor | US$ 25/ha |
| Disco | US$ 35/ha |
| Rastra cadena | US$ 15/ha |
| Rolo picador | US$ 22/ha |
| Pago por día de un temporal (carpida manual, otra) | $ 40.000 (US$ 24,55 al cambio de 1.629). **Archivado el 17/12/2026**: la carpida pasó a precio por ha, que todavía no se cargó |

### 7. Respaldo diario cifrado
- Workflow de GitHub Actions diario: `pg_dump` con `DATABASE_ADMIN_URL`, **cifrado** con una clave guardada como secret (`RESPALDO_CLAVE`) y subido como artefacto con retención de 30 días. **El repo es público:** nunca subir el respaldo sin cifrar ni mostrarlo en los logs.
- Documentar cómo restaurarlo y probarlo una vez.
- **Hecho el 12/12/2026:** workflow `respaldo.yml` y guía en `docs/respaldo.md`, probado restaurando un respaldo real de la nube en una base local (sin diferencias). Falta cargar el secret `RESPALDO_CLAVE` y mergearlo a `main`.

## Tareas del 13/12 (decisiones en `docs/decisiones-13-12.md`)

- **Hecho:** el bot entiende la elección de una lista en palabras o por nombre (#36). Un producto rechazado no se vuelve a proponer, el lote se encuentra con el campo adentro (#37). La marca se aclara como equivalencia y la unidad se pregunta sin bloquear (#38).
- **Hecho:** el precio de referencia es el último informado (#39). Migración aplicada en la nube y `development` pasado a `main` (#40).
- **Panel:** pantalla de productos para ver el stock y cambiar el precio de referencia (`GET /api/productos` y `POST /api/productos/{id}/precio` ya están en el backend).
- **Menos repreguntas:** revisar con las conversaciones reales del piloto qué preguntas se repiten y proponer cambios con casos concretos.
- **Registros de errores:** que el backend guarde en la base los errores de envío a WhatsApp y de los servicios externos, para revisarlos sin entrar a Render (propuesta, a confirmar).
- **Dominio propio** (propuesta): por ejemplo `micampo.com.ar`, con el panel en `panel.`. Más adelante, la página web con la información y el contacto para contratarlo.
- **Gasoil sin precio:** se valúa al precio de referencia del gasoil (el último precio por litro cargado) y la confirmación lo muestra (decidido el 13/12). Hecho el 14/12 (ver abajo).

## Tareas del 14/12: para dejar operativo el piloto (en orden)

- **Hecho:** el bot interpreta cada respuesta con la pregunta que hizo, corta a las dos respuestas sin avance y responde una ayuda fija (#41, pasado a `main` en #42). Guía viva del bot en `docs/guia-bot.md`.
1. **Respaldo diario:** el workflow pide el secret `RESPALDO_CLAVE` y en GitHub está cargado como `RESPALDO_BASE`. Crear `RESPALDO_CLAVE` con el mismo valor (al menos 32 caracteres; es la clave guardada para descifrar), borrar `RESPALDO_BASE` y correr el workflow a mano.
2. **Tipo de cambio:** GitHub demoraba o salteaba las corridas programadas. **Desde el 14/12 lo corre la base con pg_cron** (10:05 y 14:55, días hábiles; ver `backend/README.md`). GitHub Actions queda de respaldo. Falta aplicar la migración en la nube y mirar la primera corrida en `cron.job_run_details`.
3. **ElevenLabs sin saldo:** la clave está cargada en Render pero la cuenta no tiene crédito. Sin crédito los audios fallan. Cargar saldo antes de probar audios.
4. **Probar por WhatsApp** los casos de `docs/guia-bot.md` con el deploy de `main` y anotar en su registro lo que falle.
5. **Hecho, gasoil sin precio:** el bot usa el último precio por litro cargado (sin anular, por fecha de la compra) y lo muestra en la confirmación a quien ve costos; al encargado sin costos le dice "el último que se cargó", sin el número (RB-18). Si nunca se cargó gasoil, lo pregunta. El panel sigue pidiendo el precio.
6. **Panel (con la skill `impeccable`):** pantalla de productos para ver el stock y cambiar el precio de referencia (API ya hecha); vincular el usuario de la nube con su cuenta de acceso (`auth_user_id` vacío, no puede iniciar sesión). La publicación en Cloudflare Pages va en otra sesión.
7. **Google Doc de diseño:** pasar `docs/decisiones-13-12.md` y la ayuda fija del bot (amplía RB-27). Lo hace el equipo.
8. **Último:** alta de los clientes del piloto (hasta 5) con `app.crear_usuario`, `app.crear_establecimiento` y `app.invitar_encargado`.

## Siguientes tareas (agregadas el 14/12)

Van después de dejar operativo el piloto (lista de arriba).

### Más consultas por el bot (RB-17, RB-18, HU-08)
Hoy el bot solo contesta lluvias (`backend/micampo/bot/consultas.py`). Cada consulta nueva sigue el mismo esquema: el modelo elige la consulta y sus parámetros, el sistema calcula con la misma operación que el panel (HU-07) y revisa el permiso por rol antes de responder.

En tres etapas, cada una con su rama y su PR:

1. **Stock de productos** ("¿cuánto glifosato me queda?"): incluye repuestos por modelo (HU-12) y avisa el stock negativo (RB-32). Ya están la vista `stock_producto` y `listar_productos`. La ven dueño y encargado.
2. **Cargas y lotes** ("¿qué se hizo en el lote 3?", "¿cuándo fue la última pulverización?"): ya se pueden listar labores, lluvias, combustible y desmontes; falta unirlos por lote y listar compras. Sin costos para quien no los tiene habilitados.
3. **Costos** ("¿cuánto gasté en este lote?", "¿cuánto gasté en la campaña?"): falta la operación que suma costos por lote, ciclo y campaña; la usan el bot y el panel. Solo dueño, o encargado con costos habilitados; si no, responde que no tiene permiso.

Márgenes, utilidad y ventas quedan para el piloto 2.

Tests de cada consulta: permisos por rol, aislamiento entre establecimientos, mismos números que el panel y período o lote que no se entiende.

**Decidido el 15/12/2026** (el equipo; contrastar con las reglas de costos del diseño antes de implementar y consultar si algo choca):
- **"El historial" en el bot:** las cargas de un lote o de un período (labores, lluvias, desmonte). Lo más habitual es por lote. El "quién cargó qué" (RF-38) sigue siendo del panel y solo del dueño.
- **Lluvias en el historial:** se registran por establecimiento (RF-35), así que el historial de cualquier lote suma las lluvias del establecimiento, aclarado. En lenguaje natural "el campo" a veces es el establecimiento.
- **Lote o campo:** la gente dice "campo" por lote y "lote" por campo. Un nombre suelto se busca primero como campo (todos sus lotes: "el lote de Gutiérrez" con un campo Gutiérrez) y, si no hay campo con ese nombre, como lote.
- **Lote ambiguo, inexistente o sin nombrar ("este lote"):** el bot no deja una pregunta pendiente; ayuda a hacer la consulta completa (lista los posibles y da un ejemplo). Vale también para B3. El estado de conversación para consultas queda para más adelante (ver "Futuras implementaciones").
- **"La campaña":** es grano + año agrícola (RF-39). Si alguien dice "la campaña 26/27" sin el grano, el bot pregunta de qué grano; no se suman granos distintos.
- **Gasto de un lote:** el del ciclo abierto: labores (servicio + insumos aplicados, con el costo guardado al cargarlas, RN-10) y embolsado (RN-20). El gasoil y las compras son gasto del establecimiento: las compras van al stock y cuentan cuando el producto se aplica. Si dicen "este lote" sin nombrarlo, el bot pide la consulta completa.
- **Corregido el 15/12/2026 (B3), al contrastar con el diseño:** el desmonte **no** suma al gasto del lote: es gasto del establecimiento (RN-18, RF-02, RN-15). Se informa aparte ("no suma al lote"). Además: un lote sin ciclo en curso responde el último cerrado; se entiende "el año pasado" (campaña anterior), "este año" y el cultivo, porque en los audios se dice más "campaña", "año" o el grano que "ciclo"; las labores con costo incompleto suman lo que tienen y se avisa; el embolsado ya se suma (hoy da 0).

Las preguntas libres con un agente (comparar campañas, combinar datos) siguen siendo opcionales y no se hacen sin pedido.

**Pedido del 15/12/2026 (correcciones del bot, rama `backend/bot-comprension`).** Cambia tres decisiones de arriba, por pedido explícito:
- **"Quién cargó qué" (RF-38) ahora también por el bot**, solo para el dueño. El encargado recibe "Quién cargó cada cosa lo ve solo el dueño.".
- **"La campaña 26/27" sin grano** ya no pregunta el grano: responde el gasto del establecimiento, con cada grano por separado, los lotes en preparación, el gasoil y los desmontes (que acá sí suman, porque es el gasto del establecimiento). Los granos no se mezclan en el costo de una campaña.
- **Comparar campañas** (un lote, un grano o el establecimiento) ya está, con cálculo fijo: el modelo solo elige qué comparar.
- Además: costo por ha en cada línea; qué le falta a cada labor con costo incompleto; gasto por período; listas de lotes y de productos; "el lote del molino de la casa"; "en el campo" es todo el establecimiento en el historial; el modelo recibe el contexto (campos, lotes, cultivos y charla reciente); "sisi cargalo" confirma; una carga que llega durante otra confirmación queda en espera; la confirmación de una labor dice de dónde sale el costo; formato de WhatsApp con negritas y un par de emojis.
- **Para aplicar en la nube:** la migración `20261216120000_bot_respuesta.sql` (suma el paso `respuesta` a `evento_bot`).

### Panel
- Seguir mejorando el frontend, con la skill `impeccable`. Las pantallas y los problemas están detallados en el plan de abajo (tareas F1 a F5), además de la pantalla de productos (punto 6 de arriba).

**Navegación (decidido el 15/12/2026, F2):** barra de abajo con **Inicio · Lotes · Historial · Más** y botón flotante **"+ Cargar"** más chico, en el mismo amarillo, que no se achica al bajar. Ofrece labor, lluvia, gasoil y desmonte, y compra cuando exista. En **Más** van Productos y stock, Valores de referencia, Campos y lotes, Equipos y la cuenta. Las pantallas de carga no marcan ninguna pestaña. Reemplaza la barra de la decisión del 4/12; RF-43 ya está actualizado en el Google Doc. Lotes, Equipos, Gasoil y Desmonte ya tienen su ruta, con una pantalla provisoria. **El 17/12 se sacó Equipos del panel** (ruta, opción en Más y pantalla provisoria): queda para después.

**Pantallas que faltan, en orden:**
1. ~~Gasoil y desmonte (F3)~~: **hecho el 15/12**, con lista, formulario y anulación, y aparecen en el Historial con un ícono por tipo de carga.
2. ~~Lotes (F4)~~: **hecho el 15/12**: lista por campo y detalle de cada lote (RF-44) con sus cargas (`GET /api/lotes/{id}/historial`, B2). El detalle muestra además el gasto del ciclo (`GET /api/lotes/{id}/gasto`, B3), solo para quien ve costos.
3. ~~Compras (F5)~~: **hecho el 15/12**; en el Historial desde el 17/12, con ícono propio (bolsa).
4. **Cuenta:** "Olvidé mi contraseña" en el login y en Más (RF-23, decisión del 3/12), y vincular el usuario de la nube con su cuenta de acceso.
5. ~~Equipos~~: **sacado del panel el 17/12**, no es urgente. Los equipos propios de pulverización (`PUT /api/configuracion/equipos`) quedan para después; si antes hace falta algo de maquinaria, va primero el stock de repuestos (punto 10).
6. **Personas:** invitar encargados, dar de baja un número y elegir qué ven los encargados (RF-23, RF-28).
7. ~~Historial con filtros~~ por persona, tipo, fecha y lote (RF-38, HU-19): **hecho el 18/12** en `backend/historial-filtros`, con las anuladas para el dueño. Labores pasa a ser un filtro del Historial; Lluvias queda aparte, por la carga y el calendario (F6, decisiones del 18/12 en `docs/decisiones-18-12-historial.md`). Sin migración. Queda pendiente escuchar el audio original desde el historial.
8. **Tipo de cambio cargado a mano** (RF-21).
9. **En el detalle de lote:** reabrir el ciclo, solo el dueño, y cambiar la campaña (RF-34, RF-39).
10. **Repuestos y su uso, y ajustes de stock** del encargado, dentro de Productos y stock (RF-19).
11. **Lista de granos** con humedad base y precio de referencia (RF-33).
12. **Administrador:** elegir el establecimiento (RF-42) y ver las trazas del bot.
13. **Exportar a Excel** (RF-22).

Piloto 2: cosecha, envíos, ventas, stock de granos, rinde y márgenes.

**Arreglos chicos pendientes de la crítica del 15/12:**
- ~~Productos, Valores y Campos tienen el "Volver" fijo en Más~~: **hecho el 17/12**, vuelven a la pantalla de origen.
- ~~El enlace "Ver las labores" del detalle de labor no pasa el origen~~: **hecho el 17/12**.
- ~~Las alertas de Inicio llevan a la lista entera~~: **hecho el 17/12**: llevan a la lista filtrada (`?ver=negativos`, `?ver=sin-precio`, `?ver=costo-incompleto`), con un aviso y "Ver todos" (decisión del 17/12).
- ~~Sin conexión, cada sección de Inicio falla por separado~~: **hecho el 17/12**: un solo aviso arriba con Reintentar; las secciones muestran lo que ya tenían o quedan vacías.

### Plan de tareas en paralelo (15/12/2026)

Dos sesiones, cada una en su carpeta de git: **back y bot** en `MiCampo-back` y **panel** en `MiCampo-front`. Cada tarea va en su rama, creada desde `development` actualizado, y entra por pull request. El contrato entre las dos es `docs/api-panel.md`. Las decisiones de arriba valen para B2 y B3.

| # | Sesión | Tarea | Depende de |
|---|---|---|---|
| A1 | back | Mantener despierto el backend: la base llama a `/salud` cada 10 minutos con pg_cron (Render free se duerme a los 15 minutos y el panel tarda ~20 s en abrir). **Propuesta, a aprobar por el equipo.** | |
| B1 | back | Bot: consulta de stock ("¿qué stock hay de glifosato?") | |
| B2 | back | Bot y API: cargas por lote ("¿cuándo arrancó la siembra en el lote 3?", "¿cuándo se fumigó en La Loma?") y `GET /api/lotes/{id}/historial` | B1 |
| B3 | back | Bot y API: gasto por lote, ciclo y campaña ("¿cuánto se va gastando en este lote?") | B2 |
| B4 | back | API de compras para el panel (`/api/compras`) | |
| F1 | front | Sesión que no se mantiene: el panel vuelve a pedir el login; según el diseño (3/12) solo se pide la primera vez. Investigar y arreglar, con tests que reproduzcan la falla. **Hecho el 17/12** (rama `frontend/sesion-se-mantiene`): al abrir el panel con el token vencido y sin señal, supabase-js decía "sin sesión" aunque estaba guardada y se mostraba Entrar; ahora avisa la falta de conexión y entra solo con señal. Antes (9f5234a): "Salir" cierra solo ese aparato y un 401 renueva el token antes de echar. | |
| F2 | front | Navegación y mapa de pantallas, con `impeccable`. Las decisiones de estilo se consultan. Al terminar, anotar acá la lista de pantallas que faltan. | |
| F3 | front | Pantallas de gasoil y desmonte (las APIs ya están). **Hecho el 15/12.** | F2 |
| F4 | front | Lista de lotes e historial de cada lote. **Hecho el 15/12**, con el gasto del lote | F2, B2 |
| F5 | front | Pantalla de compras. **Hecha el 15/12** (rama `frontend/compras`): lista, carga con varios productos, producto nuevo y aviso de precio, anular con motivo; en "+ Cargar" y en Más. **En el Historial desde el 17/12** (rama `frontend/compras-historial`), con ícono propio (bolsa), que también usan "+ Cargar" y Más | F2, B4 |

Sin tarea todavía: "olvidé mi contraseña" y vincular el usuario de la nube con su cuenta de acceso (RF-23).

## Crear cuenta con código de invitación (18/12/2026, RF-23, RNF-04, RNF-19)

Hecho en `backend/crear-cuenta`: la persona crea su cuenta y su establecimiento en el panel y activa su WhatsApp mandándole un código al bot. Decisiones y texto para el Google Doc en `docs/decisiones-18-12-cuenta.md`; puesta en marcha y alta de una persona en `backend/README.md`, "Crear cuentas". Falta:

- [x] **Texto de los términos:** aprobado el 19/12.
- [ ] Aplicar en la nube la migración `20261218170000_crear_cuenta.sql`, antes de desplegar.
- [ ] Supabase: cerrar el registro público (al 18/12 está abierto) y crear la clave secreta para el alta.
- [ ] Render: `SUPABASE_SECRET_KEY` y `BOT_TELEFONO`.
- [ ] Meta: agregar cada teléfono nuevo. La lista del número de prueba admite 5.
- [ ] **Audios en la nube:** al 18/12 hay 70 audios recibidos y transcriptos, y ninguno guardado en Storage. Revisar en Render las cuatro variables de "Audios del bot" (`backend/README.md`).
- [ ] Armar y probar cómo se borran a pedido la cuenta, los mensajes y los audios de una persona: los términos lo ofrecen y hoy no hay procedimiento.
- [ ] Consulta con el abogado (RNF-04) y plazo de retención de los audios: sigue pendiente.

## Limitaciones conocidas
- ~~Equipo propio en la pulverización (RN-11)~~: **resuelto el 18/12** (rama `backend/pulverizacion-y-correcciones`): dron y avión se cargan sin tenerlos como propios ni marcar "contratada". El costo real sigue pidiendo "contratada" (RF-10).

## Futuras implementaciones
- **Invitar a otro dueño (propuesta del 16/12, sin decidir).** Hoy un establecimiento puede tener varios dueños (nada lo impide y hay test en `backend/tests/bot/test_dos_duenos.py`), pero `app.invitar_encargado` solo crea encargados: al segundo dueño lo da de alta el equipo por SQL. Propuesta: `app.invitar_dueno(nombre, telefono)` (solo la usa un dueño) y, en Ajustes del panel, una pantalla "Personas" con el rol de cada una y un botón Invitar. A decidir por el equipo: (a) si un dueño puede dar de baja o degradar a otro (sugerido: sí, pero nunca dejar el establecimiento sin dueño); (b) si los dueños son iguales o hay un titular (sugerido: iguales); (c) si queda registrado quién invitó a quién (ya queda en `auditoria`).
- ~~Sacar el chequeo del equipo propio~~: **hecho el 18/12** (migración `20261218130000_sin_chequeo_equipo_propio.sql`). Aplicada en la nube el 18/12. Falta pegar en el Google Doc el texto de `docs/decisiones-15-12.md`.
- Foto de perfil del establecimiento.
- ~~Estado de conversación para las consultas del bot~~: **hecho el 15/12** para el lote (historial, gasto y quién cargó): la lista numerada queda esperando la elección sin bloquear. Falta para los productos parecidos del stock (hoy la respuesta ya trae el stock de cada uno).
- **Correcciones de productos en una labor (logs del 15/12, cadena de Randap).** Cómo hacerlo:
  1. ~~*Cantidad sin producto* ("150 litros en total")~~: **hecho el 18/12** (rama `backend/pulverizacion-y-correcciones`). Nunca agrega un insumo: con uno solo va a ese; con varios, el bot pregunta "¿de qué producto?" con la lista numerada. Si el mensaje es solo una cantidad, no se usa el producto que ponga el modelo. Falta lo mismo en las compras (hoy dependen del modelo).
  2. *Precio dicho de un producto nuevo* ("Randap, a 8 dólares el litro"): hoy se ignora y el producto queda sin precio (pendiente para el dueño). Guardar el precio dicho en el producto nuevo y mostrarlo en la confirmación. **A consultar con el equipo antes:** si el encargado puede fijar el precio de un producto nuevo o si queda como "precio dicho, a confirmar por el dueño" (RN-30, RB-18).
  3. ~~*Marca nueva parecida a una existente* ("Randap" y Roundup)~~: **hecho el 18/12**, en labores y compras. Si la búsqueda no encuentra nada, compara las consonantes (mínimo 4, misma inicial, y la palabra que nombra la marca) y pregunta antes de crear uno nuevo (con los alias del 18/12, "randap" lista el Roundup líquido, Glifosato 66%, y el granulado, 79%). La consulta de stock y el buscador del panel siguen igual.
- **Revisar los alias del catálogo (pedido del 15/12).** "glifo" ofrecía también Glufosinato porque "glufo" se parece por las letras (ya corregido: si lo dicho es el comienzo de un nombre o alias, solo esos). **Hecho el 18/12:** se compararon todos los alias; se sacaron "cleto", "flumi", "imazeta" y "fosfato", que elegían solos entre dos productos, y "Roundup" a secas pasó al Glifosato 66%, líquido (migración `20261218160000_alias_ambiguos.sql`). Los mismos cambios van en la planilla de Google, que es de donde sale el CSV. Falta: (a) confirmar la concentración del Roundup líquido que se usa; (b) decidir si elegir un producto de la lista enseña ese alias al establecimiento (hoy no: la elección no guarda nada) y (c) quién puede agregar o borrar alias desde el panel.

- ~~**Distancia entre surcos en la siembra (pedido del 17/12, piloto 1)**~~: **hecho el 18/12** en `backend/distancia-surcos` (de 15 a 100 cm; en el panel, botones con las más comunes). La migración `20261218140000_distancia_surcos.sql` está aplicada en la nube y el texto ya está en el Google Doc (18/12). Pedido original: dato opcional en cm (por ejemplo 52 o 38), solo en siembra. El bot lo anota si se dice en el audio y lo muestra en la confirmación; no lo pregunta. En el panel, campo opcional en el formulario de siembra (estilo a consultar). No cambia costos ni stock. Necesita migración nueva, operación, bot, panel y tests, y sumarlo al Documento de Diseño.

## Para después (decidido el 12/12)
- Migrar el backend a Fly.io (región `gru`, unos US$ 3,50 a 6 por mes): cuando se prueben el bot y los audios.
- Panel funcional y publicado: cuando se integre el bot y se prueben los audios.
- Consultas del bot más allá de la lluvia (RB-17): ver "Siguientes tareas".
- Seguridad: token y clave expuestos en el chat, no se rotan por ahora (decisión del equipo).
- Alta de los clientes del piloto (hasta 5): desde el 18/12, con código de invitación (arriba). Antes, por SQL, con las funciones `app.crear_usuario`, `app.crear_establecimiento` y `app.invitar_encargado`.

## Temporales: resuelto (17/12/2026)

- **16/12/2026:** se sacó del panel el "Pago por día de temporales" de Valores de referencia.
- **17/12/2026, decisión del equipo:** sin temporales. La carpida manual se costea por ha (precio de referencia vigente a su fecha o costo dicho, sin exigir "contratada"); "otra", solo con el costo dicho; ya no se carga personal propio. Las labores viejas conservan su detalle y su costo (RN-10). El pago por día de referencia que había en la nube (uno, de La Victoria) queda archivado. Al 17/12 no había carpidas ni labores "otra" cargadas en la nube.
- **Hecho en `backend/carpida-por-ha`:** base (migración `20261217120000_carpida_por_ha.sql`), operaciones, API, bot y contrato (`docs/api-panel.md`, "Decidido (17/12/2026)"). **Panel hecho el 17/12/2026 en `frontend/carpida-por-ha`** (formulario de labor sin temporales ni personal propio, la carpida con su costo opcional o el precio por ha, "otra" con su costo, precio por ha de la carpida en Valores, la simulada con el contrato nuevo; las labores viejas siguen mostrando sus temporales, solo para leer). Falta: pasar al Google Doc el texto de `docs/decisiones-17-12.md` y cargar el precio por ha de la carpida en La Victoria.

## Gastos en el panel (15/12/2026)
Hecho en `frontend/gastos`: Más › Gastos (año agrícola del establecimiento, con gasoil y desmonte sumados), campaña de un grano (`/gastos/campana/:cultivo/:año`), gasto por período (`/gastos/periodo`), y en el detalle de un lote el costo por ha de cada labor y lo que falta cargar. Solo para quien ve costos (RB-18). Queda sin atajo desde Inicio: se decidió dejarlo solo en Más.
