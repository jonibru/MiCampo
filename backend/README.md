# Backend

API, operaciones del sistema y bot (Python, FastAPI).

## Estructura

- `micampo/operaciones/`: las operaciones del sistema (hoy, lluvias). Las usan el bot y el panel, con las mismas validaciones. Cada una corre dentro de una transacción con contexto (`micampo/db.py`).
- `micampo/bot/`: el bot. `whatsapp.py` es el adaptador de canal (firma del webhook, mensajes y respuestas); `modelo.py` es la interfaz del modelo de lenguaje y de la transcripción, y `modelo_claude.py` la implementación con Claude Haiku 5.5; `prompts.py` son los prompts y esquemas fijos (si cambiás uno, subí `VERSION_PROMPT`); `cargas/` tiene un módulo por tipo de carga; `worker.py` es el flujo fijo.
- `micampo/api.py`: webhook de WhatsApp, API del panel, `/salud` y el worker en el mismo servicio.
- `micampo/panel/`: API del panel (`/api/...`). El contrato lo escribe la sesión del panel en `docs/api-panel.md`. `auth.py` verifica el token de Supabase Auth; `sesion.py` obtiene usuario, establecimiento y rol y abre la transacción con origen `panel`; `rutas.py` son los endpoints, sobre las mismas operaciones que el bot.
  Las cargas del panel respetan el encabezado `Idempotency-Key` (`idempotencia.py`, tabla `clave_idempotencia`): si el panel reintenta con la misma clave dentro de las 72 horas, recibe la misma respuesta y no se carga dos veces. El worker borra las claves vencidas.
- `tests/db/`: tests de la base. `tests/operaciones/`, `tests/bot/`, `tests/api/`: tests contra la misma base descartable. `tests/unit/`: tests sin base.

## Cómo funciona el bot

1. El webhook verifica la firma de Meta, encola el mensaje (`app.encolar_mensaje`, que no repite un mismo id) y responde 200.
2. El worker toma un mensaje por persona por vez (`app.tomar_mensaje`). El modelo clasifica (carga, consulta u otra cosa) y extrae los datos en un esquema fijo; el modelo nunca escribe en la base.
3. El sistema revisa el borrador con reglas fijas, pregunta lo que falta y pide confirmación con Sí, Corregir o Cancelar.
4. Con el "Sí", la carga se ejecuta en una sola transacción, unida al mensaje (`mensaje_id`). Cada paso queda en `evento_bot`.

Las fechas ("ayer", "el martes") las resuelve `micampo/fechas.py` con reglas fijas, contra el día en que se mandó el mensaje. Si no se dice el día, vale ese día. La pregunta vence a los 30 minutos. Un mensaje que quedó trabado procesándose vuelve a la cola a los 10 minutos.

Por ahora el bot carga lluvias por texto y responde cuánto llovió en un período (`micampo/bot/consultas.py`: el modelo elige la consulta y el período de una lista fija; las fechas y el total los calcula el sistema). Los audios, las compras y las labores vienen después.

## Correr el servicio

Con las variables de `.env` (ver `Config` en `micampo/config.py`): `DATABASE_URL`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` y `ANTHROPIC_API_KEY`. Opcionales: `WHATSAPP_API_VERSION` (por defecto `v23.0`) y `BOT_WORKER=0` para levantar la API sin el worker.

Para el panel: `SUPABASE_URL` (la del proyecto; con ella se verifican los tokens contra su JWKS), `SUPABASE_JWT_SECRET` solo si el proyecto todavía firma los tokens con el secreto compartido (HS256), y `PANEL_ORIGENES` con las direcciones del panel separadas por coma (por ejemplo `https://panel.micampo.app`), para que el navegador pueda llamar a la API. Sin `SUPABASE_URL` ni `SUPABASE_JWT_SECRET`, todo pedido a `/api` responde 401.

```bash
uvicorn --factory micampo.api:crear_app_desde_entorno
```

La URL del webhook para Meta es `https://<servidor>/webhook/whatsapp`.

## Correr los tests

Los tests del bot usan un modelo y un canal falsos: no llaman a Claude ni a WhatsApp.

Cada corrida crea una base de datos vacía y descartable, le aplica `supabase/migrations/` y la borra al final. No toca tus datos.

```bash
supabase start                     # desde la raíz del repo, con Docker abierto
cd backend
python -m venv .venv
.venv\Scripts\activate             # en Windows (en Mac/Linux: source .venv/bin/activate)
pip install -e ".[dev]"
pytest
```

Por defecto usa el Supabase local (`postgresql://postgres:postgres@127.0.0.1:54322/postgres`). Para otra base, definí `TEST_ADMIN_URL`.

Si agregás una tabla y no la protegés con `app.proteger_tabla(...)`, `tests/db/test_contrato.py` falla.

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

- identifica cada producto por su **código** (el primer dígito es la categoría: 1 herbicida, 2 insecticida, 3 fungicida, 4 coadyuvante, 5 fertilizante, 6 semilla, 7 repuesto, 8 otro), así que corregir un nombre no duplica el producto;
- valida todo el archivo antes de escribir y, si hay un error, no carga nada y los lista todos;
- lee las columnas por su nombre e ignora las de ayuda (`nombre_visible`, `cultivo_nombre`);
- nunca borra ni desactiva solo: lo que falta en la lista se informa. Para dar de baja un producto, se destilda `activo`.

Si cambiaste `pyproject.toml`, volvé a correr `pip install -e ".[dev]"`.

## Tipo de cambio (RF-21, RN-16)

El dólar divisa (mayorista) es uno solo para todos los establecimientos. Las compras y labores en pesos toman el último cargado hasta su fecha; un fin de semana o feriado usan el del último día hábil. Se baja de la API pública del BCRA (estadísticas cambiarias, sin clave):

```bash
python -m micampo.tipo_cambio                     # baja las cotizaciones de los últimos 10 días que falten
python -m micampo.tipo_cambio --desde 2026-07-01  # trae el histórico desde esa fecha
python -m micampo.tipo_cambio --manual 1625,50    # carga una a mano (rige desde ahora, fuente "manual")
```

Como el catálogo, escribe con la conexión de administrador (`DATABASE_ADMIN_URL`; por defecto, el Supabase local): el backend solo puede leer el tipo de cambio.

**Tarea programada (2 veces por día):** en Render, un Cron Job con el mismo repositorio, carpeta `backend`, comando `python -m micampo.tipo_cambio`, horario `0 16,22 * * *` (13 y 19 h de Argentina; Render usa UTC) y la variable `DATABASE_ADMIN_URL`. Si la descarga falla, el comando sale con error (Render lo marca) y no carga nada; la corrida siguiente completa los días que faltaron. Correrlo de más no duplica nada.

Al poner en marcha una base nueva, conviene bajar una vez el histórico (`--desde`) para que las cargas con fecha anterior al primer día también tengan cotización.

## Cómo usa la base el backend

El backend se conecta con el rol `micampo_app` (no puede saltear RLS ni borrar cargas). Cada operación abre una transacción y fija el contexto; al terminar, el contexto desaparece solo:

```python
with conn.transaction():
    conn.execute("select app.fijar_contexto(%s, %s, 'bot', %s)", (usuario_id, establecimiento_id, mensaje_id))
    # ... la operación completa, en esta misma transacción ...
```

Antes de tener contexto (el bot recibe un mensaje) se usan `app.identificar_usuario(telefono)` y `app.membresias_de(usuario)`. Para altas: `app.crear_usuario`, `app.crear_establecimiento` y `app.invitar_encargado`.

## Rol del backend en la nube

La migración crea el rol `micampo_app` sin login. En local, `supabase/seed.sql` le pone una contraseña de desarrollo. En la nube, ejecutá una vez en el SQL Editor de Supabase, con una contraseña larga y propia (nunca en el repo):

```sql
alter role micampo_app login password '<contraseña>';
```

Guardá la cadena de conexión en `.env` como `DATABASE_URL`. Con el pooler de Supabase el usuario es `micampo_app.<id-del-proyecto>`.
