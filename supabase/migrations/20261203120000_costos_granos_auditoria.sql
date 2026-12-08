-- Costos del establecimiento, cosecha y granos, auditoría de las tablas globales y defensas de datos.
-- Diseño: modelo de datos (grupos "Costos del establecimiento" y "Cosecha y granos"), RN-01, RN-02, RN-05, RN-07,
-- RN-08, RN-09, RN-15, RN-16, RN-20, RN-27, RN-32, RN-33, RF-14, RF-16, RF-20, RF-30, RF-31, RF-41, RNF-05.
--
-- Alcance: las tablas, sus reglas de integridad, la protección y los permisos. Las operaciones del piloto 2
-- (costo de embolsar y flete total, movimientos que genera una cosecha, stock de granos con aviso de negativo,
-- ventas, rinde y márgenes) se suman después, sin cambiar las tablas.
--
-- Decisiones del equipo (2/12/2026):
--   * Moneda (RN-01): sueldos, viáticos, mantenimiento, otros gastos y el flete dicho pueden venir en pesos. Se
--     guarda lo dicho en su moneda, el tipo de cambio con su fuente y el importe en US$ (mismo patrón que labor).
--     El embolsado queda en US$/t.
--   * costo_general.mes es el primer día del mes. Un sueldo lleva empleado; un viático puede llevarlo;
--     mantenimiento y "otro", no. "Otro" lleva descripción. El encargado también carga costos generales.
--   * Visibilidad (RB-18): costos generales y sueldos los ven solo el dueño y el encargado con 'todo' ('costos' es
--     "labores, insumos y compras"). Un encargado sin 'todo' no ve ningún costo general ni sueldo y no carga sueldos;
--     sí carga viáticos, mantenimiento y otros (app.cargar_costo_general devuelve solo el id) y los anula sin verlos
--     (app.anular_costo_general). Ventas, flete y embolsado de granos: los filtrará el backend (piloto 2).
--   * Sueldo con historial: un cambio de sueldo es una fila nueva en sueldo_empleado (tabla agregada al modelo). Lo
--     carga y lo anula solo el dueño (como valor_referencia, RN-29).
--   * Textos opcionales (descripción, motivo, patente, carta de porte): nulos o con algún carácter visible.
--   * movimiento_grano: un camión por defecto en envíos y ventas desde el bolsón (RN-27).
--   * Camiones guardados (tabla camion, agregada al modelo): nombre, alias, patentes del chasis y del acoplado. En un
--     envío o una venta desde el bolsón, las patentes que no se digan se copian del camión al cargar.
--   * acopio se puede borrar si no está en uso, como campo y lote. empleado no se borra: se da de baja con activo.
--   * movimiento_grano: kg siempre positivos; el sentido lo dan desde y hacia (bolsón, acopio sin vender,
--     vendido). El ajuste solo saca grano (RN-33). Una venta desde el bolsón puede indicar el acopio que compra.
--   * La cosecha va en un ciclo sembrado y del mismo cultivo; un ciclo con cosechas no cambia ni pierde su cultivo
--     (tampoco anulando su siembra).
--
-- AVISO: esta migración cambia cosas creadas en migraciones anteriores. La versión vigente es la de acá:
--   app.auditar        con el argumento 'global', la fila de auditoría queda sin establecimiento
--   catalogo_producto, tipo_cambio, cultivo, tipo_labor   auditoría (modo 'global')
--   ciclo              nuevo trigger: con cosechas no cambia su cultivo ni vuelve a estar sin siembra
--   mensaje_bot, evento_bot  políticas nuevas: cada usuario ve solo lo suyo; el dueño, todo
--   app.mensaje_del_contexto además exige que el mensaje sea de la persona del contexto (o que sea el dueño)
--   app.tomar_mensaje  se rechaza con un usuario o un establecimiento en el contexto (solo la usa el worker)
--   app.normalizar     recorta y unifica todo blanco Unicode y quita los de ancho cero; se reconstruyen sus índices
--   labor              nuevo trigger: tipo de cambio dicho válido y descripción visible en "otra"
--   catalogo_producto, producto, mensaje_bot  checks nuevos: modelo, rodado e id_canal con algún carácter visible
--   todas las tablas   checks nuevos: numeric sin NaN ni infinito, fechas finitas, nombres con algún carácter
--                      visible (app.rechazar_no_finitos y el bloque del final)

-- Auditoría de las tablas globales (RNF-05) -----------------------------------------------------------
-- Decisión del equipo: las tablas globales no son excepción; toda escritura deja su fila.
-- Las filas de tablas globales quedan con establecimiento_id nulo: la política de auditoria las deja fuera
-- de la vista de todo establecimiento (el backend no las ve; solo el administrador desde la base).
create or replace function app.auditar() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_antes jsonb := case when tg_op in ('UPDATE', 'DELETE') then to_jsonb(old) - 'codigo_verificacion_hash' end;
  v_despues jsonb := case when tg_op in ('INSERT', 'UPDATE') then to_jsonb(new) - 'codigo_verificacion_hash' end;
  v_fila jsonb;
  v_est uuid;
begin
  if tg_op = 'UPDATE' and v_antes = v_despues then
    return null;
  end if;
  v_fila := coalesce(v_despues, v_antes);
  v_est := case
    when tg_nargs > 0 and tg_argv[0] = 'global' then null
    when tg_table_name = 'establecimiento' then (v_fila ->> 'id')::uuid
    else coalesce((v_fila ->> 'establecimiento_id')::uuid, app.establecimiento_id())
  end;
  insert into public.auditoria
    (establecimiento_id, tabla, registro_id, accion, antes, despues, usuario_id, origen, mensaje_id)
  values
    (v_est, tg_table_name, (v_fila ->> 'id')::uuid, lower(tg_op), v_antes, v_despues,
     app.usuario_id(), app.origen(), app.mensaje_id());
  return null;
end
$$;

create trigger catalogo_producto_auditar after insert or update or delete on public.catalogo_producto
  for each row execute function app.auditar('global');
create trigger tipo_cambio_auditar after insert or update or delete on public.tipo_cambio
  for each row execute function app.auditar('global');
create trigger cultivo_auditar after insert or update or delete on public.cultivo
  for each row execute function app.auditar('global');
create trigger tipo_labor_auditar after insert or update or delete on public.tipo_labor
  for each row execute function app.auditar('global');

-- Tipo de cambio de una carga en pesos (RN-01, RN-16) ---------------------------------------------------
-- Mismo criterio que compra y labor: si no se dice, el vigente a la fecha con su fuente (automático o manual);
-- si se dice, queda como manual. Sin pesos, no lleva tipo de cambio. Devuelve (tipo de cambio, fuente).
create function app.tipo_cambio_de_carga(p_moneda text, p_tipo_cambio numeric, p_fecha date,
                                         out tipo_cambio numeric, out fuente text)
language plpgsql stable set search_path = ''
as $$
declare v_tc record;
begin
  if p_moneda = 'ARS' then
    if p_tipo_cambio is null then
      select * into v_tc from app.tipo_cambio_vigente(p_fecha);
      if v_tc.id is null then
        raise exception 'no hay tipo de cambio cargado para el %', to_char(p_fecha, 'DD/MM/YYYY')
          using errcode = '23514';
      end if;
      tipo_cambio := v_tc.valor;
      fuente := v_tc.fuente;
    elsif not (p_tipo_cambio > 0 and p_tipo_cambio < 'Infinity'::numeric) or p_tipo_cambio = 'NaN'::numeric then
      -- Se valida antes de dividir: el check de la tabla llegaría tarde (división por cero).
      raise exception 'el tipo de cambio tiene que ser mayor que cero' using errcode = '23514';
    else
      tipo_cambio := p_tipo_cambio;
      fuente := 'manual';
    end if;
  elsif p_tipo_cambio is not null then
    raise exception 'el tipo de cambio va solo con importes en pesos' using errcode = '23514';
  end if;
end
$$;

-- Texto normalizado para comparar nombres (reemplaza la versión de 20261125140000_productos_stock.sql) -----------
-- La anterior hacía btrim (solo espacios) antes de pasar los blancos a un espacio: una tabulación, un salto de línea
-- o un espacio duro al principio o al final quedaban como un espacio y el nombre se duplicaba. Ahora: minúsculas y sin
-- acentos; los caracteres de ancho cero se quitan; cualquier otro blanco Unicode (espacio duro, ideográfico, eme,
-- tabulación, salto de línea) cuenta como un espacio; y se recortan los de los bordes.
create or replace function app.normalizar(p_texto text) returns text
language sql immutable set search_path = ''
as $$
  select btrim(regexp_replace(
           regexp_replace(lower(extensions.unaccent('extensions.unaccent'::regdictionary, coalesce(p_texto, ''))),
                          '[​-‍⁠﻿]', '', 'g'),
           '[[:space:]   -     　]+', ' ', 'g'))
$$;

-- Los índices que ya usaban app.normalizar (repuestos del catálogo y de los productos) se reconstruyen con la versión
-- nueva. En la nube el catálogo no tiene repuestos y no hay productos: no hay duplicados que puedan aparecer. Si los
-- hubiera, el REINDEX falla y la migración no aplica nada.
do $$
declare i record;
begin
  for i in
    select x.indexrelid::regclass as indice
    from pg_catalog.pg_index x
    join pg_catalog.pg_class c on c.oid = x.indrelid
    where c.relnamespace = 'public'::regnamespace and pg_catalog.pg_get_indexdef(x.indexrelid) ~ 'app\.normalizar'
  loop
    execute format('reindex index %s', i.indice);
  end loop;
end
$$;

-- Costos del establecimiento (RN-15, RF-20) ------------------------------------------------------------
-- Sueldos, viáticos, mantenimiento y otros gastos: no entran en el costo de una labor ni en el margen por
-- lote. Los fletes (movimiento_grano), los desmontes (desmonte) y los repuestos usados (movimiento_stock)
-- viven en sus propias tablas.

-- Empleados: datos que se cargan, no usuarios del sistema. Se dan de baja con activo, no se borran.
create table public.empleado (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null check (length(btrim(nombre)) > 0),
  activo boolean not null default true,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id)
);
-- Sin distinguir mayúsculas, tildes ni espacios de más (como los repuestos): el bot empareja el nombre dicho.
create unique index empleado_nombre_uk on public.empleado (establecimiento_id, app.normalizar(nombre));

-- Sueldo de cada empleado (agregado al modelo del diseño). Es la referencia, como valor_referencia: un cambio es
-- una fila nueva y nunca se pisa la anterior. Rige desde el mes indicado (primer día); el vigente para un mes
-- es la última fila con desde anterior o igual a ese mes (app.sueldo_vigente). Va en la moneda en que se
-- paga, sin tipo de cambio: se pasa a US$ en cada costo_general, al tipo de cambio de ese mes.
-- Lo que se pagó de verdad cada mes es el costo_general de tipo sueldo.
-- Lo carga solo el dueño (como valor_referencia, RN-29). Es una carga completa: un "desde" cargado mal se anula
-- (RN-09) y la fila anulada deja de contar para el sueldo vigente.
create table public.sueldo_empleado (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null,
  empleado_id uuid not null,
  desde date not null check (extract(day from desde) = 1),
  moneda text not null default 'USD' check (moneda in ('USD', 'ARS')),
  monto numeric(18, 2) not null check (monto > 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  -- Orden exacto de carga, para desempatar dos cambios con el mismo desde.
  orden bigint generated always as identity,
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, empleado_id) references public.empleado (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null))
);
create index sueldo_empleado_vigente_idx on public.sueldo_empleado (establecimiento_id, empleado_id, desde desc, orden desc)
  where anulada_en is null;

create function app.sueldo_vigente(p_empleado uuid, p_mes date)
returns table (id uuid, desde date, moneda text, monto numeric)
language sql stable set search_path = ''
as $$
  select s.id, s.desde, s.moneda, s.monto
  from public.sueldo_empleado s
  where s.establecimiento_id = app.establecimiento_id()
    and s.empleado_id = p_empleado
    and s.desde <= p_mes
    and s.anulada_en is null
  order by s.desde desc, s.orden desc
  limit 1
$$;

-- Costos generales: lo que se gastó en un mes. El mantenimiento de acá es lo que no son repuestos (mano de obra,
-- service, taller): los repuestos usados ya cuentan como mantenimiento por movimiento_stock (RF-19). La base
-- no puede distinguirlos; lo aclara el bot al cargar.
create table public.costo_general (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  -- Mes al que corresponde el costo, guardado como su primer día.
  mes date not null check (extract(day from mes) = 1),
  tipo text not null check (tipo in ('sueldo', 'viatico', 'mantenimiento', 'otro')),
  empleado_id uuid,
  descripcion text,
  -- Lo dicho, en su moneda (RN-01). En pesos, el tipo de cambio vigente el día en que se carga (RN-16), o el que
  -- se diga (manual).
  moneda text not null default 'USD' check (moneda in ('USD', 'ARS')),
  monto numeric(18, 2) not null check (monto > 0),
  tipo_cambio numeric(14, 4) check (tipo_cambio is null or tipo_cambio > 0),
  tipo_cambio_fuente text check (tipo_cambio_fuente in ('automatico', 'manual')),
  -- Calculado por el sistema: lo que suma en los totales.
  monto_usd numeric(16, 2) not null check (monto_usd >= 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, empleado_id) references public.empleado (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null)),
  check ((moneda = 'ARS') = (tipo_cambio is not null and tipo_cambio_fuente is not null)),
  check (tipo <> 'sueldo' or empleado_id is not null),
  check (empleado_id is null or tipo in ('sueldo', 'viatico')),
  -- "Otro" dice qué fue. La descripción, si viene, tiene algún carácter visible (nula, nunca vacía).
  check (tipo <> 'otro' or descripcion is not null),
  constraint costo_general_descripcion_visible
    check (descripcion is null
           or descripcion ~ '[^[:space:]   -‍    ⁠　﻿]')
);
create index costo_general_mes_idx on public.costo_general (establecimiento_id, mes);
create index costo_general_empleado_idx on public.costo_general (establecimiento_id, empleado_id)
  where empleado_id is not null;

create function app.costo_general_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare v_tc record;
begin
  -- RB-18: el pago de un sueldo lo cargan solo el dueño y el encargado con visibilidad 'todo'.
  if new.tipo = 'sueldo' and current_user = 'micampo_app' and app.visibilidad() <> 'todo' then
    raise exception 'no tenés permiso para cargar sueldos' using errcode = '42501', hint = 'sin_permiso_sueldos';
  end if;
  -- Un costo del mes no tiene fecha propia: el tipo de cambio es el del día en que se carga (decisión del equipo).
  select * into v_tc from app.tipo_cambio_de_carga(
    new.moneda, new.tipo_cambio, (now() at time zone 'America/Argentina/Buenos_Aires')::date);
  new.tipo_cambio := v_tc.tipo_cambio;
  new.tipo_cambio_fuente := v_tc.fuente;
  new.monto_usd := round(new.monto / coalesce(new.tipo_cambio, 1), 2);
  return new;
end
$$;
create trigger costo_general_antes_de_insertar before insert on public.costo_general
  for each row execute function app.costo_general_antes_de_insertar();

-- Cosecha y granos (RN-05, RN-20, RN-27, RN-32, RN-33) ------------------------------------------------

-- Acopios: lista del establecimiento; el bot empareja el nombre dicho con esta lista.
create table public.acopio (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null check (length(btrim(nombre)) > 0),
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id)
);
create unique index acopio_nombre_uk on public.acopio (establecimiento_id, app.normalizar(nombre));

-- Patente normalizada: mayúsculas, sin espacios (tampoco Unicode ni de ancho cero), guiones ni puntos. Acepta el
-- formato viejo (ABC123) y el Mercosur (AB123CD) sin validar el formato: solo unifica cómo se escribe ("ab 123 cd",
-- "AB-123-CD" y "AB123CD" son la misma). Un texto de solo blancos queda vacío y lo rechaza el check de texto visible.
create function app.normalizar_patente(p_patente text) returns text
language sql immutable set search_path = ''
as $$
  select upper(regexp_replace(p_patente,
    '[[:space:]   -‍    ⁠　﻿‐-―.-]', '', 'g'))
$$;

-- Camiones guardados (agregado al modelo del diseño): el productor dice "lo mandé en el camión de Walter" y las
-- patentes se completan solas en el envío. Lista del establecimiento como acopio: el bot empareja el nombre o un
-- alias; se borra si no está en uso (la clave foránea de movimiento_grano lo impide si lo está, RN-07) y además se
-- puede dar de baja con activo. Las patentes son opcionales.
create table public.camion (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null check (length(btrim(nombre)) > 0),
  alias text[] not null default '{}',
  patente_chasis text,
  patente_acoplado text,
  activo boolean not null default true,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  constraint camion_patente_chasis_visible
    check (patente_chasis is null
           or patente_chasis ~ '[^[:space:]   -‍    ⁠　﻿]'),
  constraint camion_patente_acoplado_visible
    check (patente_acoplado is null
           or patente_acoplado ~ '[^[:space:]   -‍    ⁠　﻿]')
);
create unique index camion_nombre_uk on public.camion (establecimiento_id, app.normalizar(nombre));

create function app.camion_normalizar_patentes() returns trigger
language plpgsql set search_path = ''
as $$
begin
  new.patente_chasis := app.normalizar_patente(new.patente_chasis);
  new.patente_acoplado := app.normalizar_patente(new.patente_acoplado);
  return new;
end
$$;
create trigger camion_normalizar_patentes before insert or update on public.camion
  for each row execute function app.camion_normalizar_patentes();

-- Cosecha (RF-30): la producción de un ciclo, en kilos como se pesaron, con humedad opcional (la merma es
-- solo informativa, RN-05) y su destino: el bolsón del grano o directo a un acopio. De acá sale el rinde.
-- Si va al bolsón, el costo de embolsar se suma al ciclo (RN-20): el precio por t (US$) es el dicho o, si no se
-- dice, el valor de referencia vigente; el costo lo calcula el sistema al cargarla (operación del piloto 2).
create table public.cosecha (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null,
  ciclo_id uuid not null,
  cultivo_id uuid not null references public.cultivo (id),
  fecha date not null,
  kg numeric(14, 2) not null check (kg > 0),
  humedad_pct numeric(4, 1) check (humedad_pct is null or (humedad_pct >= 0 and humedad_pct < 100)),
  destino text not null check (destino in ('bolson', 'acopio')),
  acopio_id uuid,
  precio_embolsado_t_usd numeric(14, 4) check (precio_embolsado_t_usd is null or precio_embolsado_t_usd >= 0),
  -- Calculado por el sistema
  valor_referencia_id uuid,
  costo_embolsado_usd numeric(16, 2) check (costo_embolsado_usd is null or costo_embolsado_usd >= 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, ciclo_id) references public.ciclo (establecimiento_id, id),
  foreign key (establecimiento_id, acopio_id) references public.acopio (establecimiento_id, id),
  foreign key (establecimiento_id, valor_referencia_id) references public.valor_referencia (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null)),
  check ((destino = 'acopio') = (acopio_id is not null)),
  -- El embolsado va solo en lo que entra al bolsón.
  check (destino = 'bolson'
         or (precio_embolsado_t_usd is null and valor_referencia_id is null and costo_embolsado_usd is null))
);
create index cosecha_ciclo_idx on public.cosecha (establecimiento_id, ciclo_id);
create index cosecha_fecha_idx on public.cosecha (establecimiento_id, cultivo_id, fecha);

-- La cosecha va en un ciclo sembrado (RN-02: la siembra fija cultivo y campaña y lo pasa a abierto; uno en
-- preparación, aunque tenga un cultivo planeado, no tiene siembra) y es del cultivo de ese ciclo: si no se
-- dice, lo toma del ciclo; si se dice otro, se rechaza. Un ciclo cerrado sí acepta cosechas.
-- Es una regla de integridad entre dos tablas, por eso va en un trigger.
--
-- Concurrencia: la fila del ciclo se bloquea con FOR NO KEY UPDATE, el mismo candado que toma cualquier UPDATE del
-- ciclo (cambiar cultivo o campaña, anular la siembra, cerrar o reabrir). Así una cosecha y un cambio del ciclo hechos
-- a la vez se ordenan: si el cambio llegó primero, la cosecha espera y lee el ciclo ya cambiado; si la cosecha llegó
-- primero, el cambio espera y su trigger (app.ciclo_con_cosechas_conserva_su_cultivo) ve la cosecha confirmada.
-- Por qué este candado y no otro:
--   * FOR KEY SHARE (el de la clave foránea) no choca con un UPDATE que no toca claves: no alcanza.
--   * FOR SHARE alcanza, pero dos cosechas del mismo ciclo lo compartirían y, si una transacción después actualizara
--     el ciclo (pasar de compartido a exclusivo), las dos se trabarían entre sí (deadlock).
--   * FOR UPDATE choca además con las claves foráneas de las cargas que apuntan al ciclo (labores): más de lo necesario.
-- Dos cosechas del mismo ciclo quedan en fila (son cargas cortas). No hay deadlock con labores ni con cerrar lote:
-- esas toman el lote y después el ciclo, y una cosecha toma solo el ciclo (cada carga es su propia transacción, RNF-01).
create function app.cosecha_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_ciclo public.ciclo;
begin
  select * into v_ciclo from public.ciclo
  where id = new.ciclo_id and establecimiento_id = new.establecimiento_id
  for no key update;
  if not found then
    -- Un ciclo que no se ve (de otro establecimiento o inexistente) lo rechazan el RLS o la clave foránea.
    return new;
  end if;
  if v_ciclo.estado = 'en_preparacion' or v_ciclo.campana_anio is null or v_ciclo.cultivo_id is null then
    raise exception 'el ciclo no está sembrado: la cosecha va en un ciclo con su siembra cargada'
      using errcode = '23514', hint = 'ciclo_sin_siembra';
  end if;
  if new.cultivo_id is null then
    new.cultivo_id := v_ciclo.cultivo_id;
  elsif new.cultivo_id <> v_ciclo.cultivo_id then
    raise exception 'la cosecha es de %, pero el ciclo es de %',
      (select nombre from public.cultivo where id = new.cultivo_id), app.nombre_ciclo(v_ciclo.id)
      using errcode = '23514', hint = 'cultivo_distinto';
  end if;
  return new;
end
$$;
create trigger cosecha_antes_de_insertar before insert on public.cosecha
  for each row execute function app.cosecha_antes_de_insertar();

-- Un ciclo con cosechas vigentes no cambia ni pierde su cultivo, ni vuelve a quedar sin siembra o sin campaña:
-- la cosecha quedaría en un ciclo de otro grano o sin sembrar (rinde y margen inconsistentes). Vale para el
-- backend y para el sistema: anular la única siembra de un ciclo con cosechas también se rechaza. Para cambiarlo,
-- primero se anulan las cosechas. Cambiar la campaña a otra (RN-31) sí se puede.
create function app.ciclo_con_cosechas_conserva_su_cultivo() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if (new.cultivo_id is distinct from old.cultivo_id
      or (new.campana_anio is null and old.campana_anio is not null)
      or (new.estado = 'en_preparacion' and old.estado <> 'en_preparacion'))
     and exists (select 1 from public.cosecha where ciclo_id = old.id and anulada_en is null) then
    raise exception 'el ciclo de % tiene cosechas cargadas: no se le cambia el cultivo ni se anula su siembra; '
                    'primero hay que anular las cosechas', app.nombre_ciclo(old.id)
      using errcode = '23514', hint = 'ciclo_con_cosechas';
  end if;
  return new;
end
$$;
create trigger ciclo_con_cosechas_conserva_su_cultivo before update on public.ciclo
  for each row execute function app.ciclo_con_cosechas_conserva_su_cultivo();

-- Movimientos de granos: un solo registro para todo el stock de granos. El stock de cada grano en cada
-- ubicación (bolsón, cada acopio sin vender, vendido) es la suma de lo que entra (hacia) menos lo que sale
-- (desde), sin importar lote ni variedad. Puede quedar negativo: se permite, se avisa y se marca (RN-32).
--   cosecha  entra al bolsón o a un acopio; lo genera la carga de la cosecha (piloto 2), nunca el backend
--   envio    del bolsón a un acopio, en camiones, con flete (RF-14, RN-27)
--   venta    desde un acopio o desde el bolsón, pasa a vendido, con precio bruto por t (RF-16)
--   ajuste   salida que no es venta: merma, consumo propio, pérdidas (RF-41); sin precio, motivo opcional
-- Los kilos son siempre positivos; el sentido lo dan desde y hacia.
create table public.movimiento_grano (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null,
  cultivo_id uuid not null references public.cultivo (id),
  fecha date not null,
  kg numeric(14, 2) not null check (kg > 0),
  tipo text not null check (tipo in ('cosecha', 'envio', 'venta', 'ajuste')),
  desde text check (desde in ('bolson', 'acopio')),
  hacia text check (hacia in ('bolson', 'acopio', 'vendido')),
  acopio_id uuid,
  cosecha_id uuid unique,
  -- Ventas (RF-16): precio bruto en US$/t, humedad opcional; el secado no se calcula.
  precio_bruto_t_usd numeric(14, 4) check (precio_bruto_t_usd is null or precio_bruto_t_usd > 0),
  humedad_pct numeric(4, 1) check (humedad_pct is null or (humedad_pct >= 0 and humedad_pct < 100)),
  -- Ajustes (RF-41). Opcional: si viene, con algún carácter visible (nulo, nunca vacío).
  motivo text,
  -- Camiones (envíos y ventas desde el bolsón, RN-27). El flete por camión dicho va en su moneda (RN-01): en
  -- pesos, con el tipo de cambio vigente a la fecha del movimiento o el que se diga. Si no se dice, el de
  -- referencia (piloto 2). El total lo calcula el sistema y va a los costos del establecimiento.
  camiones integer check (camiones is null or camiones > 0),
  moneda text not null default 'USD' check (moneda in ('USD', 'ARS')),
  flete_camion numeric(18, 2) check (flete_camion is null or flete_camion >= 0),
  tipo_cambio numeric(14, 4) check (tipo_cambio is null or tipo_cambio > 0),
  tipo_cambio_fuente text check (tipo_cambio_fuente in ('automatico', 'manual')),
  -- Calculados por el sistema
  flete_camion_usd numeric(14, 4) check (flete_camion_usd is null or flete_camion_usd >= 0),
  valor_referencia_id uuid,
  flete_usd numeric(16, 2) check (flete_usd is null or flete_usd >= 0),
  -- Datos del camión, opcionales. Con un camión guardado, las patentes que no se digan se copian de él al cargar y
  -- quedan guardadas acá: si después cambia la patente del camión, el movimiento conserva la del momento (RN-10). Con
  -- varios camiones, camion_id y las patentes describen uno. RN-08: una carta de porte repetida se avisa, no se
  -- rechaza (no es única).
  camion_id uuid,
  patente_chasis text,
  patente_acoplado text,
  carta_porte text,
  kg_brutos numeric(14, 2) check (kg_brutos is null or kg_brutos > 0),
  tara_kg numeric(14, 2) check (tara_kg is null or tara_kg >= 0),
  -- RN-32: marca para revisar un stock negativo (la calcula la operación del piloto 2).
  revisar boolean not null default false,
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  -- Orden exacto de carga: dentro de una misma transacción todos los movimientos tienen la misma hora.
  orden bigint generated always as identity,
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, acopio_id) references public.acopio (establecimiento_id, id),
  foreign key (establecimiento_id, cosecha_id) references public.cosecha (establecimiento_id, id),
  foreign key (establecimiento_id, valor_referencia_id) references public.valor_referencia (establecimiento_id, id),
  foreign key (establecimiento_id, camion_id) references public.camion (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null)),
  -- De dónde sale y a dónde va cada tipo de movimiento (RN-33).
  check (coalesce(case tipo
    when 'cosecha' then desde is null and hacia in ('bolson', 'acopio')
    when 'envio' then desde = 'bolson' and hacia = 'acopio'
    when 'venta' then desde in ('bolson', 'acopio') and hacia = 'vendido'
    when 'ajuste' then desde in ('bolson', 'acopio') and hacia is null
  end, false)),
  -- Si sale de un acopio o entra a uno, se dice cuál. Una venta desde el bolsón puede indicar quién compra.
  check (acopio_id is not null or (desde is distinct from 'acopio' and hacia is distinct from 'acopio')),
  check (acopio_id is null or tipo = 'venta'
         or desde is not distinct from 'acopio' or hacia is not distinct from 'acopio'),
  check ((tipo = 'cosecha') = (cosecha_id is not null)),
  check ((tipo = 'venta') = (precio_bruto_t_usd is not null)),
  check (tipo = 'venta' or humedad_pct is null),
  check (tipo = 'ajuste' or motivo is null),
  -- Camiones: en los envíos y en las ventas desde el bolsón, y solo ahí.
  check ((tipo = 'envio' or (tipo = 'venta' and desde = 'bolson')) = (camiones is not null)),
  check (camiones is not null
         or (flete_camion is null and flete_camion_usd is null and valor_referencia_id is null and flete_usd is null
             and camion_id is null and patente_chasis is null and patente_acoplado is null and carta_porte is null
             and kg_brutos is null and tara_kg is null)),
  check (kg_brutos is null or tara_kg is null or tara_kg < kg_brutos),
  -- La moneda y el tipo de cambio son los del flete dicho.
  check ((moneda = 'ARS') = (tipo_cambio is not null and tipo_cambio_fuente is not null)),
  check (moneda = 'USD' or flete_camion is not null),
  -- Textos opcionales: nulos o con algún carácter visible, nunca vacíos ni solo blancos.
  constraint movimiento_grano_motivo_visible
    check (motivo is null or motivo ~ '[^[:space:]   -‍    ⁠　﻿]'),
  constraint movimiento_grano_patente_chasis_visible
    check (patente_chasis is null
           or patente_chasis ~ '[^[:space:]   -‍    ⁠　﻿]'),
  constraint movimiento_grano_patente_acoplado_visible
    check (patente_acoplado is null
           or patente_acoplado ~ '[^[:space:]   -‍    ⁠　﻿]'),
  constraint movimiento_grano_carta_porte_visible
    check (carta_porte is null
           or carta_porte ~ '[^[:space:]   -‍    ⁠　﻿]')
);
-- Visibilidad (RB-18): las ventas (precio), el flete y el embolsado de movimiento_grano y cosecha hoy los ve todo
-- miembro del establecimiento. Decisión del equipo: no se restringe en la base por ahora; el backend los filtra según
-- app.visibilidad() cuando sume las operaciones del piloto 2.
create index movimiento_grano_cultivo_idx on public.movimiento_grano (establecimiento_id, cultivo_id, fecha, orden);
create index movimiento_grano_acopio_idx on public.movimiento_grano (establecimiento_id, acopio_id)
  where acopio_id is not null;
create index movimiento_grano_carta_porte_idx on public.movimiento_grano (establecimiento_id, carta_porte)
  where carta_porte is not null;
create index movimiento_grano_camion_idx on public.movimiento_grano (establecimiento_id, camion_id)
  where camion_id is not null;

-- Camiones por defecto (RN-27) y el flete dicho pasado a US$ al cargarlo (RN-01, RN-10). El de referencia y el total,
-- en el piloto 2.
create function app.movimiento_grano_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare v_tc record;
begin
  -- RN-27: un camión por defecto en los envíos y las ventas desde el bolsón. En los demás tipos, camiones va vacío
  -- (lo exige un check), por eso el valor por defecto no puede ser de la columna.
  if new.camiones is null and (new.tipo = 'envio' or (new.tipo = 'venta' and new.desde = 'bolson')) then
    new.camiones := 1;
  end if;
  -- Patentes: las dichas mandan; las que no se dicen se copian del camión guardado (y quedan fijas, RN-10). Un camión
  -- de otro establecimiento no se ve: no copia nada y lo rechaza la clave foránea.
  new.patente_chasis := app.normalizar_patente(new.patente_chasis);
  new.patente_acoplado := app.normalizar_patente(new.patente_acoplado);
  if new.camion_id is not null then
    select coalesce(new.patente_chasis, c.patente_chasis), coalesce(new.patente_acoplado, c.patente_acoplado)
      into new.patente_chasis, new.patente_acoplado
    from public.camion c
    where c.id = new.camion_id and c.establecimiento_id = new.establecimiento_id;
  end if;
  if new.moneda = 'ARS' and new.flete_camion is null then
    raise exception 'la moneda y el tipo de cambio van con un flete dicho' using errcode = '23514';
  end if;
  select * into v_tc from app.tipo_cambio_de_carga(new.moneda, new.tipo_cambio, new.fecha);
  new.tipo_cambio := v_tc.tipo_cambio;
  new.tipo_cambio_fuente := v_tc.fuente;
  new.flete_camion_usd := round(new.flete_camion / coalesce(new.tipo_cambio, 1), 4);
  return new;
end
$$;
create trigger movimiento_grano_antes_de_insertar before insert on public.movimiento_grano
  for each row execute function app.movimiento_grano_antes_de_insertar();

-- Protección: RLS forzado, auditoría y permisos mínimos --------------------------------------------
select app.proteger_tabla('public.empleado');
select app.proteger_tabla('public.sueldo_empleado', p_carga => true);
select app.proteger_tabla('public.costo_general', p_carga => true);
select app.proteger_tabla('public.acopio', p_borrable => true);
select app.proteger_tabla('public.camion', p_borrable => true);
select app.proteger_tabla('public.cosecha', p_carga => true);
select app.proteger_tabla('public.movimiento_grano', p_carga => true);

-- empleado: se da de alta y se cambia el nombre o si está activo. No se borra. El sueldo va en sueldo_empleado.
revoke insert, update on public.empleado from micampo_app;
grant insert (establecimiento_id, nombre) on public.empleado to micampo_app;
grant update (nombre, activo) on public.empleado to micampo_app;

-- Visibilidad de los costos del establecimiento (RB-18, decisión del equipo del 2/12/2026) -----------------
-- Los costos generales y los sueldos los ven solo el dueño y el encargado con visibilidad 'todo'. El nivel 'costos'
-- es "labores, insumos y compras": para estas dos tablas, ese encargado es igual que uno 'sin_costos'.
-- Un encargado sin 'todo' no ve ningún costo_general ni sueldo y no carga sueldos; sí carga viáticos, mantenimiento
-- y otros (con app.cargar_costo_general, que devuelve solo el id) y los anula con app.anular_costo_general, sin
-- verlos. Lo hace cumplir la base: políticas restrictivas que consultan app.visibilidad() en cada sentencia, así un
-- cambio de visibilidad rige en el momento.
create policy costo_general_visibilidad on public.costo_general as restrictive for select to micampo_app
  using ((select app.visibilidad()) = 'todo');
-- Un UPDATE sin WHERE no aplica la política de lectura: sin esta, el encargado sin 'todo' anularía de un golpe lo que
-- no ve (un sueldo suyo incluido) y el error de app.reglas_carga le revelaría que hay costos de otros. Con esta, un
-- UPDATE suyo no encuentra ninguna fila, haya o no costos; anula lo suyo con app.anular_costo_general.
create policy costo_general_visibilidad_update on public.costo_general as restrictive for update to micampo_app
  using ((select app.visibilidad()) = 'todo');
create policy sueldo_empleado_visibilidad on public.sueldo_empleado as restrictive for select to micampo_app
  using ((select app.visibilidad()) = 'todo');
-- El sueldo de referencia lo carga y lo anula solo el dueño (RN-29), aunque el encargado tenga 'todo'.
create policy sueldo_empleado_solo_dueno_insert on public.sueldo_empleado as restrictive for insert to micampo_app
  with check ((select app.es_dueno()));
create policy sueldo_empleado_solo_dueno_update on public.sueldo_empleado as restrictive for update to micampo_app
  using ((select app.es_dueno()));

-- Las políticas ya rechazan; el trigger da un error claro para que el bot conteste "no tenés permiso".
create function app.sueldo_empleado_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and not app.es_dueno() then
    raise exception 'el sueldo de referencia lo carga solo el dueño' using errcode = '42501', hint = 'sin_permiso_sueldos';
  end if;
  return new;
end
$$;
create trigger sueldo_empleado_antes_de_insertar before insert on public.sueldo_empleado
  for each row execute function app.sueldo_empleado_antes_de_insertar();

-- sueldo_empleado: se carga y se anula (RN-09); un cambio de sueldo es una fila nueva (RN-29).
revoke insert, update on public.sueldo_empleado from micampo_app;
grant insert (establecimiento_id, empleado_id, desde, moneda, monto) on public.sueldo_empleado to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.sueldo_empleado to micampo_app;
create trigger sueldo_empleado_reglas_carga before update on public.sueldo_empleado
  for each row execute function app.reglas_carga();

-- costo_general: se carga y se anula; para corregirlo se anula y se vuelve a cargar (RN-09).
-- El tipo de cambio se puede decir; su fuente y el importe en US$ los pone el sistema.
-- El id se puede dar al cargar: un INSERT ... RETURNING aplica la política de SELECT, y el encargado sin 'todo'
-- no podría saber el id de lo que cargó. Para eso está app.cargar_costo_general.
revoke insert, update on public.costo_general from micampo_app;
grant insert (id, establecimiento_id, mes, tipo, empleado_id, descripcion, moneda, monto, tipo_cambio)
  on public.costo_general to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.costo_general to micampo_app;
create trigger costo_general_reglas_carga before update on public.costo_general
  for each row execute function app.reglas_carga();

-- Carga un costo general en el establecimiento del contexto y devuelve solo su id (nunca el monto). Corre con
-- los permisos de quien la llama: el RLS y las reglas valen igual que en un INSERT directo.
create function app.cargar_costo_general(
  p_mes date, p_tipo text, p_monto numeric, p_moneda text default 'USD', p_empleado uuid default null,
  p_descripcion text default null, p_tipo_cambio numeric default null
) returns uuid
language plpgsql set search_path = ''
as $$
declare v_id uuid := gen_random_uuid();
begin
  insert into public.costo_general
    (id, establecimiento_id, mes, tipo, empleado_id, descripcion, moneda, monto, tipo_cambio)
  values
    (v_id, app.establecimiento_id(), p_mes, p_tipo, p_empleado, p_descripcion, coalesce(p_moneda, 'USD'),
     p_monto, p_tipo_cambio);
  return v_id;
end
$$;

-- Anula un costo general sin necesidad de verlo: el encargado sin 'todo' anula lo que él cargó (no lo ve, así que
-- un UPDATE directo no lo encuentra). Aplica las mismas reglas que app.reglas_carga, a mano porque corre con
-- permisos del sistema: el costo es del establecimiento del contexto y quien anula es miembro; no está anulado; el
-- encargado anula solo lo suyo; un sueldo no lo anula quien no puede cargarlo (dueño o 'todo'). La anulación queda a
-- nombre del usuario del contexto y en la auditoría. No devuelve nada y sus errores no mencionan importes.
create function app.anular_costo_general(p_costo uuid, p_motivo text default null) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  c record;
begin
  select creado_por, tipo, anulada_en into c
  from public.costo_general
  where id = p_costo and establecimiento_id = app.establecimiento_id() and app.es_miembro()
  for update;
  if not found then
    raise exception 'el costo no existe' using errcode = '22023';
  end if;
  if c.anulada_en is not null then
    raise exception 'la carga está anulada y no se puede modificar' using errcode = '42501';
  end if;
  if c.creado_por is distinct from app.usuario_id() and not app.es_dueno() then
    raise exception 'el encargado solo puede corregir o anular sus propias cargas' using errcode = '42501';
  end if;
  if c.tipo = 'sueldo' and app.visibilidad() <> 'todo' then
    raise exception 'no tenés permiso para anular sueldos' using errcode = '42501', hint = 'sin_permiso_sueldos';
  end if;
  update public.costo_general
  set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = p_motivo
  where id = p_costo;
end
$$;

-- acopio: se agrega, se renombra y se borra si no está en uso (como campo y lote).
revoke insert, update on public.acopio from micampo_app;
grant insert (establecimiento_id, nombre) on public.acopio to micampo_app;
grant update (nombre) on public.acopio to micampo_app;

-- camion: se agrega, se cambia (nombre, alias, patentes, activo) y se borra si no está en uso (como acopio).
revoke insert, update on public.camion from micampo_app;
grant insert (establecimiento_id, nombre, alias, patente_chasis, patente_acoplado) on public.camion to micampo_app;
grant update (nombre, alias, patente_chasis, patente_acoplado, activo) on public.camion to micampo_app;

-- cosecha: se carga y se anula. El costo de embolsar y el valor de referencia los pone el sistema.
revoke insert, update on public.cosecha from micampo_app;
grant insert (establecimiento_id, ciclo_id, cultivo_id, fecha, kg, humedad_pct, destino, acopio_id,
              precio_embolsado_t_usd)
  on public.cosecha to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.cosecha to micampo_app;
create trigger cosecha_reglas_carga before update on public.cosecha
  for each row execute function app.reglas_carga();

-- movimiento_grano: el backend carga envíos, ventas y ajustes, y los anula o marca como revisados. Los
-- movimientos de cosecha (cosecha_id), el flete en US$ y total, la fuente del tipo de cambio y el valor de
-- referencia los pone el sistema.
revoke insert, update on public.movimiento_grano from micampo_app;
grant insert (establecimiento_id, cultivo_id, fecha, kg, tipo, desde, hacia, acopio_id, precio_bruto_t_usd,
              humedad_pct, motivo, camiones, moneda, flete_camion, tipo_cambio, camion_id, patente_chasis,
              patente_acoplado, carta_porte, kg_brutos, tara_kg)
  on public.movimiento_grano to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion, revisar) on public.movimiento_grano to micampo_app;
create trigger movimiento_grano_reglas_carga before update on public.movimiento_grano
  for each row execute function app.reglas_carga();

-- Defensas de datos en todas las tablas ------------------------------------------------------------
-- NaN pasa cualquier check numérico ('NaN' > 0 es verdadero en PostgreSQL) y una sola fila con NaN vuelve NaN
-- toda suma de costos o de stock. 'infinity' en una fecha pasa los checks (extract da nulo) y nunca cae en
-- ningún mes. Toda tabla nueva llama a esta función al crearse (test_contrato lo verifica).
-- Agrega un check por columna numeric (sin NaN ni infinito) y date o timestamp (finita). No repite los que ya están.
create function app.rechazar_no_finitos(p_tabla regclass) returns void
language plpgsql set search_path = ''
as $$
declare
  c record;
  v_base text;
  v_nombre text;
  v_regla text;
  v_existente record;
begin
  -- Se mira el tipo base: un dominio sobre numeric (o sobre otro dominio) también puede guardar NaN.
  for c in
    select a.attname, a.attnum, b.typname
    from pg_catalog.pg_attribute a
    cross join lateral (
      with recursive tipo as (
        select t.oid, t.typtype, t.typbasetype, t.typname from pg_catalog.pg_type t where t.oid = a.atttypid
        union all
        select p.oid, p.typtype, p.typbasetype, p.typname
        from tipo join pg_catalog.pg_type p on p.oid = tipo.typbasetype
        where tipo.typtype = 'd'
      )
      select tipo.typname from tipo where tipo.typtype <> 'd'
    ) b
    where a.attrelid = p_tabla and a.attnum > 0 and not a.attisdropped
      and b.typname in ('numeric', 'date', 'timestamp', 'timestamptz')
  loop
    -- Nombre: <tabla>_<columna>_finito. Si no entra en 63 bytes, se recorta y se le agrega un hash corto de
    -- tabla.columna, así dos columnas largas nunca comparten nombre. Si el nombre ya existe pero es de otra
    -- constraint (otra columna u otra regla), se falla: nunca queda una columna sin su check en silencio.
    v_base := (select relname from pg_catalog.pg_class where oid = p_tabla) || '_' || c.attname;
    v_nombre := case when octet_length(v_base) <= 56 then v_base
                     else left(v_base, 40) || '_' || left(md5(v_base), 8) end || '_finito';
    v_regla := case when c.typname = 'numeric'
                 then format('%I not in (''NaN''::numeric, ''Infinity''::numeric, ''-Infinity''::numeric)', c.attname)
                 else format('isfinite(%I)', c.attname)
               end;
    select k.conkey, pg_catalog.pg_get_constraintdef(k.oid) as def into v_existente
    from pg_catalog.pg_constraint k where k.conrelid = p_tabla and k.conname = v_nombre;
    if found then
      if v_existente.conkey is distinct from array[c.attnum]::int2[]
         or v_existente.def !~ (case when c.typname = 'numeric' then '''NaN''' else 'isfinite' end) then
        raise exception 'rechazar_no_finitos: el nombre % ya lo usa otra constraint de %', v_nombre, p_tabla
          using errcode = '42710';
      end if;
    else
      execute format('alter table %s add constraint %I check (%s)', p_tabla, v_nombre, v_regla);
    end if;
  end loop;
end
$$;
-- Solo el dueño de la base (migraciones) la ejecuta: sin grant para micampo_app.

-- A todas las tablas de public, las nuevas y las existentes (constraints nuevas; las viejas no se tocan).
-- Un nombre tiene que tener algún carácter visible: el check viejo (btrim) solo quitaba espacios, no
-- tabulaciones ni saltos de línea. Si algún dato actual no cumple, la migración falla y no aplica nada.
do $$
declare
  t record;
begin
  for t in
    select c.oid::regclass as tabla, c.relname
    from pg_catalog.pg_class c
    where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace
    order by c.relname
  loop
    perform app.rechazar_no_finitos(t.tabla);
    if exists (select 1 from pg_catalog.pg_attribute
               where attrelid = t.tabla and attname = 'nombre' and not attisdropped)
       and not exists (select 1 from pg_catalog.pg_constraint
                       where conrelid = t.tabla and conname = t.relname || '_nombre_visible') then
      execute format('alter table %s add constraint %I check (nombre ~ ''[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'')',
                     t.tabla, t.relname || '_nombre_visible');
    end if;
  end loop;
end
$$;

-- Mensajes del bot (RB-18, decisión del equipo): cada usuario ve solo sus mensajes y su línea de tiempo; el dueño ve
-- todos los del establecimiento. Un mensaje puede traer importes (un sueldo dictado al bot) y el encargado no debe
-- leer los del dueño ni los de otro encargado, tenga o no los costos habilitados. Políticas restrictivas que se
-- suman a las de app.proteger_tabla (20261202120100_bot.sql no se toca). La cola no cambia: el worker encola,
-- toma, actualiza y registra eventos con funciones SECURITY DEFINER, que no pasan por estas políticas.
create policy mensaje_bot_propio on public.mensaje_bot as restrictive for select to micampo_app
  using (usuario_id = app.usuario_id() or (select app.es_dueno()));
create policy evento_bot_propio on public.evento_bot as restrictive for select to micampo_app
  using ((select app.es_dueno())
         or exists (select 1 from public.mensaje_bot m
                    where m.id = evento_bot.mensaje_id and m.usuario_id = app.usuario_id()));

-- app.tomar_mensaje devuelve el mensaje completo de cualquier persona (corre con permisos del sistema): solo lo usa el
-- worker, antes de saber de quién es el mensaje, sin contexto. Con un usuario o un establecimiento en el contexto se
-- rechaza, así nadie la usa para leer mensajes ajenos. Por lo demás, igual que en 20261202120100_bot.sql.
create or replace function app.tomar_mensaje()
returns setof public.mensaje_bot
language plpgsql security definer set search_path = ''
as $$
declare
  r record;
begin
  if app.usuario_id() is not null or app.establecimiento_id() is not null then
    raise exception 'los mensajes los toma solo el worker, sin contexto de usuario ni de establecimiento'
      using errcode = '42501';
  end if;
  for r in
    select mb.id, mb.usuario_id
    from public.mensaje_bot mb
    where (
        mb.estado = 'recibido'
        or (mb.estado = 'en_espera' and not exists (
              select 1 from public.mensaje_bot otro
              where otro.usuario_id = mb.usuario_id and otro.estado = 'esperando_confirmacion'))
      )
      and (mb.usuario_id is null or not exists (
            select 1 from public.mensaje_bot otro
            where otro.usuario_id = mb.usuario_id and otro.estado = 'procesando'))
    order by mb.enviado_en, mb.creado_en
  loop
    if r.usuario_id is not null
       and not pg_catalog.pg_try_advisory_xact_lock(pg_catalog.hashtextextended(r.usuario_id::text, 0)) then
      continue;
    end if;
    if r.usuario_id is not null and exists (
         select 1 from public.mensaje_bot otro where otro.usuario_id = r.usuario_id and otro.estado = 'procesando') then
      continue;
    end if;
    perform 1 from public.mensaje_bot where id = r.id and estado in ('recibido', 'en_espera') for update skip locked;
    if not found then
      continue;
    end if;
    begin
      return query
        update public.mensaje_bot set estado = 'procesando', actualizado_en = now()
        where id = r.id
        returning *;
      return;
    exception when unique_violation then
      continue;
    end;
  end loop;
end
$$;

-- app.actualizar_mensaje devuelve el mensaje completo (con borrador y transcripción) y corre con permisos del sistema:
-- sin esto, un encargado podría leer por ahí el mensaje del dueño. Además del establecimiento, el mensaje tiene que
-- ser de la persona del contexto, salvo que sea el dueño. El worker procesa cada mensaje con el contexto de quien lo
-- mandó, y los de números desconocidos sin contexto: los dos casos siguen andando.
create or replace function app.mensaje_del_contexto(p_mensaje uuid) returns uuid
language plpgsql stable security definer set search_path = ''
as $$
declare
  v_est uuid;
  v_usuario uuid;
begin
  select establecimiento_id, usuario_id into v_est, v_usuario from public.mensaje_bot where id = p_mensaje;
  if not found then
    raise exception 'el mensaje no existe' using errcode = '22023';
  end if;
  if v_est is distinct from app.establecimiento_id() then
    raise exception 'el mensaje es de otro establecimiento' using errcode = '42501';
  end if;
  if v_usuario is distinct from app.usuario_id() and not app.es_dueno() then
    raise exception 'el mensaje es de otra persona' using errcode = '42501';
  end if;
  return v_est;
end
$$;

-- Labores con tipo de cambio dicho (RN-01): se valida antes de que app.labor_antes_de_insertar divida por él, para
-- dar un error claro en vez de "division by zero". También el control de la descripción de la labor "otra": el viejo
-- (btrim) aceptaba una de solo tabulaciones o saltos de línea. El nombre del trigger hace que corra primero
-- (PostgreSQL ejecuta los triggers de un mismo momento en orden alfabético).
create function app.labor_validar_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if new.tipo_cambio is not null
     and (new.tipo_cambio = 'NaN'::numeric or not (new.tipo_cambio > 0 and new.tipo_cambio < 'Infinity'::numeric)) then
    raise exception 'el tipo de cambio tiene que ser mayor que cero' using errcode = '23514';
  end if;
  if (select codigo from public.tipo_labor where id = new.tipo_labor_id) = 'otra'
     and coalesce(new.descripcion, '') !~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]' then
    raise exception 'una labor "otra" lleva una descripción de lo que se hizo' using errcode = '23514';
  end if;
  return new;
end
$$;
create trigger labor_a_validar_antes_de_insertar before insert on public.labor
  for each row execute function app.labor_validar_antes_de_insertar();

-- Textos obligatorios con el control viejo (btrim): además, algún carácter visible. Constraints nuevas; las viejas
-- quedan. Modelo de un repuesto, rodado de una cubierta, id del mensaje en el canal.
alter table public.catalogo_producto
  add constraint catalogo_producto_modelo_visible check (categoria <> 'repuesto' or modelo ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  add constraint catalogo_producto_rodado_visible
    check (tipo_repuesto is distinct from 'cubierta' or rodado ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]');
alter table public.producto
  add constraint producto_modelo_visible check (categoria <> 'repuesto' or modelo ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  add constraint producto_rodado_visible check (tipo_repuesto is distinct from 'cubierta' or rodado ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]');
alter table public.mensaje_bot
  add constraint mensaje_bot_id_canal_visible check (id_canal ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]');

grant execute on function app.sueldo_vigente(uuid, date), app.tipo_cambio_de_carga(text, numeric, date),
  app.normalizar_patente(text),
  app.cargar_costo_general(date, text, numeric, text, uuid, text, numeric),
  app.anular_costo_general(uuid, text) to micampo_app;

-- PostgreSQL deja ejecutar cualquier función nueva a todos (PUBLIC). Se quita, y el backend
-- solo ejecuta lo que se le concedió explícitamente arriba. Cada migración que crea funciones termina así.
revoke execute on all functions in schema app from public;
