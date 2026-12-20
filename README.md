# Mi Campo

Software de gestión para productores agropecuarios. Registra lotes, labores, insumos, cosecha, stock de granos y ventas, y calcula costos y márgenes por lote.

La carga y las consultas se hacen principalmente por un **bot de WhatsApp que entiende audios**. El panel web sirve para consultar, corregir y cargar a mano.

## Cómo funciona

1. La persona manda un audio o texto al bot ("Hoy pulvericé el lote 3 con 2 litros de glifosato por hectárea").
2. El bot transcribe, un modelo de lenguaje arma un **borrador** y el sistema lo valida con reglas fijas.
3. El bot repite lo entendido y pide confirmación (Sí / Corregir / Cancelar).
4. Solo tras el "Sí" se ejecuta la carga, en una única transacción de base de datos.

El modelo de lenguaje nunca escribe en la base: propone, el sistema valida y ejecuta. El panel web usa las mismas operaciones que el bot.

## Herramientas

| Pieza | Tecnología |
|---|---|
| Backend (API y worker del bot) | Python, FastAPI |
| Base de datos, cuentas y audios | Supabase (PostgreSQL con Row Level Security, Auth, Storage) |
| Panel web | PWA instalable, pensada primero para el celular |
| Canal del bot | WhatsApp Cloud API (Meta) |
| Transcripción y modelo de lenguaje | Proveedores intercambiables |

## Estructura del repo

```
backend/           API, operaciones, bot y tests (ver backend/README.md)
frontend/          Panel web (PWA; ver frontend/README.md)
supabase/          Migraciones, catálogo base de productos y configuración local
docs/              Pendientes, guía del bot, contrato de la API, diseño y respaldo
.github/           Tareas programadas y plantillas de issues y pull requests
.claude/agents/    Ayudantes de Claude Code
```

En `docs/`:

| Archivo | Qué tiene |
|---|---|
| `pendientes.md` | Lo que falta hacer |
| `guia-bot.md` | Cómo se usa el bot, qué entiende y cómo probarlo |
| `api-panel.md` | Contrato entre el panel y el backend |
| `diseno.md` | Copia de lectura del Google Doc de diseño |
| `decisiones-para-el-google-doc.md` | Lo decidido que todavía no está en el Google Doc |
| `respaldo.md` | Respaldo diario y cómo restaurarlo |
| `diagramas/`, `marca/` | Diagramas del diseño y logos originales |

El diseño completo está en el Google Doc "MiC - Documento de Diseño". Los requisitos se citan por ID (RN-10, RF-19, RB-05).

## Primeros pasos: instalar y clonar

**Instalar** es tener en tu computadora los programas con los que se trabaja:

- [Git](https://git-scm.com): guarda el historial del código y lo sincroniza con GitHub.
- [Python 3.12 o superior](https://www.python.org): para correr el backend.
- [Docker Desktop](https://www.docker.com/products/docker-desktop): para correr la base de datos local.
- [Supabase CLI](https://supabase.com/docs/guides/local-development) **3.4.0 o superior**: maneja la base local y las migraciones. En Windows se instala con [Scoop](https://scoop.sh) (`scoop install supabase`) y se actualiza con `scoop update supabase`. Verificá con `supabase --version`: las versiones viejas no leen `supabase/config.jsonc`.
- Una cuenta de GitHub con acceso al repo (pedíselo a quien lo administra).

**Vincular Claude** (si trabajás con Claude): después de crear tus cuentas e iniciar sesión, en claude.ai → Settings → Connectors conectá **GitHub** y **Supabase**. Para que Claude pueda pushear y manejar issues, además hay que instalar la app de Claude en el repo desde [github.com/apps/claude](https://github.com/apps/claude/installations/select_target) (lo hace quien administra el repo).

**Clonar** es bajar una copia completa del repo a tu computadora, conectada con GitHub para poder traer y subir cambios. Se hace una sola vez:

```bash
git clone https://github.com/jonibru/micampo.git
cd micampo
git switch development
```

Para levantar la base local (con Docker abierto):

```bash
supabase start        # Postgres, Auth y Storage locales
supabase db reset     # aplica todas las migraciones desde cero
```

La configuración local de Supabase (`supabase/config.jsonc`) ya está en el repo: no hace falta correr `supabase init`. Los tests de la base están explicados en `backend/README.md`.

## Agentes de Claude

En `.claude/agents/` hay ayudantes especializados para Claude Code. Claude los usa solo cuando la tarea es de su tipo, o se le pide por nombre ("usá el agente testing para…"). Con `/agents` se ven y se editan.

| Agente | Para qué |
|---|---|
| `base-de-datos` | Migraciones y tests de la base, con las convenciones del repo |
| `testing` | Busca errores y casos borde en un módulo ya construido; reporta, no arregla |
| `revisor-diseno` | Revisa un cambio terminado contra el diseño y CLAUDE.md antes de mergear; solo lee |

Si un agente se equivoca seguido en lo mismo, se corrige su archivo.

## Cómo trabajamos con git

```
main  <──  development  <──  ramas de trabajo (una por tarea)
```

- **main:** producción. Casi no se toca; solo recibe `development` cuando hay algo probado.
- **development:** integración y prueba. Todo lo nuevo llega primero acá.
- **Ramas de trabajo:** una por trabajo con peso (un módulo de base de datos con sus tests, un módulo del backend, una pantalla, el bot). Salen de `development`, pueden durar días y tener muchos commits, y entran con pull request. Nombre `area/descripcion`:

| Prefijo | Para qué | Ejemplo |
|---|---|---|
| `backend/` | API, operaciones, bot | `backend/modulo-productos` |
| `frontend/` | Panel web | `frontend/formulario-labores` |
| `database/` | Migraciones y RLS | `database/labores` |
| `fix/` | Corrección de un error | `fix/precio-promedio` |

**Todo pasa por `development`.** Lo que no es código (README, documentación, la copia del diseño, el catálogo en CSV) va directo a `development`, sin rama. Lo que es código va en su rama y entra con pull request. Nada va directo a `main`.

### Paso a paso para una tarea

```bash
git switch development && git pull        # 1. traer lo último
git switch -c backend/modulo-productos    # 2. crear tu rama
git add archivo.py                        # 3. elegir qué guardar
git commit -m "Agrega alta de producto (RF-03)"   # 4. guardar (commit)
git push -u origin backend/modulo-productos       # 5. subir a GitHub
```

6. En GitHub, abrí un **pull request** (botón "Compare & pull request") con **base `development`** y pedí revisión a otra persona.
7. Con la aprobación y los tests en verde, se hace merge y se borra la rama. Para la próxima tarea, volvé al paso 1.

Para publicar, se abre un pull request de `development` a `main`.

### Reglas prácticas

- Una rama, una tarea. Si se alarga, dividila.
- Si tardás más de un día, traé los cambios nuevos: `git merge development` estando en tu rama.
- Ante un conflicto (git marca `<<<<<<<` en el archivo), dejá la versión correcta, borrá las marcas y hacé `git add` y `git commit`. Si dudás, preguntá.
- Commits en español y en presente, con el ID del requisito si corresponde.
- Una migración ya mergeada a `development` no se edita: se crea otra nueva.
- Claves y tokens van en `.env` (git lo ignora), nunca en el código.

¿Querés más? Buscá "git flow para principiantes" o la guía oficial en [git-scm.com/book/es](https://git-scm.com/book/es).

## Estado

El piloto 1 (todo menos cosecha y granos) está funcionando: el bot y el panel están desplegados. El piloto 2 (cosecha, envíos, ventas y márgenes) va en la primera quincena de enero de 2027. Lo que falta está en `docs/pendientes.md`.
