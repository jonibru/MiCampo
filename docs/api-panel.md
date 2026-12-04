# API del panel: contrato

Lo escribe la sesión del panel, pantalla por pantalla, y el panel trabaja contra una API simulada (`frontend/src/api/simulada`). El backend implementa estos endpoints en FastAPI sobre `micampo/operaciones`, con los mismos nombres y las mismas validaciones que usa el bot. Si al implementarlo algo no cierra con el diseño o con la base, se consulta y se cambia acá primero.

Estado de cada endpoint: **propuesto** (lo pide el panel), **implementado** (ya existe en el backend; hoy en la rama `backend/api-panel`, en `micampo/panel/rutas.py`). Los mensajes de error que se citan son los textos exactos del backend: la API simulada los copia.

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

**Cargas sin duplicados (RNF-01) · propuesto.** Cada `POST` que guarda una carga lleva `Idempotency-Key: <uuid>`. El panel genera una clave por carga y la reusa si reintenta la misma (por ejemplo, tras un corte de señal en el que el backend sí guardó); si la persona cambia un dato, la clave es nueva. Si el backend recibe una clave que ese usuario ya usó, no vuelve a cargar: responde lo mismo que la primera vez (`201` con la misma carga). Es el equivalente del panel a RB-02 (el bot usa el id del mensaje de WhatsApp). Alcance: lluvias ahora; labores, compras y el resto de las cargas cuando existan. Los `revisar` y las anulaciones no la llevan (anular dos veces ya da 404). Guardar las claves al menos 24 horas alcanza.

**Errores.** Siempre con este cuerpo:

```json
{ "error": "validacion", "mensaje": "Los mm no pueden ser negativos.", "campo": "mm" }
```

| Código | `error` | Cuándo |
|---|---|---|
| 401 | `sin_sesion` | Sin token, token vencido o inválido: "Tu sesión venció. Volvé a entrar." |
| 403 | `sin_acceso` | El usuario no tiene membresía activa (dado de baja): "Tu usuario no tiene acceso a ningún establecimiento." |
| 403 | `sin_permiso` | El rol no puede hacer eso (por ejemplo, un encargado anula una carga ajena) |
| 404 | `no_existe` | El registro no existe o es de otro establecimiento (no se distingue) |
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
  "es_administrador": false
}
```

- `rol`: `dueno` o `encargado`.
- `visibilidad`: `app.visibilidad()`: `todo` para el dueño; para el encargado, lo que habilitó el dueño (`sin_costos`, `costos` o `todo`).
- `es_administrador`: la marca de administrador de `usuario` (RF-42).
- 403 `sin_acceso` si no tiene membresía activa.

## Lluvias (RF-35) · pantalla 1

Operaciones: `micampo/operaciones/lluvias.py`.

### `GET /api/lluvias?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` · implementado

Lluvias vigentes (sin anuladas) entre dos fechas, inclusive, de la más nueva a la más vieja, con su total. Si no se mandan fechas: desde 30 días atrás hasta hoy. Errores (422): `desde` posterior a `hasta` ("La fecha desde no puede ser posterior a la fecha hasta.", campo `desde`), fecha mal escrita ("La fecha tiene que ser AAAA-MM-DD.") o que no existe ("Esa fecha no existe.").

```json
{
  "desde": "2026-11-03",
  "hasta": "2026-12-03",
  "total_mm": "45.5",
  "lluvias": [
    {
      "id": "uuid",
      "fecha": "2026-12-02",
      "mm": "25.0",
      "origen": "bot",
      "creado_por": { "id": "uuid", "nombre": "Juan Pérez" },
      "creado_en": "2026-12-02T21:14:00-03:00",
      "puede_anular": true
    }
  ]
}
```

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

### `POST /api/lluvias` · implementado (falta la clave contra duplicados, propuesta)

El mismo cuerpo, con `Idempotency-Key`. Respuesta 201 con la lluvia guardada, en el mismo formato que un elemento de la lista. Llama a `cargar_lluvia` dentro de una transacción con origen `panel`.

### `POST /api/lluvias/{id}/anular` · implementado

```json
{ "motivo": "Estaba repetida" }
```

`motivo` es opcional (si no hay, va `null`, nunca texto vacío). Respuesta 204. Llama a `anular_lluvia`. Errores: 404 "La lluvia no existe o ya está anulada.", 403 `sin_permiso` "Solo podés anular las lluvias que cargaste vos.", 422 "El motivo tiene que ser un texto.".

### Pendiente

- **Origen "administrador" (RF-42).** Cómo se muestra en las listas (`origen`), con la pantalla del administrador.
- **"Olvidé mi contraseña" (RNF-19).** Va con la pantalla de cuenta (pantalla 7): enlace en la pantalla de entrar y pantalla de contraseña nueva, con Supabase Auth. Necesita el correo propio (SMTP) para usarse con productores; en el piloto el administrador puede resetear contraseñas a mano.

### Calendario de lluvias

El calendario de la pantalla de lluvias pide un mes entero con el mismo `GET /api/lluvias?desde=<primer día>&hasta=<último día>` y suma los mm de cada día en el panel. No necesita un endpoint nuevo.
