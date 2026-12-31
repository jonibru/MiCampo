# Backend

API, operaciones del sistema y bot (Python, FastAPI).

## Estructura

- `micampo/operaciones/`: las operaciones del sistema (lluvias, labores, compras, combustible, desmontes, silobolsas, usos de stock, órdenes para el plaguero, ventana para pulverizar, productos, gastos, historial). Las usan el bot y el panel, con las mismas validaciones. Cada una corre dentro de una transacción con contexto (`micampo/db.py`).
- `micampo/pronostico.py`: el pronóstico por hora y por día (WeatherAPI.com), detrás de una interfaz. Ver "Pronóstico".
- `micampo/bot/`: el bot. `whatsapp.py` es el adaptador de canal (firma del webhook, mensajes y respuestas); `modelo.py` es la interfaz del modelo de lenguaje y de la transcripción, y `modelo_claude.py` la implementación con Claude Sonnet 5.5 (se puede volver a Haiku con `MICAMPO_MODELO`); `prompts.py` son los prompts y esquemas fijos (si cambiás uno, subí `VERSION_PROMPT`); `cargas/` tiene un módulo por tipo de carga; `worker.py` es el flujo fijo.
- `micampo/api.py`: webhook de WhatsApp, API del panel, `/salud` y el worker en el mismo servicio.
- `micampo/panel/`: API del panel (`/api/...`). El contrato está en `docs/api-panel.md`. `auth.py` verifica el token de Supabase Auth; `sesion.py` obtiene usuario, establecimiento y rol y abre la transacción con origen `panel`; `rutas.py` son los endpoints, sobre las mismas operaciones que el bot.
  Las cargas del panel respetan el encabezado `Idempotency-Key` (`idempotencia.py`, tabla `clave_idempotencia`): si el panel reintenta con la misma clave dentro de las 72 horas, recibe la misma respuesta y no se carga dos veces. El worker borra las claves vencidas.
- `micampo/lector/`: lee fotos y PDF de facturas. No importa nada del resto, para poder llevarlo a otro proyecto (ver "Facturas por foto o PDF").
- `tests/db/`: tests de la base. `tests/operaciones/`, `tests/bot/`, `tests/api/`: tests contra la misma base descartable. `tests/unit/`: tests sin base.

## Cómo funciona el bot

1. El webhook verifica la firma de Meta, encola el mensaje (`app.encolar_mensaje`, que no repite un mismo id) y responde 200.
2. El worker toma un mensaje por persona por vez (`app.tomar_mensaje`). El modelo clasifica (carga, consulta u otra cosa) y extrae los datos en un esquema fijo; el modelo nunca escribe en la base.
3. El sistema revisa el borrador con reglas fijas, pregunta lo que falta y pide confirmación con Sí, Corregir o Cancelar.
4. Con el "Sí", la carga se ejecuta en una sola transacción, unida al mensaje (`mensaje_id`). Cada paso queda en `evento_bot`.

**Varias personas a la vez (22/12/2026).** El worker atiende hasta 4 mensajes en paralelo (`HILOS` en `micampo/bot/worker.py`), en hilos del mismo proceso, para que nadie espere a que el bot termine con otro. Los de una misma persona siguen de a uno y en orden: lo cuida la base (RB-22). Los "Sí" de un mismo establecimiento se ejecutan de a uno (`_tomar_turno`): si no, dos personas que confirman los mismos lotes en distinto orden se trabarían entre sí. Cada hilo usa una conexión; el máximo está en `crear_pool` (8, con lugar para el panel). Tests: `tests/bot/test_varias_personas.py`.

**Responder antes (23/12/2026, RNF-07).** Dentro de un mensaje hay trabajo que corre a la vez, sin usar más conexiones a la base:

- **Las dos llamadas al modelo.** Si las palabras del mensaje dan una pista ("sembramos", "compré", una pregunta), la lectura de los datos se pide junto con la clasificación (`micampo/bot/adelanto.py`). Se usa solo si es exactamente la llamada que correspondía (mismo tipo y mismo texto): el resultado no cambia. Si no, se descarta y su costo se suma al del mensaje. En el log queda "se usó lo adelantado" o "se descartó lo adelantado".
- **Varias cargas en un mensaje** se leen todas juntas, de a 4 como mucho.
- **El audio** se guarda en Storage mientras se responde, y se baja con el enlace que ya trae el webhook. Si ese enlace no sirve, se baja como antes y queda un aviso en el log.
- **"escribiendo…"** sale en paralelo, y la respuesta siempre después. Al pedir un PDF, el archivo se va subiendo mientras tanto.

En el log, "respondido en" es lo que esperó la persona desde que el worker tomó el mensaje, y cuánto de eso fue mandar la respuesta. "procesado en" incluye además lo que termina después de responder, como guardar el audio.

Tests: `tests/bot/test_adelanto_bot.py`, `tests/bot/test_transcripcion_bot.py`, `tests/bot/test_ordenes_bot.py` y `tests/unit/test_whatsapp.py`.

Las fechas ("ayer", "el martes") las resuelve `micampo/fechas.py` con reglas fijas, contra el día en que se mandó el mensaje. Si no se dice el día, vale ese día. Los plazos de una pregunta (RB-22) están en `PLAZO_CARGA` (recordatorio a los 30 minutos, vence a las 3 horas) y `PLAZO_CAMBIO` (anular o corregir algo ya cargado: a los 10 y a los 30), en `bot/worker.py`. El worker busca cada minuto lo que toca recordar (`app.tomar_recordatorio`) y lo manda una sola vez. Un mensaje que el bot toma más de 30 minutos después de enviado (por ejemplo, un reintento de Meta con el servicio dormido) no se procesa ni se contesta: queda como `rechazado` con el motivo (decisión del 8/12/2026). No cuenta para los que quedaron en espera de otra carga: esos llegaron a tiempo. Un mensaje que quedó trabado procesándose vuelve a la cola a los 10 minutos.

El bot carga, por texto o audio, lluvias, labores, cargas de gasoil, compras de insumos, silobolsas, usos de stock y órdenes para el plaguero (`micampo/bot/cargas/`), y responde consultas de lluvias, stock, gasoil, silobolsas, historial, gasto y listas (`micampo/bot/consulta*.py`): el modelo elige la consulta y sus parámetros de un conjunto fijo; los números los calcula el sistema. Qué entiende, en detalle, está en `docs/guia-bot.md`.

- **Labores** (`cargas/labor.py`): usan `preparar_labor` y `revisar_labor`, las mismas del panel. Antes del Sí la labor se carga en un punto de guardado y se deshace, así la confirmación muestra lo que va a quedar (insumos con dosis y total, ciclo, costo para quien lo ve) y los avisos. Lo que la base rechaza vuelve como pregunta: ha de más, ciclo cerrado (solo el dueño lo reabre) y siembra con otro cultivo abierto ("¿terminaste de cosechar?": con el Sí se cierra el lote en la fecha de la siembra, en la misma transacción).
- **Lote, cultivo y productos** se dicen por nombre y se buscan con reglas fijas, solo en el establecimiento (los productos, también en el catálogo, con `app.buscar_productos`). Si hay varios posibles, va una lista numerada y se responde con el número (RB-26). Un producto del catálogo se agrega al cargar (RB-19); uno que no está en ningún lado se crea en la misma carga, sin precio, pendiente para el dueño (RB-28), salvo que haya uno con las mismas consonantes («randap», Roundup; `buscar_por_consonantes`): ahí primero se pregunta si es ese. La categoría y la unidad salen de lo dicho o se preguntan, y una semilla toma el cultivo de la siembra y el peso por bolsa típico de ese cultivo en el catálogo, sin preguntarlo (decisión del 6/12/2026).
- **Compras de insumos** (`cargas/compra.py`, RF-04, RF-05, HU-13): `preparar_compra`, `revisar_compra` y `cargar_compra` (`operaciones/compras.py`), las mismas del panel. Suman stock y fijan el **precio de referencia** (decisión del 13/12/2026, `docs/decisiones-para-el-google-doc.md`): con precio, el de referencia pasa a ser ese y la confirmación lo avisa («pasa de US$ 4 a US$ 4,5»); sin precio, se valúa al de referencia y la confirmación dice cuál, para corregirlo antes del Sí. El precio es opcional y no se pregunta. El cambio manual se hace desde el panel (`POST /api/productos/{id}/precio`). Va por unidad o total, en dólares salvo que se digan pesos (tipo de cambio actual, RN-16). Los productos se resuelven como en las labores (`cargas/productos.py`, RB-19, RB-26, RB-28); una semilla nueva pregunta el cultivo si no se dijo. Un precio 5 veces fuera del de referencia se avisa antes del Sí (RB-29); al encargado sin costos, sin la referencia. También silobolsas vacías, repuestos y otras cosas (26/12/2026): un producto nuevo de "otro" pregunta si va en litros, kilos, unidades o metros, y un repuesto, su modelo (y el rodado de una cubierta). Comprar lo que ya está (sin distinguir mayúsculas, tildes ni singular o plural) se suma a ese; lo parecido no se toma solo.
- **Gasoil** (`cargas/combustible.py`): `preparar_combustible` y `cargar_combustible`. Cada carga es `compra`, `entrega` o `compra_entregada` (decisión del 23/12/2026); si no queda claro se pregunta con botones. `saldo_combustible` calcula lo que queda a favor (lo comprado menos lo traído, nunca guardado) y la confirmación lo dice, también si trajeron de más (RN-32). El precio va solo en la compra: es opcional, en pesos salvo que se diga dólares, y no suma a los costos.
- **Usos** (`cargas/uso.py`, 26/12/2026): `preparar_uso` y `cargar_uso` (`operaciones/usos.py`), las mismas del panel. Sacan del stock silobolsas, repuestos y otros con un `movimiento_stock` (`uso_repuesto` o `uso`); no crean productos y ante la duda preguntan cuál.
- **Silobolsas** (`cargas/silobolsa.py`): `preparar_silobolsa` y `cargar_silobolsa`. Cada una es un registro propio; sus kilos van en `movimiento_grano`. Si el nombre propuesto se ocupa antes del "Sí", se vuelve a mostrar con el que sigue.
- **Órdenes para el plaguero** (`cargas/orden.py`, 23/12/2026): `preparar_orden` y `cargar_orden` (`operaciones/ordenes.py`). No mueven stock ni costos, así que se guardan sin el "Sí". Las cuentas de cada tachada están en `operaciones/tachadas.py` (con fracciones exactas; el panel tiene la misma cuenta y los dos se prueban con `tests/unit/casos_tachadas.json`) y no se guardan. El PDF lo arma `operaciones/orden_pdf.py` con `fpdf2` y la letra del panel (`micampo/fuentes/`), en memoria. "Hecho" arma la labor con los datos de la orden (`Labor.de_una_orden`) y la carga con el "Sí"; `labor.orden_id` dice de qué orden salió, y la orden está hecha mientras esa labor siga vigente.
- **La orden de una aplicación** (26/12/2026): el clasificador separa lo ya hecho (`labor`), lo que no se sabe (`aplicacion`, que se lee como una labor y pregunta el "momento") y la orden pedida (`orden`). "Haceme la orden" se reconoce con reglas fijas (`pide_orden`) y toma los datos de la aplicación que se está confirmando o de la recién cargada. Una labor ya cargada recibe su orden una sola vez (`poner_a_labor`, migración `20261226180000_orden_de_una_labor.sql`, que va antes que el código).
- **Aviso de compra** (`worker.py`): después de cargar una labor, si un producto pasó de 0 o más a negativo, pregunta si se carga la compra. El "Sí" abre el borrador de compra con el producto puesto.
- **Permisos (RB-18):** a quien no ve costos no se le muestra nada calculado (costo de la labor, total en US$, precios de la lista). Los importes que la persona dijo (costo de un servicio, precio del gasoil) se le repiten igual, para que pueda corregir uno mal entendido (decisión del 6/12/2026).
- Lo que se contesta a una pregunta puntual (un número, una fecha, "sí", el número de una lista, "todo" para las ha de todo el lote) lo toma el sistema sin pasar por el modelo.
- Si una respuesta trae una duda («mm no sé, revisar, 1», `textos.duda`, reglas fijas), se toma igual y la confirmación lo avisa. Una corrección en la confirmación saca el aviso.
- **Deshacer** (`deshacer.py`, RB-10, HU-03): "deshacer", "deshacé la última", "borrá la última carga" y variantes se reconocen con reglas fijas. Se busca la última carga que la persona confirmó por el bot en ese establecimiento, se muestra y, con el Sí, se anula con la misma operación del panel (`anular_*`), que revierte stock y costos y deja registro. Antes de preguntar se prueba la anulación y se descarta, así no se ofrece lo que la base no deja anular (un ciclo cerrado). Si la última ya está anulada, se avisa y no se pasa a la anterior. Con una carga esperando confirmación, no se adivina: se pide responder Cancelar primero.

### Interruptor y límite diario (RB-12, HU-10)

Antes de procesar cada mensaje, la base decide si sigue (`app.controlar_mensaje`):

- **Bot apagado:** el mensaje queda guardado como rechazado (`frenado_por = 'pausa'`), sin modelo y sin cargar nada. Cada teléfono recibe el aviso de pausa una sola vez por apagada.
- **Límite:** 150 mensajes por persona por día de Argentina (por la hora de envío, en todos sus establecimientos). El 151 recibe "llegaste al límite de hoy", sin modelo; los siguientes quedan rechazados sin respuesta. Los mensajes frenados por la pausa no cuentan.

Para apagarlo o prenderlo sin desplegar, el administrador corre en el editor SQL de Supabase (cada cambio queda como una fila nueva de `interruptor_bot`, auditada):

```sql
select app.cambiar_interruptor_bot(false, 'motivo de la pausa');   -- apagar
select app.cambiar_interruptor_bot(true);                          -- prender
select app.bot_encendido();                                        -- ver cómo está
```

Desde el backend, solo un usuario con `es_administrador` puede llamar a `app.cambiar_interruptor_bot`.

### Errores de los servicios externos

Los errores de WhatsApp (al responder y al bajar un audio), del modelo, de la transcripción y del guardado del audio quedan en la base, para revisarlos sin entrar al servidor (`micampo/bot/errores.py`, migración `20261217130000_registro_errores.sql`):

- **Atados a un mensaje:** paso `error` de `evento_bot`, con `{"servicio", "estado", "mensaje"}`. `servicio` es `whatsapp`, `descarga_audio`, `descarga_documento`, `almacen`, `transcripcion`, `modelo` o `interno`; `estado` es el HTTP, si lo hubo; `mensaje` es una línea corta. Llevan el establecimiento del mensaje, con las mismas reglas de acceso que el resto de la línea de tiempo (el dueño y quien mandó el mensaje). Los de un número desconocido quedan sin establecimiento y solo se ven por SQL.
- **Sin mensaje:** firma inválida o cuerpo roto en el webhook, fallas al encolar y fallas del bucle del worker van a `error_sistema`, una fila por día, servicio y motivo, con la cantidad (`veces`). Solo se ve por SQL.

Nunca se guardan tokens, claves, encabezados ni cuerpos: de los clientes de Mi Campo va su motivo corto; de cualquier otra excepción, solo el tipo. Cada error se guarda en una transacción propia, así queda aunque la carga se revierta, y si guardarlo falla, el bot sigue (queda en el log).

Para ver los errores de los últimos 7 días, en el editor SQL de Supabase:

```sql
-- Errores de los mensajes del bot
select e.creado_en at time zone 'America/Argentina/Buenos_Aires' as hora,
       es.nombre as establecimiento,
       e.detalle ->> 'servicio' as servicio,
       e.detalle ->> 'estado' as http,
       coalesce(e.detalle ->> 'mensaje', e.detalle::text) as mensaje,
       m.estado as estado_mensaje, e.mensaje_id
from evento_bot e
join mensaje_bot m on m.id = e.mensaje_id
left join establecimiento es on es.id = e.establecimiento_id
where e.paso = 'error' and e.creado_en > now() - interval '7 days'
order by e.creado_en desc;

-- Errores sin mensaje (webhook, bucle del worker)
select dia, servicio, motivo, estado_http, veces,
       primero_en at time zone 'America/Argentina/Buenos_Aires' as primero,
       ultimo_en at time zone 'America/Argentina/Buenos_Aires' as ultimo
from error_sistema
where dia > current_date - 7
order by ultimo_en desc;
```

Los pasos `error` anteriores al 17/12/2026 tienen otro formato (`{"audio": ...}`, `{"envio": ...}`, `{"error": ...}`): por eso el `coalesce`. También son pasos `error` una carga vencida sin respuesta y un "deshacer" rechazado, que no son de un servicio externo y no llevan `servicio`.

## Audios del bot (RB-03)

Cada audio que llega de un número registrado se baja de WhatsApp y se guarda en la carpeta privada `audios-whatsapp` de Supabase Storage, como `<establecimiento>/<año>/<mes>/<id del mensaje>.ogg` (`micampo/bot/audios.py`). La ruta queda en `mensaje_bot.ruta_audio` y el paso `audio_descargado` en la línea de tiempo (después de la respuesta: se guarda mientras el bot contesta). Si no se puede guardar, queda un paso `error` y el mensaje sigue igual: la persona no espera por eso. Los audios no se reemplazan ni se borran.

**Sin la clave secreta de Supabase.** Esa clave saltea todas las reglas de acceso: con ella el servidor podría leer y cambiar todo, de todos los establecimientos. El bot entra a Storage como un **usuario técnico** que solo puede subir y leer en esa carpeta (migración `20261208120000_audios_bot.sql`, tests en `tests/db/test_audios_storage.py`). Ese usuario no tiene usuario de Mi Campo, así que el panel lo rechaza, y no tiene permisos sobre ninguna tabla.

Para activarlo, una vez por entorno:

1. Aplicar la migración `20261208120000_audios_bot.sql`.
2. En Supabase: **Authentication → Users → Add user → Create new user**. Un email que no sea de nadie (por ejemplo `bot-audios@micampo.app`; no se le manda ningún correo), una contraseña larga generada al azar, y tildar **Auto Confirm User**.
3. En el **SQL Editor**, marcarlo como usuario técnico (solo un administrador del proyecto puede cambiar `app_metadata`):

```sql
update auth.users
set raw_app_meta_data = raw_app_meta_data || '{"micampo": "bot_audios"}'
where email = 'bot-audios@micampo.app';
```

4. En Northflank (o en `.env`): `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (en Supabase, **Settings → API Keys**, la que empieza con `sb_publishable_`), `BOT_AUDIOS_EMAIL` y `BOT_AUDIOS_PASSWORD`. Sin alguna de las cuatro, el servicio arranca igual, avisa en el log y no guarda audios.
5. Para probar: mandar un audio al bot. En la línea de tiempo del mensaje tiene que aparecer `audio_descargado`, y el archivo en Storage.

Si la contraseña se filtra, alcanza con cambiarla en Supabase y en Northflank: lo más que permite es subir o escuchar audios de esa carpeta.

### Transcripción (RB-04)

Con `ELEVENLABS_API_KEY` en el entorno (Northflank o `.env`, nunca en el código), cada audio se baja una vez, se guarda y se transcribe con ElevenLabs Scribe v3 (`micampo/bot/transcripcion_elevenlabs.py`, detrás de la interfaz `Transcriptor` de `micampo/bot/modelo.py`). Se le pasan como palabras clave los nombres de los campos, lotes y productos del establecimiento. La transcripción queda en `mensaje_bot.transcripcion`, el paso `transcripto` en la línea de tiempo (con el texto y el costo) y el mensaje sigue el mismo camino que un texto, también para responder "Sí" por audio. El costo de la transcripción se suma al del mensaje (`costo_usd`) y `version_modelos` lleva los dos modelos. Un audio que vuelve a la cola usa la transcripción guardada: no se paga dos veces. Sin la clave, el bot sigue contestando que todavía no escucha audios.

**Audios largos o pesados.** Un audio de más de 3 minutos (`DURACION_MAXIMA_AUDIO` en `micampo/bot/worker.py`) se guarda pero no se transcribe: el mensaje queda `rechazado` y el bot pide que se mande en partes (`textos.AUDIO_LARGO`). La duración se lee de los encabezados del .ogg, sin decodificarlo (`micampo/bot/duracion_audio.py`); si no se puede leer (otro formato), el audio sigue. Un archivo de más de 25 MB (`TAMANO_MAXIMO_AUDIO`, igual que la carpeta de audios) ni se baja entero.

Test real opcional: `ELEVENLABS_API_KEY=... ELEVENLABS_AUDIO_PRUEBA=ruta/a/un/audio.ogg pytest tests/unit/test_transcripcion_elevenlabs.py`. Sin las dos variables, se saltea.

## Facturas por foto o PDF

Una foto (JPG, PNG o WebP) o un PDF que llega de un número registrado se lee y, si es una factura de compra, arma el mismo borrador que una compra dicha con palabras (28/12/2026). `_documento` en `micampo/bot/worker.py`:

1. Se baja y se guarda en la carpeta privada `documentos-whatsapp` (migración `20261228232414_documentos_bot.sql`), con el mismo usuario técnico y las mismas variables que los audios. La ruta queda en `mensaje_bot.ruta_audio`.
2. `micampo/lector/` controla el archivo (hasta 20 MB y 10 páginas), busca el QR de ARCA y le pide los datos a Claude en un esquema fijo. Lo que trae el QR (CUIT, número, fecha, total, CAE) reemplaza a lo que leyó el modelo.
3. `lector/controles.py` revisa el CUIT, que los productos sumen el neto, que el neto más los impuestos dé el total y que cada renglón cierre. Lo que no cierra va como aviso en la confirmación: no frena la carga.
4. `cargas/factura.py` lo pasa a la forma de una compra: 10 bidones de 20 l son 200 l, y el precio es el importe del renglón. Una factura en pesos que se paga en dólares va en dólares al cambio del papel, si la cuenta cierra; si no, queda en pesos y avisa. Si la factura no dice cuánto trae cada envase, se pregunta. Fletes, servicios y combustible quedan afuera, con aviso; si la factura es solo de combustible, contesta un mensaje con los litros leídos. Al preguntar el cultivo de una semilla muestra los de la lista, numerados; un cultivo que no está en la lista no se saca del nombre del producto. Un video u otro archivo que no se lee recibe el pedido de una foto o un PDF.
5. Con el "Sí" se carga la compra con `comprobante` y `proveedor_cuit`. Si ya había una vigente con los dos iguales, la confirmación lo avisa.
6. Si se pasó de pesos a dólares, la compra guarda además el total del papel en pesos, el cambio y su fuente (`monto_original_ars`, `tipo_cambio_original` y `tipo_cambio_original_fuente`; RN-01). Es un dato para mostrar: no entra en ninguna cuenta. `tipo_cambio` y `monto_ars` siguen siendo solo de las compras en pesos, donde el cambio es el del sistema. Al corregir la compra desde el bot, el dato pasa a la nueva.

El QR no está firmado: sirve para leer sin errores, no prueba que la factura sea auténtica. Lo leído queda en el paso `documento_leido` de `evento_bot`. Si se cambian las instrucciones o el esquema (`lector/formato.py`), subir su `VERSION`.

**Medir con facturas reales.** `herramientas/probar_facturas.py` lee las de una carpeta `facturas_prueba/` (está en `.gitignore`) y sus subcarpetas, y compara con lo revisado a mano. No toca la base; cada factura es una llamada paga. Las opciones están al principio del archivo.

## Pronóstico (RF-46, RF-35)

`micampo/pronostico.py` lo pide a [WeatherAPI.com](https://www.weatherapi.com/docs/). Lo usan `GET /api/campos/{id}/pronostico`, `GET /api/puntos-lluvia/{id}/pronostico` (los dos, por día y cada 3 horas), la ventana para pulverizar de una orden y la del bot.

| Variable | Qué es |
|---|---|
| `WEATHERAPI_KEY` | La clave. Solo en Northflank o en `backend/.env`. Sin ella el servicio arranca igual, y el panel y el bot dicen que no hay pronóstico |
| `PRONOSTICO_MINUTOS` | Cada cuánto se vuelve a pedir: de 30 a 60. Fuera de rango toma el más cercano; vacía o mal escrita, 60 |

- **Un pedido por zona:** el punto se redondea a un decimal (unos 10 km), así los campos cercanos comparten el pedido. Dos campos cercanos pueden caer en cuadros distintos y gastar dos. A WeatherAPI no va nada más que ese punto.
- **Fallas:** espera 5 segundos. Reintenta una sola vez ante 429 o 5xx, según `Retry-After` (hasta 5 segundos). Los otros 4xx, la espera agotada y la red caída no se reintentan. Después de una falla ese punto espera 1 minuto; con 401 o 403 (clave mala o cupo agotado) se frenan todos 15 minutos y queda un error en el registro.
- **Dato viejo:** el pronóstico de un campo muestra el último de menos de 24 horas, marcado como desactualizado. Más viejo no se puede: lo prohíben los términos. La ventana para pulverizar no usa datos vencidos.
- **La clave va en la dirección del pedido** (WeatherAPI solo documenta esa forma): nunca registrar la dirección ni la excepción completa. El registro dice solo el estado HTTP y el código de WeatherAPI. El panel no la recibe: siempre pide a nuestro backend.
- **Límite por usuario:** 60 consultas por hora en el panel, entre el pronóstico de los campos, el de las zonas y la ventana de las órdenes, salgan o no de la caché. En el bot vale el límite de mensajes por día. El cupo de WeatherAPI es uno solo para todos.
- **Tope del día:** hasta 3.000 pedidos a WeatherAPI entre todos (`MAXIMO_POR_DIA`), contando los reintentos: 31 días así entran en el plan gratuito. Al llegar no se pide más hasta la medianoche de la Argentina: sirve lo que está en la caché, después el dato viejo de menos de 24 horas y, si no hay, dice que no está disponible. Queda un error en el registro. La cuenta vive en la memoria del proceso: vuelve a cero al publicar.

**Para publicarlo, en este orden:**

1. Aplicar en Supabase la migración `20261229230000_ubicacion_de_campos.sql`. Solo agrega dos columnas que pueden ir vacías: el código anterior sigue andando con ella.
2. Cargar `WEATHERAPI_KEY` en Northflank. Puede ir después: hasta entonces dice que no hay pronóstico.
3. Recién ahí, el merge a `main`. **Con el código antes que la migración se rompen todas las pantallas que listan campos, y el bot**, porque leen `campo.latitud`. Para volver atrás alcanza con volver el código: las columnas pueden quedar.

**Comprobado con la clave real (30/12/2026),** en 34 puntos de Salta, Jujuy, Formosa, Chaco, Tucumán, Santiago del Estero, Catamarca, Corrientes, Misiones, Santa Fe, Córdoba, Entre Ríos, Buenos Aires y La Pampa: vienen los 3 días con todas las horas y sin datos vacíos, la zona horaria y el sol son los del lugar, y una clave mala da 401 (2006) y frena los pedidos.

- **La lluvia de cada hora:** comparada con otros dos modelos, coincide más con la de antes de esa hora que con la de después, pero no alcanza para asegurarlo. Además, cerca de la mitad de las horas con lluvia parecen repartidas entre datos de cada 3 horas. Por eso la ventana sigue mirando las dos: puede perder una hora buena, pero no recomendar una con lluvia anotada.
- **El viento por hora:** la documentación lo llama "máximo" y no se pudo confirmar. Si lo es, el mínimo de 5 km/h se cumple más fácil que en el lote.
- **Falta** ver que siga andando cuando la cuenta pase de la prueba al plan gratuito.

**Plan gratuito** (leído el 30/12/2026 en [precios](https://www.weatherapi.com/pricing.aspx) y [términos](https://www.weatherapi.com/terms.aspx)): 100.000 llamadas por mes, 10 por segundo, 3 días de pronóstico, uso comercial permitido y sin garantía de disponibilidad. Una cuenta nueva empieza con 7 días de un plan pago: hay que volver a probar cuando pase al gratuito. Al agotar el cupo contesta 403 (código 2007) hasta el día 1 a las 0 h UTC, que son las 21 h del último día del mes en la Argentina; si se pasa de 10 por segundo, 429, que no gasta cupo. Una clave sirve para una sola aplicación.

**Atribución:** donde se muestre un dato van a la vista "WeatherAPI.com" con enlace y el aviso de que puede fallar (`FUENTE` y `AVISO`). El bot los dice en el texto.

**Precisión y cobertura:** el código no depende de ninguna lista de provincias: sirve cualquier punto de la Argentina. WeatherAPI dice cubrir todos los países, con datos de los modelos ECMWF y GFS que renueva cada 4 a 6 horas. No publica la resolución ni cuánto acierta en la Argentina, y su radar cubre solo Estados Unidos y Europa. No está medido. Para tener en cuenta:

- Las tormentas de verano son chicas y cortas: puede llover en un lote y no en el de al lado. La probabilidad dice más que los milímetros.
- Cerca de los cerros (Salta, Jujuy, Tucumán) el viento, la lluvia y la temperatura cambian mucho en pocos kilómetros, y el punto se corre hasta unos 7 km al redondear. En la llanura (Chaco, Santiago del Estero, Santa Fe, Córdoba, Entre Ríos, Buenos Aires, La Pampa) ese corrimiento pesa menos.
- El Delta T se calcula con la presión del nivel del mar. El real es mayor en altura: de 0,2 a 0,4 a 1.000 m y de 0,2 a 0,6 a 1.500 m. Importa solo cerca de los límites de 8 y 10.
- Cerca de la frontera el punto redondeado puede caer del otro lado, con la hora de ese país (Bernardo de Irigoyen, en Misiones, cae en Brasil). El pronóstico sirve igual: las horas se leen de `time_epoch`, no del texto.
- Antes de confiar conviene comparar unas semanas de pronóstico con las lluvias cargadas.

**Si crece:** cada zona gasta como mucho 24 llamadas por día con 60 minutos (48 con 30), y solo si alguien mira. Aun con consultas a toda hora entran unas 138 zonas en el cupo (69 con 30 minutos); con 2 o 3 pedidos por zona por día, más de 1.000. Lo que se recuerda vive en la memoria del proceso: se pierde al publicar y, con varias instancias, cada una pediría por su lado. En ese caso hay que pasarlo a la base o a una caché compartida, igual que los límites de pedidos. El plan siguiente (Starter) costaba US$ 7 por mes, con 3 millones de llamadas, 20 por segundo y 7 días. Las señales para pasar son el error "WeatherAPI rechaza la cuenta" con código 2007 en el registro, o "se llegó al tope del día". Con otro plan hay que subir `MAXIMO_POR_DIA`.

## Correr el servicio

Con las variables de `.env` (ver `Config` en `micampo/config.py`): `DATABASE_URL`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` y `ANTHROPIC_API_KEY`. Para crear cuentas: `SUPABASE_SECRET_KEY` y `BOT_TELEFONO` (ver "Crear cuentas"). Opcionales: `WHATSAPP_API_VERSION` (por defecto `v23.0`) `BOT_WORKER=0` para levantar la API sin el worker, y `WEATHERAPI_KEY` y `PRONOSTICO_MINUTOS` (ver "Pronóstico"). Hay una plantilla en `backend/.env.example`.

Para el panel: `SUPABASE_URL` (la del proyecto; con ella se verifican los tokens contra su JWKS), `SUPABASE_JWT_SECRET` solo si el proyecto todavía firma los tokens con el secreto compartido (HS256), y `PANEL_ORIGENES` con las direcciones del panel separadas por coma (por ejemplo `https://panel.micampo.app`), para que el navegador pueda llamar a la API. Sin `SUPABASE_URL` ni `SUPABASE_JWT_SECRET`, todo pedido a `/api` responde 401.

```bash
uvicorn --factory micampo.api:crear_app_desde_entorno
```

La URL del webhook para Meta es `https://<servidor>/webhook/whatsapp`.

### Con Docker

`backend/Dockerfile` arma la imagen del servicio (API, webhook y worker en un solo proceso). No lleva claves: el `.env` queda afuera (`.dockerignore`) y todo entra por variables de entorno. Escucha en el puerto de `PORT` (por defecto 8000).

```bash
cd backend
docker build -t micampo-backend .
docker run --rm -p 8000:8000 --env-file .env micampo-backend
```

Con el Supabase local, en `DATABASE_URL` el host es `host.docker.internal` en lugar de `127.0.0.1`. La imagen corre un solo proceso a propósito: el worker del bot vive adentro, y dos procesos serían dos workers.

### Desplegar en Northflank (RNF-08, RNF-21)

El backend va en Northflank, región South America - East (São Paulo), al lado de la base: un servicio con una sola instancia siempre prendida. Se configura en su web. La puesta en marcha, el corte y la vuelta atrás: [docs/mudanza-san-pablo.md](../docs/mudanza-san-pablo.md). Hasta hacer el corte, atiende Render: donde esta guía dice Northflank, las claves van también ahí.

- **Variables:** servicio → Environment. La lista completa está en `backend/variables-nube.txt`, sin valores; `tests/unit/test_despliegue.py` controla que pida lo mismo que `render.yaml` y `Config`.
- **Una sola instancia:** el worker del bot vive adentro. Al publicar, la nueva y la anterior pueden convivir unos segundos; no se duplica nada, porque la base reparte cada mensaje a un solo worker (`app.tomar_mensaje`).
- **`/salud` va como chequeo de disponibilidad (readiness), no de vida (liveness):** si la base no responde, el servicio deja de recibir pedidos hasta que vuelva, sin reiniciarse en vano.
- **Apagar el bot sin apagar el panel:** `BOT_WORKER=0`. Los mensajes quedan en la cola.

#### Publicar en Northflank

Cada merge a `main` se publica solo. La acción "Publicar backend" (`.github/workflows/publicar-backend.yml`) le da 2 minutos a Northflank para armarlo por su cuenta; si no lo hizo, se lo pide, y espera hasta 10 minutos a que `/salud` diga ese commit. Si no queda publicado, la acción falla y GitHub manda un correo. Hace falta porque el 23/12/2026 un merge no llegó a Northflank, con el armado automático prendido, y el panel nuevo quedó hablándole al backend viejo.

- **Qué versión corre:** `curl.exe https://DIRECCION/salud` contesta `{"ok":true,"version":"<commit>"}`. En la compu de cada uno, `version` va en `null`.
- **`NORTHFLANK_TOKEN`:** el secret de GitHub con el que la acción pide el armado (Settings → Secrets and variables → Actions). Es un token de la API de Northflank que solo necesita leer y actualizar servicios (Project → Services → General → Read y Update). Sin él, la acción solo controla y avisa.

### Render (respaldo, RNF-21)

Después del corte queda unos días como respaldo, con `BOT_WORKER` en `0`.

El servicio está descripto en `render.yaml`, en la raíz del repo (plan free, despliega la rama `main` y usa `/salud` como chequeo). Para crearlo, una sola vez:

1. En Render: New → Blueprint → elegir el repo. Render lee `render.yaml`.
2. Cargar las variables que piden valor (`sync: false`): `DATABASE_URL`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `ANTHROPIC_API_KEY`, `SUPABASE_URL` y `PANEL_ORIGENES`.
   - `DATABASE_URL`: la del **pooler de Supabase en modo sesión** (puerto 5432), con el usuario `micampo_app.<id-del-proyecto>` (ver "Rol del backend en la nube"). La conexión directa de Supabase es solo IPv6 y Render no la alcanza. Nunca el usuario `postgres` ni la clave de servicio.
   - `WHATSAPP_TOKEN`: el permanente, de un usuario del sistema de Business Manager. El temporal vence a las 24 horas.
3. Cuando el servicio queda en verde, en Meta → Casos de uso → WhatsApp → Configuración: URL de devolución de llamada `https://<servicio>.onrender.com/webhook/whatsapp` y el mismo token de verificación que `WHATSAPP_VERIFY_TOKEN`.

Cada merge a `main` vuelve a desplegar solo. `render.yaml` tiene que declarar toda variable obligatoria de `Config`: `tests/unit/test_despliegue.py` lo controla.

**Plan free:** el servicio se duerme tras unos 15 minutos sin pedidos y tarda alrededor de un minuto en despertar. El primer mensaje después de un rato puede tardar más en responderse: Meta reintenta el webhook y la cola no repite un mismo mensaje (RB-02), así que no se pierde ni se duplica. Mientras duerme, el worker tampoco corre (vencimientos de preguntas, mensajes trabados): se ponen al día al despertar.

## Métricas del bot

`herramientas/metricas_bot.py` resume cómo anda el bot (uso, respuestas y costo). Ver las opciones al principio del archivo.

## Comparar servicios de transcripción

`herramientas/comparar_transcripcion.py` manda los mismos audios reales a ElevenLabs Scribe v3 y a OpenAI gpt-transcribe, y mide cuál se equivoca menos (RB-04). No es parte del servicio: no se despliega ni toca la base.

1. Armá la carpeta `audios_prueba/` en la raíz del repo (está en `.gitignore`: los audios no se suben nunca). Por cada audio de WhatsApp (`01.opus`, `02.ogg`...), un `.txt` con el mismo nombre y lo que dice el audio, escrito a mano y con los números en dígitos ("40 mm", "2,5 litros"). Opcional: `palabras_clave.txt` con los lotes, productos y cultivos, uno por línea.
2. En `backend/.env`: `OPENAI_API_KEY` y `ELEVENLABS_API_KEY`.
3. Desde `backend/`:

```bash
python -m herramientas.comparar_transcripcion ../audios_prueba                       # con palabras clave
python -m herramientas.comparar_transcripcion ../audios_prueba --sin-palabras-clave  # para ver cuánto ayudan
```

Muestra, por servicio, el porcentaje de palabras mal transcriptas, cuántas palabras clave dichas en el audio salieron bien, cuántas aparecieron sin haberse dicho (inventadas) y cuánto tardó. El detalle, con el texto de cada servicio, queda en `audios_prueba/resultados.csv`.

## Correr los tests

Los tests del bot usan un modelo y un canal falsos: no llaman a Claude ni a WhatsApp.

Las pruebas de integración necesitan Docker local con contenedores Linux. Pytest arranca su propio Postgres
descartable, crea el login de prueba y aplica `supabase/migrations/` en bases nuevas. Usa la imagen de Postgres
de Supabase por la extensión `http`, sin iniciar los servicios de Supabase. La primera corrida descarga la imagen.

En GitHub Actions, antes de pytest, `tests/preparar_imagen.py` saca esa imagen de la caché; si no está, la baja
por el mismo digest de Docker Hub, ghcr.io o public.ecr.aws, con reintento, y la guarda. Hace falta porque
public.ecr.aws corta las descargas anónimas (`Data limit exceeded`). Al cambiar de imagen se cambia solo `DIGEST`
en `tests/base_prueba.py`: es también la clave de la caché.

Las pruebas corren en el pull request y no se repiten al mergear (a mano: "Run workflow", que corre todo). Solo corre
lo que cambió, según `herramientas/que_correr.py`; un PR a `main` corre todo. Ojo: lo que se sube directo a
`development` sin PR (docs, catálogo CSV) se prueba recién en el PR a `main`, salvo que se corra a mano. Para usar una
compu propia como ejecutor: [docs/ejecutor-propio.md](../docs/ejecutor-propio.md).

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate             # en Windows (en Mac/Linux: source .venv/bin/activate)
pip install -e ".[dev]"
pytest
```

Solo se acepta el puerto que Docker publicó en `127.0.0.1` para esa sesión. Quitá `TEST_ADMIN_URL`, `PGSERVICE`,
`PGHOSTADDR`, `PGHOST` y `PGPORT` del entorno de pytest. Se eliminan las bases y el contenedor incluso si falla
una migración. Para correr solo las pruebas unitarias sin Docker usá `pytest tests/unit`.

Si agregás una tabla y no la protegés con `app.proteger_tabla(...)`, `tests/db/test_contrato.py` falla.

## Crear cuentas (RF-23, RNF-19)

La persona toca **Crear cuenta** en la pantalla de ingreso y crea su cuenta y su establecimiento con un código de invitación. En el piloto entra de inmediato, sin confirmar el correo. El bot queda pendiente hasta verificar el celular desde Inicio. Decisiones en `docs/decisiones-para-el-google-doc.md`.

**Preparar el entorno, una vez:**

1. Aplicar la migración `20261218170000_crear_cuenta.sql`.
2. En Supabase, **Authentication → Sign In / Providers**: apagar **Allow new users to sign up**. Si queda prendido, cualquiera puede crear una cuenta de acceso sin código (no vería datos de nadie, pero ocuparía el email). Esto no afecta a las cuentas que crea el backend.
3. En Supabase, **Settings → API Keys**: crear una clave secreta nueva (`sb_secret_…`) solo para esto, por ejemplo `alta_cuentas`.
4. En Northflank → Environment: `SUPABASE_SECRET_KEY` (esa clave) y `BOT_TELEFONO` (el número del bot con `+` y código de país). Sin la clave el servicio arranca igual y no deja crear cuentas.

**La clave secreta saltea todas las reglas de acceso.** Va solo en las variables de Northflank: nunca en el panel, en el repo, en un chat ni en los logs. La usa solo `micampo/cuentas_auth.py`, para crear la cuenta de acceso y para borrarla si el alta falla. Si se filtra, se borra en Supabase y se crea otra: las claves de los demás servicios no cambian.

**Dar de alta a una persona:**

1. Generar el código. Se muestra una sola vez; en la base queda su hash:

```bash
python -m micampo.invitacion --para "Juan Pérez"            # vence en 7 días
python -m micampo.invitacion --para "Juan Pérez" --dias 2
```

   Escribe con la conexión de administrador (`DATABASE_ADMIN_URL`; por defecto, el Supabase local). La última línea dice en qué base quedó.
2. **Con el número de prueba de Meta, agregar su teléfono a mano:** en Meta for Developers, la app → WhatsApp → Configuración de la API (API Setup) → campo "Para" ("To") → administrar la lista de teléfonos. A la persona le llega un código por WhatsApp y hay que cargarlo ahí. Sin este paso el bot recibe su mensaje pero la respuesta no le llega. **La lista admite 5 teléfonos**; para más hace falta el número propio (anexo del diseño).
3. Mandarle la dirección del panel y el código.
4. Ya adentro, Inicio le muestra un código de 6 números para mandarle al bot desde su WhatsApp. Hasta que lo haga, para el bot es un número desconocido: no toma cargas, no baja audios y no llama al modelo.

**Arreglos a mano** (editor SQL de Supabase, como administrador):

```sql
-- Anular un código que no se usó
update public.invitacion set vence_en = now() where para = 'Juan Pérez' and usada_en is null;

-- Corregir un teléfono mal escrito, antes de activarlo (después, la persona pide un código nuevo en Inicio)
update public.usuario set telefono_whatsapp = '+5493735401122'
where email = 'juan@ejemplo.com' and telefono_por_verificar;
```

**Si algo se corta en el medio** no queda nada a medias: el código se gasta en la misma transacción que crea el usuario, y se confirma recién cuando existe la cuenta de acceso. Si el servidor se apaga justo entre las dos, puede quedar una cuenta de acceso suelta, sin datos; se borra sola cuando la persona reintenta.

## Catálogo base de productos

La lista se mantiene en la planilla de Google "Productos MiCampo" (carpeta del proyecto), pestaña `catalogo_producto`, con listas desplegables y validaciones. Para pasarla a la base:

1. En la planilla, con la pestaña `catalogo_producto` abierta: Archivo → Descargar → Valores separados por comas (.csv).
2. Guardá el archivo como `supabase/catalogo/catalogo_base.csv` (reemplazá el que está) y commitealo.
3. Corré el importador:

```bash
python -m micampo.catalogo ../supabase/catalogo/catalogo_base.csv            # muestra qué cambiaría
python -m micampo.catalogo ../supabase/catalogo/catalogo_base.csv --aplicar  # lo carga
```

Por defecto carga en el Supabase local. Para la nube, definí `DATABASE_ADMIN_URL` con la conexión de administrador. El script:

- identifica cada producto por su **código** (el primer dígito es la categoría: 1 herbicida, 2 insecticida, 3 fungicida, 4 coadyuvante, 5 fertilizante, 6 semilla, 7 repuesto, 8 otro, 9 silobolsa), así que corregir un nombre no duplica el producto;
- valida todo el archivo antes de escribir y, si hay un error, no carga nada y los lista todos;
- lee las columnas por su nombre e ignora las de ayuda (`nombre_visible`, `cultivo_nombre`);
- nunca borra ni desactiva solo: lo que falta en la lista se informa. Para dar de baja un producto, se destilda `activo`.

Si cambiaste `pyproject.toml`, volvé a correr `pip install -e ".[dev]"`.

## Tipo de cambio (RF-21, RN-16)

El dólar divisa (mayorista) es uno solo para todos los establecimientos. Toda carga en pesos usa el **tipo de cambio actual**: el último cargado, sea cual sea la fecha de la carga (una labor de hace un mes también va con el de hoy). No se dice en las cargas; solo en una venta se puede elegir otro (decisión del 4/12/2026). Se baja el dólar mayorista (valor de venta) de [DolarApi](https://dolarapi.com/v1/dolares/mayorista), sin clave, que se actualiza durante la rueda: así cada corrida trae la cotización del momento y no la del cierre anterior. Se guarda con la hora de actualización que informa la fuente:

```bash
python -m micampo.tipo_cambio                   # trae la cotización del momento
python -m micampo.tipo_cambio --manual 1625,50  # carga una a mano (es la actual desde ahora, fuente "manual")
```

Como el catálogo, escribe con la conexión de administrador (`DATABASE_ADMIN_URL`; por defecto, el Supabase local): el backend solo puede leer el tipo de cambio.

**Tarea programada (desde el 14/12/2026):** la corre la base misma con **pg_cron**, de lunes a viernes:

| Trabajo | En UTC | En Argentina | Para qué |
|---|---|---|---|
| `tipo-cambio-apertura` | `5 13 * * 1-5` | 10:05 | 5 minutos después de que abre el mercado mayorista (10 h) |
| `tipo-cambio-cierre` | `55 17 * * 1-5` | 14:55 | 5 minutos antes de que cierre (15 h) |
| `tipo-cambio-tarde` | `0 19 * * 1-5` | 16:00 | el valor de la tarde |
| `tipo-cambio-noche` | `15 22 * * 1-5` | 19:15 | el valor de la tarde, por si a las 16:00 todavía no estaba |

Las dos de la tarde se sumaron el 26/12/2026: a las 14:55 DolarApi todavía devuelve el valor de la mañana. Todas llaman a `app.actualizar_tipo_cambio()`, que pide la cotización con la extensión `http` (en el esquema `red`, que solo usa el administrador) y la guarda con `app.guardar_cotizacion_dolarapi`, con las mismas reglas que el comando de Python. Se programan en las migraciones `20261214230205_tipo_cambio_pg_cron.sql`, `20261226220000_tipo_cambio_tarde.sql` y `20261226230000_tipo_cambio_tarde_asegurada.sql`, y solo en la base donde está pg_cron (en Supabase, `postgres`; no en las de los tests). La última falla si pg_cron está instalado y no puede programar; sin pg_cron deja una advertencia. Se pasó de GitHub Actions a pg_cron porque GitHub demoraba o salteaba las corridas.

Para ver cómo anduvo (en el editor SQL de Supabase):

```sql
select j.jobname, d.status, d.return_message, d.start_time
from cron.job_run_details d join cron.job j using (jobid)
where j.jobname like 'tipo-cambio%' order by d.start_time desc limit 10;

select app.actualizar_tipo_cambio();   -- correrlo a mano
```

Si la descarga falla, o la fuente trae una cotización de hace más de 10 días, la corrida queda como `failed` con el motivo y sigue valiendo el último cargado. Correrlo de más no duplica nada (un feriado vuelve a traer la del último día hábil, que ya estaba).

**Respaldo en GitHub Actions:** `.github/workflows/tipo-cambio.yml` sigue programado a las 10:05 y a las 14:55. Si corre, no duplica nada; si falla, GitHub avisa por mail. Se puede correr a mano con "Run workflow". Necesita el secret `DATABASE_ADMIN_URL`, y el archivo tiene que estar en `main`, aunque el código que ejecuta es el de `development`.

## Backend despierto en Render (respaldo)

Se saca al apagar Render ([docs/mudanza-san-pablo.md](../docs/mudanza-san-pablo.md), paso 7). Northflank no duerme.

Render, en el plan free, apaga el servicio a los 15 minutos sin tráfico, y al despertar tarda unos 20 a 40 segundos (el panel demora en abrir y el bot en dar la primera respuesta). Para evitarlo, la base le pide `/salud` cada 10 minutos de 7 a 0 h de Argentina con **pg_cron**: el trabajo `mantener-despierto` (`*/10 0-2,10-23 * * *`, en UTC: de 7:00 a 23:50 de Argentina) llama a `app.despertar_backend('https://micampo-backend.onrender.com/salud')`, que hace el pedido con la misma extensión `http` del tipo de cambio. Se programa en la migración `20261215145143_mantener_despierto_backend.sql`, solo en la base donde está pg_cron.

Si el backend no responde (caído, tiempo agotado, un 503), no es un error: la función devuelve el motivo como texto (se ve al correrla a mano; pg_cron no lo guarda) y la corrida queda como `succeeded`. Solo falla si la URL está mal escrita. Cada trabajo de pg_cron corre en su propia conexión, así que no afecta al tipo de cambio.

De noche se deja dormir: el primero que use el panel o el bot después de las 0 h espera el arranque (20 a 40 s). Es por las horas del plan free: Render da 750 horas por mes, sumando todos los servicios web gratuitos de la cuenta, y cuenta las horas que el servicio está prendido, no cuántas personas lo usan. Despierto de 7 a 0 h son unas 17 horas por día, unas 530 por mes; cada uso de noche lo prende al menos 15 minutos más, así que sobra margen. Despierto todo el día serían 744 y no quedaría lugar para otro servicio web gratuito.

En el editor SQL de Supabase:

```sql
select app.despertar_backend('https://micampo-backend.onrender.com/salud');   -- probarlo a mano: dice qué respondió

-- Cambiar la URL: programarlo de nuevo con el mismo nombre (reemplaza al anterior)
select cron.schedule('mantener-despierto', '*/10 0-2,10-23 * * *',
                     $$select app.despertar_backend('https://otra-url/salud')$$);

-- Apagarlo (al pasar a Northflank, que no duerme el servicio)
select cron.unschedule('mantener-despierto');
```

Al pasar a Northflank, además de sacar el trabajo en la nube, conviene una migración nueva con el mismo `cron.unschedule`, para que una base armada desde cero no lo vuelva a programar.

## Respaldo diario

Todos los días a las 6 de Argentina, GitHub Actions (`.github/workflows/respaldo.yml`) guarda los datos de la base, cifrados con el secret `RESPALDO_CLAVE`, como artefacto por 30 días. Cómo ponerlo en marcha y cómo restaurarlo: [docs/respaldo.md](../docs/respaldo.md).

## Cómo usa la base el backend

El backend se conecta con el rol `micampo_app` (no puede saltear RLS ni borrar cargas). Cada operación abre una transacción y fija el contexto; al terminar, el contexto desaparece solo:

```python
with conn.transaction():
    conn.execute("select app.fijar_contexto(%s, %s, 'bot', %s)", (usuario_id, establecimiento_id, mensaje_id))
    # ... la operación completa, en esta misma transacción ...
```

Antes de tener contexto (el bot recibe un mensaje) se usan `app.identificar_usuario(telefono)` y `app.membresias_de(usuario)`. Para altas: desde el panel, `app.abrir_alta` y `app.vincular_alta` (ver "Crear cuentas"); por SQL, `app.crear_usuario`, `app.crear_establecimiento` y `app.invitar_encargado`.

## Rol del backend en la nube

La migración crea el rol `micampo_app` sin login. En local, `supabase/seed.sql` le pone una contraseña de desarrollo. En la nube, ejecutá una vez en el SQL Editor de Supabase, con una contraseña larga y propia (nunca en el repo):

```sql
alter role micampo_app login password '<contraseña>';
```

Guardá la cadena de conexión en `.env` como `DATABASE_URL` (y en Northflank, en la variable del mismo nombre). Con el pooler de Supabase el usuario es `micampo_app.<id-del-proyecto>`.
