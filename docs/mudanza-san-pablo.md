# Mudanza del backend a São Paulo

Cómo pasar el backend (API, webhook y worker del bot) de Render, en Virginia, a Northflank, en São Paulo, sin perder mensajes. Lo hace una persona con acceso a Render, Northflank, Meta, Cloudflare, Supabase y GitHub.

## Por qué

La base está en São Paulo. Desde Virginia, cada ida y vuelta tarda entre 0,1 y 0,12 s, y un audio con una carga hace unas 70. Desde la misma ciudad tendría que tardar pocos milisegundos.

| Opción (datos del 23/12/2026) | São Paulo | Siempre prendido, por mes |
|---|---|---|
| **Northflank**, 0,2 vCPU y 512 MB | Sí (`southamerica-east`, centro de datos de Google) | **US$ 5,40**, plan Pay as you go |
| Amazon Lightsail, contenedor de 0,25 vCPU y 512 MB | Sí | US$ 7; el despliegue automático hay que armarlo |
| Vultr o Linode, servidor de 1 GB | Sí | Desde US$ 5 o US$ 7; el servidor se mantiene a mano |
| Fly.io | **No:** `gru` ya no acepta servidores nuevos, aunque su página de regiones la muestre | |
| Render, Railway, Koyeb, DigitalOcean | No | |

Fuentes: los precios y regiones que publica la API de cada proveedor ([planes](https://api.northflank.com/v1/plans) y [regiones](https://api.northflank.com/v1/regions) de Northflank). En Northflank la salida de datos cuesta US$ 0,06 por GB, y el armado de cada versión se cobra por el tiempo que tarda. El plan gratis no deja elegir São Paulo.

Con 0,2 vCPU el servicio arranca en unos 20 s y responde igual que con más; usa unos 120 MB sin tráfico (medido en local). Si queda chico, el siguiente es 0,5 vCPU y 1 GB, a US$ 12.

**La base sigue por el pooler en modo sesión.** La conexión directa de Supabase es solo IPv6, y el pooler está en la misma región: la ganancia esperada es mínima.

## Antes: que los audios se guarden (RB-03)

Al 22/12 hay 157 audios recibidos y ninguno guardado. El usuario técnico está bien creado en Supabase, pero nunca inició sesión, y no hay errores registrados. Eso indica que el servicio arranca sin el guardado activado: en Render falta `SUPABASE_PUBLISHABLE_KEY`, `BOT_AUDIOS_EMAIL` o `BOT_AUDIOS_PASSWORD`.

1. En Render → `micampo-backend` → Environment, ver cuál falta y cargarla. Los valores: `backend/README.md`, "Audios del bot".
2. Mandar un audio al bot y correr en el SQL Editor de Supabase:

```sql
select creado_en, ruta_audio is not null as guardado
from mensaje_bot where tipo = 'audio' order by creado_en desc limit 3;
```

Si sigue en `false` y ahora aparece un paso `error` en la línea de tiempo del mensaje, probablemente la contraseña no coincide: cambiarla en Supabase y volver a cargarla.

## 1. Northflank: cuenta y proyecto

1. Crear la cuenta en <https://northflank.com>, con el plan **Pay as you go** y una tarjeta. No comprar créditos: son opcionales.
2. Billing → crear una alerta de gasto de US$ 10. Avisa por mail; no frena el gasto.
3. Crear el proyecto `micampo` en la región **South America - East**. La región no se cambia después.

## 2. Comprobar São Paulo antes de cargar claves

Un servicio de prueba, sin ningún dato nuestro:

1. En el proyecto: Create new → Service → **Deployment**. Nombre `prueba`, imagen externa `nginx:alpine`, puerto 80 público (HTTP) y el plan más chico.
2. Cuando esté corriendo, abrir la dirección que da: tiene que mostrar "Welcome to nginx!".
3. Medir la distancia con la base desde la consola (Shell) del servicio:

```sh
time nc -z -w 5 aws-0-sa-east-1.pooler.supabase.com 5432
```

   El servidor es el que figura en `DATABASE_URL`, después de la `@`. Se espera un `real` de pocas centésimas o menos.
4. **Borrar el servicio de prueba.**

## 3. El servicio, con el worker apagado

1. Create new → Service → **Combined** (arma y publica desde el repo). Nombre `backend`.
2. Repositorio: conectar GitHub, elegir `MiCampo` y la rama **`main`**.
3. Build: **Dockerfile**, con ubicación `/backend/Dockerfile` y contexto `/backend`.
4. Reglas de armado por ruta: ninguna. Cada merge a `main` se publica y se controla con la acción "Publicar backend" (`backend/README.md`, "Publicar en Northflank").
5. Environment → formato ENV: pegar `backend/variables-nube.txt` y completar los valores. Las tres de audios salen de `backend/.env` y el resto, de Render. **`BOT_WORKER` queda en `0`.** Para probar el panel desde la compu, sumar `,http://localhost:5173` a `PANEL_ORIGENES`.
6. Puerto: `8000`, HTTP, **público**.
7. Recursos: plan `nf-compute-20` (0,2 vCPU y 512 MB) y **1 instancia**.
8. Chequeos (Health checks), los dos HTTP, puerto 8000 y ruta `/salud`:
   - **Startup:** cada 10 s (Northflank no permite menos), con 12 intentos (el arranque tarda unos 20 s).
   - **Readiness:** cada 30 s, con 5 s de espera. No poner Liveness.
9. Crear, y esperar a que el armado termine y la instancia quede corriendo.

En los registros (Logs) no tiene que aparecer "los audios del bot no se guardan". Anotar la dirección pública: en esta guía es `https://DIRECCION`.

## 4. Probar la API y el panel

1. La salud, y la verificación que va a hacer Meta (tiene que contestar `123`):

```powershell
curl.exe https://DIRECCION/salud
curl.exe "https://DIRECCION/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=EL_TOKEN&hub.challenge=123"
```

2. El panel, en la compu: en `frontend/.env`, `VITE_API_URL=https://DIRECCION`, las variables de Supabase y `VITE_API_SIMULADA` vacía; después `npm run dev`. Entrar y recorrer las pantallas. **Son los datos reales:** probar una carga solo en Estancia Venado y anularla.

## 5. El corte

Antes, este cambio tiene que estar en `main`: hasta entonces, una sincronización de `render.yaml` puede volver a prender el worker de Render.

Conviene un rato tranquilo. Entre apagar un worker y prender el otro no pueden pasar 30 minutos: el bot descarta los mensajes que esperaron más que eso. Mientras no hay ningún worker, los mensajes quedan en la cola de la base y se contestan al prender el nuevo.

1. **Apagar el worker de Render:** Environment → `BOT_WORKER` = `0` → guardar, y esperar a que quede en verde ("Live"). El servicio sigue recibiendo y encolando.
2. **Prender el de Northflank:** Environment → `BOT_WORKER` = `1` → guardar, y esperar a que la instancia se reinicie.
3. **Probar:** mandar un texto y un audio al bot. El webhook todavía entra por Render, pero ya contesta Northflank: en sus registros aparece "mensaje … procesado".
4. **Cambiar el webhook en Meta:** Casos de uso → WhatsApp → Configuración → URL de devolución de llamada `https://DIRECCION/webhook/whatsapp`, con el mismo token de verificación. Mandar otro mensaje.
5. **Cambiar el panel:** en Cloudflare, el proyecto `micampo-panel` de Pages → Settings → Variables → `VITE_API_URL` = `https://DIRECCION`, y volver a desplegar: la dirección queda fija al compilar. Quien lo tenga abierto usa Render hasta recargar, y anda igual.
6. Sacar `http://localhost:5173` de `PANEL_ORIGENES`.

Un mensaje que justo se estuviera procesando al apagar Render puede tardar 10 minutos en volver a la cola. No se carga dos veces (RB-02).

## 6. Medir

La misma consulta antes y después. Cambiar la fecha por la hora del corte:

```sql
with r as (
  select m.id, m.tipo, m.creado_en, min(e.creado_en) filter (where e.paso = 'respuesta') as respuesta
  from mensaje_bot m join evento_bot e on e.mensaje_id = m.id
  where m.creado_en >= '2026-12-18'
  group by 1, 2, 3
), d as (
  select tipo, extract(epoch from respuesta - creado_en) as s from r where respuesta is not null
)
select tipo, count(*) as mensajes,
       round(percentile_cont(0.5) within group (order by s)::numeric, 1) as mediana_s,
       round(percentile_cont(0.9) within group (order by s)::numeric, 1) as p90_s
from d group by tipo;
```

| Del 18 al 22/12, en Render | Mensajes | Mediana | 9 de cada 10 en menos de |
|---|---|---|---|
| Audio | 88 | 11,6 s | 15,5 s |
| Texto | 59 | 7,3 s | 10,0 s |

Estimado para después: 5 a 6 s un audio, y de 1 a 3 s un texto. Casi todos los textos son respuestas a una pregunta ("Sí", una corrección): un "Sí" no pasa por Claude, así que su demora es casi toda distancia. Esperar a tener unos 20 mensajes de cada tipo.

## Vuelta atrás

Sirve mientras Render siga en pie. En este orden, para no tener dos workers:

1. Northflank → `BOT_WORKER` = `0`.
2. Render → `BOT_WORKER` = `1`, y esperar el verde.
3. Meta → la URL de antes: `https://micampo-backend.onrender.com/webhook/whatsapp`.
4. Cloudflare → `VITE_API_URL` = `https://micampo-backend.onrender.com`, y volver a desplegar.

Los datos no se tocan: los dos servicios usan la misma base.

## 7. A los pocos días, apagar Render

Con una semana sin problemas:

1. Una migración nueva que saque la tarea `mantener-despierto`. Hasta entonces se deja, porque mantiene despierto el respaldo:

```sql
do $$
begin
  if exists (select 1 from pg_extension where extname = 'pg_cron') then
    perform cron.unschedule(jobid) from cron.job where jobname = 'mantener-despierto';
  end if;
end
$$;
```

2. Render → `micampo-backend` → Settings → Suspend.
3. Sacar `render.yaml`, sus tests y las secciones de Render del `backend/README.md`.
