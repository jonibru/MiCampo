# Mudanza del backend a São Paulo

Cómo pasar el backend (API, webhook y worker del bot) de Render, en Virginia, a Fly.io, en São Paulo, sin perder mensajes. Lo hace una persona con acceso a Render, Fly.io, Meta, Cloudflare, Supabase y GitHub.

## Por qué

La base está en São Paulo. Desde Virginia, cada ida y vuelta tarda entre 0,1 y 0,12 s, y un audio con una carga hace unas 65. Desde la misma región tendría que tardar pocos milisegundos.

| Opción (precios del 22/12/2026) | São Paulo | Siempre prendido, por mes |
|---|---|---|
| **Fly.io**, 1 CPU compartida y 512 MB | Sí (`gru`) | **Unos US$ 6** (1 GB: unos US$ 11) |
| Render Starter | No: Oregon, Ohio, Virginia, Frankfurt y Singapur | US$ 7, sin acercarse a la base |
| Railway | No: EE. UU., Ámsterdam y Singapur | No se comparó |
| Google Cloud Run | Sí | Unos US$ 45 o más, con el proceso siempre activo |

El precio de Fly.io es una cuenta propia: el de lista ([US$ 3,69 y US$ 6,70](https://fly.io/docs/about/pricing/)) por el recargo de São Paulo ([1,615](https://fly.io/pricing.md)). Las dos páginas de Fly.io no coinciden del todo en los tamaños, así que hay que confirmarlo en la primera factura. La salida de datos cuesta US$ 0,04 por GB. Otras fuentes: [regiones de Render](https://render.com/docs/regions), [de Railway](https://docs.railway.com/reference/regions) y [precios de Cloud Run](https://cloud.google.com/run/pricing).

**La base sigue por el pooler en modo sesión.** La conexión directa de Supabase es solo IPv6. Desde Fly.io debería poder usarse, pero el pooler está en la misma región, así que la ganancia esperada es mínima, y la cadena de conexión actual sirve tal cual. El paso 3 mide la demora real.

## Antes: que los audios se guarden (RB-03)

Al 22/12 hay 157 audios recibidos y ninguno guardado. El usuario técnico está bien creado en Supabase, pero nunca inició sesión, y no hay errores registrados. Eso indica que el servicio arranca sin el guardado activado: en Render falta `SUPABASE_PUBLISHABLE_KEY`, `BOT_AUDIOS_EMAIL` o `BOT_AUDIOS_PASSWORD`.

1. En Render → `micampo-backend` → Environment, ver cuál falta y cargarla. Los valores: `backend/README.md`, "Audios del bot".
2. Mandar un audio al bot y correr en el SQL Editor de Supabase:

```sql
select creado_en, ruta_audio is not null as guardado
from mensaje_bot where tipo = 'audio' order by creado_en desc limit 3;
```

Si sigue en `false` y ahora aparece un paso `error` en la línea de tiempo del mensaje, probablemente la contraseña no coincide: cambiarla en Supabase y volver a cargarla.

## 1. Fly.io: cuenta, app y claves

1. Crear la cuenta en <https://fly.io> y cargar una tarjeta.
2. Instalar el programa (PowerShell normal, no como administrador), cerrar y volver a abrir la terminal, y entrar:

```powershell
irm https://fly.io/install.ps1 | iex
fly auth login
```

3. Crear la app. El nombre es único en todo Fly.io: si está ocupado, elegir otro y cambiar `app` en `backend/fly.toml` y las direcciones de esta guía.

```powershell
fly apps create micampo-backend
```

4. Armar un archivo `secretos.txt` **fuera del repo**, con una línea `NOMBRE=valor` por cada variable de la lista de `backend/fly.toml`. Copiar los valores de Render → Environment, salvo este, que arranca apagado:

```
BOT_WORKER=0
```

5. Cargarlas y borrar el archivo. Va con `cmd` porque PowerShell no acepta `<`:

```powershell
cmd /c "fly secrets import --stage -a micampo-backend < C:\ruta\secretos.txt"
del C:\ruta\secretos.txt
fly secrets list -a micampo-backend
```

La lista tiene que tener los 15 nombres. `SUPABASE_SECRET_KEY` y `BOT_TELEFONO` pueden faltar si todavía no se activó "Crear cuenta" (`docs/pendientes.md`). **`BOT_WORKER` no puede faltar:** sin él, el worker arranca prendido.

## 2. Primer despliegue, con el worker apagado

Con Docker Desktop abierto, desde la carpeta `backend` del repo (`--local-only` arma la imagen en la compu: el armado en la nube de Fly.io la rechazaba con un error 422 de Depot):

```powershell
fly deploy --local-only --ha=false
fly status
fly ips list
```

Tiene que haber **una sola** máquina, en `gru`, con el chequeo en verde. Si `fly ips list` está vacío: `fly ips allocate-v4 --shared` y `fly ips allocate-v6`.

En `fly logs` no tiene que aparecer "los audios del bot no se guardan".

Para el despliegue automático desde `main`:

```powershell
fly tokens create deploy -x 8760h -a micampo-backend
```

Pegar el resultado completo (incluido `FlyV1`) en GitHub → Settings → Secrets and variables → Actions, con el nombre `FLY_API_TOKEN`. Vence al año: anotarlo en el calendario. Hacerlo antes de pasar el cambio a `main`; si no, el despliegue falla y avisa.

## 3. Probar la API y el panel

1. Salud, y la verificación que va a hacer Meta (tiene que contestar `123`):

```powershell
curl.exe https://micampo-backend.fly.dev/salud
curl.exe "https://micampo-backend.fly.dev/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=EL_TOKEN&hub.challenge=123"
```

2. El panel, en la compu: en `frontend/.env`, `VITE_API_URL=https://micampo-backend.fly.dev`, las variables de Supabase y sin `VITE_API_SIMULADA`; después `npm run dev`. Para que el servidor lo acepte, `http://localhost:5173` tiene que estar en `PANEL_ORIGENES` (sacarlo al terminar). Entrar y recorrer las pantallas. **Son los datos reales:** probar una carga solo en Estancia Venado y anularla.
3. La distancia con la base. `fly ssh console` y adentro `python`:

```python
import os, time, psycopg
c = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
t = []
for _ in range(50):
    a = time.perf_counter(); c.execute("select 1"); t.append(time.perf_counter() - a)

print(f"{sorted(t)[25] * 1000:.1f} ms")
```

Se esperan pocos milisegundos (desde Virginia son 100 a 120). Con más de 10, frenar y revisar la región antes de seguir.

## 4. El corte

Conviene un rato tranquilo. Entre apagar un worker y prender el otro no pueden pasar 30 minutos: el bot descarta los mensajes que esperaron más que eso. Mientras no hay ningún worker, los mensajes quedan en la cola de la base y se contestan al prender el nuevo.

1. **Apagar el worker de Render:** Environment → `BOT_WORKER` = `0` → guardar, y esperar a que el despliegue quede en verde ("Live"). El servicio sigue recibiendo y encolando.
2. **Prender el de Fly.io** (reinicia la máquina):

```powershell
fly secrets set BOT_WORKER=1 -a micampo-backend
```

3. **Probar:** mandar un texto y un audio al bot. El webhook todavía entra por Render, pero ya contesta Fly.io: `fly logs` muestra "mensaje … procesado".
4. **Cambiar el webhook en Meta:** Casos de uso → WhatsApp → Configuración → URL de devolución de llamada `https://micampo-backend.fly.dev/webhook/whatsapp`, con el mismo token de verificación. Mandar otro mensaje.
5. **Cambiar el panel:** en Cloudflare, el proyecto `micampo-panel` de Pages → Settings → Variables → `VITE_API_URL` = `https://micampo-backend.fly.dev`, y volver a desplegar: la dirección queda fija al compilar. `PANEL_ORIGENES` no cambia, porque el panel sigue en la misma dirección. Quien lo tenga abierto usa Render hasta recargar, y anda igual.

Un mensaje que justo se estuviera procesando al apagar Render puede tardar 10 minutos en volver a la cola. No se carga dos veces (RB-02).

## 5. Medir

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

1. `fly secrets set BOT_WORKER=0 -a micampo-backend`.
2. Render → `BOT_WORKER` = `1`, y esperar el verde.
3. Meta → la URL de antes: `https://micampo-backend.onrender.com/webhook/whatsapp`.
4. Cloudflare → `VITE_API_URL` = `https://micampo-backend.onrender.com`, y volver a desplegar.

Los datos no se tocan: los dos servicios usan la misma base.

## 6. A los pocos días, apagar Render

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
