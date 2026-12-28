-- Copia un establecimiento entero a otro nuevo, para probar sin tocar el original.
--
-- Pedido del 28/12/2026: una copia de La Victoria que se llame "Viento Norte-test", para probar la cosecha y el bot.
--
-- Cómo se usa: poner el email de quien va a probar en `c_personas`, pegarlo en el SQL Editor de Supabase (o correrlo con psql y
-- la conexión de administrador) y ejecutarlo UNA vez. Del original solo lee. Es todo o nada: si algo no cierra, corta con un
-- mensaje y no queda nada a medias. Antes tienen que estar aplicadas todas las migraciones.
--
-- Copia los campos, lotes, ciclos, labores, compras, stock, precios, lluvias, órdenes, silobolsas, cosechas y granos, también lo
-- anulado. No copia los mensajes de WhatsApp, la auditoría ni quién tiene acceso: a la copia entran solo las personas de
-- `c_personas`, como dueños. Nadie más la ve.
do $$
declare
  c_origen   constant text   := 'La Victoria';
  c_nuevo    constant text   := 'Viento Norte-test';
  c_personas constant text[] := array['PONER-EL-EMAIL'];

  -- Lo que es de las personas y de las conversaciones, no del campo.
  c_afuera constant text[] := array['membresia', 'mensaje_bot', 'evento_bot', 'clave_idempotencia', 'auditoria'];

  v_origen uuid; v_nuevo uuid := gen_random_uuid(); v_usuario uuid; v_persona text;
  t record; f record; v_columnas text; v_valores text; v_orden text; v_filas bigint; v_copiadas bigint; v_mal bigint; v_total bigint := 0;
  v_antes jsonb := '{}'; v_huella text;
begin
  if (select count(*) from public.establecimiento where nombre = c_origen) <> 1 then
    raise exception 'Tiene que haber un solo establecimiento que se llame «%».', c_origen;
  end if;
  if exists (select 1 from public.establecimiento where lower(nombre) = lower(c_nuevo)) then
    raise exception 'Ya hay un establecimiento que se llama «%»: la copia ya está hecha.', c_nuevo;
  end if;
  select id into v_origen from public.establecimiento where nombre = c_origen;

  -- Con los triggers prendidos se volvería a calcular el stock, se duplicaría la auditoría y se rechazaría lo anulado. Los datos
  -- ya vienen calculados (como en docs/respaldo.md). Tampoco se controlan las referencias: se revisan abajo, una por una.
  set local session_replication_role = replica;

  insert into public.establecimiento (id, nombre, equipos_pulverizacion, visibilidad_encargado, muestra_iva)
    select v_nuevo, c_nuevo, equipos_pulverizacion, visibilidad_encargado, muestra_iva from public.establecimiento where id = v_origen;

  for t in
    select c.oid, c.relname as tabla from pg_catalog.pg_class c
    where c.relnamespace = 'public'::regnamespace and c.relkind = 'r' and c.relname <> all (c_afuera)
      and exists (select 1 from pg_catalog.pg_attribute a where a.attrelid = c.oid and a.attname = 'establecimiento_id' and not a.attisdropped)
    order by c.relname
  loop
    execute format('select count(*), md5(coalesce(string_agg(x::text, '','' order by x.id), '''')) from public.%I x where establecimiento_id = $1', t.tabla)
      into v_filas, v_huella using v_origen;
    v_antes := v_antes || jsonb_build_object(t.tabla, v_huella);

    -- Cada fila lleva un id nuevo que sale del viejo, así lo que apunta a ella se traduce igual sin guardar una tabla de cambios.
    -- El mensaje de WhatsApp no se copia, y los números de orden los pone la base, respetando el orden original.
    select string_agg(format('%I', a.attname), ', ' order by a.attnum),
           string_agg(case
             when a.attname = 'establecimiento_id' then '$2'
             when a.attname = 'mensaje_id' then 'null'
             when a.attname = 'id' or exists (
               select 1 from pg_catalog.pg_constraint k join pg_catalog.pg_attribute e on e.attrelid = k.conrelid and e.attname = 'establecimiento_id'
               where k.conrelid = t.oid and k.contype = 'f' and k.conkey @> array[a.attnum, e.attnum])
               then format('case when x.%1$I is not null then md5($2::text || x.%1$I::text)::uuid end', a.attname)
             else format('x.%I', a.attname) end, ', ' order by a.attnum),
           case when bool_or(a.attname = 'orden') then 'x.orden' else 'x.creado_en, x.id' end
      into v_columnas, v_valores, v_orden
      from pg_catalog.pg_attribute a
     where a.attrelid = t.oid and a.attnum > 0 and not a.attisdropped and a.attgenerated = '' and a.attidentity = '';
    if exists (select 1 from pg_catalog.pg_attribute a where a.attrelid = t.oid and a.attidentity <> '' and a.attname <> 'orden') then
      raise exception 'La tabla % numera sola una columna que no es «orden»: hay que mirarla antes de copiar.', t.tabla;
    end if;
    execute format('insert into public.%I (%s) select %s from public.%I x where x.establecimiento_id = $1 order by %s',
                   t.tabla, v_columnas, v_valores, t.tabla, v_orden) using v_origen, v_nuevo;
    get diagnostics v_copiadas = row_count;
    if v_copiadas <> v_filas then
      raise exception 'De % se copiaron % filas y eran %.', t.tabla, v_copiadas, v_filas;
    end if;
    v_total := v_total + v_copiadas;
  end loop;

  foreach v_persona in array c_personas loop
    begin
      select u.id into strict v_usuario from public.usuario u left join auth.users a on a.id = u.auth_user_id
       where u.activo and lower(trim(v_persona)) in (lower(u.email), lower(a.email));
    exception when no_data_found or too_many_rows then
      raise exception 'No hay un solo usuario activo con el email «%». Revisá c_personas.', v_persona;
    end;
    insert into public.membresia (usuario_id, establecimiento_id, rol) values (v_usuario, v_nuevo, 'dueno');
  end loop;

  -- Lo copiado apunta solo a lo copiado (o a lo que es de todos: cultivos, tipos de labor, catálogo y usuarios).
  for f in
    select k.conrelid::regclass as tabla, k.confrelid::regclass as destino, k.conname,
           string_agg(format('d.%I = x.%I', b.attname, a.attname), ' and ' order by u.n) as une,
           string_agg(format('x.%I is not null', a.attname), ' and ' order by u.n) as lleno
      from pg_catalog.pg_constraint k
      cross join lateral unnest(k.conkey, k.confkey) with ordinality u (de, hacia, n)
      join pg_catalog.pg_attribute a on a.attrelid = k.conrelid and a.attnum = u.de
      join pg_catalog.pg_attribute b on b.attrelid = k.confrelid and b.attnum = u.hacia
     where k.contype = 'f' and k.connamespace = 'public'::regnamespace
       and exists (select 1 from pg_catalog.pg_attribute e where e.attrelid = k.conrelid and e.attname = 'establecimiento_id' and not e.attisdropped)
     group by k.oid, k.conrelid, k.confrelid, k.conname
  loop
    execute format('select count(*) from %s x where x.establecimiento_id = $1 and %s and not exists (select 1 from %s d where %s)',
                   f.tabla, f.lleno, f.destino, f.une) into v_mal using v_nuevo;
    if v_mal > 0 then
      raise exception '% filas de % quedaron apuntando a algo que no existe (%).', v_mal, f.tabla, f.conname;
    end if;
  end loop;

  -- El original quedó igual, fila por fila.
  for t in select key as tabla, value as huella from jsonb_each_text(v_antes) loop
    execute format('select md5(coalesce(string_agg(x::text, '','' order by x.id), '''')) from public.%I x where establecimiento_id = $1', t.tabla)
      into v_huella using v_origen;
    if v_huella <> t.huella then
      raise exception 'Mientras se copiaba, alguien cargó algo en %. No se copió nada: volvé a correrlo.', t.tabla;
    end if;
  end loop;

  set local session_replication_role = origin;
  raise notice 'Listo: «%» se copió en «%» (% filas). Id nuevo: %', c_origen, c_nuevo, v_total, v_nuevo;
end
$$;
