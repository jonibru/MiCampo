# API del panel: contrato

Lo escribe la sesión del panel, pantalla por pantalla, y el panel trabaja contra una API simulada (`frontend/src/api/simulada`). El backend implementa estos endpoints en FastAPI sobre `micampo/operaciones`, con los mismos nombres y las mismas validaciones que usa el bot. Si al implementarlo algo no cierra con el diseño o con la base, se consulta y se cambia acá primero.

Estado de cada endpoint: **propuesto** (lo pide el panel), **implementado** (ya existe en el backend).

## Reglas comunes

**Autenticación.** El panel entra con Supabase Auth y manda el token de acceso en cada pedido: `Authorization: Bearer <token>`. El backend verifica el token, obtiene el usuario con `app.usuario_por_auth` y el establecimiento con su membresía activa (en el piloto, una). Abre la transacción con `micampo.db.transaccion(..., origen="panel")`. El panel nunca elige el establecimiento: para un usuario común sale de la membresía (RNF-16).

**Administrador (RF-42).** Más adelante: un usuario con la marca de administrador manda `X-Establecimiento-Id` para entrar a un establecimiento. El backend ignora ese encabezado para cualquier otro usuario. Se detalla con la pantalla del administrador.

**Números.** Todo número que se guarda como `NUMERIC` (mm, ha, importes, cantidades) viaja como **texto** con punto decimal (`"12.5"`), nunca como número de JSON, para no pasar por coma flotante. El backend acepta también coma (`"12,5"`).

**Fechas.** `AAAA-MM-DD`, fecha local de Argentina (America/Argentina/Buenos_Aires). "Hoy" lo decide el backend.

**Revisar y guardar.** Toda carga tiene dos pasos, como en el bot:

1. `POST .../revisar` valida con las reglas fijas y devuelve avisos que no frenan la carga (por ejemplo "ese día ya hay 20 mm cargados"). No escribe nada.
2. `POST ...` guarda. Vuelve a validar todo; la revisión no reemplaza la validación al guardar.

Si no hay avisos, el panel guarda directo; si hay, los muestra y la persona elige "Guardar igual" o "Corregir".

**Errores.** Siempre con este cuerpo:

```json
{ "error": "validacion", "mensaje": "Los mm no pueden ser negativos.", "campo": "mm" }
```

| Código | `error` | Cuándo |
|---|---|---|
| 401 | `sin_sesion` | Sin token, token vencido o inválido |
| 403 | `sin_acceso` | El usuario no tiene membresía activa (dado de baja) |
| 403 | `sin_permiso` | El rol no puede hacer eso (por ejemplo, un encargado anula una carga ajena) |
| 404 | `no_existe` | El registro no existe o es de otro establecimiento (no se distingue) |
| 422 | `validacion` | Un dato no cumple una regla fija (`ErrorValidacion`). `mensaje` se muestra tal cual; `campo` es opcional e indica qué campo marcar |

**Permisos por rol (RB-18, HU-08).** El backend no manda importes que el rol no puede ver: los omite del JSON, no los manda en cero. El panel igual los oculta según `visibilidad`, pero la protección real es el backend.

## Sesión

### `GET /api/yo` · propuesto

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
- `es_administrador`: necesita la marca de administrador en `usuario` (pendiente en la base).
- 403 `sin_acceso` si no tiene membresía activa.

## Lluvias (RF-35) · pantalla 1

Operaciones: `micampo/operaciones/lluvias.py`.

### `GET /api/lluvias?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` · propuesto

Lluvias vigentes (sin anuladas) entre dos fechas, inclusive, de la más nueva a la más vieja, con su total. Si no se mandan fechas: desde 30 días atrás hasta hoy.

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
- Necesita una operación nueva, `listar_lluvias`: `resumen_lluvia` agrupa por día y el panel necesita cada carga, con su id, para poder anularla.

### `POST /api/lluvias/revisar` · propuesto

```json
{ "fecha": "2026-12-02", "mm": "25" }
```

Respuesta 200, con los avisos del bot (`validar_lluvia` y `mm_cargados_el`):

```json
{ "fecha": "2026-12-02", "mm": "25.0", "avisos": ["Ojo: ese día ya hay 20 mm cargados."] }
```

`mm` vuelve normalizado (un decimal), así el panel muestra lo mismo que se va a guardar. Los errores de `validar_lluvia` van como 422 con `campo` `fecha` o `mm`.

### `POST /api/lluvias` · propuesto

El mismo cuerpo. Respuesta 201 con la lluvia guardada, en el mismo formato que un elemento de la lista. Llama a `cargar_lluvia` dentro de una transacción con origen `panel`.

### `POST /api/lluvias/{id}/anular` · propuesto

```json
{ "motivo": "Estaba repetida" }
```

`motivo` es opcional (si no hay, va `null`, nunca texto vacío). Respuesta 204. Llama a `anular_lluvia`. Errores: 404 si no existe o ya está anulada, 403 `sin_permiso` si un encargado intenta anular una ajena.

### Notas para el backend (lluvias)

- **Avisos compartidos.** El texto "Ojo: ese día ya hay X mm cargados." hoy se arma en `bot/cargas/lluvia.py`. Para que bot y panel den el mismo aviso, conviene que salga de una función de `operaciones/lluvias.py` (por ejemplo `revisar_lluvia(conn, fecha, mm, hoy) -> (fecha, mm, avisos)`) que usen los dos.
- **Errores de formato.** Si falta un campo o no tiene el tipo esperado, FastAPI responde 422 con su propio formato. El backend tiene que traducirlo al cuerpo común (`error: "validacion"`, `mensaje` en castellano, `campo`). Por ejemplo, sin fecha: `"Falta la fecha de la lluvia."` con `campo: "fecha"`.
- **`anular_lluvia`** hoy levanta `ErrorValidacion` si no existe o ya está anulada; el endpoint lo responde como 404 `no_existe`. Si un encargado anula una ajena, la base lo rechaza (`app.reglas_carga`) y el endpoint lo responde como 403 `sin_permiso`.
