-- Tipo de cambio descargado por la base, con pg_cron (decisión del 14/12/2026; RF-21, RN-16, RN-01).
--
-- GitHub Actions demoraba o salteaba las corridas programadas (la de un viernes a las 14:55 salió el sábado a la
-- madrugada; la del lunes 14/12 no corrió). Ahora la base misma, con pg_cron, trae el dólar mayorista de DolarApi a
-- las 10:05 y a las 14:55 de Argentina, de lunes a viernes. Mismas reglas que `micampo.tipo_cambio` (que sigue para
-- cargar a mano y como respaldo):
--   * Se guarda el valor de venta con la hora de actualización que informa la fuente. Si ya estaba, no se duplica.
--   * Si la respuesta no es una cotización válida, tiene fecha futura (más de 1 hora) o es de hace más de 10 días,
--     no se carga nada y la corrida queda como fallida en cron.job_run_details.
--
-- La extensión http hace el pedido y espera la respuesta, así todo pasa en una sola función (pg_net respondería
-- después, en otra corrida). pg_cron solo se instala en la base que indica cron.database_name (en Supabase,
-- "postgres"): en las bases de los tests no hay programación, pero sí las funciones, que se prueban igual.

-- La extensión http va en un esquema propio, "red", sin permiso de uso para nadie más que el administrador: así el
-- backend y los roles de Supabase no pueden hacer pedidos web desde la base. (En "extensions" no alcanzaría: el
-- backend tiene uso de ese esquema por unaccent y pg_trgm, y en Supabase las funciones de la extensión son de
-- supabase_admin, así que el administrador no les puede sacar el permiso de ejecución que tienen todos.)
create schema if not exists red;
revoke all on schema red from public;
create extension if not exists http with schema red;

-- Lee la respuesta de DolarApi para el dólar mayorista y la guarda si no estaba. Separada del pedido para probarla
-- sin red. p_ahora es para los tests.
create function app.guardar_cotizacion_dolarapi(p_cuerpo text, p_ahora timestamptz default now())
returns table (fecha_hora timestamptz, valor numeric, nueva boolean)
language plpgsql set search_path = ''
as $$
declare
  v_datos jsonb;
  v_fecha text;
  v_venta text;
  v_momento timestamptz;
  v_valor numeric;
  v_id uuid;
begin
  begin
    v_datos := p_cuerpo::jsonb;
  exception when others then
    raise exception 'tipo de cambio: la respuesta de DolarApi no es JSON';
  end;
  if jsonb_typeof(v_datos) <> 'object' or v_datos->>'moneda' is distinct from 'USD'
     or v_datos->>'casa' is distinct from 'mayorista' then
    raise exception 'tipo de cambio: la respuesta no es la del dólar mayorista';
  end if;

  -- La hora de actualización tiene que traer zona horaria: sin ella no se sabe de cuándo es.
  v_fecha := v_datos->>'fechaActualizacion';
  if v_fecha is null or v_fecha !~ '(Z|[+-]\d{2}(:?\d{2})?)$' then
    raise exception 'tipo de cambio: la fecha de actualización falta o no trae zona horaria';
  end if;
  begin
    v_momento := v_fecha::timestamptz;
  exception when others then
    raise exception 'tipo de cambio: la fecha de actualización «%» no es válida', v_fecha;
  end;

  -- El valor de venta: un número, o un texto con un número (con coma o punto decimal), positivo y finito.
  if coalesce(jsonb_typeof(v_datos->'venta'), 'falta') not in ('number', 'string') then
    raise exception 'tipo de cambio: la respuesta no trae el valor de venta';
  end if;
  v_venta := btrim(replace(v_datos->>'venta', ',', '.'));
  if v_venta !~ '^\d+(\.\d+)?([eE][+-]?\d+)?$' then
    raise exception 'tipo de cambio: «%» no es una cotización válida', v_datos->>'venta';
  end if;
  v_valor := round(v_venta::numeric, 4);
  if v_valor <= 0 then
    raise exception 'tipo de cambio: «%» no es una cotización válida', v_datos->>'venta';
  end if;

  if v_momento > p_ahora + interval '1 hour' then
    raise exception 'tipo de cambio: la cotización viene con fecha futura (%)', v_momento;
  end if;
  if v_momento < p_ahora - interval '10 days' then
    raise exception 'tipo de cambio: la última cotización es de hace más de 10 días (%)', v_momento;
  end if;

  insert into public.tipo_cambio (fecha_hora, valor, fuente) values (v_momento, v_valor, 'automatico')
  on conflict on constraint tipo_cambio_tipo_dolar_fecha_hora_key do nothing
  returning id into v_id;
  return query select v_momento, v_valor, v_id is not null;
end
$$;

-- Trae la cotización del momento y la guarda. Lo corre pg_cron; también se puede correr a mano:
--   select app.actualizar_tipo_cambio();
create function app.actualizar_tipo_cambio()
returns text
language plpgsql set search_path = ''
as $$
declare
  v_respuesta red.http_response;
  v_guardada record;
begin
  perform red.http_set_curlopt('CURLOPT_TIMEOUT', '30');
  v_respuesta := red.http((
    'GET', 'https://dolarapi.com/v1/dolares/mayorista',
    array[red.http_header('Accept', 'application/json'), red.http_header('User-Agent', 'MiCampo/1.0')],
    null, null)::red.http_request);
  if v_respuesta.status <> 200 then
    raise exception 'tipo de cambio: DolarApi respondió %', v_respuesta.status;
  end if;
  select * into v_guardada from app.guardar_cotizacion_dolarapi(v_respuesta.content);
  return format('Dólar mayorista del %s: $ %s (%s).',
                to_char(v_guardada.fecha_hora at time zone 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY HH24:MI'),
                round(v_guardada.valor, 2), case when v_guardada.nueva then 'cargada' else 'ya estaba cargada' end);
end
$$;

-- La programación: 10:05 y 14:55 de Argentina (13:05 y 17:55 UTC; pg_cron usa UTC), de lunes a viernes. Un feriado
-- vuelve a traer la del último día hábil, que ya estaba. cron.schedule con nombre reemplaza al anterior.
do $$
begin
  if exists (select 1 from pg_available_extensions where name = 'pg_cron')
     and current_database() = coalesce(current_setting('cron.database_name', true), 'postgres') then
    create extension if not exists pg_cron with schema pg_catalog;
    perform cron.schedule('tipo-cambio-apertura', '5 13 * * 1-5', 'select app.actualizar_tipo_cambio()');
    perform cron.schedule('tipo-cambio-cierre', '55 17 * * 1-5', 'select app.actualizar_tipo_cambio()');
  else
    raise notice 'tipo de cambio: sin pg_cron en esta base, no se programa la descarga';
  end if;
end
$$;

revoke execute on all functions in schema app from public;
