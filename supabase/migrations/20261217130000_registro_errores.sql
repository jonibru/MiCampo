-- Registro de los errores de los servicios externos (tarea 8, aprobada por el equipo el 17/12/2026; RNF-16).
--
-- Los errores atados a un mensaje del bot (envío a WhatsApp, modelo, transcripción, descarga y guardado del audio)
-- van a evento_bot con el paso 'error', como hasta ahora: llevan el establecimiento del mensaje y el detalle es solo
-- {servicio, estado (HTTP), mensaje corto}. Eso no cambia el esquema.
--
-- Esta migración suma error_sistema, para los errores que no tienen mensaje: firma inválida o cuerpo roto en el
-- webhook y fallas del bucle del worker. Es global (sin establecimiento) y solo se ve por SQL, con el rol del dueño de
-- la base (el administrador): el backend no la lee ni la escribe directo, solo llama a app.registrar_error_sistema.
--
-- El webhook es público: cualquiera puede mandar pedidos con firma inválida. Para que eso no llene la base, se guarda
-- una fila por día, servicio y motivo, con un contador (veces) y la hora del primero y del último. Por lo mismo, la
-- auditoría registra el alta y la baja de cada fila, no cada suma del contador: la fila misma es el registro. Además,
-- el backend junta en memoria los errores repetidos y escribe como mucho una vez cada 10 segundos por motivo (p_veces),
-- para que una tanda de pedidos falsos no se convierta en una escritura por pedido.
-- Nunca se guardan teléfonos, cuerpos, encabezados ni claves: el motivo es un texto corto que arma el backend.

create table public.error_sistema (
  id uuid primary key default gen_random_uuid(),
  dia date not null,
  servicio text not null check (servicio in ('webhook', 'worker')),
  motivo text not null check (motivo ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'
                              and length(motivo) <= 200),
  estado_http integer check (estado_http is null or estado_http between 100 and 599),
  veces integer not null default 1 check (veces >= 1),
  primero_en timestamptz not null default clock_timestamp(),
  ultimo_en timestamptz not null default clock_timestamp(),
  creado_en timestamptz not null default now(),
  unique (dia, servicio, motivo)
);
comment on table public.error_sistema is
  'Errores sin mensaje del bot (webhook, bucle del worker), agrupados por día, servicio y motivo. Solo por SQL.';

alter table public.error_sistema enable row level security;
alter table public.error_sistema force row level security;
revoke all on public.error_sistema from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.error_sistema from anon, authenticated;
  end if;
end
$$;
create trigger error_sistema_auditar after insert or delete on public.error_sistema
  for each row execute function app.auditar('global');
select app.rechazar_no_finitos('public.error_sistema');

-- Suma p_veces errores sin mensaje al día de Argentina. Sin contexto de establecimiento: corre con permisos del sistema.
create function app.registrar_error_sistema(p_servicio text, p_motivo text, p_estado_http integer default null,
                                            p_veces integer default 1)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_motivo text := left(btrim(regexp_replace(coalesce(p_motivo, ''), '\s+', ' ', 'g')), 200);
begin
  if v_motivo !~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]' then
    v_motivo := 'sin detalle';                  -- vacío o solo blancos (también los Unicode y de ancho cero)
  end if;
  if p_veces is null or p_veces < 1 then
    raise exception 'la cantidad de errores tiene que ser 1 o más' using errcode = '22023';
  end if;
  insert into public.error_sistema (dia, servicio, motivo, estado_http, veces)
  values ((now() at time zone 'America/Argentina/Buenos_Aires')::date, p_servicio, v_motivo, p_estado_http, p_veces)
  on conflict (dia, servicio, motivo) do update
    set veces = public.error_sistema.veces + excluded.veces,
        ultimo_en = clock_timestamp(),
        estado_http = excluded.estado_http;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.registrar_error_sistema(text, text, integer, integer) to micampo_app;
