-- Costos del establecimiento, cosecha y granos, y auditoría de las tablas globales.
-- Diseño: modelo de datos (grupos "Costos del establecimiento" y "Cosecha y granos"), RN-05, RN-07, RN-08,
-- RN-09, RN-15, RN-20, RN-27, RN-32, RN-33, RF-14, RF-16, RF-20, RF-30, RF-31, RF-41, RNF-05.
--
-- Alcance: solo las tablas, sus reglas de integridad, la protección y los permisos. Las operaciones del
-- piloto 2 (costo de embolsar y de flete, movimientos que genera una cosecha, stock de granos con aviso de
-- negativo, ventas, rinde y márgenes) se suman después, sin cambiar las tablas.
--
-- Decisiones de esta migración (a confirmar con el equipo, ver el reporte del PR):
--   * Importes en US$ como dice el modelo de datos para estas tablas (costo_general: "monto en US$"); sin
--     columnas de pesos ni tipo de cambio. Si hacen falta (RN-01), se agregan sin romper nada.
--   * costo_general.mes es el primer día del mes.
--   * Un sueldo lleva empleado; un viático puede llevarlo; mantenimiento y "otro", no.
--   * acopio es una lista como campo: se puede borrar si no está en uso (RN-07 lo garantiza la clave foránea).
--     empleado, como producto, no se borra: se da de baja con activo.
--   * movimiento_grano: kg siempre positivos; el sentido lo dan desde y hacia. Ubicaciones: bolsón, acopio
--     (sin vender) y vendido. El ajuste solo saca grano (RN-33). Una venta desde el bolsón puede indicar el
--     acopio que compra.
--
-- AVISO: esta migración cambia app.auditar (creada en 20261125120100_acceso.sql). La versión vigente es la de acá:
--   con el argumento 'global', la fila de auditoría queda sin establecimiento, aunque haya uno en el contexto.

-- Auditoría de las tablas globales (RNF-05) -----------------------------------------------------------
-- Decisión del equipo: el catálogo y el tipo de cambio no son excepción; toda escritura deja su fila.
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

-- Costos del establecimiento (RN-15, RF-20) ------------------------------------------------------------
-- Sueldos, viáticos, mantenimiento y otros gastos: no entran en el costo de una labor ni en el margen por
-- lote. Los fletes (movimiento_grano), los desmontes (desmonte) y los repuestos usados (movimiento_stock)
-- viven en sus propias tablas.

-- Empleados: datos que se cargan, no usuarios del sistema. Se dan de baja con activo, no se borran.
-- El sueldo es el valor de referencia del mes; el costo de cada mes queda en costo_general con su monto,
-- así que cambiar el sueldo no altera costos pasados (RN-10). El historial del sueldo queda en la auditoría.
create table public.empleado (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null check (length(btrim(nombre)) > 0),
  sueldo_mensual_usd numeric(14, 2) check (sueldo_mensual_usd is null or sueldo_mensual_usd >= 0),
  activo boolean not null default true,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id)
);
create unique index empleado_nombre_uk on public.empleado (establecimiento_id, lower(btrim(nombre)));

create table public.costo_general (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  -- Mes al que corresponde el costo, guardado como su primer día.
  mes date not null check (extract(day from mes) = 1),
  tipo text not null check (tipo in ('sueldo', 'viatico', 'mantenimiento', 'otro')),
  empleado_id uuid,
  descripcion text,
  monto_usd numeric(16, 2) not null check (monto_usd > 0),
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
  check (tipo <> 'sueldo' or empleado_id is not null),
  check (empleado_id is null or tipo in ('sueldo', 'viatico'))
);
create index costo_general_mes_idx on public.costo_general (establecimiento_id, mes);
create index costo_general_empleado_idx on public.costo_general (establecimiento_id, empleado_id)
  where empleado_id is not null;

-- Cosecha y granos (RN-05, RN-20, RN-27, RN-32, RN-33) ------------------------------------------------

-- Acopios: lista del establecimiento; el bot empareja el nombre dicho con esta lista.
create table public.acopio (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null check (length(btrim(nombre)) > 0),
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id)
);
create unique index acopio_nombre_uk on public.acopio (establecimiento_id, lower(btrim(nombre)));

-- Cosecha (RF-30): la producción de un ciclo, en kilos como se pesaron, con humedad opcional (la merma es
-- solo informativa, RN-05) y su destino: el bolsón del grano o directo a un acopio. De acá sale el rinde.
-- Si va al bolsón, el costo de embolsar se suma al ciclo (RN-20): el precio por t es el dicho o, si no se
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

-- La cosecha es del cultivo de su ciclo: si no se dice, lo toma del ciclo; si se dice otro, se rechaza; un
-- ciclo sin cultivo (en preparación, sin siembra) no tiene cosecha. Es una regla de integridad entre dos
-- tablas, por eso va en un trigger. RN-02: un ciclo cerrado sí acepta cosechas.
create function app.cosecha_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_ciclo public.ciclo;
begin
  select * into v_ciclo from public.ciclo
  where id = new.ciclo_id and establecimiento_id = new.establecimiento_id;
  if not found then
    -- Un ciclo que no se ve (de otro establecimiento o inexistente) lo rechazan el RLS o la clave foránea.
    return new;
  end if;
  if v_ciclo.cultivo_id is null then
    raise exception 'el ciclo no tiene cultivo: la cosecha va en un ciclo sembrado'
      using errcode = '23514', hint = 'ciclo_sin_cultivo';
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
  -- Ajustes (RF-41)
  motivo text,
  -- Camiones (envíos y ventas desde el bolsón, RN-27): flete por camión dicho o de referencia; el total lo
  -- calcula el sistema y va a los costos del establecimiento. Los datos del camión son opcionales.
  camiones integer check (camiones is null or camiones > 0),
  flete_camion_usd numeric(14, 4) check (flete_camion_usd is null or flete_camion_usd >= 0),
  valor_referencia_id uuid,
  flete_usd numeric(16, 2) check (flete_usd is null or flete_usd >= 0),
  patente text,
  -- RN-08: una carta de porte repetida se avisa, no se rechaza (por eso no es única).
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
         or (flete_camion_usd is null and valor_referencia_id is null and flete_usd is null and patente is null
             and carta_porte is null and kg_brutos is null and tara_kg is null)),
  check (kg_brutos is null or tara_kg is null or tara_kg < kg_brutos)
);
create index movimiento_grano_cultivo_idx on public.movimiento_grano (establecimiento_id, cultivo_id, fecha, orden);
create index movimiento_grano_acopio_idx on public.movimiento_grano (establecimiento_id, acopio_id)
  where acopio_id is not null;
create index movimiento_grano_carta_porte_idx on public.movimiento_grano (establecimiento_id, carta_porte)
  where carta_porte is not null;

-- Protección: RLS forzado, auditoría y permisos mínimos --------------------------------------------
select app.proteger_tabla('public.empleado');
select app.proteger_tabla('public.costo_general', p_carga => true);
select app.proteger_tabla('public.acopio', p_borrable => true);
select app.proteger_tabla('public.cosecha', p_carga => true);
select app.proteger_tabla('public.movimiento_grano', p_carga => true);

-- empleado: se da de alta y se cambia nombre, sueldo o si está activo. No se borra.
revoke insert, update on public.empleado from micampo_app;
grant insert (establecimiento_id, nombre, sueldo_mensual_usd) on public.empleado to micampo_app;
grant update (nombre, sueldo_mensual_usd, activo) on public.empleado to micampo_app;

-- costo_general: se carga y se anula; para corregirlo se anula y se vuelve a cargar (RN-09).
revoke insert, update on public.costo_general from micampo_app;
grant insert (establecimiento_id, mes, tipo, empleado_id, descripcion, monto_usd) on public.costo_general to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.costo_general to micampo_app;
create trigger costo_general_reglas_carga before update on public.costo_general
  for each row execute function app.reglas_carga();

-- acopio: se agrega, se renombra y se borra si no está en uso (como campo y lote).
revoke insert, update on public.acopio from micampo_app;
grant insert (establecimiento_id, nombre) on public.acopio to micampo_app;
grant update (nombre) on public.acopio to micampo_app;

-- cosecha: se carga y se anula. El costo de embolsar y el valor de referencia los pone el sistema.
revoke insert, update on public.cosecha from micampo_app;
grant insert (establecimiento_id, ciclo_id, cultivo_id, fecha, kg, humedad_pct, destino, acopio_id,
              precio_embolsado_t_usd)
  on public.cosecha to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.cosecha to micampo_app;
create trigger cosecha_reglas_carga before update on public.cosecha
  for each row execute function app.reglas_carga();

-- movimiento_grano: el backend carga envíos, ventas y ajustes, y los anula o marca como revisados. Los
-- movimientos de cosecha (cosecha_id), el flete total y el valor de referencia los pone el sistema.
revoke insert, update on public.movimiento_grano from micampo_app;
grant insert (establecimiento_id, cultivo_id, fecha, kg, tipo, desde, hacia, acopio_id, precio_bruto_t_usd,
              humedad_pct, motivo, camiones, flete_camion_usd, patente, carta_porte, kg_brutos, tara_kg)
  on public.movimiento_grano to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion, revisar) on public.movimiento_grano to micampo_app;
create trigger movimiento_grano_reglas_carga before update on public.movimiento_grano
  for each row execute function app.reglas_carga();

-- PostgreSQL deja ejecutar cualquier función nueva a todos (PUBLIC). Se quita, y el backend
-- solo ejecuta lo que se le concedió explícitamente arriba. Cada migración que crea funciones termina así.
-- (Las funciones nuevas son de triggers: el backend no las llama.)
revoke execute on all functions in schema app from public;
