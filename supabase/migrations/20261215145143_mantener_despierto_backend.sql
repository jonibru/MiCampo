-- Mantener despierto el backend del piloto (Render, plan free), con pg_cron (decisión del 15/12/2026; RNF-21).
--
-- Render apaga el servicio gratuito a los 15 minutos sin tráfico, y al despertar tarda unos 20 a 40 segundos: el
-- panel demora en abrir y el bot en dar la primera respuesta. La base le pide /salud cada 10 minutos de 7 a 0 h,
-- con la misma extensión http (esquema "red", solo del administrador) que usa el tipo de cambio.
--
-- La URL va como parámetro del trabajo de pg_cron, no fija en la función: para cambiarla se vuelve a programar el
-- trabajo con el mismo nombre, y para apagarlo (al pasar a Fly.io) se lo saca. Ver backend/README.md.
--
-- Una falla del pedido (el backend caído, sin red, tiempo agotado, un 503) no es un error: la función la devuelve
-- como texto y la corrida queda como exitosa, sin ruido. Cada trabajo de pg_cron corre en su propia conexión, así
-- que esto no frena ni afecta la descarga del tipo de cambio.

-- Pide la URL y cuenta qué pasó. Solo falla si la URL está mal escrita (un error de configuración, no de red).
create function app.despertar_backend(p_url text)
returns text
language plpgsql set search_path = ''
as $$
declare
  v_respuesta red.http_response;
begin
  if p_url is null or p_url !~ '^https?://[^[:space:]/]+(/[^[:space:]]*)?$' then
    raise exception 'despertar backend: «%» no es una URL http(s)', p_url;
  end if;
  begin
    -- 60 s alcanzan para un arranque en frío de Render; 10 s para conectarse.
    perform red.http_set_curlopt('CURLOPT_CONNECTTIMEOUT', '10');
    perform red.http_set_curlopt('CURLOPT_TIMEOUT', '60');
    v_respuesta := red.http((
      'GET', p_url, array[red.http_header('User-Agent', 'MiCampo/1.0')], null, null)::red.http_request);
    return format('%s respondió %s', p_url, v_respuesta.status);
  exception when others then
    return format('%s no respondió: %s', p_url, sqlerrm);
  end;
end
$$;

-- La programación: cada 10 minutos (Render duerme a los 15), de 7 a 0 h de Argentina: de 7:00 a 23:50, que en UTC
-- (pg_cron usa UTC; Argentina es UTC-3 todo el año) son las horas 10 a 23 y 0 a 2. A la noche se duerme: el primer
-- pedido lo despierta, con la demora del arranque. Así usa unas 530 de las 750 horas mensuales del plan free.
-- cron.schedule con nombre reemplaza al anterior. Como el tipo de cambio, solo en la base donde está pg_cron (no en
-- las de los tests).
do $$
begin
  if exists (select 1 from pg_available_extensions where name = 'pg_cron')
     and current_database() = coalesce(current_setting('cron.database_name', true), 'postgres') then
    create extension if not exists pg_cron with schema pg_catalog;
    perform cron.schedule('mantener-despierto', '*/10 0-2,10-23 * * *',
                          $job$select app.despertar_backend('https://micampo-backend.onrender.com/salud')$job$);
  else
    raise notice 'mantener despierto: sin pg_cron en esta base, no se programa el pedido';
  end if;
end
$$;

revoke execute on all functions in schema app from public;
