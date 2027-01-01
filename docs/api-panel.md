# API del panel: contrato

Lo escribe la sesión del panel, pantalla por pantalla, y el panel trabaja contra una API simulada (`frontend/src/api/simulada`). El backend implementa estos endpoints en FastAPI sobre `micampo/operaciones`, con los mismos nombres y las mismas validaciones que usa el bot. Si al implementarlo algo no cierra con el diseño o con la base, se consulta y se cambia acá primero.

Los endpoints sin otra aclaración están implementados en `backend/micampo/panel/`. Los mensajes de error que se citan son los textos exactos del backend: la API simulada los copia.

## Reglas comunes

**Autenticación.** El panel entra con Supabase Auth y manda el token de acceso en cada pedido: `Authorization: Bearer <token>`. El backend verifica el token, obtiene el usuario con `app.usuario_por_auth` y el establecimiento con su membresía activa (en el piloto, una; con varias, el último establecimiento usado). Una cuenta de Supabase sin usuario de Mi Campo recibe 403 `sin_acceso`. Un pedido sin sesión válida recibe 401 antes que cualquier 422. Abre la transacción con `micampo.db.transaccion(..., origen="panel")`. El panel nunca elige el establecimiento: para un usuario común sale de la membresía (RNF-16).

**Origen del panel (CORS).** El backend acepta pedidos solo desde las direcciones listadas en su variable de entorno `PANEL_ORIGENES` (por ejemplo, la del panel publicado y la de desarrollo). El panel apunta al backend con `VITE_API_URL`.

**Administrador (RF-42).** Más adelante: un usuario con la marca de administrador manda `X-Establecimiento-Id` para entrar a un establecimiento. El backend ignora ese encabezado para cualquier otro usuario. Se detalla con la pantalla del administrador.

**Números.** Todo número que se guarda como `NUMERIC` (mm, ha, importes, cantidades) viaja como **texto** con punto decimal (`"12.5"`), nunca como número de JSON, para no pasar por coma flotante. El backend acepta también coma (`"12,5"`).

**Fechas.** `AAAA-MM-DD`, fecha local de Argentina (America/Argentina/Buenos_Aires). "Hoy" lo decide el backend.

**Revisar y guardar.** Toda carga tiene dos pasos, como en el bot:

1. `POST .../revisar` valida con las reglas fijas y devuelve avisos que no frenan la carga (por ejemplo "ese día ya hay 20 mm cargados"). No escribe nada.
2. `POST ...` guarda. Vuelve a validar todo; la revisión no reemplaza la validación al guardar.

Si no hay avisos, el panel guarda directo; si hay, los muestra y la persona elige "Guardar igual" o "Corregir".

**Cargas sin duplicados (RNF-01).** Cada `POST` que guarda una carga lleva `Idempotency-Key: <uuid>`. El panel genera una clave por carga y la reusa si reintenta la misma (por ejemplo, tras un corte de señal en el que el backend sí guardó); si la persona cambia un dato, la clave es nueva. Si el backend recibe una clave que ese usuario ya usó, no vuelve a cargar: responde lo mismo que la primera vez (`201` con la misma carga). Es el equivalente del panel a RB-02 (el bot usa el id del mensaje de WhatsApp). Alcance: lluvias ahora; labores, compras y el resto de las cargas cuando existan. Los `revisar` y las anulaciones no la llevan (anular dos veces ya da 404). Guardar las claves al menos 24 horas alcanza.

**Errores.** Siempre con este cuerpo:

```json
{ "error": "validacion", "mensaje": "Los mm no pueden ser negativos.", "campo": "mm" }
```

`codigo` (opcional, con labores): cuando el panel puede ofrecer una salida, nombra el caso (`otro_ciclo_abierto`, `ciclo_cerrado`, `ha_de_mas`). Sale del `hint` que ya levanta la base.

| Código | `error` | Cuándo |
|---|---|---|
| 401 | `sin_sesion` | Sin token, token vencido o inválido: "Tu sesión venció. Volvé a entrar." |
| 403 | `sin_acceso` | El usuario no tiene membresía activa (dado de baja): "Tu usuario no tiene acceso a ningún establecimiento." |
| 403 | `sin_permiso` | El rol no puede hacer eso (por ejemplo, un encargado anula una carga ajena) |
| 404 | `no_existe` | El registro no existe o es de otro establecimiento (no se distingue) |
| 413 | `pedido_grande` | El cuerpo del pedido pasa 1 MB (también el webhook): "El pedido es demasiado grande." |
| 429 | `demasiados_pedidos` | La cuenta hizo más de 300 pedidos en el último minuto: "Demasiados pedidos. Esperá un momento." Trae `Retry-After` con los segundos que faltan para que se libere un lugar. No se ejecuta nada. El panel reintenta solo las lecturas, nunca las cargas. El límite es por cuenta, no por IP (`micampo/panel/limites.py`) |
| 429 | `demasiados_pedidos` | En el pronóstico de un campo o de una zona y la ventana de una orden: más de 60 consultas en una hora por usuario, entre todas. Trae `Retry-After` |
| 429 | `demasiados_pedidos` | En `POST /api/cuenta`: más de 20 intentos en 10 minutos entre todas las personas. Trae `Retry-After: 600` |
| 503 | `no_disponible` | Un servicio del que depende el backend (por ejemplo, Supabase Auth) no responde. Es pasajero: el panel reintenta las lecturas y muestra el mensaje |
| 422 | `validacion` | Un dato no cumple una regla fija (`ErrorValidacion`). `mensaje` se muestra tal cual; `campo` (o `null`) indica qué campo marcar. Un cuerpo que no es un objeto JSON: "El pedido no es válido." |

**Permisos por rol (RB-18, HU-08).** El backend no manda importes que el rol no puede ver: los omite del JSON, no los manda en cero. El panel igual los oculta según `visibilidad`, pero la protección real es el backend.

## Sesión

### `GET /api/yo` · implementado

Quién soy y qué puedo ver. El panel lo pide al entrar.

```json
{
  "usuario": { "id": "uuid", "nombre": "Juan Pérez" },
  "establecimiento": { "id": "uuid", "nombre": "La Esperanza" },
  "rol": "dueno",
  "visibilidad": "todo",
  "es_administrador": false,
  "establecimientos": [
    { "id": "uuid", "nombre": "La Esperanza", "rol": "dueno" },
    { "id": "uuid", "nombre": "El Ombú", "rol": "encargado" }
  ],
  "telefono_por_verificar": null,
  "muestra_iva": false
}
```

- `rol`: `dueno` o `encargado`.
- `visibilidad`: `app.visibilidad()`: `todo` para el dueño; para el encargado, lo que habilitó el dueño (`sin_costos`, `costos` o `todo`).
- `es_administrador`: la marca de administrador de `usuario` (RF-42).
- `establecimientos`: los de sus membresías activas, con su rol en cada uno, ordenados por nombre. Si hay más de uno, el panel ofrece cambiar (RF-28).
- `telefono_por_verificar`: el WhatsApp que falta activar en una cuenta nueva (`"+5493735401122"`), o `null` si no hay nada que activar (RF-23). Mientras tenga valor, Inicio muestra la tarjeta para activarlo y vuelve a pedir `/api/yo` cada 5 segundos.
- `muestra_iva`: si a esta persona se le muestra el IVA: el establecimiento lo tiene prendido **y** ve costos (ver "IVA").
- 403 `sin_acceso` si no tiene membresía activa.

### `POST /api/yo/establecimiento` · implementado

Pasa la sesión a otro establecimiento del usuario (RF-28). Queda como su último establecimiento usado: lo toman el panel y también el bot, para los audios que mande desde ahí.

```json
{ "establecimiento_id": "uuid" }
```

Devuelve lo mismo que `GET /api/yo`, ya con el establecimiento elegido, su rol y su visibilidad. El panel descarta lo que tenía cargado del anterior.

- 404 `no_existe` ("Ese establecimiento no existe.", campo `establecimiento_id`) si no es uno suyo con membresía activa: un establecimiento ajeno y uno que no existe dan lo mismo, y la sesión no se mueve (RNF-16).
- 422 `validacion`: "Falta el establecimiento." o "Ese establecimiento no existe." si el id no es un UUID.

## Cuenta (RF-23, RNF-04, RNF-19) · crear la cuenta y activar el WhatsApp

Decisiones en `docs/decisiones-para-el-google-doc.md`.

### `POST /api/cuenta` · implementado

Crea la cuenta de acceso, el usuario y su establecimiento con un código de invitación. Es el único pedido **sin sesión**.

```json
{
  "codigo": "K8GW-55SH-KC58",
  "establecimiento": "La Nueva",
  "nombre": "Juana Pérez",
  "telefono": "3735 401122",
  "email": "juana@ejemplo.com",
  "clave": "…",
  "terminos_version": "2026-12-19"
}
```

Responde 201 con el teléfono como quedó guardado: `{ "telefono": "+5493735401122" }`. Después el panel entra con el email y la contraseña.

- `codigo`: 12 caracteres del alfabeto de invitaciones. Admite guiones, espacios y minúsculas.
- `nombre` y `establecimiento`: hasta 80 caracteres. El nombre lleva al menos una letra y el establecimiento al menos una letra o un número.
- `email`: hasta 254 caracteres, con dominio completo.
- `clave`: al menos 8 caracteres, alguno visible, y hasta 72 bytes en UTF-8.
- `telefono`: de Argentina, escrito de cualquiera de las formas usuales (con 0, con 15, con +54); de otro país, con `+` y el código.
- `terminos_version`: la del texto que se mostró (`frontend/src/terminos.ts`). Se guarda con la fecha.
- Se crea todo o nada. Con cualquier error el código sigue sirviendo.

| Código | `campo` | Mensaje |
|---|---|---|
| 422 | `codigo` | "Ese código no sirve: está mal escrito, ya se usó o venció. Revisalo o pedinos otro." (el mismo para los tres casos) |
| 422 | `telefono` | "No podemos usar ese teléfono. Revisá el número o escribinos." (ya está en el sistema; no se dice de quién es) |
| 422 | `email` | "No podemos usar ese email. Revisalo o escribinos." |
| 422 | `clave` | "La contraseña tiene que tener 8 caracteres o más." · "Esa contraseña es fácil de adivinar. Probá con otra." |
| 422 | `terminos_version` | "Los términos cambiaron. Cerrá y volvé a abrir la pantalla." |
| 429 | | "Hubo demasiados intentos. Esperá unos minutos y probá de nuevo." |
| 503 | | "No pudimos crear la cuenta. Tu código sigue sirviendo: probá de nuevo en un rato." · sin la clave configurada: "Por ahora no se pueden crear cuentas. Escribinos." |

Si se corta la conexión, el panel no sabe si la cuenta se creó: le dice a la persona que pruebe entrar.

### `POST /api/cuenta/codigo-telefono` · implementado

Un código nuevo para activar el WhatsApp, que reemplaza al anterior. La persona se lo manda al bot desde ese teléfono. Con sesión y sin cuerpo.

```json
{ "codigo": "482913", "vence_en": "2026-12-18T15:30:00-03:00", "bot_telefono": "+15550001111" }
```

- Vence a los 30 minutos y admite 5 intentos. El panel muestra el mismo hasta que vence o se pide otro.
- `bot_telefono`: para el botón "Abrir WhatsApp"; `null` si el backend no lo tiene configurado (`BOT_TELEFONO`).
- 422 "Tu WhatsApp ya está activado." si no hay nada que activar.

## Lluvias (RF-35) · pantalla 1

Operaciones: `micampo/operaciones/lluvias.py`.

### `GET /api/lluvias?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` · implementado

Lluvias vigentes (sin anuladas) entre dos fechas, inclusive, de la más nueva a la más vieja, con su total. Si no se mandan fechas: desde 30 días atrás hasta hoy. Errores (422): `desde` posterior a `hasta` ("La fecha desde no puede ser posterior a la fecha hasta.", campo `desde`), fecha mal escrita ("La fecha tiene que ser AAAA-MM-DD.") o que no existe ("Esa fecha no existe.").

```json
{
  "desde": "2026-11-03",
  "hasta": "2026-12-03",
  "total_mm": "45.5",
  "dias": [{ "fecha": "2026-12-02", "mm": "25.0", "puntos": 4 }],
  "lluvias": [
    {
      "id": "uuid",
      "fecha": "2026-12-02",
      "mm": "25.0",
      "punto": { "id": "uuid", "nombre": "Casa" },
      "origen": "bot",
      "creado_por": { "id": "uuid", "nombre": "Juan Pérez" },
      "creado_en": "2026-12-02T21:14:00-03:00",
      "puede_anular": true
    }
  ]
}
```

- `dias`: los mm de cada día con lluvia, del más viejo al más nuevo. Es la lluvia general más el **promedio de los puntos** en uso cuando se cargó; el que no tiene dato cuenta como 0. Agregar o archivar un punto no cambia los días ya cargados. Es la lluvia del establecimiento; la de un lote con zona está en `por_zonas`. `puntos`: entre cuántos se promedia (0: solo general). `total_mm` es la suma de `dias`. El panel no vuelve a calcularlos.
- `zonas_por_dia`: por cada fecha con mediciones por zona, un objeto con el id y el nombre de cada zona que entró en el promedio, incluso si le faltó una medición. El detalle diario lo usa para mostrar lo que corresponde a cada zona.
- `por_zonas` (29/12/2026): `[{ "zonas": ["uuid"], "dias": [{ "fecha", "mm", "sin_medir": ["Casa"] }] }]`, un elemento por cada grupo de zonas que usa algún lote (`zonas` va ordenado por id). Los mm son la general más el promedio de esas zonas. `sin_medir`: las que no se cargaron ese día, que cuentan como 0. Un día en que ninguna contaba (no existían o estaban archivadas) lleva el promedio de todas. Un lote sin zona usa `dias`.
- `comparacion_zonas` (30/12/2026): totales por zona (desde el 1/1/2027 el panel no los usa: suma `lluvias`, porque también muestra 90 días y la última lluvia), dentro de los últimos 30 días contados desde `hasta` e incluidos en el rango pedido. Cada zona en uso trae `id`, `total_mm` (mediciones propias más la lluvia general, igual que en el bot), `mm` (solo las mediciones propias) y `sin_medir` con las fechas en que midieron en otra zona en uso. `total_mm` es `null` si la zona carece de registros propios y tampoco hubo una carga general. `general_mm` conserva la suma de las cargas generales para clientes anteriores. `total_mm` de la respuesta principal sigue siendo la suma de los valores diarios del establecimiento y cuenta la general una sola vez por día.
- `punto`: dónde se midió; `null` es la lluvia general, que cuenta en todos los puntos.
- `puede_anular`: el dueño puede anular cualquiera; el encargado, solo las suyas (lo mismo que hace cumplir `app.reglas_carga`).
- `creado_por.nombre`: el nombre de quien cargó; "Administrador" en las cargas del administrador (RF-42); `null` si la persona ya no es visible, y el panel muestra "otra persona".
- Usa `listar_lluvias`.

### `POST /api/lluvias/revisar` · implementado

```json
{ "fecha": "2026-12-02", "mm": "25" }
```

Respuesta 200, con los mismos avisos que el bot (`validar_lluvia` y `avisos_lluvia`):

```json
{ "fecha": "2026-12-02", "mm": "25.0", "avisos": ["Ojo: ese día ya hay 20 mm cargados."] }
```

`mm` vuelve normalizado (un decimal), así el panel muestra lo mismo que se va a guardar. Errores (422), con `campo`:

| Caso | Mensaje |
|---|---|
| Sin fecha | Falta la fecha. |
| Fecha mal escrita / inexistente | La fecha tiene que ser AAAA-MM-DD. / Esa fecha no existe. |
| Fecha futura | La fecha de la lluvia no puede ser futura. |
| Sin mm (o en blanco) | Faltan los mm. |
| mm como número de JSON | Los mm tienen que ir como texto, por ejemplo "12.5". |
| mm que no es un número | Los mm tienen que ser un número. |
| mm negativos | Los mm no pueden ser negativos. |
| Más de 1000 mm | No puede haber más de 1000 mm en una lluvia. |

### `POST /api/lluvias` · implementado

El mismo cuerpo, con `Idempotency-Key`. Respuesta 201 con la lluvia guardada, en el mismo formato que un elemento de la lista. Llama a `cargar_lluvia` dentro de una transacción con origen `panel`.

### `POST /api/lluvias/mediciones/revisar` y `POST /api/lluvias/mediciones` · implementados

Lo que llovió un día en uno o más puntos (`punto_id` en `null`: general). Se guarda una lluvia por punto, todas o ninguna. `mediciones` lleva solo los puntos con dato: los demás en uso cuentan como 0. El panel usa `POST /api/lluvias` para la general.

```json
{ "fecha": "2026-12-22", "mediciones": [{ "punto_id": "uuid", "mm": "15" }, { "punto_id": null, "mm": "20" }] }
```

`revisar` responde 200 con lo mismo normalizado, más `avisos`, `promedio_mm` (cómo queda el día, con lo que ya tenía) y `puntos` (entre cuántos se promedia). El otro lleva `Idempotency-Key` y responde 201 con `fecha`, `promedio_mm`, `puntos` y `lluvias` (como en la lista). Errores (422): los de `POST /api/lluvias`, con `campo` `mediciones.N.mm` o `mediciones.N.punto_id`; "El punto de lluvia no existe.", "El punto Casa está archivado.", y en `mediciones`: "Escribí los mm de al menos un punto." y "Hay un punto repetido.".

### Puntos de lluvia · implementados

| Pedido | Qué hace |
|---|---|
| `GET /api/puntos-lluvia` (`?archivados=1` los suma) | `{ "puntos": [{ "id", "nombre", "archivado", "ubicacion" }] }`, por nombre |
| `POST /api/puntos-lluvia` `{ "nombre", "ubicacion"? }` | 201 con el punto. Dueño y encargado. Solo el dueño puede crearlo con ubicación |
| `PATCH /api/puntos-lluvia/{id}` `{ "nombre"?, "ubicacion"? }` | El punto actualizado. Solo el dueño. Se puede mandar uno de los datos o ambos |
| `PUT /api/puntos-lluvia/{id}/campos` `{ "campos": ["uuid"] }` | El punto. Los campos sin archivar que cuentan su lluvia: se lo suma a los de la lista y se lo saca a los demás, todos o ninguno. Hasta dos zonas por campo. Solo el dueño (29/12/2026) |
| `POST /api/puntos-lluvia/{id}/archivar` y `/desarchivar` | El punto. Solo el dueño |
| `GET /api/puntos-lluvia/{id}/pronostico` | El pronóstico en la ubicación de la zona, para el dueño y el encargado (30/12/2026). Es igual al de `GET /api/campos/{id}/pronostico`, con el mismo límite, y trae `"zona": { "id", "nombre" }` en lugar de `campo`. También el de una archivada. Mirarlo no cambia qué campos usan la zona |

No se borran: se archivan, y sus lluvias siguen contando. Errores: 422 en `nombre` ("Falta el nombre.", "Ya hay un punto de lluvia con ese nombre.", "Ese nombre es para la lluvia general. Elegí otro.", "El nombre no puede tener más de 60 letras."), 403 `sin_permiso`, 404 "El punto de lluvia no existe.". En `campos`: "Faltan los campos.", "Uno de los campos no existe o está archivado.", "La Loma ya tiene dos zonas: Casa y Rivas. Sacale una primero.", "La zona Casa está archivada.".

La ubicación es opcional. Tiene el mismo formato y las mismas validaciones que en `PATCH /api/campos/{id}`, por ejemplo `{ "latitud": "-27.56853", "longitud": "-61.13742" }`. En `PATCH`, `"ubicacion": null` la saca y omitirla la conserva. Las zonas archivadas siguen aportando la ubicación a los campos que las tengan asignadas. El cambio queda en auditoría.

### `POST /api/lluvias/{id}/anular` · implementado

```json
{ "motivo": "Estaba repetida" }
```

`motivo` es opcional (si no hay, va `null`, nunca texto vacío). Respuesta 204. Llama a `anular_lluvia`. Errores: 404 "La lluvia no existe o ya está anulada.", 403 `sin_permiso` "Solo podés anular las lluvias que cargaste vos.", 422 "El motivo tiene que ser un texto.".

### Pendiente

- **Origen "administrador" (RF-42).** Cómo se muestra en las listas (`origen`), con la pantalla del administrador.
- **"Olvidé mi contraseña" (RNF-19).** Va con la pantalla de cuenta (pantalla 7): enlace en la pantalla de entrar y pantalla de contraseña nueva, con Supabase Auth. Necesita el correo propio (SMTP) para usarse con productores; en el piloto el administrador puede resetear contraseñas a mano.

### Calendario de lluvias

El calendario de la pantalla de lluvias pide un mes entero con el mismo `GET /api/lluvias?desde=<primer día>&hasta=<último día>` y muestra los mm de `dias`. Al tocar un día se ven las mediciones de cada punto.

## Configuración del establecimiento · pantallas 2 y 3

Lo que el panel necesita para armar los formularios. Se pide al entrar y se guarda 5 minutos (configuración).

### `GET /api/configuracion` · implementado

```json
{
  "equipos_pulverizacion": ["mosquito"],
  "cultivos": [{ "id": "uuid", "codigo": 1, "nombre": "Soja" }],
  "tipos_labor": [
    { "id": "uuid", "codigo": "pulverizacion_mosquito", "nombre": "Pulverización con mosquito", "equipo": "mosquito", "costeo": "por_ha" },
    { "id": "uuid", "codigo": "carpida", "nombre": "Carpida manual", "equipo": null, "costeo": "por_ha" },
    { "id": "uuid", "codigo": "otra", "nombre": "Otra", "equipo": null, "costeo": "costo_dicho" }
  ]
}
```

- `equipos_pulverizacion`: los equipos propios (`establecimiento.equipos_pulverizacion`; por defecto, mosquito). RN-11. El panel no lo usa desde el 17/12 (Equipos queda para después).
- `tipos_labor` y `cultivos`: tablas globales `tipo_labor` y `cultivo`, en el orden en que se cargaron.
- `costeo` (cambio del 17/12/2026): `por_ha` (precio por ha de referencia o costo dicho; todas las labores salvo "otra", carpida manual incluida) o `costo_dicho` (solo "otra": el costo que dice el usuario, sin valor de referencia). Ya no existe `temporales`.

### `PUT /api/configuracion/iva` · implementado (26/12/2026)

Prende o apaga el IVA en el panel y en el bot. Cuerpo y respuesta: `{ "muestra_iva": true }`. Solo el dueño: 403 `sin_permiso` "Solo el dueño puede prender o apagar el IVA.". 422 "Decí si querés ver el IVA o no." (`muestra_iva`).

### `PUT /api/configuracion/equipos` · postergado (17/12)

No se implementa por ahora: Equipos salió del panel y queda para después. Lo que sigue es la propuesta, para cuando se retome.

Solo el dueño (403 `sin_permiso` "Solo el dueño puede cambiar los equipos propios."). Cuerpo `{ "equipos": ["mosquito", "dron"] }`, cualquier subconjunto de `mosquito`, `dron`, `avion` (vacío = todas las pulverizaciones son contratadas). Respuesta 200 con el `GET /api/configuracion` actualizado. Error 422: "Ese equipo no existe." (campo `equipos`).

## IVA (26/12/2026; RN-01, RN-10, RB-18) · compras, gasoil, labores y gastos

Los costos se guardan, se suman y se mandan **siempre sin IVA**. El IVA se calcula al mostrarlo (`micampo/operaciones/iva.py`), así que prenderlo o apagarlo no cambia ningún costo. Con el IVA apagado, o para quien no ve costos, las respuestas no traen ninguna clave de IVA.

**Alícuotas:** 10,5% los fertilizantes; 21% el resto de los insumos y el gasoil. No llevan los servicios, los desmontes, el embolsado ni la semilla de uso propio.

**Para no contarlo dos veces:** la compra lleva el IVA de lo comprado; la labor y el gasto, el de los insumos aplicados, aparte; el gasoil, solo en su compra (nunca en `entrega`) y no entra al lote.

```json
"iva": {
  "lineas": [
    { "alicuota": "21", "base_usd": "2100.00", "iva_usd": "441.00", "base_ars": null, "iva_ars": null },
    { "alicuota": "10.5", "base_usd": "1800.00", "iva_usd": "189.00", "base_ars": null, "iva_ars": null }
  ],
  "iva_usd": "630.00",
  "costo_usd": "3900.00", "total_usd": "4530.00", "costo_ars": null, "total_ars": null
}
```

- Una línea por alícuota, primero la de 21%; `lineas` vacía si nada lleva IVA. Se redondea una vez por alícuota, sobre la suma.
- Los importes en pesos van solo en una carga en pesos.
- `costo_*` (sin IVA) y `total_*` (con IVA) van solo en las compras de insumos y de gasoil. En sus listas, solo en US$ para los insumos.
- En `costos` de una labor y en los gastos de lote, campaña, establecimiento y período van solo `lineas` e `iva_usd`: **no están sumados** en `total_usd`, y el panel lo muestra aparte.

## Campos y lotes (RF-01) · pantalla 2

### `GET /api/campos` · implementado

Todos los campos con sus lotes, por nombre. Cada lote trae su ciclo actual (el abierto o en preparación; `null` si no tiene).

```json
{
  "campos": [
    {
      "id": "uuid",
      "nombre": "La Loma",
      "lotes": [
        {
          "id": "uuid",
          "nombre": "Lote 4",
          "ha_limpias": "120.00",
          "ha_monte": "30.00",
          "ha_totales": "150.00",
          "ciclo": {
            "id": "uuid",
            "estado": "abierto",
            "nombre": "Soja 2026/27",
            "cultivo": { "id": "uuid", "nombre": "Soja" },
            "fecha_inicio": "2026-11-20",
            "ha_limpias": "120.00"
          }
        }
      ]
    }
  ]
}
```

- `ciclo.estado`: `en_preparacion` o `abierto`. `ciclo.nombre` sale de `app.nombre_ciclo` ("Soja 2026/27", "en preparación").
- `ciclo.cultivo`: `null` en preparación sin cultivo planeado.
- `zonas_lluvia` (29/12/2026): en el campo, `[{ "id", "nombre" }]`, con ninguna, una o dos. En el lote, `{ "propias": false, "zonas": [...] }` con las que valen: las propias (`propias: true`) o las del campo.
- `ubicacion`, en el campo: su ubicación propia, `{ "latitud": "-33.12345", "longitud": "-61.54321" }`, o `null` si no se cargó.
- `ubicacion_heredada_de`, en el campo: las zonas que aportan ubicación al pronóstico, como `[{ "id", "nombre" }]`. Es una lista vacía si el campo tiene ubicación propia o si ninguna de sus zonas tiene ubicación.

### `POST /api/campos` · implementado

Solo el dueño: el encargado recibe 403 `sin_permiso` "Solo el dueño puede crear, cambiar o borrar campos y lotes." (también en `PATCH`, `DELETE` y en los endpoints de lotes de abajo; el encargado sí los ve). `{ "nombre": "La Loma" }` → 201 con el campo (`lotes: []`). Errores 422 (campo `nombre`): "Falta el nombre." · "Ya hay un campo con ese nombre.".

### `PATCH /api/campos/{id}` · implementado

`{ "nombre": "La Loma Norte" }` → 200 con el campo. Mismos errores; 404 "El campo no existe.".

`ubicacion` (29/12/2026): `{ "ubicacion": { "latitud": "-33.12345", "longitud": "-61.54321" } }` la pone o la cambia, y `null` la saca. Va sola o con `nombre`; lo que no viene no se toca. Grados decimales, como texto. Errores 422 en `ubicacion`: "Ese punto no está en la Argentina. Fijate los números y los signos menos.", o que falta o no es un número la latitud o la longitud.

### `GET /api/campos/{id}/pronostico` · implementado

El dueño y el encargado ven el pronóstico del campo para hoy y los dos días siguientes. Se usa la ubicación propia si está cargada. Si falta, se toma la de la zona asignada que tenga ubicación, o el punto medio si las dos zonas asignadas tienen ubicación. Si ninguna aporta un punto, devuelve `sin_ubicacion`. La ubicación se resuelve en cada consulta, y para los lotes se usa la del campo aunque tengan otras zonas para las mediciones de lluvia.

```json
{
  "estado": "listo",
  "campo": { "id": "3f0c…", "nombre": "La Loma" },
  "actualizado_en": "2026-12-30T09:40:00-03:00",
  "desactualizado": false,
  "dias": [
    { "fecha": "2026-12-30", "lluvia_mm": "12.4", "prob_lluvia": 80, "viento_min_kmh": 8, "viento_max_kmh": 22, "rafaga_max_kmh": 38, "viento_direccion": "SO", "temp_min_c": 21, "temp_max_c": 34, "humedad_min": 38, "humedad_max": 95, "cielo": "lluvia", "cielo_noche": "nubenoche", "horas_sol": 8 }
  ],
  "franjas": [
    { "desde": "2026-12-30T09:00:00-03:00", "hasta": "2026-12-30T12:00:00-03:00", "lluvia_mm": "2.5", "prob_lluvia": 60, "viento_max_kmh": 18, "rafaga_max_kmh": 29, "viento_direccion": "NE", "temp_min_c": 24, "temp_max_c": 28, "cielo": "lluvia", "humedad_min": 55, "humedad_max": 70, "delta_t_min": "3.9", "delta_t_max": "6.8", "delta_t_estado": "bueno" }
  ],
  "horas": [
    { "hora": "2026-12-30T09:00:00-03:00", "temp_c": 24, "prob_lluvia": 60, "lluvia_mm": "0.8", "viento_kmh": 14 }
  ],
  "delta_t_limites": { "minimo": 2.0, "bueno_hasta": 8.0, "maximo": 10.0 },
  "fuente": { "nombre": "WeatherAPI.com", "url": "https://www.weatherapi.com/" },
  "aviso": "Es un pronóstico general y puede fallar en tu campo. No lo uses como única base para decisiones de seguridad: consultá también al Servicio Meteorológico Nacional."
}
```

- `estado`: `listo`; `sin_ubicacion` (el campo no la tiene cargada); `no_disponible` (no se pudo traer y no hay uno de menos de 24 horas). Los últimos dos vienen solos.
- `dias`: hasta 3, siempre días de la Argentina. Donde el punto tiene otra hora (cerca de Bolivia), el resumen no es el del servicio: sale de las horas de ese día de acá, y si falta una va en `null`. La lluvia no se subestima: `prob_lluvia` nunca es menor que la que da el servicio para esa fecha, y si falta alguna hora no hay `lluvia_mm`, ni un 0 en `prob_lluvia`, ni un `cielo` sin lluvia. Ahí, a hoy siempre le falta la hora de 0 a 1. Los que ya pasaron no vienen, así que un pronóstico guardado de ayer trae 2. Un dato que no vino va en `null`, nunca en 0.
- `franjas` (30/12/2026): bloques fijos de 3 horas de la Argentina (de 0 a 3, de 3 a 6 y así hasta las 24), desde el que está en curso hasta el fin del último de `dias`. `lluvia_mm` es la suma; `prob_lluvia`, `viento_max_kmh` y `rafaga_max_kmh`, el máximo; `viento_direccion`, la de la hora de más viento. Si a alguna de las 3 horas le falta un dato, ese dato va en `null`: nunca en 0 ni parcial.
- `cielo` y `cielo_noche` (30/12/2026): qué dibujar. `sol`, `solnube`, `nube`, `lluvia`, `tormenta`, `luna` o `nubenoche`, según el [código de condición de WeatherAPI](https://www.weatherapi.com/docs/weather_conditions.json) y si es de día. El `cielo` del día es el resumen del servicio; el de una franja y el de la noche, el más severo de sus horas. La noche va desde que se pone el sol hasta que sale, con las horas que haya. La niebla va como `nube` y el aguanieve como `lluvia`. Con nieve, humo, polvo o un código desconocido va en `null`.
- `delta_t_min`, `delta_t_max` y `delta_t_estado` (30/12/2026): el Delta T de las 3 horas, con la misma cuenta y los mismos límites que la ventana para pulverizar (`delta_t_limites`). `bueno`, `cuidado`, `alto` (pasa el máximo) o `bajo` (no llega al mínimo): manda la peor hora.
- `horas_sol` (30/12/2026): **estimación nuestra**, no un dato de WeatherAPI. Suma lo que no tapan las nubes en cada hora entre la salida y la puesta del sol; de las horas de los bordes cuenta solo su parte. `null` si a una le falta la nubosidad.
- `horas` (30/12/2026): las horas de cada uno de `dias`, para los gráficos: `{ "hora", "temp_c", "prob_lluvia", "lluvia_mm", "viento_kmh" }`. Van también las de hoy que ya pasaron. Un dato que no vino va en `null`.
- `viento_min_kmh` (30/12/2026, solo en `dias`): el viento de la hora más calma del día. `null` si a una hora le falta. Igual con `humedad_min` y `humedad_max` de cada día.
- En `dias`, `lluvia_mm` y `prob_lluvia` son de todo el día, también de las horas que ya pasaron.
- `viento_direccion`: de dónde viene el viento a la hora en que es más fuerte, en 16 rumbos y en español (`SO`, `ONO`). Ella y la ráfaga máxima salen de las horas: si a una hora le falta el dato, van en `null`.
- `actualizado_en`: cuándo lo trajo el backend. `desactualizado`: no se pudo renovar y se muestra el último.
- `fuente` (con enlace) y `aviso` van siempre a la vista: lo piden los términos de WeatherAPI.
- El panel no lo guarda en el celular.
- 404 "El campo no existe." (también si es de otro establecimiento, RNF-16). 429 `demasiados_pedidos` con más de 60 consultas de pronóstico en una hora por usuario, sumadas las de una zona y las de `GET /api/ordenes/{id}/ventana`.

### `POST /api/lotes` · implementado

```json
{ "campo_id": "uuid", "nombre": "Lote 4", "ha_limpias": "120", "ha_monte": "30" }
```

`ha_monte` es opcional (0 si no viene). Respuesta 201 con el lote (`ciclo: null`). Errores 422, con `campo`:

| Caso | Mensaje |
|---|---|
| Sin nombre | Falta el nombre. |
| Nombre repetido en el campo | Ya hay un lote con ese nombre en este campo. |
| Campo inexistente | El campo no existe. |
| Sin ha limpias | Faltan las ha limpias. |
| ha como número de JSON | Las ha tienen que ir como texto, por ejemplo "12.5". |
| ha que no es un número / negativas | Las ha tienen que ser un número. / Las ha no pueden ser negativas. |

### `PATCH /api/lotes/{id}` · implementado

Cambia `nombre`, `ha_limpias` y/o `ha_monte` (solo los que se mandan; mismos errores que al crear). Las ha limpias se pueden corregir con el ciclo abierto: el cambio vale para el ciclo en curso y los siguientes, y los ciclos cerrados conservan las suyas (RN-12). Si el lote tiene labores en el ciclo abierto con más ha que las nuevas limpias, se rechaza: "Hay labores de 120 ha en este ciclo: no podés bajar las ha limpias a 100." (campo `ha_limpias`). Respuesta 200 con el lote. **Necesita una función nueva en la base** (ver "Para back"). `zonas_lluvia` (29/12/2026): las zonas propias del lote, hasta dos ids; `[]` vuelve a las del campo. Errores en `zonas_lluvia`: "Se pueden elegir hasta 2 zonas.", "Elegiste dos veces la misma zona.", "Esa zona de lluvia no existe.", "La zona Casa está archivada.". Mover ha de monte a limpias por un desmonte (RF-02) es otra operación: ver "Desmonte".

### `POST /api/campos/{id}/archivar` y `/desarchivar` · implementado

Para un campo que ya no se trabaja pero tiene historial (RN-07, RN-09): se saca de las listas y de los formularios de labores, y sus cargas y costos quedan intactos. Solo el dueño. Respuesta 200 con el campo (`archivado: true`). `GET /api/campos` devuelve solo los activos; con `?archivados=1` devuelve también los archivados. Un campo con un ciclo abierto o en preparación no se archiva: "Cerrá los lotes de este campo antes de archivarlo." (`codigo` `ciclo_abierto`). **Necesita columna nueva en la base** (ver "Para back"). El campo del `GET` suma `"archivado": false`.

### `DELETE /api/campos/{id}` y `DELETE /api/lotes/{id}` · implementado (RN-07)

Borra un campo o un lote **solo si no está en uso**: un lote sin ciclos ni labores, un campo sin lotes ni alquiler cargado (26/12/2026). Respuesta 204. Si está en uso, 422 "Este lote ya tiene cargas: no se puede borrar." / "Este campo tiene lotes o alquiler cargado: no se puede borrar, pero lo podés archivar." (`codigo` `en_uso`). Es una de las pocas tablas donde el backend puede hacer DELETE. 404 "El campo no existe." / "El lote no existe.". El panel pide confirmación antes de borrar.

### `GET /api/alquileres` y `PUT /api/campos/{id}/alquiler` · implementados (26/12/2026; RF-01, RF-47, RB-18)

Si cada campo es propio o alquilado, por campaña. Es parte de un margen: lo ve quien ve todo (los demás, 403) y lo cambia solo el dueño.

```json
{
  "campana": 2026,
  "alquileres": [
    { "campo_id": "uuid", "campana": 2026, "modo": "alquilado_kg", "alquiler": "400", "cultivo": { "id": "uuid", "nombre": "Soja" } },
    { "campo_id": "uuid", "campana": 2025, "modo": "alquilado_pct", "alquiler": "20", "cultivo": null }
  ]
}
```

- `campana` es la de hoy (2026 es la 2026/27). Viene lo último de cada campo y campaña; el que no está, está **sin definir**, que no es lo mismo que propio.
- `modo`: `propio`, `alquilado_kg` (kilos por ha del grano `cultivo`) o `alquilado_pct` (% de lo cosechado).
- El `PUT` lleva `{ "campana": 2026, "modo": "alquilado_kg", "alquiler": "400", "cultivo_id": "uuid" }`. Cada cambio es una fila nueva. Responde 200 con el `GET`. Errores 422: "Esa campaña no existe." (`campana`) · "Elegí si el campo es propio o alquilado." (`modo`) · "Falta el alquiler." · "El alquiler tiene que ser más que cero." · "El alquiler no puede pasar del 100 %." (`alquiler`) · "Elegí en qué grano se paga." · "Ese cultivo no existe." (`cultivo_id`). 404 "El campo no existe."

### `POST /api/lotes/{id}/cerrar` · implementado (RF-34, RN-02)

Cierra el ciclo abierto del lote: "terminé de cosechar". Dueño o encargado. Cuerpo `{ "fecha": "2026-12-03" }` (el panel propone hoy). Respuesta 200 con el lote, ya con `ciclo: null`. Llama a `app.cerrar_lote`. Errores 422 (campo `fecha`):

| Caso | Mensaje |
|---|---|
| Sin ciclo abierto | El lote no tiene un ciclo abierto para cerrar. |
| Fecha antes del inicio | El ciclo de Soja 2026/27 empezó el 20/11/2026: no se puede cerrar antes. |
| Fecha antes de la última labor | El ciclo de Soja 2026/27 tiene labores hasta el 01/12/2026: no se puede cerrar antes. |
| Fecha futura | La fecha de cierre no puede ser futura. |

No lleva revisar ni `Idempotency-Key`: cerrar dos veces da el primer error.

### `GET /api/lotes/{id}/historial?desde=AAAA-MM-DD&hasta=AAAA-MM-DD&tipo_labor=codigo` · implementado (RB-18, RB-25)

Las cargas de un lote, para la pantalla de historial del lote: labores, desmontes, las silobolsas que **están** en el lote (23/12/2026) y las **lluvias de sus zonas y la general** (RF-35, 29/12/2026; si no tiene zona, todas las del establecimiento), sin anuladas, de la más nueva a la más vieja por la fecha de la carga. El mismo día va primero la lluvia, después las labores, el desmonte y las silobolsas. Dueño y encargado. Usa la misma operación que el bot (`micampo/operaciones/historial.py`). El de todo el establecimiento, con filtros, quién cargó y anuladas (RF-38), está en "Historial con filtros".

- Sin `hasta`: hoy. Sin `desde`: un año antes de `hasta`.
- `tipo_labor` (opcional): un código de tipo de labor (`siembra`, `pulverizacion_dron`, ...) o la familia `pulverizacion` (mosquito, dron y avión). Con `tipo_labor` vienen solo esas labores, sin lluvias, desmontes ni silobolsas.

```json
{
  "lote": { "id": "uuid", "campo_id": "uuid", "campo": "La Loma", "nombre": "Lote 3", "ha_limpias": "100.00",
            "ha_monte": "20.00", "ha_totales": "120.00", "ciclo": { "id": "uuid", "estado": "abierto", "...": "como en GET /api/campos" } },
  "desde": "2025-12-04",
  "hasta": "2026-12-04",
  "cargas": [
    { "tipo": "lluvia", "fecha": "2026-12-03", "lluvia": { "...": "como cada lluvia de GET /api/lluvias" } },
    { "tipo": "labor", "fecha": "2026-12-02", "labor": { "...": "como cada labor de GET /api/labores" } },
    { "tipo": "silobolsa", "fecha": "2026-12-01", "silobolsa": { "...": "como cada una de GET /api/silobolsas" } },
    { "tipo": "desmonte", "fecha": "2026-11-10", "desmonte": { "...": "como cada desmonte de GET /api/desmontes" } }
  ]
}
```

Cada carga trae el cuerpo de su listado, con la misma clave que su `tipo`. Así el panel reusa cómo muestra cada una y los botones de anular (`puede_anular`). Los permisos son los mismos que en cada listado: el encargado sin costos recibe las labores sin `costos` ni importes de insumos y los desmontes sin `costo` ni `costo_usd` (RB-18).

Errores: 404 "El lote no existe." (también si es de otro establecimiento, RNF-16, o si el id no es un UUID). 422 "Ese tipo de labor no existe." (`tipo_labor`), "La fecha desde no puede ser posterior a la fecha hasta." (`desde`), "La fecha tiene que ser AAAA-MM-DD." (`desde` o `hasta`).

## Historial con filtros (RF-38, HU-19, RB-18, RB-25, RN-09) · pantalla Historial

Todas las cargas del establecimiento, con filtros que se combinan. Operación: `buscar_cargas` (`micampo/operaciones/historial.py`). No hay migración: usa lo que la base ya guarda.

### `GET /api/historial` · implementado (18/12/2026)

| Parámetro | Qué filtra |
|---|---|
| `desde`, `hasta` | La fecha de la carga (RB-25), inclusive. Sin `hasta`: hoy. Sin `desde`: 30 días antes |
| `tipo` | `labor`, `lluvia`, `gasoil`, `desmonte`, `compra`, `silobolsa`, `grano` o `uso` |
| `lote` | Las labores y los desmontes de ese lote, las silobolsas que están ahí y **las lluvias** de sus zonas y la general (como en el historial de un lote). El gasoil, las compras y los usos no entran |
| `persona` | Quién la cargó: un id de `GET /api/historial/personas`, o `administrador`. **Solo el dueño** |
| `anuladas` | `sin` (por defecto), `con` o `solo`. `con` y `solo`, **solo el dueño** |
| `ver` | `costo-incompleto`: las labores a las que les falta algún costo (la alerta de Inicio). Solo quien ve costos |
| `limite` | Cargas por página, de 1 a 100. Por defecto 30 |
| `cursor` | El `siguiente` de la página anterior, tal cual. Los demás filtros van iguales |

```json
{
  "desde": "2026-11-18", "hasta": "2026-12-18",
  "total": 42,
  "cargas": [
    { "tipo": "labor", "fecha": "2026-12-17", "labor": { "...": "como cada labor de GET /api/labores" } },
    { "tipo": "gasoil", "fecha": "2026-12-16", "gasoil": { "...": "como cada carga de GET /api/combustible" },
      "anulacion": { "anulada_en": "2026-12-17T09:30:00-03:00", "anulada_por": { "id": "uuid", "nombre": "Juan Pérez" },
                     "origen": "bot", "motivo": "Estaba repetida" } }
  ],
  "siguiente": "MjAyNi0xMi0xNnwy..."
}
```

- Cada carga lleva el mismo cuerpo que en su listado, en una clave con el nombre del tipo, y con los mismos permisos (sin importes para quien no ve costos).
- Orden: por la fecha de la carga y, el mismo día, la última cargada primero. Es el mismo que usa el bot en "¿quién cargó…?".
- `total`: todas las que cumplen los filtros. `siguiente`: `null` en la última página.
- El paginado sigue desde la última carga vista, así que una carga o una anulación hecha en el medio no repite ni saltea ninguna.
- `anulacion` viene solo en las anuladas (las vigentes no traen la clave). `origen`: `bot`, `panel` o `administrador`. `motivo`: `null` si no se dijo. `puede_anular` es `false`.
- **Correcciones:** una labor se edita (RN-35, 28/12/2026): por dentro se anula y se carga la corregida, unidas por `labor.corrige_id`; `GET /api/labores/{id}` dice en `edicion` quién la cargó y qué cambió. Las demás cargas no se editan: se anulan y se vuelven a cargar, y se ven la anulada, con su motivo, y la nueva, sin un vínculo guardado.
- Lo que cargó o anuló el administrador (RF-42) figura como "Administrador" y se filtra con `persona=administrador`.
- Un lote o una persona de otro establecimiento, o que no existe, no devuelve nada: 200 con la lista vacía (RNF-16).
- Errores: 403 `sin_permiso` "Quién cargó cada cosa lo ve solo el dueño." · "Las cargas anuladas las ve solo el dueño." · "No tenés permiso para ver costos." 422 "Ese tipo de carga no existe." (`tipo`) · "Esa persona no existe." (`persona`) y "El lote no existe." (`lote`), si no son un id · "Las anuladas van sin, con o solo." (`anuladas`) · "Ese filtro no existe." (`ver`) · "El límite tiene que ser un número entre 1 y 100." (`limite`) · "Esa página no existe." (`cursor`) · las de fechas, como en lluvias.

### `GET /api/historial/personas` · implementado (18/12/2026)

Por quién se puede filtrar. Solo el dueño; al encargado, 403 `sin_permiso`.

`{ "personas": [{ "id": "uuid", "nombre": "Juan Pérez", "activa": true }] }`: los miembros del establecimiento, primero los que tienen acceso (`activa: false` si se dio de baja: lo que cargó sigue en el historial). Si el administrador cargó algo, al final `{ "id": "administrador", "nombre": "Administrador", "activa": true }`.

### `GET /api/labores/{id}` · implementado (18/12/2026)

Una labor de cualquier fecha, para su detalle: `{ "labor": { "...": "como en GET /api/labores" }, "anulacion": null }`. Si está anulada, el dueño la recibe con su `anulacion` (como arriba); para el encargado no existe: 404 "La labor no existe o ya está anulada."

Trae además `edicion`: `null`, o si se editó (28/12/2026) `{ "cargada_por": { "id", "nombre" }, "cargada_en", "cargada_desde": "bot", "cambios": [{ "dato": "Cómo se hizo", "antes": "Servicio propio", "despues": "Servicio contratado" }] }`: quién la cargó la primera vez y qué cambió la última edición. Quién y cuándo la editó son el `creado_por` y el `creado_en` de la labor. Los importes, solo para quien ve costos (RB-18).

## Gasto por lote, campaña, establecimiento y período (RN-10, RN-15, RN-18, RN-20, RF-39, RB-18, HU-08) · detalle del lote

Cuánto se lleva gastado en producción. Usa la misma operación que el bot (`micampo/operaciones/gastos.py`): el panel y el bot dan los mismos números (HU-07). Decisiones del 15/12/2026, contrastadas con el diseño:

- El gasto de un ciclo es la suma del servicio y los insumos de sus labores vigentes, con el costo guardado al cargarlas (RN-10), más el embolsado de sus cosechas (RN-20, piloto 2: hoy da 0). Las anuladas no cuentan.
- Una labor con costo incompleto suma lo que tiene; `incompletas` cuenta cuántas hay, para avisar que el total puede ser mayor.
- Las compras cuentan cuando el producto se aplica en una labor. El gasoil no suma en ningún gasto (21/12/2026).
- **El desmonte no suma** (RN-18, RF-02: es gasto del establecimiento). Viene aparte en `desmontes`: los del lote desde el cierre del ciclo anterior hasta el cierre de este, para mostrarlos como "aparte".
- Los importes son texto con punto decimal, en US$. `total_ha_usd` es sobre las ha limpias del ciclo (RN-12), redondeado a centavos; `null` con 0 ha.
- **Solo el dueño o el encargado con costos habilitados** (`costos` o `todo`). Si no: 403 `sin_permiso` "No tenés permiso para ver costos. Pedile al dueño que te los habilite." (el mismo texto que el bot). Márgenes y ventas quedan para el piloto 2.

### `GET /api/lotes/{id}/gasto?campana=2026&cultivo_id=uuid` · implementado

- Sin `campana` ni `cultivo_id`: el ciclo abierto o en preparación del lote; si no tiene, el último cerrado. `ciclos` tiene uno solo, o ninguno si el lote nunca tuvo labores.
- Con `campana` (el año en que empieza: 2026 es la 2026/27) o `cultivo_id`: cada ciclo del lote que coincide, del más nuevo al más viejo.

```json
{
  "lote": { "id": "uuid", "campo": "La Loma", "nombre": "Lote 1", "...": "como en GET /api/lotes/{id}/historial" },
  "ciclos": [
    {
      "id": "uuid", "nombre": "Soja 2026/27", "estado": "abierto",
      "lote": { "id": "uuid", "nombre": "Lote 1", "campo": "La Loma" },
      "cultivo": { "id": "uuid", "nombre": "Soja" }, "campana": 2026,
      "fecha_inicio": "2026-11-15", "fecha_cierre": null,
      "servicios_usd": "1500.00", "insumos_usd": "800.00", "embolsado_usd": "0", "total_usd": "2300.00",
      "total_ha_usd": "21.90", "ha_limpias": "105.00", "labores": 3, "incompletas": 1,
      "por_labor": [
        { "tipo_labor": "pulverizacion_mosquito", "nombre": "Pulverización con mosquito", "labores": 1, "total_usd": "1300.00", "total_ha_usd": "12.38", "incompletas": 0 },
        { "tipo_labor": "siembra", "nombre": "Siembra", "labores": 1, "total_usd": "1000.00", "total_ha_usd": "9.52", "incompletas": 0 },
        { "tipo_labor": "disco", "nombre": "Disco desencontrado", "labores": 1, "total_usd": "0", "total_ha_usd": "0.00", "incompletas": 1 }
      ],
      "pendientes": [
        { "labor_id": "uuid", "fecha": "2026-11-25", "tipo_labor": "Disco desencontrado", "lote": { "id": "uuid", "nombre": "Lote 1" },
          "falta": ["el valor de referencia de Disco desencontrado"] }
      ],
      "desmontes": [ { "id": "uuid", "fecha": "2026-05-10", "ha": "5.00", "costo_usd": "500.00" } ]
    }
  ]
}
```

`por_labor` va de mayor a menor gasto; su `total_ha_usd` es sobre las mismas ha que el total (pedido del 15/12/2026). `pendientes` dice, por cada labor con costo incompleto, qué le falta: "el precio de X", "el valor de referencia de X" (labores por ha, carpida manual incluida), "el costo del servicio" ("otra") o, en una carpida vieja con temporales sin pago, "el costo del servicio (tiene temporales sin pago: anulala y cargala de nuevo)" (17/12/2026: ya no hay pago por día de referencia que la complete). `cultivo` y `campana` son `null` en un ciclo en preparación sin cultivo.

Errores: 404 "El lote no existe." (también de otro establecimiento, RNF-16). 422 "La campaña es el año en que empieza, por ejemplo 2026 para la 2026/27." (`campana`), "Ese cultivo no existe." (`cultivo_id`). 403 sin costos habilitados.

### `GET /api/campanas/gasto?cultivo_id=uuid&campana=2026` · implementado

Todos los ciclos de un grano en un año agrícola (RF-39), por lote y en total. No hay campaña sin grano: no se suman granos distintos (decisión del 15/12/2026).

```json
{
  "cultivo": { "id": "uuid", "nombre": "Soja" }, "campana": 2026, "nombre": "Soja 2026/27",
  "servicios_usd": "2000.00", "insumos_usd": "800.00", "embolsado_usd": "0", "total_usd": "2800.00",
  "total_ha_usd": "18.06", "ha_limpias": "155.00", "labores": 4, "incompletas": 1,
  "por_labor": [ { "...": "como en el gasto del lote, sumado entre lotes" } ],
  "ciclos": [ { "...": "cada ciclo como en GET /api/lotes/{id}/gasto, ordenados por campo y lote" } ]
}
```

Sin ciclos de esa campaña: 200 con `ciclos` vacío y totales en `"0"`. Errores: 422 "Falta el cultivo." / "Ese cultivo no existe." (`cultivo_id`), "Falta la campaña." / "La campaña es el año en que empieza, ..." (`campana`). 403 sin costos habilitados.

### `GET /api/establecimiento/gasto?campana=2026` · implementado

Todo lo gastado en un año agrícola (del 1/5 al 30/4), pedido del 15/12/2026: cada grano, los lotes en preparación empezados en esas fechas, los desmontes y lo usado de silobolsas, repuestos y otros, que acá **sí suman** (RN-15, RN-18, RF-19). El gasoil **no suma** (decisión del 21/12/2026): el precio de cada labor ya lo incluye. Sin `campana`, la actual. `total_ha_usd` es solo de los cultivos: lo gastado en los granos sobre `ha`, que son las de los ciclos con cultivo. Los lotes en preparación, los desmontes y lo usado suman en `total_usd` pero no ahí (24/12/2026).

`usos_usd` es lo usado de silobolsas, repuestos y otros en esas fechas, con el costo del momento (RN-10) y sin los anulados; `usos`, cuántos fueron, y `usos_sin_precio`, cuántos siguen sin precio (no suman: el total puede ser mayor; se completan solos cuando el producto tiene uno). Nunca entra en un lote ni en un grano (decisión del 27/12/2026). Con el IVA prendido, el suyo está en `iva`.

```json
{
  "campana": 2026, "nombre": "2026/27", "desde": "2026-05-01", "hasta": "2027-04-30",
  "produccion_usd": "2300.00",
  "desmontes_usd": "500.00", "desmontes_ha": "5.00",
  "usos_usd": "400.00", "usos": 1, "usos_sin_precio": 0, "total_usd": "3200.00",
  "ha": "105.00", "total_ha_usd": "21.90", "incompletas": 1,
  "pendientes": [ { "...": "como en el gasto del lote" } ],
  "campanas": [ { "...": "cada grano como en GET /api/campanas/gasto, sin ciclos; de mayor a menor gasto" } ],
  "en_preparacion": [ { "...": "cada ciclo en preparación como en GET /api/lotes/{id}/gasto" } ]
}
```

Errores: 422 en `campana` como arriba. 403 sin costos habilitados.

### `GET /api/gasto?desde=2026-11-01&hasta=2026-11-30&lote_id=uuid` · implementado

Lo gastado entre dos fechas (inclusive), por la fecha de cada carga. Con `lote_id`: las labores del lote y el embolsado de sus cosechas; los desmontes del lote vienen aparte en `desmontes` y no suman. Sin `lote_id`: todo el establecimiento, con los desmontes y lo usado de silobolsas, repuestos y otros sumados y sin el gasoil. Con `lote_id`, `usos_usd` y `usos` van en cero. `hasta` es hoy si no viene. `total_ha_usd` es sobre las ha limpias actuales (de los lotes de campos no archivados, sin `lote_id`).

```json
{
  "desde": "2026-11-01", "hasta": "2026-11-30", "lote": { "id": "uuid", "nombre": "Lote 1", "campo": "La Loma" },
  "servicios_usd": "1500.00", "insumos_usd": "800.00", "embolsado_usd": "0", "labores_usd": "2300.00",
  "desmontes_usd": "0", "usos_usd": "0", "usos": 0, "usos_sin_precio": 0, "total_usd": "2300.00", "ha": "105.00", "total_ha_usd": "21.90",
  "labores": 3, "incompletas": 1,
  "por_labor": [ { "...": "como en el gasto del lote" } ],
  "pendientes": [ { "...": "como en el gasto del lote" } ],
  "desmontes": [ { "id": "uuid", "fecha": "2026-11-10", "ha": "5.00", "costo_usd": "500.00" } ]
}
```

Errores: 422 "Falta la fecha desde.", "La fecha tiene que ser AAAA-MM-DD.", "Esa fecha no existe.", "La fecha desde no puede ser posterior a la fecha hasta.", "El período puede ser de hasta tres años." (`desde` o `hasta`), "Ese lote no existe." (`lote_id`, también de otro establecimiento). 403 sin costos habilitados.

## Valores de referencia (RF-37, RN-29) · pantalla 3

Piloto 1: precio del servicio de cada labor por ha (carpida manual incluida) y de la pulverización por equipo, todo en US$. "Otra" no tiene valor de referencia. El pago por día de los temporales ya no existe (decisión del 17/12/2026): la base archivó los que había, sin borrarlos.

### `GET /api/valores-referencia` · implementado

El valor vigente hoy de cada concepto; `null` si nunca se cargó.

```json
{
  "servicios": [
    { "tipo_labor": { "codigo": "siembra", "nombre": "Siembra" }, "valor": "45.0000", "vigente_desde": "2026-11-25" },
    { "tipo_labor": { "codigo": "pulverizacion_dron", "nombre": "Pulverización con dron" }, "valor": null, "vigente_desde": null },
    { "tipo_labor": { "codigo": "carpida", "nombre": "Carpida manual" }, "valor": "15.0000", "vigente_desde": "2026-12-17" }
  ],
  "equipos": [
    { "equipo": "mosquito", "nombre": "Mosquito", "tanque": "3000", "caldo": "100" },
    { "equipo": "dron", "nombre": "Dron contratado", "tanque": null, "caldo": null }
  ]
}
```

- `servicios`: un elemento por tipo de labor con costeo `por_ha` (las pulverizaciones, una por equipo; la carpida manual, como un servicio más); concepto `servicio_labor` o `pulverizacion` según el tipo. Usa `app.valor_referencia_vigente`. Ya no viene `pago_dia_temporal` (17/12/2026).
- `equipos` (23/12/2026): el tanque (litros) y el caldo (litros por ha) que se proponen en las órdenes para el plaguero. Vienen siempre los dos equipos; `null` si el dueño nunca los cargó.
- Los ve también el encargado, aunque no tenga costos habilitados (HU-08: ve precios de referencia); solo el dueño los cambia.

### `POST /api/valores-referencia` · implementado

Solo el dueño (403 `sin_permiso` "Solo el dueño puede cambiar los valores de referencia."). Guarda varios en una sola transacción (la pantalla de alta los carga todos juntos); cada uno es una fila nueva que rige desde hoy (la fecha la pone la base). Solo se mandan los que cambiaron.

```json
{
  "valores": [
    { "concepto": "servicio_labor", "tipo_labor": "siembra", "valor": "48" },
    { "concepto": "servicio_labor", "tipo_labor": "carpida", "valor": "15" }
  ],
  "equipos": [{ "equipo": "mosquito", "tanque": "3000", "caldo": "100" }]
}
```

`valores` y `equipos` son opcionales, pero tiene que ir algo en uno de los dos. Cada equipo lleva siempre el tanque y el caldo; también es una fila nueva y no cambia las órdenes ya hechas. Errores 422 de `equipos.<n>.tanque` y `equipos.<n>.caldo`: "Falta el tanque." · "El tanque tiene que ser un número." · "El tanque tiene que ser más que cero." (y lo mismo con el caldo) · "Ese equipo no existe." (`equipos.<n>.equipo`).

Todo en US$: `moneda` es opcional y solo `USD`; cualquier otra, 422 "Este valor va en US$." (`valores.<n>.moneda`).

Respuesta 200 con el `GET` actualizado. Al guardar, las labores con costo incompleto por falta de ese valor lo toman solas (RN-10, lo hace la base); las carpidas viejas con temporales no lo toman (conservan su costo). Errores 422 (`campo` = `valores.<n>.valor`, etc.): "Falta el valor." · "El valor tiene que ir como texto, por ejemplo \"12.5\"." · "El valor tiene que ser un número." · "El valor no puede ser negativo." · "Ese tipo de labor no tiene precio por ha." (`valores.<n>.tipo_labor`, también con "otra") · "Ese valor de referencia no existe." · "No hay ningún valor para guardar." · "Este valor va en US$." (`valores.<n>.moneda`) · "El pago por día de los temporales ya no se carga: la carpida manual va con su precio por ha." (`valores.<n>.concepto`, con `pago_dia_temporal`).

### `GET /api/referencias` y `PUT /api/referencias/{cultivo_id}` · implementados (26/12/2026; RF-37, RF-47, RN-29, RB-18)

Lo que se espera de cada cultivo, por ha. Los ve quien ve todo (los demás, 403) y los cambia solo el dueño.

```json
{
  "cultivos": [
    { "cultivo": { "id": "uuid", "nombre": "Soja" }, "malo": "1500", "normal": "2200", "bueno": "3000", "cosecha": "60", "precio": "300", "precio_desde": "2026-12-20", "flete": "56", "gasto_total": "320.5", "vigente_desde": "2026-12-26" }
  ]
}
```

- `malo`, `normal` y `bueno` en kg; van los tres o ninguno. Lo que el dueño no puso viene predeterminado, igual para todos los establecimientos: la cosecha (60) y el flete (56), en todos los cultivos, y los rindes, que en Cebada y Algodón son `null`.
- `precio` y `flete` (con la comisión), en US$ por tonelada: con ellos sale «¿Cuánto me deja?» con los datos del lote. `precio_desde`: el día que se cargó el último precio. El precio no tiene predeterminado: `null` hasta que se carga.
- `cosecha` y `gasto_total` en US$ por ha. El gasto total es el de toda la campaña **sin la cosecha ni el alquiler**.
- `vigente_desde` es `null` si el dueño nunca los cambió.
- El `PUT` lleva los siete valores (lo que falta vuelve a lo predeterminado) y crea una fila nueva. Responde 200 con el `GET`. Errores 422, con su `campo`: "Falta el rinde normal." · "El rinde bajo no puede ser más que el normal." · "El rinde bueno no puede ser menos que el normal." · "La cosecha no puede ser negativa." · "El gasto total tiene que ser un número." · "El precio de venta tiene que ser más que cero." · "Falta el precio de venta." (solo si ya había uno) · "Falta el flete y comisión. Si no pagás, poné 0." (solo si ya había uno y el cultivo no tiene predeterminado). 404 "Ese cultivo no existe."

## Productos y catálogo (RF-03, RN-13, RN-14, RN-30) · lo que usa el formulario de labores

### `GET /api/productos/buscar?texto=glifo&categoria=herbicida` · implementado

Busca en los productos del establecimiento y en el catálogo, por nombre o alias (`app.buscar_productos`, 8 resultados). `categoria` y `para` son opcionales. Con `texto` de menos de 2 letras responde `{ "resultados": [] }`.

```json
{
  "resultados": [
    {
      "producto_id": "uuid",
      "catalogo_id": "uuid",
      "origen": "propio",
      "nombre": "Glifosato 66%",
      "categoria": "herbicida",
      "unidad": "l",
      "cultivo": null,
      "kg_por_bolsa": null,
      "semillas_por_bolsa": null,
      "precio_usd": "4.2000",
      "precio_pendiente": false
    }
  ]
}
```

- `origen`: `propio` (ya está en el establecimiento: trae `producto_id`) o `catalogo` (todavía no: `producto_id` es `null`).
- `nombre`: el nombre visible de `buscar_productos` (con concentración y, si hace falta, formulación).
- `cultivo`, `kg_por_bolsa`, `semillas_por_bolsa`: solo semillas; el panel los usa para ofrecer kg/ha, bolsas/ha o semillas/ha y para avisar que la semilla va en una siembra de su cultivo (RN-13, RN-36). **Hoy `buscar_productos` no los devuelve: ver "Para back".**
- `precio_usd` y `precio_pendiente`: van para todos, también para el encargado sin costos (HU-08; decisión del 14/12/2026). Son el precio de referencia por unidad, no un costo: los costos totales siguen ocultos (RB-18). **Para back:** hoy se omiten si `visibilidad` es `sin_costos`.
- Sin `para`, devuelve lo que puede ser insumo de una labor: ni repuestos ni nada que se cuente por unidad (silobolsas, "otros" por unidad o por metro; RN-36). `para=compra` los incluye a todos (26/12/2026). Con `categoria`, devuelve esa categoría. Un producto propio y uno del catálogo con el mismo nombre vienen los dos si son de distinta categoría o unidad.
- Los repuestos traen además `modelo` y `rodado` (`null` si no lleva).

### `GET /api/productos/para-elegir` · implementado (21/12/2026)

Todos los insumos que se pueden elegir sin escribir el nombre, para la lista desplegable por categoría de labores y compras: `{ "productos": [ ... ] }`, con los mismos campos y permisos que `buscar`. Trae los productos activos del establecimiento y los del catálogo que todavía no tiene, por categoría y nombre. Sin `para`, sin repuestos ni lo que se cuenta por unidad o por metro (RN-36); con `para=compra`, todos. El panel la pide recién cuando la persona abre la lista.

### `POST /api/productos` · implementado

Agrega un producto propio que no está en el catálogo (HU-13). En el panel se ven solo nombre, categoría y unidad; el resto es opcional (RF-03).

```json
{
  "nombre": "Glifosato Premium",
  "categoria": "herbicida",
  "unidad": "l",
  "precio_usd": "5.1",
  "concentracion_pct": null,
  "cultivo_id": null,
  "kg_por_bolsa": null,
  "semillas_por_bolsa": null,
  "variedad": null,
  "tipo_repuesto": null,
  "modelo": null,
  "rodado": null
}
```

- **Categorías y unidades (26/12/2026):** herbicida, insecticida, fungicida, coadyuvante y fertilizante van en `l` o `kg`; `semilla`, en `bolsa`; `silobolsa` y `repuesto`, en `unidad`; `otro`, cualquier nombre en `l`, `kg`, `unidad` o `m` (metros). Lo que se cuenta por unidad o por metro no es insumo de una labor ni de una orden.
- **Repuesto (RF-19):** obligatorios `tipo_repuesto` (`cubierta`, `filtro`, `correa` u `otro`) y `modelo`; las cubiertas, además, `rodado`. Se distingue por nombre, modelo y rodado (26/12/2026; el tipo no cuenta). En las demás categorías esos tres campos se ignoran.
- `precio_usd` opcional: si no viene, queda pendiente para el dueño (RN-30).
- Semilla: unidad `bolsa` y obligatorios `cultivo_id` y `kg_por_bolsa` (el panel propone el peso típico del cultivo, RF-03).
- Solo quien ve los costos (el dueño, o el encargado con costos habilitados) puede mandar `precio_usd`: si no, 403 `sin_permiso` "Solo quien ve los costos puede poner el precio de un producto." (RN-30, RB-18). Sin precio, cualquiera puede agregarlo y queda pendiente.
- El nombre no se repite sin distinguir mayúsculas, tildes ni espacios de más. En silobolsas, repuestos y otros tampoco por singular o plural («Espejos» y «espejo»); lo que cambia una medida, un modelo o un vehículo es otro producto (26/12/2026).
- Respuesta 201 con el producto en el formato de un resultado de búsqueda (`origen: "propio"`).
- Errores 422 (con `campo`): "Falta el nombre." · "Ya hay un producto con ese nombre." · "Ya hay un producto con ese nombre, que se cuenta por unidad." (o la unidad en que esté) · "Falta la categoría." · "En metros se cuentan solo los otros." · "La semilla va en bolsas." · "Las silobolsas se cuentan por unidad." · "Los repuestos se cuentan por unidad." · "Por unidad se cuentan solo los repuestos, las silobolsas y los otros." · "Solo las semillas se cuentan en bolsas." · "Falta el tipo de repuesto." · "Falta el modelo del repuesto." · "Falta el rodado de la cubierta." · "Ya está «Filtro de aceite» como repuesto para ese modelo." (`modelo`) · "Falta el cultivo de la semilla." · "Falta el peso por bolsa." · "El precio no puede ser negativo.".

Un producto **del catálogo** no se agrega aparte: la labor lo manda con `catalogo_id` y el backend lo copia al establecimiento en la misma transacción (`app.producto_desde_catalogo`).

### `GET /api/productos` · implementado (13/12/2026)

Los productos del establecimiento, por categoría y nombre, para Stock de insumos y Calcular aplicación: `{ "productos": [ ... ] }`. Cada uno con los campos de `buscar` más `stock` (texto). `precio_usd` es el **precio de referencia**; `precio_usd` y `precio_pendiente` vienen para todos (decisión del 14/12/2026, ver "Para back"). Cambiarlo sigue siendo solo del dueño o del encargado con costos.

### `POST /api/productos/{id}/precio` · implementado (13/12/2026)

Cambia el **precio de referencia** de un producto cuando se quiera, tenga precio o esté pendiente (RN-30; decisión del 13/12/2026, `docs/decisiones-para-el-google-doc.md`). Pueden el dueño y el encargado con costos habilitados (`app.cambiar_precio_producto`). `{ "precio_usd": "5.1" }` → 204. Cada cambio queda como una fila nueva (`precio_producto`). Las labores y los usos cargados sin precio lo toman; los que ya tenían precio no cambian (RN-10). Errores: 403 "Solo el dueño o quien ve los costos puede cambiar el precio de un producto.", 422 "El precio no puede ser negativo.".

**Precio de referencia (decisión del 13/12/2026):** ya no es un promedio ponderado. Es lo último informado: una compra con precio o un cambio desde esta pantalla (por fecha de la compra y, el mismo día, lo último cargado). Una compra sin precio se valúa al de referencia.

## Labores (RF-08 a RF-10, RF-27, RN-11, RN-13, RN-17, RN-34 a RN-36) · pantalla 4

Una labor se edita con `POST /api/labores/{id}/editar` (28/12/2026): por dentro se anula y se carga la corregida (RN-35). Operaciones nuevas en `micampo/operaciones/labores.py`, las mismas que usa el bot.

### Cuerpo de una labor

```json
{
  "lote_id": "uuid",
  "fecha": "2026-12-02",
  "tipo": "pulverizacion_mosquito",
  "ha": "120",
  "cultivo_id": null,
  "distancia_surcos_cm": null,
  "resiembra": false,
  "descripcion": null,
  "contratado": false,
  "costo_real": null,
  "insumos": [
    { "producto_id": "uuid", "catalogo_id": null, "dosis_ha": "2.5", "cantidad": null, "unidad": "l" }
  ]
}
```

| Campo | Cuándo |
|---|---|
| `tipo` | `codigo` de `tipo_labor`. En pulverización el panel muestra "Pulverización" con el equipo aparte (mosquito marcado por defecto, selectiva, dron o avión; la selectiva es `pulverizacion_selectiva`, con mosquito y su propio precio) y manda el código del equipo elegido (RN-11). Dron o avión se cargan sin tenerlos como propios ni marcar "contratada" (decidido el 15/12/2026). |
| `ha` | Texto. El panel propone las ha limpias del ciclo del lote; como máximo esas (RN-34). |
| `cultivo_id` | Solo y obligatorio en la siembra. El panel lo completa con el cultivo de la semilla si hay una. |
| `distancia_surcos_cm` | Opcional, solo en la siembra: texto, en cm, de 15 a 100, con un decimal (`"52"`, `"17.5"`). Sin el dato, `null` u omitido. No cambia costos ni stock (pedido del 17/12/2026). |
| `resiembra` | Opcional, `false` si falta. Solo con `tipo` `siembra`: marca que es una resiembra (pedido del 20/12/2026). Mismas reglas, precio y ciclo que la siembra; `tipo.nombre` vuelve "Resiembra". En el panel es una opción propia de "¿Qué se hizo?" y las ha se escriben, no se propone todo el lote. En otra labor: 422 "La resiembra se indica solo en la siembra." (`resiembra`). |
| `notas` | Opcional, solo en la siembra (y la resiembra): texto de hasta 500 caracteres, por ejemplo `"11 semillas por metro"`. Vacío, `null` u omitido es sin notas. No cambia costos ni stock (pedido del 21/12/2026). También viene en `revisar`. En otra labor: 422 "Las notas se indican solo en la siembra." (`notas`). |
| `descripcion` | Obligatoria en "otra"; en las demás, `null`. |
| `contratado` | "Contraté el servicio". Habilita `costo_real` en las labores por ha con implemento y permite pulverizar con un equipo que el establecimiento no tiene. |
| `costo_real` | `{ "importe": "12", "por": "ha" \| "total", "moneda": "USD" \| "ARS", "tipo_cambio": null }`. En las labores por ha, solo si `contratado`, **salvo la carpida manual**, que lo acepta siempre (17/12/2026). En "otra" es la única forma de costearla. No se manda `tipo_cambio`: en pesos va siempre el tipo de cambio actual, sea cual sea la fecha de la labor (RN-01, RN-16; decisión del 4/12/2026). Si viene con valor, 422. Va a `precio_ha_declarado` o `costo_declarado`. |
| `insumos` | Lista, puede ir vacía. Cada uno con `producto_id` (propio) o `catalogo_id` (del catálogo), y `dosis_ha` o `cantidad` (no las dos). `unidad`: la del producto; en semillas además `kg` o `semilla` (semillas/ha, solo si tiene semillas por bolsa) (RN-13). |

Costeo de la carpida manual y de "otra" (RN-17, RF-27; decisión del 17/12/2026):

- **Carpida manual:** con `costo_real` (por ha o total), o sin nada: usa el precio por ha de referencia actual de la carpida (RN-29). Sin referencia ni `costo_real`, se guarda con costo incompleto, con el aviso de las labores por ha; cuando el dueño cargue el valor, la toma sola (RN-10).
- **"Otra":** con `costo_real`; sin él, costo incompleto.
- **`temporales` y `personal_propio` ya no se cargan.** `temporales` con cualquier valor que no sea `null` da 422 "Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de referencia." (`campo` `temporales`). `personal_propio: true` da 422 "El personal propio ya no se carga: la carpida manual va con el costo o con su precio por ha de referencia." (`campo` `personal_propio`). `temporales: null` y `personal_propio: false` (u omitidos) se aceptan, para no romper un panel que todavía los mande.

### `POST /api/labores/revisar` · implementado

Valida todo sin escribir y devuelve lo que se va a guardar, para mostrarlo antes de confirmar.

```json
{
  "lote": { "id": "uuid", "nombre": "Lote 4", "campo": "La Loma" },
  "fecha": "2026-12-02",
  "tipo": { "codigo": "pulverizacion_mosquito", "nombre": "Pulverización con mosquito", "equipo": "mosquito" },
  "ha": "120.00",
  "distancia_surcos_cm": null,
  "ciclo": { "nombre": "Soja 2026/27", "ha_limpias": "120.00", "nuevo": false },
  "contratado": false,
  "insumos": [
    {
      "producto": { "id": "uuid", "catalogo_id": null, "nombre": "Glifosato 66%", "unidad": "l" },
      "dosis_ha": "2.5000",
      "unidad_dosis": "l",
      "cantidad_producto": "300.000",
      "stock_despues": "-20.000",
      "precio_unitario_usd": "4.2000",
      "costo_usd": "1260.00"
    }
  ],
  "costos": {
    "precio_servicio_ha_usd": "12.0000",
    "costo_servicio_usd": "1440.00",
    "costo_insumos_usd": "1260.00",
    "costo_total_usd": "2700.00",
    "costo_total_ha_usd": "22.50",
    "costo_incompleto": false
  },
  "avisos": ["Ojo: el stock de Glifosato 66% queda en -20 l."]
}
```

- `ciclo.nuevo`: `true` si la labor abre un ciclo nuevo en preparación.
- Insumos: siempre la dosis por ha **y** la cantidad total en la unidad del producto, calculada con las ha de la labor (RN-13, la confirmación muestra las dos).
- `costos`, `precio_unitario_usd` y `costo_usd` se omiten si `visibilidad` es `sin_costos` (RB-18, HU-08).
- Avisos (no frenan; "Guardar igual" o "Corregir"):
  - Stock negativo (RN-32): "Ojo: el stock de Glifosato 66% queda en -20 l."
  - Insumo sin precio (RN-10): "Glifosato Premium no tiene precio: la labor queda con costo incompleto hasta que el dueño lo cargue."
  - Sin valor de referencia (RN-10, RN-29): "No hay precio de referencia para Siembra: la labor queda con costo incompleto hasta que se cargue."
  - Carpida manual sin `costo_real` ni valor de referencia: el de "Sin valor de referencia" ("No hay precio de referencia para Carpida manual: …").
  - "Otra" sin `costo_real` (RN-17): "La labor queda con costo incompleto: falta el costo de lo que se hizo."
- `temporales` (`null`) y `personal_propio` (`false`) siguen en la respuesta de `revisar`, siempre vacíos en una labor nueva.

  Los avisos de costo incompleto los ve también el encargado sin costos: no muestran importes.

Errores 422, con `campo` y, cuando el panel puede ofrecer una salida, `codigo` (**nuevo**: el cuerpo de error suma `codigo`, opcional):

| Caso | Mensaje | `codigo` |
|---|---|---|
| Sin lote / lote inexistente | Falta el lote. / El lote no existe. | |
| Sin fecha / mal escrita / futura | Falta la fecha. / La fecha tiene que ser AAAA-MM-DD. / La fecha de la labor no puede ser futura. | |
| Sin tipo / tipo inexistente | Falta el tipo de labor. / Ese tipo de labor no existe. | |
| Sin ha / mal escritas / cero o negativas | Faltan las ha. / Las ha tienen que ir como texto, por ejemplo "12.5". / Las ha tienen que ser más que cero. | |
| Más ha que las limpias (RN-34) | El lote tiene 120 ha limpias en este ciclo y la labor dice 130 ha. | `ha_de_mas` |
| Siembra sin cultivo / cultivo en otra labor | Falta el cultivo de la siembra. / El cultivo se indica solo en la siembra. | |
| Distancia entre surcos en otra labor / fuera de rango / mal escrita (`distancia_surcos_cm`) | La distancia entre surcos se indica solo en la siembra. / La distancia entre surcos va de 15 a 100 cm. / La distancia entre surcos tiene que ser un número. / La distancia entre surcos tiene que ir como texto, por ejemplo "12.5". | |
| "Otra" sin descripción | Una labor "otra" lleva una descripción de lo que se hizo. | |
| Costo real sin "contraté" (no aplica a la carpida manual ni a "otra") | El costo real del servicio se carga solo si la labor fue contratada. | |
| `temporales` con algún valor (17/12/2026) | Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de referencia. | |
| `personal_propio: true` (17/12/2026) | El personal propio ya no se carga: la carpida manual va con el costo o con su precio por ha de referencia. | |
| Pesos sin ninguna cotización (antes de la primera descarga) | Todavía no hay tipo de cambio cargado. | `costo_real.moneda` |
| Ciclo cerrado (RN-02, HU-20) | La labor del 02/12/2026 cae en el ciclo de Soja 2025/26 del lote, cerrado el 10/04/2026: solo el dueño puede reabrirlo. | `ciclo_cerrado` |
| Siembra con otro ciclo abierto (RN-02) | El lote tiene abierto el ciclo de Maíz 2025/26: hay que cerrarlo antes de sembrar Soja. | `otro_ciclo_abierto` |
| Insumo sin producto / inexistente | Falta el producto. / El producto no existe. | |
| Repuesto como insumo (RN-36) | Los repuestos no son insumos de una labor: se cargan como uso de repuesto. | |
| Algo que se cuenta por unidad como insumo (26/12/2026) | Silobolsa 9x75 se cuenta por unidad: no es un insumo de una labor. | `insumos.<n>.producto_id` |
| Semilla fuera de su siembra (RN-36) | La semilla DM 46i20 solo se usa en una siembra de su cultivo. | |
| Dosis y cantidad juntas / ninguna | Se carga la dosis por ha o la cantidad total, no las dos. / Falta la dosis o la cantidad. | |
| Unidad que no corresponde | Glifosato 66% se carga en l, no en kg. | |
| Semillas/ha sin semillas por bolsa | DM 46i20 no tiene cargadas las semillas por bolsa: cargá la dosis en bolsas o en kg. | |

`campo` en los insumos: `insumos.<n>.producto_id`, `insumos.<n>.dosis_ha`, etc. Con `otro_ciclo_abierto` el panel ofrece "Cerrar el lote y seguir" (equivale a la pregunta del bot): llama a `POST /api/lotes/{id}/cerrar` y vuelve a revisar.

### `POST /api/labores` · implementado

Un mismo producto del catálogo repetido en las líneas se copia una sola vez al establecimiento. Los valores de referencia (precio del servicio por ha) son los **actuales**, aunque la labor tenga una fecha anterior (RN-29, 28/12/2026). Al editar una ya cargada se conserva el que tenía. El costo de lo ya cargado no cambia (RN-10).

El mismo cuerpo, con `Idempotency-Key`. Una sola transacción: copia los productos del catálogo, inserta la labor y sus insumos (descuentan stock); los costos los calcula y guarda la base (RN-10, RNF-01). Respuesta 201 con la labor en el formato de la lista más `avisos`: los mismos textos que `revisar`, calculados al guardar (pueden cambiar si hubo otra carga en el medio; RN-32). No llevan importes. Un reintento con la misma clave devuelve los mismos.

### La misma labor en varios lotes: `POST /api/labores/varias/revisar` y `POST /api/labores/varias` · implementados (26/12/2026; RF-08)

Queda una carga por lote (decisión del 21/12/2026), cada una con su ciclo, su stock y su costo, y se anula por separado. El cuerpo es el de una labor, con `lotes` en lugar de `lote_id` y `ha`:

```json
{ "lotes": [{ "lote_id": "uuid", "ha": "120" }, { "lote_id": "uuid", "ha": "80" }], "fecha": "2026-12-02", "tipo": "...", "...": "lo demás, igual" }
```

Todo va en una sola transacción: **se cargan todos los lotes o ninguno** (RNF-01), y `POST /api/labores/varias` lleva una sola `Idempotency-Key`. Hasta 100 lotes, sin repetidos.

Reparto:

| Lo dicho | Cómo va a cada lote |
|---|---|
| `dosis_ha` | La misma en todos; la cantidad sale de las ha de cada uno. |
| `cantidad` (total) | Según las ha, con 3 decimales; las partes suman exactamente el total. |
| `cantidad` de un producto en bolsas (en bolsas, kg o semillas) | En bolsas enteras según las ha: se descuentan las mismas bolsas que si fuera un solo lote, no una de más por lote. |
| `costo_real` por `ha` | El mismo precio en todos. |
| `costo_real` por `total` | Según las ha, con 2 decimales, en la moneda dicha; las partes suman exactamente el total. |

`revisar` responde `{ "labores": [ como en /labores/revisar, con "avisos": [] ], "avisos": [...] }`; guardar responde `{ "labores": [ como en la lista ], "avisos": [...] }` (201). Las labores van en el orden pedido. Los avisos de todos los lotes van juntos: el de stock una vez por producto, con lo que queda al final; uno que vale solo para algunos lotes los nombra. Sin costos (RB-18) se omiten los importes, también `costo_real` con la parte de cada lote.

Errores: los de una labor. Los que son de un lote dicen cuál en el mensaje ("Lote 2 (La Loma): …") y en `campo`: `lotes.<n>.lote_id` o `lotes.<n>.ha` (el de ciclo cerrado conserva `fecha`). Además: "Elegí al menos un lote." y "Los lotes tienen que ir en una lista." (`lotes`), "Hay un lote repetido." (`lotes.<n>.lote_id`) y "No alcanza para los 3 lotes: las bolsas van enteras. Cargá la dosis por ha o cada lote por separado." (`insumos.<n>.cantidad`).

### `GET /api/labores?desde=AAAA-MM-DD&hasta=AAAA-MM-DD&lote_id=uuid` · implementado

Labores vigentes (sin anuladas) entre dos fechas, inclusive, de la más nueva a la más vieja. Sin fechas: los últimos 30 días, como lluvias, con los mismos errores de fechas. `lote_id` es opcional.

```json
{
  "desde": "2026-11-03",
  "hasta": "2026-12-03",
  "labores": [
    {
      "id": "uuid",
      "fecha": "2026-12-02",
      "lote": { "id": "uuid", "nombre": "Lote 4", "campo": "La Loma" },
      "ciclo": { "id": "uuid", "nombre": "Soja 2026/27", "estado": "abierto" },
      "tipo": { "codigo": "pulverizacion_mosquito", "nombre": "Pulverización con mosquito", "equipo": "mosquito" },
      "ha": "120.00",
      "distancia_surcos_cm": null,
      "resiembra": false,
      "descripcion": null,
      "contratado": false,
      "personal_propio": false,
      "temporales": null,
      "insumos": [
        { "producto": { "id": "uuid", "nombre": "Glifosato 66%", "unidad": "l" }, "dosis_ha": "2.5000", "unidad_dosis": "l", "cantidad_producto": "300.000", "precio_unitario_usd": "4.2000", "costo_usd": "1260.00" }
      ],
      "costos": { "precio_servicio_ha_usd": "12.0000", "costo_servicio_usd": "1440.00", "costo_insumos_usd": "1260.00", "costo_total_usd": "2700.00", "costo_total_ha_usd": "22.50", "costo_incompleto": false },
      "costo_real": null,
      "origen": "panel",
      "creado_por": { "id": "uuid", "nombre": "Juan Pérez" },
      "creado_en": "2026-12-02T21:14:00-03:00",
      "puede_anular": true
    }
  ]
}
```

- `temporales` y `personal_propio`: **solo en labores cargadas antes del 17/12/2026, para leer** (RN-10: su costo quedó fijo). En las nuevas, `null` y `false`. `temporales`: `{ "personas": 3, "dias": "2.00", "pago_dia": "30000.0000", "moneda": "ARS", "tipo_cambio": "1200.0000", "costo_usd": "50.00" }`. `pago_dia` es lo dicho en la labor (`null` si salió del pago por día de referencia de entonces); `moneda` y `tipo_cambio`, los de la labor. El panel las muestra tal cual ("3 temporales, 2 días, $ 30.000 por día"), sin dejar cargarlas ni cambiarlas. Lo mismo en el historial del lote.
- Sin costos (`sin_costos`): se omiten `costos`, `costo_real`, en los temporales `pago_dia`, `moneda`, `tipo_cambio` y `costo_usd`, y en los insumos `precio_unitario_usd` y `costo_usd`.
- `distancia_surcos_cm`: solo en una siembra, si se dijo (`"52.0"`); si no, `null`. La ven todos los roles. También viene en `revisar` y en el historial del lote.
- `notas`: solo en una siembra, si hay; si no, `null`. Las ven todos los roles.
- `unidad_dosis`: la unidad en que se cargó (la de `dosis_ha`); `cantidad_producto` va en la del producto (RN-13).
- `costo_real`: lo dicho en la carga (`importe`, `por`, `moneda`, `tipo_cambio`), para que se vea el original en pesos (RN-01).
- `puede_anular`: el dueño, cualquiera; el encargado, solo las suyas; nadie si el ciclo está cerrado.
- `creado_por`: igual que en lluvias.

### `POST /api/labores/{id}/anular` · implementado

`{ "motivo": "Me equivoqué de lote" }` (opcional, como en lluvias) → 204. Revierte stock y costos (RN-09, RF-13; lo hace la base). Errores: 404 "La labor no existe o ya está anulada.", 403 `sin_permiso` "Solo podés anular las labores que cargaste vos.", 422 "La labor es del ciclo de Soja 2025/26, que está cerrado: solo se anula si el dueño lo reabre." (`codigo` `ciclo_cerrado`), "El motivo tiene que ser un texto.".

Si al anular el stock de un insumo queda negativo, el backend no avisa: la base lo marca para revisar (RN-32), y se verá en la pantalla de stock.

### `POST /api/labores/{id}/editar/revisar` y `POST /api/labores/{id}/editar` · implementado (28/12/2026)

Edita una labor de cualquier fecha, con los permisos de anular (`puede_anular`). Para la persona es editar; por dentro se anula con motivo "Editada" y se carga corregida en la misma transacción (RN-09, RN-35), así que **vuelve con otro `id`**. El cuerpo es el de `POST /api/labores` con todos los datos, más `mantener_costo`.

- `mantener_costo: true`: no se escribió un costo nuevo y vale el que tenía, también para quien no lo ve y aunque cambie `contratado`; va con `costo_real` en `null`. Para quien no ve costos es así aunque no se mande, si no viene un `costo_real`. Si vienen los dos, 422 "El costo se mantiene o se cambia, no las dos.".
- **Precio del servicio (dueño, 28/12/2026):** se conserva el que tenía, aunque cambien la fecha, las ha, el lote o `contratado` y aunque la referencia ya sea otra. Si viene `costo_real`, vale ese. Si cambia el `tipo` (también el equipo de una pulverización) y no viene `costo_real`, va el de referencia actual, también con `mantener_costo: true`. Con `mantener_costo: false` y sin `costo_real`, un costo dicho se saca y va el de referencia actual. Un costo dicho como total sigue siendo ese total aunque cambien las ha.
- **Campaña:** la siembra del mismo cultivo conserva la de su ciclo solo si la fecha sigue en el mismo año agrícola; si no, sale de la primera siembra del ciclo (RN-31).
- Al editar, `costo_real` se admite también con servicio propio, para arreglar un valor mal cargado. Al cargar, no.
- Lo que no se toca conserva su valor (RN-10): el precio de cada insumo que sigue y el dólar de un costo en pesos que no se cambió.
- La orden de la que salió sigue hecha si no cambian el lote ni la labor; si cambian, vuelve a quedar pendiente y se avisa.

`revisar` devuelve lo de `POST /api/labores/revisar` más `cambios` (como en `edicion`). `editar` devuelve 200 con la labor y sus `avisos`, y lleva clave contra duplicados. Errores: los de cargar y los de anular, y 422 "No cambiaste nada.".

## Combustible (decisiones del 4/12, 21/12 y 23/12/2026; RF-45, RN-01, RN-16, RN-32) · gasoil comprado y traído

Cada carga dice qué fue (`tipo`):

| `tipo` | Qué es | Saldo a favor |
|---|---|---|
| `compra` | Se compró y falta que lo traigan | suma |
| `entrega` | Lo trajeron, llegó o se retiró | resta |
| `compra_entregada` | Se compró y lo trajeron en el momento | no cambia |

El **saldo a favor** es lo comprado que falta que traigan: la suma de las cargas vigentes. No es lo que hay en el tanque. Puede ser negativo, si trajeron más de lo cargado como compra: se guarda igual y se avisa (RN-32). Lo cargado antes del 23/12/2026 quedó como `compra_entregada`, salvo dos cargas de La Victoria (migración `20261223180000`).

Es una **nota informativa**: litros y fecha, con el precio opcional en la compra. No es stock ni **suma a ningún costo**, porque el precio de referencia de cada labor ya incluye el combustible (RN-11). Solo gasoil. Lo cargan el dueño y el encargado. El encargado sin costos (`sin_costos`) ve las cargas, los litros y el saldo, pero no `moneda`, `precio_litro`, `importe_total`, `tipo_cambio`, `total_usd` ni `precio_litro_usd` (RB-18).

### Cuerpo

```json
{ "tipo": "compra", "fecha": "2026-12-04", "litros": "5000", "proveedor": "YPF Agro",
  "precio_litro": "2050", "importe_total": null, "moneda": "ARS", "precio_con_iva": true }
```

`precio_con_iva` dice si el precio trae el IVA adentro; sin mandarlo, sí. Se guarda siempre, con el IVA prendido o apagado (422 "Decí si el precio es con IVA o sin IVA."). El precio se guarda como se dijo. Con el IVA prendido, la revisión, la carga y la lista traen `iva` (y `precio_con_iva`) si hay precio; al revisar en pesos, los importes en US$ van en `null`, porque todavía no se tomó el tipo de cambio.

`tipo` es obligatorio. `proveedor` es opcional: una nota, el saldo es uno solo. El precio es opcional y va solo en la compra: `precio_litro` o `importe_total` (el de la factura), uno de los dos o ninguno. `moneda` es `ARS` por defecto, o `USD`. En pesos la base usa el tipo de cambio actual: no se manda `tipo_cambio`. Fecha sin futuro.

### `POST /api/combustible/revisar` · implementado

200 con lo que se va a guardar: `{ "tipo", "fecha", "litros": "5000.00", "moneda", "precio_litro": "2050.0000", "importe_total": null, "proveedor" }`. Errores 422: "Decí si compraste el gasoil o si te lo trajeron." (`tipo`) · "El precio va en la compra, no en lo que trajeron." (`precio_litro`) · "El tipo tiene que ser un texto." / "El proveedor tiene que ser un texto." (el campo) · "Va el precio por litro o el total, no los dos." / "El precio por litro tiene que ser más que cero." (`precio_litro`) · "El total tiene que ser más que cero." (`importe_total`) · "Faltan los litros." / "Los litros tienen que ser más que cero." / "Los litros tienen que ser un número." (`litros`) · "Elegí la moneda del precio." (`moneda`) · "La fecha de la carga no puede ser futura." / "Falta la fecha." (`fecha`) · "El tipo de cambio no se carga: se usa el actual." (`tipo_cambio`) · "Todavía no hay tipo de cambio cargado." (`moneda`, solo antes de la primera descarga).

### `POST /api/combustible` · implementado (con clave contra duplicados)

201 con la carga:

```json
{ "id": "uuid", "tipo": "compra", "fecha": "2026-12-04", "litros": "5000.00", "proveedor": "YPF Agro",
  "saldo": "8500.00", "moneda": "ARS", "precio_litro": "2050.0000",
  "importe_total": "10250000.00", "tipo_cambio": "1640.0000", "total_usd": "6250.00", "precio_litro_usd": "1.2500",
  "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" }, "creado_en": "2026-12-04T10:00:00-03:00",
  "puede_anular": true }
```

`saldo` es lo que quedaba a favor después de esa carga, por fecha y orden de carga; `null` si está anulada. `precio_litro` e `importe_total` van los dos, el dicho y el calculado, en la moneda de la carga. Sin precio, `precio_litro`, `importe_total`, `tipo_cambio`, `total_usd` y `precio_litro_usd` van en `null`.

### `GET /api/combustible?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` · implementado

Por defecto, los últimos 30 días. De la más nueva a la más vieja, sin anuladas:

```json
{ "desde": "2026-11-05", "hasta": "2026-12-04",
  "saldo": { "a_favor": "45000.00", "comprado": "60000.00", "traido": "15000.00", "tope": "60000.00", "nivel": 75 },
  "comprado": "60000.00", "traido": "15000.00", "total_usd": "75000.00", "cargas": [] }
```

- `saldo` es **de siempre**, no del período. `tope` es lo que había a favor después de la última compra y `nivel`, qué parte queda, de 0 a 100 (mínimo 1 si queda algo; 0 sin nada a favor o en negativo): hasta dónde va lleno el tanque de la pantalla.
- `comprado` y `traido` de afuera son del período; una `compra_entregada` cuenta en los dos. `total_usd` suma solo las que tienen precio.

### `POST /api/combustible/{id}/anular` · implementado

`{ "motivo": "..." }` (opcional) → 204. 404 "La carga de combustible no existe o ya está anulada." · 403 "Solo podés anular las cargas de combustible que hiciste vos.".

## Compras de insumos (RF-04, RF-05, RN-01, RN-04, RN-09, RN-16, RB-18, RB-19, RB-28, RB-29) · carga de compras

Una compra tiene fecha, moneda, proveedor opcional y uno o más productos con su cantidad y, si se dice, su precio por unidad. Usa las mismas operaciones y validaciones que el bot (`micampo/operaciones/compras.py`): los mismos números (HU-07). Suma stock y, con precio, el precio de referencia del producto pasa a ser ese; sin precio, la línea se valúa al de referencia (RN-04, decisión del 13/12/2026). En pesos, la base usa el tipo de cambio actual y guarda el monto original (RN-01, RN-16). Lo cargan el dueño y el encargado. Para corregir una compra se anula y se vuelve a cargar (RN-09).

### Cuerpo

```json
{
  "fecha": "2026-12-03", "moneda": "USD", "proveedor": "Agro Sur", "precios_con_iva": false,
  "items": [
    { "producto_id": "uuid", "cantidad": "200", "precio_unitario": "4.5" },
    { "catalogo_id": "uuid", "cantidad": "10" },
    { "nuevo": { "nombre": "Zorzal", "categoria": "insecticida", "unidad": "l" }, "cantidad": "5", "precio_unitario": "12" }
  ]
}
```

- `moneda`: `USD` por defecto, o `ARS`. No se manda `tipo_cambio` (422 "El tipo de cambio no se carga: se usa el actual."). Fecha sin futuro. `proveedor` es opcional (hasta lo que acepte la base; vacío = `null`). Hasta 50 productos.
- `precios_con_iva`: si los precios traen el IVA adentro; sin mandarlo, no (422 "Decí si los precios son con IVA o sin IVA."). Si lo traen, se guarda el precio sin IVA en `precio_unitario`, que es el que va a la referencia y a los costos, y el dicho en `precio_con_iva`. Con el IVA prendido, la respuesta trae `iva` y cada renglón su `precio_con_iva` (`null` si se dijo sin IVA).
- Cada renglón lleva **uno** de: `producto_id` (del establecimiento), `catalogo_id` (se agrega al establecimiento al cargar, RB-19) o `nuevo` (se crea en la misma transacción que la compra, **sin precio**: queda pendiente para el dueño, RB-28, RN-30). Con `precio_unitario` en una compra, el precio del producto nuevo pasa a ser ese. `nuevo` lleva lo mismo que `POST /api/productos` sin `precio_usd`: `nombre`, `categoria`, `unidad` y, según la categoría, `cultivo_id`, `kg_por_bolsa`, `semillas_por_bolsa`, `variedad`, `concentracion_pct`, `tipo_repuesto`, `modelo`, `rodado`.
- **Comprar lo repetido (26/12/2026):** si un `nuevo` de categoría `silobolsa`, `repuesto` u `otro` ya está (mismo nombre sin distinguir mayúsculas, tildes ni singular o plural; en repuestos, además, mismo modelo y rodado) y en la misma unidad, no se crea otro: la compra se suma a ese. Con otra unidad es un error. El modelo se compara tal cual («Ranger XLS» no es «Ranger XL»). Si puede ser más de uno de los propios, 422: "Tenés más de un producto que puede ser «…»: elegí cuál de la lista."
- En los renglones, los repuestos traen en `producto` también `modelo` y `rodado`.
- `cantidad` va en la unidad del producto (litros, kilos, bolsas, unidades, metros), como texto; `precio_unitario`, por esa unidad y en la moneda de la compra, como texto. Los precios de la respuesta van con 4 decimales, o con 8 si los necesitan (30,55 la tonelada son `"0.03055000"` el kilo).

### `POST /api/compras/revisar` · implementado

200 con lo que quedaría, sin guardar nada (ni la compra ni los productos nuevos):

```json
{
  "fecha": "2026-12-03", "moneda": "USD", "proveedor": "Agro Sur", "tipo_cambio": null, "monto_ars": null, "total_usd": "900.00", "original": null,
  "items": [
    { "producto": { "id": "uuid", "nombre": "Glifosato 48%", "unidad": "l" }, "cantidad": "200.000",
      "precio_unitario": "4.5000", "precio_unitario_usd": "4.5000", "precio_de_referencia": false,
      "stock": "200.000", "precio_promedio_usd": "4.5000", "referencia_anterior_usd": "4.0000", "alta": null }
  ],
  "avisos": [ { "producto": "Glifosato 48%", "texto": "Glifosato 48%: ¿US$ 40,00 por litro? El promedio es US$ 4,00." } ]
}
```

- `stock` y `precio_promedio_usd`: cómo quedan después de la compra; `referencia_anterior_usd`, el precio de referencia de antes (para mostrar "pasa de US$ 4 a US$ 4,5").
- `precio_de_referencia`: `true` si no se dijo precio y la línea se valuó al de referencia.
- `alta`: `"catalogo"` (se agrega del catálogo, RB-19), `"nuevo"` (se crea, RB-28), `"existente"` (vino como `nuevo` pero ya estaba: se suma a ese) o `null` (se eligió uno de los propios): para decirlo en la confirmación.
- `avisos` (RB-29): un precio que se aleja más de 5 veces, arriba o abajo, del promedio (o del catálogo si no hay promedio). **No frena la carga.** Para quien no ve costos, el texto es "El precio de Glifosato 48% se aleja mucho de lo habitual." (sin la referencia).
- Errores 422: "Falta al menos un producto." / "Los productos tienen que ir en una lista." / "Una compra lleva hasta 50 productos." (`items`) · "Falta el producto." / "Va un producto, uno del catálogo o uno nuevo; no más de uno." (`items.N.producto`) · "El producto no existe." (`items.N`, `items.N.producto_id` o `items.N.catalogo_id`; también si es de otro establecimiento) · "Falta la cantidad." / "La cantidad tiene que ser más que cero." (`items.N.cantidad`) · "El precio no puede ser negativo." (`items.N.precio_unitario`) · los errores del producto nuevo con el campo `items.N.nuevo.<campo>` (por ejemplo "Falta el cultivo de la semilla." en `items.N.nuevo.cultivo_id`) · "Elegí la moneda del precio." (`moneda`) · "La fecha de la compra no puede ser futura." / "Falta la fecha." (`fecha`) · "Todavía no hay tipo de cambio cargado." (`moneda`).

### `POST /api/compras` · implementado (con clave contra duplicados)

201 con la compra (`Idempotency-Key` obligatorio, como en las demás cargas):

```json
{
  "id": "uuid", "fecha": "2026-12-03", "moneda": "USD", "proveedor": "Agro Sur", "tipo_cambio": null, "monto_ars": null, "total_usd": "900.00", "original": null,
  "items": [ { "producto": { "id": "uuid", "nombre": "Glifosato 48%", "unidad": "l" }, "cantidad": "200.000", "precio_unitario": "4.5000", "precio_unitario_usd": "4.5000", "precio_de_referencia": false, "stock": "200.000", "precio_promedio_usd": "4.5000" } ],
  "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" }, "creado_en": "2026-12-03T10:00:00-03:00", "puede_anular": true
}
```

**`original` (28/12/2026, RN-01):** `{ "monto_ars": "1624000.00", "tipo_cambio": "1624.0000", "fuente": "factura" }` si el bot cargó en dólares una factura en pesos: el total del papel, con impuestos, y el cambio que dice. `null` en las demás, y en las cargadas antes de este dato. Es informativo: la compra sigue en `USD`, con `tipo_cambio` y `monto_ars` en `null`, y `total_usd` no sale de ahí. No se manda en el cuerpo. Va en toda respuesta con una compra, también en el historial; un backend anterior no lo trae.

En pesos: `moneda` `"ARS"`, `tipo_cambio` el actual y `monto_ars` el original; `precio_unitario` es en pesos y `precio_unitario_usd`, en dólares. `stock` es el de ahora (no el de entonces).

### `GET /api/compras?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` · implementado

Por defecto, los últimos 30 días. `{ "desde", "hasta", "total_usd": "900.00", "compras": [...] }`, cada una como arriba, de la más nueva a la más vieja, sin anuladas. 422 "La fecha desde no puede ser posterior a la fecha hasta.".

### `POST /api/compras/{id}/anular` · implementado

`{ "motivo": "..." }` (opcional) → 204. Revierte el stock de cada producto y el precio de referencia vuelve al anterior (RN-04, RN-09; lo hace la base). Los productos que se crearon o agregaron con la compra **quedan** en el establecimiento. 404 "La compra no existe o ya está anulada." · 403 `sin_permiso` "Solo podés anular las compras que cargaste vos." · 422 "El motivo tiene que ser un texto.".

### Sin costos (RB-18)

El encargado sin costos (`sin_costos`) carga y ve las compras, los productos y las cantidades, pero no `moneda`, `tipo_cambio`, `monto_ars`, `original`, `total_usd`, `precio_unitario`, `precio_unitario_usd`, `precio_promedio_usd`, `referencia_anterior_usd` ni `precio_de_referencia`. Si manda `precio_unitario`, se guarda igual (es su dato), pero no lo ve de vuelta. Un reintento con la misma clave sale sin importes si quien reintenta ya no los ve.

### Para front

- Hace falta un buscador de producto en el renglón: ya existe `GET /api/productos/buscar` con `para=compra` (devuelve `producto_id` o `catalogo_id`, y `origen`); si no hay resultado, ofrecer "Crear producto nuevo" con categoría y unidad (y cultivo y peso por bolsa en semillas) y mandarlo como `nuevo`.
- La confirmación muestra `avisos` y, para quien ve costos, el precio de referencia que se va a pisar (`referencia_anterior_usd` → `precio_promedio_usd`).

## Desmonte (RF-02, RN-18, RN-15, RN-01, RN-16) · desmontar un lote

> **Fuera del panel y del bot por ahora** (21/12/2026). La API y la base siguen; el panel no lo ofrece para cargar ni para filtrar.

Pasa ha de monte a limpias en el lote, como máximo las ha de monte que quedan. Su costo va al **establecimiento**, no al lote ni a su ciclo (RN-18): no entra en el margen por lote. Solo antes de la siembra: con el lote sin ciclo o con el ciclo en preparación (el ciclo en preparación toma las ha nuevas); con el ciclo abierto se rechaza. Al anularlo se revierte. Lo cargan el dueño y el encargado (aunque el encargado no edite lotes). El encargado sin costos (`sin_costos`) ve los desmontes, el lote y las ha, pero no `costo` ni `costo_usd` (RB-18).

### Cuerpo

```json
{ "lote_id": "uuid", "fecha": "2026-12-04", "ha": "15", "costo": { "importe": "2000", "por": "ha", "moneda": "USD" } }
```

`costo.por` es `ha` o `total`. `costo.moneda` es `USD` por defecto, o `ARS`: en pesos la base usa el tipo de cambio actual y no se manda `tipo_cambio`. El importe puede ser 0. Fecha sin futuro.

### `POST /api/desmontes/revisar` · implementado

200 con lo que se va a guardar: `{ "lote_id", "fecha", "ha": "15.00", "costo": { "importe": "2000.0000", "por": "ha", "moneda": "USD" } }`. Errores 422: "Falta el lote." (`lote_id`) · "El lote ya está sembrado: el desmonte se carga antes de la siembra." (`lote_id`, `codigo` `lote_sembrado`) · "Las ha tienen que ser más que cero." / "Las ha tienen que ser un número." / "El lote tiene 20 ha de monte: no se pueden desmontar 21." (`ha`, el último con `codigo` `ha_de_monte`) · "Falta el costo." / "El importe no puede ser negativo." (`costo.importe`) · "Elegí si el costo es por ha o total." (`costo.por`) · "Elegí la moneda del costo." (`costo.moneda`) · "El tipo de cambio no se carga: se usa el actual." (`costo.tipo_cambio`) · "La fecha del desmonte no puede ser futura." / "Falta la fecha." (`fecha`). 404 "El lote no existe.".

### `POST /api/desmontes` · implementado (con clave contra duplicados)

201 con el desmonte (mismos errores; la base vuelve a controlar las ha de monte y la siembra):

```json
{ "id": "uuid", "lote": { "id": "uuid", "nombre": "Lote 1", "campo": "La Esperanza" }, "fecha": "2026-12-04",
  "ha": "15.00", "costo": { "importe": "2000.0000", "por": "ha", "moneda": "USD", "tipo_cambio": null },
  "costo_usd": "30000.00", "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" },
  "creado_en": "2026-12-04T10:00:00-03:00", "puede_anular": true }
```

### `GET /api/desmontes?desde=AAAA-MM-DD&hasta=AAAA-MM-DD&lote_id=uuid` · implementado

Por defecto, el último año. `{ "desde", "hasta", "ha": "15.00", "costo_usd": "30000.00", "desmontes": [...] }`, del más nuevo al más viejo, sin anulados.

### `POST /api/desmontes/{id}/anular` · implementado

`{ "motivo": "..." }` (opcional) → 204; las ha vuelven a ser de monte. 422 "El lote tiene 5 ha limpias: no se puede deshacer un desmonte de 10 ha." (`ha`) · 404 "El desmonte no existe o ya está anulado." · 403 "Solo podés anular los desmontes que cargaste vos.".

## Silobolsas (23/12/2026; RN-33, RF-43, RN-09, RB-18) · lista, detalle y carga

Cada silobolsa se sigue por separado: dónde está (un lote o la casa), qué grano tiene, cuánto y, si se sabe, la variedad, la humedad y de qué lote salió. No llevan importes: las ven y las cargan el dueño y el encargado. Operación: `micampo/operaciones/silobolsas.py`, la misma del bot. La base crea juntos la bolsa y sus kilos (`movimiento_grano`, tipo `silobolsa`) con `app.cargar_silobolsa`, y al anular la bolsa anula también los kilos.

**La vacía (28/12/2026; RF-19, RN-15):** armarla descuenta del stock una silobolsa vacía si se manda `vacia_id`, con un uso de 1 unidad al costo del momento (RN-10) que suma en el gasto del establecimiento, nunca en el del lote. Anular la silobolsa devuelve la vacía. Comprarlas no es gasto: suma cuando se usan.

El panel propone la única clase disponible y pide elegir si hay varias. Muestra el descuento, el saldo si queda negativo y el importe o su estado pendiente para quien ve costos. Si la bolsa es ajena o ya se anotó el uso, se elige «No descontar del stock». Sin producto avisa que se guarda solo el armado. En ambos casos manda `vacia_id: null`.

Para los armados anteriores, `backend/herramientas/completar_silobolsas.py` lista los pendientes y permite completar únicamente los revisados con el dueño. Conserva la fecha del armado y toma el precio de referencia al registrar el uso, como una carga manual. Ante posibles usos duplicados, productos inactivos o falta de un producto único, deja el caso para revisar.

Acá `toneladas` es lo que le queda; lo que se saca, los acopios y las ventas van en Cosecha y granos. Una bolsa que se llena con una cosecha se carga desde ahí, así el grano no se cuenta dos veces.

### `GET /api/silobolsas` · implementado

Todas las vigentes, de la más nueva a la más vieja. Sin fechas: una silobolsa está hasta que se anula.

```json
{
  "nombre_sugerido": "Silobolsa 4",
  "totales": [{ "cultivo": { "id": "uuid", "nombre": "Girasol" }, "campana": "2026/27", "toneladas": "209.5", "silobolsas": 2, "ids": ["uuid", "uuid"] }],
  "silobolsas": [
    { "id": "uuid", "nombre": "Silobolsa 3", "fecha": "2026-12-23",
      "lote": { "id": "uuid", "nombre": "Lote 5", "campo": "Campo Norte" },
      "cultivo": { "id": "uuid", "nombre": "Girasol" }, "toneladas": "120", "variedad": "NK 3969", "humedad": "10.5",
      "lote_origen": { "id": "uuid", "nombre": "Lote 5", "campo": "Campo Norte" },
      "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" }, "creado_en": "2026-12-23T10:00:00-03:00",
      "puede_anular": true }
  ]
}
```

- `lote` es dónde está: `null` es la casa. El detalle del lote usa esta misma lista y muestra las que están en ese lote (RF-44, 30/12/2026). `lote_origen`, `variedad` y `humedad`: `null` si no se dijeron.
- `vacia`: `id` y `nombre` de la vacía que se descontó del stock, o `null`.
- `toneladas` va sin ceros de más ("120", "85.5"). La base guarda kilos.
- `totales`: por grano y campaña (`null` si no se sabe de qué lote salió). `ids` son sus silobolsas.
- `nombre_sugerido`: "Silobolsa N", con el primer número que no use ninguna vigente. Es lo que el formulario pone en Nombre.
- `totales`: por grano, del que más hay al que menos.

### `GET /api/silobolsas/{id}` · implementado

La silobolsa, con el mismo cuerpo. 404 "La silobolsa no existe o ya está anulada." (también si es de otro establecimiento, RNF-16).

### `POST /api/silobolsas` · implementado (con clave contra duplicados)

```json
{ "fecha": "2026-12-23", "nombre": "Silobolsa 3", "lote_id": "uuid", "cultivo_id": "uuid", "toneladas": "120",
  "variedad": "NK 3969", "humedad": "10.5", "lote_origen_id": "uuid", "vacia_id": "uuid" }
```

201 con la silobolsa. Obligatorios: `fecha`, `nombre`, `cultivo_id` y `toneladas`. `lote_id` en `null` es la casa. `vacia_id`: el producto de categoría `silobolsa` que se usó; sin él (o en `null`) no se descuenta nada. El panel propone la única que hay. Puede dejar el stock negativo (RN-32). No hay `revisar`: ninguna silobolsa lleva avisos.

Errores 422: "Falta la fecha." / "La fecha de la silobolsa no puede ser futura." (`fecha`) · "Falta el nombre." / "El nombre no puede tener más de 60 letras." / "Ya hay una silobolsa con ese nombre." (`nombre`; se compara sin mayúsculas ni acentos y solo entre las vigentes) · "Elegí el grano." (`cultivo_id`) · "Falta la cantidad." / "La cantidad tiene que ser más que cero." / "La cantidad tiene que ser un número." / "Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?" (`toneladas`; el último con `codigo` `parecen_kilos`) · "La variedad no puede tener más de 120 letras." (`variedad`) · "La humedad tiene que ser menos de 100 %." / "La humedad no puede ser negativa." (`humedad`). 404 "El lote no existe." / "Esa silobolsa vacía no existe." (también de otro establecimiento).

### `POST /api/silobolsas/{id}/anular` · implementado

`{ "motivo": "..." }` (opcional) → 204. Anula también sus kilos y deja libre el nombre. 404 "La silobolsa no existe o ya está anulada." · 403 "Solo podés anular las silobolsas que cargaste vos.".

## Cosecha y granos (28/12/2026; RF-14, RF-16, RF-30, RN-20, RN-33, RB-18) · implementado

Lo que sale de un lote y a dónde fue: una silobolsa, un acopio o vendido directo. Con eso sale el rinde (kg cosechados por ha sembrada), cuánto grano hay y dónde, y el margen del lote. Operación: `micampo/operaciones/granos.py`, la misma del bot. Lo cargan el dueño y el encargado. Las cantidades van en toneladas y como texto; el rinde, en kg por ha. Los precios, el comprador, la condición y el margen van en `null` a quien no ve todo (RB-18), y `que_fue` no nombra al comprador.

**Una carga** (`grano`, igual en todas las respuestas y en el historial):

```json
{ "id": "uuid", "tipo": "cosecha", "fecha": "2026-12-23", "cultivo": "Girasol", "toneladas": "60",
  "que_fue": "Cosecha de 60 t de girasol a la Silobolsa Casa-01",
  "lote": { "id": "uuid", "nombre": "Lote 3", "campo": "Campo Norte" }, "campo": "Campo Norte",
  "silobolsa": "Casa-01", "acopio": null, "vendido": false, "precio_t": null, "condicion": null, "comprador": null,
  "humedad": "11.5", "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" },
  "creado_en": "2026-12-23T10:00:00-03:00", "puede_anular": true, "anulada": false,
  "revisar": false, "precio_dicho_t": null, "precio_tipo_cambio": null, "motivo": null,
  "camiones": null, "patente": null, "carta_porte": null, "kg_brutos": null, "tara_kg": null }
```

- `tipo`: `cosecha`, `envio` (de una silobolsa a un acopio), `venta`, `alquiler` (grano al dueño del campo, `campo`), `ajuste` (consumo, pérdida u otra salida que no es venta, con `motivo`; RF-41) o `vaciado` (lo que sobraba en los papeles).
- `revisar`: salió más de lo que había (RN-32).
- `precio_t` va siempre en dólares. Si se dijo en pesos, `precio_dicho_t` y `precio_tipo_cambio` guardan lo dicho y el dólar que se usó (RN-08).
- `vendido` con `precio_t` en `null`: vendido y todavía sin precio.

**El resultado del lote** (`resultado`):

```json
{ "ciclo": { "id": "uuid", "nombre": "Girasol 2026/27" }, "ha": "100.00", "cosechado": "246", "rinde": "2460",
  "vendido": "30", "vendido_sin_precio": "30", "alquiler": "0", "guardado": "216",
  "precio_promedio_t": null, "precio_referencia_t": "400",
  "margen": { "entra": "98400.00", "flete": "12300.00", "alquiler": "0.00", "gastos": "20000.00", "cosecha": "6000.00",
              "queda": "60100.00", "queda_ha": "601.00", "estimado": true },
  "faltan": [] }
```

- Lo vendido con precio entra a ese precio; el resto, al de referencia. Lo vendido en condición 2 no lleva flete.
- De una silobolsa o un acopio con grano de varios lotes, lo que sale se reparte según lo que hay de cada uno. Si sale más de lo que hay, lo que falta no se le carga a ningún lote: queda como `faltante`.
- `estimado`: queda grano sin precio, labores sin costo o el ciclo abierto.
- `faltan`: por qué no hay margen: `precio`, `flete`, `cosecha`, `alquiler` o `precio_alquiler`. Vacío si hay, o para quien no lo ve.

### `GET /api/granos`

`{ "silobolsas": [...], "acopios": [{ "acopio", "cultivo", "toneladas", "faltante", "campanas" }], "totales": [{ "cultivo", "campana", "toneladas", "en_silobolsas", "en_acopios" }], "sin_precio": [{ "id", "fecha", "cultivo", "toneladas", "de", "comprador", "condicion" }], "lista_acopios": [{ "id", "nombre" }] }`. Las silobolsas, solo las que tienen grano (o quedaron en negativo): `id`, `nombre`, `cultivo`, `fecha`, `donde` (`null` es la casa), `toneladas`, `faltante` (lo que salió de más; "0" si nada), `campanas` y `lotes`, con lo que hay de cada uno (`id` y `nombre` en `null` si no se sabe).

`totales` va por grano y campaña ("2026/27"): no se suma el grano de un año con el de otro. `campanas` es `[{ "campana", "toneladas" }]`, la más nueva primero. `campana` en `null`: no se sabe de qué lote salió.

### `GET /api/cosechas/opciones?lote_id=uuid&dia=AAAA-MM-DD`

Para armar la carga: `ciclo` (con su `cultivo` y `ha`), `cosechado` y `rinde` hasta ahora, `silobolsas` de ese grano (sin las de otra campaña), `nombre_en_lote` y `nombre_en_casa` (los que siguen: "Isleta-01", "Casa-02"), `acopios` y `vacias`. 422 `lote_id` con `codigo` `ciclo_sin_siembra` si el lote no tiene una siembra cargada.

### `POST /api/cosechas` (con clave contra duplicados)

```json
{ "fecha": "2026-12-23", "lote_id": "uuid", "ciclo_id": "uuid", "humedad": "11.5",
  "partes": [
    { "destino": "bolson", "toneladas": "60", "silobolsa": "Casa-02", "lote_silobolsa_id": null, "vacia_id": "uuid" },
    { "destino": "bolson", "toneladas": "20", "silobolsa_id": "uuid" },
    { "destino": "acopio", "toneladas": "36", "acopio": "Unión Agrícola" },
    { "destino": "directa", "toneladas": "30", "precio_t": "350", "condicion": 1, "comprador": "Molino" } ] }
```

201 con `{ "cargas": [...], "resultado": {...} }`. Se cargan todas las partes o ninguna. Una silobolsa va por `silobolsa_id` (ya está) o por `silobolsa` (nueva); un acopio, por `acopio_id` o por `acopio`, que si es nuevo queda en la lista. `precio_t` y `comprador` pueden faltar; `condicion` es 1 si no se dice. Los errores de una parte vienen con su lugar: `partes.0.toneladas`, `.destino`, `.silobolsa`, `.acopio_id`, `.precio`, `.tipo_cambio`, `.condicion`, `.comprador`, `.repetida`.

- `ciclo_id` (opcional): la siembra que mostraba la pantalla. Si ese día le toca a otra, 422 en `lote_id` con `codigo` `ciclo_cambio`. El día del cierre vale el ciclo que cierra (RN-02).
- `moneda` (`USD` si no se dice, o `ARS`) y `tipo_cambio` (opcional; sin él, el dólar de ese día).
- Una silobolsa no pasa de 500 t (RN-33): 422 en `partes.N.silobolsa` con `codigo` `silobolsa_llena`. Tampoco recibe grano de otra campaña: `silobolsa_otra_campana`.
- **Kilos que parecen ya cargados:** 422 en `partes.N.repetida`. Con `codigo` `silobolsa_ya_cargada`, la silobolsa se cargó antes sin cosecha: se manda de nuevo con `"repetida": "misma"` (la cosecha queda unida a esos kilos, que no se suman otra vez) o `"otra"`. Con `cosecha_repetida` hay otra cosecha igual: solo vale `"otra"`.

### `POST /api/granos/salidas` (con clave contra duplicados)

`{ "tipo": "envio" | "venta" | "alquiler" | "ajuste" | "vaciado", "fecha", "toneladas" }`, de `silobolsa_id` o de `acopio_id` con `cultivo_id`. El envío lleva `acopio_destino_id` o `acopio_destino` y puede llevar `camiones`; la venta, `precio_t`, `moneda`, `tipo_cambio`, `humedad`, `condicion` y `comprador`; el alquiler, `campo_id`; el `ajuste`, `motivo`. Lo que sale en camión de una silobolsa puede llevar `patente`, `carta_porte`, `kg_brutos` y `tara_kg` (RN-27). El vaciado no lleva cantidad: sale lo que quede. 201 con `{ "carga": {...}, "queda": "50", "avisos": [] }`; `queda` puede ser negativo (RN-32) y `avisos` son textos para mostrar, como la carta de porte repetida (RN-08).

### `GET /api/granos/movimientos/{id}` · `POST .../{id}/precio` · `POST .../{id}/anular`

Una carga; su precio (`{ "precio_t": "350", "moneda", "tipo_cambio" }`, solo si está vendida; el encargado, en lo que cargó él, y si no ve los costos solo puede ponerlo cuando falta, no cambiarlo) y su anulación (`{ "motivo" }`, 204). Anular una cosecha que llenó una silobolsa nueva anula también la bolsa si no tiene otro grano. Una que se unió a una silobolsa ya cargada le devuelve sus kilos de antes. Lo que tocó una silobolsa que después se vació no se anula: primero hay que deshacer el vaciado.

### `GET /api/lotes/{id}/cosecha`

`{ "resultado": {...} }` del último ciclo cosechado del lote, o `null`.

## Uso de insumos (26/12/2026; RF-19, RN-09, RN-32, RB-18) · silobolsas, repuestos y otros

Lo que se saca del stock sin ser insumo de una labor: una silobolsa que se llenó, un filtro que se cambió, metros de caño. No lleva importes: el costo del momento queda guardado (RN-10) y suma en el gasto del establecimiento, nunca en el de un lote (27/12/2026). Armar una silobolsa de grano carga este uso sola (28/12/2026; ver Silobolsas): viene con `silobolsa` (`id` y `nombre`; `null` en los cargados a mano) y no se anula acá, 403 "Ese uso es de una silobolsa armada: para anularlo, anulá la silobolsa.". Operación: `micampo/operaciones/usos.py`, la misma del bot. Lo cargan el dueño y el encargado. No hay `revisar`: el panel calcula cuánto queda y avisa antes de guardar. Para corregir se anula y se vuelve a cargar.

### `POST /api/usos` · implementado (con clave contra duplicados)

```json
{ "fecha": "2026-12-26", "producto_id": "uuid", "cantidad": "1" }
```

201 con el uso:

```json
{ "id": "uuid", "fecha": "2026-12-26",
  "producto": { "id": "uuid", "nombre": "Silobolsa 9x75", "categoria": "silobolsa", "unidad": "unidad", "modelo": null, "rodado": null },
  "cantidad": "1", "stock": "9", "aviso": null,
  "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" }, "creado_en": "2026-12-26T10:00:00-03:00", "puede_anular": true }
```

`cantidad` va en la unidad del producto. `stock` es el de ahora. El stock puede quedar negativo (RN-32): se guarda igual y `aviso` dice "Ojo: el stock de Silobolsa 9x75 queda en -2 unidades. Revisalo.".

Errores 422: "Falta la fecha." / "La fecha del uso no puede ser futura." (`fecha`) · "Falta el producto." / "El producto no existe." / "Ese producto se usa en una labor: acá van las silobolsas, los repuestos y los otros." (`producto_id`) · "Falta la cantidad." / "La cantidad tiene que ser más que cero." / "La cantidad no puede ser negativa." (`cantidad`).

### `GET /api/usos?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` · implementado

Por defecto, los últimos 30 días. `{ "desde", "hasta", "usos": [...] }`, del más nuevo al más viejo, sin anulados.

### `POST /api/usos/{id}/anular` · implementado

`{ "motivo": "..." }` (opcional) → 204. El stock vuelve. 404 "El uso no existe o ya está anulado." · 403 "Solo podés anular los usos que cargaste vos.".

## Órdenes para el plaguero (23/12/2026; mejoras de diciembre, punto B; RN-09, RB-18, RNF-01) · armar, mandar y marcar como hecha

La orden dice qué se aplica en un lote y con qué equipo. No mueve stock ni costos: por eso se guarda directo, sin `revisar`. Cuando el plaguero termina, "hecha" carga la labor por la operación de siempre. No llevan importes: las arman, las ven y las marcan como hechas el dueño y el encargado. Operación: `micampo/operaciones/ordenes.py`, la misma del bot; las cuentas, en `operaciones/tachadas.py`.

El formulario calcula mientras se escribe, con `src/util/tachadas.ts`. Las dos cuentas se prueban con el mismo archivo de casos: `backend/tests/unit/casos_tachadas.json`.

### `GET /api/ordenes` · implementado

`{ "ordenes": [...] }`: todas las vigentes, primero las pendientes y después las hechas, de la más nueva a la más vieja.

### `GET /api/ordenes/{id}` · implementado

```json
{
  "id": "uuid", "numero": 1, "nombre": "Orden 001", "fecha": "2026-12-24",
  "lote": { "id": "uuid", "nombre": "Las 80", "campo": "La Loma" }, "ha": "80",
  "equipo": { "codigo": "mosquito", "nombre": "Mosquito" }, "tanque": "3000", "caldo": "100",
  "estado": "pendiente", "labor": null,
  "insumos": [{ "producto": { "id": "uuid", "nombre": "Glifosato 66%", "unidad": "l" }, "dosis_ha": "2.5" }],
  "tachadas": {
    "resumen": "2 tachadas de 30 ha y 1 de 20 ha", "dichas": false, "con_agua": true,
    "grupos": [{ "cantidad": 2, "ha": "30" }, { "cantidad": 1, "ha": "20" }], "llenas": 2, "ha_llena": "30", "ha_ultima": "20",
    "filas": [
      { "nombre": "Glifosato 66%", "unidad": "l", "dosis_ha": "2.5", "partes": ["75", "50"], "llena": "75", "ultima": "50", "total": "200" },
      { "nombre": "Agua", "unidad": "l", "dosis_ha": "97.5", "partes": ["2925", "1950"], "llena": "2925", "ultima": "1950", "total": "7800" }
    ]
  },
  "texto_whatsapp": "*Orden de pulverización*\nLa Loma, Las 80: 80 ha\n...",
  "origen": "panel", "creado_por": { "id": "uuid", "nombre": "Juan" }, "creado_en": "2026-12-24T10:00:00-03:00",
  "puede_anular": true,
  "para_pagar": { "costo_ha": "22.5", "kg_ha": "92", "grano": "Soja", "falta": [] }
}
```

- `numero`: correlativo por establecimiento. Una anulada no libera el suyo.
- `estado`: `hecha` si tiene una labor vigente, que va en `labor` (`{ "id", "fecha" }`). Si esa labor se anula, la orden vuelve sola a `pendiente`.
- `filas`: los productos en el orden en que se cargaron y, siempre al final, el agua. `llena` es `null` si no hay ninguna tachada llena, y `ultima` si no queda resto: esa columna no se muestra. Los productos en kilos no descuentan agua.
- `grupos` y `partes` (31/12/2026): las medidas de tachada y cuánto va en una de cada medida, en el mismo orden. `dichas`: las ha de cada una se dijeron (`tachadas` del `POST`); si no, salen del tanque y el caldo. Con ellas, `tanque` y `caldo` pueden ser `null`; sin ninguno de los dos, `con_agua` es `false` y no hay fila del agua. `llenas`, `ha_llena`, `ha_ultima`, `llena` y `ultima` siguen para un panel que quedó abierto de antes.
- `por_tachada` (31/12/2026), en `insumos` y en `filas`: lo que lleva cada tachada, igual en todas, si se dijo así; si no, `null`. `dosis_ha` es entonces la que resulta (el total dividido por las ha). `envases`, en `filas`: en cuántas bolsas o bidones ("1 bolsa"), si se dijo por WhatsApp.
- `texto_whatsapp`: lo que copia el botón, el mismo texto que manda el bot.
- `para_pagar` (24/12/2026): cuántos kilos por ha hay que sacar para pagar esta labor, con los precios de hoy. Viene solo al abrir una orden, no en la lista ni en las respuestas de los `POST`. Es `null` si la persona no ve todo (RB-18), si la orden ya está hecha o si el lote no tiene cultivo.
  - `costo_ha`: los productos por su dosis más el valor de referencia del equipo, en US$ por ha. `kg_ha`: ese costo dividido por lo que queda de cada kilo (precio menos flete y comisión, y sin la parte del dueño del campo si el alquiler es en %), en kilos enteros para arriba.
  - `falta`: lo que hay que cargar para saberlo ("el precio de Glifosato 66%", "el valor de referencia del mosquito", "el precio de venta de soja"). Si falta algo, `kg_ha` es `null`. Con `falta` vacía y `kg_ha` en `null`, el flete se come el precio: no hay rinde que alcance.
  - Mientras se arma la orden, el panel hace la misma cuenta (`pagoDeLabor`, en `src/util/margen.ts`).
- 404 "La orden no existe o ya está anulada." (también si es de otro establecimiento, RNF-16).

### `GET /api/ordenes/{id}/ventana` · implementado

Cuándo conviene pulverizar en las próximas 48 horas, en tramos de 2 a 6 horas (30/12/2026), con el pronóstico de WeatherAPI.com para la ubicación propia o heredada del campo. Lo ven el dueño y el encargado. Se pide aparte para que la orden se abra igual si el pronóstico tarda o falla. El bot usa la misma ubicación y las reglas de `micampo/operaciones/ventana.py`. Claude recibe los nombres de los lugares y elige la consulta. El backend usa las coordenadas para pedir el pronóstico.

```json
{
  "estado": "tramos",
  "dias": [
    {
      "fecha": "2026-12-03", "nombre": "jueves 3/12", "motivo": null,
      "tramos": [
        { "horario": "de 8 a 12 h", "desde": "2026-12-03T08:00:00-03:00", "hasta": "2026-12-03T12:00:00-03:00", "de_noche": false, "con_cuidado": false, "avisos": [], "resumen": "Delta T de 3 a 7, viento de 8 a 14 km/h, ráfagas de hasta 17." }
      ]
    },
    { "fecha": "2026-12-04", "nombre": "viernes 4/12", "motivo": "el viento pasa los 20 km/h", "tramos": [] }
  ],
  "actualizado_en": "2026-12-03T07:00:00-03:00",
  "nota": "Sin lluvia probable en esas horas ni en las 6 siguientes. Es un pronóstico: medí el viento y el Delta T en el lote antes de arrancar, y seguí el marbete.",
  "fuente": { "nombre": "WeatherAPI.com", "url": "https://www.weatherapi.com/" },
  "aviso": "Es un pronóstico general y puede fallar en tu campo. No lo uses como única base para decisiones de seguridad: consultá también al Servicio Meteorológico Nacional."
}
```

- `estado`: `tramos`; `sin_ubicacion` (el campo no la tiene cargada); `no_disponible` (no se pudo traer el pronóstico: acá no se usa uno desactualizado); `no_corresponde` (ya está hecha o es con dron). Los últimos tres vienen solos.
- Las 48 horas se cuentan desde el momento del pedido, con los minutos: ningún tramo termina después. Si el pronóstico no llega, `nota` dice hasta cuándo se miró.
- `actualizado_en`: cuándo trajo el backend el pronóstico. El panel saca los tramos que ya terminaron, avisa si no pudo renovarlo y no lo muestra después de 24 horas.
- `dias`: en orden. El día en que terminan las 48 horas viene solo si tiene algún tramo. Puede venir vacío.
- `tramos`: hasta dos de día y uno de noche, todos separados por 3 horas o más. De una misma noche sale uno solo. `de_noche` incluye las horas de alrededor del amanecer y del atardecer. Un tramo de día puede seguir a la tardecita: el aviso dice desde qué hora.
- `motivo`: por qué no hay ninguno de día; `null` si hay o si ya no quedan horas de día.
- Hasta el 30/12/2026 `estado` era `lista`, con `dia` y `noche`.
- Donde se muestre van la `fuente`, con enlace, y el `aviso`.
- 429: el mismo límite que el pronóstico de un campo.

### `GET /api/ordenes/{id}/pdf` · implementado

Una hoja A4 (`application/pdf`, "Orden 001.pdf"), con lugar para observaciones y firma. La genera el backend con `fpdf2`.

### `POST /api/ordenes` · implementado (con clave contra duplicados)

```json
{ "lote_id": "uuid", "ha": "80", "equipo": "mosquito", "tanque": "3000", "caldo": "100",
  "insumos": [{ "producto_id": "uuid", "catalogo_id": null, "dosis_ha": "2.5" }] }
```

201 con la orden. La fecha es la de hoy. Sin `ha`, van las ha limpias del lote. Un producto del catálogo se agrega a los del establecimiento (RB-19). Si la guarda el dueño y ese equipo todavía no tenía tanque y caldo, quedan los de esta orden para las próximas; después, cambiarlos en una orden vale solo para esa.

`tachadas` (opcional, 31/12/2026) son las ha de cada una: `[{ "cantidad": "2", "ha": "50" }, { "cantidad": "1", "ha": "10" }]`, hasta 4 medidas y 200 tachadas. Una puede venir a medias, con `null` en lo que falta: solo `ha` son las que entren y una con el resto; solo `cantidad`, iguales con lo que queda. Con `tachadas`, `tanque` y `caldo` llevan solo lo que se escribió para esa orden y pueden ser `null`. Si no va el caldo, se usa el cargado para el equipo si entra en el tanque; si no entra, el tanque lleno en la tachada más grande. Errores (`tachadas`): "Las tachadas suman 100 ha y la orden es de 110." · "En una tachada de 55 ha van 5.500 litros de caldo y el tanque es de 3.000." · "No queda claro cuántas tachadas son y de cuántas ha."

De cada producto va `dosis_ha` o `por_tachada` (31/12/2026): `{ "producto_id": "uuid", "catalogo_id": null, "dosis_ha": null, "por_tachada": "30" }` son 30 kilos o litros en cada una, sea del tamaño que sea. Errores: "Lo que va en cada tachada tiene que ser más que cero." (`insumos.<n>.por_tachada`) · "En una tachada de 10 ha los productos suman 15 litros y no entran: lleva 10 litros en total." (`tachadas`, `codigo` `caldo_chico`).

Errores 422: "Falta el lote." (`lote_id`) · "Las ha tienen que ser más que cero." / "El lote tiene 80 ha limpias." (`ha`; el último con `codigo` `ha_de_mas`) · "Elegí con qué se aplica." (`equipo`) · "Falta el tanque." / "El tanque tiene que ser más que cero." (`tanque`; lo mismo con `caldo`) · "Los productos suman 120 litros por ha y el caldo es de 100. Revisá las dosis o el caldo." (`caldo`, `codigo` `caldo_chico`) · "Agregá al menos un producto." / "Una orden lleva hasta 12 productos." (`insumos`) · "Falta el producto." / "El producto no existe." / "Ese producto ya está en la orden." (`insumos.<n>.producto_id`) · "La dosis por ha tiene que ser más que cero." (`insumos.<n>.dosis_ha`). Solo van productos en litros o en kilos. 404 "El lote no existe.".

### `POST /api/ordenes/{id}/hecha/revisar` y `POST /api/ordenes/{id}/hecha` · implementados (la segunda, con clave contra duplicados)

```json
{ "fecha": "2026-12-24", "ha": "75", "insumos": [{ "producto_id": "uuid", "dosis_ha": "2" }],
  "costo_real": { "importe": "9", "por": "ha", "moneda": "USD" } }
```

Todo es opcional: lo que no va queda como en la orden, y la fecha es hoy. `costo_real` es solo para el dron, que es contratado; sin él se usa el precio de referencia. `revisar` devuelve lo mismo que `POST /api/labores/revisar` (con los avisos de stock y de costo) y no guarda nada. `hecha` carga la labor y devuelve 201 con la orden y sus `avisos` (los mismos textos que `revisar`), en una sola transacción (RNF-01).

El panel marca la orden con un solo toque: manda `{}` y muestra los avisos después (decisión del 23/12/2026). Hoy no usa `revisar` ni los datos opcionales: quedan para cuando lo aplicado sea distinto de lo que decía la orden.

Errores: los de una labor, con sus campos, y "La orden ya está hecha." (422, `codigo` `orden_hecha`) · "Ese producto no está en la orden." (`insumos`).

### `POST /api/ordenes/{id}/anular` · implementado

`{ "motivo": "..." }` (opcional) → 204. Una orden no se edita: se anula y se hace otra (RN-09). 403 "Solo podés anular las órdenes que cargaste vos." · 422 si ya está hecha: primero se anula su labor.

## ¿Cuánto me deja? (24/12/2026; mejoras de diciembre, punto 2; RB-18, RN-29) · la calculadora de margen de cada lote

Una por lote y campaña: el cultivo, la campaña y las ha salen del ciclo en curso. Son dos cuentas (26/12/2026; RF-47): `datos`, con los datos del lote y sin escribir nada, y `guardada`, la hecha a mano, con sus propios valores. Es un margen: la ve quien ve todo (`visibilidad` `todo`) y la guarda solo el dueño. Es una estimación: no cambia costos ni stock. Operación: `micampo/operaciones/proyecciones.py`; las cuentas, en `operaciones/margen.py`.

El panel calcula mientras se escribe, con `src/util/margen.ts`. Las dos cuentas se prueban con el mismo archivo de casos: `backend/tests/unit/casos_margen.json`.

### `GET /api/lotes/{id}/proyeccion` · implementado

```json
{
  "lote": { "id": "uuid", "nombre": "Las 80", "campo": "La Loma", "campo_id": "uuid" },
  "ciclo": { "id": "uuid", "nombre": "Soja 2026/27", "campana": 2026 }, "cerrado": null, "cultivo": { "id": "uuid", "nombre": "Soja" },
  "ha": "80", "gastado_ha": "84.65", "incompletas": 0, "precio": "300", "flete": "55",
  "datos": {
    "faltan": [], "precio_desde": "2026-12-20", "malo": "1500", "normal": "2200", "bueno": "3000",
    "gasto_total": "250", "falta_gastar": "165.35", "cosecha": "60",
    "alquiler": { "modo": "alquilado_kg", "alquiler": "400", "cultivo": { "id": "uuid", "nombre": "Soja" }, "usd_ha": null },
    "resultado": { "escenarios": ["…"], "para_no_perder": "…" }
  },
  "guardada": {
    "malo": "1500", "normal": "2200", "bueno": "2800", "precio": "300", "flete": "55", "falta_gastar": "120", "gastos_a_mano": null,
    "cosecha": "45", "campo": "alquilado_kg", "alquiler": "400"
  },
  "cargado_despues": null,
  "resultado": {
    "escenarios": [
      { "nombre": "malo", "rinde": "1500", "por_ha": "19.85", "lote": "1588" },
      { "nombre": "normal", "rinde": "2200", "por_ha": "191.35", "lote": "15308" },
      { "nombre": "bueno", "rinde": "2800", "por_ha": "338.35", "lote": "27068" }
    ],
    "para_no_perder": "1419"
  }
}
```

- `null` si el lote todavía no tiene cultivo.
- `cerrado`: el día que se cerró el ciclo, o `null` si sigue en curso.
- `gastado_ha`: US$ por ha de las labores cargadas. `incompletas`: cuántas tienen el costo incompleto; lo gastado puede ser mayor.
- `precio`, y `flete` (con la comisión), en US$ por tonelada. Son los de referencia del grano, no los de la hecha a mano. `null` si falta cargarlos.
- `datos`: la cuenta con las referencias del cultivo, el alquiler del campo en la campaña y lo gastado.
  - `faltan`: lo que no está cargado, de `precio`, `flete`, `rindes`, `gasto_total`, `cosecha`, `alquiler` y `precio_alquiler` (el del grano con que se paga). Si falta algo, `resultado` es `null`: no se da un margen a medias.
  - `falta_gastar`: `gasto_total` menos lo gastado; nunca menos de 0, y 0 en un lote cerrado.
  - `alquiler.alquiler`: en kilos, la parte de este cultivo. Se paga una vez por campaña: si el lote tuvo más de un cultivo en esa campaña, va en partes iguales (29/12/2026). En %, el del campo.
  - `alquiler.usd_ha`: solo si se paga en kilos de otro grano: los kilos por el último precio de ese grano, sin flete. Los del mismo grano se restan de lo cosechado.
- `guardada`: lo que puso el dueño a mano; `null` si nunca guardó. Su `precio` y su `flete` valen solo para esta cuenta. Rindes en kg por ha; `falta_gastar`, `gastos_a_mano` y `cosecha` en US$ por ha. Uno de los dos gastos va siempre en `null`: `gastos_a_mano` reemplaza a lo ya gastado y a lo que falta. `campo`: `propio`, `alquilado_kg` (`alquiler` en kg por ha) o `alquilado_pct` (`alquiler` en %).
- `cargado_despues`: US$ por ha cargados desde que se guardó. Pueden estar contados también en `falta_gastar`: el panel pide revisarlo.
- `resultado`: el de la hecha a mano; `null` si no hay nada guardado. `para_no_perder`: el rinde que deja el margen en cero; `null` si no hay rinde que alcance.
- 403 "No tenés permiso para ver los márgenes. Pedile al dueño que te los habilite." · 404 "El lote no existe.".

### `GET /api/proyecciones` · implementado

`{ "lotes": [...], "sin_cultivo": [{ "id", "nombre", "campo" }], "cerrados": [...] }`: las de todos los lotes con cultivo, con la misma forma, por grano, campo y lote; aparte, los lotes que todavía no tienen y, en `cerrados`, las cuentas de los ciclos ya cerrados que dan un resultado, con los datos del lote o a mano, primero el último que se cerró (24/12/2026). Las cerradas son solo para mirar: los valores son los que regían el día del cierre, y un cambio posterior no las mueve. El alquiler es el último cargado para esa campaña.

### `PUT /api/lotes/{id}/proyeccion` · implementado

```json
{ "ciclo_id": "uuid", "malo": "1500", "normal": "2200", "bueno": "2800", "precio": "300", "flete": "55",
  "falta_gastar": "120", "gastos_a_mano": null, "cosecha": "45", "campo": "alquilado_kg", "alquiler": "400" }
```

200 con la calculadora. Guardar de nuevo reemplaza lo anterior: la clave es el ciclo, así que no lleva clave contra duplicados. No cambia los valores de referencia del grano (26/12/2026): esos se cambian en `PUT /api/referencias/{cultivo_id}`.

Errores 422: "Falta el rinde normal." / "El rinde normal es demasiado grande." (`normal`; lo mismo con `malo` y `bueno`) · "El rinde bajo no puede ser más que el normal." (`malo`) · "El rinde bueno no puede ser menos que el normal." (`bueno`) · "Falta el precio de venta." / "El precio de venta tiene que ser más que cero." (`precio`) · "Falta el flete y comisión. Si no pagás, poné 0." (`flete`) · "Falta lo que queda por gastar. Si no queda nada, poné 0." (`falta_gastar`) · "Falta la cosecha. Si no cuesta nada, poné 0." (`cosecha`) · "Elegí si el campo es propio o alquilado." (`campo`) · "Falta el alquiler." / "El alquiler tiene que ser más que cero." / "El alquiler no puede pasar del 100 %." (`alquiler`) · "Falta la campaña." (`ciclo_id`) · "El cultivo que estabas mirando ya no es el que tiene el lote. Volvé a entrar." (`ciclo_id`, `codigo` `otro_ciclo`) · "Este lote todavía no tiene cultivo: se le pone al cargar la siembra." (`codigo` `sin_cultivo`). 403 "Solo el dueño puede guardar la calculadora.".

## Mensajes y reglas que la simulada ya aplica

Textos y casos que el panel usa y que el backend debe copiar (los de la tabla de `revisar` más estos):

- "La cantidad es demasiado chica." · "El importe tiene que ser un número." / "El importe no puede ser negativo." (`costo_real.importe`) · "Elegí si el importe es por ha o total." (`costo_real.por`) · "Elegí la moneda del importe." (`costo_real.moneda`) · "El tipo de cambio no se carga: se usa el actual." (`costo_real.tipo_cambio`).
- Temporales y personal propio (desde el 17/12/2026): ver "Costeo de la carpida manual y de \"otra\"". Los mensajes viejos de temporales (personas, días, pago por día, moneda del pago) ya no existen.
- Productos: "Falta la unidad." · "El precio tiene que ser un número.".
- Cerrar lote: `codigo` `sin_ciclo_abierto` y `labores_posteriores`. Se puede cerrar un ciclo en preparación (como `app.cerrar_lote`).
- Costo real en pesos: el panel no manda `tipo_cambio`; la base usa el actual. La pantalla de la labor no pide tipo de cambio (solo la venta, en el piloto 2).
- Una labor con la fecha del cierre de un ciclo va al ciclo siguiente (RN-02).

## Diferencias conocidas de la simulada

La simulada no hace todo lo que hará el backend; el panel no depende de esto, pero se verá distinto:

- No recalcula las labores con costo incompleto al cargar un valor de referencia o fijar el precio de un producto (RN-10, RN-29).
- Al anular la única siembra de un ciclo no lo devuelve a "en preparación" (RN-02).
- No tiene repuestos: no prueba el rechazo "Los repuestos no son insumos…" ni que la búsqueda los excluya (RN-36).
- El tipo de cambio actual es fijo (1000): nunca da "Todavía no hay tipo de cambio cargado." ni "No hay tipo de cambio cargado para el …".
- Tiene un solo establecimiento: el aislamiento entre establecimientos (RLS) se prueba en el backend.
- Crear cuenta: no vence los códigos y no tiene límite de intentos. Una cuenta nueva ve el nombre de su establecimiento pero los datos del único que hay. No hay bot que active el WhatsApp: la tarjeta queda en Inicio.
- En el historial, toda anulación figura hecha desde el panel y no hay cargas del administrador.

## Decidido (4/12/2026)

- Las ha limpias de un lote se pueden corregir con el ciclo abierto; los ciclos cerrados conservan las suyas (RN-12).
- Campos y lotes: los crea, edita y borra solo el dueño. Borrar solo si no están en uso (RN-07).
- Precios de grano, flete y embolsado: Piloto 2 (son precios fijos en US$ cargados por el dueño).
- Una labor o un cierre de lote con fecha futura se rechaza.
- El encargado ve los valores de referencia aunque no tenga costos habilitados.
- Las ha de monte se editan libres.
- Los campos con historial se archivan (solo el dueño); borrar queda para lo que no tiene uso.
- Reabrir un ciclo (RF-34, solo el dueño) no entra en esta tarea; con `ciclo_cerrado` el panel solo muestra el mensaje.
- ~~**Carpida por día (cambio de diseño):**~~ **Reemplazada el 17/12/2026** (ver abajo). Los temporales se pagan por día y por persona; costo = personas × días × pago por día. Se eliminan "horas por día" y el pago por hora (`horas_dia_temporal`, `pago_hora_temporal`, `temporales.horas_dia`, `temporales.pago_hora`). El pago por día va en pesos por defecto (o en US$). El valor de referencia en pesos se pasa a US$ al cargarlo, con el tipo de cambio de ese día, porque es lo más simple y la diferencia con el dólar del día de cada labor es despreciable. Migración `20261204180000_carpida_pago_por_dia.sql`.
- ~~**Temporales solo en pesos (4/12/2026):**~~ **Reemplazada el 17/12/2026** (ver abajo). El pago por día de los temporales, dicho en la labor o como valor de referencia, va solo en pesos. Con `moneda` `USD` (en `temporales` o en `pago_dia_temporal`), 422 "El pago de los temporales va en pesos." (`temporales.moneda` / `valores.<n>.moneda`); sin moneda, pesos. Los campos viejos por hora (`horas_dia`, `pago_hora`) se ignoran. Los precios de los servicios van en US$. **Para back:** reemplaza la opción `USD` de "Cuerpo de una labor" y "Valores de referencia".
- **Tipo de cambio actual (cambio de diseño, 4/12/2026):** toda carga en pesos usa el último tipo de cambio cargado, sea cual sea su fecha. No se dice en labores, compras, costos ni envíos; solo la venta puede llevar uno elegido. Se descarga el dólar mayorista del momento (DolarApi) a las 10:05 y a las 14:55 (desde el 26/12/2026, también a las 16:00 y a las 19:15). Migración `20261204190000_tipo_cambio_actual.sql`.
- **Combustible (requisito nuevo):** las compras de gasoil se cargan como costo del establecimiento, no como stock. Va el precio por litro o el total, en pesos por defecto. Lo cargan el dueño y el encargado. Migración `20261204200000_combustible.sql`.
- **Desmonte (RF-02):** pasa ha de monte a limpias y su costo va al establecimiento. Solo antes de la siembra; al anularlo se revierte. El costo por ha o total, en US$ por defecto o en pesos con el tipo de cambio actual. Lo cargan el dueño y el encargado. Migración `20261204210000_desmonte.sql`.

## Decidido (17/12/2026): sin temporales

Decisión del equipo; migración `20261217120000_carpida_por_ha.sql`, rama `backend/carpida-por-ha`. El texto para el documento de diseño está en `docs/decisiones-para-el-google-doc.md`.

- **`GET /api/configuracion`:** la carpida manual viene con `"costeo": "por_ha"` y "otra" con `"costeo": "costo_dicho"`. Ya no hay `temporales`.
- **`GET/POST /api/valores-referencia`:** sin `pago_dia_temporal`. La carpida es un servicio más por ha, en US$. Todo valor va en US$. "Otra" no tiene valor.
- **Cuerpo de una labor:** la carpida va con `costo_real` (por ha o total, sin exigir `contratado`) o sin nada (usa la referencia actual). "Otra", solo con `costo_real`. `temporales` con valor y `personal_propio: true` dan 422.
- **Labores viejas:** las que tienen temporales o personal propio siguen trayendo `temporales` y `personal_propio` en la lista y el historial, solo para leer, con el costo que quedó guardado (RN-10).
- **Avisos y pendientes:** "otra" sin costo avisa "La labor queda con costo incompleto: falta el costo de lo que se hizo."; los pendientes de gasto ya no dicen "el pago por día de los temporales".
- **Para front:** sacar del formulario de labor los temporales y el personal propio; mostrar el precio por ha de la carpida en Valores; mostrar el detalle de temporales solo en las labores viejas. La simulada tiene que dejar de aceptar `temporales` y `pago_dia_temporal`.
