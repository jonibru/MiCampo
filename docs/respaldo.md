# Respaldo diario de la base

Todos los días a las 6 de Argentina, GitHub Actions (`.github/workflows/respaldo.yml`) guarda una copia de los datos de la base de Supabase. La copia queda **cifrada** y se puede bajar durante **30 días**.

**El repo es público:** cualquiera con cuenta de GitHub puede bajar los artefactos. Por eso el respaldo se cifra al vuelo (nunca existe un archivo sin cifrar en GitHub) y el log solo muestra cuántas tablas tiene. Quien no tenga la clave no puede abrirlo.

## Qué guarda y qué no

| Archivo | Contenido |
|---|---|
| `datos-AAAA-MM-DD.dump.gpg` | Los datos de todas las tablas del esquema `public`: establecimientos, cargas, stock, costos, auditoría, mensajes del bot, etc. |
| `auth-AAAA-MM-DD.dump.gpg` | Los usuarios de Supabase Auth (`auth.users` y `auth.identities`), para que sigan entrando al panel con la misma cuenta. |

**No guarda la estructura** (tablas, funciones, reglas de RLS, roles). Esa sale de `supabase/migrations`, que ya está en el repo. Al restaurar se aplican primero las migraciones y después se cargan los datos encima.

**Tampoco guarda los audios** del bucket `audios-whatsapp`: son archivos de Storage, no filas de la base. Si se pierden, quedan las transcripciones y las cargas, que sí están en el respaldo.

## Puesta en marcha (una vez)

1. Generar la clave del cifrado en tu máquina. La clave no se pega en el chat ni se sube al repo:
   ```bash
   openssl rand -base64 32
   ```
2. Guardarla en **dos lugares**:
   - En GitHub, en el repo: Settings → Secrets and variables → Actions → New repository secret, con el nombre `RESPALDO_CLAVE`.
   - Fuera de GitHub, en un gestor de contraseñas. Si se pierde, los respaldos no se pueden abrir.
3. `DATABASE_ADMIN_URL` ya está cargado como secret, porque lo usa el tipo de cambio. Tiene que ser la conexión de sesión (puerto 5432), no la de transacción (6543).
4. El workflow tiene que estar en `main`: GitHub corre las tareas programadas solo desde la rama por defecto. Después de mergearlo a `main`, correrlo una vez a mano (Actions → Respaldo diario → Run workflow) y confirmar que terminó en verde y que el log dice "Tablas en el respaldo: 32 de public y 2 de auth" (el número de public crece si se agregan tablas).

Si falla, GitHub avisa por mail. En un repo público, GitHub pausa las tareas programadas después de 60 días sin actividad: si eso pasa, se reactivan desde la pestaña Actions.

## Cómo restaurarlo

Se restaura en un **proyecto de Supabase nuevo** (o en una base local, para revisar algo). No se restaura sobre la base en uso: el paso 4 vacía las tablas antes de cargar.

Hace falta `gpg` (viene con Git para Windows) y las herramientas de PostgreSQL 17 (`pg_restore` y `psql`). Si no las tenés instaladas, se pueden usar con Docker, cambiando `pg_restore` por `docker run --rm -i postgres:17 pg_restore` y lo mismo con `psql`.

1. **Bajar el respaldo.** En GitHub, Actions → Respaldo diario, elegir la corrida del día que se quiere recuperar y bajar el artefacto `respaldo-AAAA-MM-DD` (viene en un .zip). Descomprimirlo en una carpeta fuera del repo.

2. **Preparar la base destino.** En un proyecto de Supabase nuevo, aplicar todas las migraciones de `supabase/migrations`, en orden (por ejemplo, con `npx supabase db push --db-url "<conexión de administrador del proyecto nuevo>"`). Después darle login a `micampo_app` como dice el README del backend, en la sección "Rol del backend en la nube".

3. **Descifrar a SQL.** Pide la clave (`RESPALDO_CLAVE`). El resultado tiene datos personales, así que se borra al terminar y nunca se sube al repo:
   ```bash
   gpg --pinentry-mode loopback -d auth-AAAA-MM-DD.dump.gpg  | pg_restore -f -  > restaurar.sql
   gpg --pinentry-mode loopback -d datos-AAAA-MM-DD.dump.gpg | pg_restore -f - >> restaurar.sql
   ```
   Los usuarios de auth van primero porque las tablas del sistema los referencian.

4. **Cargar los datos.** Todo en una transacción: si algo falla, no queda nada a medias.
   ```bash
   psql "<conexión de administrador del proyecto nuevo>" -v ON_ERROR_STOP=1 --single-transaction \
     -c "set session_replication_role = replica" \
     -c "do \$\$ begin execute (select 'truncate ' || string_agg(format('%I.%I', schemaname, tablename), ', ') from pg_tables where schemaname = 'public'); end \$\$" \
     -f restaurar.sql
   rm restaurar.sql
   ```
   - El `session_replication_role = replica` apaga los triggers mientras se cargan los datos. Si no se apagan, se volvería a calcular el stock, se duplicaría la auditoría y las reglas de carga rechazarían filas anuladas. Los datos ya vienen calculados como estaban.
   - El `truncate` vacía las filas que cargan las propias migraciones (catálogo, tipos de labor, cultivos), para que no choquen con las del respaldo.

5. **Apuntar el sistema a la base nueva.** Actualizar `DATABASE_URL` y `DATABASE_ADMIN_URL` (en `.env`, en Northflank, en Render mientras siga de respaldo, y en el secret de GitHub) y `SUPABASE_URL`, `SUPABASE_JWT_SECRET` y `SUPABASE_PUBLISHABLE_KEY`. Las cuentas del panel siguen andando con la misma contraseña.

## Prueba hecha (12/12/2026)

Se hizo un respaldo real de la base de la nube con estos mismos comandos (los dos archivos, cifrados). Se restauró en una base local nueva con todas las migraciones aplicadas:

- 34 tablas (32 de public y 2 de auth), 529 filas en la nube y 529 restauradas, sin diferencias en ninguna tabla.
- Como `micampo_app`, con el contexto de La Victoria, se leyeron bien los valores de referencia y el stock.
- Con una clave equivocada, gpg no lo abre.

Los archivos de la prueba se borraron al terminar.
